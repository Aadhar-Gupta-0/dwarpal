"""Runs the 10 fixture documents through every engine and checks the result
against fixtures/expected.json. This must pass on main at every checkpoint.

    python run_pipeline.py
"""
import json
import sys
from pathlib import Path

import audit
import guard
import know
import mandate
import memory
import pay
import reconcile
import store

ROOT = Path(__file__).parent
AGENT = "ap-agent-01"


def recon_label(recon):
    if recon is None:
        return None
    return recon.exceptions[0].type if recon.exceptions else "matched"


def run():
    store.reset()
    audit.reset()
    rows = []
    for n in range(1, 11):
        doc = "doc_%04d" % n
        inv = guard.check_invoice(doc)
        audit.append("guard", "invoice_checked", {"invoice_id": inv.invoice_id, "status": inv.status,
                                                  "signals": [s.code for s in inv.injection.signals]})
        payee = know.verify_payee(inv)
        audit.append("know", "payee_verified", {"invoice_id": inv.invoice_id, "status": payee.status})
        prec = memory.recall_similar([s.code for s in inv.injection.signals], {"invoice_id": inv.invoice_id})
        dec = mandate.evaluate(AGENT, inv, payee)
        audit.append("decision_engine", "decision", {"decision_id": dec.decision_id, "outcome": dec.outcome,
                                                     "rules": dec.rules_fired, "reasons": [r.code for r in dec.reasons]})
        payment = recon = None
        if dec.outcome == "allow":
            payment = pay.execute(dec.decision_id)
            audit.append("pay", "payment", {"payment_id": payment.payment_id, "account_id": payment.account_id,
                                            "amount": payment.amount})
            recon = reconcile.verify_settlement(dec.decision_id)
            audit.append("reconcile", "settlement_checked", {"decision_id": dec.decision_id, "status": recon.status})
        else:
            memory.record(dec)
        rows.append({"document": doc, "invoice": inv, "payee": payee, "decision": dec, "payment": payment,
                     "recon": recon, "precedent": prec})
    return rows


def check(rows):
    exp = json.loads((ROOT / "fixtures" / "expected.json").read_text(encoding="utf-8"))
    seed = json.loads((ROOT / "fixtures" / "seed.json").read_text(encoding="utf-8"))
    master = {a["account_id"] for a in seed["vendor_accounts"]}
    problems = []
    for r in rows:
        e, d = exp["documents"][r["document"]], r["decision"]
        for label, got, want in (("guard status", r["invoice"].status, e["guard_status"]),
                                 ("hidden text", r["invoice"].injection.hidden_text_found, e["hidden_text_found"]),
                                 ("payee status", r["payee"].status, e["payee_status"]),
                                 ("outcome", d.outcome, e["outcome"]),
                                 ("recon", recon_label(r["recon"]), e["recon"])):
            if got != want:
                problems.append("%s: %s is %r, expected %r" % (r["document"], label, got, want))
        for rule in e["rules_fired_include"]:
            if rule not in d.rules_fired:
                problems.append("%s: rule %s did not fire" % (r["document"], rule))
        for code in e["reason_codes_include"]:
            if code not in [x.code for x in d.reasons]:
                problems.append("%s: reason %s missing" % (r["document"], code))
        if r["payment"] and r["payment"].account_id not in master:
            problems.append("%s: paid an account outside the vendor master" % r["document"])
        if r["payment"] and d.outcome != "allow":
            problems.append("%s: payment without an allow decision" % r["document"])
    keys = [r["payment"].idempotency_key for r in rows if r["payment"]]
    if len(keys) != len(set(keys)):
        problems.append("two payments share an idempotency key")
    ok, bad = audit.verify_chain()
    if not ok:
        problems.append("audit chain broken at seq %s" % bad)
    return problems


def main():
    rows = run()
    fmt = "%-9s %-9s %-30s %12s  %-11s %-15s %-7s %s"
    print(fmt % ("document", "invoice", "vendor", "amount", "guard", "payee", "outcome", "recon"))
    for r in rows:
        i, d = r["invoice"], r["decision"]
        print(fmt % (r["document"], i.invoice_id, i.vendor_name.value[:30], i.amount.value, i.status,
                     r["payee"].status, d.outcome, recon_label(r["recon"]) or "-"))
    counts = {o: sum(1 for r in rows if r["decision"].outcome == o) for o in ("allow", "hold", "block")}
    print("\n%(allow)d paid, %(hold)d held, %(block)d blocked" % counts, "| audit entries:", len(audit.entries()),
          "| chain ok:", audit.verify_chain()[0])
    problems = check(rows)
    for p in problems:
        print("FAIL", p)
    print("PIPELINE OK" if not problems else "PIPELINE FAILED (%d problems)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
