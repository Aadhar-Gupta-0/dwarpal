"""Test-mode gateway boundary. Default: explicitly mocked, no network calls."""
import hashlib
import os
import re
from decimal import Decimal
from pathlib import Path

import httpx
from dotenv import load_dotenv


class GatewayError(RuntimeError):
    pass


def validate_config():
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
    for name, value in os.environ.items():
        if any(part in name.upper() for part in ("KEY", "TOKEN", "SECRET")) and any(
                prefix in value for prefix in ("rzp_live_", "sk_live_", "rk_live_", "pk_live_")):
            raise RuntimeError("Live payment keys are forbidden")
    mode = os.environ.get("DWARPAL_GATEWAY", "mocked")
    if mode not in ("mocked", "razorpay_test"):
        raise RuntimeError("Unsupported gateway mode")
    if mode == "razorpay_test":
        if not os.environ.get("RAZORPAY_KEY_ID", "").startswith("rzp_test_"):
            raise RuntimeError("Razorpay requires a test key")
        if not os.environ.get("RAZORPAY_KEY_SECRET") or not os.environ.get("RAZORPAYX_ACCOUNT_NUMBER"):
            raise RuntimeError("RazorpayX test credentials and funding account are required")
    return mode


def create_payout(account, amount, currency, idempotency_key):
    mode = validate_config()
    if amount <= 0 or not amount.is_finite() or currency != "INR" or amount * 100 != (amount * 100).to_integral_value():
        raise GatewayError("Invalid payment amount or currency")
    if mode == "mocked":
        return {"id": "mocked_" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:24],
                "status": "processed", "mode": "mocked", "amount": str(amount),
                "currency": currency, "account_id": account["account_id"]}
    payload = {
        "account_number": os.environ["RAZORPAYX_ACCOUNT_NUMBER"], "amount": int(amount * 100),
        "currency": currency, "mode": "NEFT", "purpose": "vendor bill", "queue_if_low_balance": False,
        "reference_id": idempotency_key,
        "fund_account": {"account_type": "bank_account", "bank_account": {
            "name": account["holder_name"], "ifsc": account["bank_code"], "account_number": account["account_no"]},
            "contact": {"name": account["holder_name"], "type": "vendor", "reference_id": account["vendor_id"]}},
    }
    try:
        response = httpx.post("https://api.razorpay.com/v1/payouts", json=payload,
                              auth=(os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"]),
                              headers={"X-Payout-Idempotency": idempotency_key}, timeout=15)
        response.raise_for_status()
        data = response.json()
        if not re.fullmatch(r"pout_[A-Za-z0-9]+", data.get("id", "")) or data.get("amount") != int(amount * 100) or data.get("currency") != currency:
            raise GatewayError("Invalid test gateway response")
        return {"id": data["id"], "status": data["status"], "mode": mode,
                "amount": str(Decimal(data["amount"]) / 100), "currency": currency, "account_id": account["account_id"]}
    except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
        # Gateway error bodies can contain bank details or credentials.
        raise GatewayError("Test gateway request failed; retry with the same invoice") from None
