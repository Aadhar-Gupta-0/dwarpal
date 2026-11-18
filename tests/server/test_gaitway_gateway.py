"""Gaitway as a Dwarpal payment rail (DWARPAL_GATEWAY=gaitway). No network: httpx.MockTransport."""
import json
from decimal import Decimal

import httpx
import pytest

from pay import gateway
from pay.gateway import GatewayError

ACCOUNT = {"account_id": "acc_v01", "vendor_id": "ven_0001", "holder_name": "Kaveri Logistics LLP",
           "gaitway_seller_id": "sel_" + "a" * 24}
CHARGE_ID = "chg_" + "b" * 24


@pytest.fixture
def gaitway_env(monkeypatch):
    for name in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAYX_ACCOUNT_NUMBER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DWARPAL_GATEWAY", "gaitway")
    monkeypatch.setenv("GAITWAY_API_BASE", "http://gaitway.test")
    monkeypatch.setenv("GAITWAY_AGENT_KEY", "gw_test_agt_" + "k" * 32)
    monkeypatch.setenv("GAITWAY_INR_PER_USD", "80")
    return monkeypatch


def install(monkeypatch, handler):
    seen = []

    def wrapped(request):
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(gateway, "_gaitway_client", lambda: httpx.Client(transport=httpx.MockTransport(wrapped)))
    return seen


def ok_handler(request):
    body = json.loads(request.content)
    return httpx.Response(200, json={"charge": {
        "id": CHARGE_ID, "credentialId": None, "mandateId": None, "sellerId": body["sellerId"],
        "agentId": "agt_" + "c" * 24, "amountMicros": body["amountMicros"], "feeMicros": "0",
        "refundedMicros": "0", "description": body.get("reference"), "createdAt": "2026-11-18T12:00:00Z"}})


# ---------------------------------------------------------------- validate_config

def test_validate_config_accepts_gaitway(gaitway_env):
    assert gateway.validate_config() == "gaitway"


@pytest.mark.parametrize("name,value", [
    ("GAITWAY_API_BASE", ""),
    ("GAITWAY_AGENT_KEY", "gw_test_biz_" + "k" * 32),
    ("GAITWAY_AGENT_KEY", ""),
    ("GAITWAY_INR_PER_USD", "0"),
    ("GAITWAY_INR_PER_USD", "-80"),
    ("GAITWAY_INR_PER_USD", "eighty"),
    ("GAITWAY_INR_PER_USD", "NaN"),
])
def test_validate_config_rejects_bad_settings(gaitway_env, name, value):
    gaitway_env.setenv(name, value)
    with pytest.raises(RuntimeError):
        gateway.validate_config()


def test_live_gaitway_key_is_forbidden_anywhere(gaitway_env):
    gaitway_env.setenv("SOME_SETTING", "gw_live_agt_" + "k" * 32)
    with pytest.raises(RuntimeError, match="Live payment keys are forbidden"):
        gateway.validate_config()


def test_live_gaitway_key_forbidden_even_in_mocked_mode(gaitway_env):
    gaitway_env.setenv("DWARPAL_GATEWAY", "mocked")
    gaitway_env.setenv("GAITWAY_AGENT_KEY", "gw_live_agt_" + "k" * 32)
    with pytest.raises(RuntimeError, match="Live payment keys are forbidden"):
        gateway.validate_config()


# ---------------------------------------------------------------- create_payout

def test_payout_sends_converted_transfer(gaitway_env):
    seen = install(gaitway_env, ok_handler)
    result = gateway.create_payout(ACCOUNT, Decimal("800.00"), "INR", "idem_inv_0001")
    assert len(seen) == 1
    req = seen[0]
    assert req.method == "POST"
    assert str(req.url) == "http://gaitway.test/v1/transfers"
    assert req.headers["Idempotency-Key"] == "idem_inv_0001"
    assert req.headers["Authorization"] == "Bearer gw_test_agt_" + "k" * 32
    body = json.loads(req.content)
    assert body == {"sellerId": ACCOUNT["gaitway_seller_id"], "amountMicros": "10000000",
                    "reference": "idem_inv_0001"}
    assert result == {"id": CHARGE_ID, "status": "processed", "mode": "gaitway", "amount": "800.00",
                      "currency": "INR", "account_id": "acc_v01"}


def test_payout_rounds_down_to_whole_micro(gaitway_env):
    gaitway_env.setenv("GAITWAY_INR_PER_USD", "83")
    seen = install(gaitway_env, ok_handler)
    gateway.create_payout(ACCOUNT, Decimal("1.00"), "INR", "idem_x")
    assert json.loads(seen[0].content)["amountMicros"] == "12048"


def test_api_base_trailing_slash(gaitway_env):
    gaitway_env.setenv("GAITWAY_API_BASE", "http://gaitway.test/")
    seen = install(gaitway_env, ok_handler)
    gateway.create_payout(ACCOUNT, Decimal("8.00"), "INR", "idem_y")
    assert str(seen[0].url) == "http://gaitway.test/v1/transfers"


def test_account_without_seller_id_cannot_be_paid(gaitway_env):
    seen = install(gaitway_env, ok_handler)
    account = {k: v for k, v in ACCOUNT.items() if k != "gaitway_seller_id"}
    with pytest.raises(GatewayError):
        gateway.create_payout(account, Decimal("800.00"), "INR", "idem_z")
    assert seen == []


@pytest.mark.parametrize("status,code", [(402, "insufficient_funds"), (403, "rule_violation"), (500, "boom")])
def test_error_replies_never_surface_body(gaitway_env, status, code):
    secret = "SECRET-BODY-TEXT acct 990000777001"
    install(gaitway_env, lambda r: httpx.Response(status, json={"error": {"code": code, "message": secret}}))
    with pytest.raises(GatewayError) as info:
        gateway.create_payout(ACCOUNT, Decimal("800.00"), "INR", "idem_e")
    assert secret not in str(info.value)
    assert "990000777001" not in str(info.value)
    assert info.value.__cause__ is None


def test_transport_failure_is_a_gateway_error(gaitway_env):
    def boom(request):
        raise httpx.ConnectError("down")
    install(gaitway_env, boom)
    with pytest.raises(GatewayError):
        gateway.create_payout(ACCOUNT, Decimal("800.00"), "INR", "idem_c")


def test_mismatched_response_is_rejected(gaitway_env):
    def wrong(request):
        body = json.loads(request.content)
        return httpx.Response(200, json={"charge": {"id": CHARGE_ID, "amountMicros": "1",
                                                    "sellerId": body["sellerId"]}})
    install(gaitway_env, wrong)
    with pytest.raises(GatewayError):
        gateway.create_payout(ACCOUNT, Decimal("800.00"), "INR", "idem_m")


def test_amount_too_small_to_convert_is_rejected(gaitway_env):
    gaitway_env.setenv("GAITWAY_INR_PER_USD", "100000000")
    seen = install(gaitway_env, ok_handler)
    with pytest.raises(GatewayError):
        gateway.create_payout(ACCOUNT, Decimal("0.01"), "INR", "idem_s")
    assert seen == []
