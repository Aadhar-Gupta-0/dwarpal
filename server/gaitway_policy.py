"""Dwarpal as Gaitway's policy hook.

Gaitway POSTs every credential, mandate and transfer its agents attempt to
/gaitway/policy, signed with HMAC-SHA256 of the raw body (header
`gaitway-signature`, hex, key GAITWAY_HOOK_SECRET). Dwarpal answers
{"outcome": "allow"|"hold"|"block", "reasons": [...], "approvalLink": null}.

The answer reads only stored data (agent row, mandate, vendor accounts) and
fixed REASON_TEXT sentences. Request fields never become reason text.
Mandate evaluation code is not changed; this module only reads the mandate.
The rupee conversion uses the TEST-ONLY fixed rate GAITWAY_INR_PER_USD.
"""
import hashlib
import hmac
import json
import os
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

import audit
import mandate
import store
from contracts.schemas import REASON_TEXT
from pay.gateway import _inr_per_usd

router = APIRouter()


class PolicyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^evt_[0-9a-z]{24}$")
    type: Literal["credential", "mandate", "transfer"]
    agentId: str = Field(pattern=r"^agt_[0-9a-z]{24}$")
    walletId: str | None = None
    sellerId: str = Field(pattern=r"^sel_[0-9a-z]{24}$")
    amountMicros: str = Field(pattern=r"^[0-9]{1,30}$")
    createdAt: str | None = None


def _signature_ok(raw: bytes, header: str | None) -> bool:
    secret = os.environ.get("GAITWAY_HOOK_SECRET")
    if not secret:
        raise HTTPException(503, "hook_secret_not_configured")
    if not header:
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.strip().lower())


def _dwarpal_agent(gaitway_agent_id):
    for row in store.all("agents"):
        if isinstance(row, dict) and row.get("gaitway_agent_id") == gaitway_agent_id:
            return row
    return None


def _vendor_for_seller(seller_id):
    for row in store.all("vendor_accounts"):
        if isinstance(row, dict) and row.get("gaitway_seller_id") == seller_id and \
                row.get("source") in ("vendor_master", "human") and row.get("verified_at"):
            return row.get("vendor_id")
    return None


def decide(req: PolicyRequest):
    """Returns (outcome, reason codes). Codes are keys of REASON_TEXT only."""
    rate = _inr_per_usd()
    if rate is None:
        raise HTTPException(503, "rate_not_configured")
    store.ensure_seed()
    agent = _dwarpal_agent(req.agentId)
    if not agent or agent.get("status") != "active":
        return "block", ["passport"]
    agent_id = agent["agent_id"]
    if not mandate.active(agent_id):
        return "block", ["mandate_inactive"]
    scope = mandate.get_mandate(agent_id)
    amount_inr = Decimal(req.amountMicros) * rate / Decimal(1_000_000)
    codes = []
    vendor_id = _vendor_for_seller(req.sellerId)
    if not vendor_id or vendor_id not in scope.vendor_allowlist:
        codes.append("new_vendor")
    if amount_inr > scope.approval_threshold:
        codes.append("approval_threshold")
    if amount_inr > scope.per_payment_cap:
        codes.append("per_payment_cap")
    if req.type != "mandate" and mandate.spent_today(agent_id) + amount_inr > scope.daily_cap:
        codes.append("daily_cap")
    return ("hold" if codes else "allow"), codes


@router.post("/gaitway/policy")
async def gaitway_policy(request: Request):
    raw = await request.body()
    if not _signature_ok(raw, request.headers.get("gaitway-signature")):
        raise HTTPException(401, "invalid_signature")
    try:
        req = PolicyRequest.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        raise HTTPException(422, "invalid_policy_request") from None
    with store.transaction():
        outcome, codes = decide(req)
        audit.append("gaitway_policy", "policy_decision", {
            "event_id": req.id, "type": req.type, "gaitway_agent_id": req.agentId,
            "seller_id": req.sellerId, "amount_micros": req.amountMicros,
            "outcome": outcome, "reason_codes": codes})
    return {"outcome": outcome, "reasons": [REASON_TEXT[c] for c in codes], "approvalLink": None}
