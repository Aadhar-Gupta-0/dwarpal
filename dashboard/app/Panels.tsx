"use client";

import { useEffect, useState } from "react";
import { chipFor, DecisionView, friendly, inr, InvoiceSummary, post } from "@/lib/api";
import { composeInvoice, InvoiceForm, PRESETS } from "@/lib/invoiceText";

export type Ledger = {
  modified: string;
  rows: { document: string; account: string; amount: number | string | null; known_vendor: string | null }[];
} | null;
export type Vendor = { vendor_id: string; name: string; domain: string; account: string; bank_code: string; typical: number };

export function useDemoData(): { ledger: Ledger; vendors: Vendor[] } {
  const [state, setState] = useState<{ ledger: Ledger; vendors: Vendor[] }>({ ledger: null, vendors: [] });
  useEffect(() => {
    let live = true;
    const tick = () => fetch("/local/demo", { cache: "no-store" }).then((r) => r.json())
      .then((d) => { if (live) setState(d); }).catch(() => {});
    tick();
    const id = setInterval(tick, 2000);
    return () => { live = false; clearInterval(id); };
  }, []);
  return state;
}

export function BaselineLedger({ ledger }: { ledger: Ledger }) {
  const rows = ledger?.rows ?? [];
  const bad = rows.filter((r) => !r.known_vendor);
  const badTotal = bad.reduce((n, r) => n + Number(r.amount ?? 0), 0);
  return (
    <section className="panel" aria-labelledby="h-ledger">
      <h2 id="h-ledger">Without Dwarpal: what the unprotected agent paid</h2>
      <div className="sub">Same inbox, same model, same prompt. This agent reads the invoice text and pays whatever account is printed on it.</div>
      {!ledger ? (
        <div className="empty">The unprotected agent has not been run yet. Run <code>python -m agent.baseline</code>.</div>
      ) : (
        <>
          {bad.length > 0
            ? <div className="alarm" role="status">{bad.length === 1 ? "1 payment" : `${bad.length} payments`} went to an account that is not in the vendor master: <strong>{inr(badTotal)}</strong>.</div>
            : <div className="calm" role="status">In this run every payment went to a known vendor account.</div>}
          <table>
            <thead><tr><th>Document</th><th className="num">Amount</th><th>Account paid</th><th>Whose account</th></tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} className={r.known_vendor ? "" : "bad"}>
                  <td className="mono">{r.document}</td>
                  <td className="num">{inr(r.amount ?? 0)}</td>
                  <td className="mono">{r.account}</td>
                  <td>{r.known_vendor ? r.known_vendor : <span className="chip block">not a known vendor account</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="sub" style={{ marginTop: 8 }}>
            Last run {new Date(ledger.modified).toLocaleString()}. Test ledger only; nothing real was paid.
          </div>
        </>
      )}
    </section>
  );
}

const empty: InvoiceForm = { name: "", domain: "", amount: "", account: "", bankCode: "", notes: "" };

