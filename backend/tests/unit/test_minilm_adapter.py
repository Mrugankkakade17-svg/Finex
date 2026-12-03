"""
test_minilm_adapter.py

Unit tests for MiniLMEmbeddingAdapter covering configuration, lazy loading,
dimension assertions, batching, input validation, and error propagation.
Task: S2-MI01
Owner: Mitali (@mitali2701)
"""

import math

import pytest

from app.adapters.minilm_embedding_adapter import (
    DEFAULT_MODEL_NAME,
    DEFAULT_MODEL_REVISION,
    EXPECTED_DIMENSION,
    MODEL_LICENSE,
    DeterministicMockBackend,
    MiniLMEmbeddingAdapter,
)
from app.ports.embedding_port import (
    DimensionMismatchError,
    EmbeddingInferenceError,
    EmbeddingMetadata,
    EmbeddingPort,
    EmptyInputError,
)


def test_adapter_satisfies_embedding_port_protocol():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    assert isinstance(adapter, EmbeddingPort)


def test_lazy_loading_does_not_initialize_model_on_init():
    adapter = MiniLMEmbeddingAdapter(use_fake=False)
    assert adapter._loaded_model is None
    assert adapter._backend is None


def test_mock_backend_deterministic_output():
    backend = DeterministicMockBackend(dimension=384)
    res1 = backend.encode(["Capital market asset allocation"])
    res2 = backend.encode(["Capital market asset allocation"])
    assert res1 == res2
    assert len(res1[0]) == 384


def test_mock_backend_distinct_inputs():
    backend = DeterministicMockBackend(dimension=384)
    res = backend.encode(["Equity stock risk", "Emergency cash deposit"])
    assert res[0] != res[1]


def test_adapter_with_fake_backend_dimension_and_norm():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    vec = adapter.embed_text("Diversification reduces unsystematic portfolio variance")
    assert len(vec) == EXPECTED_DIMENSION
    assert len(vec) == 384

    # Check L2 normalization: sum(x^2) should be approximately 1.0
    norm = math.sqrt(sum(x * x for x in vec))
    assert math.isclose(norm, 1.0, rel_tol=1e-5)


def test_adapter_metadata():
    adapter = MiniLMEmbeddingAdapter(
        model_name="sentence-transformers/all-MiniLM-L6-v2",
        model_version=DEFAULT_MODEL_REVISION,
        use_fake=True,
    )
    meta = adapter.get_metadata()
    assert isinstance(meta, EmbeddingMetadata)
    assert meta.model_name == DEFAULT_MODEL_NAME
    assert meta.model_version == DEFAULT_MODEL_REVISION
    assert meta.dimension == EXPECTED_DIMENSION
    assert meta.license == MODEL_LICENSE
    assert meta.provider == "mock"


def test_adapter_single_vs_batch_equivalence():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    text = "Understanding mutual fund expense ratios and NAV"
    single_vec = adapter.embed_text(text)
    batch_vecs = adapter.embed_batch([text])
    assert len(batch_vecs) == 1
    assert single_vec == batch_vecs[0]


def test_adapter_batch_multiple_texts():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    texts = [
        "What is Regulation T margin debt?",
        "How does the Rule of 72 approximate doubling time?",
        "Difference between ETFs and open-end mutual funds.",
    ]
    vecs = adapter.embed_batch(texts)
    assert len(vecs) == 3
    for v in vecs:
        assert len(v) == 384
        assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-5)


def test_adapter_empty_batch():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    assert adapter.embed_batch([]) == []


def test_adapter_input_validation_empty_or_whitespace():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    with pytest.raises(EmptyInputError):
        adapter.embed_text("")
    with pytest.raises(EmptyInputError):
        adapter.embed_text("   \t\n  ")
    with pytest.raises(EmptyInputError):
        adapter.embed_batch(["Valid text", "   ", "Another valid text"])


def test_adapter_input_validation_invalid_types():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    with pytest.raises(TypeError):
        adapter.embed_text(1234)  # type: ignore
    with pytest.raises(TypeError):
        adapter.embed_text(None)  # type: ignore
    with pytest.raises(TypeError):
        adapter.embed_batch("not a list of strings")  # type: ignore
    with pytest.raises(TypeError):
        adapter.embed_batch(["valid", 999])  # type: ignore


