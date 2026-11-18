import time
from copy import deepcopy

import anyio
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import guard
import know
import mandate
import store
from server import passport


def register(agent="ap-agent-01"):
    key = Ed25519PrivateKey.generate()
    passport.register_public_key(agent, key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return key


def test_valid_signed_request_and_replay_rejected():
    key = register()
    args = {"invoice_id": "inv_0001"}
    meta = passport.sign_meta(key, "ap-agent-01", "request_payment", args)
    assert passport.verify_request("request_payment", args, meta) == "ap-agent-01"
    with pytest.raises(passport.PassportError):
        passport.verify_request("request_payment", args, meta)


@pytest.mark.parametrize("mutation", ["amount", "tool", "agent", "signature", "expired", "future", "missing", "other_key"])
def test_bad_signatures_cannot_authorise(mutation):
    key = register()
    args, tool = {"invoice_id": "inv_0001"}, "request_payment"
    timestamp = int(time.time()) - 1000 if mutation == "expired" else int(time.time()) + 1000 if mutation == "future" else None
    meta = passport.sign_meta(key, "ap-agent-01", tool, args, timestamp=timestamp)
    if mutation == "amount":
        args = {"invoice_id": "inv_0009"}
    elif mutation == "tool":
        tool = "verify_payee"
    elif mutation == "agent":
        meta["dwarpal"]["agent_id"] = "unknown"
    elif mutation == "signature":
        meta["dwarpal"]["signature"] = "aW52YWxpZA=="
    elif mutation == "missing":
        meta = {}
    elif mutation == "other_key":
        meta = passport.sign_meta(Ed25519PrivateKey.generate(), "ap-agent-01", tool, args)
    with pytest.raises(passport.PassportError):
        passport.verify_request(tool, args, meta)
    assert store.all("payments") == []


def test_passport_invalid_context_fires_first_rule():
    invoice = guard.check_invoice("doc_0008")
    token = mandate.passport_identity.set("wrong-agent")
    try:
        decision = mandate.evaluate("ap-agent-01", invoice, know.verify_payee(invoice))
    finally:
        mandate.passport_identity.reset(token)
    assert decision.outcome == "block" and decision.rules_fired == ["R1_passport"]


def test_public_key_survives_http_demo_reset(monkeypatch):
    from fastapi.testclient import TestClient
    from server.api import app
    key = register()
    used = passport.sign_meta(key, "ap-agent-01", "get_mandate", {})
    assert passport.verify_request("get_mandate", {}, used) == "ap-agent-01"
    monkeypatch.setenv("DWARPAL_APPROVER_TOKEN", "human")
    with TestClient(app) as client:
        assert client.post("/run", headers={"Authorization": "Bearer human"}).status_code == 200
    with pytest.raises(passport.PassportError):
        passport.verify_request("get_mandate", {}, used)
    meta = passport.sign_meta(key, "ap-agent-01", "get_mandate", {})
    assert passport.verify_request("get_mandate", {}, meta) == "ap-agent-01"
