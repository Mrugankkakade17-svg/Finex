"""Unit tests for ScamService and False-Positive Feedback Repository (S6-MI02)."""

from __future__ import annotations

import concurrent.futures

import pytest
from ai.fraud.feedback import FalsePositiveFeedbackRepository

from app.schemas.scam import (
    FalsePositiveFeedbackRequest,
    ScamAnalysisRequest,
)
from app.services.scam_service import ScamService


class TestScamService:
    """Test suite for ScamService analysis pipeline and user isolation."""

    @pytest.fixture
    def fresh_service(self) -> ScamService:
        repo = FalsePositiveFeedbackRepository()
        return ScamService(feedback_repo=repo)

    def test_analyze_scam_message_e2e(self, fresh_service: ScamService) -> None:
        raw_msg = (
            "URGENT: Your SBI account ending in 1234 has been suspended. "
            "Call +91 9876543210 and share OTP 492019 to unblock, "
            "or card will be blocked within 24 hours. "
            "Click http://sbi-kyc-update.xyz"
        )
        req = ScamAnalysisRequest(message=raw_msg, channel="SMS")
        res = fresh_service.analyze_message(req, user_id="user_123")

        assert res.is_scam is True
        assert res.risk_level in ("HIGH", "CRITICAL")
        assert res.risk_score >= 0.60
        assert res.analysis_id.startswith("scam_an_")
        assert len(res.reasons) > 0
        assert len(res.recommendations) > 0
        assert "disclaimer" in res.model_dump()

        # Verify sensitive data was redacted before downstream processing
        assert "[REDACTED_OTP_PIN]" in res.redaction.redacted_text
        assert "492019" not in res.redaction.redacted_text
        assert "[REDACTED_PHONE]" in res.redaction.redacted_text
        assert "9876543210" not in res.redaction.redacted_text

    def test_analyze_benign_message_e2e(self, fresh_service: ScamService) -> None:
        raw_msg = (
            "Rs 2,500.00 credited to your a/c XX9900 on 29-Nov-2026. "
            "Available balance is Rs 45,200.00. Thank you for banking with Axis Bank."
        )
        req = ScamAnalysisRequest(message=raw_msg, channel="SMS")
        res = fresh_service.analyze_message(req, user_id="user_456")

        assert res.is_scam is False
        assert res.risk_level == "LOW"
        assert res.risk_score < 0.35
        assert len(res.recommendations) > 0

    def test_false_positive_feedback_submission(self, fresh_service: ScamService) -> None:
        fb_req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_test01",
            feedback_category="LEGITIMATE_TRANSACTION",
            user_comments="This was a genuine utility bill alert from Tata Power",
        )
        fb_res = fresh_service.submit_false_positive(fb_req, user_id="user_alice")

        assert fb_res.feedback_id.startswith("fb_")
        assert fb_res.analysis_id == "scam_an_test01"
        assert fb_res.user_id == "user_alice"
        assert fb_res.feedback_category == "LEGITIMATE_TRANSACTION"
        assert fb_res.status == "SUBMITTED"

    def test_false_positive_feedback_user_isolation(self, fresh_service: ScamService) -> None:
        """Verify strict isolation: User Bob cannot retrieve or see User Alice's feedback."""
        fb_req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_alice01",
            feedback_category="FALSE_ALARM",
            user_comments="Alice private comment",
        )
        alice_rec = fresh_service.submit_false_positive(fb_req, user_id="user_alice")

        # Alice can retrieve her record
        alice_fetch = fresh_service.get_feedback(alice_rec.feedback_id, user_id="user_alice")
        assert alice_fetch is not None
        assert alice_fetch.user_id == "user_alice"

        # Bob attempts to fetch Alice's feedback -> must return None
        bob_fetch = fresh_service.get_feedback(alice_rec.feedback_id, user_id="user_bob")
        assert bob_fetch is None

        # Bob lists feedback -> empty
        bob_list = fresh_service.list_user_feedback("user_bob")
        assert len(bob_list) == 0

        # Alice lists feedback -> contains her record
        alice_list = fresh_service.list_user_feedback("user_alice")
        assert len(alice_list) == 1
        assert alice_list[0].feedback_id == alice_rec.feedback_id

    def test_feedback_validation_requires_ids(self, fresh_service: ScamService) -> None:
        fb_req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_val01",
            feedback_category="OTHER",
        )
        with pytest.raises(ValueError, match="Authenticated user_id is required"):
            fresh_service.submit_false_positive(fb_req, user_id="")

        with pytest.raises(ValueError, match="Authenticated user_id is required"):
            fresh_service.submit_false_positive(fb_req, user_id="   ")

    def test_thread_safe_concurrent_feedback_submissions(self, fresh_service: ScamService) -> None:
        """Verifies concurrent feedback submissions from multiple threads remain consistent."""

        def record_task(idx: int) -> str:
            req = FalsePositiveFeedbackRequest(
                analysis_id=f"scam_an_thread_{idx}",
                feedback_category="FALSE_ALARM",
                user_comments=f"Thread note {idx}",
            )
            res = fresh_service.submit_false_positive(req, user_id=f"user_thread_{idx % 5}")
            return res.feedback_id

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(record_task, i) for i in range(50)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]

        assert len(results) == 50
        assert len(set(results)) == 50  # All feedback IDs are globally unique

        # Verify counts per user partition
        total_partition_sum = sum(
            len(fresh_service.list_user_feedback(f"user_thread_{i}")) for i in range(5)
        )
        assert total_partition_sum == 50


