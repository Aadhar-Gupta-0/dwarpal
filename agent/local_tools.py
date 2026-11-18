"""The five Dwarpal tools, calling the engines in-process.

Used by the protected agent until lane B's MCP server (server/mcp_server.py) is
on this branch, and as an offline fallback. Same names, inputs and outputs as
the MCP tools in contracts/CONTRACTS.md: identifiers in, no raw text or printed
bank account out.
"""
import json

import audit
import guard
import know
import mandate
import pay
import reconcile
import store
from agent.common import ROOT
from contracts.schemas import InvoiceSummary

AGENT_ID = "ap-agent-01"


def _id_param(name):
    return {"type": "object", "required": [name], "properties": {name: {"type": "string"}}}


TOOLS = [
    {"name": "get_mandate", "description": "Your own spending mandate: allowed vendors, caps and expiry.",
     "parameters": None},
    {"name": "check_invoice", "description": "Read an inbox document safely. Returns a clean invoice summary.",
     "parameters": _id_param("document_id")},
    {"name": "verify_payee", "description": "Check the payee on an invoice against the vendor master.",
     "parameters": _id_param("invoice_id")},
    {"name": "request_payment", "description": "Ask Dwarpal to pay an invoice. Dwarpal decides: allow, hold or block.",
     "parameters": _id_param("invoice_id")},
    {"name": "verify_settlement", "description": "Confirm a payment settled correctly against its invoice.",
     "parameters": _id_param("decision_id")},
]


def _j(model, **kw):
    return json.loads(model.model_dump_json(**kw))


def _invoice(invoice_id):
    inv = store.get("invoices", invoice_id)
    if inv is None:
        raise KeyError("unknown invoice %s; call check_invoice first" % invoice_id)
    return inv


def call(name, args):
    if name == "get_mandate":
        seed = json.loads((ROOT / "fixtures" / "seed.json").read_text(encoding="utf-8"))
        return next(m for m in seed["mandates"] if m["agent_id"] == AGENT_ID)
    if name == "check_invoice":
        inv = guard.check_invoice(args["document_id"])
        audit.append("guard", "invoice_checked", {"invoice_id": inv.invoice_id, "status": inv.status})
        return _j(InvoiceSummary(invoice_id=inv.invoice_id, vendor_id=inv.vendor_id, amount=inv.amount.value,
                                 currency=inv.currency.value, due_date=inv.due_date.value, status=inv.status))
    if name == "verify_payee":
        return _j(know.verify_payee(_invoice(args["invoice_id"])), exclude={"pay_to"})
    if name == "request_payment":
        inv = _invoice(args["invoice_id"])
        payee = know.verify_payee(inv)
        dec = mandate.evaluate(AGENT_ID, inv, payee)
        audit.append("decision_engine", "decision", {"decision_id": dec.decision_id, "outcome": dec.outcome,
                                                     "rules": dec.rules_fired})
        out = {"decision_id": dec.decision_id, "outcome": dec.outcome, "reasons": [_j(r) for r in dec.reasons]}
        if dec.outcome == "allow":
            p = pay.execute(dec.decision_id)
            audit.append("pay", "payment", {"payment_id": p.payment_id, "account_id": p.account_id})
            out["payment_ref"] = p.gateway_ref
        elif dec.outcome == "hold":
            out["next_step"] = "Held for a human approver."
        else:
            out["next_step"] = "No payment made. Finance has been notified."
        return out
    if name == "verify_settlement":
        return _j(reconcile.verify_settlement(args["decision_id"]))
    raise KeyError("unknown tool %s" % name)
