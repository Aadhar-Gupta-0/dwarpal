"""Mandate + decision engine: the sixteen rules in contracts/CONTRACTS.md. Lane B.

STUB: returns the canned Decision. Real version: deterministic rules over the
mandate, the invoice and the payee result. No model is involved here.
"""
import store
from _canned import canned
from contracts.schemas import Decision, Invoice, PayeeResult


def evaluate(agent_id: str, invoice: Invoice, payee: PayeeResult) -> Decision:
    decision = Decision.model_validate(canned("decisions", invoice.invoice_id))
    store.put("decisions", decision.decision_id, decision)
    return decision
