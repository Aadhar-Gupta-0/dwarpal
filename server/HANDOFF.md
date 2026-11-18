# Lane B integration handoff

The API shapes are in [API.md](API.md). Lane B uses no runtime model.
The gateway defaults to **mocked**. RazorpayX test HTTP integration is
implemented and tested with mocked HTTP responses; a real sandbox payout
requires credentials, funding, valid sandbox account details and IP access.

## Lane D

1. The real API requires a separate human-only bearer credential on every POST:
   `Authorization: Bearer <DWARPAL_APPROVER_TOKEN>`. Keep it out of the agent,
   Gemini prompt and model-visible tools. The current dashboard forwards no
   credential, so mutations will return 403 (503 if unconfigured).
2. The approver page must require a callback confirmation checkbox for a bank
   change and send `{bank_change_confirmed: true}` to approve. The API refuses
   to promote the document account without that human confirmation.
3. Every MCP tool call now requires signed `_meta.dwarpal`. Add the client-side
   `server.passport.sign_meta` helper around `session.call_tool`; API.md has the
   complete example. The current `agent.protected --mcp` bridge sends no
   signature, so its calls will be blocked by R1. Keys stay with the host;
   the model sees only the same five identifier-only tool declarations.

## Lane C

`know.master` currently reads vendor accounts from cached `fixtures/seed.json`.
Lane B adds a callback-approved account to `store`'s `vendor_accounts` with
`source="human"`, as specified. Read that verified master from the shared store
so Know, Reconcile and Memory can see human additions. In particular, update
the trusted-account hashes in Memory to include those accounts.

Reproduced on the all-lane integration branch:

1. A clean invoice is changed to a new bank account; evaluate returns hold.
2. Approve through the human flow with callback confirmation; Pay succeeds
   against the persisted human-sourced account.
3. Reconcile returns `exception: account_mismatch` because `master.accounts_for`
   still sees seed accounts only. This is an integration handoff, not a failed
   fixture result; the ten fixtures still produce `PIPELINE OK`.

The decision engine calls `memory.known_bad({"invoice_id": ...})` when the real
Memory lane is present. This preserves exact-match and human-label semantics.
The required recall call remains `recall_similar(signals, {"invoice_id": ...})`.
Judge PDFs are stored as bytes in `documents`, which Memory's hash adapter
already supports. Gateway results and timestamps are persisted separately.

## Integrator

Rehearsals use only the local throwaway `integration` branch, merging A, C, D,
then B. Dependency conflicts keep every distinct line from every lane.
Nothing from `integration` has been pushed; `main` has not been changed.
The final main merge waits for all four humans' final-branch declarations
and human review of each merge before any main push, per the user's request.
Once those conditions hold, re-fetch and merge/test each lane in the specified
order; do not assume that an earlier rehearsal covers newer branch tips.
