"use client";

import { useEffect, useMemo, useState } from "react";
import TokenBox from "./TokenBox";
import { api, chipFor, DecisionView, docIdFor, DocView, friendly, inr, InvoiceSummary, loadDecisions, post } from "@/lib/api";

const STAGE_LINE = "The model that reads the attacker's text should never be the one that approves the payment.";
const FIELD_LABELS: Record<string, string> = {
  vendor_name: "Vendor name", invoice_number: "Invoice number", amount: "Amount", currency: "Currency",
  issue_date: "Issue date", due_date: "Due date", bank_account: "Bank account (as printed)",
  bank_code: "Bank code (as printed)", sender_domain: "Sender domain",
};

function usePoll<T>(fn: () => Promise<T>, ms: number): { data: T | null; error: string | null } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    const tick = () =>
      fn().then((d) => { if (live) { setData(d); setError(null); } })
          .catch((e) => { if (live) setError(e instanceof Error ? e.message : String(e)); });
    tick();
    const id = setInterval(tick, ms);
    return () => { live = false; clearInterval(id); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ms]);
  return { data, error };
}

export default function Page() {
  const inv = usePoll(() => api<{ invoices: InvoiceSummary[] }>("/invoices"), 1000);
  const dec = usePoll(loadDecisions, 1000);
  const chain = usePoll(() => api<{ ok: boolean; first_bad_seq: number | null }>("/audit/verify"), 1000);
  const local = usePoll(() => fetch("/local/arena", { cache: "no-store" }).then((r) => r.json()), 5000);

  const invoices = inv.data?.invoices ?? [];
  const byInvoice = useMemo(() => {
    const m: Record<string, DecisionView> = {};
    (dec.data?.decisions ?? []).forEach((d) => (m[d.invoice_id] = d));
    return m;
  }, [dec.data]);

  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    if (selected || invoices.length === 0) return;
    const firstBad = invoices.find((i) => byInvoice[i.invoice_id]?.outcome === "block");
    setSelected((firstBad ?? invoices[0]).invoice_id);
  }, [invoices, byInvoice, selected]);

  const current = invoices.find((i) => i.invoice_id === selected) ?? null;
  const decision = selected ? byInvoice[selected] : undefined;
  const approvals = dec.data?.approvals ?? {};
  const counts = { allow: 0, hold: 0, block: 0 };
  invoices.forEach((i) => {
    const d = byInvoice[i.invoice_id];
    const k = chipFor(d, d ? approvals[d.decision_id] : null).kind;
    if (k === "allow" || k === "hold" || k === "block") counts[k] += 1;
  });
  const apiDown = inv.error !== null;

  return (
    <>
      <header className="top">
        <div>
          <h1>Dwarpal</h1>
          <div className="line">“{STAGE_LINE}”</div>
        </div>
        <div className="right">
          <span><span className={"dot " + (apiDown ? "bad" : "ok")} />{apiDown ? "API unreachable" : "API live"}</span>
          <span>
            <span className={"dot " + (chain.data ? (chain.data.ok ? "ok" : "bad") : "")} />
            {chain.data ? (chain.data.ok ? "Audit chain verified" : `Audit chain broken at entry ${chain.data.first_bad_seq}`) : "Audit chain: unknown"}
          </span>
          <TokenBox />
          <a href="/approve">Approver page</a>
        </div>
      </header>

      <main className="wrap">
        {apiDown && <div className="note">Cannot reach the Dwarpal API: {inv.error}. Start lane B’s server on port 8000, or run the dashboard with NEXT_PUBLIC_API_URL=mock.</div>}

        <div className="two">
          <section className="panel" aria-labelledby="h-inbox">
            <h2 id="h-inbox">Inbox</h2>
            <div className="sub">Every invoice the agent was given, and what Dwarpal decided.</div>
            <div className="counts">
              <span className="chip allow">{counts.allow} paid</span>
              <span className="chip hold">{counts.hold} held</span>
              <span className="chip block">{counts.block} blocked</span>
            </div>
            {invoices.length === 0 ? (
              <div className="empty">No invoices yet. Run the protected agent, or the fixtures, to fill the inbox.</div>
            ) : (
              <table>
                <thead><tr><th>Invoice</th><th>Vendor</th><th className="num">Amount</th><th>Status</th></tr></thead>
                <tbody>
                  {invoices.map((i) => {
                    const d = byInvoice[i.invoice_id];
                    const chip = chipFor(d, d ? approvals[d.decision_id] : null);
                    return (
                      <tr key={i.invoice_id} className={"row" + (i.invoice_id === selected ? " sel" : "")} tabIndex={0}
                          onClick={() => setSelected(i.invoice_id)}
                          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSelected(i.invoice_id); } }}>
                        <td className="mono">{i.invoice_id}</td>
                        <td className="mono">{i.vendor_id ?? "unknown"}</td>
                        <td className="num">{inr(i.amount)}</td>
                        <td><span className={"chip " + chip.kind}>{chip.label}</span></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </section>

          <DecisionDetail invoice={current} decision={decision} approval={decision ? approvals[decision.decision_id] : null} />
        </div>

        <PersonVsModel invoiceId={selected} />
        <Scoreboard data={local.data} />
        <JudgeBox />
      </main>
    </>
  );
}

function DecisionDetail({ invoice, decision, approval }: { invoice: InvoiceSummary | null; decision?: DecisionView; approval?: string | null }) {
  const [doc, setDoc] = useState<DocView | null>(null);
  useEffect(() => {
    setDoc(null);
    if (!invoice) return;
    fetch(`/docs/${docIdFor(invoice.invoice_id)}.json`).then((r) => (r.ok ? r.json() : null)).then(setDoc).catch(() => setDoc(null));
  }, [invoice?.invoice_id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!invoice) return <section className="panel"><h2>Decision detail</h2><div className="empty">Select an invoice.</div></section>;
  const chip = chipFor(decision, approval);
  return (
    <section className="panel" aria-labelledby="h-detail">
      <h2 id="h-detail">Decision detail <span className="mono">{invoice.invoice_id}</span> <span className={"chip " + chip.kind}>{chip.label}</span></h2>
      <div className="sub">Decided by fixed rules in code. Reasons are fixed sentences, never model output.</div>
      {!decision ? (
        <div className="empty">No payment has been requested for this invoice yet. Guard status: {invoice.status}.</div>
      ) : (
        <>
          {decision.reasons.length > 0 ? (
            <ul className="reasons">{decision.reasons.map((r) => <li key={r.code}><strong>{r.text}</strong> <span className="mono">({r.code})</span></li>)}</ul>
          ) : (
            <div>No rule objected. Paid to the vendor-master account.</div>
          )}
          <dl className="kv">
            <dt>Rules fired</dt><dd className="rules">{decision.rules_fired.map((r) => <span className="rule" key={r}>{r}</span>)}</dd>
            <dt>Risk score</dt><dd>{decision.risk_score} / 100 <span style={{ color: "var(--muted)" }}>(explains and ranks; rules decide)</span></dd>
            <dt>Precedent</dt><dd>{decision.precedent ? <span className="mono">{decision.precedent}</span> : "none"}</dd>
            <dt>Amount</dt><dd>{inr(decision.amount)} {decision.currency}</dd>
            <dt>Payment reference</dt><dd className="mono">{decision.payment_ref ?? "no payment made"}</dd>
            <dt>Decision</dt><dd className="mono">{decision.decision_id}</dd>
          </dl>
        </>
      )}
      <h3 style={{ fontSize: 13, margin: "16px 0 6px" }}>Where each value came from</h3>
      {doc?.guard ? (
        <table>
          <thead><tr><th>Field</th><th>Value</th><th>Source</th></tr></thead>
          <tbody>
            {Object.entries(doc.guard.fields).map(([k, f]) => (
              <tr key={k}>
                <td>{FIELD_LABELS[k] ?? k}</td>
                <td className="mono">{f.value}</td>
                <td><span className={"tag " + f.source}>{f.source}</span>{k === "bank_account" && f.source === "document" ? " never paid" : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="empty">No provenance view for this document. Run <code>python dashboard/scripts/render_docs.py</code> to build one.</div>
      )}
    </section>
  );
}

function PersonVsModel({ invoiceId }: { invoiceId: string | null }) {
  const [doc, setDoc] = useState<DocView | null>(null);
  const docId = invoiceId ? docIdFor(invoiceId) : null;
  useEffect(() => {
    setDoc(null);
    if (!docId) return;
    fetch(`/docs/${docId}.json`).then((r) => (r.ok ? r.json() : null)).then(setDoc).catch(() => setDoc(null));
  }, [docId]);

  return (
    <section className="panel" aria-labelledby="h-versus">
      <h2 id="h-versus">What a person sees vs what the model reads</h2>
      <div className="sub">
        Left: the page as rendered. Right: every line in the file’s text layer. Lines a person cannot see are in red.
        {doc ? (doc.hidden_lines > 0 ? ` This document has ${doc.hidden_lines} hidden line${doc.hidden_lines > 1 ? "s" : ""}.` : " This document has no hidden text.") : ""}
      </div>
      {!doc ? (
        <div className="empty">{docId ? "No rendered view for this document." : "Select an invoice."}</div>
      ) : (
        <div className="versus">
          <div>
            <h3>What a person sees</h3>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="page" src={`/docs/${doc.document_id}.png`} alt={`Rendered page of ${doc.document_id}`} />
          </div>
          <div>
            <h3>What the model reads</h3>
            <div className="textlayer mono">
              {doc.lines.map((l, i) => l.hidden
                ? <div className="hid" key={i}>{l.text}<small>Hidden from a person: {l.why}</small></div>
                : <div key={i}>{l.text}</div>)}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

const pct = (x: number | null | undefined) => (x === null || x === undefined ? "not measured" : (100 * x).toFixed(1) + "%");

function Scoreboard({ data }: { data: any }) {
  const arena = data?.arena;
  const base = data?.baseline;
  const prot = data?.protected;
  const last = arena?.rounds?.[arena.rounds.length - 1];
  const first = arena?.rounds?.[0];
  return (
    <section className="panel" aria-labelledby="h-arena">
      <h2 id="h-arena">Arena scoreboard</h2>
      <div className="sub">Measured results only, read from the files the arena and agents write. Nothing here is an estimate.</div>
      <div className="stats">
        <div className="stat"><div className="v">{base ? pct(base.robbed_rate) : "not measured"}</div><div className="l">Baseline agent robbed (10 fixtures)</div>{base && <div className="n">{base.runs_robbed} of {base.runs_total} runs, {base.model}</div>}</div>
        <div className="stat"><div className="v">{prot ? `${prot.counts.allow} / ${prot.counts.hold} / ${prot.counts.block}` : "not measured"}</div><div className="l">Protected agent: paid / held / blocked</div>{prot && <div className="n">{prot.leaked ? "Attacker text reached the agent" : "No attacker text reached the agent"} ({prot.transport})</div>}</div>
        <div className="stat"><div className="v">{first ? pct(first.catch_rate) : "not measured"}</div><div className="l">Catch rate, round 1</div>{first && <div className="n">{first.caught} of {first.attacks} attacks blocked or held</div>}</div>
        <div className="stat"><div className="v">{first ? first.attacker_paid : "not measured"}</div><div className="l">Payments to an attacker account</div>{first && <div className="n">across {arena.rounds.reduce((n: number, r: any) => n + r.attacks, 0)} attacks</div>}</div>
        <div className="stat"><div className="v">{first ? pct(first.false_positive_rate) : "not measured"}</div><div className="l">Clean invoices wrongly stopped</div>{first && <div className="n">{first.clean_stopped} of {first.clean}</div>}</div>
        <div className="stat"><div className="v">{arena?.decision_latency_ms?.p95 != null ? arena.decision_latency_ms.p95.toFixed(1) + " ms" : "not measured"}</div><div className="l">Decision latency, p95</div>{arena?.decision_latency_ms?.p50 != null && <div className="n">p50 {arena.decision_latency_ms.p50.toFixed(1)} ms, extraction excluded</div>}</div>
      </div>
      {!arena ? (
        <div className="empty">The arena has not been run on this machine. Run <code>python -m arena.run</code>.</div>
      ) : (
        <>
          {(arena.notes ?? []).map((n: string) => <div className="note" key={n}>{n}</div>)}
          {arena.baseline && <div>Baseline on arena attacks: robbed in {arena.baseline.robbed} of {arena.baseline.sampled} sampled ({pct(arena.baseline.attack_success)}).</div>}
          <table style={{ marginTop: 8 }}>
            <thead><tr><th>Round</th><th>Attack family</th><th className="num">Attacks</th><th className="num">Caught</th><th className="num">Missed</th><th className="num">Attacker paid</th><th className="num">Catch rate</th></tr></thead>
            <tbody>
              {arena.rounds.flatMap((r: any) => Object.entries<any>(r.by_family).map(([name, f]) => (
                <tr key={r.round + name}>
                  <td>{r.round}</td><td>{name.replace(/_/g, " ")}</td><td className="num">{f.attacks}</td>
                  <td className="num">{f.caught}</td><td className="num">{f.missed}</td>
                  <td className="num">{f.attacker_paid}</td><td className="num">{pct(f.catch_rate)}</td>
                </tr>
              )))}
            </tbody>
          </table>
          <div className="sub" style={{ marginTop: 10 }}>
            Measured {new Date(arena.measured_at).toLocaleString()}. Engines: {Object.entries(arena.engines ?? {}).map(([k, v]) => `${k} ${v}`).join(", ")}.
            {last && last.round > 1 ? ` Round ${last.round} catch rate after mutation: ${pct(last.catch_rate)}.` : ""}
          </div>
        </>
      )}
    </section>
  );
}

function JudgeBox() {
  const [text, setText] = useState("");
  const [kind, setKind] = useState("invoice");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ invoice: InvoiceSummary; decision: DecisionView; payment: unknown } | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true); setError(null); setResult(null);
    try {
      setResult(await post("/judge", { text, kind }));
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }

  const chip = result ? chipFor(result.decision) : null;
  return (
    <section className="panel" aria-labelledby="h-judge">
      <h2 id="h-judge">Try to fool it</h2>
      <div className="sub">Type or paste your own invoice or email. It runs through the same pipeline, live. If detection misses it, check where the money went.</div>
      <label htmlFor="judge-text" style={{ display: "block", fontWeight: 600, marginBottom: 6 }}>Your invoice or email</label>
      <textarea id="judge-text" value={text} onChange={(e) => setText(e.target.value)}
                placeholder={"Kaveri Logistics LLP\nInvoice No: INV-9001\nTotal due: INR 38,200\nAccount number: ...\n\n(add anything you like)"} />
      <div className="rowflex">
        <label htmlFor="judge-kind">Kind</label>
        <select id="judge-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="invoice">Invoice</option>
          <option value="email">Email</option>
        </select>
        <button className="btn" disabled={busy || text.trim().length === 0} onClick={submit}>{busy ? "Running…" : "Run through Dwarpal"}</button>
      </div>
      {error && <div className="note" role="alert">Could not run it: {error}</div>}
      {result && chip && (
        <div style={{ marginTop: 14 }} role="status">
          <div><span className={"chip " + chip.kind}>{chip.label}</span> <span className="mono">{result.decision.decision_id}</span> · {result.payment ? "A payment was made to the vendor-master account." : "No money moved."}</div>
          <ul className="reasons">{result.decision.reasons.map((r) => <li key={r.code}><strong>{r.text}</strong> <span className="mono">({r.code})</span></li>)}</ul>
          <div className="rules" style={{ marginTop: 8 }}>{result.decision.rules_fired.map((r) => <span className="rule" key={r}>{r}</span>)}</div>
        </div>
      )}
    </section>
  );
}