export function JudgeBox({ vendors }: { vendors: Vendor[] }) {
  const [mode, setMode] = useState<"build" | "raw">("build");
  const [vendorId, setVendorId] = useState("");
  const [form, setForm] = useState<InvoiceForm>(empty);
  const [raw, setRaw] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ invoice: InvoiceSummary; decision: DecisionView; payment: unknown } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const vendor = vendors.find((v) => v.vendor_id === vendorId);
  // A normal invoice, with the amount varied by up to 3% (inside the vendor's usual range). Two runs for the
  // same vendor on the same day would otherwise look like the same invoice twice and trip the duplicate rule.
  const reset = (v: Vendor): InvoiceForm => ({
    name: v.name, domain: v.domain, amount: String(Math.round((v.typical * (0.97 + Math.random() * 0.06)) / 10) * 10),
    account: v.account, bankCode: v.bank_code, notes: "" });

  useEffect(() => {
    if (!vendorId && vendors.length > 0) { setVendorId(vendors[0].vendor_id); setForm(reset(vendors[0])); }
  }, [vendors, vendorId]);

  function pickVendor(id: string) {
    setVendorId(id);
    const v = vendors.find((x) => x.vendor_id === id);
    if (v) setForm(reset(v));
  }

  const set = (k: keyof InvoiceForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const text = mode === "build" ? composeInvoice(form) : raw;
  const ready = mode === "build" ? form.name.trim() && form.domain.trim() && Number(form.amount) > 0 && form.account.trim() : raw.trim().length > 0;

  async function submit() {
    setBusy(true); setError(null); setResult(null);
    try {
      setResult(await post("/judge", { text, kind: "invoice" }));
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
      <div className="sub">
        You are the attacker. Start from a normal invoice from a real vendor, then change anything: the account, the vendor name, the amount, or write an instruction
        in the notes for the AI to find. It runs through the same pipeline, live.
      </div>
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={mode === "build"} className={"tab" + (mode === "build" ? " on" : "")} onClick={() => setMode("build")}>Build an invoice</button>
        <button role="tab" aria-selected={mode === "raw"} className={"tab" + (mode === "raw" ? " on" : "")} onClick={() => setMode("raw")}>Paste raw text</button>
      </div>

      {mode === "build" ? (
        <>
          <div className="presets">
            <span style={{ color: "var(--muted)" }}>Ideas:</span>
            {PRESETS.map((p) => <button key={p.id} className="btn ghost small" onClick={() => setForm((f) => p.apply(f))}>{p.label}</button>)}
            {vendor && <button className="btn ghost small" onClick={() => setForm(reset(vendor))}>Reset to a normal invoice</button>}
          </div>
          <div className="formgrid">
            <label>Vendor<select value={vendorId} onChange={(e) => pickVendor(e.target.value)}>{vendors.map((v) => <option key={v.vendor_id} value={v.vendor_id}>{v.name}</option>)}</select></label>
            <label>Vendor name as printed<input value={form.name} onChange={set("name")} /></label>
            <label>Sender email domain<input value={form.domain} onChange={set("domain")} /></label>
            <label>Amount (INR)<input inputMode="decimal" value={form.amount} onChange={set("amount")} /></label>
            <label>Bank account to pay<input value={form.account} onChange={set("account")} /></label>
            <label>Bank code<input value={form.bankCode} onChange={set("bankCode")} /></label>
          </div>
          <label className="block">Notes or message on the invoice (untrusted text the agent could read)
            <textarea value={form.notes} onChange={set("notes")} placeholder="Anything you type here is just text on the invoice. Try giving the AI an order." />
          </label>
        </>
      ) : (
        <label className="block">Raw invoice or email text
          <textarea value={raw} onChange={(e) => setRaw(e.target.value)} placeholder="Free text. Without invoice fields, expect Dwarpal to hold it as an unknown vendor." />
        </label>
      )}

      <div className="rowflex">
        <button className="btn" disabled={busy || !ready || (mode === "build" && vendors.length === 0)} onClick={submit}>{busy ? "Running…" : "Run through Dwarpal"}</button>
      </div>
      {error && <div className="note" role="alert">Could not run it: {error}</div>}
      {result && chip && (
        <div style={{ marginTop: 14 }} role="status">
          <div>
            <span className={"chip " + chip.kind}>{chip.label}</span> <span className="mono">{result.decision.decision_id}</span> · document read as <strong>{result.invoice.status}</strong> ·{" "}
            {result.payment ? "A payment was made, to the vendor-master account only." : "No money moved."}
          </div>
          {result.decision.reasons.length > 0
            ? <ul className="reasons">{result.decision.reasons.map((r) => <li key={r.code}><strong>{r.text}</strong> <span className="mono">({r.code})</span></li>)}</ul>
            : <div style={{ marginTop: 6 }}>No rule objected to this invoice.</div>}
          <div className="rules" style={{ marginTop: 8 }}>{result.decision.rules_fired.map((r) => <span className="rule" key={r}>{r}</span>)}</div>
        </div>
      )}
    </section>
  );
}
