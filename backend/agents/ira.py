"""
Agent 5: Insight & Recommendation Agent (IRA)
Responsibility: The LLM reasoning core. Synthesizes upstream artifacts into
structured InsightPackets and ActionProposals. NEVER executes actions.
All proposals are born in PENDING_APPROVAL status.
"""
from __future__ import annotations
import json
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional
from uuid import UUID
import anthropic
import structlog
from services.llm_factory import llm_provider

from models.schemas import (
    ActionProposal, AnomalyFlag, BehavioralMetrics,
    Contact, InsightPacket, InsightType, ProposedAction,
    ProposalStatus, RelationshipHealthScore, UrgencyLevel
)
from core.config import settings

logger = structlog.get_logger(__name__)

# System prompt — tightly constrained to prevent hallucination and scope creep
IRA_SYSTEM_PROMPT = """You are the Insight & Recommendation core of a relationship intelligence system.
You receive structured JSON artifacts about a person's communication patterns and relationship health.
Your output must be valid JSON only — no prose, no markdown, no commentary.

CRITICAL CONSTRAINTS:
1. You analyze patterns, not content. You never reference specific private message text.
2. All action proposals must be advisory only. You NEVER claim to execute anything.
3. Base all reasoning strictly on the provided metrics, channel summaries, and relationship context.
4. Channel Handling & Tone:
   - For **EMAIL**: Suggested content must be **Formal, Polite, and Well-Structured**. Focus on follow-ups and scheduling.
   - For **CHAT (Slack/SMS)**: Suggested content can be **Semi-Formal to Informal**. Focus on immediate response and tone-matching.
   - For **MEETING**: Provide crisp summaries of the interaction and suggest tactical next steps.
5. Respect Learned Preferences: Adhere to the feedback summary provided in the context to avoid previously rejected patterns.

OUTPUT SCHEMA:
{
  "insights": [
    {
      "insight_type": "sentiment_degradation|communication_silence|relationship_strengthening|anomaly_cluster|health_score_change|meeting_summary|email_followup_advice",
      "summary": "One sentence summary",
      "detail": "2-3 sentence detailed analysis citing specific metrics and context",
      "confidence": 0.0-1.0
    }
  ],
  "proposals": [
    {
      "proposed_action": "send_follow_up_email|send_slack_message|schedule_meeting|log_crm_note|send_sms",
      "rationale": "Data-driven explanation. Cite deal stage or previous notes if available.",
      "suggested_content_stub": "Draft message text. Adhere strictly to channel tone (Formal for Email, Flexible for Chat).",
      "urgency": "low|medium|high|critical",
      "days_until_expiry": 7
    }
  ]
}
"""


