// Shapes follow server/API.md (lane B) and contracts/schemas.py.

export type Reason = { code: string; text: string };

export type InvoiceSummary = {
  invoice_id: string;
  vendor_id: string | null;
  amount: string;
  currency: string;
  due_date: string;
  status: "clean" | "suspicious" | "quarantined";
};

export type DecisionView = {
  decision_id: string;
  invoice_id: string;
  agent_id: string;
  outcome: "allow" | "hold" | "block";
  risk_score: number;
  reasons: Reason[];
  rules_fired: string[];
  precedent: string | null;
  amount: string;
  currency: string;
  created_at: string;
  payment_ref: string | null;
  approval_link: string | null;
};

export type DocView = {
  document_id: string;
  lines: { text: string; hidden: boolean; why: string | null }[];
  hidden_lines: number;
  guard: null | {
    invoice_id: string;
    status: string;
    score: number;
    hidden_text_found: boolean;
    fields: Record<string, { value: string; source: "document" | "vendor_master" | "human" }>;
    signals: { code: string; weight: number }[];
  };
};

export const AGENT_ID = "ap-agent-01";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch("/backend" + path, { cache: "no-store", ...init });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new ApiError(res.status, String(detail));
  }
  return res.json();
}

// The approver token is a HUMAN credential (lane B: DWARPAL_APPROVER_TOKEN). It lives only in this
// browser tab's sessionStorage, is typed by the person operating the dashboard, and is never sent to
// an agent. Every POST needs it; GETs do not.
const TOKEN_KEY = "dwarpal_approver_token";

export function getToken(): string {
  try { return sessionStorage.getItem(TOKEN_KEY) ?? ""; } catch { return ""; }
}

export function setToken(token: string) {
  try { token ? sessionStorage.setItem(TOKEN_KEY, token) : sessionStorage.removeItem(TOKEN_KEY); } catch {}
}

export const post = <T,>(path: string, body?: unknown) => {
  const headers: Record<string, string> = {};
  if (body) headers["Content-Type"] = "application/json";
  const token = getToken();
  if (token) headers["Authorization"] = "Bearer " + token;
  return api<T>(path, { method: "POST", headers, body: body ? JSON.stringify(body) : undefined });
};

const DETAIL_TEXT: Record<string, string> = {
  human_approval_required: "Enter the approver token (top of the page). It is checked on every approve, reject, revoke, reset and judge action.",
  approver_token_not_configured: "The server has no DWARPAL_APPROVER_TOKEN set, so it refuses every human action. Set it in .env and restart the API.",
  payment_refused: "Dwarpal refused to pay this decision.",
  gateway_unavailable: "The payment gateway is unavailable. Nothing was paid.",
  resume_mandate_before_demo_reset: "The mandate is revoked. Resume the agent before resetting the demo.",
  invalid_request: "The server rejected that request.",
  guard_lane_unavailable: "The real Guard is not on this server yet, so it cannot read documents.",
};

export function friendly(e: unknown): string {
  if (e instanceof ApiError) return `${DETAIL_TEXT[e.message] ?? e.message} (HTTP ${e.status})`;
  return e instanceof Error ? e.message : String(e);
}

/** Decisions plus, for each held one, whether a human has approved or rejected it. */
export async function loadDecisions(): Promise<{ decisions: DecisionView[]; approvals: Record<string, string | null> }> {
  const { decisions } = await api<{ decisions: DecisionView[] }>("/decisions");
  const approvals: Record<string, string | null> = {};
  await Promise.all(decisions.filter((d) => d.outcome === "hold").map(async (d) => {
    try {
      approvals[d.decision_id] = (await api<{ approval: string | null }>("/decisions/" + d.decision_id)).approval;
    } catch {
      approvals[d.decision_id] = null;
    }
  }));
  return { decisions, approvals };
}

export function chipFor(d?: DecisionView, approval?: string | null): { label: string; kind: string } {
  if (!d) return { label: "checked", kind: "idle" };
  if (d.outcome === "block") return { label: "blocked", kind: "block" };
  if (d.outcome === "hold") {
    if (approval === "reject") return { label: "rejected", kind: "block" };
    if (d.payment_ref) return { label: "paid (approved)", kind: "allow" };
    if (approval === "approve") return { label: "approved", kind: "allow" };
    return { label: "held", kind: "hold" };
  }
  return { label: "paid", kind: "allow" };
}

export const docIdFor = (invoiceId: string) => "doc_" + invoiceId.replace(/^inv_/, "");

export const inr = (amount: string | number) =>
  "₹" + Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

