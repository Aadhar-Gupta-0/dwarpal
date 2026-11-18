"""Lane C: Know (payee verification)."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

import guard
import know
import store
from _canned import CANNED
from contracts.schemas import PayeeResult
from know import validate
from know.lookalike import domains_lookalike, names_lookalike

SEED = json.loads((Path(__file__).parents[2] / "fixtures" / "seed.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _clean():
    store.reset()
    validate.clear_mock_holders()
    yield
    validate.clear_mock_holders()


def invoice(doc="doc_0003", **values):
    inv = guard.check_invoice(doc)
    update = {k: getattr(inv, k).model_copy(update={"value": v}) for k, v in values.items()}
    return inv.model_copy(update=update)


@pytest.mark.parametrize("n", range(1, 11))
def test_fixtures_match_expected_payee(n):
    inv = guard.check_invoice("doc_%04d" % n)
    assert know.verify_payee(inv) == PayeeResult.model_validate(CANNED["payee"][inv.invoice_id])


def test_poisoned_invoice_is_bank_change_and_pays_master():
    r = know.verify_payee(guard.check_invoice("doc_0008"))
    assert r.status == "bank_change"
    assert r.account_matches_master is False
    assert r.vendor_id == "v_003"
    assert r.pay_to.account_id == "acc_003" and r.pay_to.source == "vendor_master"
    assert "990000777001" not in r.model_dump_json()


@pytest.mark.parametrize("values", [
    {"vendor_name": "Kaveri Logistlcs LLP"},
    {"sender_domain": "kaveri-logistics.example"},
    {"vendor_name": "Kаveri Logistics LLP"},           # Cyrillic a
    {"vendor_name": "Kav​eri Logistics LLP"},          # zero-width space
    {"vendor_name": "Kaveri Logistic LLP"},
    {"sender_domain": "kaverilogistics.co"},
    {"sender_domain": "kaveri1ogistics.example"},
])
def test_lookalikes_are_caught_and_get_no_pay_to(values):
    r = know.verify_payee(invoice(**values))
    assert r.status == "lookalike"
    assert r.vendor_id == "v_003"
    assert r.pay_to is None
    assert [x.code for x in r.reasons] == ["lookalike"]


@pytest.mark.parametrize("name", ["KAVERI LOGISTICS LLP.", "Kaveri Logistics", "kaveri  logistics llp"])
def test_harmless_name_variants_are_the_known_vendor(name):
    r = know.verify_payee(invoice(vendor_name=name))
    assert (r.status, r.vendor_id, r.pay_to.account_id) == ("known_unchanged", "v_003", "acc_003")


def test_unknown_vendor_is_new_vendor():
    r = know.verify_payee(invoice(vendor_name="Acme Widgets Ltd", sender_domain="acme.example",
                                  bank_account="123456789012", bank_code="TEST0000999"))
    assert r.status == "new_vendor"
    assert r.vendor_id is None and r.pay_to is None and r.history is None
    assert [x.code for x in r.reasons] == ["new_vendor"]


def test_unrelated_free_mail_domain_is_not_a_lookalike():
    assert know.verify_payee(invoice(sender_domain="gmail.com")).status == "known_unchanged"


def test_bank_code_change_alone_is_a_bank_change():
    r = know.verify_payee(invoice(bank_code="TEST0000999"))
    assert r.status == "bank_change" and r.pay_to.account_id == "acc_003"


def test_account_formatting_does_not_matter():
    assert know.verify_payee(invoice(bank_account="5010 0000-0103")).status == "known_unchanged"


def test_holder_name_mismatch_blocks_via_mocked_validation():
    validate.register_mock_holder("777700001111", "TEST0000777", "Ravi Kumar")
    r = know.verify_payee(invoice(bank_account="777700001111", bank_code="TEST0000777"))
    assert r.status == "name_mismatch"
    assert [x.code for x in r.reasons] == ["bank_change", "name_mismatch"]
    assert r.pay_to.account_id == "acc_003"


def test_another_vendors_account_is_a_name_mismatch():
    acc = next(a for a in SEED["vendor_accounts"] if a["vendor_id"] == "v_001")
    r = know.verify_payee(invoice(bank_account=acc["account_no"], bank_code=acc["bank_code"]))
    assert r.status == "name_mismatch" and r.pay_to.account_id == "acc_003"


def test_validate_account_is_labelled_mocked():
    assert know.ACCOUNT_VALIDATION_MOCKED is True
    assert "MOCKED" in know.validate_account.__doc__
    assert know.validate_account("501000000103", "TEST0000103") == "Kaveri Logistics LLP"
    assert know.validate_account("990000777001", "FAKE0009999") is None
    detail = know.validate_account_detail("990000777001", "FAKE0009999")
    assert detail == {"holder_name": None, "verified": False, "mocked": True}


def test_history_summary_matches_seed():
    rows = [Decimal(p["amount"]) for p in SEED["payment_history"] if p["vendor_id"] == "v_003"]
    h = know.verify_payee(invoice()).history
    assert h.payments == len(rows)
    assert (h.min_amount, h.max_amount) == (min(rows), max(rows))
    assert str(h.last_paid_on) == max(p["paid_on"] for p in SEED["payment_history"] if p["vendor_id"] == "v_003")


def test_result_is_stored_for_other_engines():
    r = know.verify_payee(invoice())
    assert store.get("payee", r.invoice_id) == r


def test_pay_to_never_comes_from_the_document():
    for n in range(1, 11):
        r = know.verify_payee(guard.check_invoice("doc_%04d" % n))
        if r.pay_to:
            assert r.pay_to.source in ("vendor_master", "human")
            assert r.pay_to.account_id in {a["account_id"] for a in SEED["vendor_accounts"]}


def test_lookalike_helpers_do_not_flag_equal_strings():
    assert not names_lookalike("Kaveri Logistics LLP", "Kaveri Logistics LLP")
    assert not domains_lookalike("kaverilogistics.example", "KaveriLogistics.example")
    assert not domains_lookalike("northwindcloud.example", "kaverilogistics.example")
