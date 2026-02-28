from __future__ import annotations
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any
from uuid import UUID, uuid4
from pydantic import BaseModel, Field


# ─────────────────────────── Enums ───────────────────────────

class Channel(str, Enum):
    EMAIL = "email"
    SLACK = "slack"
    CALL = "call"
    MEETING = "meeting"
    SMS = "sms"


class Direction(str, Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class HealthBucket(str, Enum):
    CRITICAL = "critical"       # 0–29
    AT_RISK = "at_risk"         # 30–55
    STABLE = "stable"           # 56–74
    STRONG = "strong"           # 75–100


class AnomalyType(str, Enum):
    COMMUNICATION_SILENCE = "communication_silence"
    SENTIMENT_DEGRADATION = "sentiment_degradation"
    LATENCY_INCREASE = "latency_increase"
    CHANNEL_MIGRATION = "channel_migration"
    RECIPROCITY_IMBALANCE = "reciprocity_imbalance"


class ProposalStatus(str, Enum):
    GENERATED = "generated"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    MODIFIED = "modified"
    DISPATCHING = "dispatching"
    DISPATCHED = "dispatched"
    REVOKED = "revoked"
    FAILED = "failed"


class ProposedAction(str, Enum):
    SEND_FOLLOW_UP_EMAIL = "send_follow_up_email"
    SEND_SLACK_MESSAGE = "send_slack_message"
    SCHEDULE_MEETING = "schedule_meeting"
    LOG_CRM_NOTE = "log_crm_note"
    SEND_SMS = "send_sms"


class InsightType(str, Enum):
    SENTIMENT_DEGRADATION = "sentiment_degradation"
    COMMUNICATION_SILENCE = "communication_silence"
    RELATIONSHIP_STRENGTHENING = "relationship_strengthening"
    ANOMALY_CLUSTER = "anomaly_cluster"
    HEALTH_SCORE_CHANGE = "health_score_change"
    MEETING_SUMMARY = "meeting_summary"
    EMAIL_FOLLOWUP_ADVICE = "email_followup_advice"


class UrgencyLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# ─────────────────────────── Core Data Models ───────────────────────────

class InteractionEvent(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    contact_id: UUID
    user_id: UUID
    channel: Channel
    timestamp_utc: datetime
    direction: Direction
    sentiment_raw: float = Field(ge=-1.0, le=1.0)
    word_count: int = Field(ge=0)
    response_latency_hours: Optional[float] = None
    thread_id: Optional[UUID] = None
    has_attachments: bool = False
    subject: Optional[str] = None
    raw_text_preview: Optional[str] = None  # first 200 chars only
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ContactMetadata(BaseModel):
    contact_id: UUID
    deal_stage: Optional[str] = "lead"
    last_meeting_outcome: Optional[str] = None
    preferences: Dict[str, Any] = Field(default_factory=dict)
    custom_fields: Dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

class RelationshipNote(BaseModel):
    note_id: UUID = Field(default_factory=uuid4)
    contact_id: UUID
    user_id: UUID
    content: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    is_milestone: bool = False

class Contact(BaseModel):
    contact_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    name: str
    email: Optional[str] = None
    slack_handle: Optional[str] = None
    phone: Optional[str] = None
    organization: Optional[str] = None
    role: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ─────────────────────────── PRA Outputs ───────────────────────────

class BehavioralMetrics(BaseModel):
    contact_id: UUID
    computed_at: datetime = Field(default_factory=datetime.utcnow)
    window_days: int = 30

    # Frequency
    interactions_per_week: float = 0.0
    interactions_per_week_delta: float = 0.0  # vs previous window

    # Latency
    avg_response_latency_hours: float = 0.0
    latency_trend_slope: float = 0.0  # positive = getting slower

    # Sentiment
    avg_sentiment: float = 0.0
    sentiment_trend_slope: float = 0.0  # negative = declining

    # Reciprocity
    outbound_ratio: float = 0.5  # 0=all inbound, 1=all outbound
    initiation_ratio: float = 0.5  # how often user initiates threads

    # Recency
    days_since_last_contact: float = 0.0
    days_since_last_inbound: float = 0.0

    # Channel
    primary_channel: Channel = Channel.EMAIL
    channel_diversity_score: float = 0.0  # 0-1

    # Raw counts
    total_interactions_window: int = 0
    inbound_count: int = 0
    outbound_count: int = 0


# ─────────────────────────── ADA Outputs ───────────────────────────

class AnomalyFlag(BaseModel):
    flag_id: UUID = Field(default_factory=uuid4)
    contact_id: UUID
    anomaly_type: AnomalyType
    detected_at: datetime = Field(default_factory=datetime.utcnow)
    confidence: float = Field(ge=0.0, le=1.0)
    z_score: float
    metric_name: str
    metric_value: float
    metric_baseline: float
    causal_hypothesis: str
    supporting_event_ids: List[UUID] = Field(default_factory=list)


# ─────────────────────────── RHSA Outputs ───────────────────────────

class RelationshipHealthScore(BaseModel):
    contact_id: UUID
    user_id: UUID
    computed_at: datetime = Field(default_factory=datetime.utcnow)

    # Component scores 0-100
    frequency_score: float
    sentiment_score: float
    reciprocity_score: float
    recency_score: float
    anomaly_penalty: float

    # Composite
    overall_score: float
    bucket: HealthBucket
    score_velocity_14d: float  # change over last 14 days
    score_history: List[dict] = Field(default_factory=list)  # [{date, score}]


# ─────────────────────────── IRA Outputs ───────────────────────────

class InsightPacket(BaseModel):
    insight_id: UUID = Field(default_factory=uuid4)
    contact_id: UUID
    user_id: UUID
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    insight_type: InsightType
    summary: str
    detail: str
    confidence: float = Field(ge=0.0, le=1.0)
    supporting_event_ids: List[UUID] = Field(default_factory=list)
    supporting_anomaly_ids: List[UUID] = Field(default_factory=list)


class ActionProposal(BaseModel):
    proposal_id: UUID = Field(default_factory=uuid4)
    contact_id: UUID
    user_id: UUID
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    proposed_action: ProposedAction
    rationale: str
    suggested_content_stub: str
    urgency: UrgencyLevel
    expiry: Optional[datetime] = None
    status: ProposalStatus = ProposalStatus.PENDING_APPROVAL
    status_history: List[dict] = Field(default_factory=list)

    # Filled on approval
    approved_at: Optional[datetime] = None
    approved_content: Optional[str] = None
    rejection_reason: Optional[str] = None
    approval_token: Optional[str] = None


# ─────────────────────────── API Request/Response Models ───────────────────────────

class IngestEventsRequest(BaseModel):
    events: List[dict]  # raw dicts from source systems


class RunPipelineRequest(BaseModel):
    contact_ids: Optional[List[UUID]] = None  # None = run for all contacts
    force_refresh: bool = False


class ApprovalRequest(BaseModel):
    proposal_id: UUID
    action: str  # "approve" | "reject" | "modify" | "defer"
    modified_content: Optional[str] = None
    rejection_reason: Optional[str] = None
    defer_until: Optional[datetime] = None


class ApprovalResponse(BaseModel):
    proposal_id: UUID
    status: ProposalStatus
    approval_token: Optional[str] = None
    message: str


class PipelineRunResult(BaseModel):
    run_id: UUID = Field(default_factory=uuid4)
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    contacts_processed: int = 0
    insights_generated: int = 0
    proposals_generated: int = 0
    errors: List[str] = Field(default_factory=list)


class DashboardSummary(BaseModel):
    total_contacts: int
    critical_count: int
    at_risk_count: int
    stable_count: int
    strong_count: int
    pending_approvals: int
    recent_insights: List[InsightPacket]
    urgent_proposals: List[ActionProposal]
