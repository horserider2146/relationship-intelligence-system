"""
FastAPI Application — Relationship Intelligence System
All routes. Human-in-the-loop enforced at the approval endpoint.
"""
from __future__ import annotations
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import structlog

from models.schemas import (
    ActionProposal, ApprovalRequest, ApprovalResponse, Contact,
    DashboardSummary, IngestEventsRequest, PipelineRunResult,
    ProposalStatus, RunPipelineRequest, ContactMetadata, RelationshipNote
)
from services.orchestrator import PipelineOrchestrator
from core.config import settings

logger = structlog.get_logger(__name__)

# ─────────────────────── In-memory session store ───────────────────────
# In production: one orchestrator per authenticated user, stored in Redis session
_orchestrators: Dict[str, PipelineOrchestrator] = {}
_DEFAULT_USER_ID = uuid4()


def get_orchestrator(user_id: str = "default") -> PipelineOrchestrator:
    if user_id not in _orchestrators:
        uid = _DEFAULT_USER_ID if user_id == "default" else UUID(user_id)
        _orchestrators[user_id] = PipelineOrchestrator(uid)
    return _orchestrators[user_id]


# ─────────────────────── Demo Data Seeder ───────────────────────

async def _seed_demo_data(orch: PipelineOrchestrator) -> None:
    """Seed realistic demo data so the UI has something to show immediately."""
    from datetime import timedelta, timezone
    import random

    contacts_raw = [
        {"name": "Sarah Chen", "email": "sarah.chen@example.com", "organization": "Acme Corp", "role": "VP Engineering", "tags": ["prospect", "technical"]},
        {"name": "Marcus Webb", "email": "marcus.webb@example.com", "organization": "Webb & Partners", "role": "CEO", "tags": ["key-account", "decision-maker"]},
        {"name": "Priya Sharma", "email": "priya@startupxyz.com", "organization": "StartupXYZ", "role": "CTO", "tags": ["partnership", "technical"]},
        {"name": "James O'Brien", "email": "jobrien@enterprise.com", "organization": "Enterprise Ltd", "role": "Procurement Lead", "tags": ["renewal", "contract"]},
        {"name": "Lisa Torres", "email": "litorres@designco.io", "organization": "DesignCo", "role": "Creative Director", "tags": ["vendor", "creative"]},
    ]

    now = datetime.now(timezone.utc)
    contact_objects = []
    for c in contacts_raw:
        cobj = Contact(
            contact_id=uuid4(),
            user_id=orch.user_id,
            name=c["name"],
            email=c["email"],
            organization=c["organization"],
            role=c["role"],
            tags=c["tags"],
        )
        orch.register_contact(cobj)
        contact_objects.append(cobj)

    raw_events = []
    scenarios = [
        # Sarah Chen: healthy but slight recent dip
        {"contact": contact_objects[0], "days_back": 45, "freq": 0.8, "sentiment_range": (0.2, 0.5), "recent_silence": 5},
        # Marcus Webb: at-risk, declining sentiment + silence
        {"contact": contact_objects[1], "days_back": 60, "freq": 0.4, "sentiment_range": (-0.1, 0.3), "recent_silence": 12},
        # Priya Sharma: strong, high engagement
        {"contact": contact_objects[2], "days_back": 30, "freq": 1.2, "sentiment_range": (0.4, 0.7), "recent_silence": 2},
        # James O'Brien: critical, nearly dormant
        {"contact": contact_objects[3], "days_back": 90, "freq": 0.2, "sentiment_range": (-0.2, 0.1), "recent_silence": 25},
        # Lisa Torres: stable
        {"contact": contact_objects[4], "days_back": 40, "freq": 0.6, "sentiment_range": (0.1, 0.4), "recent_silence": 7},
    ]

    channels = ["email", "slack", "call", "meeting"]
    for scenario in scenarios:
        contact = scenario["contact"]
        days = int(scenario["days_back"])
        freq = scenario["freq"]
        silence = scenario["recent_silence"]
        s_lo, s_hi = scenario["sentiment_range"]

        # Generate events spaced by frequency
        interval_days = max(1, int(1 / (freq + 0.01)))
        current_day = days
        while current_day > silence:
            ts = now - timedelta(days=current_day + random.uniform(-0.3, 0.3))
            direction = "outbound" if random.random() > 0.45 else "inbound"
            channel = random.choices(channels, weights=[0.6, 0.2, 0.1, 0.1])[0]
            sentiment = random.uniform(s_lo, s_hi)
            raw_events.append({
                "contact_id": str(contact.contact_id),
                "contact_name": contact.name,
                "timestamp": ts.isoformat(),
                "direction": direction,
                "channel": channel,
                "source": channel,
                "sentiment_raw": round(sentiment, 3),
                "body": f"Communication from {contact.name} via {channel}.",
                "response_latency_hours": round(random.uniform(1, 20), 1) if direction == "inbound" else None,
            })
            current_day -= interval_days + random.randint(0, 2)

    await orch.ingest_events(raw_events)
    logger.info("demo_data_seeded", events=len(raw_events), contacts=len(contact_objects))


