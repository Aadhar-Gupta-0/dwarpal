"""The six reconciliation checks (SOP 5.5).

| Check     | Compares                                       | Exception            |
| Amount    | settled amount vs invoice amount               | amount_mismatch      |
| Account   | settled destination vs vendor-master account   | account_mismatch     |
| Reference | payment reference vs invoice number            | reference_mismatch   |
| Duplicate | two settlements for one invoice                | duplicate_payment    |
| Orphan    | a settlement with no authorising decision      | unauthorised_payment |
| Missing   | an allowed decision with no settlement         | settlement_missing   |

Exception details are fixed formats built from IDs and amounts only. They never
echo an account number or text that came from a document, because
verify_settlement is returned to the agent.
"""
from decimal import Decimal
from typing import List, Optional

import store
from contracts.schemas import ReconException, ReconResult
from know import master

from .settlements import get_settlements

ORDER = ["amount_mismatch", "account_mismatch", "reference_mismatch",
         "duplicate_payment", "unauthorised_payment", "settlement_missing"]


def _authorised(decision) -> bool:
    if decision is None:
        return False
    return decision.outcome == "allow" or (
        decision.outcome == "hold" and store.get("approvals", decision.decision_id) == "approve")


def _fmt(x) -> str:
    return "%.2f" % Decimal(x)


def check_decision(decision_id: str, settlements: Optional[List[dict]] = None) -> ReconResult:
    settlements = get_settlements() if settlements is None else settlements
    decision = store.get("decisions", decision_id)
    if decision is None:
        raise ValueError("unknown decision %s" % decision_id)
    mine = [s for s in settlements if s.get("decision_id") == decision_id]
    payments = [p for p in store.all("payments") if p.decision_id == decision_id]
    payment_id = payments[0].payment_id if payments else (mine[0].get("payment_id") if mine else None)

    invoice = store.get("invoices", decision.invoice_id)
    want_amount = Decimal(invoice.amount.value) if invoice else Decimal(decision.amount)
    want_currency = invoice.currency.value if invoice else decision.currency
    want_ref = invoice.invoice_number.value if invoice else None
    master_ids = {a["account_id"] for a in master.accounts_for(decision.pay_to.vendor_id)} if decision.pay_to else set()
    want_account = decision.pay_to.account_id if decision.pay_to else None

    found = {}

    def add(kind, detail):
        found.setdefault(kind, detail)

    if not _authorised(decision):
        if mine or payments:
            add("unauthorised_payment", "money moved on decision %s, which is %s and not approved"
                % (decision_id, decision.outcome))
    elif not mine:
        add("settlement_missing", "no settlement for allowed decision %s" % decision_id)

    same_invoice = [s for s in settlements if decision.invoice_id and s.get("invoice_id") == decision.invoice_id]
    if len(same_invoice) > 1:
        add("duplicate_payment", "%d settlements for invoice %s" % (len(same_invoice), decision.invoice_id))

    # Money on an unauthorised decision is wrong as a whole; the per-field
    # checks below would only add noise to that finding.
    for s in (mine if _authorised(decision) else []):
        if Decimal(s["amount"]) != want_amount or s.get("currency", want_currency) != want_currency:
            add("amount_mismatch", "settled %s, invoice %s" % (_fmt(s["amount"]), _fmt(want_amount)))
        if s.get("account_id") != want_account or s.get("account_id") not in master_ids:
            add("account_mismatch", "settled to an account other than vendor-master account %s" % want_account)
        if want_ref is not None and s.get("reference") != want_ref:
            add("reference_mismatch", "payment reference does not match the invoice number of %s"
                % decision.invoice_id)

    exceptions = [ReconException(type=k, detail=found[k]) for k in ORDER if k in found]
    return ReconResult(decision_id=decision_id, payment_id=payment_id,
                       status="exception" if exceptions else "matched", exceptions=exceptions)


def orphans(settlements: Optional[List[dict]] = None) -> List[ReconResult]:
    """Settlements with no decision behind them: money that bypassed Dwarpal."""
    settlements = get_settlements() if settlements is None else settlements
    out = []
    for s in settlements:
        if store.get("decisions", s.get("decision_id") or "") is None:
            out.append(ReconResult(
                decision_id=s.get("decision_id") or "none", payment_id=s.get("payment_id"), status="exception",
                exceptions=[ReconException(type="unauthorised_payment",
                                           detail="settlement %s has no decision behind it" % s.get("settlement_id"))]))
    return out
