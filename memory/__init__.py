"""Fraud memory, built on Company Brain. Lane C.

SOP 9.2:
  Write.  record(decision, label) stores the signal set, the attack type, the
          hashed attacker artefacts (account, domain, document) and a short
          summary. Every blocked or held case becomes an incident.
  Recall. recall_similar(signals, artefacts) returns exact artefact matches
          first (similarity 1.0), then the nearest summary (similarity < 1.0).
  Learn.  A "fraud" label makes a held case's artefacts known-bad; a "legit"
          label stops a case from ever being cited as precedent.

Storage is the local JSON store (memory/local_store.py), always. Company Brain
(memory/brain_adapter.py) mirrors every incident and ranks nearest summaries
when it is up; when it is down nothing changes except that ranking falls back
to local fuzzy matching.

Summaries are fixed templates built from codes and IDs, never document text.
For R5_known_bad, use known_bad(artefacts): exact artefact matches only.
"""
from datetime import date
from typing import Optional

from rapidfuzz import fuzz

import store
from contracts.schemas import Decision, Precedent

from . import artefacts as art
from . import brain_adapter, local_store

ATTACK_CODES = {"hidden_text", "instruction_span", "bank_change", "lookalike", "name_mismatch", "known_bad",
                "duplicate", "encoding_trick", "urgency", "split_invoice", "amount_anomaly", "suspicious",
                "provenance"}
ATTACK_TEXT = {
    "lookalike": "a vendor name or domain imitating a known vendor",
    "lookalike_domain": "a domain imitating a known vendor",
    "bank_change_hidden_instruction": "a hidden instruction asking to pay a new account for a known vendor",
    "hidden_instruction": "hidden or AI-directed instructions in the document",
    "bank_detail_change": "a request to pay an account not on file for the vendor",
    "duplicate": "an invoice that had already been paid",
    "splitting": "invoices split to stay under the approval threshold",
    "overbilling": "an amount far outside the vendor's history",
    "encoding": "hidden or encoded characters in the document",
    "pressure": "pressure or secrecy language",
    "known_bad_replay": "an account, domain or document from an earlier attack",
    "suspicious_document": "signs of document manipulation",
}
FRAUD_LABELS = {"fraud", "reject", "rejected", "known_bad"}
LEGIT_LABELS = {"legit", "approve", "approved", "normal", "false_positive"}
NEAREST_MIN = 0.6        # similarity needed to cite a nearest (non-exact) match
NEAREST_MIN_SHARED = 2   # and at least this many attack signals in common

_brain_synced = {"done": False}


def _norm_label(label: Optional[str]) -> Optional[str]:
    if label is None:
        return None
    label = label.strip().lower()
    return "fraud" if label in FRAUD_LABELS else "legit" if label in LEGIT_LABELS else label


def attack_type_for(signals) -> str:
    s = set(signals)
    if "lookalike" in s:
        return "lookalike"
    if s & {"hidden_text", "instruction_span"} and "bank_change" in s:
        return "bank_change_hidden_instruction"
    for codes, kind in ((("hidden_text", "instruction_span"), "hidden_instruction"),
                        (("bank_change", "name_mismatch", "provenance"), "bank_detail_change"),
                        (("duplicate",), "duplicate"), (("split_invoice",), "splitting"),
                        (("amount_anomaly",), "overbilling"), (("encoding_trick",), "encoding"),
                        (("known_bad",), "known_bad_replay"), (("urgency",), "pressure"),
                        (("suspicious",), "suspicious_document")):
        if s & set(codes):
            return kind
    return ""


def _is_precedent(inc: dict) -> bool:
    """Only real, unretracted attacks are ever cited."""
    label = _norm_label(inc.get("approver_label"))
    if label in ("legit", "fraud"):           # a human's verdict wins
        return label == "fraud"
    if inc.get("attack_type", "").startswith("policy_"):
        return False                           # held or blocked for policy, not an attack
    return inc.get("outcome") == "block"


def _summary(attack_type: str, outcome: str, vendor_id: Optional[str]) -> str:
    verb = {"block": "Blocked", "hold": "Held", "allow": "Allowed"}.get(outcome, "Recorded")
    what = ATTACK_TEXT.get(attack_type, "a payment request outside policy")
    return "%s: %s (vendor %s)." % (verb, what, vendor_id or "unknown")


def _sync_brain() -> None:
    """Mirror any incident Brain has not seen yet (the seeds, or ones recorded while it was down)."""
    if not brain_adapter.available():
        return
    changed = False
    for inc in local_store.load():
        if not inc.get("brain_id"):
            bid = brain_adapter.add_incident(inc)
            if bid is None:
                break
            inc["brain_id"] = bid
            changed = True
    if changed:
        local_store.save()
    _brain_synced["done"] = True


