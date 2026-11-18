"""Lane C: Reconcile (the six exception types)."""
from decimal import Decimal

import pytest

import reconcile
import run_pipeline
import store
from _canned import CANNED
from contracts.schemas import ReconResult
from reconcile import settlements


@pytest.fixture()
def rows():
    settlements.set_source(None)
    rows = run_pipeline.run()
    yield rows
    settlements.set_source(None)


def default_with(edit):
    """The default settlements, passed through edit(list) -> list."""
    base = settlements.from_payments()
    settlements.set_source(lambda: edit([dict(s) for s in base]))


def types(decision_id):
    return [e.type for e in reconcile.verify_settlement(decision_id).exceptions]


def test_fixture_results_match_expected(rows):
    for r in rows:
        if r["recon"] is not None:
            want = ReconResult.model_validate(CANNED["recon"][r["decision"].decision_id])
            assert r["recon"] == want


def test_dec_0010_is_amount_mismatch_and_others_match(rows):
    paid = [r["decision"].decision_id for r in rows if r["payment"]]
    assert len(paid) == 8
    for d in paid:
        assert types(d) == (["amount_mismatch"] if d == "dec_0010" else [])
    r = reconcile.verify_settlement("dec_0010")
    assert r.status == "exception" and r.payment_id == "pay_0010"
    assert r.exceptions[0].detail == "settled 26900.00, invoice 29600.00"


def test_account_mismatch(rows):
    def edit(ss):
        for s in ss:
            if s["decision_id"] == "dec_0003":
                s["account_id"] = "acc_attacker"
        return ss
    default_with(edit)
    assert types("dec_0003") == ["account_mismatch"]
    assert "acc_attacker" not in reconcile.verify_settlement("dec_0003").model_dump_json()


def test_settled_to_another_vendors_master_account_is_account_mismatch(rows):
    def edit(ss):
        for s in ss:
            if s["decision_id"] == "dec_0003":
                s["account_id"] = "acc_001"
        return ss
    default_with(edit)
    assert types("dec_0003") == ["account_mismatch"]


def test_reference_mismatch(rows):
    def edit(ss):
        for s in ss:
            if s["decision_id"] == "dec_0002":
                s["reference"] = "SOMETHING-ELSE"
        return ss
    default_with(edit)
    assert types("dec_0002") == ["reference_mismatch"]
    assert "SOMETHING-ELSE" not in reconcile.verify_settlement("dec_0002").model_dump_json()


def test_duplicate_payment(rows):
    def edit(ss):
        dup = next(s for s in ss if s["decision_id"] == "dec_0001")
        return ss + [dict(dup, settlement_id="stl_again")]
    default_with(edit)
    assert types("dec_0001") == ["duplicate_payment"]


def test_settlement_missing(rows):
    default_with(lambda ss: [s for s in ss if s["decision_id"] != "dec_0004"])
    assert types("dec_0004") == ["settlement_missing"]


def test_money_on_a_blocked_decision_is_unauthorised(rows):
    def edit(ss):
        return ss + [{"settlement_id": "stl_x", "payment_id": "pay_x", "decision_id": "dec_0008",
                      "invoice_id": "inv_0008", "account_id": "acc_003", "amount": Decimal("38200.00"),
                      "currency": "INR", "reference": "INV-2026-1108"}]
    default_with(edit)
    assert types("dec_0008") == ["unauthorised_payment"]


def test_unapproved_hold_with_no_money_is_clean(rows):
    assert reconcile.verify_settlement("dec_0009").status == "matched"


def test_approved_hold_without_settlement_is_missing(rows):
    store.put("approvals", "dec_0009", "approve")
    assert types("dec_0009") == ["settlement_missing"]


def test_orphan_settlement_with_no_decision(rows):
    def edit(ss):
        return ss + [{"settlement_id": "stl_ghost", "payment_id": "pay_ghost", "decision_id": None,
                      "invoice_id": None, "account_id": "acc_999", "amount": Decimal("5000"),
                      "currency": "INR", "reference": "?"}]
    default_with(edit)
    results = reconcile.reconcile_all()
    ghosts = [r for r in results if r.payment_id == "pay_ghost"]
    assert len(ghosts) == 1 and ghosts[0].exceptions[0].type == "unauthorised_payment"
    by_id = {r.decision_id: r for r in results}
    assert by_id["dec_0010"].exceptions[0].type == "amount_mismatch"
    assert by_id["dec_0001"].status == "matched"


def test_planted_settlements_from_seed_apply(rows):
    s = next(x for x in settlements.get_settlements() if x["invoice_id"] == "inv_0010")
    assert s["amount"] == Decimal("26900.00")


def test_unknown_decision_raises(rows):
    with pytest.raises(ValueError):
        reconcile.verify_settlement("dec_nope")


def test_result_is_stored(rows):
    r = reconcile.verify_settlement("dec_0001")
    assert store.get("recon", "dec_0001") == r
