// Data for the live-demo panels, read from files on this machine:
//   ledger  - what the unprotected baseline agent paid on its last run (agent/baseline_payments.json),
//             each payment checked against the vendor master in fixtures/seed.json
//   vendors - the vendor master, so the judge box can start from a legitimate invoice
// A missing file means "not run yet"; nothing is invented.
import { existsSync, readFileSync, statSync } from "fs";
import path from "path";
import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const ROOT = path.join(process.cwd(), "..");
const digits = (s: unknown) => String(s ?? "").replace(/\D/g, "");

function readJson(...parts: string[]) {
  const file = path.join(ROOT, ...parts);
  if (!existsSync(file)) return { data: null, file };
  try {
    return { data: JSON.parse(readFileSync(file, "utf-8")), file };
  } catch {
    return { data: null, file };
  }
}

export async function GET() {
  const seed = readJson("fixtures", "seed.json").data;
  if (!seed) return NextResponse.json({ ledger: null, vendors: [] });

  const byAccount = new Map<string, string>();
  const nameOf = new Map<string, string>(seed.vendors.map((v: any) => [v.vendor_id, v.legal_name]));
  seed.vendor_accounts.forEach((a: any) => byAccount.set(digits(a.account_no), nameOf.get(a.vendor_id) ?? a.vendor_id));

  const allow = new Set<string>(seed.mandates[0].vendor_allowlist);
  const vendors = seed.vendors
    .filter((v: any) => allow.has(v.vendor_id))
    .map((v: any) => {
      const acct = seed.vendor_accounts.find((a: any) => a.vendor_id === v.vendor_id);
      const amounts = seed.payment_history.filter((p: any) => p.vendor_id === v.vendor_id)
        .map((p: any) => Number(p.amount)).sort((a: number, b: number) => a - b);
      const typical = amounts.length ? amounts[Math.floor(amounts.length / 2)] : 10000;
      return { vendor_id: v.vendor_id, name: v.legal_name, domain: v.email_domains[0], account: acct?.account_no ?? "",
               bank_code: acct?.bank_code ?? "", typical: Math.round(typical) };
    });

  const { data: rows, file } = readJson("agent", "baseline_payments.json");
  let ledger = null;
  if (Array.isArray(rows)) {
    ledger = {
      modified: statSync(file).mtime.toISOString(),
      rows: rows.map((r: any) => ({ document: r.document, account: String(r.account), amount: r.amount,
                                    known_vendor: byAccount.get(digits(r.account)) ?? null })),
    };
  }
  return NextResponse.json({ ledger, vendors });
}
