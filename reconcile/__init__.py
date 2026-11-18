"""Reconcile: prove the right amount reached the right account. Lane C.

verify_settlement(decision_id) checks one decision against its settlement
records and raises the six exception types in contracts/schemas.py.
reconcile_all() runs every decision plus the orphan scan, for the dashboard.

Settlement records come from reconcile.settlements.get_settlements(); lane B
swaps in the gateway with reconcile.settlements.set_source(fn).
"""
from typing import List

import store
from contracts.schemas import ReconResult

from .match import check_decision, orphans
from .settlements import get_settlements, set_source  # noqa: F401

__all__ = ["verify_settlement", "reconcile_all", "set_source", "get_settlements"]


def verify_settlement(decision_id: str) -> ReconResult:
    result = check_decision(decision_id)
    return store.put("recon", decision_id, result)


def reconcile_all() -> List[ReconResult]:
    """Every decision that moved or should have moved money, plus orphans."""
    settlements = get_settlements()
    results = []
    for d in store.all("decisions"):
        has_money = any(s.get("decision_id") == d.decision_id for s in settlements) or any(
            p.decision_id == d.decision_id for p in store.all("payments"))
        if d.outcome == "allow" or has_money or store.get("approvals", d.decision_id) == "approve":
            results.append(store.put("recon", d.decision_id, check_decision(d.decision_id, settlements)))
    return results + orphans(settlements)
