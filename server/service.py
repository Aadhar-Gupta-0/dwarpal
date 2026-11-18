"""Shared orchestration for the five MCP tools and the dashboard."""
import hashlib
import re
from decimal import Decimal

import audit
import guard
import know
import mandate
import memory
import pay
import reconcile
import store
from contracts.schemas import AccountRef, InvoiceSummary, REASON_TEXT, reason

AGENT = "ap-agent-01"
_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


class ServiceError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


def identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ServiceError("invalid_identifier")
    return value


def invoice_summary(invoice):
    return InvoiceSummary(invoice_id=invoice.invoice_id, vendor_id=invoice.vendor_id,
                          amount=invoice.amount.value, currency=invoice.currency.value,
                          due_date=invoice.due_date.value, status=invoice.status).model_dump(mode="json")


def payment_view(payment):
    return payment.model_dump(mode="json", exclude={"account_id"}) if payment else None


def payment_for(invoice_id):
    return next((p for p in store.all("payments") if (d := store.get("decisions", p.decision_id)) and d.invoice_id == invoice_id), None)


def decision_view(decision):
    result = decision.model_dump(mode="json", exclude={"pay_to"})
    result["reasons"] = [reason(r.code).model_dump() for r in decision.reasons if r.code in REASON_TEXT]
    payment = payment_for(decision.invoice_id)
    result.update(payment_ref=payment.gateway_ref if payment else None,
                  approval_link="/approve/" + decision.decision_id if decision.outcome == "hold" else None)
    return result


def get_invoice(invoice_id):
    identifier(invoice_id)
    invoice = store.get("invoices", invoice_id)
    if invoice is None:
        raise ServiceError("unknown_invoice", 404)
    return invoice


def get_decision(decision_id, agent_id=None):
    identifier(decision_id)
    decision = store.get("decisions", decision_id)
    if decision is None:
        raise ServiceError("unknown_decision", 404)
    if agent_id is not None and decision.agent_id != agent_id:
        raise ServiceError("decision_not_owned", 403)
    return decision


def get_mandate(agent_id=AGENT):
    scope = mandate.get_mandate(agent_id)
    if scope is None:
        raise ServiceError("unknown_agent", 404)
    return {"mandate": scope.model_dump(mode="json"),
            "remaining_daily_budget": str(max(Decimal(0), scope.daily_cap - mandate.spent_today(agent_id)))}


def check_invoice(document_id):
    identifier(document_id)
    store.ensure_seed()
    cached = next((i for i in store.all("invoices") if i.document_id == document_id), None)
    if cached is None:
        try:
            cached = guard.check_invoice(document_id)
        except (KeyError, FileNotFoundError):
            raise ServiceError("unknown_document", 404) from None
        audit.append("guard", "invoice_checked", {"invoice_id": cached.invoice_id, "status": cached.status,
                                                   "signals": [s.code for s in cached.injection.signals if s.code in REASON_TEXT]})
    return invoice_summary(cached)


def verify_payee(invoice_id):
    invoice = get_invoice(invoice_id)
    try:
        result = know.verify_payee(invoice)
    except KeyError:
        raise ServiceError("know_lane_unavailable", 503) from None
    invoice.vendor_id = result.vendor_id
    store.put("invoices", invoice.invoice_id, invoice)
    result_view = result.model_dump(mode="json", exclude={"pay_to"})
    result_view["reasons"] = [reason(r.code).model_dump() for r in result.reasons if r.code in REASON_TEXT]
    return result_view


def request_payment(invoice_id, agent_id=AGENT):
    with store.transaction():
        invoice = get_invoice(invoice_id)
        already_paid = payment_for(invoice_id)
        if already_paid and mandate.active(agent_id):
            prior = get_decision(already_paid.decision_id, agent_id)
            return decision_view(prior)
        try:
            payee = know.verify_payee(invoice)
        except KeyError:
            raise ServiceError("know_lane_unavailable", 503) from None
        decision = mandate.evaluate(agent_id, invoice, payee)
        audit.append("decision_engine", "decision", {"decision_id": decision.decision_id, "outcome": decision.outcome,
                                                     "rules": decision.rules_fired, "reasons": [r.code for r in decision.reasons]})
        if decision.outcome == "allow":
            try:
                pay.execute(decision.decision_id)
            except pay.gateway.GatewayError:
                raise ServiceError("gateway_unavailable", 502) from None
        elif not store.get("memory_recorded", decision.decision_id):
            memory.record(decision)
            store.put("memory_recorded", decision.decision_id, True)
        return decision_view(decision)


