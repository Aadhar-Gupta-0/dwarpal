"""Fraud memory, built on Company Brain. Lane C.

STUB: returns the canned Precedent for the poisoned fixture only.
Real version: an adapter over Company Brain (memory/brain_adapter.py, to write).
"""
from typing import Optional

from _canned import CANNED
from contracts.schemas import Decision, Precedent

_recorded = []


def recall_similar(signals: list, artefacts: dict) -> Optional[Precedent]:
    hit = CANNED["precedent"].get(artefacts.get("invoice_id", ""))
    return Precedent.model_validate(hit) if hit else None


def record(decision: Decision, label: Optional[str] = None) -> str:
    _recorded.append((decision.decision_id, label))
    return "inc_stub_%04d" % len(_recorded)