class TestFeedbackCommentRedaction:
    """Regression tests verifying that PII in feedback comments is never stored (S6-MI02)."""

    @pytest.fixture
    def fresh_service(self) -> ScamService:
        repo = FalsePositiveFeedbackRepository()
        return ScamService(feedback_repo=repo)

    def test_feedback_phone_number_redacted_in_stored_record(
        self, fresh_service: ScamService
    ) -> None:
        """Phone number in comments must not appear in the stored feedback record."""
        # Synthetic phone — not a real subscriber number
        raw_comment = "I believe this was legitimate, please check 9812345670"
        req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_phone01",
            feedback_category="LEGITIMATE_TRANSACTION",
            user_comments=raw_comment,
        )
        result = fresh_service.submit_false_positive(req, user_id="user_redact_phone")

        # Phone number must not appear in stored or returned comments
        assert "9812345670" not in (result.user_comments or "")
        # Redaction marker must be present
        assert "[REDACTED_PHONE]" in (result.user_comments or "")

    def test_feedback_phone_number_not_in_retrieved_record(
        self, fresh_service: ScamService
    ) -> None:
        """Phone number must not appear when retrieving stored feedback via get_feedback."""
        raw_comment = "My contact is 9812345670 and this was not a scam"
        req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_phone02",
            feedback_category="FALSE_ALARM",
            user_comments=raw_comment,
        )
        submitted = fresh_service.submit_false_positive(req, user_id="user_redact_get")
        retrieved = fresh_service.get_feedback(submitted.feedback_id, user_id="user_redact_get")

        assert retrieved is not None
        assert "9812345670" not in (retrieved.user_comments or "")
        assert "[REDACTED_PHONE]" in (retrieved.user_comments or "")

    def test_feedback_otp_redacted_in_stored_record(self, fresh_service: ScamService) -> None:
        """OTP code in comments must be redacted before feedback record construction."""
        # Synthetic OTP — not a real credential
        raw_comment = "The OTP: 827364 was sent by my bank for a valid txn"
        req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_otp01",
            feedback_category="LEGITIMATE_TRANSACTION",
            user_comments=raw_comment,
        )
        result = fresh_service.submit_false_positive(req, user_id="user_redact_otp")

        assert "827364" not in (result.user_comments or "")
        assert "[REDACTED_OTP_PIN]" in (result.user_comments or "")

    def test_feedback_otp_not_in_retrieved_record(self, fresh_service: ScamService) -> None:
        """OTP must not appear when retrieving stored feedback."""
        raw_comment = "PIN is 3391 — this was my own transaction"
        req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_otp02",
            feedback_category="FALSE_ALARM",
            user_comments=raw_comment,
        )
        submitted = fresh_service.submit_false_positive(req, user_id="user_otp_get")
        retrieved = fresh_service.get_feedback(submitted.feedback_id, user_id="user_otp_get")

        assert retrieved is not None
        assert "3391" not in (retrieved.user_comments or "")
        assert "[REDACTED_OTP_PIN]" in (retrieved.user_comments or "")

    def test_feedback_none_comments_preserved_as_none(self, fresh_service: ScamService) -> None:
        """Submitting feedback with no comments must result in None user_comments."""
        req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_none01",
            feedback_category="OTHER",
            user_comments=None,
        )
        result = fresh_service.submit_false_positive(req, user_id="user_none_comment")

        assert result.user_comments is None

    def test_feedback_clean_text_comment_preserved_intact(self, fresh_service: ScamService) -> None:
        """Non-sensitive comments must be stored without alteration."""
        raw_comment = "This was a legitimate grocery store payment"
        req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_clean01",
            feedback_category="LEGITIMATE_TRANSACTION",
            user_comments=raw_comment,
        )
        result = fresh_service.submit_false_positive(req, user_id="user_clean")

        # No redaction markers for clean text; comment preserved as-is
        assert result.user_comments == raw_comment

    def test_feedback_user_isolation_preserved_after_redaction_fix(
        self, fresh_service: ScamService
    ) -> None:
        """User isolation must remain intact after the redaction change."""
        # Alice submits with PII in comments
        alice_req = FalsePositiveFeedbackRequest(
            analysis_id="scam_an_iso_alice",
            feedback_category="FALSE_ALARM",
            user_comments="Call me at 9876012345",
        )
        alice_rec = fresh_service.submit_false_positive(alice_req, user_id="user_iso_alice")

        # Bob cannot access Alice's record
        bob_fetch = fresh_service.get_feedback(alice_rec.feedback_id, user_id="user_iso_bob")
        assert bob_fetch is None

        # Alice's record has redacted phone
        alice_fetch = fresh_service.get_feedback(alice_rec.feedback_id, user_id="user_iso_alice")
        assert alice_fetch is not None
        assert "9876012345" not in (alice_fetch.user_comments or "")
        assert "[REDACTED_PHONE]" in (alice_fetch.user_comments or "")
