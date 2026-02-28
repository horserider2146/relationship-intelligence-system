"""
Agent 6: Execution Broker Agent (EBA) + User Approval Gateway (UAG)
Responsibility: EBA translates approved proposals into API-ready payloads.
UAG enforces the human-in-the-loop gate via cryptographic approval tokens.
NOTHING dispatches without a valid signed token.
"""
from __future__ import annotations
import hashlib
import hmac
import json
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional, TYPE_CHECKING
if TYPE_CHECKING:
    from agents.fla import FeedbackLearningAgent
from uuid import UUID
import structlog

from models.schemas import (
    ActionProposal, ApprovalRequest, ApprovalResponse, ProposalStatus
)
from core.config import settings

logger = structlog.get_logger(__name__)

REVOCATION_WINDOW_SECONDS = 60


class UserApprovalGateway:
    """
    UAG: Issues and validates approval tokens.
    Token = HMAC-SHA256 of (proposal_id + action_hash + approver_id + timestamp)
    The EBA validates this token before any dispatch.
    """

    def __init__(self, secret_key: str = None):
        self._secret = (secret_key or settings.SECRET_KEY).encode()

    def issue_token(
        self,
        proposal: ActionProposal,
        approver_id: UUID,
        approved_content: str,
    ) -> str:
        """
        Issue a cryptographically signed approval token.
        The token binds a specific content hash — if content changes post-approval,
        the token becomes invalid.
        """
        content_hash = self._hash_content(approved_content)
        timestamp = int(time.time())
        payload = f"{proposal.proposal_id}|{content_hash}|{approver_id}|{timestamp}"
        signature = hmac.new(
            self._secret,
            payload.encode(),
            hashlib.sha256
        ).hexdigest()
        # Token format: base64-friendly pipe-separated string
        token = f"{payload}|{signature}"
        return token

    def validate_token(
        self,
        token: str,
        proposal: ActionProposal,
        content_to_execute: str,
        max_age_seconds: int = 3600,
    ) -> tuple[bool, str]:
        """
        Validate an approval token before dispatch.
        Returns (is_valid, reason).
        """
        try:
            parts = token.split("|")
            if len(parts) != 5:
                return False, "malformed_token"

            proposal_id, content_hash, approver_id, timestamp_str, signature = parts

            # 1. Proposal ID match
            if proposal_id != str(proposal.proposal_id):
                return False, "proposal_id_mismatch"

            # 2. Content integrity check — prevents executing different content than approved
            expected_content_hash = self._hash_content(content_to_execute)
            if content_hash != expected_content_hash:
                return False, "content_tampered"

            # 3. Token age check
            token_age = int(time.time()) - int(timestamp_str)
            if token_age > max_age_seconds:
                return False, "token_expired"

            # 4. Signature verification
            payload = f"{proposal_id}|{content_hash}|{approver_id}|{timestamp_str}"
            expected_sig = hmac.new(
                self._secret, payload.encode(), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(signature, expected_sig):
                return False, "invalid_signature"

            return True, "valid"

        except Exception as e:
            return False, f"validation_error: {str(e)}"

    def _hash_content(self, content: str) -> str:
        return hashlib.sha256(content.encode()).hexdigest()[:16]


class ExecutionBrokerAgent:
    """
    EBA: Translates approved ActionProposals into external API payloads.
    Enforces the approval gate — no dispatch without a valid token.
    Implements a 60-second revocation window after approval.
    """

    def __init__(self, fla: Optional[FeedbackLearningAgent] = None):
        self.uag = UserApprovalGateway()
        self.fla = fla
        self._revocation_registry: Dict[str, float] = {}  # proposal_id → revoke_timestamp
        self._pending_dispatch: Dict[str, Dict] = {}      # proposal_id → {proposal, content, token, dispatch_at}
        self.log = logger.bind(agent="EBA")

    # ─────────────────────── Approval Processing ───────────────────────

    def process_approval(
        self,
        proposal: ActionProposal,
        request: ApprovalRequest,
        approver_id: UUID,
    ) -> ApprovalResponse:
        """
        Process a user approval/rejection/modification decision.
        On approval, stages the dispatch with a revocation window.
        """
        now = datetime.now(timezone.utc)

        if request.action == "reject":
            proposal.status = ProposalStatus.REJECTED
            proposal.rejection_reason = request.rejection_reason
            proposal.status_history.append({
                "status": ProposalStatus.REJECTED.value,
                "timestamp": now.isoformat(),
                "reason": request.rejection_reason,
            })
            self.log.info("proposal_rejected", proposal_id=str(proposal.proposal_id))
            if self.fla:
                self.fla.ingest_feedback(proposal)
            return ApprovalResponse(
                proposal_id=proposal.proposal_id,
                status=ProposalStatus.REJECTED,
                message="Proposal rejected.",
            )

        if request.action == "defer":
            proposal.status = ProposalStatus.PENDING_APPROVAL  # remains pending
            defer_until = request.defer_until or (now + timedelta(days=3))
            proposal.status_history.append({
                "status": "deferred",
                "timestamp": now.isoformat(),
                "defer_until": defer_until.isoformat(),
            })
            self.log.info("proposal_deferred", proposal_id=str(proposal.proposal_id))
            return ApprovalResponse(
                proposal_id=proposal.proposal_id,
                status=ProposalStatus.PENDING_APPROVAL,
                message=f"Proposal deferred until {defer_until.strftime('%Y-%m-%d')}.",
            )

        # Approve or Approve with Modification
        approved_content = (
            request.modified_content
            if request.action == "modify" and request.modified_content
            else proposal.suggested_content_stub
        )

        token = self.uag.issue_token(proposal, approver_id, approved_content)
        new_status = ProposalStatus.MODIFIED if request.action == "modify" else ProposalStatus.APPROVED

        proposal.status = new_status
        proposal.approved_at = now
        proposal.approved_content = approved_content
        proposal.approval_token = token
        proposal.status_history.append({
            "status": new_status.value,
            "timestamp": now.isoformat(),
            "approver_id": str(approver_id),
        })

        # Stage dispatch with revocation window
        dispatch_at = now + timedelta(seconds=REVOCATION_WINDOW_SECONDS)
        self._pending_dispatch[str(proposal.proposal_id)] = {
            "proposal": proposal,
            "content": approved_content,
            "token": token,
            "dispatch_at": dispatch_at,
        }

        self.log.info(
            "proposal_approved",
            proposal_id=str(proposal.proposal_id),
            action=proposal.proposed_action.value,
            dispatch_at=dispatch_at.isoformat(),
        )

        if self.fla:
            self.fla.ingest_feedback(proposal)

        return ApprovalResponse(
            proposal_id=proposal.proposal_id,
            status=new_status,
            approval_token=token,
            message=f"Approved. Will dispatch in {REVOCATION_WINDOW_SECONDS}s unless revoked.",
        )

    def revoke(self, proposal_id: UUID) -> bool:
        """Revoke a staged dispatch within the revocation window."""
        pid = str(proposal_id)
        if pid not in self._pending_dispatch:
            return False

        staged = self._pending_dispatch[pid]
        now = datetime.now(timezone.utc)

        if now < staged["dispatch_at"]:
            del self._pending_dispatch[pid]
            staged["proposal"].status = ProposalStatus.REVOKED
            self._revocation_registry[pid] = time.time()
            self.log.info("dispatch_revoked", proposal_id=pid)
            return True
        else:
            self.log.warning("revocation_window_passed", proposal_id=pid)
            return False

    # ─────────────────────── Dispatch ───────────────────────

    def attempt_dispatch(self, proposal_id: UUID) -> Dict[str, Any]:
        """
        Attempt to dispatch a staged proposal.
        Called after revocation window passes.
        """
        pid = str(proposal_id)
        staged = self._pending_dispatch.get(pid)

        if not staged:
            return {"success": False, "reason": "not_staged"}

        proposal: ActionProposal = staged["proposal"]
        content: str = staged["content"]
        token: str = staged["token"]
        dispatch_at: datetime = staged["dispatch_at"]

        # Check revocation
        if pid in self._revocation_registry:
            return {"success": False, "reason": "revoked"}

        # Check dispatch window hasn't expired
        now = datetime.now(timezone.utc)
        if now < dispatch_at:
            return {"success": False, "reason": "revocation_window_active"}

        # Validate token
        is_valid, reason = self.uag.validate_token(token, proposal, content)
        if not is_valid:
            self.log.error("token_validation_failed", proposal_id=pid, reason=reason)
            proposal.status = ProposalStatus.FAILED
            del self._pending_dispatch[pid]
            return {"success": False, "reason": f"token_invalid: {reason}"}

        # Build execution payload
        payload = self._build_payload(proposal, content)

        # Mark as dispatching
        proposal.status = ProposalStatus.DISPATCHING
        proposal.status_history.append({
            "status": ProposalStatus.DISPATCHING.value,
            "timestamp": now.isoformat(),
        })

        # In production: send payload to external API here
        # e.g., gmail_client.send(payload), slack_client.post(payload), etc.
        # For now, we log the payload and mark as dispatched.
        self.log.info(
            "dispatch_executed",
            proposal_id=pid,
            action=proposal.proposed_action.value,
            payload_keys=list(payload.keys()),
        )

        proposal.status = ProposalStatus.DISPATCHED
        proposal.status_history.append({
            "status": ProposalStatus.DISPATCHED.value,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload_hash": hashlib.sha256(json.dumps(payload, default=str).encode()).hexdigest()[:12],
        })

        del self._pending_dispatch[pid]
        return {"success": True, "payload": payload}

    def _build_payload(self, proposal: ActionProposal, content: str) -> Dict:
        """Build the external API payload for a given action type."""
        base = {
            "proposal_id": str(proposal.proposal_id),
            "contact_id": str(proposal.contact_id),
            "action": proposal.proposed_action.value,
            "content": content,
            "dispatched_at": datetime.now(timezone.utc).isoformat(),
        }

        action = proposal.proposed_action
        from models.schemas import ProposedAction
        if action == ProposedAction.SEND_FOLLOW_UP_EMAIL:
            base.update({"api": "gmail", "method": "messages.send", "body_text": content})
        elif action == ProposedAction.SEND_SLACK_MESSAGE:
            base.update({"api": "slack", "method": "chat.postMessage", "text": content})
        elif action == ProposedAction.SCHEDULE_MEETING:
            base.update({"api": "google_calendar", "method": "events.insert", "description": content})
        elif action == ProposedAction.LOG_CRM_NOTE:
            base.update({"api": "crm_webhook", "method": "POST", "note": content})
        elif action == ProposedAction.SEND_SMS:
            base.update({"api": "twilio", "method": "messages.create", "body": content})

        return base

    # ─────────────────────── Status ───────────────────────

    def get_pending_dispatches(self) -> Dict[str, Dict]:
        now = datetime.now(timezone.utc)
        return {
            pid: {
                "proposal_id": pid,
                "action": d["proposal"].proposed_action.value,
                "dispatch_at": d["dispatch_at"].isoformat(),
                "seconds_remaining": max(0, (d["dispatch_at"] - now).total_seconds()),
            }
            for pid, d in self._pending_dispatch.items()
        }
