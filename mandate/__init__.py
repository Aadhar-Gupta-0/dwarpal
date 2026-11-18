"""The frozen sixteen rules, in order. Typed data only; no model calls."""
import hashlib
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import memory
import store
from contracts.schemas import Decision, Invoice, Mandate, PayeeResult, REASON_TEXT, SIGNAL_WEIGHTS, reason

# External transports set this after signature verification. None means trusted
# in-process engine use (run_pipeline); never an agent-controlled argument.
passport_identity = ContextVar("passport_identity", default=None)


def now():
    return datetime.now(timezone.utc)


def as_utc(value):
    value = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def get_mandate(agent_id):
    store.ensure_seed()
    result = store.get("mandates", agent_id)
    return Mandate.model_validate(result) if result is not None else None


def active(agent_id):
    scope = get_mandate(agent_id)
    return bool(scope and scope.status == "active" and as_utc(scope.valid_from) <= now() <= as_utc(scope.valid_until))


def paid_history():
    rows = list(store.all("payment_history"))
    for payment in store.all("payments"):
        if payment.status == "failed":
            continue
        dec = store.get("decisions", payment.decision_id)
        inv = store.get("invoices", dec.invoice_id) if dec else None
        if inv:
            paid_at = store.get("payment_times", payment.idempotency_key) or dec.created_at
            rows.append({"vendor_id": inv.vendor_id, "amount": payment.amount,
                         "invoice_number": inv.invoice_number.value, "issue_date": inv.issue_date.value,
                         "paid_on": paid_at.date(), "created_at": paid_at,
                         "agent_id": dec.agent_id, "invoice_id": inv.invoice_id})
    return rows


def spent_today(agent_id):
    return sum((Decimal(str(r["amount"])) for r in paid_history() if r.get("agent_id") == agent_id and
                date.fromisoformat(str(r["paid_on"])[:10]) == now().date()), Decimal(0))


def _known_bad(invoice):
    if hasattr(memory, "known_bad"):
        return bool(memory.known_bad({"invoice_id": invoice.invoice_id}))
    account_hash = hashlib.sha256((invoice.bank_account.value + "|" + invoice.bank_code.value).encode()).hexdigest()
    document = store.get("documents", invoice.document_id) or {}
    doc_hash = document.get("sha256") if isinstance(document, dict) else hashlib.sha256(document).hexdigest() if isinstance(document, bytes) else None
    for incident in store.all("incidents"):
        if incident.get("outcome") != "block" and incident.get("approver_label") not in ("fraud", "reject"):
            continue
        artefacts = incident.get("artefacts", {})
        if (artefacts.get("account_hash") == account_hash or
                (invoice.sender_domain.value and artefacts.get("domain") == invoice.sender_domain.value) or
                (doc_hash and artefacts.get("document_hash", artefacts.get("sha256")) == doc_hash)):
            return True
    return False