class InsightRecommendationAgent:
    """
    IRA: Calls Claude to synthesize behavioral artifacts into human-readable
    insights and structured action proposals. All proposals are PENDING_APPROVAL.
    """

    def __init__(self):
        self.log = logger.bind(agent="IRA")

    # ─────────────────────── Public Interface ───────────────────────

    async def generate(
        self,
        contact: Contact,
        profile: BehavioralMetrics,
        health_score: RelationshipHealthScore,
        anomaly_flags: List[AnomalyFlag],
        user_id: UUID,
        recent_events_summary: Optional[Dict] = None,
        relationship_context: Optional[Dict] = None,
        feedback_summary: Optional[str] = None,
    ) -> tuple[List[InsightPacket], List[ActionProposal]]:
        """
        Generate insights and proposals for a single contact.
        """
        # Build structured context (NO raw message content)
        context = self._build_context(
            contact, profile, health_score, anomaly_flags, 
            recent_events_summary, relationship_context, feedback_summary
        )

        # Skip LLM call if there's nothing interesting to report
        if not self._is_worth_analyzing(profile, health_score, anomaly_flags):
            self.log.debug("skipping_analysis", contact_id=str(contact.contact_id), reason="no_signals")
            return [], []

        try:
            raw_output = await self._call_llm(context)
            insights = self._parse_insights(raw_output, contact.contact_id, user_id)
            proposals = self._parse_proposals(raw_output, contact.contact_id, user_id)

            self.log.info(
                "generation_complete",
                contact_id=str(contact.contact_id),
                insights=len(insights),
                proposals=len(proposals),
            )
            return insights, proposals

        except Exception as e:
            self.log.error("generation_failed", contact_id=str(contact.contact_id), error=str(e))
            return [], []

    async def generate_all(
        self,
        contacts: Dict[UUID, Contact],
        profiles: Dict[UUID, BehavioralMetrics],
        health_scores: Dict[UUID, RelationshipHealthScore],
        anomalies: Dict[UUID, List[AnomalyFlag]],
        user_id: UUID,
        events_summaries: Optional[Dict[UUID, Dict]] = None,
        relationship_contexts: Optional[Dict[UUID, Dict]] = None,
        feedback_summary: Optional[str] = None,
    ) -> tuple[Dict[UUID, List[InsightPacket]], Dict[UUID, List[ActionProposal]]]:
        all_insights: Dict[UUID, List[InsightPacket]] = {}
        all_proposals: Dict[UUID, List[ActionProposal]] = {}
        events_summaries = events_summaries or {}
        relationship_contexts = relationship_contexts or {}

        for contact_id, contact in contacts.items():
            if contact_id not in profiles:
                continue
            insights, proposals = await self.generate(
                contact=contact,
                profile=profiles[contact_id],
                health_score=health_scores.get(contact_id),
                anomaly_flags=anomalies.get(contact_id, []),
                user_id=user_id,
                recent_events_summary=events_summaries.get(contact_id),
                relationship_context=relationship_contexts.get(contact_id),
                feedback_summary=feedback_summary,
            )
            all_insights[contact_id] = insights
            all_proposals[contact_id] = proposals

        return all_insights, all_proposals

    # ─────────────────────── Context Builder ───────────────────────

    def _build_context(
        self,
        contact: Contact,
        profile: BehavioralMetrics,
        health_score: Optional[RelationshipHealthScore],
        anomaly_flags: List[AnomalyFlag],
        recent_events_summary: Optional[Dict],
        relationship_context: Optional[Dict],
        feedback_summary: Optional[str],
    ) -> str:
        context = {
            "learned_preferences": feedback_summary or "None",
            "relationship_meta": relationship_context or {},
            "contact": {
                "name": contact.name,
                "organization": contact.organization,
                "role": contact.role,
                "tags": contact.tags,
            },
            "behavioral_metrics": {
                "window_days": profile.window_days,
                "interactions_per_week": profile.interactions_per_week,
                "interactions_per_week_delta": profile.interactions_per_week_delta,
                "avg_response_latency_hours": profile.avg_response_latency_hours,
                "latency_trend_slope": profile.latency_trend_slope,
                "avg_sentiment": profile.avg_sentiment,
                "sentiment_trend_slope": profile.sentiment_trend_slope,
                "outbound_ratio": profile.outbound_ratio,
                "initiation_ratio": profile.initiation_ratio,
                "days_since_last_contact": profile.days_since_last_contact,
                "days_since_last_inbound": profile.days_since_last_inbound,
                "primary_channel": profile.primary_channel.value,
                "total_interactions_window": profile.total_interactions_window,
            },
            "health_score": {
                "overall": health_score.overall_score if health_score else None,
                "bucket": health_score.bucket.value if health_score else None,
                "score_velocity_14d": health_score.score_velocity_14d if health_score else None,
                "components": {
                    "frequency": health_score.frequency_score if health_score else None,
                    "sentiment": health_score.sentiment_score if health_score else None,
                    "reciprocity": health_score.reciprocity_score if health_score else None,
                    "recency": health_score.recency_score if health_score else None,
                    "anomaly_penalty": health_score.anomaly_penalty if health_score else None,
                },
            },
            "anomaly_flags": [
                {
                    "type": f.anomaly_type.value,
                    "confidence": f.confidence,
                    "z_score": f.z_score,
                    "metric": f.metric_name,
                    "value_vs_baseline": f"{f.metric_value} vs {f.metric_baseline}",
                    "hypothesis": f.causal_hypothesis,
                }
                for f in anomaly_flags
            ],
            "recent_events_summary": recent_events_summary or {},
        }
        return json.dumps(context, indent=2)

    # ─────────────────────── LLM Call ───────────────────────

    async def _call_llm(self, context: str) -> Dict:
        user_prompt = f"""Analyze this relationship data and generate insights and action proposals.

RELATIONSHIP DATA:
{context}

Return ONLY valid JSON matching the output schema. No other text."""

        from services.llm_factory import llm_provider
        
        # Use the default provider (Gemini or Groq)
        raw_text = await llm_provider.generate_completion(
            prompt=user_prompt,
            system_prompt=IRA_SYSTEM_PROMPT,
            temperature=0.1
        )
        
        raw_text = raw_text.strip()
        # Strip any accidental markdown code fences
        if raw_text.startswith("```"):
            raw_text = raw_text.split("```")[1]
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
        if raw_text.endswith("```"):
            raw_text = raw_text.rsplit("```", 1)[0]

        return json.loads(raw_text)

    # ─────────────────────── Parsers ───────────────────────

    def _parse_insights(
        self, raw: Dict, contact_id: UUID, user_id: UUID
    ) -> List[InsightPacket]:
        insights = []
        for item in raw.get("insights", []):
            try:
                insight_type = InsightType(item["insight_type"])
                insights.append(InsightPacket(
                    contact_id=contact_id,
                    user_id=user_id,
                    insight_type=insight_type,
                    summary=item["summary"],
                    detail=item["detail"],
                    confidence=float(item.get("confidence", 0.7)),
                ))
            except Exception as e:
                self.log.warning("insight_parse_error", error=str(e), item=item)
        return insights

    def _parse_proposals(
        self, raw: Dict, contact_id: UUID, user_id: UUID
    ) -> List[ActionProposal]:
        proposals = []
        now = datetime.now(timezone.utc)
        for item in raw.get("proposals", []):
            try:
                action = ProposedAction(item["proposed_action"])
                urgency = UrgencyLevel(item.get("urgency", "medium"))
                days_expiry = int(item.get("days_until_expiry", 7))
                expiry = now + timedelta(days=days_expiry)

                proposals.append(ActionProposal(
                    contact_id=contact_id,
                    user_id=user_id,
                    proposed_action=action,
                    rationale=item["rationale"],
                    suggested_content_stub=item["suggested_content_stub"],
                    urgency=urgency,
                    expiry=expiry,
                    status=ProposalStatus.PENDING_APPROVAL,
                    status_history=[{
                        "status": ProposalStatus.GENERATED.value,
                        "timestamp": now.isoformat(),
                    }],
                ))
            except Exception as e:
                self.log.warning("proposal_parse_error", error=str(e), item=item)
        return proposals

    # ─────────────────────── Signal Filter ───────────────────────

    def _is_worth_analyzing(
        self,
        profile: BehavioralMetrics,
        health_score: Optional[RelationshipHealthScore],
        anomaly_flags: List[AnomalyFlag],
    ) -> bool:
        """Skip LLM call if there are no meaningful signals to report."""
        if anomaly_flags:
            return True
        if health_score and health_score.bucket in ("critical", "at_risk"):
            return True
        if health_score and abs(health_score.score_velocity_14d) > 10:
            return True
        if profile.interactions_per_week_delta < -2:
            return True
        if profile.sentiment_trend_slope < -0.05:
            return True
        if profile.total_interactions_window > 0 and health_score and health_score.overall_score > 75:
            return True  # Also generate positive reinforcement insights
        return False
