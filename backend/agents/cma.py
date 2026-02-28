"""
Agent 7: Context Memory Agent (CMA)
Responsibility: Pure state management for relationship metadata and notes.
Stores qualitative context that LLMs use to ground their reasoning.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import UUID, uuid4
import structlog

from models.schemas import ContactMetadata, RelationshipNote

logger = structlog.get_logger(__name__)

class ContextMemoryAgent:
    """
    CMA: Manages the "Memory" of the relationship.
    Static metadata (deal stage, preferences) + Sequential notes.
    """

    def __init__(self):
        self._metadata: Dict[UUID, ContactMetadata] = {}
        self._notes: Dict[UUID, List[RelationshipNote]] = {}
        self.log = logger.bind(agent="CMA")

    # ─────────────────────── Metadata Management ───────────────────────

    def get_metadata(self, contact_id: UUID) -> ContactMetadata:
        """Get or initialize metadata for a contact."""
        if contact_id not in self._metadata:
            self._metadata[contact_id] = ContactMetadata(
                contact_id=contact_id,
                updated_at=datetime.now(timezone.utc)
            )
        return self._metadata[contact_id]

    def update_metadata(self, contact_id: UUID, updates: Dict) -> ContactMetadata:
        """Update specific fields in contact metadata."""
        meta = self.get_metadata(contact_id)
        
        # Prevent contact_id from being changed
        updates.pop("contact_id", None)
        
        for key, value in updates.items():
            if hasattr(meta, key):
                setattr(meta, key, value)
            elif key == "preferences":
                meta.preferences.update(value)
            elif key == "custom_fields":
                meta.custom_fields.update(value)

        meta.updated_at = datetime.now(timezone.utc)
        self.log.info("metadata_updated", contact_id=str(contact_id), fields=list(updates.keys()))
        return meta

    # ─────────────────────── Note Management ───────────────────────

    def add_note(self, contact_id: UUID, user_id: UUID, content: str, is_milestone: bool = False) -> RelationshipNote:
        """Record a manual note or milestone about a relationship."""
        note = RelationshipNote(
            contact_id=contact_id,
            user_id=user_id,
            content=content,
            is_milestone=is_milestone
        )
        self._notes.setdefault(contact_id, []).append(note)
        self.log.info("note_added", contact_id=str(contact_id), note_id=str(note.note_id), is_milestone=is_milestone)
        return note

    def get_notes(self, contact_id: UUID) -> List[RelationshipNote]:
        """Fetch all notes for a contact, sorted by creation date."""
        notes = self._notes.get(contact_id, [])
        return sorted(notes, key=lambda x: x.created_at)

    def get_summary_context(self, contact_id: UUID) -> Dict:
        """Returns a condensed context dictionary for LLM consumption."""
        meta = self.get_metadata(contact_id)
        notes = self.get_notes(contact_id)
        
        # Only send last 3 notes + any milestones
        recent_notes = notes[-3:]
        milestones = [n for n in notes if n.is_milestone and n not in recent_notes]
        
        return {
            "deal_stage": meta.deal_stage,
            "last_meeting_outcome": meta.last_meeting_outcome,
            "preferences": meta.preferences,
            "recent_context_notes": [n.content for n in recent_notes],
            "relationship_milestones": [n.content for n in milestones]
        }
