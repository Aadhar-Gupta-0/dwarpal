"""Client side of lane B's Passport: sign every MCP tool call.

Lane B's server (server/passport.py) rejects any tool call without a valid
signature in _meta.dwarpal. This module produces that signature. It matches
server.passport.canonical_request / sign_meta byte for byte; a test checks that
whenever lane B's module is importable.

The private key belongs to the agent HOST. It is read from the git-ignored
.env.passport file and is never passed to the model or shown in any tool
declaration. The model only ever sees the five identifier-only tools.
"""
import base64
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent.common import ROOT

KEY_FILE = Path(os.environ.get("DWARPAL_PASSPORT_KEY_FILE", ROOT / ".env.passport"))


def canonical_request(agent_id, tool, arguments, timestamp, nonce):
    return json.dumps({"agent_id": agent_id, "tool": tool, "arguments": arguments,
                       "timestamp": timestamp, "nonce": nonce}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sign_meta(private_key, agent_id, tool, arguments, *, timestamp=None, nonce=None):
    """Returns the `meta` dict to pass to ClientSession.call_tool(..., meta=...)."""
    if isinstance(private_key, (str, bytes)):
        raw = private_key.encode() if isinstance(private_key, str) else private_key
        private_key = serialization.load_pem_private_key(raw, password=None)
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Passport requires an Ed25519 private key")
    timestamp = int(time.time()) if timestamp is None else timestamp
    nonce = secrets.token_hex(16) if nonce is None else nonce
    signature = private_key.sign(canonical_request(agent_id, tool, arguments, timestamp, nonce))
    return {"dwarpal": {"agent_id": agent_id, "timestamp": timestamp, "nonce": nonce,
                         "signature": base64.b64encode(signature).decode("ascii")}}


class PassportMissing(RuntimeError):
    pass


def load_key(key_file=None, auto_init=True):
    """Read the agent's private key; create and register one on first use.

    First use runs lane B's `python -m server.passport init`, which writes
    .env.passport (git-ignored) and registers the public key in the server's
    database. That is a local, test-only setup step.
    """
    path = Path(key_file or KEY_FILE)
    if not path.is_file() and auto_init:
        if not (ROOT / "server" / "passport.py").is_file():
            raise PassportMissing("server/passport.py is not on this branch. Merge lane B (or use the "
                                  "integration branch) before running the protected agent with --mcp.")
        out = subprocess.run([sys.executable, "-m", "server.passport", "init"], cwd=str(ROOT),
                             capture_output=True, text=True, timeout=120)
        if out.returncode != 0 or not path.is_file():
            raise PassportMissing("`python -m server.passport init` failed: " + (out.stderr or out.stdout)[-400:])
        print("Created agent Passport key at %s and registered its public key." % path.name)
    if not path.is_file():
        raise PassportMissing("No agent key at %s. Run: python -m server.passport init" % path)
    return path.read_bytes()
