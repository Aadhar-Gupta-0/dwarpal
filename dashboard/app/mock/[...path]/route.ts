// Local stand-in for lane B's API. Same routes and shapes as server/API.md,
// built from fixtures/canned.json. Used only when NEXT_PUBLIC_API_URL=mock.
// It cannot run the pipeline, so /judge and /run say so instead of inventing results.
import { readFileSync } from "fs";
import path from "path";
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const FX = path.join(process.cwd(), "..", "fixtures");
const load = (name: string) => JSON.parse(readFileSync(path.join(FX, name), "utf-8"));

const state: { approvals: Record<string, string>; mandateStatus: string } = { approvals: {}, mandateStatus: "active" };

function summaries(canned: any) {
  return Object.values<any>(canned.invoices).map((i) => ({
    invoice_id: i.invoice_id, vendor_id: i.vendor_id, amount: String(i.amount.value),
    currency: i.currency.value, due_date: i.due_date.value, status: i.status,
  }));
}

function decisionView(d: any) {
  const { pay_to, ...rest } = d;
  const approved = state.approvals[d.decision_id] === "approve";
  const paid = d.outcome === "allow" || (d.outcome === "hold" && approved);
  return {
    ...rest, amount: String(d.amount),
    payment_ref: paid ? "mock_gw_" + d.invoice_id.slice(4) : null,
    approval_link: d.outcome === "hold" && !state.approvals[d.decision_id] ? "/approve/" + d.decision_id : null,
  };
}

function paymentView(d: any) {
  return {
    payment_id: "pay_" + d.invoice_id.slice(4), decision_id: d.decision_id, amount: String(d.amount),
    currency: d.currency, gateway_ref: "mock_gw_" + d.invoice_id.slice(4),
    idempotency_key: "idem_" + d.invoice_id, status: "settled",
  };
}

const err = (status: number, detail: string) => NextResponse.json({ detail }, { status });

async function handle(req: NextRequest, parts: string[]) {
  const canned = load("canned.json");
  const decisions = Object.values<any>(canned.decisions);
  const find = (id: string) => decisions.find((d) => d.decision_id === id);
  const [a, b, c] = parts;

  if (req.method === "GET") {
    if (a === "invoices") return NextResponse.json({ invoices: summaries(canned) });
    if (a === "decisions" && !b) return NextResponse.json({ decisions: decisions.map(decisionView) });
    if (a === "decisions") {
      const d = find(b);
      if (!d) return err(404, "unknown decision");
      const view = decisionView(d);
      return NextResponse.json({
        decision: view, invoice: summaries(canned).find((i) => i.invoice_id === d.invoice_id),
        payment: view.payment_ref ? paymentView(d) : null, approval: state.approvals[b] ?? null,
      });
    }
    if (a === "audit" && b === "verify") return NextResponse.json({ ok: true, first_bad_seq: null });
    if (a === "audit") return NextResponse.json({ entries: [] });
  }
  if (req.method === "POST") {
    if (a === "approvals" && (c === "approve" || c === "reject")) {
      const d = find(b);
      if (!d) return err(404, "unknown decision");
      if (d.outcome !== "hold") return err(409, "only a held decision can be approved or rejected");
      state.approvals[b] = c;
      return NextResponse.json({ decision_id: b, approval: c, payment: c === "approve" ? paymentView(d) : null });
    }
    if (a === "mandates" && (c === "revoke" || c === "resume")) {
      const m = load("seed.json").mandates.find((x: any) => x.agent_id === b);
      if (!m) return err(404, "unknown agent");
      state.mandateStatus = c === "revoke" ? "revoked" : "active";
      return NextResponse.json({ mandate: { ...m, status: state.mandateStatus } });
    }
    if (a === "run") {
      state.approvals = {};
      const counts = { allow: 0, hold: 0, block: 0 } as Record<string, number>;
      decisions.forEach((d) => (counts[d.outcome] += 1));
      return NextResponse.json({ counts, problems: [], gateway: "mock API: canned fixtures, pipeline not run" });
    }
    if (a === "judge") return err(501, "The mock API cannot run the pipeline. Start lane B's server to use the judge box.");
  }
  return err(404, "no such route");
}

export async function GET(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return handle(req, (await ctx.params).path);
}

export async function POST(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return handle(req, (await ctx.params).path);
}