def verify_settlement(decision_id, agent_id=AGENT):
    decision = get_decision(decision_id, agent_id)
    try:
        result = reconcile.verify_settlement(decision_id)
    except KeyError:
        raise ServiceError("reconcile_lane_unavailable", 503) from None
    # Exception detail from another engine can include destinations. Expose
    # fixed sentences to the agent while keeping the full evidence server-side.
    details = {
        "amount_mismatch": "The settled amount differs from the invoice amount.",
        "account_mismatch": "The settlement destination differs from the verified account.",
        "reference_mismatch": "The settlement reference differs from the invoice reference.",
        "duplicate_payment": "Multiple settlements were found for this invoice.",
        "unauthorised_payment": "No released decision authorises this settlement.",
        "settlement_missing": "No settlement was found for this payment.",
    }
    result_view = result.model_dump(mode="json")
    result_view["exceptions"] = [{"type": e.type, "detail": details[e.type]} for e in result.exceptions]
    audit.append("reconcile", "settlement_checked", {"decision_id": decision.decision_id, "status": result.status})
    return result_view


def approve(decision_id, bank_change_confirmed=False):
    with store.transaction():
        decision = get_decision(decision_id)
        if decision.outcome != "hold":
            raise ServiceError("only_holds_can_be_approved", 409)
        if store.get("approvals", decision_id) == "reject":
            raise ServiceError("hold_already_rejected", 409)
        existing = payment_for(decision.invoice_id)
        if store.get("approvals", decision_id) == "approve" and existing:
            return {"decision_id": decision_id, "approval": "approve", "payment": payment_view(existing)}
        if not mandate.active(decision.agent_id):
            raise ServiceError("mandate_inactive", 409)
        invoice = get_invoice(decision.invoice_id)
        if any(r.code == "bank_change" for r in decision.reasons) and store.get("approvals", decision_id) != "approve":
            if not bank_change_confirmed:
                raise ServiceError("bank_change_callback_required", 409)
            vendor = store.get("vendors", invoice.vendor_id)
            if not vendor:
                raise ServiceError("vendor_onboarding_required", 409)
            digest = hashlib.sha256((invoice.vendor_id + "|" + invoice.bank_account.value + "|" + invoice.bank_code.value).encode()).hexdigest()[:20]
            account_id = "acc_human_" + digest
            store.put("vendor_accounts", account_id, {"account_id": account_id, "vendor_id": invoice.vendor_id,
                "account_no": invoice.bank_account.value, "bank_code": invoice.bank_code.value,
                "holder_name": vendor["legal_name"], "source": "human", "verified_at": mandate.now().isoformat(),
                "verified_by": "human_callback"})
            decision.pay_to = AccountRef(account_id=account_id, vendor_id=invoice.vendor_id, source="human")
            store.put("decisions", decision_id, decision)
        if not decision.pay_to:
            raise ServiceError("vendor_onboarding_required", 409)
        store.put("approvals", decision_id, "approve")
        payment = pay.execute(decision_id)
        audit.append("human", "hold_approved", {"decision_id": decision_id, "bank_change_confirmed": bank_change_confirmed})
        memory.record(decision, label="approve")
        return {"decision_id": decision_id, "approval": "approve", "payment": payment_view(payment)}


def reject(decision_id):
    with store.transaction():
        decision = get_decision(decision_id)
        if decision.outcome != "hold":
            raise ServiceError("only_holds_can_be_rejected", 409)
        if store.get("approvals", decision_id) == "approve" or payment_for(decision.invoice_id):
            raise ServiceError("hold_already_paid", 409)
        if store.get("approvals", decision_id) != "reject":
            store.put("approvals", decision_id, "reject")
            audit.append("human", "hold_rejected", {"decision_id": decision_id})
            memory.record(decision, label="reject")
        return {"decision_id": decision_id, "approval": "reject", "payment": None}


def set_mandate_status(agent_id, status):
    with store.transaction():
        scope = mandate.get_mandate(identifier(agent_id))
        if scope is None:
            raise ServiceError("unknown_agent", 404)
        scope.status = status
        store.put("mandates", agent_id, scope)
        audit.append("human", "mandate_" + status, {"agent_id": agent_id})
        return {"mandate": scope.model_dump(mode="json")}
