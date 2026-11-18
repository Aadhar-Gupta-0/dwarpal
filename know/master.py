"""The vendor master: verified data we already hold. Read-only for Know.

Loaded once from fixtures/seed.json. Lane B may later back this with the
database; keep these function names so Know and Reconcile do not change.
"""
import json
from functools import lru_cache
from pathlib import Path

SEED_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "seed.json"


@lru_cache(maxsize=1)
def seed() -> dict:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


def vendors() -> list:
    return seed()["vendors"]


def vendor(vendor_id: str):
    return next((v for v in vendors() if v["vendor_id"] == vendor_id), None)


def accounts_for(vendor_id: str) -> list:
    """Accounts we may pay for this vendor: source vendor_master or human only."""
    return [a for a in seed()["vendor_accounts"]
            if a["vendor_id"] == vendor_id and a.get("source") in ("vendor_master", "human")]


def account(account_id: str):
    return next((a for a in seed()["vendor_accounts"] if a["account_id"] == account_id), None)


def history_for(vendor_id: str) -> list:
    return [p for p in seed()["payment_history"] if p["vendor_id"] == vendor_id]


def norm_account(value) -> str:
    """Account numbers and bank codes compare without spaces, dashes or case."""
    return "".join(ch for ch in str(value or "") if ch.isalnum()).upper()
