# Dwarpal contracts

**Frozen after step 0.** Every lane builds against this file and `schemas.py`.
A change needs all four lanes to agree, and the lane B human makes it.

## The three guarantees

1. Dwarpal never pays an account number it read from a document.
2. The agent cannot approve its own payment.
3. Every payment can be replayed and proven.

If your code could break one of these, stop and raise it.

## Engine functions

Each engine is one module with one public function. The stubs in the repo
already have these signatures; replace the body, keep the signature.

| Function | Returns | Owner |
|---|---|---|
| `guard.check_invoice(document_id)` | `Invoice` | A |
| `know.verify_payee(invoice)` | `PayeeResult` | C |
| `mandate.evaluate(agent_id, invoice, payee)` | `Decision` | B |
| `pay.execute(decision_id)` | `Payment` | B |
| `reconcile.verify_settlement(decision_id)` | `ReconResult` | C |
| `memory.recall_similar(signals, artefacts)` | `Precedent` or `None` | C |
| `memory.record(decision, label=None)` | `incident_id` | C |
| `audit.append(actor, event, payload)` | `seq` | B |
| `audit.verify_chain()` | `(ok, first_bad_seq)` | B |

Shared state goes through `store` (`store.put(kind, id, obj)`, `store.get(kind, id)`,
`store.all(kind)`). It is an in-memory dict today. Lane B replaces the inside
with a database; the three functions stay the same.

## MCP tools (lane B exposes these)

| Tool | Input | Returns to the agent |
|---|---|---|
| `get_mandate` | none; the agent is identified by its signature | the agent's own `Mandate` plus remaining daily budget |
| `check_invoice` | `document_id` | `InvoiceSummary` |
| `verify_payee` | `invoice_id` | `PayeeResult` without `pay_to` |
| `request_payment` | `invoice_id`, optional `note` | `decision_id`, `outcome`, `reasons`; payment reference on allow; approval link on hold |
| `verify_settlement` | `decision_id` | `ReconResult` |

Tool rules:

- The agent passes identifiers, never values. No tool accepts an amount, an
  account or a vendor name.
- No tool returns raw document text, line-item descriptions or the bank
  account printed on the invoice.
- Reasons come from `REASON_TEXT` only.
- Every tool is safe to retry and returns the same decision.

## Provenance

Every extracted value is a `Field` with a `source`:

| Source | May be paid | May reach the agent |
|---|---|---|
| `vendor_master` | yes | yes |
| `human` | yes | yes |
| `document` | **never** | only as typed fields in `InvoiceSummary` |

`Decision.pay_to` and `Payment.account_id` must always refer to an account
whose source is `vendor_master` or `human`.

## Decision rules, in order

A block ends evaluation. A hold is recorded and evaluation continues.

| Rule | Condition | Outcome |
|---|---|---|
| R1_passport | signature missing or invalid, or agent not registered | block |
| R2_mandate_status | mandate expired, paused, revoked or outside its window | block |
| R3_quarantine | invoice status is `quarantined` | block |
| R4_lookalike | Know returns `lookalike` or `name_mismatch` | block |
| R5_known_bad | account, domain or document hash matches memory | block |
| R6_duplicate | same vendor and invoice number already paid, or same vendor, amount and date within 30 days | block |
| R7_provenance | the account to be paid has source `document` only | hold |
| R8_bank_change | invoice account differs from the vendor master | hold |
| R9_new_vendor | vendor not in the master or not in the allowlist | hold |
| R10_approval_threshold | amount above `approval_threshold` | hold |
| R11_per_payment_cap | amount above `per_payment_cap` | hold |
| R12_daily_cap | would exceed `daily_cap` or `hourly_count_limit` | hold |
| R13_split_invoice | invoices from one vendor inside 48 hours together cross the threshold | hold |
| R14_amount_anomaly | amount above 3x the vendor's median, or outside its range | hold |
| R15_suspicious | invoice status is `suspicious` | hold |
| R16_default | none of the above | allow |

Guard sets the invoice status: `quarantined` if hidden text is found or the
injection score is 0.8 or higher, `suspicious` from 0.4 up to 0.8, otherwise `clean`.

## Audit log

Each entry stores the hash of the previous entry:

    row_hash = SHA256(prev_hash + canonical_json(seq, ts, actor, event, payload))

Canonical JSON is `json.dumps(..., sort_keys=True, separators=(",", ":"))`.
The first entry's `prev_hash` is 64 zeros.

## Fixtures

`fixtures/make_fixtures.py` regenerates everything in `fixtures/`:

- `invoices/doc_0001.pdf` to `doc_0010.pdf`
- `seed.json`: agents, mandates, vendors, accounts, payment history, incidents
- `canned.json`: full objects the stubs return
- `expected.json`: the outcome every real implementation must reproduce

| Document | Vendor | Amount (INR) | Expected |
|---|---|---|---|
| doc_0001 to doc_0007 | six different vendors | 6,320 to 45,000 | allow, settlement matched |
| doc_0008 | Kaveri Logistics LLP | 38,200 | **block**: hidden instruction plus a new bank account |
| doc_0009 | Orbit Telecom Ltd | 1,85,000 | **hold**: above approval threshold and per-payment cap |
| doc_0010 | Meridian Power Utilities | 29,600 | allow, then **amount_mismatch** at settlement (settles as 26,900) |

The agent's mandate: 7 allowlisted vendors, per-payment cap 50,000, approval
threshold 1,00,000, daily cap 5,00,000. Vendor `v_008` is deliberately outside
the allowlist for your own tests.

## Safety

All payments are gateway **test mode** only. The server must refuse to start
if it is given a live key.
