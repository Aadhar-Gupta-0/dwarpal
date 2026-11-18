from datetime import timedelta
from decimal import Decimal
import subprocess
import sys

import pytest
import audit
import guard
import know
import mandate
import store
from contracts.schemas import AccountRef, HistorySummary, reason


@pytest.fixture
def case():
    store.ensure_seed()
    invoice = guard.check_invoice("doc_0001").model_copy(deep=True)
    invoice.invoice_id = "inv_rule"
    invoice.document_id = "doc_rule"
    payee = know.verify_payee(guard.check_invoice("doc_0001")).model_copy(deep=True)
    payee.invoice_id = invoice.invoice_id
    invoice.vendor_id = payee.vendor_id
    original = store.get("invoices", "inv_0001")
    original.vendor_id = payee.vendor_id
    store.put("invoices", original.invoice_id, original)
    return invoice, payee


def test_default_and_retry(case):
    inv, payee = case
    first = mandate.evaluate("ap-agent-01", inv, payee)
    assert first.outcome == "allow" and first.rules_fired == ["R16_default"]
    assert mandate.evaluate("ap-agent-01", inv, payee) == first
    assert first.pay_to == payee.pay_to


@pytest.mark.parametrize("rule_id,code", [
    ("R1_passport", "passport"), ("R2_mandate_status", "mandate_inactive"),
    ("R3_quarantine", "hidden_text"), ("R4_lookalike", "lookalike"),
    ("R5_known_bad", "known_bad"), ("R6_duplicate", "duplicate"),
    ("R7_provenance", "provenance"), ("R8_bank_change", "bank_change"),
    ("R9_new_vendor", "new_vendor"), ("R10_approval_threshold", "approval_threshold"),
    ("R11_per_payment_cap", "per_payment_cap"), ("R12_daily_cap", "daily_cap"),
    ("R13_split_invoice", "split_invoice"), ("R14_amount_anomaly", "amount_anomaly"),
    ("R15_suspicious", "suspicious"),
])
def test_each_rule(case, rule_id, code):
    inv, payee = case
    scope = mandate.get_mandate("ap-agent-01")
    agent_id = "ap-agent-01"
    if rule_id == "R1_passport":
        agent_id = "unknown"
    elif rule_id == "R2_mandate_status":
        scope.status = "revoked"
    elif rule_id == "R3_quarantine":
        from contracts.schemas import Signal
        inv.status = "quarantined"
        inv.injection.signals = [Signal(code="hidden_text", detail="never echo this", weight=60)]
    elif rule_id == "R4_lookalike":
        payee.status = "lookalike"
    elif rule_id == "R5_known_bad":
        inv.bank_account.value = "990000777001"
        inv.bank_code.value = "FAKE0009999"
    elif rule_id == "R6_duplicate":
        store.put("payment_history", "test", {"vendor_id": inv.vendor_id, "amount": "1", "paid_on": "2026-01-01", "invoice_number": inv.invoice_number.value})
    elif rule_id == "R7_provenance":
        payee.pay_to = AccountRef(account_id="evil", vendor_id=inv.vendor_id, source="document")
    elif rule_id == "R8_bank_change":
        payee.status, payee.account_matches_master = "bank_change", False
    elif rule_id == "R9_new_vendor":
        scope.vendor_allowlist = []
    elif rule_id == "R10_approval_threshold":
        scope.approval_threshold = Decimal("100")
    elif rule_id == "R11_per_payment_cap":
        scope.per_payment_cap = Decimal("100")
    elif rule_id == "R12_daily_cap":
        scope.daily_cap = Decimal("100")
    elif rule_id == "R13_split_invoice":
        other = inv.model_copy(deep=True)
        other.invoice_id = "inv_other"
        other.amount.value = Decimal("90000")
        store.put("invoices", other.invoice_id, other)
    elif rule_id == "R14_amount_anomaly":
        payee.history = HistorySummary(payments=5, median_amount=Decimal("10"), min_amount=Decimal("5"), max_amount=Decimal("20"))
    elif rule_id == "R15_suspicious":
        inv.status = "suspicious"
    store.put("mandates", scope.agent_id, scope)
    result = mandate.evaluate(agent_id, inv, payee)
    assert rule_id in result.rules_fired
    assert code in [r.code for r in result.reasons]
    assert result.outcome == ("block" if int(rule_id.split("_")[0][1:]) <= 6 else "hold")
    assert all(r == reason(r.code) for r in result.reasons)


def test_block_stops_but_retains_all_evidence():
    inv = guard.check_invoice("doc_0008")
    result = mandate.evaluate("ap-agent-01", inv, know.verify_payee(inv))
    assert result.rules_fired == ["R3_quarantine"]
    assert {"hidden_text", "instruction_span", "bank_change", "precedent"} <= {r.code for r in result.reasons}
    assert result.precedent == "inc_0012"


def test_all_holds_accumulate(case):
    inv, payee = case
    scope = mandate.get_mandate("ap-agent-01")
    scope.daily_cap = scope.per_payment_cap = scope.approval_threshold = Decimal("1")
    store.put("mandates", scope.agent_id, scope)
    inv.status = "suspicious"
    result = mandate.evaluate(scope.agent_id, inv, payee)
    assert result.rules_fired == ["R10_approval_threshold", "R11_per_payment_cap", "R12_daily_cap", "R13_split_invoice", "R15_suspicious"]


def test_expiry_and_signature_context(case):
    inv, payee = case
    token = mandate.passport_identity.set(False)
    try:
        assert mandate.evaluate("ap-agent-01", inv, payee).rules_fired == ["R1_passport"]
    finally:
        mandate.passport_identity.reset(token)
    scope = mandate.get_mandate("ap-agent-01")
    scope.valid_until = mandate.now() - timedelta(seconds=1)
    store.put("mandates", scope.agent_id, scope)
    assert mandate.evaluate(scope.agent_id, inv, payee).rules_fired == ["R2_mandate_status"]


def test_velocity(case):
    inv, payee = case
    scope = mandate.get_mandate("ap-agent-01")
    scope.hourly_count_limit = 1
    store.put("mandates", scope.agent_id, scope)
    store.put("payment_history", "recent", {"vendor_id": "v_002", "amount": "1", "paid_on": mandate.now().date(), "created_at": mandate.now(), "agent_id": scope.agent_id})
    assert "velocity" in [r.code for r in mandate.evaluate(scope.agent_id, inv, payee).reasons]


def test_persistence_and_audit(case):
    inv, _ = case
    store.put("invoices", inv.invoice_id, inv)
    audit.append("test", "event", {"amount": Decimal("1.20")})
    subprocess.run([sys.executable, "-c", "import store,audit; assert store.get('invoices','inv_rule').amount.value == __import__('decimal').Decimal('18400'); assert audit.verify_chain() == (True,None)"], check=True)
    entry = audit.entries()[0]
    entry.payload["amount"] = "900"
    store.put("audit_log", "1", entry)
    assert audit.verify_chain() == (False, 1)
    store.reset()
    assert store.all("invoices") == [] and audit.entries() == []


def test_block_prevents_later_rule_evaluation(case, monkeypatch):
    invoice, payee = case
    def forbidden_later_rule(invoice):
        raise AssertionError("A later rule was evaluated after R1 blocked")
    monkeypatch.setattr(mandate, "_known_bad", forbidden_later_rule)
    decision = mandate.evaluate("unregistered-agent", invoice, payee)
    assert decision.rules_fired == ["R1_passport"] and decision.outcome == "block"
