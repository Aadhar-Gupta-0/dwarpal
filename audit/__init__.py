"""Database-backed audit log. Hashing is identical to the original algorithm."""
import hashlib
import json
from datetime import datetime, timezone
import store
from contracts.schemas import AuditEntry

GENESIS = "0" * 64


def _hash(prev_hash, seq, ts, actor, event, payload):
    body = json.dumps({"seq": seq, "ts": ts, "actor": actor, "event": event, "payload": payload},
                      sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((prev_hash + body).encode("utf-8")).hexdigest()


def append(actor: str, event: str, payload: dict) -> int:
    with store.transaction():
        log = entries()
        seq = len(log) + 1
        ts = datetime.now(timezone.utc)
        prev = log[-1].row_hash if log else GENESIS
        payload = json.loads(json.dumps(payload, default=str))
        row = AuditEntry(seq=seq, ts=ts, actor=actor, event=event, payload=payload, prev_hash=prev,
                         row_hash=_hash(prev, seq, ts.isoformat(), actor, event, payload))
        store.put("audit_log", str(seq), row)
        return seq


def entries():
    return sorted(store.all("audit_log"), key=lambda e: e.seq)


def verify_chain():
    prev = GENESIS
    for seq, e in enumerate(entries(), 1):
        if e.seq != seq or e.prev_hash != prev or e.row_hash != _hash(prev, e.seq, e.ts.isoformat(), e.actor, e.event, e.payload):
            return False, seq
        prev = e.row_hash
    return True, None


def reset():
    store.clear("audit_log")
