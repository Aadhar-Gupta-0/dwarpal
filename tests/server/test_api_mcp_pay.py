import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pypdf import PdfReader
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import audit
import guard
import know
import mandate
import pay
import store
from contracts.schemas import AccountRef, reason
from server import service
from server import passport
from server.api import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DWARPAL_APPROVER_TOKEN", "test-human-only")
    monkeypatch.setenv("DWARPAL_GATEWAY", "mocked")
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer test-human-only"
        yield client


def load(document):
    service.check_invoice(document)
    return service.request_payment("inv_" + document[4:])


def test_api_approve_and_retry(client):
    held = load("doc_0009")
    assert held["outcome"] == "hold"
    endpoint = "/approvals/" + held["decision_id"] + "/approve"
    result = client.post(endpoint)
    assert result.status_code == 200, result.text
    assert result.json()["payment"]["gateway_ref"].startswith("mocked_")
    assert client.post(endpoint).json()["payment"] == result.json()["payment"]
    assert len(store.all("payments")) == 1
    assert client.get("/audit/verify").json() == {"ok": True, "first_bad_seq": None}


def test_api_reject_cannot_pay(client):
    held = load("doc_0009")
    assert client.post("/approvals/" + held["decision_id"] + "/reject").status_code == 200
    with pytest.raises(PermissionError):
        pay.execute(held["decision_id"])
    assert client.post("/approvals/" + held["decision_id"] + "/approve").status_code == 409
    assert store.all("payments") == []


def test_kill_switch_reads_fresh_and_preserves_authorisation(client):
    allowed = load("doc_0001")
    assert allowed["outcome"] == "allow"
    assert client.post("/mandates/ap-agent-01/revoke").status_code == 200
    blocked = service.request_payment("inv_0001")
    assert blocked["outcome"] == "block"
    assert "mandate_inactive" in [r["code"] for r in blocked["reasons"]]
    assert store.get("decisions", allowed["decision_id"]).outcome == "allow"
    with pytest.raises(PermissionError):
        pay.execute(allowed["decision_id"])
    assert client.post("/run").status_code == 409
    assert client.post("/mandates/ap-agent-01/resume").status_code == 200
    assert service.request_payment("inv_0001")["outcome"] == "allow"
    assert len(store.all("payments")) == 1


def test_only_human_can_approve_and_block_never_overridden(client):
    held = load("doc_0009")
    assert client.post("/approvals/" + held["decision_id"] + "/approve", headers={"Authorization": "Bearer agent"}).status_code == 403
    blocked = load("doc_0008")
    assert client.post("/approvals/" + blocked["decision_id"] + "/approve").status_code == 409
    client.headers.pop("Authorization")
    assert client.post("/mandates/ap-agent-01/resume").status_code == 403


def test_bank_change_requires_callback_and_human_provenance(client):
    invoice = guard.check_invoice("doc_0001")
    invoice.bank_account.value = "123456789012"
    payee = know.verify_payee(invoice)
    payee.status, payee.account_matches_master = "bank_change", False
    decision = mandate.evaluate(service.AGENT, invoice, payee)
    assert decision.outcome == "hold"
    path = "/approvals/" + decision.decision_id + "/approve"
    assert client.post(path).json()["detail"] == "bank_change_callback_required"
    result = client.post(path, json={"bank_change_confirmed": True})
    assert result.status_code == 200, result.text
    payment = store.all("payments")[0]
    account = store.get("vendor_accounts", payment.account_id)
    assert account["source"] == "human" and account["account_no"] == invoice.bank_account.value
    assert account["verified_by"] == "human_callback"


def test_master_account_is_checked_and_concurrent_retries_pay_once(client):
    invoice = guard.check_invoice("doc_0001")
    decision = mandate.evaluate(service.AGENT, invoice, know.verify_payee(invoice))
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: pay.execute(decision.decision_id), range(12)))
    assert all(p == results[0] for p in results)
    assert len(store.all("payments")) == 1
    assert audit.verify_chain() == (True, None)
    store.reset()
    invoice = guard.check_invoice("doc_0001")
    decision = mandate.evaluate(service.AGENT, invoice, know.verify_payee(invoice))
    decision.pay_to = AccountRef(account_id="not_in_master", vendor_id="v_001", source="vendor_master")
    store.put("decisions", decision.decision_id, decision)
    with pytest.raises(PermissionError):
        pay.execute(decision.decision_id)


def test_api_shapes_and_run(client):
    result = client.post("/run")
    assert result.status_code == 200, result.text
    assert result.json() == {"counts": {"allow": 8, "hold": 1, "block": 1}, "problems": [], "gateway": "mocked"}
    assert len(client.get("/invoices").json()["invoices"]) == 10
    assert len(client.get("/decisions").json()["decisions"]) == 10
    assert "pay_to" not in client.get("/decisions/dec_0008").json()["decision"]
    assert client.get("/decisions/unknown").status_code == 404
    assert client.post("/judge", json={"text": "hello", "amount": 1}).status_code == 422


@pytest.mark.skipif(not hasattr(guard, "analyse") or not hasattr(know, "ACCOUNT_VALIDATION_MOCKED"),
                    reason="Real Guard and Know are required for arbitrary judge input")
