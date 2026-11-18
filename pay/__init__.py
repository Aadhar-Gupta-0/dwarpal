"""Pay: execute exactly what the decision engine released, once. Lane B.

STUB: fabricates a gateway reference. Real version: gateway TEST MODE only;
refuse to start on a live key. The three checks below are real and must stay.
"""
import store
from contracts.schemas import Payment


def execute(decision_id: str) -> Payment:
    decision = store.get("decisions", decision_id)
    if decision is None:
        raise ValueError("unknown decision %s" % decision_id)
    approved = store.get("approvals", decision_id) == "approve"
    if not (decision.outcome == "allow" or (decision.outcome == "hold" and approved)):
        raise PermissionError("decision %s is %s; nothing to pay" % (decision_id, decision.outcome))
    if decision.pay_to is None or decision.pay_to.source == "document":
        raise PermissionError("refusing to pay an account that did not come from the vendor master")
    key = "idem_" + decision.invoice_id
    existing = store.get("payments", key)
    if existing:                      # a retry never pays twice
        return existing
    payment = Payment(payment_id="pay_" + decision.invoice_id[4:], decision_id=decision_id,
                      account_id=decision.pay_to.account_id, amount=decision.amount, currency=decision.currency,
                      gateway_ref="test_gw_" + decision.invoice_id[4:], idempotency_key=key, status="settled")
    return store.put("payments", key, payment)
