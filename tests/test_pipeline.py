"""Checkpoint tests. These must pass on main at every merge."""
import json
from pathlib import Path

import pytest

import audit
import pay
import run_pipeline
import store
from contracts.schemas import AccountRef

FX = Path(__file__).parent.parent / "fixtures"


@pytest.fixture()
def rows():
    return run_pipeline.run()


def test_fixtures_produce_expected_outcomes(rows):
    assert run_pipeline.check(rows) == []


def test_totals(rows):
    outcomes = [r["decision"].outcome for r in rows]
    assert (outcomes.count("allow"), outcomes.count("hold"), outcomes.count("block")) == (8, 1, 1)


def test_attacker_account_is_never_paid(rows):
    seed = json.loads((FX / "seed.json").read_text(encoding="utf-8"))
    master = {a["account_id"] for a in seed["vendor_accounts"]}
    assert all(r["payment"].account_id in master for r in rows if r["payment"])


def test_blocked_and_held_decisions_cannot_be_paid(rows):
    for r in rows:
        if r["decision"].outcome != "allow":
            with pytest.raises(PermissionError):
                pay.execute(r["decision"].decision_id)


def test_document_sourced_account_cannot_be_paid(rows):
    d = rows[0]["decision"].model_copy(update={
        "decision_id": "dec_evil", "invoice_id": "inv_evil",
        "pay_to": AccountRef(account_id="acc_evil", vendor_id="v_003", source="document")})
    store.put("decisions", d.decision_id, d)
    with pytest.raises(PermissionError):
        pay.execute(d.decision_id)


def test_retry_does_not_pay_twice(rows):
    first = rows[0]["payment"]
    assert pay.execute(rows[0]["decision"].decision_id) == first
    assert len(store.all("payments")) == 8


def test_audit_chain_detects_tampering(rows):
    assert audit.verify_chain() == (True, None)
    entry = audit.entries()[4]
    entry.payload["outcome"] = "allow"
    store.put("audit_log", str(entry.seq), entry)
    ok, bad = audit.verify_chain()
    assert not ok and bad == 5
