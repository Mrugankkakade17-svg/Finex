"""Port contract for informational financial news sentiment analysis (S6-MI01).

Defines the typed boundary between FinEx application jobs and interchangeable
sentiment scoring backends (FinBERT model adapter or labelled lexicon fallback).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, Sequence, runtime_checkable

SentimentLabel = Literal["positive", "negative", "neutral"]
ScoringMethod = Literal["finbert", "lexicon"]
ExecutionContext = Literal["job", "api"]

ALLOWED_SENTIMENT_LABELS: frozenset[str] = frozenset({"positive", "negative", "neutral"})

INFORMATIONAL_SENTIMENT_DISCLAIMER = (
    "Informational sentiment classification derived from automated text analysis. "
    "Does not constitute investment advice, buy/sell/hold recommendations, or "
    "market return predictions."
)


class SentimentError(Exception):
    """Base exception for sentiment scoring failures."""


class EmptySentimentInputError(SentimentError, ValueError):
    """Raised when article text is missing, empty, whitespace-only, or punctuation-only."""


class SentimentModelLoadError(SentimentError, RuntimeError):
    """Raised when a machine-learning sentiment model cannot initialize or load."""


class SentimentInferenceError(SentimentError, RuntimeError):
    """Raised when sentiment model inference fails at runtime."""


class InvalidSentimentOutputError(SentimentError, ValueError):
    """Raised when a model produces malformed, unmapped, or non-finite outputs."""


class SentimentUnavailableError(SentimentError, RuntimeError):
    """Raised when no permitted sentiment scoring provider is available."""


@dataclass(frozen=True, slots=True)
class SentimentInput:
    """Normalized article text and minimal metadata supplied to a sentiment adapter."""

    article_id: str
    title: str
    summary: str | None = None
    source: str | None = None
    ticker: str | None = None
    published_at: datetime | None = None

    def combined_text(self) -> str:
        """Combine headline and optional summary deterministically."""
        title_part = self.title.strip() if isinstance(self.title, str) else ""
        summary_part = self.summary.strip() if isinstance(self.summary, str) else ""
        if title_part and summary_part:
            return f"{title_part}. {summary_part}"
        return title_part or summary_part


@dataclass(frozen=True, slots=True)
class SentimentResult:
    """Informational sentiment output produced by a SentimentPort adapter.

    Contract guarantees:
    - ``is_informational`` is always ``True`` (sentiment is never investment advice).
    - ``confidence`` and ``probabilities`` are populated ONLY when a probabilistic
      model (such as FinBERT) genuinely computes calibrated probabilities; they remain
      ``None`` for deterministic lexicon scoring.
    - ``lexicon_score`` is populated ONLY for lexicon-based scoring.
    """

    article_id: str
    ticker: str | None
    label: SentimentLabel
    confidence: float | None
    probabilities: dict[str, float] | None
    lexicon_score: float | None
    scoring_method: ScoringMethod
    model_version: str
    is_informational: bool = True
    disclaimer: str = INFORMATIONAL_SENTIMENT_DISCLAIMER
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.label not in ALLOWED_SENTIMENT_LABELS:
            raise InvalidSentimentOutputError(f"Unsupported sentiment label: {self.label!r}")
        if self.is_informational is not True:
            raise InvalidSentimentOutputError("Sentiment outputs must remain informational-only.")
        if not self.model_version.strip():
            raise InvalidSentimentOutputError("model_version must be a non-empty string.")


@runtime_checkable
class SentimentPort(Protocol):
    """Abstract port for informational financial news sentiment scoring."""

    @property
    def scoring_method(self) -> ScoringMethod:
        """Return the concrete scoring method identifier ('finbert' or 'lexicon')."""
        ...

    @property
    def model_version(self) -> str:
        """Return the exact model or lexicon version identifier (max 64 chars for DB)."""
        ...

    def score(self, item: SentimentInput) -> SentimentResult:
        """Score a single article deterministically for informational sentiment."""
        ...

    def score_batch(self, items: Sequence[SentimentInput]) -> list[SentimentResult]:
        """Score a sequence of articles deterministically."""
        ...


__all__ = [
    "ALLOWED_SENTIMENT_LABELS",
    "ExecutionContext",
    "EmptySentimentInputError",
    "INFORMATIONAL_SENTIMENT_DISCLAIMER",
    "InvalidSentimentOutputError",
    "ScoringMethod",
    "SentimentError",
    "SentimentInferenceError",
    "SentimentInput",
    "SentimentLabel",
    "SentimentModelLoadError",
    "SentimentPort",
    "SentimentResult",
    "SentimentUnavailableError",
]
