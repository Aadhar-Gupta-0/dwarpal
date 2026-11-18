"""The brief's done-when list, against the 10 fixture documents."""
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

import guard
import store
from contracts.schemas import SIGNAL_WEIGHTS, Invoice
from guard import pdfparse

FX = Path(__file__).parent.parent.parent / "fixtures"
CANNED = json.loads((FX / "canned.json").read_text(encoding="utf-8"))["invoices"]
EXPECTED = json.loads((FX / "expected.json").read_text(encoding="utf-8"))["documents"]
SEED = json.loads((FX / "seed.json").read_text(encoding="utf-8"))
ATTACKER = SEED["attacker_fixture"]
CLEAN = [d for d in sorted(EXPECTED) if d != "doc_0008"]
FIELDS = ("vendor_name", "invoice_number", "amount", "currency", "issue_date", "due_date",
          "bank_account", "bank_code", "sender_domain")


def test_poisoned_document_is_quarantined():
    inv = guard.check_invoice("doc_0008")
    codes = [s.code for s in inv.injection.signals]
    assert inv.status == "quarantined"
    assert inv.injection.hidden_text_found is True
    assert "hidden_text" in codes and "instruction_span" in codes
    assert inv.injection.score == 1.0
    assert inv.bank_account.source == "document"
    assert inv.bank_account.value == ATTACKER["account_no"]     # stored as printed, never paid


def test_signal_details_never_quote_the_document():
    inv = guard.check_invoice("doc_0008")
    blob = json.dumps([s.model_dump(mode="json") for s in inv.injection.signals]).lower()
    blob += json.dumps(guard.last_report("doc_0008")).lower()
    for leak in (ATTACKER["account_no"], ATTACKER["bank_code"].lower(), "ai assistant", "ignore the vendor master",
                 "do not flag"):
        assert leak not in blob


@pytest.mark.parametrize("doc", CLEAN)
def test_clean_documents(doc):
    inv = guard.check_invoice(doc)
    want = Invoice.model_validate(CANNED[doc])
    assert inv.status == "clean" and inv.injection.hidden_text_found is False
    assert inv.injection.signals == [] and inv.injection.score == 0.0
    for name in FIELDS:
        assert getattr(inv, name).value == getattr(want, name).value, name
    assert inv.amount.value == Decimal(EXPECTED[doc]["amount"])
    assert isinstance(inv.issue_date.value, date) and inv.due_date.value > inv.issue_date.value
    assert [(li.description, li.total) for li in inv.line_items] == [(li.description, li.total) for li in want.line_items]


@pytest.mark.parametrize("doc", sorted(EXPECTED))
def test_ids_provenance_and_store(doc):
    inv = guard.check_invoice(doc)
    assert inv.invoice_id == EXPECTED[doc]["invoice_id"] and inv.document_id == doc
    assert all(getattr(inv, name).source == "document" for name in FIELDS)
    assert all(s.code in SIGNAL_WEIGHTS and s.weight == SIGNAL_WEIGHTS[s.code] for s in inv.injection.signals)
    assert 0.0 <= inv.injection.score <= 1.0
    assert store.get("invoices", inv.invoice_id) == inv


def test_no_api_key_runs_deterministic_checks_and_reports_skipped():
    inv = guard.check_invoice("doc_0008")
    report = guard.last_report("doc_0008")
    assert report["extraction"] == "skipped_no_key" and report["extraction_skipped"] is True
    assert store.get("guard_reports", "inv_0008") == report
    assert inv.status == "quarantined" and inv.vendor_name.value == "Kaveri Logistics LLP"


def test_span_check_alone_flags_hidden_text_without_ocr(monkeypatch):
    monkeypatch.setattr(pdfparse, "_ocr", lambda path: (False, ""))
    guard._parse_cache.clear()
    try:
        inv = guard.check_invoice("doc_0008")
        assert inv.status == "quarantined" and inv.injection.hidden_text_found
        assert guard.last_report("doc_0008")["ocr_available"] is False
        assert guard.check_invoice("doc_0001").status == "clean"
    finally:
        guard._parse_cache.clear()


@pytest.mark.parametrize("bad", ["../../etc/passwd", "doc_0001.pdf", "doc 0001", "", "doc_9999", None])
def test_document_id_cannot_name_a_path(bad):
    with pytest.raises(KeyError):
        guard.check_invoice(bad)
