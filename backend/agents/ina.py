"""
Agent 1: Ingestion & Normalization Agent (INA)
Responsibility: Consume raw communication data, normalize into InteractionEvent schema,
perform deduplication, entity resolution, and sentiment pre-tagging.
"""
from __future__ import annotations
import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4
import structlog

from models.schemas import Channel, Direction, InteractionEvent

logger = structlog.get_logger(__name__)

# Simple keyword-based sentiment scorer (replace with distilbert in production)
POSITIVE_KEYWORDS = {
    "great", "excellent", "perfect", "happy", "thanks", "appreciate", "love",
    "wonderful", "fantastic", "excited", "looking forward", "pleased", "glad",
    "impressive", "well done", "agree", "absolutely", "definitely", "sure"
}
NEGATIVE_KEYWORDS = {
    "disappointed", "frustrated", "unfortunately", "concern", "issue", "problem",
    "delay", "missed", "fail", "incorrect", "wrong", "unhappy", "bad", "terrible",
    "unacceptable", "overdue", "unclear", "confused", "doubt", "worried"
}


class IngestionNormalizationAgent:
    """
    INA: Transforms raw source data into normalized InteractionEvent records.
    Handles deduplication via content hashing, entity resolution via alias mapping,
    and lightweight sentiment pre-tagging.
    """

    def __init__(self, user_id: UUID):
        self.user_id = user_id
        self._seen_hashes: set[str] = set()
        self._contact_alias_map: Dict[str, UUID] = {}  # "john s." -> UUID
        self.log = logger.bind(agent="INA", user_id=str(user_id))

    # ─────────────────────── Public Interface ───────────────────────

    async def process_batch(
        self,
        raw_events: List[Dict[str, Any]],
        contact_alias_map: Optional[Dict[str, UUID]] = None,
    ) -> Tuple[List[InteractionEvent], List[Dict]]:
        """
        Process a batch of raw events. Returns (normalized_events, rejected_events).
        """
        if contact_alias_map:
            self._contact_alias_map.update(contact_alias_map)

        normalized: List[InteractionEvent] = []
        rejected: List[Dict] = []

        for raw in raw_events:
            try:
                event = await self._normalize_single(raw)
                if event is None:
                    rejected.append({"raw": raw, "reason": "duplicate"})
                    continue
                normalized.append(event)
            except Exception as e:
                self.log.warning("normalization_failed", error=str(e), raw=raw)
                rejected.append({"raw": raw, "reason": str(e)})

        self.log.info(
            "batch_processed",
            total=len(raw_events),
            normalized=len(normalized),
            rejected=len(rejected),
        )
        return normalized, rejected

    async def process_single(self, raw: Dict[str, Any]) -> Optional[InteractionEvent]:
        return await self._normalize_single(raw)

    # ─────────────────────── Normalization Logic ───────────────────────

    async def _normalize_single(self, raw: Dict[str, Any]) -> Optional[InteractionEvent]:
        # 1. Deduplication
        content_hash = self._compute_hash(raw)
        if content_hash in self._seen_hashes:
            return None
        self._seen_hashes.add(content_hash)

        # 2. Timestamp normalization → UTC
        timestamp_utc = self._parse_timestamp(raw.get("timestamp") or raw.get("date") or raw.get("sent_at"))

        # 3. Channel detection
        channel = self._detect_channel(raw)

        # 4. Direction detection
        direction = self._detect_direction(raw)

        # 5. Entity resolution
        contact_id = self._resolve_contact(raw)

        # 6. Sentiment scoring
        text = self._extract_text(raw)
        sentiment = await self._score_sentiment(text)

        # 7. Response latency (if available)
        latency = raw.get("response_latency_hours")
        if latency is None and raw.get("replied_at") and raw.get("sent_at"):
            try:
                sent = self._parse_timestamp(raw["sent_at"])
                replied = self._parse_timestamp(raw["replied_at"])
                latency = (replied - sent).total_seconds() / 3600
            except Exception:
                latency = None

        return InteractionEvent(
            event_id=uuid4(),
            contact_id=contact_id,
            user_id=self.user_id,
            channel=channel,
            timestamp_utc=timestamp_utc,
            direction=direction,
            sentiment_raw=round(sentiment, 4),
            word_count=len(text.split()) if text else 0,
            response_latency_hours=round(latency, 2) if latency is not None else None,
            thread_id=self._parse_uuid(raw.get("thread_id")),
            has_attachments=bool(raw.get("has_attachments") or raw.get("attachments")),
            subject=raw.get("subject", "")[:200],
            raw_text_preview=text[:200] if text else None,
        )

    # ─────────────────────── Helper Methods ───────────────────────

    def _compute_hash(self, raw: Dict) -> str:
        """Deduplication fingerprint: contact + timestamp + first 100 chars of body."""
        key_parts = [
            str(raw.get("contact_id", "")),
            str(raw.get("timestamp") or raw.get("date") or ""),
            (raw.get("body") or raw.get("text") or raw.get("content") or "")[:100],
        ]
        return hashlib.sha256("|".join(key_parts).encode()).hexdigest()

    def _parse_timestamp(self, value: Any) -> datetime:
        if isinstance(value, datetime):
            return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, tz=timezone.utc)
        if isinstance(value, str):
            # Try fromisoformat (Python 3.11+ handles most things, earlier versions are stricter)
            try:
                # Remove 'Z' and replace with '+00:00' for better compatibility in < 3.11
                clean_val = value.replace('Z', '+00:00')
                dt = datetime.fromisoformat(clean_val)
                return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
            except ValueError:
                pass

            for fmt in [
                "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d",
            ]:
                try:
                    dt = datetime.strptime(value, fmt)
                    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
                except ValueError:
                    continue
        raise ValueError(f"Cannot parse timestamp: {value}")

    def _detect_channel(self, raw: Dict) -> Channel:
        source = (raw.get("source") or raw.get("channel") or "").lower()
        if "email" in source or raw.get("subject") or raw.get("smtp"):
            return Channel.EMAIL
        if "slack" in source or raw.get("slack_channel"):
            return Channel.SLACK
        if "call" in source or raw.get("call_duration"):
            return Channel.CALL
        if "meeting" in source or raw.get("meeting_id") or raw.get("calendar_event_id"):
            return Channel.MEETING
        if "sms" in source or "text" in source:
            return Channel.SMS
        return Channel.EMAIL  # default

    def _detect_direction(self, raw: Dict) -> Direction:
        direction = (raw.get("direction") or "").lower()
        if "inbound" in direction or "received" in direction or "incoming" in direction:
            return Direction.INBOUND
        if "outbound" in direction or "sent" in direction or "outgoing" in direction:
            return Direction.OUTBOUND
        # Heuristic: if 'from' matches a known user email
        from_field = (raw.get("from") or raw.get("sender") or "").lower()
        if raw.get("is_from_user") is True:
            return Direction.OUTBOUND
        if raw.get("is_from_user") is False:
            return Direction.INBOUND
        return Direction.OUTBOUND  # default

    def _resolve_contact(self, raw: Dict) -> UUID:
        """Entity resolution: maps aliases to canonical contact UUIDs."""
        # Explicit contact_id takes priority
        if cid := raw.get("contact_id"):
            return UUID(str(cid)) if not isinstance(cid, UUID) else cid

        # Try email address
        email = (raw.get("from") or raw.get("contact_email") or "").lower().strip()
        if email and email in self._contact_alias_map:
            return self._contact_alias_map[email]

        # Try name variants
        name = (raw.get("contact_name") or raw.get("from_name") or "").lower().strip()
        if name:
            # Check exact
            if name in self._contact_alias_map:
                return self._contact_alias_map[name]
            # Check prefix match (e.g. "john s." matches "john smith")
            for alias, uid in self._contact_alias_map.items():
                if alias.startswith(name[:5]) or name.startswith(alias[:5]):
                    return uid

        # Generate new UUID and register
        new_id = uuid4()
        if email:
            self._contact_alias_map[email] = new_id
        if name:
            self._contact_alias_map[name] = new_id
        self.log.info("new_contact_resolved", name=name, email=email, contact_id=str(new_id))
        return new_id

    def _extract_text(self, raw: Dict) -> str:
        for field in ["body", "text", "content", "transcript", "notes", "message"]:
            if val := raw.get(field):
                # Strip HTML tags
                clean = re.sub(r"<[^>]+>", " ", str(val))
                # Collapse whitespace
                clean = " ".join(clean.split())
                return clean
        return ""

    async def _score_sentiment(self, text: str) -> float:
        """
        SLM-powered sentiment analysis using Gemini Flash.
        Falls back to keyword-based if LLM fails.
        """
        if not text:
            return 0.0

        try:
            from services.llm_factory import llm_provider
            
            prompt = f"Analyze the sentiment of this communication and return ONLY a score between -1.0 (very negative) and 1.0 (very positive). No text, just the number.\n\nTEXT: {text}"
            
            # Use Gemini Flash for speed and cost-efficiency
            result = await llm_provider.generate_completion(
                prompt=prompt,
                system_prompt="You are a sentiment analysis engine. Return only a number.",
                provider="gemini",
                model="gemini-1.5-flash",
                temperature=0.0
            )
            
            return float(result.strip())
        except Exception as e:
            self.log.warning("llm_sentiment_failed", error=str(e))
            # Fallback to keyword-based
            return self._score_sentiment_keyword(text)

    def _score_sentiment_keyword(self, text: str) -> float:
        """Fallback keyword-based sentiment scorer."""
        words = set(text.lower().split())
        pos_hits = len(words & POSITIVE_KEYWORDS)
        neg_hits = len(words & NEGATIVE_KEYWORDS)
        total = pos_hits + neg_hits
        if total == 0:
            return 0.0
        raw_score = (pos_hits - neg_hits) / total
        return round(max(-1.0, min(1.0, raw_score * 0.8)), 4)

    def _parse_uuid(self, value: Any) -> Optional[UUID]:
        if value is None:
            return None
        try:
            return UUID(str(value))
        except (ValueError, AttributeError):
            return None

    def register_alias(self, alias: str, contact_id: UUID) -> None:
        """Register a contact alias for entity resolution."""
        self._contact_alias_map[alias.lower().strip()] = contact_id

    def clear_dedup_cache(self) -> None:
        self._seen_hashes.clear()
