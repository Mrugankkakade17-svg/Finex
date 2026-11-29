"""Thread-safe in-memory repository for False-Positive feedback on scam analyses.

Enforces strict user isolation: users can only view or record their own feedback records.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ai.fraud.redaction import redact_sensitive_data


@dataclass
class FalsePositiveFeedbackRecord:
    feedback_id: str
    analysis_id: str
    user_id: str
    feedback_category: str
    user_comments: str | None
    created_at: str
    status: str = "SUBMITTED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "feedback_id": self.feedback_id,
            "analysis_id": self.analysis_id,
            "user_id": self.user_id,
            "feedback_category": self.feedback_category,
            "user_comments": self.user_comments,
            "created_at": self.created_at,
            "status": self.status,
        }


class FalsePositiveFeedbackRepository:
    """Thread-safe store for false-positive feedback submissions with user-level isolation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, FalsePositiveFeedbackRecord] = {}

    def submit_feedback(
        self,
        analysis_id: str,
        user_id: str,
        feedback_category: str,
        user_comments: str | None = None,
    ) -> FalsePositiveFeedbackRecord:
        """Records a new false-positive feedback item."""
        if not user_id or not user_id.strip():
            raise ValueError("user_id is required to submit false-positive feedback")
        if not analysis_id or not analysis_id.strip():
            raise ValueError("analysis_id is required to submit false-positive feedback")

        feedback_id = f"fb_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now(timezone.utc).isoformat()

        # Redact PII/secrets from free-text comments before storage.
        # Original unredacted comments are never persisted.
        safe_comments = (
            redact_sensitive_data(user_comments).redacted_text if user_comments else None
        )

        record = FalsePositiveFeedbackRecord(
            feedback_id=feedback_id,
            analysis_id=analysis_id.strip(),
            user_id=user_id.strip(),
            feedback_category=feedback_category.strip(),
            user_comments=safe_comments,
            created_at=created_at,
            status="SUBMITTED",
        )

        with self._lock:
            self._records[feedback_id] = record

        return record

    def get_feedback(
        self,
        feedback_id: str,
        user_id: str,
    ) -> FalsePositiveFeedbackRecord | None:
        """Retrieves a feedback record ensuring user isolation.

        Returns None if record does not exist or if it belongs to a different user.
        """
        with self._lock:
            record = self._records.get(feedback_id)
            if record is None:
                return None
            if record.user_id != user_id:
                # Enforce user isolation: do not leak existence to unauthorized users
                return None
            return record

    def list_feedback_for_user(self, user_id: str) -> list[FalsePositiveFeedbackRecord]:
        """Lists all feedback records for a specific user ordered by creation time desc."""
        with self._lock:
            user_records = [r for r in self._records.values() if r.user_id == user_id]
            user_records.sort(key=lambda r: r.created_at, reverse=True)
            return user_records

    def count_for_user(self, user_id: str) -> int:
        """Returns the total number of feedback records for a user."""
        with self._lock:
            return sum(1 for r in self._records.values() if r.user_id == user_id)

    def clear(self) -> None:
        """Clears all records (used for test isolation)."""
        with self._lock:
            self._records.clear()


# Default singleton instance
feedback_repository = FalsePositiveFeedbackRepository()
