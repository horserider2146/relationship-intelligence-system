"""
Agent 8: Feedback Learning Agent (FLA)
Responsibility: Ingest approval/rejection signals and user modifications.
Computes "Learned Preferences" to feed back into the IRA system prompt.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import UUID
import structlog

from models.schemas import ActionProposal, ProposalStatus

logger = structlog.get_logger(__name__)

class FeedbackLearningAgent:
    """
    FLA: Closes the loop.
    Monitors which proposals the user likes vs. dislikes.
    """

    def __init__(self):
        self._feedback_log: List[Dict] = []
        self._rejection_patterns: Dict[str, int] = {}  # "action_type:reason" -> count
        self.log = logger.bind(agent="FLA")

    def ingest_feedback(self, proposal: ActionProposal):
        """Record the outcome of a proposal."""
        entry = {
            "proposal_id": str(proposal.proposal_id),
            "action": proposal.proposed_action.value,
            "status": proposal.status.value,
            "rejection_reason": proposal.rejection_reason,
            "was_modified": proposal.status == ProposalStatus.MODIFIED,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        self._feedback_log.append(entry)

        if proposal.status == ProposalStatus.REJECTED:
            key = f"{proposal.proposed_action.value}:{proposal.rejection_reason or 'unspecified'}"
            self._rejection_patterns[key] = self._rejection_patterns.get(key, 0) + 1

        self.log.info("feedback_ingested", 
                      proposal_id=entry["proposal_id"], 
                      action=entry["action"], 
                      status=entry["status"])

    def get_learned_instructions(self) -> List[str]:
        """Returns a list of behavioral modifiers based on historical feedback."""
        instructions = []
        
        # Identify frequently rejected actions
        for key, count in self._rejection_patterns.items():
            if count >= 2:
                action, reason = key.split(":", 1)
                instructions.append(f"User frequently rejects '{action}' because: {reason}. Avoid this unless critical.")

        # Identify modification trends
        mod_count = sum(1 for e in self._feedback_log if e["was_modified"])
        if mod_count >= 3:
            instructions.append("User often modifies your suggested content. Keep it shorter and more direct.")

        return instructions

    def get_feedback_summary(self) -> str:
        """Returns a string representation of learned behaviors for the IRA system prompt."""
        instructions = self.get_learned_instructions()
        if not instructions:
            return "No specific feedback patterns detected yet. Follow standard protocols."
        
        return "LEARNED USER PREFERENCES:\n- " + "\n- ".join(instructions)
