"""
Agent 3: Anomaly Detection Agent (ADA)
Responsibility: Statistical outlier detection over BehavioralProfiles.
Uses z-score thresholds and personalized baselines to flag anomalies.
Produces AnomalyFlag records with causal hypotheses.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID
import math
import structlog

from models.schemas import AnomalyFlag, AnomalyType, BehavioralMetrics, InteractionEvent

logger = structlog.get_logger(__name__)


# Anomaly detection configuration per metric
ANOMALY_CONFIG = {
    "interactions_per_week": {
        "type": AnomalyType.COMMUNICATION_SILENCE,
        "direction": "low",  # anomalous when much lower than baseline
        "threshold_sigma": 2.0,
        "hypothesis_template": (
            "Communication frequency has dropped to {value:.1f} interactions/week "
            "versus baseline of {baseline:.1f}. This {sigma:.1f}σ deviation suggests "
            "possible disengagement, competing priority, or unresolved friction."
        ),
    },
    "avg_response_latency_hours": {
        "type": AnomalyType.LATENCY_INCREASE,
        "direction": "high",
        "threshold_sigma": 2.0,
        "hypothesis_template": (
            "Average response latency is {value:.1f} hours vs baseline {baseline:.1f} hours "
            "({sigma:.1f}σ). Increasing latency often precedes communication dropout and may "
            "indicate reduced prioritization or workload pressure."
        ),
    },
    "avg_sentiment": {
        "type": AnomalyType.SENTIMENT_DEGRADATION,
        "direction": "low",
        "threshold_sigma": 1.5,  # lower threshold — sentiment shifts are meaningful earlier
        "hypothesis_template": (
            "Sentiment has fallen to {value:.2f} from baseline {baseline:.2f} ({sigma:.1f}σ). "
            "Sustained sentiment decline across multiple interactions suggests unresolved tension "
            "or misaligned expectations."
        ),
    },
    "outbound_ratio": {
        "type": AnomalyType.RECIPROCITY_IMBALANCE,
        "direction": "high",
        "threshold_sigma": 2.0,
        "hypothesis_template": (
            "Outbound ratio is {value:.1%} vs baseline {baseline:.1%} ({sigma:.1f}σ). "
            "User is driving nearly all communication. This reciprocity imbalance may indicate "
            "waning interest from the contact or relationship fatigue."
        ),
    },
}


class AnomalyDetectionAgent:
    """
    ADA: Detects behavioral anomalies using personalized z-score baselines.
    Baseline is computed from historical profile snapshots per contact,
    not from a global population — making detection context-aware.
    """

    def __init__(self, default_threshold: float = 2.0):
        self.default_threshold = default_threshold
        self.log = logger.bind(agent="ADA")

    # ─────────────────────── Public Interface ───────────────────────

    def detect_anomalies(
        self,
        current_profile: BehavioralMetrics,
        historical_profiles: List[BehavioralMetrics],
        events: Optional[List[InteractionEvent]] = None,
    ) -> List[AnomalyFlag]:
        """
        Detect anomalies for a single contact.
        historical_profiles: previous BehavioralMetrics snapshots for this contact.
        Minimum 3 historical snapshots required for statistical significance.
        """
        flags: List[AnomalyFlag] = []

        if len(historical_profiles) < 3:
            self.log.debug(
                "insufficient_history",
                contact_id=str(current_profile.contact_id),
                snapshots=len(historical_profiles),
            )
            return flags

        # Run metric-level anomaly checks
        for metric_name, config in ANOMALY_CONFIG.items():
            flag = self._check_metric_anomaly(
                metric_name=metric_name,
                current_profile=current_profile,
                historical_profiles=historical_profiles,
                config=config,
            )
            if flag:
                flags.append(flag)

        # Run composite anomaly checks
        silence_flag = self._check_communication_silence(
            current_profile, historical_profiles, events or []
        )
        if silence_flag:
            flags.append(silence_flag)

        channel_flag = self._check_channel_migration(
            current_profile, historical_profiles
        )
        if channel_flag:
            flags.append(channel_flag)

        if flags:
            self.log.info(
                "anomalies_detected",
                contact_id=str(current_profile.contact_id),
                count=len(flags),
                types=[f.anomaly_type for f in flags],
            )

        return flags

    def detect_all(
        self,
        current_profiles: Dict[UUID, BehavioralMetrics],
        historical_profiles: Dict[UUID, List[BehavioralMetrics]],
        events_by_contact: Optional[Dict[UUID, List[InteractionEvent]]] = None,
    ) -> Dict[UUID, List[AnomalyFlag]]:
        """Batch anomaly detection for all contacts."""
        results: Dict[UUID, List[AnomalyFlag]] = {}
        for contact_id, profile in current_profiles.items():
            history = historical_profiles.get(contact_id, [])
            events = (events_by_contact or {}).get(contact_id, [])
            results[contact_id] = self.detect_anomalies(profile, history, events)
        return results

    # ─────────────────────── Metric-Level Checks ───────────────────────

    def _check_metric_anomaly(
        self,
        metric_name: str,
        current_profile: BehavioralMetrics,
        historical_profiles: List[BehavioralMetrics],
        config: Dict,
    ) -> Optional[AnomalyFlag]:
        current_value = getattr(current_profile, metric_name, None)
        if current_value is None:
            return None

        # Get values and timestamps
        data = [
            (getattr(p, metric_name), p.computed_at)
            for p in historical_profiles
            if getattr(p, metric_name, None) is not None
        ]
        if len(data) < 3:
            return None

        historical_values = [d[0] for d in data]
        timestamps = [d[1] for d in data]

        baseline, stddev = self._stats(historical_values, timestamps)
        if stddev < 0.001:  # no variation = no meaningful anomaly
            return None

        z_score = (current_value - baseline) / stddev
        threshold = config.get("threshold_sigma", self.default_threshold)
        direction = config["direction"]

        is_anomalous = (direction == "low" and z_score < -threshold) or \
                       (direction == "high" and z_score > threshold)

        if not is_anomalous:
            return None

        abs_sigma = abs(z_score)
        hypothesis = config["hypothesis_template"].format(
            value=current_value,
            baseline=baseline,
            sigma=abs_sigma,
        )

        return AnomalyFlag(
            contact_id=current_profile.contact_id,
            anomaly_type=config["type"],
            confidence=self._sigma_to_confidence(abs_sigma),
            z_score=round(z_score, 3),
            metric_name=metric_name,
            metric_value=round(current_value, 4),
            metric_baseline=round(baseline, 4),
            causal_hypothesis=hypothesis,
        )

    # ─────────────────────── Composite Checks ───────────────────────

    def _check_communication_silence(
        self,
        profile: BehavioralMetrics,
        history: List[BehavioralMetrics],
        events: List[InteractionEvent],
    ) -> Optional[AnomalyFlag]:
        """
        Detects extended silence: current gap since last contact vs. historical
        typical response cadence.
        """
        # Get values and timestamps
        data = [
            (p.days_since_last_contact, p.computed_at) 
            for p in history 
            if p.days_since_last_contact < 900
        ]
        if len(data) < 3:
            return None

        historical_gaps = [d[0] for d in data]
        timestamps = [d[1] for d in data]

        baseline, stddev = self._stats(historical_gaps, timestamps)
        if stddev < 0.5:
            return None

        current_gap = profile.days_since_last_contact
        z_score = (current_gap - baseline) / stddev

        if z_score < 2.0:
            return None

        hypothesis = (
            f"Contact has been silent for {current_gap:.0f} days, which is {abs(z_score):.1f}σ "
            f"above the historical average gap of {baseline:.0f} days. "
            f"This silence pattern is statistically unusual for this relationship and warrants proactive outreach."
        )

        return AnomalyFlag(
            contact_id=profile.contact_id,
            anomaly_type=AnomalyType.COMMUNICATION_SILENCE,
            confidence=self._sigma_to_confidence(abs(z_score)),
            z_score=round(z_score, 3),
            metric_name="days_since_last_contact",
            metric_value=round(current_gap, 1),
            metric_baseline=round(baseline, 1),
            causal_hypothesis=hypothesis,
            supporting_event_ids=[e.event_id for e in events[-3:]] if events else [],
        )

    def _check_channel_migration(
        self,
        profile: BehavioralMetrics,
        history: List[BehavioralMetrics],
    ) -> Optional[AnomalyFlag]:
        """
        Detects meaningful channel migration.
        Moving from multi-channel to single-channel often signals friction.
        """
        if not history:
            return None

        current_diversity = profile.channel_diversity_score
        data = [
            (p.channel_diversity_score, p.computed_at) 
            for p in history
        ]
        if len(data) < 3:
            return None

        historical_diversities = [d[0] for d in data]
        timestamps = [d[1] for d in data]

        baseline, stddev = self._stats(historical_diversities, timestamps)
        if stddev < 0.05:
            return None

        z_score = (current_diversity - baseline) / stddev
        if z_score > -2.0:  # only flag if diversity dropped significantly
            return None

        hypothesis = (
            f"Channel diversity score dropped to {current_diversity:.2f} from baseline {baseline:.2f}. "
            f"Contact interaction has consolidated onto {profile.primary_channel.value} only. "
            f"Reduction in channel variety may indicate formalization of relationship or emerging friction."
        )

        return AnomalyFlag(
            contact_id=profile.contact_id,
            anomaly_type=AnomalyType.CHANNEL_MIGRATION,
            confidence=self._sigma_to_confidence(abs(z_score)),
            z_score=round(z_score, 3),
            metric_name="channel_diversity_score",
            metric_value=round(current_diversity, 3),
            metric_baseline=round(baseline, 3),
            causal_hypothesis=hypothesis,
        )

    # ─────────────────────── Statistical Helpers ───────────────────────

    def _stats(self, values: List[float], timestamps: Optional[List[datetime]] = None) -> Tuple[float, float]:
        """
        Returns (mean, stddev) for a list of values.
        If timestamps are provided, applies exponential temporal weighting (decay).
        """
        n = len(values)
        if n == 0:
            return 0.0, 0.0
        
        if not timestamps:
            # Simple average
            mean = sum(values) / n
            if n == 1: return mean, 0.0
            variance = sum((x - mean) ** 2 for x in values) / (n - 1)
            return mean, math.sqrt(variance)

        # Weighted average
        now = datetime.now(timezone.utc)
        weights = []
        for ts in timestamps:
            # Convert to days ago
            days_ago = (now - ts).total_seconds() / 86400
            # Decay constant: 0.05 gives ~14 day half-life
            w = math.exp(-0.05 * days_ago)
            weights.append(max(w, 0.01)) # Minimum weight to prevent zeroing

        total_w = sum(weights)
        weighted_mean = sum(v * w for v, w in zip(values, weights)) / total_w
        
        if n == 1:
            return weighted_mean, 0.0
            
        # Weighted sample variance
        # Var = [sum(w*(x-mu)^2)] / [sum(w) * (n-1)/n]
        weighted_var = sum(w * (v - weighted_mean) ** 2 for v, w in zip(values, weights)) / (total_w * (n-1)/n)
        
        return weighted_mean, math.sqrt(max(0, weighted_var))

    def _sigma_to_confidence(self, sigma: float) -> float:
        """
        Convert sigma distance to a confidence score in [0, 1].
        2σ → ~0.70, 3σ → ~0.90, 4σ → ~0.97
        """
        if sigma < 2.0:
            return 0.5
        if sigma >= 4.0:
            return 0.98
        # Interpolate between 2σ (0.70) and 4σ (0.97)
        return round(0.70 + (sigma - 2.0) / 2.0 * 0.27, 3)
