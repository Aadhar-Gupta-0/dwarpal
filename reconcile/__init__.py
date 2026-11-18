"""Reconcile: prove the right amount reached the right account. Lane C.

STUB: returns the canned ReconResult. Real version: match gateway record,
bank entry, invoice and ledger; raise the six exception types.
"""
from _canned import canned
from contracts.schemas import ReconResult


def verify_settlement(decision_id: str) -> ReconResult:
    return ReconResult.model_validate(canned("recon", decision_id))
