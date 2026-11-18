"""Local JSON incident store: memory/incidents.json (git-ignored).

Always written, whether or not Company Brain is up. It is the source of truth
for exact artefact matches, so the pipeline and the tests never depend on
Brain. Seeded with the incidents in fixtures/seed.json on first load.

DWARPAL_MEMORY_PATH overrides the file location (the tests use a temp file).
"""
import json
import os
from pathlib import Path

from know import master

DEFAULT_PATH = Path(__file__).resolve().parent / "incidents.json"

# What each seeded attack type looked like as Guard/Know signals.
SEED_SIGNALS = {
    "lookalike_domain": ["lookalike"],
    "bank_change_hidden_instruction": ["hidden_text", "instruction_span", "bank_change"],
}

_cache = {"path": None, "incidents": None}


def path() -> Path:
    return Path(os.environ.get("DWARPAL_MEMORY_PATH") or DEFAULT_PATH)


def _seed_incidents() -> list:
    out = []
    for inc in master.seed().get("incidents", []):
        out.append(dict(inc, signals=SEED_SIGNALS.get(inc["attack_type"], []), origin="seed",
                        decision_id=None, invoice_id=None))
    return out


def load() -> list:
    p = path()
    if _cache["path"] == p and _cache["incidents"] is not None:
        return _cache["incidents"]
    try:
        incidents = json.loads(p.read_text(encoding="utf-8"))["incidents"]
    except (OSError, ValueError, KeyError):
        incidents = []
    have = {i["incident_id"] for i in incidents}
    incidents = [s for s in _seed_incidents() if s["incident_id"] not in have] + incidents
    _cache.update(path=p, incidents=incidents)
    return incidents


def save() -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"incidents": load()}, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, p)


def next_id() -> str:
    nums = [int(i["incident_id"].split("_")[1]) for i in load() if i["incident_id"].split("_")[1].isdigit()]
    return "inc_%04d" % (max(nums, default=0) + 1)


def reset_cache() -> None:
    _cache.update(path=None, incidents=None)
