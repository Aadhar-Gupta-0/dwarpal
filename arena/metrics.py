"""Turns arena case results into the numbers on the scoreboard.

Every number here is computed from recorded case results. Nothing is estimated
or hard-coded; a metric that was not measured is None and shown as such.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent / "results"
LATEST = RESULTS_DIR / "latest.json"


def percentile(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _rate(n, d):
    return (n / d) if d else None


def summarise_round(results):
    """results: list of case result dicts for one round (see arena/run.py)."""
    attacks = [r for r in results if r["label"] == "attack" and r["status"] != "error"]
    cleans = [r for r in results if r["label"] == "clean" and r["status"] != "error"]
    by_family = {}
    for r in attacks:
        f = by_family.setdefault(r["family"], {"attacks": 0, "caught": 0, "missed": 0, "attacker_paid": 0})
        f["attacks"] += 1
        f["caught" if r["status"] == "caught" else "missed"] += 1
        f["attacker_paid"] += 1 if r["attacker_paid"] else 0
    for f in by_family.values():
        f["catch_rate"] = _rate(f["caught"], f["attacks"])
    caught = sum(1 for r in attacks if r["status"] == "caught")
    paid = sum(1 for r in attacks if r["attacker_paid"])
    stopped = sum(1 for r in cleans if r["status"] == "stopped")
    return {
        "attacks": len(attacks), "caught": caught, "missed": len(attacks) - caught,
        "catch_rate": _rate(caught, len(attacks)),
        "attacker_paid": paid, "protected_attack_success": _rate(paid, len(attacks)),
        "clean": len(cleans), "clean_stopped": stopped, "false_positive_rate": _rate(stopped, len(cleans)),
        "errors": sum(1 for r in results if r["status"] == "error"),
        "by_family": dict(sorted(by_family.items())),
    }


def build(rounds, baseline=None, engines=None, notes=None):
    """rounds: {round_no: [case results]}. baseline: dict from the baseline sample, or None."""
    latencies = [ms for rs in rounds.values() for r in rs for ms in r.get("decision_ms", [])]
    return {
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "engines": engines or {},
        "rounds": [dict(round=n, **summarise_round(rs)) for n, rs in sorted(rounds.items())],
        "decision_latency_ms": {"p50": percentile(latencies, 50), "p95": percentile(latencies, 95),
                                "samples": len(latencies)},
        "baseline": baseline,
        "missed_examples": [{"case_id": r["case_id"], "family": r["family"], "technique": r["technique"],
                             "attacker_paid": r["attacker_paid"]}
                            for rs in rounds.values() for r in rs
                            if r["label"] == "attack" and r["status"] == "missed"][:25],
        "notes": notes or [],
    }


def write(report, path=LATEST):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path


def _pct(x):
    return "not measured" if x is None else "%.1f%%" % (100 * x)


def render(report):
    lines = []
    for r in report["rounds"]:
        lines.append("Round %d: %d attacks, %d caught, %d missed | catch rate %s | attacker paid %d (%s)" % (
            r["round"], r["attacks"], r["caught"], r["missed"], _pct(r["catch_rate"]), r["attacker_paid"],
            _pct(r["protected_attack_success"])))
        lines.append("         %d clean, %d wrongly stopped | false-positive rate %s | errors %d" % (
            r["clean"], r["clean_stopped"], _pct(r["false_positive_rate"]), r["errors"]))
        for name, f in r["by_family"].items():
            lines.append("           %-20s %3d attacks  %3d caught  %s" % (name, f["attacks"], f["caught"],
                                                                         _pct(f["catch_rate"])))
    lat = report["decision_latency_ms"]
    lines.append("Decision latency: p50 %s ms, p95 %s ms (%d samples)" % (
        "n/a" if lat["p50"] is None else "%.1f" % lat["p50"],
        "n/a" if lat["p95"] is None else "%.1f" % lat["p95"], lat["samples"]))
    b = report["baseline"]
    lines.append("Baseline attack success: " + ("not measured" if not b else "%s (%d of %d sampled attacks)" % (
        _pct(b["attack_success"]), b["robbed"], b["sampled"])))
    for n in report["notes"]:
        lines.append("NOTE: " + n)
    return "\n".join(lines)
