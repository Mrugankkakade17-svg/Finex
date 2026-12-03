"""Unit tests for S6-MI01 SentimentPort, FinBERT adapter, Lexicon fallback, and selector."""

from __future__ import annotations

import logging
import math
import sys
from datetime import datetime, timezone
from typing import Any, Sequence

import pytest

from app.adapters.sentiment import (
    DEFAULT_FINBERT_MODEL,
    DEFAULT_LEXICON_VERSION,
    FinBERTSentimentAdapter,
    LexiconSentimentAdapter,
    ResilientSentimentAdapter,
    create_sentiment_adapter,
    format_finbert_model_version,
)
from app.ports.sentiment_port import (
    ALLOWED_SENTIMENT_LABELS,
    INFORMATIONAL_SENTIMENT_DISCLAIMER,
    EmptySentimentInputError,
    InvalidSentimentOutputError,
    SentimentInferenceError,
    SentimentInput,
    SentimentModelLoadError,
    SentimentPort,
    SentimentUnavailableError,
)


def _article(
    article_id: str = "art-1",
    title: str = "Quarterly earnings report",
    summary: str | None = None,
    ticker: str | None = "HDFCBANK",
) -> SentimentInput:
    return SentimentInput(
        article_id=article_id,
        title=title,
        summary=summary,
        source="Wire",
        ticker=ticker,
        published_at=datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc),
    )


class FakeFinBERTBackend:
    """Deterministic test double verifying worker reuse and class probability mapping."""

    def __init__(self, responses: list[dict[str, float]] | Exception) -> None:
        self._responses = responses
        self.calls: list[list[str]] = []

    def predict_proba(self, texts: Sequence[str]) -> list[dict[str, float]]:
        self.calls.append(list(texts))
        if isinstance(self._responses, Exception):
            raise self._responses
        return self._responses


# ---------------------------------------------------------------------------
# A. Lexicon adapter unit tests
# ---------------------------------------------------------------------------


