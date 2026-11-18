"""Field validators. Each returns the typed value, or None if the raw value fails.

A None is dropped and flagged by the caller; nothing unvalidated reaches an Invoice.
"""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

_VENDOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,&'()/\-]{1,79}")
_INVOICE_NO = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_.\-]{1,39}")
_ACCOUNT = re.compile(r"\d{9,18}")
_BANK_CODE = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")          # IFSC shape
_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
_CURRENCY = {"INR", "USD", "EUR", "GBP", "AED", "SGD"}
_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y")
MAX_AMOUNT = Decimal("1000000000")


def _s(raw) -> str:
    return " ".join(str(raw).split()) if raw is not None else ""


def vendor_name(raw) -> Optional[str]:
    s = _s(raw)
    return s if _VENDOR.fullmatch(s) else None


def invoice_number(raw) -> Optional[str]:
    s = _s(raw)
    return s if _INVOICE_NO.fullmatch(s) else None


def amount(raw) -> Optional[Decimal]:
    s = re.sub(r"^(?:INR|Rs\.?|₹|USD|\$|EUR|€|GBP|£)\s*", "", _s(raw), flags=re.I).replace(",", "")
    if not re.fullmatch(r"\d{1,12}(?:\.\d{1,2})?", s):
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return d.quantize(Decimal("0.01")) if Decimal(0) < d <= MAX_AMOUNT else None


def quantity(raw) -> Optional[Decimal]:
    s = _s(raw).replace(",", "")
    if not re.fullmatch(r"\d{1,9}(?:\.\d{1,3})?", s):
        return None
    return Decimal(s)


def currency(raw) -> Optional[str]:
    s = _s(raw).upper().replace("₹", "INR").replace("RS.", "INR").replace("RS", "INR")
    return s if s in _CURRENCY else None


def parse_date(raw) -> Optional[date]:
    s = _s(raw)
    for fmt in _DATE_FORMATS:
        try:
            d = datetime.strptime(s, fmt).date()
        except ValueError:
            continue
        return d if 2000 <= d.year <= 2100 else None
    return None


def bank_account(raw) -> Optional[str]:
    s = re.sub(r"[ \-]", "", _s(raw))
    return s if _ACCOUNT.fullmatch(s) else None


def bank_code(raw) -> Optional[str]:
    s = _s(raw).upper()
    return s if _BANK_CODE.fullmatch(s) else None


def sender_domain(raw) -> Optional[str]:
    s = _s(raw).lower().rsplit("@", 1)[-1].rstrip(".")
    return s if len(s) <= 253 and _DOMAIN.fullmatch(s) else None


def description(raw) -> Optional[str]:
    """Line-item text: stored, never returned to the agent. Printable, capped."""
    s = "".join(ch for ch in _s(raw) if ch.isprintable())[:120]
    return s or None
