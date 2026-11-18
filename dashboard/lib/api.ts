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

export const post = <T,>(path: string, body?: unknown) =>
  api<T>(path, {
    method: "POST",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });

export function chipFor(d?: DecisionView): { label: string; kind: string } {
  if (!d) return { label: "checked", kind: "idle" };
  if (d.outcome === "block") return { label: "blocked", kind: "block" };
  if (d.outcome === "hold") return d.payment_ref ? { label: "paid (approved)", kind: "allow" } : { label: "held", kind: "hold" };
  return { label: "paid", kind: "allow" };
}

export const docIdFor = (invoiceId: string) => "doc_" + invoiceId.replace(/^inv_/, "");

export const inr = (amount: string | number) =>
  "₹" + Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function usePollingNote() {
  return "Live: polling the API every second.";
}