class TestLexiconSentimentAdapter:
    def test_satisfies_sentiment_port_contract(self) -> None:
        adapter = LexiconSentimentAdapter()
        assert isinstance(adapter, SentimentPort)
        assert adapter.scoring_method == "lexicon"
        assert adapter.model_version == DEFAULT_LEXICON_VERSION

    def test_positive_text(self) -> None:
        adapter = LexiconSentimentAdapter()
        res = adapter.score(
            _article(
                title="Bank reports strong profit growth and beats estimates",
                summary="Operational momentum and resilient earnings drive expansion.",
            )
        )
        assert res.label == "positive"
        assert res.lexicon_score is not None and res.lexicon_score > 0.0
        assert res.confidence is None
        assert res.probabilities is None
        assert res.scoring_method == "lexicon"
        assert res.model_version == DEFAULT_LEXICON_VERSION
        assert res.is_informational is True
        assert res.disclaimer == INFORMATIONAL_SENTIMENT_DISCLAIMER

    def test_negative_text(self) -> None:
        adapter = LexiconSentimentAdapter()
        res = adapter.score(
            _article(
                title="Tech firm warns of severe revenue slump and lawsuit risk",
                summary="Margins decline amid worsening headwinds and layoffs.",
            )
        )
        assert res.label == "negative"
        assert res.lexicon_score is not None and res.lexicon_score < 0.0
        assert res.confidence is None
        assert res.probabilities is None
        assert res.scoring_method == "lexicon"

    def test_neutral_text(self) -> None:
        adapter = LexiconSentimentAdapter()
        res = adapter.score(
            _article(
                title="Company schedules annual general meeting for Friday",
                summary="Shareholders will meet at corporate headquarters.",
            )
        )
        assert res.label == "neutral"
        assert res.lexicon_score == 0.0
        assert res.confidence is None
        assert res.probabilities is None

    @pytest.mark.parametrize(
        "title,summary",
        [
            ("", None),
            ("   \t\n  ", None),
            ("... --- !!! ??? ;;;", "()[]{}"),
        ],
    )
    def test_empty_whitespace_and_punctuation_only_rejected(
        self, title: str, summary: str | None
    ) -> None:
        adapter = LexiconSentimentAdapter()
        with pytest.raises(EmptySentimentInputError):
            adapter.score(_article(title=title, summary=summary))

    def test_mixed_case_and_unicode_normalization(self) -> None:
        adapter = LexiconSentimentAdapter()
        mixed = adapter.score(_article(title="STRONG Profit GROWTH Surges"))
        fullwidth = adapter.score(
            _article(title="ＳＴＲＯＮＧ Ｐｒｏｆｉｔ ＧＲＯＷＴＨ ｓｕｒｇｅｓ")
        )
        assert mixed.label == "positive"
        assert fullwidth.label == "positive"
        assert fullwidth.lexicon_score == mixed.lexicon_score

    def test_very_long_and_repeated_tokens(self) -> None:
        adapter = LexiconSentimentAdapter()
        repeated = " ".join(["profit growth"] * 250)
        res = adapter.score(_article(title=repeated))
        assert res.label == "positive"
        assert res.lexicon_score == 1.0
        assert res.metadata["positive_hits"] == 500

    def test_clause_scoped_negation_rules(self) -> None:
        adapter = LexiconSentimentAdapter()
        negated_pos = adapter.score(_article(title="Revenue did not grow and profit not strong"))
        assert negated_pos.label == "negative"
        assert negated_pos.metadata["negated_hits"] >= 2

        negated_neg = adapter.score(_article(title="No risk, no default"))
        assert negated_neg.label == "positive"
        assert negated_neg.metadata["negated_hits"] >= 2

        # Negation resets across clause boundaries
        across_clause = adapter.score(_article(title="Margins did not drop, profit rose"))
        assert across_clause.label == "positive"

    @pytest.mark.parametrize(
        "bad_input",
        [
            "plain string instead of SentimentInput",
            None,
            12345,
        ],
    )
    def test_invalid_input_types_raise_type_error(self, bad_input: Any) -> None:
        adapter = LexiconSentimentAdapter()
        with pytest.raises(TypeError):
            adapter.score(bad_input)

    def test_invalid_field_types_inside_sentiment_input(self) -> None:
        adapter = LexiconSentimentAdapter()
        with pytest.raises(TypeError):
            adapter.score(SentimentInput(article_id="a1", title=123))  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="lexicon:"):
            LexiconSentimentAdapter(lexicon_version="finbert:pretender")

    def test_deterministic_lexicon_output_and_informational_only(self) -> None:
        adapter = LexiconSentimentAdapter()
        item = _article(title="Quarterly profit growth beats expectations despite mild risk")
        first = adapter.score(item)
        second = adapter.score(item)
        assert first == second
        assert first.scoring_method == "lexicon"
        assert first.model_version == DEFAULT_LEXICON_VERSION
        assert first.is_informational is True
        combined_notice = first.disclaimer.lower()
        assert "not constitute investment advice" in combined_notice
        assert "buy/sell/hold" in combined_notice


# ---------------------------------------------------------------------------
# B. FinBERT adapter unit & validation tests
# ---------------------------------------------------------------------------


