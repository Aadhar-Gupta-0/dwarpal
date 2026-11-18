"""Know: is the payee the vendor we already know, unchanged? Lane C.

Deterministic, no model. Steps (SOP 5.3):
  1. Resolve the vendor by fuzzy-matching the invoice's vendor name.
  2. Lookalike check on the name and the sender domain.
  3. Compare the printed account and bank code with the vendor's accounts on file.
  4. For a proposed new account, check the bank-registered holder name (MOCKED).
  5. Summarise the vendor's payment history.

pay_to is always a vendor-master account, never the account printed on the
invoice. Reasons come from REASON_TEXT only.
"""
from typing import Optional

import store
from contracts.schemas import AccountRef, Invoice, PayeeResult, reason

from . import master
from .history import summarise
from .lookalike import name_score
from .resolve import MATCH_THRESHOLD, resolve
from .validate import ACCOUNT_VALIDATION_MOCKED, validate_account, validate_account_detail  # noqa: F401

__all__ = ["verify_payee", "validate_account", "validate_account_detail", "ACCOUNT_VALIDATION_MOCKED"]


def _master_ref(vendor_id: str, matching: Optional[dict] = None) -> Optional[AccountRef]:
    accounts = master.accounts_for(vendor_id)
    if not accounts:
        return None
    acc = matching or max(accounts, key=lambda a: a.get("verified_at") or "")
    return AccountRef(account_id=acc["account_id"], vendor_id=vendor_id, source=acc["source"])


def _matching_account(vendor_id: str, account_no: str, bank_code: str) -> Optional[dict]:
    no, code = master.norm_account(account_no), master.norm_account(bank_code)
    for acc in master.accounts_for(vendor_id):
        if master.norm_account(acc["account_no"]) == no and master.norm_account(acc["bank_code"]) == code:
            return acc
    return None


def verify_payee(invoice: Invoice) -> PayeeResult:
    res = resolve(invoice.vendor_name.value, invoice.sender_domain.value)
    printed_no, printed_code = invoice.bank_account.value, invoice.bank_code.value
    no_account_printed = not master.norm_account(printed_no)

    if res.kind == "unknown":
        result = PayeeResult(invoice_id=invoice.invoice_id, status="new_vendor", vendor_id=None,
                             account_matches_master=False, reasons=[reason("new_vendor")])
        return store.put("payee", invoice.invoice_id, result)

    vendor_id = res.vendor_id
    matching = _matching_account(vendor_id, printed_no, printed_code)
    matches = no_account_printed or matching is not None
    history = summarise(vendor_id)

    if res.kind == "lookalike":
        # Imitating a known vendor: block upstream, and offer nothing to pay.
        result = PayeeResult(invoice_id=invoice.invoice_id, status="lookalike", vendor_id=vendor_id,
                             account_matches_master=matches, reasons=[reason("lookalike")],
                             history=history, pay_to=None)
        return store.put("payee", invoice.invoice_id, result)

    pay_to = _master_ref(vendor_id, matching)
    if matches:
        status, reasons = "known_unchanged", []
    else:
        status, reasons = "bank_change", [reason("bank_change")]
        holder = validate_account(printed_no, printed_code)
        legal = master.vendor(vendor_id)["legal_name"]
        if holder is not None and name_score(holder, legal) < MATCH_THRESHOLD:
            status = "name_mismatch"
            reasons.append(reason("name_mismatch"))

    result = PayeeResult(invoice_id=invoice.invoice_id, status=status, vendor_id=vendor_id,
                         account_matches_master=matches, reasons=reasons, history=history, pay_to=pay_to)
    return store.put("payee", invoice.invoice_id, result)