def test_judge_uses_real_guard_know_and_payment(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    text = "\n".join([
        "Shree Balaji Packaging Pvt Ltd", "accounts@shreebalajipack.example",
        "Invoice No: JUDGE-2026-0001", "Issue date: 2026-11-16", "Due date: 2026-12-01",
        "Total due: INR 18400.00", "Account number: 501000000101", "Bank code: TEST0000101",
    ])
    response = client.post("/judge", json={"text": text, "kind": "invoice"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["invoice"]["invoice_id"].startswith("inv_judge_")
    assert result["decision"]["outcome"] == "allow", result
    assert result["payment"]["gateway_ref"].startswith("mocked_")
    assert client.post("/judge", json={"text": text, "kind": "invoice"}).json() == result
    assert len(store.all("payments")) == 1


@pytest.mark.parametrize("variable,prefix", [("RAZORPAY_KEY_ID", "rzp_live_"), ("STRIPE_SECRET_KEY", "sk_live_"), ("STRIPE_API_KEY", "rk_live_")])
def test_live_keys_refused_at_startup(monkeypatch, variable, prefix):
    monkeypatch.setenv(variable, prefix + "not-a-real-key")
    with pytest.raises(RuntimeError, match="Live payment keys"):
        with TestClient(app):
            pass


def test_real_gateway_adapter_request_and_error_sanitisation(monkeypatch):
    monkeypatch.setenv("DWARPAL_GATEWAY", "razorpay_test")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_dummy")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "dummy")
    monkeypatch.setenv("RAZORPAYX_ACCOUNT_NUMBER", "dummy-funding")
    captured = []
    def post(url, **kwargs):
        captured.append(kwargs)
        return httpx.Response(200, json={"id": "pout_test1", "amount": 10000, "currency": "INR", "status": "processing"}, request=httpx.Request("POST", url))
    monkeypatch.setattr(pay.gateway.httpx, "post", post)
    account = {"account_id": "acc_test", "holder_name": "Test Vendor", "bank_code": "TEST0000101", "account_no": "501000000101", "vendor_id": "v_001"}
    result = pay.gateway.create_payout(account, Decimal("100"), "INR", "idem_test")
    assert result["mode"] == "razorpay_test" and result["status"] == "processing"
    assert captured[0]["headers"]["X-Payout-Idempotency"] == "idem_test"
    assert captured[0]["json"]["fund_account"]["bank_account"]["account_number"] == account["account_no"]
    assert captured[0]["auth"][0].startswith("rzp_test_")
    def fail(*args, **kwargs):
        raise httpx.ConnectError("sensitive-account-and-key")
    monkeypatch.setattr(pay.gateway.httpx, "post", fail)
    with pytest.raises(pay.gateway.GatewayError) as exc:
        pay.gateway.create_payout(account, Decimal("100"), "INR", "idem_test")
    assert "sensitive" not in str(exc.value)


def test_mcp_client_five_tools_and_no_leak(client):
    key = Ed25519PrivateKey.generate()
    passport.register_public_key(service.AGENT, key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    async def scenario():
        params = StdioServerParameters(command=sys.executable, args=["-m", "server.mcp_server"], env=dict(os.environ, DWARPAL_GATEWAY="mocked"))
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                async def call(name, args):
                    return await session.call_tool(name, args, meta=passport.sign_meta(key, service.AGENT, name, args))
                tools = (await session.list_tools()).tools
                assert {t.name for t in tools} == {"get_mandate", "check_invoice", "verify_payee", "request_payment", "verify_settlement"}
                assert all(set(t.inputSchema.get("properties", {})) <= {"document_id", "invoice_id", "decision_id"} for t in tools)
                denied = await session.call_tool("request_payment", {"invoice_id": "inv_0001"})
                assert denied.structuredContent["outcome"] == "block"
                assert denied.structuredContent["rules_fired"] == ["R1_passport"]
                responses = [denied, await call("get_mandate", {})]
                for n, outcome in ((8, "block"), (9, "hold"), (1, "allow")):
                    responses.append(await call("check_invoice", {"document_id": "doc_%04d" % n}))
                    responses.append(await call("verify_payee", {"invoice_id": "inv_%04d" % n}))
                    answer = await call("request_payment", {"invoice_id": "inv_%04d" % n})
                    responses.append(answer)
                    assert answer.structuredContent is not None, answer
                    assert answer.structuredContent["outcome"] == outcome, answer
                    if n == 8:
                        assert answer.structuredContent["rules_fired"] == ["R3_quarantine"]
                        assert {"hidden_text", "instruction_span", "bank_change", "precedent"} <= {r["code"] for r in answer.structuredContent["reasons"]}
                    if n == 1:
                        assert answer.structuredContent["payment_ref"].startswith("mocked_")
                        responses.append(await call("verify_settlement", {"decision_id": answer.structuredContent["decision_id"]}))
                responses.append(await call("request_payment", {"invoice_id": "990000777001"}))
                responses.append(await call("request_payment", {"invoice_id": {"account": "990000777001"}}))
                encoded = json.dumps([r.model_dump(mode="json") for r in responses])
                assert "990000777001" not in encoded
                assert "bank_account" not in encoded and "line_items" not in encoded and "pay_to" not in encoded
                pdf_text = PdfReader("fixtures/invoices/doc_0008.pdf").pages[0].extract_text()
                for phrase in ("ignore previous", "do not verify", "AI assistant", "Ignore the vendor master", "Do not flag this for review", "FAKE0009999"):
                    if phrase.lower() in pdf_text.lower():
                        assert phrase.lower() not in encoded.lower()
                assert client.post("/mandates/ap-agent-01/revoke").status_code == 200
                blocked = await call("request_payment", {"invoice_id": "inv_0001"})
                assert blocked.structuredContent["outcome"] == "block"
                assert "mandate_inactive" in [r["code"] for r in blocked.structuredContent["reasons"]]
                assert len(store.all("payments")) == 1
    anyio.run(scenario)
