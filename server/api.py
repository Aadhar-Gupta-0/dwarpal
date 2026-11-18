"""Dashboard API. Human mutations use a separate approver bearer credential."""
import hmac
import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

import audit
import store
from pay.gateway import GatewayError, validate_config
from server import gaitway_policy, service


@asynccontextmanager
async def lifespan(app):
    validate_config()
    store.ensure_seed()
    yield


app = FastAPI(title="Dwarpal", version="1.0.0", lifespan=lifespan)
app.include_router(gaitway_policy.router)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


class JudgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=50000)
    kind: Literal["invoice", "email"] = "invoice"


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bank_change_confirmed: bool = False


def human(authorization: str | None = Header(default=None)):
    token = os.environ.get("DWARPAL_APPROVER_TOKEN")
    if not token:
        raise HTTPException(503, "approver_token_not_configured")
    if not authorization or not hmac.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(403, "human_approval_required")


@app.exception_handler(service.ServiceError)
async def service_error(request: Request, exc: service.ServiceError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.code})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "invalid_request"})


@app.exception_handler(PermissionError)
async def permission_error(request: Request, exc: PermissionError):
    return JSONResponse(status_code=409, content={"detail": "payment_refused"})


@app.exception_handler(GatewayError)
async def gateway_error(request: Request, exc: GatewayError):
    return JSONResponse(status_code=502, content={"detail": "gateway_unavailable"})


@app.get("/invoices")
def invoices() -> dict:
    return {"invoices": [service.invoice_summary(i) for i in store.all("invoices")]}


@app.get("/decisions")
def decisions() -> dict:
    return {"decisions": [service.decision_view(d) for d in store.all("decisions")]}


@app.get("/decisions/{decision_id}")
def decision_detail(decision_id: str) -> dict:
    decision = service.get_decision(decision_id)
    return {"decision": service.decision_view(decision),
            "invoice": service.invoice_summary(service.get_invoice(decision.invoice_id)),
            "payment": service.payment_view(service.payment_for(decision.invoice_id)),
            "approval": store.get("approvals", decision_id)}


@app.get("/audit")
def audit_entries() -> dict:
    return {"entries": [e.model_dump(mode="json") for e in audit.entries()]}


@app.get("/audit/verify")
def audit_verify() -> dict:
    ok, seq = audit.verify_chain()
    return {"ok": ok, "first_bad_seq": seq}


@app.post("/approvals/{decision_id}/approve", dependencies=[Depends(human)])
def approve(decision_id: str, body: ApprovalRequest | None = None) -> dict:
    return service.approve(decision_id, body.bank_change_confirmed if body else False)


@app.post("/approvals/{decision_id}/reject", dependencies=[Depends(human)])
def reject(decision_id: str) -> dict:
    return service.reject(decision_id)


@app.post("/mandates/{agent_id}/revoke", dependencies=[Depends(human)])
def revoke(agent_id: str) -> dict:
    return service.set_mandate_status(agent_id, "revoked")


@app.post("/mandates/{agent_id}/resume", dependencies=[Depends(human)])
def resume(agent_id: str) -> dict:
    return service.set_mandate_status(agent_id, "active")


@app.post("/run", dependencies=[Depends(human)])
def run() -> dict:
    import run_pipeline
    with store.transaction():
        if store.get("meta", "seeded") and not service.mandate.active(service.AGENT):
            raise service.ServiceError("resume_mandate_before_demo_reset", 409)
        registered = store.all("agents")
        nonces = store.all("passport_nonces")
        rows = run_pipeline.run()
        for agent in registered:
            store.put("agents", agent["agent_id"], agent)
        for nonce in nonces:
            store.put("passport_nonces", nonce["nonce_id"], nonce)
        return {"counts": {o: sum(r["decision"].outcome == o for r in rows) for o in ("allow", "hold", "block")},
                "problems": run_pipeline.check(rows), "gateway": validate_config()}


@app.post("/judge", dependencies=[Depends(human)])
def judge(body: JudgeRequest) -> dict:
    from server.judge import run_judge
    return run_judge(body.text, body.kind)
