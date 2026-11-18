# Lane B: Server, Mandate, Pay, Audit (integrator)

Paste this whole file into your Claude session as the first message.
The human on this lane also merges every other lane into `main`.

---

You are building **lane B (server and decision engine)** of Dwarpal, an MCP server that sits between AI agents and payments.

## Rules

1. Read `contracts/CONTRACTS.md` and `contracts/schemas.py` first. Do not change them without all four lanes agreeing.
2. Edit only `server/`, `mandate/`, `pay/`, `audit/`, `store.py` and `tests/server/`. Never touch another lane's folder.
3. Keep every engine signature in the contracts.
4. Run `python run_pipeline.py` and `python -m pytest -q` before saying anything is done.
5. All payments are gateway **test mode** only. The server must refuse to start on a live key.

## Build, in this order

1. **Decision engine** (`mandate/`). Replace the stub with the sixteen rules from the contracts, in order, as plain deterministic code. A block ends evaluation; a hold is recorded and evaluation continues. Reasons come from `REASON_TEXT` only. Load mandates, vendors and history from `fixtures/seed.json`. Call `memory.recall_similar` and add a `precedent` reason on a hit.
2. **Store.** Replace the inside of `store.py` with SQLite or Postgres. Keep `put`, `get`, `all`, `reset`.
3. **MCP server** (`server/mcp_server.py`) with the official MCP Python SDK. Five tools: `get_mandate`, `check_invoice`, `verify_payee`, `request_payment`, `verify_settlement`. Tools accept identifiers only and never return raw document text or the printed bank account.
4. **Dashboard API** (`server/api.py`, FastAPI): list invoices and decisions, decision detail, audit entries, plus `approve`, `reject` and `revoke_mandate`.
5. **Pay** (`pay/`). Swap the fake gateway reference for a real test-mode gateway call. Keep the three checks already in the stub: outcome must be allow or an approved hold, the account must not be document-sourced, and a retry must not pay twice.
6. **Audit.** Move the log to the database. Keep the hashing exactly as it is.
7. **Passport** (only after the checkpoint at ~5:00): verify a signature on each request against `agents.public_key`.

## Done when

- An MCP client can call `request_payment("inv_0008")` and get `block` with reasons, `request_payment("inv_0009")` and get `hold`, and `request_payment("inv_0001")` and get `allow` with a payment reference.
- Approving the hold on `inv_0009` through the API lets it be paid; rejecting it does not.
- Revoking the mandate makes the next request block with `mandate_inactive`.
- No tool response contains the attacker account or the hidden text from `doc_0008` (write this test).
- `python run_pipeline.py` prints `PIPELINE OK` and all tests in `tests/` pass.

## Integrator duties

- Merge each lane's branch at every checkpoint. `main` must always run `python run_pipeline.py`.
- If a lane is behind, leave its stub in place.
- You are the only person who edits `contracts/`.