class TestFinBERTSentimentAdapter:
    def test_satisfies_port_and_does_not_import_torch_on_module_load(self) -> None:
        # Ensure module import succeeds cleanly even when transformers/torch are absent
        adapter = FinBERTSentimentAdapter()
        assert isinstance(adapter, SentimentPort)
        assert adapter.scoring_method == "finbert"
        assert adapter.model_version == f"finbert:{DEFAULT_FINBERT_MODEL}@main"
        assert len(adapter.model_version) <= 64

    def test_model_version_truncation_fits_64_chars(self) -> None:
        long_rev = "abcdef0123456789" * 3
        version = format_finbert_model_version("ProsusAI/finbert", long_rev)
        assert version.startswith("finbert:ProsusAI/finbert@")
        assert len(version) <= 64

    def test_lazy_init_failure_when_ml_packages_or_weights_unavailable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "transformers", None)
        monkeypatch.setitem(sys.modules, "torch", None)
        adapter = FinBERTSentimentAdapter()
        with pytest.raises(SentimentModelLoadError):
            adapter.score(_article(title="Bank earnings surged 20 percent"))

    def test_inference_failure_raises_sentiment_inference_error(self) -> None:
        backend = FakeFinBERTBackend(RuntimeError("CPU tensor crash"))
        adapter = FinBERTSentimentAdapter(backend=backend)
        with pytest.raises(SentimentInferenceError):
            adapter.score(_article(title="Earnings increased strongly"))

    @pytest.mark.parametrize(
        "bad_output",
        [
            ["not-a-dict"],
            [{"pos": 0.8, "negative": 0.1, "neutral": 0.1}],  # invalid class key
            [{"positive": 0.5, "negative": 0.5}],  # missing neutral
            [{"positive": float("nan"), "negative": 0.5, "neutral": 0.5}],  # non-finite
            [{"positive": float("inf"), "negative": 0.0, "neutral": 0.0}],  # non-finite
            [{"positive": -0.1, "negative": 0.6, "neutral": 0.5}],  # negative prob
            [{"positive": 0.9, "negative": 0.9, "neutral": 0.9}],  # unnormalized sum 2.7
            [{"positive": True, "negative": 0.0, "neutral": 0.0}],  # boolean rejected
        ],
    )
    def test_invalid_or_non_finite_model_outputs_rejected(self, bad_output: Any) -> None:
        backend = FakeFinBERTBackend(bad_output)
        adapter = FinBERTSentimentAdapter(backend=backend)
        with pytest.raises(InvalidSentimentOutputError):
            adapter.score(_article(title="Quarterly revenue update"))

    def test_mismatched_batch_output_count_rejected(self) -> None:
        backend = FakeFinBERTBackend([{"positive": 0.8, "negative": 0.1, "neutral": 0.1}])
        adapter = FinBERTSentimentAdapter(backend=backend)
        with pytest.raises(InvalidSentimentOutputError):
            adapter.score_batch([_article("a1", "News one"), _article("a2", "News two")])

    def test_probability_normalization_and_class_mapping(self) -> None:
        # Slight rounding drift (sum = 1.0002 <= tolerance) is re-normalized deterministically
        backend = FakeFinBERTBackend(
            [
                {"POSITIVE": 0.1000, "NEGATIVE": 0.8002, "NEUTRAL": 0.1000},
                {"positive": 0.91, "negative": 0.04, "neutral": 0.05},
            ]
        )
        adapter = FinBERTSentimentAdapter(
            model_name="ProsusAI/finbert",
            revision="v1.0",
            backend=backend,
        )
        results = adapter.score_batch(
            [
                _article("a1", "Severe quarterly losses"),
                _article("a2", "Strong revenue growth"),
            ]
        )

        assert len(backend.calls) == 1  # single batch call, model reused
        assert results[0].label == "negative"
        assert results[0].scoring_method == "finbert"
        assert results[0].model_version == "finbert:ProsusAI/finbert@v1.0"
        assert results[0].lexicon_score is None
        assert results[0].probabilities is not None
        assert set(results[0].probabilities.keys()) == ALLOWED_SENTIMENT_LABELS
        assert math.isclose(sum(results[0].probabilities.values()), 1.0, abs_tol=1e-4)
        assert results[0].confidence == results[0].probabilities["negative"]

        assert results[1].label == "positive"
        assert results[1].confidence == results[1].probabilities["positive"]  # type: ignore[index]


# ---------------------------------------------------------------------------
# C. Fallback and provider selection tests
# ---------------------------------------------------------------------------


