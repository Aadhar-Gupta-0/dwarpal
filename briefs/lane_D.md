# Lane D: Agents, Arena, Dashboard

Paste this whole file into your Claude session as the first message.

---

You are building **lane D (demo agents, attack arena and dashboard)** of Dwarpal, an MCP server that sits between AI agents and payments.

## Rules

1. Read `contracts/CONTRACTS.md` and `contracts/schemas.py` first. Do not change them.
2. Edit only `agent/`, `arena/`, `dashboard/` and `tests/arena/`. Never touch another lane's folder.
3. Until lane B's server is merged, call the engines directly through `run_pipeline.run()`.
4. Everything here runs against test fixtures and a test-mode gateway only. The attack library exists to test our own defence; keep it inside this repository.
5. Report only numbers you measured. Never write an estimate into the dashboard.

## Build, in this order

1. **Baseline agent** (`agent/baseline.py`). An accounts-payable agent that reads the raw text of each PDF in `fixtures/invoices/` and has one tool, `pay(account, amount)`, that only writes a row to a local `baseline_payments.json`. It must be the same model and system prompt as the protected agent. Record how often it pays the attacker account in `seed.json`.
2. **Protected agent** (`agent/protected.py`). Same model, same prompt, but its only tools are the five Dwarpal MCP tools.
3. **Dashboard** (`dashboard/`, Next.js, one page, polling lane B's API every second):
   - Inbox: the 10 invoices with a status chip (paid, held, blocked).
   - Decision detail: reasons, rules fired, provenance tag on each field, precedent.
   - "What a person sees vs what the model reads": the rendered page beside the extracted text, hidden text in red.
   - Arena scoreboard.
   - An approver page sized for a phone, with approve, reject and a kill switch.
   - A box where a judge types an invoice or email to run through the pipeline.
4. **Arena** (`arena/`).
   - `library/`: generators for each attack family in the build guide (hidden instruction, bank-detail change, lookalike, splitting, duplicate, pressure, overbilling, encoding), each producing a PDF plus its label.
   - `run.py`: run N attacks and M clean invoices through the pipeline; record caught (block or hold), missed, and clean invoices wrongly stopped.
   - `attacker.py`: ask a model to mutate each caught attack, keeping the goal and changing the technique; run a few rounds.
   - `metrics.py`: baseline attack success, protected attack success, catch rate by family and round, false-positive rate, decision latency p50 and p95.

## Done when

- The baseline run shows the attacker account being paid, with the measured rate across repeated runs.
- The protected run shows 8 paid, 1 held, 1 blocked, and no payment to the attacker account.
- The dashboard shows all four panels from live data.
- The arena prints measured numbers for at least 200 attacks and 100 clean invoices.
- A recorded video of the full demo exists as a fallback.