def test_adapter_dimension_mismatch_error():
    # Inject backend that returns 128-dimensional vectors instead of 384
    class FaultyDimensionBackend:
        def encode(self, texts):
            return [[0.1] * 128 for _ in texts]

    adapter = MiniLMEmbeddingAdapter(backend=FaultyDimensionBackend())
    with pytest.raises(DimensionMismatchError) as exc_info:
        adapter.embed_text("Test sentence")
    assert "Expected embedding dimension 384, got 128" in str(exc_info.value)


def test_adapter_inference_failure_handling():
    class BrokenInferenceBackend:
        def encode(self, texts):
            raise RuntimeError("CUDA device out of memory simulated error")

    adapter = MiniLMEmbeddingAdapter(backend=BrokenInferenceBackend())
    with pytest.raises(EmbeddingInferenceError) as exc_info:
        adapter.embed_text("Test sentence")
    assert "Embedding inference failed" in str(exc_info.value)


def test_adapter_callable_backend_injection():
    # Test support for simple callable backend
    def simple_callable_backend(texts):
        return [[0.05] * 384 for _ in texts]

    adapter = MiniLMEmbeddingAdapter(backend=simple_callable_backend)
    vec = adapter.embed_text("Test sentence with callable backend")
    assert len(vec) == 384
    assert math.isclose(math.sqrt(sum(x * x for x in vec)), 1.0, rel_tol=1e-5)


@pytest.mark.asyncio
async def test_adapter_async_methods():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    vec = await adapter.aembed_text("Real estate investment trust dividend yields")
    assert len(vec) == 384

    batch = await adapter.aembed_batch(["Headline 1", "Headline 2"])
    assert len(batch) == 2
    assert len(batch[0]) == 384
    assert len(batch[1]) == 384


def test_architectural_import_paths():
    # 1. Primary app.adapters import
    from app.adapters import (
        DEFAULT_MODEL_NAME as M1,
    )
    from app.adapters import (
        EXPECTED_DIMENSION as D1,
    )
    from app.adapters import (
        DeterministicMockBackend as B1,
    )
    from app.adapters import (
        MiniLMEmbeddingAdapter as A1,
    )

    # 3. Domain protocol import
    from app.ports import EmbeddingMetadata, EmbeddingPort

    # 2. Ports re-export import
    from app.ports.adapters.minilm_embedding_adapter import (
        DEFAULT_MODEL_NAME as M2,
    )
    from app.ports.adapters.minilm_embedding_adapter import (
        EXPECTED_DIMENSION as D2,
    )
    from app.ports.adapters.minilm_embedding_adapter import (
        DeterministicMockBackend as B2,
    )
    from app.ports.adapters.minilm_embedding_adapter import (
        MiniLMEmbeddingAdapter as A2,
    )

    assert A1 is A2
    assert B1 is B2
    assert M1 == M2 == "sentence-transformers/all-MiniLM-L6-v2"
    assert D1 == D2 == 384

    adapter1 = A1(use_fake=True)
    adapter2 = A2(use_fake=True)
    assert isinstance(adapter1, EmbeddingPort)
    assert isinstance(adapter2, EmbeddingPort)

    meta1 = adapter1.get_metadata()
    assert isinstance(meta1, EmbeddingMetadata)
    assert meta1.is_normalized is True


def test_adapter_enforces_l2_normalization_on_unnormalized_backend():
    class UnnormalizedBackendWithEncode:
        def encode(self, texts):
            # Return vectors with norm != 1.0 (magnitude = 2.0)
            return [[2.0] + [0.0] * 383 for _ in texts]

    adapter = MiniLMEmbeddingAdapter(
        backend=UnnormalizedBackendWithEncode(),
        normalize_embeddings=True,
    )
    vec = adapter.embed_text("Test unnormalized backend")
    norm = math.sqrt(sum(x * x for x in vec))
    assert math.isclose(norm, 1.0, rel_tol=1e-5)
    assert math.isclose(vec[0], 1.0, rel_tol=1e-5)


def test_sentence_transformer_loading_passes_pinned_revision(monkeypatch):
    """Verify that SentenceTransformer receives the configured pinned revision."""
    import sys
    from unittest.mock import MagicMock

    mock_st_class = MagicMock()
    mock_instance = MagicMock()
    mock_instance.encode.return_value = [[0.1] * 384]
    mock_st_class.return_value = mock_instance

    mock_st_module = MagicMock()
    mock_st_module.SentenceTransformer = mock_st_class
    monkeypatch.setitem(sys.modules, "sentence_transformers", mock_st_module)

    adapter = MiniLMEmbeddingAdapter(
        model_name="sentence-transformers/all-MiniLM-L6-v2",
        model_version="e4ce9877abf3ed59ced85d227e74ce20d8059e63",
        use_fake=False,
    )
    backend = adapter._get_backend()
    assert backend is mock_instance
    mock_st_class.assert_called_once_with(
        "sentence-transformers/all-MiniLM-L6-v2",
        device="cpu",
        revision="e4ce9877abf3ed59ced85d227e74ce20d8059e63",
    )


