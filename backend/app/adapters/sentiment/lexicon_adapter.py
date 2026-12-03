"""Deterministic labelled financial lexicon fallback sentiment adapter (S6-MI01).

Used per the S0-MI02 empirical benchmark decision when FinBERT is unavailable or
when synchronous execution forbids transformer inference. Based on standard
financial polarity categories (Loughran-McDonald style positive/negative cues)
with deterministic NFKC normalization and explicit clause-scoped negation rules.

Important:
- Produces rule-based ``lexicon_score`` in ``[-1.0, 1.0]`` and ``label``.
- Sets ``confidence=None`` and ``probabilities=None`` (never fabricates model
  probabilities or probabilistic confidence values for lexicon output).
- Clearly records ``scoring_method="lexicon"`` and ``model_version``.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Sequence

from app.ports.sentiment_port import (
    EmptySentimentInputError,
    ScoringMethod,
    SentimentInput,
    SentimentLabel,
    SentimentPort,
    SentimentResult,
)

DEFAULT_LEXICON_VERSION = "lexicon:loughran-mcdonald-v1"

# Financial domain polarity vocabulary (strictly informational text analysis cues)
POSITIVE_FINANCIAL_TERMS: frozenset[str] = frozenset(
    {
        "accelerate",
        "accelerated",
        "accelerating",
        "achieve",
        "achieved",
        "advance",
        "advanced",
        "advantage",
        "beat",
        "beats",
        "beneficial",
        "benefit",
        "benefits",
        "boom",
        "boost",
        "boosted",
        "breakthrough",
        "climb",
        "climbed",
        "dividend",
        "dividends",
        "earnings",
        "efficiency",
        "efficient",
        "exceed",
        "exceeded",
        "exceeding",
        "exceeds",
        "expand",
        "expanded",
        "expansion",
        "favorable",
        "gain",
        "gained",
        "gains",
        "grow",
        "growing",
        "growth",
        "healthy",
        "high",
        "higher",
        "improve",
        "improved",
        "improvement",
        "improving",
        "increase",
        "increased",
        "increases",
        "increasing",
        "innovation",
        "momentum",
        "optimism",
        "optimistic",
        "outperform",
        "outperformed",
        "outperforming",
        "positive",
        "profit",
        "profitability",
        "profitable",
        "profits",
        "progress",
        "prosper",
        "rally",
        "rallied",
        "rebound",
        "rebounded",
        "record",
        "recover",
        "recovered",
        "recovery",
        "resilient",
        "rise",
        "risen",
        "rising",
        "robust",
        "rose",
        "solid",
        "stabilize",
        "stabilized",
        "stable",
        "strength",
        "strengthen",
        "strengthened",
        "strong",
        "stronger",
        "succeed",
        "success",
        "successful",
        "surge",
        "surged",
        "surges",
        "surpass",
        "surpassed",
        "upgrade",
        "upgraded",
        "upturn",
    }
)

NEGATIVE_FINANCIAL_TERMS: frozenset[str] = frozenset(
    {
        "adverse",
        "adversely",
        "bankrupt",
        "bankruptcy",
        "bearish",
        "breach",
        "concern",
        "concerns",
        "collapse",
        "collapsed",
        "contract",
        "contracted",
        "contraction",
        "crash",
        "crashed",
        "crisis",
        "cut",
        "cuts",
        "decline",
        "declined",
        "declines",
        "declining",
        "default",
        "defaulted",
        "defaults",
        "deficit",
        "deficits",
        "delay",
        "delayed",
        "deteriorate",
        "deteriorated",
        "deterioration",
        "downgrade",
        "downgraded",
        "downturn",
        "drop",
        "dropped",
        "drops",
        "fail",
        "failed",
        "failing",
        "failure",
        "fall",
        "fallen",
        "falling",
        "fell",
        "fraud",
        "headwind",
        "headwinds",
        "impair",
        "impaired",
        "impairment",
        "insolvency",
        "insolvent",
        "investigation",
        "lawsuit",
        "lawsuits",
        "layoff",
        "layoffs",
        "litigation",
        "loss",
        "losses",
        "miss",
        "missed",
        "misses",
        "negative",
        "penalty",
        "penalties",
        "plunge",
        "plunged",
        "plummet",
        "plummeted",
        "recession",
        "risk",
        "risks",
        "risky",
        "sanction",
        "sanctions",
        "severe",
        "shortfall",
        "shrink",
        "shrunk",
        "slump",
        "slumped",
        "slowdown",
        "struggle",
        "struggled",
        "suffer",
        "suffered",
        "suspend",
        "suspended",
        "suspension",
        "threat",
        "turmoil",
        "uncertain",
        "uncertainty",
        "underperform",
        "underperformed",
        "volatile",
        "volatility",
        "warn",
        "warned",
        "warning",
        "warns",
        "weak",
        "weaken",
        "weakened",
        "weakness",
        "worsen",
        "worsened",
        "worsening",
        "writedown",
    }
)

# Clause-scoped negation markers: lookback window of up to 2 tokens within the same clause
NEGATION_MARKERS: frozenset[str] = frozenset(
    {
        "no",
        "not",
        "never",
        "neither",
        "nor",
        "without",
        "hardly",
        "barely",
        "scarcely",
        "cannot",
        "cant",
        "can't",
        "dont",
        "don't",
        "didnt",
        "didn't",
        "doesnt",
        "doesn't",
        "wont",
        "won't",
        "isnt",
        "isn't",
        "wasnt",
        "wasn't",
        "arent",
        "aren't",
        "havent",
        "haven't",
        "hasnt",
        "hasn't",
    }
)

_CLAUSE_SPLIT_PATTERN = re.compile(r"[.,;:!?/\n\r]+|\b(?:but|however|although|though|yet)\b")
_TOKEN_PATTERN = re.compile(r"[a-z]+(?:'[a-z]+)?")


def normalize_and_tokenize(text: str) -> list[list[str]]:
    """Normalize text with NFKC, lowercase, and split into tokenized clauses."""
    normalized = unicodedata.normalize("NFKC", text).lower()
    clauses: list[list[str]] = []
    for raw_clause in _CLAUSE_SPLIT_PATTERN.split(normalized):
        tokens = _TOKEN_PATTERN.findall(raw_clause)
        if tokens:
            clauses.append(tokens)
    return clauses


class LexiconSentimentAdapter(SentimentPort):
    """Deterministic financial lexicon sentiment adapter (never claims FinBERT).

    Negation rule:
        Within each punctuation/conjunction clause, a polarity hit preceded
        within 1 or 2 tokens by a word in ``NEGATION_MARKERS`` has its polarity
        inverted (positive -> negative, negative -> positive).
    """

    def __init__(
        self,
        lexicon_version: str = DEFAULT_LEXICON_VERSION,
        positive_terms: frozenset[str] = POSITIVE_FINANCIAL_TERMS,
        negative_terms: frozenset[str] = NEGATIVE_FINANCIAL_TERMS,
    ) -> None:
        version = lexicon_version.strip()
        if not version or len(version) > 64:
            raise ValueError("lexicon_version must be non-empty and at most 64 characters.")
        if not version.startswith("lexicon:"):
            raise ValueError("lexicon_version must carry the explicit 'lexicon:' prefix.")
        self._lexicon_version = version
        self._positive_terms = positive_terms
        self._negative_terms = negative_terms

    @property
    def scoring_method(self) -> ScoringMethod:
        return "lexicon"

    @property
    def model_version(self) -> str:
        return self._lexicon_version

    def _validate_item(self, item: SentimentInput) -> list[list[str]]:
        if not isinstance(item, SentimentInput):
            raise TypeError(f"Expected SentimentInput, got {type(item).__name__}")
        if not item.article_id.strip():
            raise ValueError("SentimentInput.article_id must be non-empty.")
        if not isinstance(item.title, str):
            raise TypeError(f"Article title must be a string, got {type(item.title).__name__}")
        if item.summary is not None and not isinstance(item.summary, str):
            raise TypeError(
                f"Article summary must be a string or None, got {type(item.summary).__name__}"
            )
        combined = item.combined_text()
        if not combined:
            raise EmptySentimentInputError("Article text cannot be empty or whitespace only.")
        clauses = normalize_and_tokenize(combined)
        if not clauses:
            raise EmptySentimentInputError(
                "Article text contains no alphabetic tokens after normalization."
            )
        return clauses

    def score(self, item: SentimentInput) -> SentimentResult:
        """Compute deterministic labelled lexicon sentiment without fabricating probabilities."""
        clauses = self._validate_item(item)

        pos_hits = 0
        neg_hits = 0
        negated_hits = 0
        total_tokens = 0

        for tokens in clauses:
            total_tokens += len(tokens)
            for idx, token in enumerate(tokens):
                lookback = tokens[max(0, idx - 2) : idx]
                is_negated = any(prev in NEGATION_MARKERS for prev in lookback)
                if token in self._positive_terms:
                    if is_negated:
                        neg_hits += 1
                        negated_hits += 1
                    else:
                        pos_hits += 1
                elif token in self._negative_terms:
                    if is_negated:
                        pos_hits += 1
                        negated_hits += 1
                    else:
                        neg_hits += 1

        total_hits = pos_hits + neg_hits
        if pos_hits > neg_hits:
            label: SentimentLabel = "positive"
        elif neg_hits > pos_hits:
            label = "negative"
        else:
            label = "neutral"

        lexicon_score = round((pos_hits - neg_hits) / total_hits, 4) if total_hits > 0 else 0.0

        return SentimentResult(
            article_id=item.article_id.strip(),
            ticker=item.ticker,
            label=label,
            confidence=None,
            probabilities=None,
            lexicon_score=lexicon_score,
            scoring_method="lexicon",
            model_version=self._lexicon_version,
            is_informational=True,
            metadata={
                "source_type": "lexicon_rule_based",
                "positive_hits": pos_hits,
                "negative_hits": neg_hits,
                "negated_hits": negated_hits,
                "total_tokens": total_tokens,
            },
        )

    def score_batch(self, items: Sequence[SentimentInput]) -> list[SentimentResult]:
        if not isinstance(items, (list, tuple)):
            raise TypeError(f"items must be a sequence, got {type(items).__name__}")
        return [self.score(item) for item in items]
