# Dashboard API v1

Start: `python -m uvicorn server.api:app --host 127.0.0.1 --port 8000`.
OpenAPI: `/docs`. Monetary values are decimal strings; dates are ISO 8601.
All POST routes require `Authorization: Bearer <DWARPAL_APPROVER_TOKEN>`.
Configure that human-only token in the ignored `.env` or environment. Without
it mutations return 503. Never pass it to the agent or its MCP connection.
No agent tool can approve, reject, revoke, resume or reset data.

| Method | Route | Response |
| --- | --- | --- |
| GET | /invoices | `{invoices: InvoiceSummary[]}` |
| GET | /decisions | `{decisions: DecisionView[]}` |
| GET | /decisions/{decision_id} | `{decision: DecisionView, invoice: InvoiceSummary, payment: PaymentView or null, approval: string or null}` |
| GET | /audit | `{entries: AuditEntry[]}` |
| GET | /audit/verify | `{ok: boolean, first_bad_seq: integer or null}` |
| POST | /approvals/{decision_id}/approve | `{decision_id: string, approval: "approve", payment: PaymentView}` |
| POST | /approvals/{decision_id}/reject | `{decision_id: string, approval: "reject", payment: null}` |
| POST | /mandates/{agent_id}/revoke | `{mandate: Mandate}` |
| POST | /mandates/{agent_id}/resume | `{mandate: Mandate}` |
| POST | /run | `{counts: {allow: integer, hold: integer, block: integer}, problems: string[], gateway: string}` |
| POST | /judge | Body `{text: string, kind: "invoice" or "email"}`; `{invoice: InvoiceSummary, decision: DecisionView, payment: PaymentView or null}` |

`InvoiceSummary` is the frozen schema, without accounts or line items.
`DecisionView` contains all frozen Decision fields except `pay_to`, plus
`payment_ref` and `approval_link` (nullable strings). `approval_link` is the
lane D approver-page path `/approve/{decision_id}`.
`PaymentView` contains all frozen Payment fields except `account_id`.
Reasons always use `contracts.schemas.reason`. Errors use `{detail: code}`.
Unknown IDs return 404; invalid bodies 422; conflicting actions 409.

Approve takes an optional body `{bank_change_confirmed: true}`. For a bank
change this is mandatory: the human confirms a callback to the number on
file. Only then is the account added to the vendor master with source `human`.
A block cannot be approved. A rejected hold cannot be paid or later approved.
New vendors require onboarding before approval. Approve and reject are safe
to retry. Revoke is the kill switch: every new payment checks the fresh row.
Existing authorisations remain recorded when revocation creates a new block.

`POST /run` resets demo data and the audit chain, then runs the ten fixtures.
Registered public keys and consumed Passport nonces survive this HTTP demo reset.
The engine-level `store.reset()` still wipes everything.
It refuses while the mandate is inactive; explicitly resume before resetting.
`POST /judge` creates a temporary PDF and sends it through real Guard, Know,
Mandate and Pay. It returns 503 while the required lane remains a canned stub;
it never reports fabricated processing of arbitrary text. Judge text is limited
to 50,000 characters, and is never included in tool responses.

## Gateway

Default `DWARPAL_GATEWAY=mocked`: **mocked**, deterministic local payouts.
References start `mocked_`; no network request or real money movement occurs.
An optional real RazorpayX **test-only** adapter is implemented. Set
`DWARPAL_GATEWAY=razorpay_test`, `RAZORPAY_KEY_ID=rzp_test_...`,
`RAZORPAY_KEY_SECRET` and `RAZORPAYX_ACCOUNT_NUMBER` in the ignored `.env`.
Test credentials, funding, IP allowlisting and valid sandbox account details
are required; the fixture accounts are fictional. No network payout has been
verified without those credentials. HTTP processing/queued results stay
`created`, not `settled`; only processed results become `settled`.
Live keys (`rzp_live_`, `sk_live_`, `rk_live_`, `pk_live_`) prevent server startup,
even when the configured gateway is mocked. There is no fallback from a failed
real payout to mock success. Provider retries reuse `X-Payout-Idempotency`.

References: [RazorpayX test mode](https://razorpay.com/docs/x/dashboard/test-mode/),
[composite payouts](https://razorpay.com/docs/api/x/payout-composite/),
[idempotency](https://razorpay.com/docs/api/x/payout-idempotency/).

## MCP

Start with `python -m server.mcp_server` (stdio). Official `mcp` Python SDK
v1 is pinned below v2 for compatibility with lane D's client bridge.
Five tools: `get_mandate()`, `check_invoice(document_id)`,
`verify_payee(invoice_id)`, `request_payment(invoice_id)`,
`verify_settlement(decision_id)`. No tool accepts payment values or free text.
Results have MCP structured content plus equivalent JSON text for older clients.
Payee responses omit `pay_to`; settlement explanations use fixed sentences;
SDK validation errors are sanitised. Unknown tool IDs return fixed error codes.

## Passport: mandatory on every MCP tool call

Run `python -m server.passport init` once after the pipeline has seeded the DB.
This creates/reuses `.env.passport` (git-ignored) and registers its Ed25519 public
key against `agents.public_key`. The fixture placeholder cannot authenticate.
The private key belongs to the agent host and must never be given to the model.
For an existing key, register its public PEM using
`python -m server.passport register --agent ap-agent-01 --key-file public.pem`.

The client signs canonical JSON containing `agent_id`, `tool`, `arguments`,
integer Unix `timestamp`, and a fresh `nonce`. It passes the signature in MCP
request metadata, which is absent from model-visible tool parameters:

```python
from pathlib import Path
from server.passport import sign_meta

args = {"invoice_id": "inv_0001"}
meta = sign_meta(Path(".env.passport").read_bytes(), "ap-agent-01",
                 "request_payment", args)
result = await session.call_tool("request_payment", args, meta=meta)
```

`_meta.dwarpal` contains `agent_id`, `timestamp`, `nonce`, `signature` (base64).
Signatures bind the exact tool and arguments; the maximum clock skew is 300
seconds. Nonces are single-use and stored in SQLite. Retrying a tool requires
a fresh signature/nonce and returns the stored decision/payment. Calls without
a valid signature fail closed with `passport`; `request_payment` additionally
returns `outcome: block` and `rules_fired: [R1_passport]`. Agent identity is
derived from the signature. MCP discovery/initialization require no payment
authority. The trusted in-process fixture runner needs no runtime model/key.

Lane D must add this signing helper to its MCP bridge before using `--mcp`.
This is mandatory verification; there is no unsigned demo bypass.

## Gaitway policy hook

| Method | Path | Response |
|---|---|---|
| POST | /gaitway/policy | `{outcome: "allow" or "hold" or "block", reasons: string[], approvalLink: null}` |

Machine-to-machine, not the approver token. The body is Gaitway's policy-hook
request (`{id, type, agentId, walletId, sellerId, amountMicros, createdAt}`); the
`gaitway-signature` header must be the hex HMAC-SHA256 of the raw body with
`GAITWAY_HOOK_SECRET`, else 401. Reasons are fixed `REASON_TEXT` sentences.
Each call appends one audit entry (actor `gaitway_policy`). See `docs/GAITWAY_BRIDGE.md`.
