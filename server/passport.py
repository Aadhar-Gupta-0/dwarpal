"""Ed25519 agent Passport. Sign each MCP tools/call in its _meta.dwarpal field.

python -m server.passport init
creates an ignored .env.passport private key and registers its public key in SQLite.
No agent private key is read by the server verification path.
"""
import argparse
import base64
import hashlib
import json
import re
import secrets
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import store

MAX_AGE_SECONDS = 300


class PassportError(Exception):
    pass


def canonical_request(agent_id, tool, arguments, timestamp, nonce):
    return json.dumps({"agent_id": agent_id, "tool": tool, "arguments": arguments,
                       "timestamp": timestamp, "nonce": nonce}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sign_meta(private_key, agent_id, tool, arguments, *, timestamp=None, nonce=None):
    """Client helper. The key remains with the agent host, outside the model."""
    if isinstance(private_key, (str, bytes)):
        private_key = serialization.load_pem_private_key(private_key.encode() if isinstance(private_key, str) else private_key, password=None)
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Passport requires an Ed25519 private key")
    timestamp = int(time.time()) if timestamp is None else timestamp
    nonce = secrets.token_hex(16) if nonce is None else nonce
    signature = private_key.sign(canonical_request(agent_id, tool, arguments, timestamp, nonce))
    return {"dwarpal": {"agent_id": agent_id, "timestamp": timestamp, "nonce": nonce,
                         "signature": base64.b64encode(signature).decode("ascii")}}


def verify_request(tool, arguments, metadata):
    try:
        envelope = metadata["dwarpal"]
        if set(envelope) != {"agent_id", "timestamp", "nonce", "signature"}:
            raise ValueError()
        agent_id, timestamp, nonce = envelope["agent_id"], envelope["timestamp"], envelope["nonce"]
        if (not isinstance(agent_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", agent_id) or
                type(timestamp) is not int or abs(time.time() - timestamp) > MAX_AGE_SECONDS or
                not isinstance(nonce, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", nonce)):
            raise ValueError()
        signature = base64.b64decode(envelope["signature"], validate=True)
        if len(signature) != 64:
            raise ValueError()
        with store.transaction():
            store.ensure_seed()
            agent = store.get("agents", agent_id)
            if not agent or agent.get("status") != "active":
                raise ValueError()
            key = serialization.load_pem_public_key(agent["public_key"].encode())
            if not isinstance(key, Ed25519PublicKey):
                raise ValueError()
            key.verify(signature, canonical_request(agent_id, tool, arguments, timestamp, nonce))
            nonce_id = hashlib.sha256((agent_id + "|" + nonce).encode()).hexdigest()
            if store.get("passport_nonces", nonce_id):
                raise ValueError()
            store.put("passport_nonces", nonce_id, {"nonce_id": nonce_id, "agent_id": agent_id, "timestamp": timestamp})
        return agent_id
    except (KeyError, TypeError, ValueError, InvalidSignature, AttributeError, OverflowError):
        raise PassportError("passport") from None


def register_public_key(agent_id, public_key):
    key = serialization.load_pem_public_key(public_key.encode() if isinstance(public_key, str) else public_key)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Passport requires an Ed25519 public key")
    with store.transaction():
        store.ensure_seed()
        agent = store.get("agents", agent_id)
        if not agent:
            raise ValueError("Unknown agent")
        agent["public_key"] = key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        store.put("agents", agent_id, agent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "register"])
    parser.add_argument("--agent", default="ap-agent-01")
    parser.add_argument("--key-file", type=Path, default=Path(__file__).resolve().parent.parent / ".env.passport")
    args = parser.parse_args()
    if args.action == "init":
        if args.key_file.name != ".env.passport":
            parser.error("Use the git-ignored .env.passport filename for generated private keys")
        if args.key_file.exists():
            key = serialization.load_pem_private_key(args.key_file.read_bytes(), password=None)
        else:
            key = Ed25519PrivateKey.generate()
            with args.key_file.open("xb") as stream:
                stream.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
        public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    else:
        public = args.key_file.read_bytes()
    register_public_key(args.agent, public)
    print("Passport public key registered for", args.agent)
    if args.action == "init":
        print("Private key remains in the git-ignored .env.passport file; do not share it.")


if __name__ == "__main__":
    main()
