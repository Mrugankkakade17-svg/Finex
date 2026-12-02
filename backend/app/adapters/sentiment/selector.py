"""Provider selection and resilient fallback wrapper for sentiment analysis (S6-MI01).

Enforces FinEx's S0-MI02 benchmark decision:
- FinBERT is permitted ONLY in asynchronous background job execution contexts
  (never synchronous API routes).
- When FinBERT is unavailable or fails inference/loading, falls back explicitly
  to the labelled ``LexiconSentimentAdapter`` if ``allow_lexicon_fallback=True``.
- Never masks total provider unavailability as a neutral sentiment score.
"""

from __future__ import annotations

import logging
import os
from typing import Literal, Sequence

from app.adapters.sentiment.finbert_adapter import FinBERTSentimentAdapter
from app.adapters.sentiment.lexicon_adapter import LexiconSentimentAdapter
from app.ports.sentiment_port import (
    EmptySentimentInputError,
    ExecutionContext,
    InvalidSentimentOutputError,
    ScoringMethod,
    SentimentInferenceError,
    SentimentInput,
    SentimentModelLoadError,
    SentimentPort,
    SentimentResult,
    SentimentUnavailableError,
)

logger = logging.getLogger(__name__)

ProviderPreference = Literal["auto", "finbert", "lexicon"]


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean environment value for {name}: {raw!r}")


class ResilientSentimentAdapter(SentimentPort):
    """Executes FinBERT when permitted and falls back to labelled lexicon scoring."""

    def __init__(
        self,
        *,
        finbert_adapter: SentimentPort | None = None,
        lexicon_adapter: SentimentPort | None = None,
        allow_lexicon_fallback: bool = True,
        execution_context: ExecutionContext = "job",
    ) -> None:
        self._finbert = finbert_adapter
        self._lexicon = lexicon_adapter
        self._allow_lexicon_fallback = allow_lexicon_fallback
        self._execution_context = execution_context
        self._finbert_disabled_reason: str | None = None
        if self._finbert is None and self._lexicon is None:
            raise SentimentUnavailableError(
                "No sentiment scoring adapter is configured or available."
            )
        if execution_context == "api" and self._finbert is not None:
            # S0-MI02 SLA guardrail: never run FinBERT inside synchronous API handlers
            self._finbert_disabled_reason = "S0-MI02 disallows FinBERT on synchronous API routes."

    def prepare(self) -> None:
        """Probe primary provider availability once per worker run before fetching work."""
        primary = self._active_primary()
        if primary is None:
            return
        probe = getattr(primary, "ensure_ready", None)
        if not callable(probe):
            return
        try:
            probe()
        except (
            SentimentModelLoadError,
            InvalidSentimentOutputError,
            SentimentUnavailableError,
        ) as exc:
            reason = type(exc).__name__
            self._finbert_disabled_reason = reason
            logger.warning(
                "FinBERT failed worker initialization (%s); using lexicon fallback=%s.",
                reason,
                self._allow_lexicon_fallback and self._lexicon is not None,
            )
            if not self._allow_lexicon_fallback or self._lexicon is None:
                raise SentimentUnavailableError(
                    f"Sentiment scoring unavailable ({reason})."
                ) from exc

    def _active_primary(self) -> SentimentPort | None:
        if self._finbert is not None and self._finbert_disabled_reason is None:
            return self._finbert
        return None

    @property
    def scoring_method(self) -> ScoringMethod:
        primary = self._active_primary()
        if primary is not None:
            return primary.scoring_method
        if self._allow_lexicon_fallback and self._lexicon is not None:
            return self._lexicon.scoring_method
        raise SentimentUnavailableError("No active sentiment provider available.")

    @property
    def model_version(self) -> str:
        primary = self._active_primary()
        if primary is not None:
            return primary.model_version
        if self._allow_lexicon_fallback and self._lexicon is not None:
            return self._lexicon.model_version
        raise SentimentUnavailableError("No active sentiment provider available.")

    def _run_lexicon_fallback(
        self,
        item: SentimentInput,
        *,
        reason: str,
        fallback_for_model_version: str | None = None,
    ) -> SentimentResult:
        if not self._allow_lexicon_fallback or self._lexicon is None:
            raise SentimentUnavailableError(f"Sentiment scoring unavailable ({reason}).")
        result = self._lexicon.score(item)
        enriched_meta = dict(result.metadata)
        enriched_meta["fallback_from"] = "finbert"
        enriched_meta["fallback_reason"] = reason
        if fallback_for_model_version:
            enriched_meta["fallback_for_model_version"] = fallback_for_model_version
        return SentimentResult(
            article_id=result.article_id,
            ticker=result.ticker,
            label=result.label,
            confidence=result.confidence,
            probabilities=result.probabilities,
            lexicon_score=result.lexicon_score,
            scoring_method=result.scoring_method,
            model_version=result.model_version,
            is_informational=result.is_informational,
            disclaimer=result.disclaimer,
            metadata=enriched_meta,
        )

    def score(self, item: SentimentInput) -> SentimentResult:
        primary = self._active_primary()
        if primary is not None:
            try:
                return primary.score(item)
            except (EmptySentimentInputError, TypeError, ValueError) as exc:
                # Invalid / empty input errors must never be masked or retried on fallback
                if isinstance(exc, InvalidSentimentOutputError):
                    reason = type(exc).__name__
                    logger.warning(
                        "FinBERT produced invalid output for article %s (%s); evaluating fallback.",
                        getattr(item, "article_id", "unknown"),
                        reason,
                    )
                    return self._run_lexicon_fallback(
                        item,
                        reason=reason,
                        fallback_for_model_version=primary.model_version,
                    )
                raise
            except (
                SentimentModelLoadError,
                SentimentInferenceError,
                SentimentUnavailableError,
            ) as exc:
                reason = type(exc).__name__
                if isinstance(exc, SentimentModelLoadError):
                    self._finbert_disabled_reason = reason
                logger.warning(
                    "FinBERT scoring unavailable for article %s (%s); using fallback=%s.",
                    getattr(item, "article_id", "unknown"),
                    reason,
                    self._allow_lexicon_fallback and self._lexicon is not None,
                )
                return self._run_lexicon_fallback(
                    item,
                    reason=reason,
                    fallback_for_model_version=primary.model_version,
                )

        if self._allow_lexicon_fallback and self._lexicon is not None:
            if self._finbert_disabled_reason:
                return self._run_lexicon_fallback(item, reason=self._finbert_disabled_reason)
            return self._lexicon.score(item)

        raise SentimentUnavailableError(
            self._finbert_disabled_reason or "No permitted sentiment scoring provider available."
        )

    def score_batch(self, items: Sequence[SentimentInput]) -> list[SentimentResult]:
        if not isinstance(items, (list, tuple)):
            raise TypeError(f"items must be a sequence, got {type(items).__name__}")
        return [self.score(item) for item in items]


