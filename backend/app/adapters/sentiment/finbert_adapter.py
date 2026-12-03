"""FinBERT sentiment adapter implementing SentimentPort with lazy CPU loading (S6-MI01).

Designed around FinEx's S0-MI02 benchmark findings:
- Model: ``ProsusAI/finbert`` (109.5M params, CPU batch execution only).
- Lazy thread-safe worker initialization: model weights are never loaded on module
  import or HTTP app startup, nor downloaded per article.
- Injectable inference backend for offline deterministic unit testing.
- Strict output validation for class ordering, finiteness, bounds ``[0, 1]``,
  and probability sum normalization.
"""

from __future__ import annotations

import math
import threading
from typing import Any, Protocol, Sequence

from app.ports.sentiment_port import (
    ALLOWED_SENTIMENT_LABELS,
    EmptySentimentInputError,
    InvalidSentimentOutputError,
    ScoringMethod,
    SentimentInferenceError,
    SentimentInput,
    SentimentLabel,
    SentimentModelLoadError,
    SentimentPort,
    SentimentResult,
)

DEFAULT_FINBERT_MODEL = "ProsusAI/finbert"
DEFAULT_FINBERT_REVISION = "main"
PROBABILITY_SUM_TOLERANCE = 1e-2


class FinBERTInferenceBackend(Protocol):
    """Minimal backend protocol allowing lazy HuggingFace models or test doubles."""

    def predict_proba(self, texts: Sequence[str]) -> list[dict[str, float]]:
        """Return a probability mapping per text keyed by class label."""
        ...


def format_finbert_model_version(model_name: str, revision: str) -> str:
    """Format an explicit ``finbert:`` model version fitting the 64-char DB column."""
    clean_name = model_name.strip()
    clean_rev = revision.strip() or "main"
    if not clean_name:
        raise ValueError("FinBERT model_name must be non-empty.")
    candidate = f"finbert:{clean_name}@{clean_rev}"
    if len(candidate) <= 64:
        return candidate
    short_rev = clean_rev[:12]
    trimmed = f"finbert:{clean_name}@{short_rev}"
    if len(trimmed) <= 64:
        return trimmed
    return trimmed[:64]


class _TransformersFinBERTBackend:
    """Lazy Hugging Face Transformers CPU backend using explicit id2label mapping."""

    def __init__(
        self,
        model_name: str,
        revision: str,
        *,
        local_files_only: bool = True,
        cpu_threads: int = 8,
    ) -> None:
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except ImportError as exc:
            raise SentimentModelLoadError(
                "FinBERT dependencies ('torch', 'transformers') are not installed."
            ) from exc

        try:
            tokenizer = AutoTokenizer.from_pretrained(
                model_name,
                revision=revision,
                local_files_only=local_files_only,
            )
            model = AutoModelForSequenceClassification.from_pretrained(
                model_name,
                revision=revision,
                local_files_only=local_files_only,
            )
            model.eval()
            torch.set_num_threads(cpu_threads)
        except Exception as exc:
            raise SentimentModelLoadError(
                f"Failed to initialize FinBERT model '{model_name}@{revision}': "
                f"{type(exc).__name__}"
            ) from exc

        self._torch = torch
        self._tokenizer = tokenizer
        self._model = model
        self._label_map = self._extract_label_map(getattr(model.config, "id2label", None))

    @staticmethod
    def _extract_label_map(id2label: Any) -> dict[int, str]:
        if not isinstance(id2label, dict) or not id2label:
            raise InvalidSentimentOutputError("FinBERT model config missing id2label mapping.")
        mapping: dict[int, str] = {}
        for raw_idx, raw_label in id2label.items():
            idx = int(raw_idx)
            label = str(raw_label).strip().lower()
            mapping[idx] = label
        if set(mapping.values()) != ALLOWED_SENTIMENT_LABELS:
            raise InvalidSentimentOutputError(
                f"Unexpected FinBERT id2label classes: {sorted(mapping.values())}"
            )
        return mapping

    def predict_proba(self, texts: Sequence[str]) -> list[dict[str, float]]:
        encoded = self._tokenizer(
            list(texts),
            padding=True,
            truncation=True,
            max_length=512,
            return_tensors="pt",
        )
        with self._torch.no_grad():
            logits = self._model(**encoded).logits
            probs = self._torch.softmax(logits, dim=-1).tolist()

        results: list[dict[str, float]] = []
        for row in probs:
            if len(row) != len(self._label_map):
                raise InvalidSentimentOutputError("FinBERT output dimension mismatch.")
            mapped = {self._label_map[idx]: float(val) for idx, val in enumerate(row)}
            results.append(mapped)
        return results


