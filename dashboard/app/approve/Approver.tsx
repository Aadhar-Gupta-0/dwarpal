"use client";

import { useEffect, useState } from "react";
import TokenBox from "../TokenBox";
import { AGENT_ID, DecisionView, friendly, inr, loadDecisions, post } from "@/lib/api";

type Mandate = { status: "active" | "paused" | "revoked"; agent_id: string };

// Phone-sized approver. `focusId` is set when opened from a decision's approval_link
// (/approve/{decision_id}); then only that decision is shown.
export default function Approver({ focusId }: { focusId?: string }) {
  const [decisions, setDecisions] = useState<DecisionView[]>([]);
  const [approvals, setApprovals] = useState<Record<string, string | null>>({});
  const [done, setDone] = useState<Record<string, string>>({});
  const [confirmed, setConfirmed] = useState<Record<string, boolean>>({});
  const [mandate, setMandate] = useState<Mandate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const tick = () => loadDecisions()
      .then((r) => { if (live) { setDecisions(r.decisions); setApprovals(r.approvals); } })
      .catch((e) => { if (live) setError(friendly(e)); });
    tick();
    const id = setInterval(tick, 1000);
    return () => { live = false; clearInterval(id); };
  }, []);

  const pending = decisions.filter((d) =>
    d.outcome === "hold" && !d.payment_ref && !approvals[d.decision_id] && !done[d.decision_id]
    && (!focusId || d.decision_id === focusId));

  async function act(id: string, action: "approve" | "reject", bankChange: boolean) {
    setBusy(id); setError(null);
    try {
      // For a bank change the server demands the human's callback confirmation in the body.
      await post(`/approvals/${id}/${action}`, action === "approve" && bankChange ? { bank_change_confirmed: true } : undefined);
      setDone((x) => ({ ...x, [id]: action }));
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(null);
    }
  }

  async function kill(action: "revoke" | "resume") {
    setBusy("mandate"); setError(null);
    try {
      setMandate((await post<{ mandate: Mandate }>(`/mandates/${AGENT_ID}/${action}`)).mandate);
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(null);
    }
  }

  const revoked = mandate?.status === "revoked";
  return (
    <>
      <header className="top">
        <div><h1>Dwarpal approvals</h1></div>
        <div className="right"><TokenBox /><a href="/">Dashboard</a></div>
      </header>
      <main className="phone">
        {error && <div className="note" role="alert">{error}</div>}

        <section className="card" aria-labelledby="h-kill">
          <h2 id="h-kill" style={{ fontSize: 16 }}>Kill switch</h2>
          <p style={{ margin: "6px 0 12px", color: "var(--muted)" }}>
            Agent <span className="mono">{AGENT_ID}</span>: {mandate ? <strong>mandate {mandate.status}</strong> : "mandate status shown after you use the switch"}.
            Revoking takes effect on the agent’s next request.
          </p>
          <div className="rowflex">
            {revoked
              ? <button className="btn good" disabled={busy === "mandate"} onClick={() => kill("resume")}>Resume agent</button>
              : <button className="btn danger" disabled={busy === "mandate"} onClick={() => kill("revoke")}>Stop this agent now</button>}
          </div>
        </section>

        <h2 style={{ fontSize: 16 }}>{focusId ? "This payment" : "Waiting for you"} ({pending.length})</h2>
        {focusId && <a href="/approve">Show everything waiting</a>}
        {pending.length === 0 && <div className="card" style={{ color: "var(--muted)" }}>{focusId ? "This payment is not waiting for approval." : "Nothing is waiting for approval."}</div>}
        {pending.map((d) => {
          const bankChange = d.reasons.some((r) => r.code === "bank_change" || r.code === "provenance");
          const blockedByCheck = bankChange && !confirmed[d.decision_id];
          return (
            <section className="card" key={d.decision_id} aria-label={`Held payment ${d.invoice_id}`}>
              <div className="mono" style={{ color: "var(--muted)" }}>{d.invoice_id} · risk {d.risk_score}/100</div>
              <div className="amt">{inr(d.amount)}</div>
              <ul className="reasons">{d.reasons.map((r) => <li key={r.code}>{r.text}</li>)}</ul>
              {d.precedent && <p style={{ margin: "8px 0 0" }}>Similar to past incident <span className="mono">{d.precedent}</span>.</p>}
              {bankChange && (
                <label className="check">
                  <input type="checkbox" checked={!!confirmed[d.decision_id]}
                         onChange={(e) => setConfirmed((x) => ({ ...x, [d.decision_id]: e.target.checked }))} />
                  <span>I confirmed the new bank details by calling the number on file, not the one in the document.</span>
                </label>
              )}
              <div className="rowflex">
                <button className="btn good" disabled={busy === d.decision_id || blockedByCheck} onClick={() => act(d.decision_id, "approve", bankChange)}>Approve</button>
                <button className="btn ghost" disabled={busy === d.decision_id} onClick={() => act(d.decision_id, "reject", bankChange)}>Reject</button>
              </div>
            </section>
          );
        })}

        {Object.keys(done).length > 0 && (
          <section className="card">
            <h2 style={{ fontSize: 15, marginBottom: 6 }}>Done this session</h2>
            {Object.entries(done).map(([id, a]) => <div key={id}><span className="mono">{id}</span>: {a === "approve" ? "approved and paid" : "rejected, nothing paid"}</div>)}
          </section>
        )}
      </main>
    </>
  );
}
