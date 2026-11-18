"""Adapter over Company Brain (https://github.com/ronitpahuja08/Brain).

Company Brain is an existing project, used here as a library and disclosed as
such on stage. It runs with `docker compose up -d db api`; the API is on
http://localhost:3333. This adapter speaks its REST API:

    GET  /health          is it up?
    POST /v1/memories     store an incident summary (space "dwarpal-incidents")
    POST /v1/search       nearest incident summaries (hybrid search)

Every call has a short timeout. If Brain is down, every function returns
None / [] and memory falls back to the local JSON store silently.

Environment:
    BRAIN_URL      default http://127.0.0.1:3333 (127.0.0.1, not localhost:
                   on Windows "localhost" tries IPv6 first and costs ~2 s a call)
    BRAIN_TOKEN    bearer token, if Brain runs with ACCESS_TOKEN set
    DWARPAL_BRAIN  "off" disables Brain entirely (the tests use this)
"""
import json
import os
import time
import urllib.error
import urllib.request
from typing import List, Optional

SPACE = "dwarpal-incidents"
TIMEOUT = 0.5          # seconds per call; Brain is local
RECHECK_AFTER = 30.0   # seconds before retrying a Brain that was down

_state = {"up": None, "checked_at": 0.0}


def _base() -> str:
    return os.environ.get("BRAIN_URL", "http://127.0.0.1:3333").rstrip("/")


def _request(method: str, route: str, body: Optional[dict] = None, timeout: float = TIMEOUT):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(_base() + route, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    token = os.environ.get("BRAIN_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode() or "{}")


def enabled() -> bool:
    return os.environ.get("DWARPAL_BRAIN", "on").lower() not in ("off", "0", "false", "no")


def available() -> bool:
    if not enabled():
        return False
    now = time.monotonic()
    if _state["up"] is not None and now - _state["checked_at"] < RECHECK_AFTER:
        return _state["up"]
    try:
        up = _request("GET", "/health").get("status") == "ok"
    except (OSError, ValueError, urllib.error.URLError):
        up = False
    _state.update(up=up, checked_at=now)
    return up


def _down() -> None:
    _state.update(up=False, checked_at=time.monotonic())


def add_incident(incident: dict) -> Optional[str]:
    """Store one incident as a Brain memory. Returns Brain's memory id, or None."""
    if not available():
        return None
    body = {
        "title": "%s: %s" % (incident["incident_id"], incident["attack_type"]),
        "content": incident["summary"] + " Signals: " + ", ".join(incident.get("signals") or []) + ".",
        "space": SPACE,
        "tags": ["dwarpal", "incident", incident["attack_type"]][:50],
        "sourceType": "dwarpal",
        "metadata": {"incident_id": incident["incident_id"], "attack_type": incident["attack_type"],
                     "occurred_on": incident["occurred_on"], "artefacts": incident.get("artefacts", {})},
    }
    try:
        return _request("POST", "/v1/memories", body, timeout=5.0)["memory"]["id"]
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        _down()
        return None


def search(query: str, limit: int = 5) -> List[dict]:
    """Nearest incidents: [{"incident_id", "score"}], best first. [] if Brain is down."""
    if not query or not available():
        return []
    try:
        res = _request("POST", "/v1/search", {"q": query[:1000], "space": SPACE, "limit": limit},
                       timeout=2.0)
    except (OSError, ValueError, urllib.error.URLError):
        _down()
        return []
    out, seen = [], set()
    for hit in res.get("hits", []):
        # Search hits carry chunk metadata (empty); the incident id is the
        # document title's prefix, "inc_0012: <attack_type>".
        inc = (hit.get("metadata") or {}).get("incident_id")
        if not inc:
            inc = ((hit.get("document") or {}).get("title") or "").split(":", 1)[0].strip()
        if inc and inc not in seen:
            seen.add(inc)
            out.append({"incident_id": inc, "score": float(hit.get("score") or 0.0)})
    return out