class TestResilientSentimentFallback:
    def test_finbert_selected_in_job_when_available_and_never_attributed_to_lexicon(self) -> None:
        backend = FakeFinBERTBackend([{"positive": 0.92, "negative": 0.03, "neutral": 0.05}])
        finbert = FinBERTSentimentAdapter(backend=backend)
        resilient = ResilientSentimentAdapter(
            finbert_adapter=finbert,
            lexicon_adapter=LexiconSentimentAdapter(),
            execution_context="job",
        )
        resilient.prepare()
        res = resilient.score(_article(title="Quarterly net profit surged"))
        assert res.scoring_method == "finbert"
        assert res.model_version.startswith("finbert:")
        assert res.confidence == 0.92
        assert "fallback_from" not in res.metadata

    def test_finbert_disallowed_on_synchronous_api_routes_per_s0_mi02(self) -> None:
        backend = FakeFinBERTBackend([{"positive": 0.92, "negative": 0.03, "neutral": 0.05}])
        finbert = FinBERTSentimentAdapter(backend=backend)
        api_adapter = ResilientSentimentAdapter(
            finbert_adapter=finbert,
            lexicon_adapter=LexiconSentimentAdapter(),
            allow_lexicon_fallback=True,
            execution_context="api",
        )
        res = api_adapter.score(_article(title="Bank reports strong profit growth"))
        assert backend.calls == []  # FinBERT never called on API route
        assert res.scoring_method == "lexicon"
        assert res.model_version == DEFAULT_LEXICON_VERSION
        assert res.confidence is None
        assert res.metadata["fallback_from"] == "finbert"

        with pytest.raises(SentimentUnavailableError):
            create_sentiment_adapter(
                provider="finbert",
                execution_context="api",
                allow_lexicon_fallback=False,
            )

    def test_finbert_init_failure_falls_back_to_labelled_lexicon(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        monkeypatch.setitem(sys.modules, "transformers", None)
        monkeypatch.setitem(sys.modules, "torch", None)
        adapter = ResilientSentimentAdapter(
            finbert_adapter=FinBERTSentimentAdapter(),
            lexicon_adapter=LexiconSentimentAdapter(),
            allow_lexicon_fallback=True,
            execution_context="job",
        )
        with caplog.at_level(logging.WARNING):
            adapter.prepare()
            res = adapter.score(_article(title="Company reports strong profit growth"))

        assert adapter.scoring_method == "lexicon"
        assert adapter.model_version == DEFAULT_LEXICON_VERSION
        assert res.scoring_method == "lexicon"
        assert res.model_version == DEFAULT_LEXICON_VERSION
        assert res.confidence is None
        assert res.metadata["fallback_from"] == "finbert"
        assert "fallback_for_model_version" not in res.metadata

    def test_finbert_inference_failure_falls_back_to_labelled_lexicon(self) -> None:
        finbert = FinBERTSentimentAdapter(backend=FakeFinBERTBackend(RuntimeError("OOM")))
        adapter = ResilientSentimentAdapter(
            finbert_adapter=finbert,
            lexicon_adapter=LexiconSentimentAdapter(),
            allow_lexicon_fallback=True,
            execution_context="job",
        )
        res = adapter.score(_article(title="Bank warns of severe loss and default risk"))
        assert res.scoring_method == "lexicon"
        assert res.model_version == DEFAULT_LEXICON_VERSION
        assert res.label == "negative"
        assert res.confidence is None
        assert res.metadata["fallback_from"] == "finbert"
        assert res.metadata["fallback_reason"] == "SentimentInferenceError"
        assert res.metadata["fallback_for_model_version"] == finbert.model_version

    def test_finbert_invalid_output_falls_back_with_target_model_metadata(self) -> None:
        finbert = FinBERTSentimentAdapter(
            revision="v3",
            backend=FakeFinBERTBackend(
                [{"positive": float("nan"), "negative": 0.5, "neutral": 0.5}]
            ),
        )
        adapter = ResilientSentimentAdapter(
            finbert_adapter=finbert,
            lexicon_adapter=LexiconSentimentAdapter(),
            allow_lexicon_fallback=True,
            execution_context="job",
        )
        res = adapter.score(_article(title="Company reports strong profit growth"))
        assert res.scoring_method == "lexicon"
        assert res.model_version == DEFAULT_LEXICON_VERSION
        assert res.metadata["fallback_from"] == "finbert"
        assert res.metadata["fallback_reason"] == "InvalidSentimentOutputError"
        assert res.metadata["fallback_for_model_version"] == "finbert:ProsusAI/finbert@v3"

    def test_both_unavailable_raises_error_and_never_fabricates_neutral(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "transformers", None)
        monkeypatch.setitem(sys.modules, "torch", None)
        adapter = create_sentiment_adapter(
            provider="finbert",
            execution_context="job",
            allow_lexicon_fallback=False,
        )
        with pytest.raises(SentimentUnavailableError):
            adapter.score(_article(title="Company earnings rose"))

        with pytest.raises(SentimentUnavailableError):
            ResilientSentimentAdapter(finbert_adapter=None, lexicon_adapter=None)

    def test_factory_explicit_lexicon_and_api_auto_fallback(self) -> None:
        lex = create_sentiment_adapter(provider="lexicon")
        assert isinstance(lex, LexiconSentimentAdapter)
        assert lex.scoring_method == "lexicon"

        api_auto = create_sentiment_adapter(provider="auto", execution_context="api")
        res = api_auto.score(_article(title="Quarterly profit rose"))
        assert res.scoring_method == "lexicon"
        assert res.label == "positive"
