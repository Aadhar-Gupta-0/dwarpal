# Dashboard API v1

Start with `python -m uvicorn server.api:app --host 127.0.0.1 --port 8000`.
OpenAPI: `/docs`. Monetary values are decimal strings; dates are ISO 8601.
This first checkpoint publishes route shapes; mutations initially return 501.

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
`payment_ref` and `approval_link` (nullable strings).
`PaymentView` contains all frozen Payment fields except `account_id`.
Reasons always use `contracts.schemas.reason`. Responses never include raw
document text or printed bank details. Errors use `{detail: string}`.

Payment gateway status: **mocked**, pending test-mode capability/credential
verification. No real money is moved. Live keys must be refused at startup.
