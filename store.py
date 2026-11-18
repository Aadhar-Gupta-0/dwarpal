"""SQLite shared state. Contract models round-trip as JSON; reset wipes all rows."""
import json
import base64
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel
from contracts import schemas

_local = threading.local()
_lock = threading.RLock()


def _encode(value):
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": base64.b64encode(value).decode("ascii")}
    if isinstance(value, BaseModel):
        name = type(value).__name__
        if getattr(schemas, name, None) is not type(value):
            raise TypeError("Only frozen contract models can be stored as models")
        return {"$model": name, "value": value.model_dump(mode="json")}
    if isinstance(value, (datetime, date, Decimal)):
        return {"$scalar": type(value).__name__, "value": str(value)}
    if isinstance(value, dict):
        return {"$dict": [[str(k), _encode(v)] for k, v in value.items()]}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    return value


def _decode(value):
    if isinstance(value, list):
        return [_decode(v) for v in value]
    if isinstance(value, dict):
        if "$bytes" in value:
            return base64.b64decode(value["$bytes"])
        if "$model" in value:
            cls = getattr(schemas, value["$model"])
            if not isinstance(cls, type) or not issubclass(cls, BaseModel):
                raise ValueError("Unknown stored model")
            return cls.model_validate(value["value"])
        if "$scalar" in value:
            return {"datetime": datetime.fromisoformat, "date": date.fromisoformat,
                    "Decimal": Decimal}[value["$scalar"]](value["value"])
        return {k: _decode(v) for k, v in value["$dict"]}
    return value


@contextmanager
def transaction():
    """Serialize read/check/write sequences, including across processes."""
    with _lock:
        current = getattr(_local, "connection", None)
        if current is not None:
            yield current
            return
        path = os.environ.get("DWARPAL_DB_PATH", str(Path(__file__).with_name("dwarpal.db")))
        conn = sqlite3.connect(path, timeout=30)
        try:
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute("CREATE TABLE IF NOT EXISTS objects (kind TEXT NOT NULL, id TEXT NOT NULL, "
                         "data TEXT NOT NULL, PRIMARY KEY(kind, id))")
            conn.execute("BEGIN IMMEDIATE")
            _local.connection = conn
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            _local.connection = None
            conn.close()


def put(kind, id_, obj):
    data = json.dumps(_encode(obj), separators=(",", ":"), allow_nan=False)
    with transaction() as conn:
        conn.execute("INSERT INTO objects(kind,id,data) VALUES(?,?,?) ON CONFLICT(kind,id) "
                     "DO UPDATE SET data=excluded.data", (kind, str(id_), data))
    return obj


def get(kind, id_):
    with transaction() as conn:
        row = conn.execute("SELECT data FROM objects WHERE kind=? AND id=?", (kind, str(id_))).fetchone()
    return _decode(json.loads(row[0])) if row else None


def all(kind):  # noqa: A001
    with transaction() as conn:
        rows = conn.execute("SELECT data FROM objects WHERE kind=? ORDER BY rowid", (kind,)).fetchall()
    return [_decode(json.loads(row[0])) for row in rows]


def clear(kind):
    with transaction() as conn:
        conn.execute("DELETE FROM objects WHERE kind=?", (kind,))


def reset():
    with transaction() as conn:
        conn.execute("DELETE FROM objects")


def ensure_seed():
    """Seed once per database/reset; never overwrite a revoked mandate."""
    with transaction():
        if get("meta", "seeded"):
            return
        seed = json.loads((Path(__file__).parent / "fixtures" / "seed.json").read_text(encoding="utf-8"))
        keys = {"agents": "agent_id", "mandates": "agent_id", "vendors": "vendor_id",
                "vendor_accounts": "account_id", "incidents": "incident_id"}
        for kind, key in keys.items():
            for row in seed[kind]:
                obj = schemas.Mandate.model_validate(row) if kind == "mandates" else row
                put(kind, row[key], obj)
        for index, row in enumerate(seed["payment_history"]):
            put("payment_history", str(index), row)
        put("meta", "seeded", True)
