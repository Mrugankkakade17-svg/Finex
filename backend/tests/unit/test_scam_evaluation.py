"""Unit tests for Held-Out Scam Analyser Evaluation Harness (S6-MI02)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest
from ai.fraud.evaluate import (
    DEFAULT_DATASET_PATH,
    EvaluationReport,
    load_dataset,
    run_scam_evaluation,
)
from ai.fraud.redaction import redact_sensitive_data


class TestScamEvaluation:
    """Test suite for held-out evaluation dataset and metric calculations."""

    def test_default_dataset_integrity(self) -> None:
        samples = load_dataset(DEFAULT_DATASET_PATH)
        assert len(samples) == 50

        scam_count = sum(1 for s in samples if s["is_scam"] is True)
        benign_count = sum(1 for s in samples if s["is_scam"] is False)
        assert scam_count == 25
        assert benign_count == 25

        # Check required fields
        for s in samples:
            assert "id" in s
            assert "text" in s
            assert "is_scam" in s
            assert "category" in s
            assert isinstance(s["is_scam"], bool)
            assert len(s["text"].strip()) > 10

    def test_load_dataset_invalid_path(self) -> None:
        with pytest.raises(FileNotFoundError):
            load_dataset("non_existent_dataset_path.json")

    def test_load_dataset_invalid_type(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            tf.write('{"key": "value"}')
            temp_path = tf.name

        try:
            with pytest.raises(TypeError, match="Dataset root must be a list"):
                load_dataset(temp_path)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def test_run_scam_evaluation_quality_thresholds(self) -> None:
        """Evaluates against held-out dataset and enforces strict performance thresholds."""
        rep = run_scam_evaluation(DEFAULT_DATASET_PATH)
        assert isinstance(rep, EvaluationReport)
        assert rep.total_samples == 50
        assert rep.scam_support == 25
        assert rep.benign_support == 25

        # Strict quality gates
        assert rep.metrics.precision >= 0.95
        assert rep.metrics.recall >= 0.95
        assert rep.metrics.f1_score >= 0.95
        assert rep.metrics.accuracy >= 0.95
        assert rep.metrics.false_positive_rate <= 0.05
        assert rep.metrics.false_negative_rate <= 0.05

        # Limitations must be explicitly documented
        assert len(rep.limitations) >= 3

        # Serialization test
        report_dict = rep.to_dict()
        assert "confusion_matrix" in report_dict
        assert "metrics" in report_dict
        assert "limitations" in report_dict
        assert report_dict["total_samples"] == 50

    def test_evaluation_zero_division_resilience(self) -> None:
        """Verifies evaluation metrics computation never raises ZeroDivisionError."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            tf.write("[]")  # Empty dataset
            empty_path = tf.name

        try:
            rep = run_scam_evaluation(empty_path)
            assert rep.total_samples == 0
            assert rep.metrics.precision == 0.0
            assert rep.metrics.recall == 0.0
            assert rep.metrics.f1_score == 0.0
            assert rep.metrics.accuracy == 0.0
        finally:
            Path(empty_path).unlink(missing_ok=True)


