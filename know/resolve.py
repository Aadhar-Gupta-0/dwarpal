"""Resolve the invoice's vendor against the vendor master, and spot imitations.

Works only from the invoice's typed fields (vendor_name, sender_domain). It
never trusts a vendor_id that arrived pre-filled on the invoice.
"""
from dataclasses import dataclass
from typing import Optional

from . import master
from .lookalike import domains_lookalike, name_score, names_equal, names_lookalike, norm_domain

MATCH_THRESHOLD = 90  # rapidfuzz score at or above this is a known vendor


@dataclass
class Resolution:
    vendor_id: Optional[str]      # the vendor matched or imitated
    kind: str                     # "known", "lookalike" or "unknown"
    via: str = ""                 # "name", "domain" or "name+domain", for lookalikes


def _names(v):
    return [v["legal_name"]] + list(v.get("aliases") or [])


def _domain_imitation(domain: str):
    """The vendor whose domain this one imitates, or None.

    A domain that exactly matches any vendor's domain is never an imitation.
    """
    d = norm_domain(domain)
    if not d:
        return None
    known = {norm_domain(x) for v in master.vendors() for x in v.get("email_domains") or []}
    if d in known:
        return None
    for v in master.vendors():
        if any(domains_lookalike(d, x) for x in v.get("email_domains") or []):
            return v["vendor_id"]
    return None


def resolve(vendor_name: str, sender_domain: str) -> Resolution:
    vendors = master.vendors()
    exact = next((v for v in vendors if any(names_equal(vendor_name, n) for n in _names(v))), None)
    imitated_domain = _domain_imitation(sender_domain)

    if exact is not None:
        if imitated_domain:
            return Resolution(imitated_domain, "lookalike", "domain")
        return Resolution(exact["vendor_id"], "known")

    name_imitation = next((v for v in vendors if any(names_lookalike(vendor_name, n) for n in _names(v))), None)
    if name_imitation is not None:
        via = "name+domain" if imitated_domain else "name"
        return Resolution(name_imitation["vendor_id"], "lookalike", via)

    best, best_score = None, 0.0
    for v in vendors:
        score = max(name_score(vendor_name, n) for n in _names(v))
        if score > best_score:
            best, best_score = v, score
    if best is not None and best_score >= MATCH_THRESHOLD:
        if imitated_domain:
            return Resolution(imitated_domain, "lookalike", "domain")
        return Resolution(best["vendor_id"], "known")

    if imitated_domain:
        return Resolution(imitated_domain, "lookalike", "domain")
    return Resolution(None, "unknown")