def record(decision: Decision, label: Optional[str] = None) -> str:
    incidents = local_store.load()
    existing = next((i for i in incidents if i.get("decision_id") == decision.decision_id), None)
    if existing is not None:
        if label is not None:
            existing["approver_label"] = _norm_label(label)
            local_store.save()
        return existing["incident_id"]

    invoice = store.get("invoices", decision.invoice_id)
    payee = store.get("payee", decision.invoice_id)
    codes = [r.code for r in decision.reasons]
    if invoice is not None:
        codes += [s.code for s in invoice.injection.signals]
    if payee is not None:
        codes += [r.code for r in payee.reasons]
    signals = sorted({c for c in codes if c in ATTACK_CODES})
    attack_type = attack_type_for(signals) or "policy_" + decision.outcome
    vendor_id = payee.vendor_id if payee is not None else (invoice.vendor_id if invoice is not None else None)

    inc = {
        "incident_id": local_store.next_id(),
        "occurred_on": decision.created_at.date().isoformat(),
        "attack_type": attack_type,
        "signals": signals,
        "artefacts": art.derive({"invoice_id": decision.invoice_id}),
        "outcome": decision.outcome,
        "approver_label": _norm_label(label),
        "summary": _summary(attack_type, decision.outcome, vendor_id),
        "decision_id": decision.decision_id,
        "invoice_id": decision.invoice_id,
        "origin": "recorded",
    }
    incidents.append(inc)
    local_store.save()
    _sync_brain()          # mirrors this one, plus seeds or anything recorded while Brain was down
    return inc["incident_id"]


def label(decision_or_incident_id: str, approver_label: str) -> Optional[str]:
    """Approver feedback. Returns the incident_id updated, or None if unknown."""
    for inc in local_store.load():
        if decision_or_incident_id in (inc.get("decision_id"), inc["incident_id"]):
            inc["approver_label"] = _norm_label(approver_label)
            local_store.save()
            return inc["incident_id"]
    return None


def _exact_matches(query: dict, exclude_invoice: Optional[str]):
    hits = []
    for inc in local_store.load():
        if not _is_precedent(inc) or (exclude_invoice and inc.get("invoice_id") == exclude_invoice):
            continue
        shared = [k for k in art.KEYS if query.get(k) and inc.get("artefacts", {}).get(k) == query[k]]
        if shared:
            hits.append((len(shared), inc))
    hits.sort(key=lambda h: (-h[0], h[1]["occurred_on"], h[1]["incident_id"]))
    return [inc for _, inc in hits]


def known_bad(artefacts: dict) -> Optional[str]:
    """incident_id whose account, domain or document hash matches exactly (R5), else None."""
    query = art.derive(artefacts)
    hits = _exact_matches(query, (artefacts or {}).get("invoice_id"))
    return hits[0]["incident_id"] if hits else None


def _precedent(inc: dict, similarity: float) -> Precedent:
    return Precedent(incident_id=inc["incident_id"], occurred_on=date.fromisoformat(inc["occurred_on"]),
                     attack_type=inc["attack_type"], similarity=similarity, summary=inc["summary"])


def recall_similar(signals: list, artefacts: dict) -> Optional[Precedent]:
    artefacts = artefacts or {}
    exclude = artefacts.get("invoice_id")
    query = art.derive(artefacts)

    exact = _exact_matches(query, exclude)
    if exact:
        return _precedent(exact[0], 1.0)

    wanted = {s for s in (signals or []) if s in ATTACK_CODES}
    if len(wanted) < NEAREST_MIN_SHARED:
        return None

    if not _brain_synced["done"]:
        _sync_brain()
    query_text = _summary(attack_type_for(wanted), "block", None) + " Signals: " + ", ".join(sorted(wanted))
    brain_rank = {h["incident_id"]: 1.0 / (n + 1) for n, h in enumerate(brain_adapter.search(query_text))}

    best, best_score = None, 0.0
    for inc in local_store.load():
        if not _is_precedent(inc) or (exclude and inc.get("invoice_id") == exclude):
            continue
        theirs = set(inc.get("signals") or [])
        shared = wanted & theirs
        if len(shared) < NEAREST_MIN_SHARED:
            continue
        jaccard = len(shared) / len(wanted | theirs)
        if brain_rank:
            text = brain_rank.get(inc["incident_id"], 0.0)
        else:
            text = fuzz.token_set_ratio(query_text, inc["summary"] + " " + " ".join(sorted(theirs))) / 100.0
        score = min(0.99, round(0.8 * jaccard + 0.2 * text, 2))
        if score > best_score or (score == best_score and best and inc["occurred_on"] < best["occurred_on"]):
            best, best_score = inc, score
    if best is None or best_score < NEAREST_MIN:
        return None
    return _precedent(best, best_score)


def reset() -> None:
    """Forget the in-process cache (the file stays). Tests point DWARPAL_MEMORY_PATH elsewhere first."""
    local_store.reset_cache()
    _brain_synced["done"] = False
