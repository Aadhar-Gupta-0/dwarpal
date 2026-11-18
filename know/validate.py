"""Account-holder validation (penny drop). MOCKED.

The real version calls an account-validation API in test mode and returns the
bank-registered holder name. Until one is confirmed working, this is a mock:
it knows only the vendor-master accounts plus any holder registered with
register_mock_holder() (tests and the arena use that). For any other account
it returns None, meaning "could not verify", never a made-up name.

Say on stage that this is mocked. The dashboard can read ACCOUNT_VALIDATION_MOCKED
or the "mocked" flag from validate_account_detail().
"""
from typing import Optional

from . import master

ACCOUNT_VALIDATION_MOCKED = True

_extra_holders = {}


def _key(account_no, bank_code):
    return master.norm_account(account_no), master.norm_account(bank_code)


def register_mock_holder(account_no: str, bank_code: str, holder_name: str) -> None:
    """MOCKED registry entry: what the bank would say owns this account."""
    _extra_holders[_key(account_no, bank_code)] = holder_name


def clear_mock_holders() -> None:
    _extra_holders.clear()


def validate_account(account_no: str, bank_code: str) -> Optional[str]:
    """MOCKED. Return the bank-registered holder name, or None if unknown."""
    key = _key(account_no, bank_code)
    if key in _extra_holders:
        return _extra_holders[key]
    for acc in master.seed()["vendor_accounts"]:
        if _key(acc["account_no"], acc["bank_code"]) == key:
            return acc["holder_name"]
    return None


def validate_account_detail(account_no: str, bank_code: str) -> dict:
    """Same lookup, with the flags the dashboard shows next to the result."""
    holder = validate_account(account_no, bank_code)
    return {"holder_name": holder, "verified": holder is not None, "mocked": ACCOUNT_VALIDATION_MOCKED}