class FinBERTSentimentAdapter(SentimentPort):
    """SentimentPort adapter backed by ProsusAI/finbert or an injected test backend."""

    def __init__(
        self,
        model_name: str = DEFAULT_FINBERT_MODEL,
        revision: str = DEFAULT_FINBERT_REVISION,
        *,
        local_files_only: bool = True,
        cpu_threads: int = 8,
        backend: FinBERTInferenceBackend | None = None,
    ) -> None:
        self._model_name = model_name.strip()
        self._revision = revision.strip() or "main"
        self._local_files_only = local_files_only
        self._cpu_threads = cpu_threads
        self._model_version = format_finbert_model_version(self._model_name, self._revision)
        self._backend: FinBERTInferenceBackend | None = backend
        self._load_lock = threading.Lock()

    @property
    def scoring_method(self) -> ScoringMethod:
        return "finbert"

    @property
    def model_version(self) -> str:
        return self._model_version

    def ensure_ready(self) -> None:
        """Eagerly validate/initialize the backend once for worker preflight."""
        self._get_backend()

    def _get_backend(self) -> FinBERTInferenceBackend:
        if self._backend is not None:
            return self._backend
        with self._load_lock:
            if self._backend is None:
                self._backend = _TransformersFinBERTBackend(
                    self._model_name,
                    self._revision,
                    local_files_only=self._local_files_only,
                    cpu_threads=self._cpu_threads,
                )
        return self._backend

    @staticmethod
    def _validate_item(item: SentimentInput) -> str:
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
        if not combined or not any(ch.isalnum() for ch in combined):
            raise EmptySentimentInputError(
                "Article text must contain alphanumeric content for FinBERT scoring."
            )
        return combined

    @staticmethod
    def _validate_and_normalize_probs(raw_probs: Any) -> tuple[SentimentLabel, dict[str, float]]:
        if not isinstance(raw_probs, dict):
            raise InvalidSentimentOutputError(
                f"Expected probability mapping dict, got {type(raw_probs).__name__}"
            )

        normalized_input: dict[str, float] = {}
        for raw_key, raw_val in raw_probs.items():
            key = str(raw_key).strip().lower()
            if key not in ALLOWED_SENTIMENT_LABELS:
                raise InvalidSentimentOutputError(f"Invalid FinBERT class label: {raw_key!r}")
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
                raise InvalidSentimentOutputError(
                    f"Non-numeric probability for '{key}': {raw_val!r}"
                )
            val = float(raw_val)
            if not math.isfinite(val) or val < 0.0 or val > 1.0:
                raise InvalidSentimentOutputError(
                    f"Out-of-bounds or non-finite probability for '{key}': {val!r}"
                )
            normalized_input[key] = val

        if set(normalized_input.keys()) != ALLOWED_SENTIMENT_LABELS:
            raise InvalidSentimentOutputError(
                f"Missing required sentiment classes: {sorted(normalized_input.keys())}"
            )

        total = sum(normalized_input.values())
        if not math.isfinite(total) or abs(total - 1.0) > PROBABILITY_SUM_TOLERANCE:
            raise InvalidSentimentOutputError(
                f"FinBERT probabilities must sum to ~1.0 (got {total!r})."
            )

        probs = {k: round(v / total, 6) for k, v in normalized_input.items()}
        best_label = max(
            ("positive", "negative", "neutral"),
            key=lambda lbl: probs[lbl],
        )
        selected_label: SentimentLabel = best_label  # type: ignore[assignment]
        return selected_label, probs

    def score(self, item: SentimentInput) -> SentimentResult:
        return self.score_batch([item])[0]

    def score_batch(self, items: Sequence[SentimentInput]) -> list[SentimentResult]:
        if not isinstance(items, (list, tuple)):
            raise TypeError(f"items must be a sequence, got {type(items).__name__}")
        if not items:
            return []

        texts = [self._validate_item(item) for item in items]
        backend = self._get_backend()
        try:
            raw_outputs = backend.predict_proba(texts)
        except (InvalidSentimentOutputError, SentimentModelLoadError, SentimentInferenceError):
            raise
        except Exception as exc:
            raise SentimentInferenceError(
                f"FinBERT inference failed: {type(exc).__name__}"
            ) from exc

        if not isinstance(raw_outputs, list) or len(raw_outputs) != len(items):
            raise InvalidSentimentOutputError(
                "FinBERT backend returned mismatched prediction count."
            )

        results: list[SentimentResult] = []
        for item, raw_probs in zip(items, raw_outputs):
            label, probs = self._validate_and_normalize_probs(raw_probs)
            results.append(
                SentimentResult(
                    article_id=item.article_id.strip(),
                    ticker=item.ticker,
                    label=label,
                    confidence=probs[label],
                    probabilities=probs,
                    lexicon_score=None,
                    scoring_method="finbert",
                    model_version=self._model_version,
                    is_informational=True,
                    metadata={
                        "model_id": self._model_name,
                        "revision": self._revision,
                    },
                )
            )
        return results
