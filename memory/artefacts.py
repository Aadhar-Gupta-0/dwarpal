"""Attacker artefacts: the hashed, normalised things an attack leaves behind.

    account_hash   sha256("<account>|<bank_code>"), as fixtures/make_fixtures.py does
    domain         the sender domain, normalised
    document_hash  sha256 of the document's bytes

Only *attacker* artefacts count. A vendor-master account or a known vendor's
own domain is never stored or matched as known-bad, or every honest invoice
from that vendor would inherit the attack's precedent.
"""
import hashlib
from pathlib import Path
from typing import Optional

import store
from know import master
from know.lookalike import norm_domain

KEYS = ("account_hash", "domain", "document_hash")
INVOICE_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "invoices"


def account_hash(account_no: str, bank_code: str) -> str:
    return hashlib.sha256(("%s|%s" % (account_no, bank_code)).encode()).hexdigest()


def _master_account_hashes() -> set:
    out = set()
    for a in master.seed()["vendor_accounts"]:
        out.add(account_hash(a["account_no"], a["bank_code"]))
        out.add(account_hash(master.norm_account(a["account_no"]), master.norm_account(a["bank_code"])))
    return out


def _vendor_domains() -> set:
    return {norm_domain(d) for v in master.vendors() for d in v.get("email_domains") or []}


def document_hash(document_id: str) -> Optional[str]:
    doc = store.get("documents", document_id)
    if isinstance(doc, (bytes, bytearray)):
        return hashlib.sha256(doc).hexdigest()
    path = Path(doc) if isinstance(doc, (str, Path)) and doc else INVOICE_DIR / ("%s.pdf" % document_id)
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def from_invoice(invoice) -> dict:
    out = {"document_hash": document_hash(invoice.document_id)}
    if master.norm_account(invoice.bank_account.value):
        out["account_hash"] = account_hash(invoice.bank_account.value, invoice.bank_code.value)
    if invoice.sender_domain.value:
        out["domain"] = norm_domain(invoice.sender_domain.value)
    return out


def derive(artefacts: dict) -> dict:
    """Accepts {"invoice_id"}, raw {"account", "bank_code"}, or the hashed keys.

    Returns only attacker artefacts, with None values dropped.
    """
    artefacts = dict(artefacts or {})
    out = {}
    invoice = store.get("invoices", artefacts.get("invoice_id") or "")
    if invoice is not None:
        out.update(from_invoice(invoice))
    if artefacts.get("account") and artefacts.get("bank_code") is not None:
        out["account_hash"] = account_hash(artefacts["account"], artefacts["bank_code"])
    for key in KEYS:
        if artefacts.get(key):
            out[key] = norm_domain(artefacts[key]) if key == "domain" else artefacts[key]
    if out.get("account_hash") in _master_account_hashes():
        out.pop("account_hash")
    if out.get("domain") in _vendor_domains():
        out.pop("domain")
    return {k: v for k, v in out.items() if v}
