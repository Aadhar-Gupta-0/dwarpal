"""Tamper-evident audit log. Lane B.

This one is real, not a stub: an append-only, hash-chained list held in
memory. Lane B moves the storage to the database and keeps the hashing.
"""
import hashlib
import json
from datetime import datetime, timezone

from contracts.schemas import AuditEntry

GENESIS = "0" * 64
_log = []


def _hash(prev_hash, seq, ts, actor, event, payload):
    body = json.dumps({"seq": seq, "ts": ts, "actor": actor, "event": event, "payload": payload},
                      sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((prev_hash + body).encode("utf-8")).hexdigest()


def append(actor: str, event: str, payload: dict) -> int:
    seq = len(_log) + 1
    ts = datetime.now(timezone.utc)
    prev = _log[-1].row_hash if _log else GENESIS
    payload = json.loads(json.dumps(payload, default=str))
    _log.append(AuditEntry(seq=seq, ts=ts, actor=actor, event=event, payload=payload, prev_hash=prev,
                           row_hash=_hash(prev, seq, ts.isoformat(), actor, event, payload)))
    return seq


def entries():
    return list(_log)


def verify_chain():
    """Returns (ok, first_bad_seq)."""
    prev = GENESIS
    for e in _log:
        if e.prev_hash != prev or e.row_hash != _hash(prev, e.seq, e.ts.isoformat(), e.actor, e.event, e.payload):
            return False, e.seq
        prev = e.row_hash
    return True, None


def reset():
    _log.clear()
