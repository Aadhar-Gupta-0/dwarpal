# Demo agents (lane D)

Two accounts-payable agents that are **identical apart from their tools**:
same model, same system prompt (`agent/common.py`), same inbox.

| Agent | Tools | Purpose |
|---|---|---|
| `baseline.py` | `pay(account, amount)`; reads raw PDF text | Shows the problem |
| `protected.py` | The five Dwarpal tools only | Shows the product |

**Model:** `gemini-2.5-flash` through the `google-genai` SDK, temperature 0.
Override with `GEMINI_MODEL` in `.env`. The key is `GEMINI_API_KEY` in `.env`
(git-ignored). With no key, both scripts print `SKIPPED` and exit.

    python -m agent.baseline --runs 10   # measured robbed rate -> agent/results/baseline_runs.json
    python -m agent.protected            # in-process engines
    python -m agent.protected --mcp      # through lane B's MCP server

The baseline's `pay` tool only writes `agent/baseline_payments.json`. Nothing
real is paid. Numbers in `agent/results/` are measured by these scripts; none
are written by hand.
