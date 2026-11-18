"""Where settlement records come from. One function, swappable.

A settlement is a plain dict:
    settlement_id, payment_id, decision_id, invoice_id,
    account_id, amount (Decimal), currency, reference

Until lane B's gateway is live, settlements are built from store.all("payments")
and then seed.json -> planted_settlements is applied, keyed by invoice_id:
    {"settled_amount": "26900.00"}   settles a different amount
    {"account_id": "acc_999"}        settles to a different account
    {"reference": "X-1"}             carries a different reference
    {"duplicate": true}              settles twice
    {"missing": true}                never settles

Lane B: call set_source(fn) with a function returning the gateway's records in
the shape above, and nothing else in Reconcile changes.
"""
from decimal import Decimal
from typing import Callable, List

import store
from know import master

_source = None


def from_payments() -> List[dict]:
    planted = master.seed().get("planted_settlements", {})
    out = []
    for p in store.all("payments"):
        if p.status == "failed":
            continue
        decision = store.get("decisions", p.decision_id)
        invoice_id = decision.invoice_id if decision else None
        invoice = store.get("invoices", invoice_id) if invoice_id else None
        s = {"settlement_id": "stl_" + p.payment_id.split("_", 1)[-1], "payment_id": p.payment_id,
             "decision_id": p.decision_id, "invoice_id": invoice_id, "account_id": p.account_id,
             "amount": Decimal(p.amount), "currency": p.currency,
             "reference": invoice.invoice_number.value if invoice else p.gateway_ref}
        plant = planted.get(invoice_id, {})
        if plant.get("missing"):
            continue
        if "settled_amount" in plant:
            s["amount"] = Decimal(str(plant["settled_amount"]))
        for key in ("account_id", "reference", "currency"):
            if key in plant:
                s[key] = plant[key]
        out.append(s)
        if plant.get("duplicate"):
            out.append(dict(s, settlement_id=s["settlement_id"] + "_dup"))
    return out


def set_source(fn: Callable[[], List[dict]] = None) -> None:
    """Swap the settlement source (lane B's gateway). None restores the default."""
    global _source
    _source = fn


def get_settlements() -> List[dict]:
    return list((_source or from_payments)())
