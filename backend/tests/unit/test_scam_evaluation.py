"""Unit tests for Held-Out Scam Analyser Evaluation Harness (S6-MI02)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from ai.fraud.evaluate import (
    DEFAULT_DATASET_PATH,
    EvaluationReport,
    load_dataset,
    run_scam_evaluation,
)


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