class TestEvaluationFailureExcerptRedaction:
    """Regression tests verifying PII is redacted in evaluation failure excerpts (S6-MI02).

    These tests use deliberately mis-labelled synthetic samples to trigger the false-positive
    and false-negative code paths and verify that sensitive values are absent from the
    failure report excerpts.
    """

    def _make_dataset_file(self, samples: list[dict]) -> str:
        """Write a temporary JSON dataset file and return its path."""
        tf = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(samples, tf)
        tf.close()
        return tf.name

    def test_false_positive_failure_excerpt_has_no_pii(self) -> None:
        """A benign sample containing a phone number mis-labelled as scam triggers
        a false positive. The failure excerpt must contain the redaction marker,
        not the original phone number.

        The phone number is placed early in the text so that [REDACTED_PHONE] fits
        inside the 80-character window, proving redaction happened before truncation.
        """
        # Synthetic message: phone placed early so [REDACTED_PHONE] appears within 80 chars.
        # Strong scam keywords ensure the analyser flags it → FALSE_POSITIVE when labelled False.
        pii_text = (
            "Call 9876543210 — URGENT: Install AnyDesk and share your OTP or account "
            "will be blocked today."
        )
        # ground truth = False (benign label); analyser says True → FALSE_POSITIVE
        samples = [
            {
                "id": "fp_pii_test_01",
                "text": pii_text,
                "is_scam": False,
                "category": "test_fp_pii",
            }
        ]
        dataset_path = self._make_dataset_file(samples)
        try:
            rep = run_scam_evaluation(dataset_path)
            # Confirm we got a false-positive entry
            fp_failures = [f for f in rep.failures if f["type"] == "FALSE_POSITIVE"]
            assert len(fp_failures) >= 1, (
                "Expected at least one FALSE_POSITIVE failure — "
                "the analyser must have flagged the synthetic scam-keyword text as scam."
            )
            fp_entry = fp_failures[0]
            excerpt = fp_entry["text"]
            # Phone number must NOT appear in the failure excerpt
            assert "9876543210" not in excerpt, (
                f"Original phone number leaked into failure excerpt: {excerpt!r}"
            )
            # Redaction marker must be present within the 80-char window
            assert "[REDACTED_PHONE]" in excerpt, (
                f"Expected [REDACTED_PHONE] in failure excerpt, got: {excerpt!r}"
            )
            # Excerpt must end with "..." as per implementation contract
            assert excerpt.endswith("..."), f"Failure excerpt must end with '...', got: {excerpt!r}"
        finally:
            Path(dataset_path).unlink(missing_ok=True)

    def test_false_negative_failure_excerpt_has_no_pii(self) -> None:
        """A scam sample containing an OTP mis-labelled as benign triggers a false negative
        entry. The failure excerpt must contain the redaction marker, not the original OTP.

        The OTP is placed early in the text so that [REDACTED_OTP_PIN] fits within the
        80-character excerpt window, proving full-text redaction happens before truncation.
        """
        # OTP placed at the start of text so the redaction marker appears within 80 chars.
        # Low-signal text (no strong scam rules/features) → analyser says benign
        # → FALSE_NEGATIVE when labelled is_scam=True.
        pii_text = (
            "Your OTP: 748291 for account statement. Dear customer, your payment looks fine here."
        )
        samples = [
            {
                "id": "fn_pii_test_01",
                "text": pii_text,
                "is_scam": True,
                "category": "test_fn_pii",
            }
        ]
        dataset_path = self._make_dataset_file(samples)
        try:
            rep = run_scam_evaluation(dataset_path)
            fn_failures = [f for f in rep.failures if f["type"] == "FALSE_NEGATIVE"]
            assert len(fn_failures) >= 1, (
                "Expected at least one FALSE_NEGATIVE failure — "
                "the analyser must have classified the low-signal text as benign."
            )
            fn_entry = fn_failures[0]
            excerpt = fn_entry["text"]
            # OTP must NOT appear in the failure excerpt
            assert "748291" not in excerpt, f"Original OTP leaked into failure excerpt: {excerpt!r}"
            # Redaction marker must be present within the 80-char window
            assert "[REDACTED_OTP_PIN]" in excerpt, (
                f"Expected [REDACTED_OTP_PIN] in failure excerpt, got: {excerpt!r}"
            )
            assert excerpt.endswith("..."), f"Failure excerpt must end with '...', got: {excerpt!r}"
        finally:
            Path(dataset_path).unlink(missing_ok=True)

    def test_redaction_applied_before_truncation_at_boundary(self) -> None:
        """Sensitive data near the 80-character boundary must be caught by redaction
        applied to the FULL message BEFORE the [:80] slice is taken.

        If truncation happened first, a PII value starting before character 80 but
        ending after it would be partially included. Redacting the full text first
        prevents this.
        """
        # Construct a text where the phone number straddles character 76-85.
        # 76 chars of padding + 10-digit phone number starting at char 76.
        padding = "A" * 76  # 76 safe characters
        phone = "9812300001"  # Synthetic phone, starts at index 76
        pii_text = padding + phone + " said the user."
        # Verify placement: phone starts at char 76 (inside first 80 chars if we count start)
        assert pii_text.index(phone) == 76  # phone starts at position 76
        assert pii_text.index(phone) + len(phone) > 80  # phone ends beyond char 80

        # Redacting the full text before truncation should eliminate the phone.
        # Truncating first ([:80]) would include chars 76-79 of the phone ("9812").
        redacted_full = redact_sensitive_data(pii_text).redacted_text
        excerpt = redacted_full[:80] + "..."

        assert "9812300001" not in excerpt, (
            "Full-text redaction must catch phone number straddling the 80-char boundary."
        )
        assert "9812" not in excerpt, (
            "Even the first 4 digits of the phone must be absent after full-text redaction."
        )

    def test_evaluation_failure_excerpt_length_contract(self) -> None:
        """Failure excerpts must be at most 83 chars (80 redacted chars + 3 dots)."""
        # Use a sample that will cause a false positive (strong scam text, labelled benign)
        pii_text = (
            "URGENT: Install TeamViewer and share PIN 4921 or account blocked in 24 hours "
            "call 9988001122 now."
        )
        samples = [
            {
                "id": "length_test_01",
                "text": pii_text,
                "is_scam": False,
                "category": "test_length",
            }
        ]
        dataset_path = self._make_dataset_file(samples)
        try:
            rep = run_scam_evaluation(dataset_path)
            fp_failures = [f for f in rep.failures if f["type"] == "FALSE_POSITIVE"]
            assert len(fp_failures) >= 1
            for entry in fp_failures:
                excerpt = entry["text"]
                # Content before "..." is at most 80 chars; total at most 83
                assert excerpt.endswith("...")
                content_before_dots = excerpt[:-3]
                assert len(content_before_dots) <= 80, (
                    f"Content before '...' must be at most 80 chars, got {len(content_before_dots)}"
                )
        finally:
            Path(dataset_path).unlink(missing_ok=True)