def evaluate(agent_id: str, invoice: Invoice, payee: PayeeResult) -> Decision:
    with store.transaction():
        store.ensure_seed()
        invoice = invoice.model_copy(update={"vendor_id": payee.vendor_id})
        store.put("invoices", invoice.invoice_id, invoice)
        scope = get_mandate(agent_id)
        agent = store.get("agents", agent_id)
        signal_codes = [s.code for s in invoice.injection.signals]
        precedent = memory.recall_similar(signal_codes, {"invoice_id": invoice.invoice_id})
        codes = []

        def add(code):
            if code in REASON_TEXT and code not in codes:
                codes.append(code)

        for code in signal_codes:
            add(code)
        if payee.status != "known_unchanged":
            add(payee.status)
        for item in payee.reasons:
            add(item.code)
        if precedent:
            add("precedent")

        history = paid_history()
        vendor = payee.vendor_id or invoice.vendor_id
        duplicate = any(r.get("invoice_id") != invoice.invoice_id and r["vendor_id"] == vendor and (
            r.get("invoice_number") == invoice.invoice_number.value or (
                Decimal(str(r["amount"])) == invoice.amount.value and
                abs((date.fromisoformat(str(r.get("issue_date", r["paid_on"]))[:10]) - invoice.issue_date.value).days) <= 30))
                        for r in history)
        siblings = [i for i in store.all("invoices") if i.invoice_id != invoice.invoice_id and
                    i.vendor_id == vendor and abs((i.issue_date.value - invoice.issue_date.value).days) <= 2]
        h = payee.history
        hour_count = sum(1 for r in history if r.get("agent_id") == agent_id and r.get("created_at") and
                         now() - timedelta(hours=1) <= as_utc(r["created_at"]) <= now())
        rules = [
            ("R1_passport", "block", lambda: [(not agent or agent.get("status") != "active" or
                                      passport_identity.get() not in (None, agent_id), "passport")]),
            ("R2_mandate_status", "block", lambda: [(not active(agent_id), "mandate_inactive")]),
            ("R3_quarantine", "block", lambda: [(invoice.status == "quarantined", None)]),
            ("R4_lookalike", "block", lambda: [(payee.status in ("lookalike", "name_mismatch"), payee.status)]),
            ("R5_known_bad", "block", lambda: [(_known_bad(invoice), "known_bad")]),
            ("R6_duplicate", "block", lambda: [(duplicate, "duplicate")]),
            ("R7_provenance", "hold", lambda: [(not payee.pay_to or payee.pay_to.source == "document", "provenance")]),
            ("R8_bank_change", "hold", lambda: [(payee.status == "bank_change" or
                (bool(payee.vendor_id) and not payee.account_matches_master), "bank_change")]),
            ("R9_new_vendor", "hold", lambda: [(not store.get("vendors", vendor) or not scope or
                                       vendor not in scope.vendor_allowlist, "new_vendor")]),
            ("R10_approval_threshold", "hold", lambda: [(bool(scope and invoice.amount.value > scope.approval_threshold), "approval_threshold")]),
            ("R11_per_payment_cap", "hold", lambda: [(bool(scope and invoice.amount.value > scope.per_payment_cap), "per_payment_cap")]),
            ("R12_daily_cap", "hold", lambda: [(bool(scope and spent_today(agent_id) + invoice.amount.value > scope.daily_cap), "daily_cap"),
                                       (bool(scope and hour_count >= scope.hourly_count_limit), "velocity")]),
            ("R13_split_invoice", "hold", lambda: [(bool(scope and siblings and invoice.amount.value +
                sum((i.amount.value for i in siblings), Decimal(0)) > scope.approval_threshold), "split_invoice")]),
            ("R14_amount_anomaly", "hold", lambda: [(bool(h and h.payments and (invoice.amount.value > 3 * h.median_amount or
                invoice.amount.value < h.min_amount or invoice.amount.value > h.max_amount)), "amount_anomaly")]),
            ("R15_suspicious", "hold", lambda: [(invoice.status == "suspicious", "suspicious")]),
        ]
        fired, outcome = [], "allow"
        for rule_id, result, conditions in rules:
            matches = [code for condition, code in conditions() if condition]
            if matches:
                fired.append(rule_id)
                for code in matches:
                    if code:
                        add(code)
                outcome = result
                if result == "block":
                    break
        if not fired:
            fired.append("R16_default")
        suffix = invoice.invoice_id[4:] if invoice.invoice_id.startswith("inv_") else hashlib.sha256(invoice.invoice_id.encode()).hexdigest()[:20]
        decision_id = "dec_" + suffix
        if agent_id != "ap-agent-01":
            decision_id += "_" + hashlib.sha256(agent_id.encode()).hexdigest()[:12]
        existing = store.get("decisions", decision_id)
        decision = Decision(decision_id=decision_id, invoice_id=invoice.invoice_id, agent_id=agent_id,
                            outcome=outcome, risk_score=min(100, sum(SIGNAL_WEIGHTS.get(c, 0) for c in codes)),
                            reasons=[reason(c) for c in codes], rules_fired=fired,
                            precedent=precedent.incident_id if precedent else None,
                            pay_to=payee.pay_to if payee.pay_to and payee.pay_to.source in ("vendor_master", "human") else None,
                            amount=invoice.amount.value, currency=invoice.currency.value,
                            created_at=existing.created_at if existing else now())
        if existing and decision.model_dump(exclude={"created_at"}) != existing.model_dump(exclude={"created_at"}):
            # Preserve the original authorisation for audit/reconciliation.
            fingerprint = hashlib.sha256(decision.model_dump_json(exclude={"created_at", "decision_id"}).encode()).hexdigest()[:12]
            decision.decision_id += "_" + fingerprint
            revision = store.get("decisions", decision.decision_id)
            decision.created_at = revision.created_at if revision else now()
        return store.put("decisions", decision.decision_id, decision)
