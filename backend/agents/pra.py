"""
Agent 2: Pattern Recognition Agent (PRA)
Responsibility: Stateful time-series analysis over InteractionEvents.
Computes BehavioralMetrics per contact with sliding windows and delta annotations.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple
from uuid import UUID
import statistics
import structlog

from models.schemas import (
    BehavioralMetrics, Channel, Direction, InteractionEvent
)

logger = structlog.get_logger(__name__)


class PatternRecognitionAgent:
    """
    PRA: Analyzes interaction event streams to detect behavioral patterns.
    Operates on sliding windows to compute frequency, latency, sentiment,
    reciprocity, recency, and channel metrics.
    """

    def __init__(self, window_days: int = 30):
        self.window_days = window_days
        self.log = logger.bind(agent="PRA")

    # ─────────────────────── Public Interface ───────────────────────

    def compute_profile(
        self,
        contact_id: UUID,
        events: List[InteractionEvent],
        now: Optional[datetime] = None,
    ) -> BehavioralMetrics:
        """
        Compute BehavioralMetrics for a single contact given their event history.
        Events should span at least 2x the window_days for delta computation.
        """
        now = now or datetime.now(timezone.utc)
        window_start = now - timedelta(days=self.window_days)
        prev_window_start = window_start - timedelta(days=self.window_days)

        # Sort by timestamp
        sorted_events = sorted(events, key=lambda e: e.timestamp_utc)

        # Partition events into current and previous windows
        current = [e for e in sorted_events if e.timestamp_utc >= window_start]
        previous = [e for e in sorted_events if prev_window_start <= e.timestamp_utc < window_start]

        current_metrics = self._compute_window_metrics(current, now)
        previous_metrics = self._compute_window_metrics(previous, window_start)

        # Compute deltas
        freq_delta = current_metrics["interactions_per_week"] - previous_metrics["interactions_per_week"]
        latency_slope = self._compute_latency_slope(sorted_events, now)
        sentiment_slope = self._compute_sentiment_slope(sorted_events, now)

        # Primary channel
        primary_channel = self._dominant_channel(current)

        # Days since contact
        last_event = max((e.timestamp_utc for e in sorted_events), default=None)
        last_inbound = max(
            (e.timestamp_utc for e in sorted_events if e.direction == Direction.INBOUND),
            default=None,
        )

        days_since = (now - last_event).total_seconds() / 86400 if last_event else 999
        days_since_inbound = (now - last_inbound).total_seconds() / 86400 if last_inbound else 999

        metrics = BehavioralMetrics(
            contact_id=contact_id,
            computed_at=now,
            window_days=self.window_days,
            interactions_per_week=round(current_metrics["interactions_per_week"], 2),
            interactions_per_week_delta=round(freq_delta, 2),
            avg_response_latency_hours=round(current_metrics["avg_latency"], 2),
            latency_trend_slope=round(latency_slope, 4),
            avg_sentiment=round(current_metrics["avg_sentiment"], 4),
            sentiment_trend_slope=round(sentiment_slope, 4),
            outbound_ratio=round(current_metrics["outbound_ratio"], 3),
            initiation_ratio=round(current_metrics["initiation_ratio"], 3),
            days_since_last_contact=round(days_since, 1),
            days_since_last_inbound=round(days_since_inbound, 1),
            primary_channel=primary_channel,
            channel_diversity_score=round(self._channel_diversity(current), 3),
            total_interactions_window=len(current),
            inbound_count=sum(1 for e in current if e.direction == Direction.INBOUND),
            outbound_count=sum(1 for e in current if e.direction == Direction.OUTBOUND),
        )

        self.log.debug(
            "profile_computed",
            contact_id=str(contact_id),
            total_events=len(events),
            current_window_events=len(current),
            freq=metrics.interactions_per_week,
            health_hint=metrics.avg_sentiment,
        )

        return metrics

    def compute_all_profiles(
        self,
        events_by_contact: Dict[UUID, List[InteractionEvent]],
        now: Optional[datetime] = None,
    ) -> Dict[UUID, BehavioralMetrics]:
        """Batch compute profiles for all contacts."""
        profiles = {}
        for contact_id, events in events_by_contact.items():
            try:
                profiles[contact_id] = self.compute_profile(contact_id, events, now)
            except Exception as e:
                self.log.warning("profile_failed", contact_id=str(contact_id), error=str(e))
        self.log.info("profiles_computed", count=len(profiles))
        return profiles

    # ─────────────────────── Window Metrics ───────────────────────

    def _compute_window_metrics(
        self, events: List[InteractionEvent], window_end: datetime
    ) -> Dict:
        if not events:
            return {
                "interactions_per_week": 0.0,
                "avg_latency": 0.0,
                "avg_sentiment": 0.0,
                "outbound_ratio": 0.5,
                "initiation_ratio": 0.5,
            }

        # Frequency: interactions per week
        if len(events) > 1:
            span_days = max(
                (events[-1].timestamp_utc - events[0].timestamp_utc).total_seconds() / 86400,
                1.0,
            )
            ipw = (len(events) / span_days) * 7
        else:
            ipw = len(events) / (self.window_days / 7)

        # Latency
        latencies = [e.response_latency_hours for e in events if e.response_latency_hours is not None]
        avg_latency = statistics.mean(latencies) if latencies else 0.0

        # Sentiment
        sentiments = [e.sentiment_raw for e in events]
        avg_sentiment = statistics.mean(sentiments) if sentiments else 0.0

        # Reciprocity
        outbound = sum(1 for e in events if e.direction == Direction.OUTBOUND)
        outbound_ratio = outbound / len(events) if events else 0.5

        # Initiation: threads started by user (outbound events with no thread_id)
        thread_starters = [e for e in events if e.thread_id is None]
        if thread_starters:
            user_initiated = sum(1 for e in thread_starters if e.direction == Direction.OUTBOUND)
            initiation_ratio = user_initiated / len(thread_starters)
        else:
            initiation_ratio = outbound_ratio

        return {
            "interactions_per_week": ipw,
            "avg_latency": avg_latency,
            "avg_sentiment": avg_sentiment,
            "outbound_ratio": outbound_ratio,
            "initiation_ratio": initiation_ratio,
        }

    # ─────────────────────── Trend / Slope Computation ───────────────────────

    def _compute_latency_slope(
        self, events: List[InteractionEvent], now: datetime
    ) -> float:
        """
        Linear regression slope of response_latency_hours over time.
        Positive slope = getting slower to respond (bad signal).
        """
        data = [
            (
                (e.timestamp_utc - now).total_seconds() / 86400,  # days ago (negative)
                e.response_latency_hours,
            )
            for e in events
            if e.response_latency_hours is not None
        ]
        return self._linear_slope(data)

    def _compute_sentiment_slope(
        self, events: List[InteractionEvent], now: datetime
    ) -> float:
        """
        Linear regression slope of sentiment over time.
        Negative slope = sentiment declining (bad signal).
        """
        if not events:
            return 0.0
        data = [
            (
                (e.timestamp_utc - now).total_seconds() / 86400,
                e.sentiment_raw,
            )
            for e in events
        ]
        return self._linear_slope(data)

    def _linear_slope(self, data: List[Tuple[float, float]]) -> float:
        """Simple OLS slope via: slope = Cov(x,y) / Var(x)."""
        if len(data) < 2:
            return 0.0
        xs = [d[0] for d in data]
        ys = [d[1] for d in data]
        x_mean = statistics.mean(xs)
        y_mean = statistics.mean(ys)
        numerator = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
        denominator = sum((x - x_mean) ** 2 for x in xs)
        if denominator == 0:
            return 0.0
        return numerator / denominator

    # ─────────────────────── Channel Analysis ───────────────────────

    def _dominant_channel(self, events: List[InteractionEvent]) -> Channel:
        if not events:
            return Channel.EMAIL
        counts: Dict[Channel, int] = defaultdict(int)
        for e in events:
            counts[e.channel] += 1
        return max(counts, key=counts.__getitem__)

    def _channel_diversity(self, events: List[InteractionEvent]) -> float:
        """
        Shannon entropy normalized to [0,1] over channel distribution.
        High score = uses many channels (signals stronger relationship).
        """
        if not events:
            return 0.0
        counts: Dict[Channel, int] = defaultdict(int)
        for e in events:
            counts[e.channel] += 1
        total = len(events)
        import math
        entropy = -sum(
            (c / total) * math.log2(c / total)
            for c in counts.values()
            if c > 0
        )
        max_entropy = math.log2(len(Channel))
        return entropy / max_entropy if max_entropy > 0 else 0.0

    # ─────────────────────── Utility ───────────────────────

    def group_events_by_contact(
        self, events: List[InteractionEvent]
    ) -> Dict[UUID, List[InteractionEvent]]:
        grouped: Dict[UUID, List[InteractionEvent]] = defaultdict(list)
        for e in events:
            grouped[e.contact_id].append(e)
        return dict(grouped)
