"""FinEx Scam Analyser Package (S6-MI02).

Provides:
- Multimodal sensitive data redaction before logging or inference.
- Explainable deterministic financial scam rule evaluation.
- Deterministic offline n-gram intent classification.
- Unified fusion scoring with risk levels and safety recommendations.
- Thread-safe false-positive feedback repository with user isolation.
- Offline held-out evaluation harness with precision, recall, and metrics reporting.
"""

from __future__ import annotations

from ai.fraud.analyser import (
    LIMITATIONS_DISCLAIMER,
    RiskLevel,
    ScamAnalyser,
    ScamAnalysisResult,
    scam_analyser,
)
from ai.fraud.classifier import (
    MODEL_NAME,
    MODEL_VERSION,
    ScamClassifier,
    ScamClassifierResult,
    TopFeature,
)
from ai.fraud.evaluate import (
    ConfusionMatrix,
    EvaluationMetrics,
    EvaluationReport,
    load_dataset,
    run_scam_evaluation,
)
from ai.fraud.feedback import (
    FalsePositiveFeedbackRecord,
    FalsePositiveFeedbackRepository,
    feedback_repository,
)
from ai.fraud.redaction import (
    RedactionResult,
    RedactionType,
    SensitiveDataRedactor,
    redact_sensitive_data,
)
from ai.fraud.rules import (
    RuleEvaluationResult,
    RuleSeverity,
    ScamRuleEngine,
    ScamRuleMatch,
    default_rule_engine,
    evaluate_scam_rules,
)

__all__ = [
    "LIMITATIONS_DISCLAIMER",
    "MODEL_NAME",
    "MODEL_VERSION",
    "ConfusionMatrix",
    "EvaluationMetrics",
    "EvaluationReport",
    "FalsePositiveFeedbackRecord",
    "FalsePositiveFeedbackRepository",
    "RedactionResult",
    "RedactionType",
    "RiskLevel",
    "RuleEvaluationResult",
    "RuleSeverity",
    "ScamAnalyser",
    "ScamAnalysisResult",
    "ScamClassifier",
    "ScamClassifierResult",
    "ScamRuleEngine",
    "ScamRuleMatch",
    "SensitiveDataRedactor",
    "TopFeature",
    "default_rule_engine",
    "evaluate_scam_rules",
    "feedback_repository",
    "load_dataset",
    "redact_sensitive_data",
    "run_scam_evaluation",
    "scam_analyser",
]
