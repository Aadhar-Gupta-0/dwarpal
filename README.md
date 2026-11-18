# Dwarpal

The trust layer every AI agent must pay through. An MCP server that sits
between an agent and the money: the agent holds no payment credentials and can
only ask; deterministic code decides.

> The model that reads the attacker's text should never be the one that approves the payment.

## Status: step 0

Contracts are frozen, fixtures exist, and every engine is a **stub** that
returns canned answers in the right shape. The pipeline runs end to end, so
each lane can swap in real code without waiting for the others.

| Part | State |
|---|---|
| `contracts/` | Frozen. Read `CONTRACTS.md` first. |
| `fixtures/` | 10 invoice PDFs, seed data, canned stub answers, expected outcomes |
| `audit/` | Real: hash-chained log, in memory |
| `pay/` | Stub gateway, real safety checks |
| `guard/` `know/` `mandate/` `reconcile/` `memory/` | Stubs |
| `server/` `agent/` `arena/` `dashboard/` | Empty |

## Run it

    pip install -r requirements.txt
    python run_pipeline.py
    python -m pytest -q

`run_pipeline.py` must print `PIPELINE OK` on `main` at every checkpoint.
To regenerate the fixtures: `python fixtures/make_fixtures.py`.

## Lanes

Each person opens one Claude session and pastes their brief as the first message.

| Lane | Folders | Brief |
|---|---|---|
| A: Guard | `guard/` | `briefs/lane_A.md` |
| B: Server (integrator) | `server/` `mandate/` `pay/` `audit/` `store.py` | `briefs/lane_B.md` |
| C: Know + memory | `know/` `reconcile/` `memory/` | `briefs/lane_C.md` |
| D: Agents + proof | `agent/` `arena/` `dashboard/` | `briefs/lane_D.md` |

## Rules

1. Each session edits only its own folders.
2. `contracts/` is read-only; only the lane B human changes it, with everyone's agreement.
3. One branch per lane, merged to `main` at each checkpoint.
4. If a lane is behind at a checkpoint, its stub stays in.
5. A human reads every merge.
6. Gateway test mode only. Never commit keys; `.env` is ignored.

All vendor names, accounts and domains in `fixtures/` are fictional.
