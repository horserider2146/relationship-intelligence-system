"""
Agent 4: Relationship Health Scoring Agent (RHSA)
Responsibility: Compute composite RelationshipHealthScore from BehavioralMetrics
and AnomalyFlags. Tracks score velocity and bucket transitions.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID
import structlog

from models.schemas import (
    AnomalyFlag, AnomalyType, BehavioralMetrics,
    HealthBucket, RelationshipHealthScore, Contact
)
from core.config import settings

logger = structlog.get_logger(__name__)


def _bucket(score: float) -> HealthBucket:
    if score < 30:
        return HealthBucket.CRITICAL
    if score < 56:
        return HealthBucket.AT_RISK
    if score < 75:
        return HealthBucket.STABLE
    return HealthBucket.STRONG


class RelationshipHealthScoringAgent:
    """
    RHSA: Pure computation agent. No LLM calls — deterministic scoring
    using configurable weighted formula.

    Score = w1*FrequencyScore + w2*SentimentScore + w3*ReciprocityScore
          + w4*RecencyScore - w5*AnomalyPenalty

    All component scores are normalized to [0, 100].
    """

    def __init__(
        self,
        w_frequency: float = None,
        w_sentiment: float = None,
        w_reciprocity: float = None,
        w_recency: float = None,
        w_anomaly: float = None,
    ):
        self.w_frequency = w_frequency or settings.HEALTH_SCORE_FREQUENCY_WEIGHT
        self.w_sentiment = w_sentiment or settings.HEALTH_SCORE_SENTIMENT_WEIGHT
        self.w_reciprocity = w_reciprocity or settings.HEALTH_SCORE_RECIPROCITY_WEIGHT
        self.w_recency = w_recency or settings.HEALTH_SCORE_RECENCY_WEIGHT
        self.w_anomaly = w_anomaly or settings.HEALTH_SCORE_ANOMALY_PENALTY_WEIGHT
        self.log = logger.bind(agent="RHSA")

    # ─────────────────────── Public Interface ───────────────────────

    def compute_score(
        self,
        profile: BehavioralMetrics,
        anomaly_flags: List[AnomalyFlag],
        contact: Optional[Contact] = None,
        previous_scores: Optional[List[RelationshipHealthScore]] = None,
        user_id: Optional[UUID] = None,
    ) -> RelationshipHealthScore:
        """Compute health score for a single contact."""
        now = datetime.now(timezone.utc)
        
        # Determine contextual weights
        weights = self._get_contextual_weights(contact)

        # Component scores
        freq_score = self._frequency_score(profile)
        sent_score = self._sentiment_score(profile)
        recip_score = self._reciprocity_score(profile)
        recency_score = self._recency_score(profile)
        anomaly_penalty = self._anomaly_penalty(anomaly_flags)

        # Weighted composite (normalize weights to ensure they sum correctly)
        total_w = sum(weights.values())
        raw_score = (
            weights["frequency"] * freq_score
            + weights["sentiment"] * sent_score
            + weights["reciprocity"] * recip_score
            + weights["recency"] * recency_score
        ) / total_w

        # Apply anomaly penalty (subtracts from final score)
        overall = max(0.0, min(100.0, raw_score - anomaly_penalty))

        # Score velocity: change vs 14 days ago
        velocity = self._compute_velocity(overall, previous_scores)

        # Build score history (keep last 30 entries)
        score_history = []
        if previous_scores:
            for s in previous_scores[-29:]:
                score_history.append({
                    "date": s.computed_at.isoformat(),
                    "score": s.overall_score,
                    "bucket": s.bucket.value,
                })
        score_history.append({
            "date": now.isoformat(),
            "score": round(overall, 2),
            "bucket": _bucket(overall).value,
        })

        result = RelationshipHealthScore(
            contact_id=profile.contact_id,
            user_id=user_id or UUID("00000000-0000-0000-0000-000000000000"),
            computed_at=now,
            frequency_score=round(freq_score, 2),
            sentiment_score=round(sent_score, 2),
            reciprocity_score=round(recip_score, 2),
            recency_score=round(recency_score, 2),
            anomaly_penalty=round(anomaly_penalty, 2),
            overall_score=round(overall, 2),
            bucket=_bucket(overall),
            score_velocity_14d=round(velocity, 2),
            score_history=score_history,
        )

        self.log.debug(
            "score_computed",
            contact_id=str(profile.contact_id),
            overall=overall,
            bucket=result.bucket.value,
            velocity=velocity,
            components={
                "freq": freq_score, "sent": sent_score,
                "recip": recip_score, "recency": recency_score,
                "anomaly_penalty": anomaly_penalty,
            },
        )

        return result

    def compute_all(
        self,
        profiles: Dict[UUID, BehavioralMetrics],
        anomalies: Dict[UUID, List[AnomalyFlag]],
        contacts: Optional[Dict[UUID, Contact]] = None,
        previous_scores: Optional[Dict[UUID, List[RelationshipHealthScore]]] = None,
        user_id: Optional[UUID] = None,
    ) -> Dict[UUID, RelationshipHealthScore]:
        results = {}
        contacts = contacts or {}
        for contact_id, profile in profiles.items():
            flags = anomalies.get(contact_id, [])
            history = (previous_scores or {}).get(contact_id, [])
            contact = contacts.get(contact_id)
            try:
                results[contact_id] = self.compute_score(profile, flags, contact, history, user_id)
            except Exception as e:
                self.log.warning("score_failed", contact_id=str(contact_id), error=str(e))
        return results

    def _get_contextual_weights(self, contact: Optional[Contact]) -> Dict[str, float]:
        """Adjusts weights based on contact type/tags."""
        base = {
            "frequency": self.w_frequency,
            "sentiment": self.w_sentiment,
            "reciprocity": self.w_reciprocity,
            "recency": self.w_recency
        }
        
        if not contact or not contact.tags:
            return base
            
        tags = [t.lower() for t in contact.tags]
        
        # Vendor: Reciprocity matters less (you pay them to respond)
        if "vendor" in tags or "service" in tags:
            base["reciprocity"] *= 0.5
            base["frequency"] *= 1.2
            
        # Prospect: Sentiment and Recency are critical
        if "prospect" in tags or "lead" in tags:
            base["sentiment"] *= 1.5
            base["recency"] *= 1.2
            
        return base

    # ─────────────────────── Component Scorers ───────────────────────

    def _frequency_score(self, profile: BehavioralMetrics) -> float:
        """
        Score based on interaction frequency relative to healthy baseline.
        Healthy: 3+ interactions/week = 80+
        Decaying: 1/week = ~50, silence = 0
        """
        ipw = profile.interactions_per_week

        # Sigmoidal mapping: peaks at ~5 interactions/week
        if ipw <= 0:
            base = 0.0
        elif ipw >= 7:
            base = 100.0
        else:
            # 0→0, 1→35, 2→55, 3→70, 5→85, 7→100
            base = 100 * (1 - (1 / (1 + (ipw / 2.0) ** 1.5)))

        # Apply delta penalty: if frequency is rapidly declining, reduce score
        delta_penalty = max(0, -profile.interactions_per_week_delta * 5)
        return max(0.0, min(100.0, base - delta_penalty))

    def _sentiment_score(self, profile: BehavioralMetrics) -> float:
        """
        Map sentiment [-1, 1] to [0, 100], then apply slope penalty.
        Neutral (0.0) → 50, Strongly positive (0.5+) → 80+
        """
        # Linear mapping: [-1,1] → [0,100]
        base = (profile.avg_sentiment + 1.0) / 2.0 * 100.0

        # Slope penalty: sustained decline reduces score proportionally
        slope_penalty = max(0, -profile.sentiment_trend_slope * 500)
        return max(0.0, min(100.0, base - slope_penalty))

    def _reciprocity_score(self, profile: BehavioralMetrics) -> float:
        """
        Score based on balance of communication.
        Ideal outbound_ratio: 0.4–0.6 (balanced) → high score
        Extreme imbalance (0.9+ outbound) → low score
        """
        ratio = profile.outbound_ratio
        # Distance from ideal 0.5
        imbalance = abs(ratio - 0.5)

        # 0 imbalance → 100, 0.5 imbalance (all one way) → 10
        base = 100 - (imbalance * 180)

        # Bonus if contact initiates sometimes
        if profile.initiation_ratio < 0.8:  # contact occasionally initiates
            base += 5

        return max(0.0, min(100.0, base))

    def _recency_score(self, profile: BehavioralMetrics) -> float:
        """
        Score based on recency of last contact.
        0 days → 100, 7 days → 75, 30 days → 40, 90 days → 10
        Exponential decay.
        """
        import math
        days = profile.days_since_last_contact
        if days <= 0:
            return 100.0
        # Decay constant: ~0.025 gives 90 days → ~10 score
        score = 100 * math.exp(-0.025 * days)
        return max(0.0, min(100.0, score))

    def _anomaly_penalty(self, flags: List[AnomalyFlag]) -> float:
        """
        Compute total penalty from active anomaly flags.
        Penalty is weighted by confidence and anomaly type severity.
        """
        SEVERITY_WEIGHTS = {
            AnomalyType.COMMUNICATION_SILENCE: 20,
            AnomalyType.SENTIMENT_DEGRADATION: 15,
            AnomalyType.LATENCY_INCREASE: 10,
            AnomalyType.RECIPROCITY_IMBALANCE: 10,
            AnomalyType.CHANNEL_MIGRATION: 8,
        }
        total_penalty = 0.0
        for flag in flags:
            base_penalty = SEVERITY_WEIGHTS.get(flag.anomaly_type, 8)
            total_penalty += base_penalty * flag.confidence

        # Cap total penalty so anomalies don't zero out an otherwise healthy score
        return min(total_penalty, 35.0)

    # ─────────────────────── Velocity ───────────────────────

    def _compute_velocity(
        self,
        current_score: float,
        previous_scores: Optional[List[RelationshipHealthScore]],
    ) -> float:
        """Score change over last 14 days."""
        if not previous_scores:
            return 0.0

        now = datetime.now(timezone.utc)
        target_window = 14 * 86400  # seconds

        # Find the score closest to 14 days ago
        closest = None
        closest_delta = float("inf")

        for s in previous_scores:
            age = (now - s.computed_at).total_seconds()
            if abs(age - target_window) < closest_delta:
                closest_delta = abs(age - target_window)
                closest = s

        if closest is None:
            return 0.0

        return current_score - closest.overall_score
