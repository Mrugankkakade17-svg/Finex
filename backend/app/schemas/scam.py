"""Pydantic schemas for FinEx Scam Analyser (S6-MI02).

Covers:
- Scam analysis requests and structured responses.
- Redaction and rule evaluation summaries.
- Calibrated classifier outputs.
- False-positive feedback submission and listing.
- Held-out evaluation reporting.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator


class ScamAnalysisRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="Raw communication message to analyze for fraud/scam indicators",
    )
    channel: str | None = Field(
        default="SMS",
        description="Delivery channel, e.g., SMS, EMAIL, WHATSAPP, CHAT",
    )


class RedactionSummarySchema(BaseModel):
    redacted_text: str
    redacted_items_count: int
    redacted_categories: list[str]


class ScamRuleMatchSchema(BaseModel):
    rule_id: str
    rule_name: str
    category: str
    severity: str
    weight: float
    description: str
    matched_patterns: list[str]


class RuleEvaluationSummarySchema(BaseModel):
    triggered_rules: list[ScamRuleMatchSchema]
    rule_count: int
    max_severity: str | None = None
    cumulative_weight: float
    contains_critical: bool


class TopFeatureSchema(BaseModel):
    feature: str
    weight: float
    contribution: float


class ScamClassifierResultSchema(BaseModel):
    is_scam: bool
    scam_probability: float
    confidence: float
    model_name: str
    model_version: str
    top_features: list[TopFeatureSchema] = Field(default_factory=list)
    status: str = "ACTIVE"


class ScamAnalysisResponse(BaseModel):
    analysis_id: str
    is_scam: bool
    risk_level: str
    risk_score: float
    confidence: float
    redaction: RedactionSummarySchema
    rule_evaluation: RuleEvaluationSummarySchema
    classifier_result: ScamClassifierResultSchema
    reasons: list[str]
    recommendations: list[str]
    disclaimer: str
    analyzed_at: str


class FalsePositiveFeedbackRequest(BaseModel):
    analysis_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="The analysis_id of the flagged scam analysis",
    )
    feedback_category: str = Field(
        ...,
        min_length=2,
        max_length=40,
        description="Reason category, e.g. FALSE_ALARM, BENIGN_COMMUNICATION",
    )
    user_comments: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional explanatory notes provided by the user",
    )

    @field_validator("feedback_category")
    @classmethod
    def validate_feedback_category(cls, value: str) -> str:
        allowed = {
            "FALSE_ALARM",
            "BENIGN_COMMUNICATION",
            "LEGITIMATE_TRANSACTION",
            "OTHER",
        }
        if value not in allowed:
            raise ValueError("Unsupported feedback category.")
        return value


class FalsePositiveFeedbackResponse(BaseModel):
    feedback_id: str
    analysis_id: str
    user_id: str
    feedback_category: str
    user_comments: str | None = None
    created_at: str
    status: str = "SUBMITTED"


class ConfusionMatrixSchema(BaseModel):
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int


class ScamEvaluationMetricsSchema(BaseModel):
    precision: float
    recall: float
    f1_score: float
    accuracy: float
    false_positive_rate: float
    false_negative_rate: float


class ScamEvaluationReportResponse(BaseModel):
    total_samples: int
    scam_support: int
    benign_support: int
    confusion_matrix: ConfusionMatrixSchema
    metrics: ScamEvaluationMetricsSchema
    evaluated_at: str
    limitations: list[str]
    failures: list[dict[str, Any]] = Field(default_factory=list)