def create_sentiment_adapter(
    *,
    provider: ProviderPreference | None = None,
    execution_context: ExecutionContext = "job",
    allow_lexicon_fallback: bool | None = None,
    finbert_model_name: str | None = None,
    finbert_revision: str | None = None,
    finbert_local_files_only: bool | None = None,
) -> SentimentPort:
    """Create the configured SentimentPort adapter obeying S0-MI02 constraints."""
    raw_pref = (provider or os.getenv("SENTIMENT_PROVIDER") or "auto").strip().lower()
    if raw_pref not in {"auto", "finbert", "lexicon"}:
        raise ValueError(
            f"Unsupported SENTIMENT_PROVIDER {raw_pref!r}; "
            "expected 'auto', 'finbert', or 'lexicon'."
        )

    fallback_enabled = (
        allow_lexicon_fallback
        if allow_lexicon_fallback is not None
        else _parse_bool_env("SENTIMENT_ALLOW_LEXICON_FALLBACK", True)
    )
    local_only = (
        finbert_local_files_only
        if finbert_local_files_only is not None
        else _parse_bool_env("FINBERT_LOCAL_FILES_ONLY", True)
    )
    model_name = (
        finbert_model_name or os.getenv("FINBERT_MODEL_NAME") or "ProsusAI/finbert"
    ).strip()
    revision = (finbert_revision or os.getenv("FINBERT_MODEL_REVISION") or "main").strip()

    lexicon_adapter: SentimentPort = LexiconSentimentAdapter()

    if raw_pref == "lexicon":
        return lexicon_adapter

    if execution_context == "api":
        if raw_pref == "finbert" and not fallback_enabled:
            raise SentimentUnavailableError(
                "S0-MI02 disallows FinBERT inference on synchronous API routes."
            )
        return ResilientSentimentAdapter(
            finbert_adapter=None,
            lexicon_adapter=lexicon_adapter,
            allow_lexicon_fallback=fallback_enabled,
            execution_context="api",
        )

    finbert_enabled_in_auto = _parse_bool_env("SENTIMENT_ENABLE_FINBERT", True)
    finbert_adapter: SentimentPort | None = None
    if raw_pref == "finbert" or (raw_pref == "auto" and finbert_enabled_in_auto):
        finbert_adapter = FinBERTSentimentAdapter(
            model_name=model_name,
            revision=revision,
            local_files_only=local_only,
        )

    return ResilientSentimentAdapter(
        finbert_adapter=finbert_adapter,
        lexicon_adapter=lexicon_adapter,
        allow_lexicon_fallback=fallback_enabled,
        execution_context=execution_context,
    )