# ─────────────────────── App ───────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("app_startup", env=settings.APP_ENV)
    orch = get_orchestrator("default")
    await _seed_demo_data(orch)
    yield
    logger.info("app_shutdown")


app = FastAPI(
    title="Relationship Intelligence System",
    description="AI-driven relationship analytics with human-in-the-loop approval",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000", 
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────── Routes: Contacts ───────────────────────

@app.get("/api/v1/contacts", tags=["Contacts"])
async def list_contacts(orch: PipelineOrchestrator = Depends(get_orchestrator)):
    return [
        {
            "contact_id": str(cid),
            **c.model_dump(exclude={"contact_id", "user_id"}),
        }
        for cid, c in orch._contacts.items()
    ]


@app.post("/api/v1/contacts", tags=["Contacts"])
async def create_contact(
    payload: Dict[str, Any],
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    contact = Contact(
        contact_id=uuid4(),
        user_id=orch.user_id,
        name=payload["name"],
        email=payload.get("email"),
        organization=payload.get("organization"),
        role=payload.get("role"),
        tags=payload.get("tags", []),
    )
    orch.register_contact(contact)
    return {"contact_id": str(contact.contact_id), "message": "Contact created."}


@app.get("/api/v1/contacts/{contact_id}", tags=["Contacts"])
async def get_contact_detail(
    contact_id: UUID,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    detail = orch.get_contact_detail(contact_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Contact not found")

    # Serialize
    def serialize(obj):
        if hasattr(obj, "model_dump"):
            return obj.model_dump()
        if isinstance(obj, list):
            return [serialize(i) for i in obj]
        if isinstance(obj, dict):
            return {k: serialize(v) for k, v in obj.items()}
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return obj

    # Enrich with CMA data
    detail["metadata"] = orch.cma.get_metadata(contact_id)
    detail["notes"] = orch.cma.get_notes(contact_id)

    return {k: serialize(v) for k, v in detail.items()}

@app.get("/api/v1/contacts/{contact_id}/notes", tags=["Contacts"])
async def get_contact_notes(
    contact_id: UUID,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    notes = orch.cma.get_notes(contact_id)
    return notes

@app.post("/api/v1/contacts/{contact_id}/notes", tags=["Contacts"])
async def add_contact_note(
    contact_id: UUID,
    payload: Dict[str, Any],
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    note = orch.cma.add_note(
        contact_id=contact_id,
        user_id=orch.user_id,
        content=payload["content"],
        is_milestone=payload.get("is_milestone", False)
    )
    return note

@app.patch("/api/v1/contacts/{contact_id}/metadata", tags=["Contacts"])
async def update_contact_metadata(
    contact_id: UUID,
    payload: Dict[str, Any],
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    meta = orch.cma.update_metadata(contact_id, payload)
    return meta


# ─────────────────────── Routes: Ingestion ───────────────────────

@app.post("/api/v1/events/ingest", tags=["Ingestion"])
async def ingest_events(
    payload: IngestEventsRequest,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    result = await orch.ingest_events(payload.events)
    return result


# ─────────────────────── Routes: Pipeline ───────────────────────

@app.post("/api/v1/pipeline/run", response_model=PipelineRunResult, tags=["Pipeline"])
async def run_pipeline(
    payload: RunPipelineRequest,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    """
    Trigger the full analysis pipeline.
    Runs INA → PRA → ADA → RHSA → IRA.
    Produces insights and proposals — does NOT dispatch any actions.
    """
    result = await orch.run_pipeline(
        contact_ids=payload.contact_ids,
        force_refresh=payload.force_refresh,
    )
    return result


# ─────────────────────── Routes: Dashboard ───────────────────────

@app.get("/api/v1/dashboard", tags=["Dashboard"])
async def get_dashboard(orch: PipelineOrchestrator = Depends(get_orchestrator)):
    data = orch.get_dashboard_data()

    def _serialize(obj):
        if hasattr(obj, "model_dump"):
            d = obj.model_dump()
            return {k: str(v) if isinstance(v, UUID) else v for k, v in d.items()}
        if isinstance(obj, list):
            return [_serialize(i) for i in obj]
        if isinstance(obj, dict):
            return {k: _serialize(v) for k, v in obj.items()}
        if isinstance(obj, UUID):
            return str(obj)
        return obj

    return _serialize(data)


# ─────────────────────── Routes: Proposals & Approvals ───────────────────────

@app.get("/api/v1/proposals", tags=["Proposals"])
async def list_proposals(
    status_filter: Optional[str] = None,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    proposals = list(orch._proposals.values())
    if status_filter:
        proposals = [p for p in proposals if p.status.value == status_filter]

    def _ser(p: ActionProposal):
        d = p.model_dump()
        d["proposal_id"] = str(d["proposal_id"])
        d["contact_id"] = str(d["contact_id"])
        d["user_id"] = str(d["user_id"])
        contact = orch._contacts.get(p.contact_id)
        d["contact_name"] = contact.name if contact else "Unknown"
        return d

    return [_ser(p) for p in proposals]


@app.get("/api/v1/proposals/{proposal_id}", tags=["Proposals"])
async def get_proposal(
    proposal_id: UUID,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    proposal = orch.get_proposal(proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    d = proposal.model_dump()
    d["proposal_id"] = str(d["proposal_id"])
    d["contact_id"] = str(d["contact_id"])
    return d


@app.post("/api/v1/proposals/{proposal_id}/approve", response_model=ApprovalResponse, tags=["Approvals"])
async def approve_proposal(
    proposal_id: UUID,
    request: ApprovalRequest,
    background_tasks: BackgroundTasks,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    """
    ══════════════════════════════════════════
    HUMAN-IN-THE-LOOP GATE — This is the ONLY
    place where execution can be authorized.
    ══════════════════════════════════════════
    Actions: approve | modify | reject | defer
    """
    proposal = orch.get_proposal(proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")

    if proposal.status not in (ProposalStatus.PENDING_APPROVAL, ProposalStatus.MODIFIED):
        raise HTTPException(
            status_code=400,
            detail=f"Proposal is not in an approvable state: {proposal.status.value}"
        )

    # Check expiry
    if proposal.expiry and datetime.now() > proposal.expiry.replace(tzinfo=None):
        raise HTTPException(status_code=400, detail="Proposal has expired.")

    # Approver = default user (in prod: from JWT token)
    approver_id = orch.user_id

    response = orch.eba.process_approval(proposal, request, approver_id)

    # If approved, schedule dispatch after revocation window
    if response.status in (ProposalStatus.APPROVED, ProposalStatus.MODIFIED):
        background_tasks.add_task(
            _dispatch_after_window,
            proposal_id=proposal_id,
            orch=orch,
        )

    return response


@app.post("/api/v1/proposals/{proposal_id}/revoke", tags=["Approvals"])
async def revoke_proposal(
    proposal_id: UUID,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    """Revoke a staged dispatch within the 60-second revocation window."""
    success = orch.eba.revoke(proposal_id)
    if success:
        return {"message": "Dispatch revoked successfully.", "proposal_id": str(proposal_id)}
    raise HTTPException(
        status_code=400,
        detail="Revocation failed. Either not staged, or revocation window has passed."
    )


@app.get("/api/v1/proposals/pending-dispatches", tags=["Approvals"])
async def get_pending_dispatches(orch: PipelineOrchestrator = Depends(get_orchestrator)):
    return orch.eba.get_pending_dispatches()


# ─────────────────────── Routes: Insights ───────────────────────

@app.get("/api/v1/insights", tags=["Insights"])
async def list_insights(
    contact_id: Optional[UUID] = None,
    orch: PipelineOrchestrator = Depends(get_orchestrator),
):
    if contact_id:
        insights = orch._insights.get(contact_id, [])
    else:
        insights = []
        for items in orch._insights.values():
            insights.extend(items)

    def _ser(i):
        d = i.model_dump()
        d["insight_id"] = str(d["insight_id"])
        d["contact_id"] = str(d["contact_id"])
        d["user_id"] = str(d["user_id"])
        return d

    return sorted([_ser(i) for i in insights], key=lambda x: x["generated_at"], reverse=True)


# ─────────────────────── Routes: Health ───────────────────────

@app.get("/api/v1/health", tags=["System"])
async def health_check():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat(), "version": "1.0.0"}


# ─────────────────────── Background Tasks ───────────────────────

async def _dispatch_after_window(proposal_id: UUID, orch: PipelineOrchestrator):
    """Wait for revocation window, then attempt dispatch."""
    from asyncio import sleep
    await sleep(62)  # 60s window + 2s buffer
    result = orch.eba.attempt_dispatch(proposal_id)
    logger.info("dispatch_result", proposal_id=str(proposal_id), result=result)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
