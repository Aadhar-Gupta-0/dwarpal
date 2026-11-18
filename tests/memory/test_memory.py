"""Lane C: fraud memory. Runs with Company Brain switched off and a temp store."""
import json
from pathlib import Path

import pytest

import guard
import know
import mandate
import memory
import run_pipeline
import store
from memory import artefacts as art
from memory import brain_adapter, local_store

SEED = json.loads((Path(__file__).parents[2] / "fixtures" / "seed.json").read_text(encoding="utf-8"))
ATTACKER = SEED["attacker_fixture"]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DWARPAL_MEMORY_PATH", str(tmp_path / "incidents.json"))
    monkeypatch.setenv("DWARPAL_BRAIN", "off")
    memory.reset()
    store.reset()
    yield
    memory.reset()


def checked(doc, **values):
    inv = guard.check_invoice(doc)
    if values:
        inv = inv.model_copy(update={k: getattr(inv, k).model_copy(update={"value": v}) for k, v in values.items()})
        store.put("invoices", inv.invoice_id, inv)
    return inv


def test_seed_incidents_are_loaded():
    ids = {i["incident_id"] for i in local_store.load()}
    assert {"inc_0011", "inc_0012"} <= ids


def test_attacker_account_hash_recalls_inc_0012():
    assert art.account_hash(ATTACKER["account_no"], ATTACKER["bank_code"]) == ATTACKER["account_hash"]
    p = memory.recall_similar([], {"account_hash": ATTACKER["account_hash"]})
    assert p.incident_id == "inc_0012" and p.similarity == 1.0
    p = memory.recall_similar([], {"account": ATTACKER["account_no"], "bank_code": ATTACKER["bank_code"]})
    assert p.incident_id == "inc_0012"


def test_precedent_only_for_the_poisoned_fixture():
    for n in range(1, 11):
        inv = checked("doc_%04d" % n)
        p = memory.recall_similar([s.code for s in inv.injection.signals], {"invoice_id": inv.invoice_id})
        assert (p.incident_id if p else None) == ("inc_0012" if n == 8 else None), inv.invoice_id


def test_lookalike_domain_recalls_inc_0011():
    inv = checked("doc_0003", sender_domain="kaveri-logistics.example")
    p = memory.recall_similar([], {"invoice_id": inv.invoice_id})
    assert p.incident_id == "inc_0011" and p.attack_type == "lookalike_domain"


def test_vendor_master_account_and_vendor_domain_are_never_known_bad():
    a = art.derive({"invoice_id": checked("doc_0003").invoice_id})
    assert "account_hash" not in a and "domain" not in a and "document_hash" in a


def test_record_stores_attacker_artefacts_and_is_idempotent():
    rows = run_pipeline.run()
    dec = next(r["decision"] for r in rows if r["document"] == "doc_0008")
    inc_id = memory.record(dec)
    assert memory.record(dec) == inc_id
    inc = next(i for i in local_store.load() if i["incident_id"] == inc_id)
    assert inc["artefacts"]["account_hash"] == ATTACKER["account_hash"]
    assert "domain" not in inc["artefacts"]                       # kaverilogistics.example is the real vendor's
    assert inc["attack_type"] == "bank_change_hidden_instruction"
    assert {"hidden_text", "instruction_span", "bank_change"} <= set(inc["signals"])
    assert ATTACKER["account_no"] not in json.dumps(inc)


def test_rerun_still_cites_the_original_incident_not_itself():
    run_pipeline.run()
    rows = run_pipeline.run()
    assert rows[7]["precedent"].incident_id == "inc_0012"
    assert all(r["precedent"] is None for i, r in enumerate(rows) if i != 7)


def test_held_cases_are_not_precedent_until_labelled_fraud():
    inv = checked("doc_0009")
    dec = mandate.evaluate("ap-agent-01", inv, know.verify_payee(inv))
    memory.record(dec)
    other = {"document_hash": art.document_hash("doc_0009")}
    assert memory.recall_similar([], other) is None
    inc_id = memory.label(dec.decision_id, "rejected")
    assert memory.recall_similar([], other).incident_id == inc_id
    assert memory.known_bad(other) == inc_id


def test_legit_label_retracts_a_block():
    memory.label("inc_0012", "approved")
    assert memory.recall_similar([], {"account_hash": ATTACKER["account_hash"]}) is None


def test_nearest_summary_when_no_artefact_matches():
    p = memory.recall_similar(["hidden_text", "instruction_span"], {"account_hash": "0" * 64})
    assert p.incident_id == "inc_0012"
    assert 0.6 <= p.similarity < 1.0


def test_single_weak_signal_gets_no_nearest_precedent():
    assert memory.recall_similar(["urgency"], {}) is None
    assert memory.recall_similar([], {}) is None


def test_known_bad_is_exact_only():
    assert memory.known_bad({"account_hash": ATTACKER["account_hash"]}) == "inc_0012"
    assert memory.known_bad({"domain": "kaveri-logistics.example"}) == "inc_0011"
    assert memory.known_bad({"account_hash": "0" * 64}) is None


def test_store_survives_restart(tmp_path):
    rows = run_pipeline.run()
    memory.record(rows[7]["decision"], label="fraud")
    memory.reset()
    assert any(i.get("decision_id") == "dec_0008" for i in local_store.load())


def test_brain_down_is_silent(monkeypatch):
    monkeypatch.setenv("DWARPAL_BRAIN", "on")
    monkeypatch.setenv("BRAIN_URL", "http://127.0.0.1:9")      # nothing listens here
    brain_adapter._state.update(up=None, checked_at=0.0)
    assert brain_adapter.available() is False
    assert brain_adapter.search("anything") == []
    assert memory.recall_similar([], {"account_hash": ATTACKER["account_hash"]}).incident_id == "inc_0012"
    brain_adapter._state.update(up=None, checked_at=0.0)
