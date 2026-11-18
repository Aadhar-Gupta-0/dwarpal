"""Execute a released decision once, using verified master data only."""
import hashlib

import audit
import mandate
import store
from contracts.schemas import Payment
from . import gateway


def execute(decision_id: str) -> Payment:
    gateway.validate_config()
    with store.transaction():
        decision = store.get("decisions", decision_id)
        if decision is None:
            raise ValueError("Unknown decision")
        approved = store.get("approvals", decision_id) == "approve"
        if not (decision.outcome == "allow" or (decision.outcome == "hold" and approved)):
            raise PermissionError("Decision is not released for payment")
        if not mandate.active(decision.agent_id):
            raise PermissionError("The agent mandate is inactive")
        if decision.pay_to is None or decision.pay_to.source not in ("vendor_master", "human"):
            raise PermissionError("Refusing an untrusted payment destination")
        account = store.get("vendor_accounts", decision.pay_to.account_id)
        if (not account or account.get("source") not in ("vendor_master", "human") or
                account.get("vendor_id") != decision.pay_to.vendor_id or not account.get("verified_at")):
            raise PermissionError("Destination is not a verified vendor account")
        invoice = store.get("invoices", decision.invoice_id)
        if invoice is None or invoice.amount.value != decision.amount or invoice.currency.value != decision.currency or invoice.vendor_id != account["vendor_id"]:
            raise PermissionError("Decision does not match the verified invoice")
        key = "idem_" + decision.invoice_id
        if len(key) > 36:
            key = "idem_" + hashlib.sha256(decision.invoice_id.encode()).hexdigest()[:30]
        existing = store.get("payments", key)
        if existing:
            return existing
        # The provider also receives the stable idempotency key, so a process
        # crash after the HTTP request cannot create a second payout on retry.
        result = gateway.create_payout(account, decision.amount, decision.currency, key)
        status = "settled" if result["status"] == "processed" else "failed" if result["status"] in ("failed", "reversed", "cancelled", "rejected") else "created"
        payment = Payment(payment_id="pay_" + decision.invoice_id[4:], decision_id=decision_id,
                          account_id=account["account_id"], amount=decision.amount, currency=decision.currency,
                          gateway_ref=result["id"], idempotency_key=key, status=status)
        store.put("gateway_results", key, result)
        store.put("payments", key, payment)
        store.put("payment_times", key, mandate.now())
        audit.append("pay", "payment_executed", {"decision_id": decision_id, "payment_id": payment.payment_id,
                                                 "gateway_ref": payment.gateway_ref, "gateway": result["mode"]})
        return payment