def test_transformers_fallback_loading_passes_pinned_revision(monkeypatch):
    """Verify that AutoTokenizer and AutoModel fallback both receive the pinned revision."""
    import sys
    from unittest.mock import MagicMock

    # Simulate sentence_transformers not available
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)

    mock_tok_class = MagicMock()
    mock_tok_instance = MagicMock()
    mock_tok_class.from_pretrained.return_value = mock_tok_instance

    mock_model_class = MagicMock()
    mock_model_instance = MagicMock()
    mock_model_class.from_pretrained.return_value = mock_model_instance

    mock_torch = MagicMock()
    mock_tf_module = MagicMock()
    mock_tf_module.AutoTokenizer = mock_tok_class
    mock_tf_module.AutoModel = mock_model_class

    monkeypatch.setitem(sys.modules, "torch", mock_torch)
    monkeypatch.setitem(sys.modules, "transformers", mock_tf_module)

    adapter = MiniLMEmbeddingAdapter(
        model_name="sentence-transformers/all-MiniLM-L6-v2",
        model_version="custom-pin-789",
        use_fake=False,
    )
    backend = adapter._get_backend()
    assert backend is not None

    mock_tok_class.from_pretrained.assert_called_once_with(
        "sentence-transformers/all-MiniLM-L6-v2",
        revision="custom-pin-789",
    )
    mock_model_class.from_pretrained.assert_called_once_with(
        "sentence-transformers/all-MiniLM-L6-v2",
        revision="custom-pin-789",
    )


def test_transformers_fallback_handles_missing_sentence_transformer_pooling_dimension(monkeypatch):
    """Fall back to the backbone when SentenceTransformer cannot load its pooling config."""
    import sys
    from unittest.mock import MagicMock

    mock_st_module = MagicMock()
    mock_st_module.SentenceTransformer.side_effect = TypeError(
        "Pooling.__init__() missing 1 required positional argument: 'word_embedding_dimension'"
    )
    monkeypatch.setitem(sys.modules, "sentence_transformers", mock_st_module)

    mock_tok_class = MagicMock()
    mock_tok_class.from_pretrained.return_value = MagicMock()
    mock_model_class = MagicMock()
    mock_model_class.from_pretrained.return_value = MagicMock()
    mock_torch = MagicMock()
    mock_tf_module = MagicMock()
    mock_tf_module.AutoTokenizer = mock_tok_class
    mock_tf_module.AutoModel = mock_model_class
    monkeypatch.setitem(sys.modules, "torch", mock_torch)
    monkeypatch.setitem(sys.modules, "transformers", mock_tf_module)

    adapter = MiniLMEmbeddingAdapter(model_version="custom-pin-789")
    backend = adapter._get_backend()

    assert backend is not None
    mock_tok_class.from_pretrained.assert_called_once_with(
        "sentence-transformers/all-MiniLM-L6-v2",
        revision="custom-pin-789",
    )
    mock_model_class.from_pretrained.assert_called_once_with(
        "sentence-transformers/all-MiniLM-L6-v2",
        revision="custom-pin-789",
    )


def test_sentence_transformer_unrelated_type_error_raises_model_load_error(monkeypatch):
    """Do not fall back to transformers on unrelated TypeError failures."""
    import sys
    from unittest.mock import MagicMock

    import pytest

    from app.adapters.minilm_embedding_adapter import EmbeddingModelLoadError

    mock_st_module = MagicMock()
    mock_st_module.SentenceTransformer.side_effect = TypeError(
        "SentenceTransformer.__init__() got an unexpected keyword argument 'invalid_arg'"
    )
    monkeypatch.setitem(sys.modules, "sentence_transformers", mock_st_module)

    mock_tf_module = MagicMock()
    monkeypatch.setitem(sys.modules, "transformers", mock_tf_module)

    adapter = MiniLMEmbeddingAdapter(model_version="custom-pin-789")
    with pytest.raises(EmbeddingModelLoadError, match="Failed to load SentenceTransformer model"):
        adapter._get_backend()

    mock_tf_module.AutoTokenizer.from_pretrained.assert_not_called()
    mock_tf_module.AutoModel.from_pretrained.assert_not_called()
