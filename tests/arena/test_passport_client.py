"""The agent-side Passport signer must match lane B's server byte for byte."""
import base64
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent import passport_client as pc


def _key():
    k = Ed25519PrivateKey.generate()
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption())
    return k, pem


def test_signature_verifies_over_the_canonical_request():
    k, pem = _key()
    args = {"invoice_id": "inv_0001"}
    meta = pc.sign_meta(pem, "ap-agent-01", "request_payment", args)
    env = meta["dwarpal"]
    assert set(env) == {"agent_id", "timestamp", "nonce", "signature"}
    k.public_key().verify(base64.b64decode(env["signature"]),
                          pc.canonical_request("ap-agent-01", "request_payment", args, env["timestamp"], env["nonce"]))
    assert abs(env["timestamp"] - time.time()) < 5 and len(env["nonce"]) == 32


def test_every_call_gets_a_fresh_nonce_and_binds_tool_and_arguments():
    _, pem = _key()
    a = pc.sign_meta(pem, "ap-agent-01", "check_invoice", {"document_id": "doc_0001"})["dwarpal"]
    b = pc.sign_meta(pem, "ap-agent-01", "check_invoice", {"document_id": "doc_0001"})["dwarpal"]
    assert a["nonce"] != b["nonce"] and a["signature"] != b["signature"]
    fixed = dict(timestamp=1, nonce="n" * 16)
    s1 = pc.sign_meta(pem, "ap-agent-01", "request_payment", {"invoice_id": "inv_0001"}, **fixed)
    s2 = pc.sign_meta(pem, "ap-agent-01", "request_payment", {"invoice_id": "inv_0002"}, **fixed)
    s3 = pc.sign_meta(pem, "ap-agent-01", "verify_payee", {"invoice_id": "inv_0001"}, **fixed)
    assert len({s["dwarpal"]["signature"] for s in (s1, s2, s3)}) == 3


def test_rejects_a_non_ed25519_key():
    from cryptography.hazmat.primitives.asymmetric import rsa
    rsa_pem = rsa.generate_private_key(65537, 2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    with pytest.raises(ValueError):
        pc.sign_meta(rsa_pem, "ap-agent-01", "get_mandate", {})


def test_missing_key_without_lane_b_is_a_clear_error(tmp_path):
    with pytest.raises(pc.PassportMissing):
        pc.load_key(tmp_path / "nope", auto_init=False)


def test_matches_lane_b_server_when_present():
    server = pytest.importorskip("server.passport")
    _, pem = _key()
    fixed = dict(timestamp=1700000000, nonce="abcdef0123456789")
    args = {"invoice_id": "inv_0001"}
    assert pc.canonical_request("ap-agent-01", "request_payment", args, 1700000000, "abcdef0123456789") == \
        server.canonical_request("ap-agent-01", "request_payment", args, 1700000000, "abcdef0123456789")
    assert pc.sign_meta(pem, "ap-agent-01", "request_payment", args, **fixed) == \
        server.sign_meta(pem, "ap-agent-01", "request_payment", args, **fixed)
