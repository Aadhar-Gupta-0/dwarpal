"""Dashboard HTTP contract. Run: python -m uvicorn server.api:app."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(title="Dwarpal", version="1.0.0")


class JudgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=50000)
    kind: str = "invoice"


def _pending():
    raise HTTPException(501, "Lane B implementation pending")


@app.get("/invoices")
def invoices() -> dict:
    return {"invoices": []}


@app.get("/decisions")
def decisions() -> dict:
    return {"decisions": []}


@app.get("/decisions/{decision_id}")
def decision_detail(decision_id: str) -> dict:
    return _pending()


@app.get("/audit")
def audit_entries() -> dict:
    return {"entries": []}


@app.get("/audit/verify")
def audit_verify() -> dict:
    return {"ok": True, "first_bad_seq": None}


@app.post("/approvals/{decision_id}/approve")
def approve(decision_id: str) -> dict:
    return _pending()


@app.post("/approvals/{decision_id}/reject")
def reject(decision_id: str) -> dict:
    return _pending()


@app.post("/mandates/{agent_id}/revoke")
def revoke(agent_id: str) -> dict:
    return _pending()


@app.post("/mandates/{agent_id}/resume")
def resume(agent_id: str) -> dict:
    return _pending()


@app.post("/run")
def run() -> dict:
    return _pending()


@app.post("/judge")
def judge(body: JudgeRequest) -> dict:
    return _pending()
