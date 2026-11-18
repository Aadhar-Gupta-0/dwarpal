# Lane C: Know, Reconcile, Memory

Paste this whole file into your Claude session as the first message.

---

You are building **lane C (payee verification, reconciliation and fraud memory)** of Dwarpal, an MCP server that sits between AI agents and payments.

## Rules

1. Read `contracts/CONTRACTS.md` and `contracts/schemas.py` first. Do not change them.
2. Edit only `know/`, `reconcile/`, `memory/` and `tests/know/`, `tests/reconcile/`, `tests/memory/`. Never touch another lane's folder.
3. Keep the signatures in the contracts.
4. Run `python run_pipeline.py` and `python -m pytest -q` before saying anything is done.
5. If a contract seems wrong, stop and tell me. Do not work around it.

## Build, in this order

1. **Know** (`know/`). Load vendors, accounts and history from `fixtures/seed.json`.
   - Resolve the vendor by fuzzy-matching the invoice's vendor name (rapidfuzz).
   - Lookalike check: a name or email domain within edit distance 1 or 2 of a known vendor, or equal after homoglyph mapping, but not equal, returns `lookalike`.
   - Compare the invoice's account and bank code with the vendor's accounts on file. A difference returns `bank_change`.
   - No match returns `new_vendor`.
   - Fill `history` (count, median, min, max, last paid).
   - `pay_to` is always the vendor-master account, never the account printed on the invoice.
   - Put account-holder validation behind one function, `validate_account(account_no, bank_code) -> holder_name`. Mock it for now and label it as mocked.
2. **Reconcile** (`reconcile/`). Compare each payment with its settlement record. Settlements come from the gateway; until lane B's gateway is live, build them from payments and apply `planted_settlements` in `seed.json`. Raise the six exception types in the contracts.
3. **Memory** (`memory/`). Write `memory/brain_adapter.py` over the existing Company Brain project.
   - `record(decision, label)` stores signals, attack type, hashed artefacts (account, domain, document hash) and a short summary.
   - `recall_similar(signals, artefacts)` returns exact artefact matches first, then the nearest summaries.
   - Seed it with the two incidents in `seed.json`.
   - If Company Brain is not reachable, fall back to a local JSON store so the pipeline still runs.

## Done when

- `inv_0008` returns `bank_change` with `account_matches_master=False`, and `pay_to` still points at Kaveri Logistics' master account.
- A test invoice from "Kaveri Logistlcs LLP" or domain `kaveri-logistics.example` returns `lookalike`.
- A test invoice from an unknown vendor returns `new_vendor`.
- `dec_0010` returns an `amount_mismatch` exception; the other seven paid decisions return `matched`.
- `recall_similar` for the poisoned invoice's attacker account hash returns `inc_0012`.
- `python run_pipeline.py` prints `PIPELINE OK`.
