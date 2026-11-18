# Dwarpal ↔ Gaitway bridge

Branch `gaitway-bridge`. Needs the Dwarpal owner's agreement before it merges:
it touches `pay/` (lane B) and `server/`. `contracts/` is not touched.

Dwarpal decides whether a payment should happen. Gaitway holds the money and moves it.

## 1. Gaitway as Dwarpal's payment rail

`DWARPAL_GATEWAY=gaitway` adds a third gateway mode beside `mocked` and `razorpay_test`.
When Dwarpal releases a payment, `pay.gateway.create_payout` calls Gaitway
`POST {GAITWAY_API_BASE}/v1/transfers` with the agent's Gaitway key:

```json
{ "sellerId": "<vendor account's gaitway_seller_id>", "amountMicros": "<converted>", "reference": "<idempotency key>" }
```

with headers `Authorization: Bearer <GAITWAY_AGENT_KEY>` and `Idempotency-Key: <idempotency key>`.
The money leaves that agent's Gaitway wallet. The returned payout has `mode: "gaitway"`,
`id` = the Gaitway charge ID, `status: "processed"`.

- A vendor account is payable through Gaitway only if its stored row has
  `gaitway_seller_id` (new optional field). Without it the payout raises `GatewayError`.
- Gaitway error bodies are never surfaced, matching the existing RazorpayX rule.

## 2. Dwarpal as Gaitway's policy hook

`POST /gaitway/policy` answers Gaitway's policy hook (Gaitway `context.md` §8). The
business sets its Gaitway policy hook URL to `http(s)://<dwarpal>/gaitway/policy`.

- Requests must carry `gaitway-signature`: hex HMAC-SHA256 of the raw body with
  `GAITWAY_HOOK_SECRET`. Otherwise 401.
- The Gaitway agent maps to a Dwarpal agent via the agent row's optional `gaitway_agent_id`;
  the Gaitway seller maps to a vendor via a verified vendor account's `gaitway_seller_id`.
- Outcomes, from the agent's Dwarpal mandate:

| Condition | Outcome | Reason (fixed `REASON_TEXT`) |
|---|---|---|
| Agent not mapped or not active | block | `passport` |
| Mandate paused, revoked or expired | block | `mandate_inactive` |
| Seller not mapped, or vendor outside the allow-list | hold | `new_vendor` |
| Amount above approval threshold | hold | `approval_threshold` |
| Amount above per-payment cap | hold | `per_payment_cap` |
| Would exceed daily cap (credential, transfer) | hold | `daily_cap` |
| None of the above | allow | — |

Every decision appends one audit entry with actor `gaitway_policy`. `approvalLink` is
always `null`: Gaitway keeps no pending state, so after a human approves on Dwarpal's
side the agent simply retries.

## Settings

| Name | Used by | Example |
|---|---|---|
| `DWARPAL_GATEWAY` | rail | `gaitway` |
| `GAITWAY_API_BASE` | rail | `http://localhost:8787` |
| `GAITWAY_AGENT_KEY` | rail | must start with `gw_test_agt_` |
| `GAITWAY_HOOK_SECRET` | hook | the `secret` returned by Gaitway `PUT /v1/policy-hook` |
| `GAITWAY_INR_PER_USD` | both | `83` |

Dwarpal refuses to start if any setting contains `gw_live_`.

## ⚠️ Rupee conversion is a TEST-ONLY stand-in

Dwarpal works in rupees; Gaitway in US-dollar micros. The bridge converts with the
fixed rate `GAITWAY_INR_PER_USD`, rounding down to a whole micro
(₹1.00 at 83 → 12048 micros). This is not a real exchange rate and must be replaced by
a signed currency partner before any live use.

## Running both together

1. Start Gaitway (API on 8787, `VAULT_DRIVER=memory` or `chain`).
2. In Gaitway, create a business, an agent (copy its `gw_test_agt_…` key), fund its
   wallet, and a seller per vendor. Set the policy hook to `http://localhost:8000/gaitway/policy`
   and copy the secret.
3. In Dwarpal's store, set `gaitway_agent_id` on the agent row and `gaitway_seller_id` on
   each vendor account you want payable.
4. Start Dwarpal with the settings above and `DWARPAL_GATEWAY=gaitway`.

Tests: `python -m pytest tests/server/test_gaitway_gateway.py tests/server/test_gaitway_policy.py -q`.
