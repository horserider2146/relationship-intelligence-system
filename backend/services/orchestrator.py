"""
Pipeline Orchestrator
Coordinates all 6 agents in sequence. Manages state transitions,
error handling, and audit logging. The orchestrator owns the data flow.
"""
from __future__ import annotations
import asyncio
from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import UUID, uuid4
import structlog

from agents.ina import IngestionNormalizationAgent
from agents.pra import PatternRecognitionAgent
from agents.ada import AnomalyDetectionAgent
from agents.rhsa import RelationshipHealthScoringAgent
from agents.ira import InsightRecommendationAgent
from agents.eba import ExecutionBrokerAgent
from agents.cma import ContextMemoryAgent
from agents.fla import FeedbackLearningAgent
from agents.crga import CrossRelationshipGraphAgent

from models.schemas import (
    ActionProposal, AnomalyFlag, BehavioralMetrics, Contact,
    InsightPacket, InteractionEvent, PipelineRunResult,
    RelationshipHealthScore
)
from core.config import settings

logger = structlog.get_logger(__name__)


class PipelineOrchestrator:
    """
    Coordinates the 6-agent pipeline:
    INA → PRA → ADA → RHSA → IRA → [UAG gate] → EBA

    In-memory state store for hackathon. Replace with Redis + Postgres in prod.
    """

    def __init__(self, user_id: UUID):
        self.user_id = user_id

        # Core Agents
        self.ina = IngestionNormalizationAgent(user_id)
        self.pra = PatternRecognitionAgent(window_days=settings.PATTERN_WINDOW_DAYS)
        self.ada = AnomalyDetectionAgent(default_threshold=settings.ANOMALY_ZSCORE_THRESHOLD)
        self.rhsa = RelationshipHealthScoringAgent()
        
        # Advanced Lifecycle Agents
        self.cma = ContextMemoryAgent()
        self.fla = FeedbackLearningAgent()
        self.crga = CrossRelationshipGraphAgent()

        # High-level agents
        self.ira = InsightRecommendationAgent()
        # Link FLA to EBA for feedback loop
        self.eba = ExecutionBrokerAgent(fla=self.fla)

        # In-memory state stores
        self._contacts: Dict[UUID, Contact] = {}
        self._events: Dict[UUID, List[InteractionEvent]] = {}          # contact_id → events
        self._profile_history: Dict[UUID, List[BehavioralMetrics]] = {}   # contact_id → snapshots
        self._score_history: Dict[UUID, List[RelationshipHealthScore]] = {}
        self._anomaly_history: Dict[UUID, List[AnomalyFlag]] = {}
        self._insights: Dict[UUID, List[InsightPacket]] = {}
        self._proposals: Dict[UUID, ActionProposal] = {}               # proposal_id → proposal
        self._run_log: List[PipelineRunResult] = []

        self.log = logger.bind(orchestrator="pipeline", user_id=str(user_id))

    # ─────────────────────── Ingestion ───────────────────────

    async def ingest_events(
        self,
        raw_events: List[Dict],
        contact_alias_map: Optional[Dict[str, UUID]] = None,
    ) -> Dict:
        normalized, rejected = await self.ina.process_batch(raw_events, contact_alias_map)
        for event in normalized:
            self._events.setdefault(event.contact_id, []).append(event)
        return {
            "ingested": len(normalized),
            "rejected": len(rejected),
            "rejection_reasons": [r["reason"] for r in rejected],
        }

    def register_contact(self, contact: Contact) -> None:
        self._contacts[contact.contact_id] = contact
        # Register aliases in INA
        if contact.email:
            self.ina.register_alias(contact.email, contact.contact_id)
        self.ina.register_alias(contact.name, contact.contact_id)

    # ─────────────────────── Full Pipeline Run ───────────────────────

    async def run_pipeline(
        self,
        contact_ids: Optional[List[UUID]] = None,
        force_refresh: bool = False,
    ) -> PipelineRunResult:
        """
        Execute the full analysis pipeline for specified contacts (or all).
        Returns a run result summary. Does NOT dispatch any actions.
        """
        run_id = uuid4()
        started_at = datetime.now(timezone.utc)
        errors: List[str] = []

        self.log.info("pipeline_started", run_id=str(run_id))

        target_contacts = contact_ids or list(self._contacts.keys()) or list(self._events.keys())
        if not target_contacts:
            return PipelineRunResult(
                run_id=run_id,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
                errors=["No contacts found. Please register a contact first."],
            )

        # ── Stage 1: PRA — Behavioral Profiles ──
        events_subset = {
            cid: self._events.get(cid, [])
            for cid in target_contacts
        }
        current_profiles = self.pra.compute_all_profiles(events_subset)
        for cid, profile in current_profiles.items():
            self._profile_history.setdefault(cid, []).append(profile)

        # ── Stage 2: ADA — Anomaly Detection ──
        current_anomalies = self.ada.detect_all(
            current_profiles=current_profiles,
            historical_profiles=self._profile_history,
            events_by_contact=events_subset,
        )
        for cid, flags in current_anomalies.items():
            self._anomaly_history.setdefault(cid, []).extend(flags)

        # ── Stage 3: RHSA — Health Scoring ──
        current_scores = self.rhsa.compute_all(
            profiles=current_profiles,
            anomalies=current_anomalies,
            contacts=self._contacts,
            previous_scores=self._score_history,
            user_id=self.user_id,
        )
        for cid, score in current_scores.items():
            self._score_history.setdefault(cid, []).append(score)

        # ── Stage 3.5: CRGA — Graph Analysis ──
        # Detect organizational signals across the entire contact set
        account_anomalies = self.crga.analyze_graph(self._contacts, current_anomalies)
        # Add account signals to individual contacts' anomaly lists for IRA reasoning
        for f in account_anomalies:
            current_anomalies.setdefault(f.contact_id, []).append(f)

        # ── Stage 4: IRA — Insights & Proposals ──
        # Build contacts dict (create stubs for unknown contacts)
        contacts_subset = {}
        events_summaries = {}
        relationship_contexts = {}
        for cid in target_contacts:
            if cid in self._contacts:
                contacts_subset[cid] = self._contacts[cid]
            else:
                contacts_subset[cid] = Contact(
                    contact_id=cid,
                    user_id=self.user_id,
                    name=f"Contact {str(cid)[:8]}",
                )
            
            # Build channel-specific summary for IRA
            events = self._events.get(cid, [])
            events_summaries[cid] = self._summarize_events(events[-15:])
            
            # Fetch Qualitative Context (CMA)
            relationship_contexts[cid] = self.cma.get_summary_context(cid)

        try:
            new_insights, new_proposals = await self.ira.generate_all(
                contacts=contacts_subset,
                profiles=current_profiles,
                health_scores=current_scores,
                anomalies=current_anomalies,
                user_id=self.user_id,
                events_summaries=events_summaries,
                relationship_contexts=relationship_contexts,
                feedback_summary=self.fla.get_feedback_summary(),
            )

            for cid, insights in new_insights.items():
                self._insights.setdefault(cid, []).extend(insights)

            proposal_count = 0
            for cid, proposals in new_proposals.items():
                for p in proposals:
                    self._proposals[p.proposal_id] = p
                    proposal_count += 1

        except Exception as e:
            self.log.error("ira_stage_failed", error=str(e))
            errors.append(f"IRA error: {str(e)}")
            new_insights, new_proposals = {}, {}
            proposal_count = 0

        completed_at = datetime.now(timezone.utc)
        duration = (completed_at - started_at).total_seconds()

        result = PipelineRunResult(
            run_id=run_id,
            started_at=started_at,
            completed_at=completed_at,
            contacts_processed=len(target_contacts),
            insights_generated=sum(len(v) for v in new_insights.values()),
            proposals_generated=proposal_count,
            errors=errors,
        )
        self._run_log.append(result)

        self.log.info(
            "pipeline_completed",
            run_id=str(run_id),
            contacts=len(target_contacts),
            duration_s=round(duration, 2),
            insights=result.insights_generated,
            proposals=result.proposals_generated,
        )
        return result

    def _summarize_events(self, events: List[InteractionEvent]) -> Dict:
        """Categorizes recent events for the LLM."""
        if not events:
            return {}
        summary = {
            "email_previews": [],
            "slack_previews": [],
            "meeting_previews": [],
            "other_previews": []
        }
        for e in events:
            # Handle if channel is Enum or string
            chan_val = e.channel.value if hasattr(e.channel, "value") else str(e.channel)
            entry = {
                "ts": e.timestamp_utc.isoformat(),
                "dir": e.direction.value,
                "txt": e.raw_text_preview or "(No text available)"
            }
            if chan_val == "email": summary["email_previews"].append(entry)
            elif chan_val == "slack": summary["slack_previews"].append(entry)
            elif chan_val == "meeting": summary["meeting_previews"].append(entry)
            else: summary["other_previews"].append(entry)
        return summary

    # ─────────────────────── State Queries ───────────────────────

    def get_dashboard_data(self) -> Dict:
        """Aggregate data for dashboard display."""
        scores = {cid: history[-1] for cid, history in self._score_history.items() if history}
        pending_proposals = [
            p for p in self._proposals.values()
            if p.status.value == "pending_approval"
        ]
        recent_insights = []
        for insights in self._insights.values():
            recent_insights.extend(insights[-2:])
        recent_insights.sort(key=lambda x: x.generated_at, reverse=True)

        from collections import Counter
        bucket_counts = Counter(s.bucket.value for s in scores.values())

        return {
            "total_contacts": len(scores),
            "by_bucket": dict(bucket_counts),
            "pending_approvals": len(pending_proposals),
            "urgent_proposals": [
                p for p in pending_proposals
                if p.urgency.value in ("high", "critical")
            ],
            "recent_insights": recent_insights[:10],
            "contacts_by_score": [
                {
                    "contact_id": str(cid),
                    "name": self._contacts.get(cid, Contact(contact_id=cid, user_id=self.user_id, name="Unknown")).name,
                    "score": score.overall_score,
                    "bucket": score.bucket.value,
                    "velocity": score.score_velocity_14d,
                }
                for cid, score in sorted(scores.items(), key=lambda x: x[1].overall_score)
            ],
        }

    def get_contact_detail(self, contact_id: UUID) -> Optional[Dict]:
        """Full detail view for a single contact."""
        if contact_id not in self._contacts and contact_id not in self._events:
            return None

        # Build dummy profile/score if none exist yet
        profile = (self._profile_history.get(contact_id) or [None])[-1]
        score = (self._score_history.get(contact_id) or [None])[-1]
        anomalies = self._anomaly_history.get(contact_id, [])[-5:]
        insights = self._insights.get(contact_id, [])[-5:]
        proposals = [
            p for p in self._proposals.values()
            if p.contact_id == contact_id
        ]

        return {
            "contact": self._contacts.get(contact_id),
            "profile": profile,
            "health_score": score,
            "anomalies": anomalies,
            "insights": insights,
            "proposals": proposals,
            "event_count": len(self._events.get(contact_id, [])),
            "events": self._events.get(contact_id, [])[-20:],
            "score_history": score.score_history if score else [],
        }

    def get_pending_proposals(self) -> List[ActionProposal]:
        return [
            p for p in self._proposals.values()
            if p.status.value == "pending_approval"
        ]

    def get_proposal(self, proposal_id: UUID) -> Optional[ActionProposal]:
        return self._proposals.get(proposal_id)
