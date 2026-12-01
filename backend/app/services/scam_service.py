"""Scam Analyser domain service for FinEx (S6-MI02).

Coordinates:
- Input communication sanitization (PII/secrets redaction).
- Deterministic fraud rule evaluation and calibrated ML classification.
- False-positive feedback submission and retrieval with strict user isolation.
- Offline held-out dataset evaluation reporting.
"""

from __future__ import annotations

from pathlib import Path

from ai.fraud.analyser import ScamAnalyser, scam_analyser
from ai.fraud.evaluate import run_scam_evaluation
from ai.fraud.feedback import FalsePositiveFeedbackRepository, feedback_repository

from app.schemas.scam import (
    ConfusionMatrixSchema,
    FalsePositiveFeedbackRequest,
    FalsePositiveFeedbackResponse,
    RedactionSummarySchema,
    RuleEvaluationSummarySchema,
    ScamAnalysisRequest,
    ScamAnalysisResponse,
    ScamClassifierResultSchema,
    ScamEvaluationMetricsSchema,
    ScamEvaluationReportResponse,
    ScamRuleMatchSchema,
    TopFeatureSchema,
)


class ScamService:
    """Core domain service for fraud & scam analysis, feedback, and evaluation."""

    def __init__(
        self,
        analyser: ScamAnalyser | None = None,
        feedback_repo: FalsePositiveFeedbackRepository | None = None,
    ) -> None:
        self.analyser = analyser or scam_analyser
        self.feedback_repo = feedback_repo or feedback_repository

    def analyze_message(
        self,
        request: ScamAnalysisRequest,
        user_id: str | None = None,
    ) -> ScamAnalysisResponse:
        """Executes full scam analysis on input message.

        All sensitive tokens (card numbers, passwords, OTPs, Aadhaar, PAN)
        are redacted before analysis and logging. Original input is never logged.
        """
        raw_result = self.analyser.analyze(request.message)

        # Convert to Pydantic response models
        redaction_schema = RedactionSummarySchema(
            redacted_text=raw_result.redaction.redacted_text,
            redacted_items_count=raw_result.redaction.redacted_items_count,
            redacted_categories=[c.value for c in raw_result.redaction.redacted_categories],
        )

        rule_matches_schema = [
            ScamRuleMatchSchema(
                rule_id=m.rule_id,
                rule_name=m.rule_name,
                category=m.category,
                severity=m.severity.value,
                weight=m.weight,
                description=m.description,
                matched_patterns=list(m.matched_patterns),
            )
            for m in raw_result.rule_evaluation.triggered_rules
        ]

        rule_summary_schema = RuleEvaluationSummarySchema(
            triggered_rules=rule_matches_schema,
            rule_count=raw_result.rule_evaluation.rule_count,
            max_severity=(
                raw_result.rule_evaluation.max_severity.value
                if raw_result.rule_evaluation.max_severity
                else None
            ),
            cumulative_weight=raw_result.rule_evaluation.cumulative_weight,
            contains_critical=raw_result.rule_evaluation.contains_critical,
        )

        top_features_schema = [
            TopFeatureSchema(
                feature=f["feature"],
                weight=f["weight"],
                contribution=f["contribution"],
            )
            for f in raw_result.classifier_result.top_features
        ]

        classifier_schema = ScamClassifierResultSchema(
            is_scam=raw_result.classifier_result.is_scam,
            scam_probability=raw_result.classifier_result.scam_probability,
            confidence=raw_result.classifier_result.confidence,
            model_name=raw_result.classifier_result.model_name,
            model_version=raw_result.classifier_result.model_version,
            top_features=top_features_schema,
            status=raw_result.classifier_result.status,
        )

        return ScamAnalysisResponse(
            analysis_id=raw_result.analysis_id,
            is_scam=raw_result.is_scam,
            risk_level=raw_result.risk_level.value,
            risk_score=raw_result.risk_score,
            confidence=raw_result.confidence,
            redaction=redaction_schema,
            rule_evaluation=rule_summary_schema,
            classifier_result=classifier_schema,
            reasons=raw_result.reasons,
            recommendations=raw_result.recommendations,
            disclaimer=raw_result.disclaimer,
            analyzed_at=raw_result.analyzed_at,
        )

    def submit_false_positive(
        self,
        request: FalsePositiveFeedbackRequest,
        user_id: str,
    ) -> FalsePositiveFeedbackResponse:
        """Submits false-positive feedback on an analysis.

        Enforces that feedback is associated with the authenticated user.
        """
        if not user_id or not user_id.strip():
            raise ValueError("Authenticated user_id is required to record feedback")

        record = self.feedback_repo.submit_feedback(
            analysis_id=request.analysis_id,
            user_id=user_id.strip(),
            feedback_category=request.feedback_category,
            user_comments=request.user_comments,
        )

        return FalsePositiveFeedbackResponse(
            feedback_id=record.feedback_id,
            analysis_id=record.analysis_id,
            user_id=record.user_id,
            feedback_category=record.feedback_category,
            user_comments=record.user_comments,
            created_at=record.created_at,
            status=record.status,
        )

    def get_feedback(
        self,
        feedback_id: str,
        user_id: str,
    ) -> FalsePositiveFeedbackResponse | None:
        """Retrieves a false-positive record with strict user isolation.

        Returns None if record does not exist or if it belongs to another user.
        """
        record = self.feedback_repo.get_feedback(feedback_id=feedback_id, user_id=user_id)
        if record is None:
            return None

        return FalsePositiveFeedbackResponse(
            feedback_id=record.feedback_id,
            analysis_id=record.analysis_id,
            user_id=record.user_id,
            feedback_category=record.feedback_category,
            user_comments=record.user_comments,
            created_at=record.created_at,
            status=record.status,
        )

    def list_user_feedback(self, user_id: str) -> list[FalsePositiveFeedbackResponse]:
        """Lists all false-positive feedback submitted by the given user."""
        records = self.feedback_repo.list_feedback_for_user(user_id=user_id)
        return [
            FalsePositiveFeedbackResponse(
                feedback_id=r.feedback_id,
                analysis_id=r.analysis_id,
                user_id=r.user_id,
                feedback_category=r.feedback_category,
                user_comments=r.user_comments,
                created_at=r.created_at,
                status=r.status,
            )
            for r in records
        ]

    def run_held_out_evaluation(
        self,
        dataset_path: Path | str | None = None,
    ) -> ScamEvaluationReportResponse:
        """Executes offline held-out evaluation and returns structured report."""
        rep = run_scam_evaluation(dataset_path=dataset_path, analyser=self.analyser)

        cm_schema = ConfusionMatrixSchema(
            true_positives=rep.confusion_matrix.true_positives,
            false_positives=rep.confusion_matrix.false_positives,
            true_negatives=rep.confusion_matrix.true_negatives,
            false_negatives=rep.confusion_matrix.false_negatives,
        )

        metrics_schema = ScamEvaluationMetricsSchema(
            precision=rep.metrics.precision,
            recall=rep.metrics.recall,
            f1_score=rep.metrics.f1_score,
            accuracy=rep.metrics.accuracy,
            false_positive_rate=rep.metrics.false_positive_rate,
            false_negative_rate=rep.metrics.false_negative_rate,
        )

        return ScamEvaluationReportResponse(
            total_samples=rep.total_samples,
            scam_support=rep.scam_support,
            benign_support=rep.benign_support,
            confusion_matrix=cm_schema,
            metrics=metrics_schema,
            evaluated_at=rep.evaluated_at,
            limitations=rep.limitations,
            failures=rep.failures,
        )


# Global singleton service instance
scam_service = ScamService()
