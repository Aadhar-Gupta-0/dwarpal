"""Test-mode gateway boundary. Default: explicitly mocked, no network calls."""
import hashlib
import os
import re
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from pathlib import Path

import httpx
from dotenv import load_dotenv


class GatewayError(RuntimeError):
    pass


LIVE_PREFIXES = ("rzp_live_", "sk_live_", "rk_live_", "pk_live_")
GAITWAY_LIVE_PREFIX = "gw_live_"


def _inr_per_usd():
    """TEST-ONLY stand-in: a fixed rupee-per-dollar rate from GAITWAY_INR_PER_USD.
    Not a real FX rate. Replace with a signed conversion partner before live use."""
    try:
        rate = Decimal(os.environ.get("GAITWAY_INR_PER_USD", ""))
    except InvalidOperation:
        return None
    return rate if rate.is_finite() and rate > 0 else None


def validate_config():
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
    for name, value in os.environ.items():
        if any(part in name.upper() for part in ("KEY", "TOKEN", "SECRET")) and any(
                prefix in value for prefix in LIVE_PREFIXES):
            raise RuntimeError("Live payment keys are forbidden")
        # A Gaitway live key is refused in any setting, whatever its name.
        if GAITWAY_LIVE_PREFIX in value:
            raise RuntimeError("Live payment keys are forbidden")
    mode = os.environ.get("DWARPAL_GATEWAY", "mocked")
    if mode not in ("mocked", "razorpay_test", "gaitway"):
        raise RuntimeError("Unsupported gateway mode")
    if mode == "razorpay_test":
        if not os.environ.get("RAZORPAY_KEY_ID", "").startswith("rzp_test_"):
            raise RuntimeError("Razorpay requires a test key")
        if not os.environ.get("RAZORPAY_KEY_SECRET") or not os.environ.get("RAZORPAYX_ACCOUNT_NUMBER"):
            raise RuntimeError("RazorpayX test credentials and funding account are required")
    if mode == "gaitway":
        if not os.environ.get("GAITWAY_API_BASE"):
            raise RuntimeError("Gaitway requires GAITWAY_API_BASE")
        if not os.environ.get("GAITWAY_AGENT_KEY", "").startswith("gw_test_agt_"):
            raise RuntimeError("Gaitway requires a test agent key (gw_test_agt_...)")
        if _inr_per_usd() is None:
            raise RuntimeError("Gaitway requires a positive GAITWAY_INR_PER_USD test rate")
    return mode


def inr_to_micros(amount):
    """Rupees -> whole US-dollar micros at the TEST-ONLY fixed rate, rounded down."""
    rate = _inr_per_usd()
    return int((amount * Decimal(1_000_000) / rate).to_integral_value(rounding=ROUND_FLOOR))


def _gaitway_client():
    return httpx.Client(timeout=15)


def _gaitway_payout(account, amount, currency, idempotency_key):
    seller_id = account.get("gaitway_seller_id")
    if not seller_id or not re.fullmatch(r"sel_[0-9a-z]{24}", seller_id):
        raise GatewayError("This vendor account has no Gaitway seller")
    micros = inr_to_micros(amount)
    if micros <= 0:
        raise GatewayError("Invalid payment amount or currency")
    body = {"sellerId": seller_id, "amountMicros": str(micros), "reference": idempotency_key}
    url = os.environ["GAITWAY_API_BASE"].rstrip("/") + "/v1/transfers"
    try:
        with _gaitway_client() as client:
            response = client.post(url, json=body, headers={
                "Authorization": "Bearer " + os.environ["GAITWAY_AGENT_KEY"],
                "Idempotency-Key": idempotency_key})
        response.raise_for_status()
        charge = response.json()["charge"]
        if (not re.fullmatch(r"chg_[0-9a-z]{24}", charge.get("id", "")) or
                charge.get("amountMicros") != str(micros) or charge.get("sellerId") != seller_id):
            raise GatewayError("Invalid test gateway response")
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        # Gateway error bodies can contain details we must not surface.
        raise GatewayError("Test gateway request failed; retry with the same invoice") from None
    return {"id": charge["id"], "status": "processed", "mode": "gaitway", "amount": str(amount),
            "currency": currency, "account_id": account["account_id"]}


def create_payout(account, amount, currency, idempotency_key):
    mode = validate_config()
    if amount <= 0 or not amount.is_finite() or currency != "INR" or amount * 100 != (amount * 100).to_integral_value():
        raise GatewayError("Invalid payment amount or currency")
    if mode == "mocked":
        return {"id": "mocked_" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:24],
                "status": "processed", "mode": "mocked", "amount": str(amount),
                "currency": currency, "account_id": account["account_id"]}
    if mode == "gaitway":
        return _gaitway_payout(account, amount, currency, idempotency_key)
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
