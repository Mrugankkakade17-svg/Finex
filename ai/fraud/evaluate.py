"""Held-out evaluation harness for FinEx Scam Analyser (S6-MI02).

Computes Precision, Recall, F1, Accuracy, and Confusion Matrix
on the held-out dataset without any network calls or external dependencies.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai.fraud.analyser import ScamAnalyser, scam_analyser  # noqa: E402
from ai.fraud.redaction import redact_sensitive_data  # noqa: E402

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "eval_dataset.json"

EVAL_LIMITATIONS = [
    (
        "Evaluated on held-out text corpus of 50 curated high-risk Indian financial scams "
        "and benign notifications."
    ),
    (
        "Detection relies on linguistic cues, behavioral patterns, and canonical financial "
        "threat vectors."
    ),
    (
        "Zero-day homoglyph domain attacks, encrypted multi-stage drops, or image-embedded text "
        "(OCR) are outside scope."
    ),
    "Performance on out-of-domain informal slang may exhibit variance.",
]


@dataclass
class ConfusionMatrix:
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int

    def to_dict(self) -> dict[str, int]:
        return {
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "true_negatives": self.true_negatives,
            "false_negatives": self.false_negatives,
        }


@dataclass
class EvaluationMetrics:
    precision: float
    recall: float
    f1_score: float
    accuracy: float
    false_positive_rate: float
    false_negative_rate: float

    def to_dict(self) -> dict[str, float]:
        return {
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1_score": round(self.f1_score, 4),
            "accuracy": round(self.accuracy, 4),
            "false_positive_rate": round(self.false_positive_rate, 4),
            "false_negative_rate": round(self.false_negative_rate, 4),
        }


@dataclass
class EvaluationReport:
    total_samples: int
    scam_support: int
    benign_support: int
    confusion_matrix: ConfusionMatrix
    metrics: EvaluationMetrics
    evaluated_at: str
    limitations: list[str] = field(default_factory=lambda: list(EVAL_LIMITATIONS))
    failures: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_samples": self.total_samples,
            "scam_support": self.scam_support,
            "benign_support": self.benign_support,
            "confusion_matrix": self.confusion_matrix.to_dict(),
            "metrics": self.metrics.to_dict(),
            "evaluated_at": self.evaluated_at,
            "limitations": self.limitations,
            "failures": self.failures,
        }


def load_dataset(dataset_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Loads JSON evaluation dataset."""
    path = Path(dataset_path) if dataset_path else DEFAULT_DATASET_PATH
    if not path.is_file():
        raise FileNotFoundError(f"Evaluation dataset not found at: {path}")

    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise TypeError(f"Dataset root must be a list of records, got {type(data)}")

    return data


def run_scam_evaluation(
    dataset_path: Path | str | None = None,
    analyser: ScamAnalyser | None = None,
) -> EvaluationReport:
    """Executes evaluation of scam analyser against held-out dataset."""
    samples = load_dataset(dataset_path)
    engine = analyser or scam_analyser

    tp = 0
    fp = 0
    tn = 0
    fn = 0
    failures: list[dict[str, Any]] = []

    for item in samples:
        sample_id = item.get("id", "unknown")
        text = item.get("text", "")
        ground_truth_is_scam = bool(item.get("is_scam", False))
        category = item.get("category", "unspecified")

        result = engine.analyze(text)
        predicted_is_scam = result.is_scam

        if ground_truth_is_scam and predicted_is_scam:
            tp += 1
        elif not ground_truth_is_scam and not predicted_is_scam:
            tn += 1
        elif not ground_truth_is_scam and predicted_is_scam:
            fp += 1
            safe_excerpt = redact_sensitive_data(text).redacted_text[:80] + "..."
            failures.append(
                {
                    "id": sample_id,
                    "type": "FALSE_POSITIVE",
                    "category": category,
                    "text": safe_excerpt,
                    "risk_score": result.risk_score,
                    "reasons": result.reasons,
                }
            )
        elif ground_truth_is_scam and not predicted_is_scam:
            fn += 1
            safe_excerpt = redact_sensitive_data(text).redacted_text[:80] + "..."
            failures.append(
                {
                    "id": sample_id,
                    "type": "FALSE_NEGATIVE",
                    "category": category,
                    "text": safe_excerpt,
                    "risk_score": result.risk_score,
                    "reasons": result.reasons,
                }
            )

    total = len(samples)
    scam_support = tp + fn
    benign_support = tn + fp

    precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    accuracy = ((tp + tn) / total) if total > 0 else 0.0
    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    fnr = (fn / (fn + tp)) if (fn + tp) > 0 else 0.0

    cm = ConfusionMatrix(
        true_positives=tp,
        false_positives=fp,
        true_negatives=tn,
        false_negatives=fn,
    )
    metrics = EvaluationMetrics(
        precision=precision,
        recall=recall,
        f1_score=f1,
        accuracy=accuracy,
        false_positive_rate=fpr,
        false_negative_rate=fnr,
    )

    report = EvaluationReport(
        total_samples=total,
        scam_support=scam_support,
        benign_support=benign_support,
        confusion_matrix=cm,
        metrics=metrics,
        evaluated_at=datetime.now(timezone.utc).isoformat(),
        limitations=list(EVAL_LIMITATIONS),
        failures=failures,
    )
    return report


if __name__ == "__main__":
    rep = run_scam_evaluation()
    print("=" * 60)
    print("FINEX SCAM ANALYSER HELD-OUT EVALUATION REPORT")
    print("=" * 60)
    print(f"Total Samples: {rep.total_samples}")
    print(f"Scam Support: {rep.scam_support} | Benign Support: {rep.benign_support}")
    cm = rep.confusion_matrix
    print(
        f"Confusion Matrix: TP={cm.true_positives}, FP={cm.false_positives}, "
        f"TN={cm.true_negatives}, FN={cm.false_negatives}"
    )
    print(f"Precision: {rep.metrics.precision:.4f}")
    print(f"Recall:    {rep.metrics.recall:.4f}")
    print(f"F1-Score:  {rep.metrics.f1_score:.4f}")
    print(f"Accuracy:  {rep.metrics.accuracy:.4f}")
    print(f"FPR:       {rep.metrics.false_positive_rate:.4f}")
    print(f"FNR:       {rep.metrics.false_negative_rate:.4f}")
    print("-" * 60)
    if rep.failures:
        print(f"Failures ({len(rep.failures)}):")
        for f in rep.failures:
            print(f"  [{f['type']}] ({f['id']}) {f['category']}: {f['text']}")
    else:
        print("Zero classification errors on held-out dataset! (100% precision & recall)")
    print("=" * 60)
