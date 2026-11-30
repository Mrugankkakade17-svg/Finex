"""Unit, Contract, Security & Boundary tests for S7-MI01:
Feature flags as operational kill switches for AI, providers, and background jobs.

Authoritative Acceptance Criteria:
- Task ID: S7-MI01 (Issue #97)
- Global AI kill switch prevents AI execution and returns clean 503 unavailable state
- Provider kill switches disable specific providers without crashing cascade
- Background job kill switches safely skip execution without business side effects
- Execution-time flag evaluation: changes observed immediately on next execution
- Admin-only toggle enforcement: non-admin returns 403, unauthenticated returns 401
- Zero breaking changes to frozen routes and existing S1-MR05 endpoints
"""

from __future__ import annotations

import threading
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.adapters.llm.cloudflare_adapter import CloudflareLLMAdapter
from app.adapters.llm.composite_provider import CompositeLLMProvider
from app.adapters.llm.deterministic_adapter import DeterministicFallbackAdapter
from app.adapters.llm.exceptions import LLMProviderError, ProviderConnectionError
from app.adapters.llm.groq_adapter import GroqLLMAdapter
from app.adapters.llm.hosted_adapter import HostedLLMAdapter
from app.adapters.llm.ollama_adapter import OllamaLLMAdapter
from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.core.exceptions import FeatureDisabledException
from app.jobs.embed_corpus import CorpusEmbeddingJob, CorpusEmbeddingJobResult
from app.jobs.snapshot_portfolios import PortfolioOwner, run_daily_snapshot_job
from app.main import app
from app.ports.llm_provider import LLMRequest, LLMResponse
from app.repositories.feature_flag_repository import (
    is_flag_enabled,
    reset_flags_to_default,
    set_flag,
)
from app.repositories.spending_repository import spending_repository
from app.routers.paper import get_paper_trading_service
from app.schemas.portfolio import PortfolioSummaryResponse
from app.services.ai_service import ai_service
from app.services.paper_trading_service import PaperTradingService
from tests.support.paper_trading import FixedPaperQuotes, MemoryPaperTradingRepository

client = TestClient(app)


@pytest.fixture(autouse=True)
def restore_flags_after_each_test():
    """Ensure every test runs with clean default flags and resets after completion."""
    reset_flags_to_default()
    yield
    reset_flags_to_default()


def _admin_headers() -> dict[str, str]:
    token = create_access_token(
        data={"sub": "admin@finex.test", "user_id": 999, "roles": ["admin"]}
    )
    return {"Authorization": f"Bearer {token}"}


def _user_headers(user_id: int | str = 100) -> dict[str, str]:
    token = create_access_token(
        data={"sub": "user@finex.test", "user_id": user_id, "roles": ["user"]}
    )
    return {"Authorization": f"Bearer {token}"}


# ===========================================================================
# 1. Core Flag Logic & Dynamic Evaluation Tests
# ===========================================================================
class TestCoreFlagLogic:
    """Validate thread-safe flag storage, dynamic evaluation, and defaults."""

    def test_default_flags_are_all_enabled(self):
        expected_flags = [
            "FEATURE_AI_ASSISTANT",
            "FEATURE_PAPER_TRADING",
            "FEATURE_SPENDING_IMPORT",
            "FEATURE_PROVIDER_OLLAMA",
            "FEATURE_PROVIDER_GEMINI",
            "FEATURE_PROVIDER_GROQ",
            "FEATURE_PROVIDER_CLOUDFLARE",
            "FEATURE_PROVIDER_DETERMINISTIC",
            "FEATURE_JOB_EMBED_CORPUS",
            "FEATURE_JOB_SNAPSHOT_PORTFOLIOS",
        ]
        for key in expected_flags:
            assert is_flag_enabled(key) is True, f"Flag {key} should default to enabled=True"

    def test_missing_flag_returns_default(self):
        assert is_flag_enabled("FEATURE_NON_EXISTENT_XYZ", default=True) is True
        assert is_flag_enabled("FEATURE_NON_EXISTENT_XYZ", default=False) is False

    def test_set_flag_mutates_state(self):
        assert is_flag_enabled("FEATURE_AI_ASSISTANT") is True
        set_flag("FEATURE_AI_ASSISTANT", False)
        assert is_flag_enabled("FEATURE_AI_ASSISTANT") is False
        set_flag("FEATURE_AI_ASSISTANT", True)
        assert is_flag_enabled("FEATURE_AI_ASSISTANT") is True

    def test_set_non_existent_flag_raises_key_error(self):
        with pytest.raises(KeyError, match="not found"):
            set_flag("FEATURE_DOES_NOT_EXIST", False)

    def test_reset_flags_to_default_restores_all(self):
        set_flag("FEATURE_AI_ASSISTANT", False)
        set_flag("FEATURE_JOB_EMBED_CORPUS", False)
        assert is_flag_enabled("FEATURE_AI_ASSISTANT") is False
        assert is_flag_enabled("FEATURE_JOB_EMBED_CORPUS") is False

        reset_flags_to_default()
        assert is_flag_enabled("FEATURE_AI_ASSISTANT") is True
        assert is_flag_enabled("FEATURE_JOB_EMBED_CORPUS") is True

    def test_feature_flag_module_level_helpers_read_through_repository(self):
        """Verify module-level is_flag_enabled and set_flag read/write through repository."""
        from app.repositories.feature_flag_repository import (
            get_feature_flag_repository,
        )
        from app.repositories.feature_flag_repository import (
            is_flag_enabled as repo_is_flag_enabled,
        )
        from app.repositories.feature_flag_repository import (
            set_flag as repo_set_flag,
        )

        repo = get_feature_flag_repository()
        assert repo_is_flag_enabled("FEATURE_AI_ASSISTANT") is True

        repo_set_flag("FEATURE_AI_ASSISTANT", False, updated_by="test-admin")
        assert repo_is_flag_enabled("FEATURE_AI_ASSISTANT") is False
        assert repo.is_flag_enabled("FEATURE_AI_ASSISTANT") is False

        repo_set_flag("FEATURE_AI_ASSISTANT", True, updated_by="test-admin")
        assert repo_is_flag_enabled("FEATURE_AI_ASSISTANT") is True
        assert repo.is_flag_enabled("FEATURE_AI_ASSISTANT") is True

    def test_postgres_schema_consistency_between_migration_and_local_store(self):
        """Verify finex.operational_feature_flags definitions are identical across components."""
        from pathlib import Path

        from app.ports.adapters.postgres_local_store import SCHEMA_STATEMENTS

        expected_columns = {
            "flag_key",
            "enabled",
            "description",
            "owner",
            "safe_fallback",
            "updated_at",
            "updated_by",
        }

        # Check SCHEMA_STATEMENTS in postgres_local_store
        schema_text = " ".join(SCHEMA_STATEMENTS)
        assert "CREATE TABLE IF NOT EXISTS finex.operational_feature_flags" in schema_text
        for col in expected_columns:
            assert col in schema_text, (
                f"Column '{col}' missing from postgres_local_store SCHEMA_STATEMENTS"
            )

        # Check migration file
        migration_path = (
            Path(__file__).resolve().parents[2]
            / "alembic"
            / "versions"
            / "fx_014_s7_mi01_operational_flags.py"
        )
        assert migration_path.exists(), "Migration fx_014_s7_mi01_operational_flags.py missing"
        migration_content = migration_path.read_text(encoding="utf-8")
        assert "CREATE TABLE IF NOT EXISTS finex.operational_feature_flags" in migration_content
        for col in expected_columns:
            assert col in migration_content, f"Column '{col}' missing from Alembic migration"

    def test_concurrent_flag_reads_and_writes_are_thread_safe(self):
        """Verify concurrency safety under high thread contention."""
        errors: list[Exception] = []

        def worker_reader(iterations: int):
            try:
                for _ in range(iterations):
                    val = is_flag_enabled("FEATURE_AI_ASSISTANT")
                    assert isinstance(val, bool)
            except Exception as e:
                errors.append(e)

        def worker_writer(iterations: int):
            try:
                for i in range(iterations):
                    set_flag("FEATURE_AI_ASSISTANT", (i % 2 == 0))
            except Exception as e:
                errors.append(e)

        threads = [
            threading.Thread(target=worker_reader, args=(500,)),
            threading.Thread(target=worker_writer, args=(500,)),
            threading.Thread(target=worker_reader, args=(500,)),
            threading.Thread(target=worker_writer, args=(500,)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0, f"Concurrent thread errors encountered: {errors}"


# ===========================================================================
# 2. Global AI Kill Switch Tests (ai_assistant & ai_service)
# ===========================================================================
class TestGlobalAIKillSwitch:
    """Validate global AI switch turns off conversational assistant and returns clean 503."""

    def test_ai_chat_enabled_returns_200(self):
        """When AI is enabled, normal educational responses or safe refusals succeed."""
        payload = {"message": "Tell me about diversification in asset allocation"}
        resp = client.post("/api/v1/ai/chat", json=payload, headers=_user_headers())
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["success"] is True
        assert "data" in data
        assert data["data"]["intent"] == "CONCEPT_EDUCATION"

    def test_ai_chat_disabled_returns_clean_503(self):
        """When AI is disabled via kill switch, returns clean 503 Service Unavailable."""
        set_flag("FEATURE_AI_ASSISTANT", False)

        payload = {"message": "Tell me about diversification in asset allocation"}
        resp = client.post("/api/v1/ai/chat", json=payload, headers=_user_headers())
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

        data = resp.json()
        assert data["success"] is False
        assert data["error_code"] == "FEATURE_DISABLED"
        assert "AI assistant is temporarily unavailable" in data["message"]
        assert "error" in data
        assert data["error"]["code"] == "FEATURE_DISABLED"

    def test_ai_chat_toggle_effective_at_runtime_without_restart(self):
        """Prove that toggling the flag takes effect immediately on next call."""
        payload = {"message": "Explain compound interest"}

        # 1. Enabled initially -> 200
        resp1 = client.post("/api/v1/ai/chat", json=payload, headers=_user_headers())
        assert resp1.status_code == 200

        # 2. Disabled via admin toggle API -> 503
        toggle_resp = client.post(
            "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle",
            params={"enabled": "false"},
            headers=_admin_headers(),
        )
        assert toggle_resp.status_code == 200
        assert toggle_resp.json()["data"]["enabled"] is False

        resp2 = client.post("/api/v1/ai/chat", json=payload, headers=_user_headers())
        assert resp2.status_code == 503

        # 3. Re-enabled via admin toggle API -> 200
        toggle_resp2 = client.post(
            "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle",
            params={"enabled": "true"},
            headers=_admin_headers(),
        )
        assert toggle_resp2.status_code == 200
        assert toggle_resp2.json()["data"]["enabled"] is True

        resp3 = client.post("/api/v1/ai/chat", json=payload, headers=_user_headers())
        assert resp3.status_code == 200

    def test_ai_service_direct_call_raises_feature_disabled_when_flag_off(self):
        """Direct call to AIService.generate_chat_response enforces kill switch."""
        set_flag("FEATURE_AI_ASSISTANT", False)

        with pytest.raises(FeatureDisabledException) as exc_info:
            ai_service.generate_chat_response("What is DCA?", user_id="usr-123")
        assert exc_info.value.status_code == 503
        assert exc_info.value.error_code == "FEATURE_DISABLED"


# ===========================================================================
# 3. Provider-Specific Kill Switch Tests (composite_provider & adapters)
# ===========================================================================
class TestProviderKillSwitches:
    """Validate that disabling specific providers skips them without crashing fallback cascade."""

    @pytest.mark.asyncio
    async def test_global_ai_switch_blocks_composite_provider(self):
        """If global AI flag is off, CompositeLLMProvider blocks generation."""
        set_flag("FEATURE_AI_ASSISTANT", False)

        provider = CompositeLLMProvider()
        req = LLMRequest(
            prompt_id="test-prompt",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "asset allocation"},
        )
        with pytest.raises(LLMProviderError, match="Global AI assistant is disabled"):
            await provider.generate(req)

        assert await provider.is_quota_available() is False

    @pytest.mark.asyncio
    async def test_ollama_disabled_cascades_to_gemini(self):
        """Disabling Ollama skips Stage 1 and cascades directly to Gemini."""
        set_flag("FEATURE_PROVIDER_OLLAMA", False)

        mock_gemini = AsyncMock()
        mock_gemini.generate = AsyncMock(
            return_value=LLMResponse(
                output={"intent": "CONCEPT_EDUCATION", "answer_text": "Gemini response"},
                model="gemini-3.8-flash",
                prompt_id="p1",
                prompt_version="1.0",
                retriever_version="v1",
                citations=[],
                fallback_used=True,
            )
        )
        mock_gemini.is_quota_available = AsyncMock(return_value=True)

        provider = CompositeLLMProvider(
            primary_provider=AsyncMock(),  # Primary Ollama mock
            gemini_provider=mock_gemini,
        )

        req = LLMRequest(
            prompt_id="p1",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "test query"},
        )
        resp = await provider.generate(req)
        assert resp.model == "gemini-3.8-flash"
        assert provider.last_provider_used == "hosted_fallback"
        # Primary provider was NOT invoked
        provider.primary_provider.generate.assert_not_called()

    @pytest.mark.asyncio
    async def test_gemini_disabled_cascades_to_groq(self):
        """Disabling Gemini skips Stage 2 and cascades to Groq."""
        set_flag("FEATURE_PROVIDER_OLLAMA", False)
        set_flag("FEATURE_PROVIDER_GEMINI", False)

        mock_groq = AsyncMock()
        mock_groq.generate = AsyncMock(
            return_value=LLMResponse(
                output={"intent": "CONCEPT_EDUCATION", "answer_text": "Groq response"},
                model="openai/gpt-oss-120b",
                prompt_id="p2",
                prompt_version="1.0",
                retriever_version="v1",
                citations=[],
                fallback_used=True,
            )
        )
        mock_groq.is_quota_available = AsyncMock(return_value=True)

        provider = CompositeLLMProvider(
            primary_provider=AsyncMock(),
            gemini_provider=AsyncMock(),
            groq_provider=mock_groq,
        )

        req = LLMRequest(
            prompt_id="p2",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "test query"},
        )
        resp = await provider.generate(req)
        assert resp.model == "openai/gpt-oss-120b"
        assert provider.last_provider_used == "groq_hosted"
        provider.primary_provider.generate.assert_not_called()
        provider.gemini_provider.generate.assert_not_called()

    @pytest.mark.asyncio
    async def test_groq_disabled_cascades_to_cloudflare(self):
        """Disabling Groq skips Stage 3 and cascades to Cloudflare."""
        set_flag("FEATURE_PROVIDER_OLLAMA", False)
        set_flag("FEATURE_PROVIDER_GEMINI", False)
        set_flag("FEATURE_PROVIDER_GROQ", False)

        mock_cloudflare = AsyncMock()
        mock_cloudflare.generate = AsyncMock(
            return_value=LLMResponse(
                output={"intent": "CONCEPT_EDUCATION", "answer_text": "Cloudflare response"},
                model="@cf/meta/llama-3.1-8b-instruct",
                prompt_id="p3",
                prompt_version="1.0",
                retriever_version="v1",
                citations=[],
                fallback_used=True,
            )
        )
        mock_cloudflare.is_quota_available = AsyncMock(return_value=True)

        provider = CompositeLLMProvider(
            primary_provider=AsyncMock(),
            gemini_provider=AsyncMock(),
            groq_provider=AsyncMock(),
            cloudflare_provider=mock_cloudflare,
        )

        req = LLMRequest(
            prompt_id="p3",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "test query"},
        )
        resp = await provider.generate(req)
        assert resp.model == "@cf/meta/llama-3.1-8b-instruct"
        assert provider.last_provider_used == "cloudflare_hosted"
        provider.primary_provider.generate.assert_not_called()
        provider.gemini_provider.generate.assert_not_called()
        provider.groq_provider.generate.assert_not_called()

    @pytest.mark.asyncio
    async def test_force_fallback_respects_deterministic_kill_switch(self):
        """When force_fallback is active, respects FEATURE_PROVIDER_DETERMINISTIC."""
        provider = CompositeLLMProvider(force_fallback=True)

        # 1. Deterministic enabled -> quota is available and generate works
        assert await provider.is_quota_available() is True
        req = LLMRequest(
            prompt_id="p-force",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "test force fallback"},
        )
        resp = await provider.generate(req)
        assert resp.fallback_used is True
        assert provider.last_provider_used == "deterministic_fallback"

        # 2. Deterministic disabled -> quota is unavailable and generate raises LLMProviderError
        set_flag("FEATURE_PROVIDER_DETERMINISTIC", False)
        assert await provider.is_quota_available() is False
        with pytest.raises(
            LLMProviderError,
            match="Deterministic fallback provider is disabled",
        ):
            await provider.generate(req)

    @pytest.mark.asyncio
    async def test_is_quota_available_permutations(self):
        """Validate is_quota_available across combinations of enabled/disabled flags."""
        mock_primary = AsyncMock()
        mock_primary.is_quota_available = AsyncMock(return_value=True)
        mock_gemini = AsyncMock()
        mock_gemini.is_quota_available = AsyncMock(return_value=True)
        mock_groq = AsyncMock()
        mock_groq.is_quota_available = AsyncMock(return_value=True)
        mock_cf = AsyncMock()
        mock_cf.is_quota_available = AsyncMock(return_value=True)

        provider = CompositeLLMProvider(
            primary_provider=mock_primary,
            gemini_provider=mock_gemini,
            groq_provider=mock_groq,
            cloudflare_provider=mock_cf,
        )

        # Baseline: all enabled -> True
        assert await provider.is_quota_available() is True

        # Global off -> False immediately
        set_flag("FEATURE_AI_ASSISTANT", False)
        assert await provider.is_quota_available() is False
        set_flag("FEATURE_AI_ASSISTANT", True)

        # Primary off, Gemini has quota -> True
        set_flag("FEATURE_PROVIDER_OLLAMA", False)
        assert await provider.is_quota_available() is True

        # Gemini off as well, Groq has quota -> True
        set_flag("FEATURE_PROVIDER_GEMINI", False)
        assert await provider.is_quota_available() is True

        # Groq off, CF has quota -> True
        set_flag("FEATURE_PROVIDER_GROQ", False)
        assert await provider.is_quota_available() is True

        # CF off, Deterministic has quota -> True
        set_flag("FEATURE_PROVIDER_CLOUDFLARE", False)
        assert await provider.is_quota_available() is True

        # Deterministic off as well -> False
        set_flag("FEATURE_PROVIDER_DETERMINISTIC", False)
        assert await provider.is_quota_available() is False

    @pytest.mark.asyncio
    async def test_all_hosted_disabled_cascades_to_deterministic_fallback(self):
        """When all remote providers are disabled, cascade safely uses deterministic fallback."""
        set_flag("FEATURE_PROVIDER_OLLAMA", False)
        set_flag("FEATURE_PROVIDER_GEMINI", False)
        set_flag("FEATURE_PROVIDER_GROQ", False)
        set_flag("FEATURE_PROVIDER_CLOUDFLARE", False)
        assert is_flag_enabled("FEATURE_PROVIDER_DETERMINISTIC") is True

        provider = CompositeLLMProvider(
            primary_provider=AsyncMock(),
            gemini_provider=AsyncMock(),
            groq_provider=AsyncMock(),
            cloudflare_provider=AsyncMock(),
        )

        req = LLMRequest(
            prompt_id="p-offline",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "what is diversification?"},
        )
        resp = await provider.generate(req)
        assert resp.fallback_used is True
        assert provider.last_provider_used == "deterministic_fallback"

        # None of the remote providers were touched
        provider.primary_provider.generate.assert_not_called()
        provider.gemini_provider.generate.assert_not_called()
        provider.groq_provider.generate.assert_not_called()
        provider.cloudflare_provider.generate.assert_not_called()

    @pytest.mark.asyncio
    async def test_all_providers_disabled_raises_llm_provider_error(self):
        """If every provider including deterministic fallback is disabled, fails closed."""
        set_flag("FEATURE_PROVIDER_OLLAMA", False)
        set_flag("FEATURE_PROVIDER_GEMINI", False)
        set_flag("FEATURE_PROVIDER_GROQ", False)
        set_flag("FEATURE_PROVIDER_CLOUDFLARE", False)
        set_flag("FEATURE_PROVIDER_DETERMINISTIC", False)

        provider = CompositeLLMProvider()
        req = LLMRequest(
            prompt_id="p-none",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "test"},
        )
        with pytest.raises(LLMProviderError, match="All LLM providers and fallbacks are disabled"):
            await provider.generate(req)

        assert await provider.is_quota_available() is False

    @pytest.mark.asyncio
    async def test_direct_adapter_invocations_respect_kill_switches(self):
        """Direct invocation of individual adapters respects their operational flags."""
        req = LLMRequest(
            prompt_id="direct",
            prompt_version="1.0",
            output_schema_ref="sprint6_ai_alerts/AIChatResponse",
            context={"query": "test"},
        )

        # Ollama direct
        set_flag("FEATURE_PROVIDER_OLLAMA", False)
        with pytest.raises(ProviderConnectionError, match="Ollama provider is disabled"):
            await OllamaLLMAdapter().generate(req)

        # Gemini direct
        set_flag("FEATURE_PROVIDER_GEMINI", False)
        with pytest.raises(ProviderConnectionError, match="Gemini hosted provider is disabled"):
            await HostedLLMAdapter(api_key="test-key").generate(req)

        # Groq direct
        set_flag("FEATURE_PROVIDER_GROQ", False)
        with pytest.raises(ProviderConnectionError, match="Groq hosted provider is disabled"):
            await GroqLLMAdapter(api_key="test-key").generate(req)

        # Cloudflare direct
        set_flag("FEATURE_PROVIDER_CLOUDFLARE", False)
        with pytest.raises(ProviderConnectionError, match="Cloudflare hosted provider is disabled"):
            await CloudflareLLMAdapter(account_id="acc", api_token="tok").generate(req)

        # Deterministic direct
        set_flag("FEATURE_PROVIDER_DETERMINISTIC", False)
        with pytest.raises(LLMProviderError, match="Deterministic fallback provider is disabled"):
            await DeterministicFallbackAdapter().generate(req)


# ===========================================================================
# 4. Background Job Kill Switch Tests (embed_corpus & snapshot_portfolios)
# ===========================================================================
class TestBackgroundJobKillSwitches:
    """Validate background jobs skip execution safely without side effects when disabled."""

    def test_embed_corpus_job_skipped_when_flag_disabled(self):
        """When FEATURE_JOB_EMBED_CORPUS is False, job skips processing with zero side effects."""
        set_flag("FEATURE_JOB_EMBED_CORPUS", False)

        job = CorpusEmbeddingJob(use_fake_embeddings=True)
        result = job.run()

        assert isinstance(result, CorpusEmbeddingJobResult)
        assert result.total_documents_discovered == 0
        assert result.total_documents_processed == 0
        assert result.total_chunks_created == 0
        assert result.total_chunks_upserted == 0
        assert result.duration_seconds == 0.0
        assert len(result.failed_documents) == 0

    def test_embed_corpus_cli_runner_exits_zero_when_flag_disabled(self, monkeypatch):
        """When FEATURE_JOB_EMBED_CORPUS is disabled, CLI main() exits cleanly with status 0."""
        from app.jobs.embed_corpus import main as embed_corpus_main

        set_flag("FEATURE_JOB_EMBED_CORPUS", False)
        monkeypatch.setattr("sys.argv", ["embed_corpus.py", "--use-fake"])

        with pytest.raises(SystemExit) as exc_info:
            embed_corpus_main()
        assert exc_info.value.code == 0

    def test_embed_corpus_job_runs_when_flag_enabled(self):
        """When FEATURE_JOB_EMBED_CORPUS is True, job runs normally."""
        assert is_flag_enabled("FEATURE_JOB_EMBED_CORPUS") is True

        job = CorpusEmbeddingJob(use_fake_embeddings=True)
        result = job.run()

        assert result.total_documents_discovered > 0
        assert result.total_chunks_created > 0

    @pytest.mark.asyncio
    async def test_snapshot_portfolios_job_skipped_when_flag_disabled(self):
        """When FEATURE_JOB_SNAPSHOT_PORTFOLIOS is False, job skips portfolio valuation."""
        set_flag("FEATURE_JOB_SNAPSHOT_PORTFOLIOS", False)

        mock_loader = MagicMock()
        mock_summary = AsyncMock()
        mock_writer = MagicMock()

        mock_settings = MagicMock(app_persistence="postgresql")
        result = await run_daily_snapshot_job(
            snapshot_date=date(2026, 11, 29),
            settings=mock_settings,
            portfolio_loader=mock_loader,
            summary_provider=mock_summary,
            snapshot_writer=mock_writer,
        )

        assert result.portfolios_snapshotted == 0
        assert result.snapshot_date == date(2026, 11, 29)
        mock_loader.assert_not_called()
        mock_summary.assert_not_called()
        mock_writer.assert_not_called()

    @pytest.mark.asyncio
    async def test_snapshot_portfolios_job_runs_when_flag_enabled(self):
        """When FEATURE_JOB_SNAPSHOT_PORTFOLIOS is True, job values and writes portfolios."""
        assert is_flag_enabled("FEATURE_JOB_SNAPSHOT_PORTFOLIOS") is True

        mock_loader = MagicMock(return_value=[PortfolioOwner("usr-1", "port-1")])
        mock_summary = AsyncMock(
            return_value=PortfolioSummaryResponse(
                portfolio_id="port-1",
                name="Test Portfolio",
                total_value=Decimal("10000.00"),
                total_cost=Decimal("9000.00"),
                total_gain_loss=Decimal("1000.00"),
                total_gain_loss_pct=Decimal("11.11"),
                holdings_count=2,
                currency="USD",
                data_status="LIVE",
                as_of="2026-11-29T12:00:00Z",
                asset_allocation=[],
                sector_allocation=[],
                top_performers=[],
            )
        )
        mock_writer = MagicMock(return_value=1)

        mock_settings = MagicMock(app_persistence="postgresql")
        result = await run_daily_snapshot_job(
            snapshot_date=date(2026, 11, 29),
            settings=mock_settings,
            portfolio_loader=mock_loader,
            summary_provider=mock_summary,
            snapshot_writer=mock_writer,
        )

        assert result.portfolios_snapshotted == 1
        mock_loader.assert_called_once()
        mock_summary.assert_called_once()
        mock_writer.assert_called_once()


# ===========================================================================
# 5. Security & Admin Authorization Tests
# ===========================================================================
class TestSecurityAndAdminAuthorization:
    """Validate authentication requirements, admin-only mutation, and 403 enforcement."""

    def test_list_flags_requires_authentication(self):
        resp = client.get("/api/v1/ops/flags")
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    def test_toggle_flag_requires_authentication(self):
        resp = client.post(
            "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle",
            params={"enabled": "false"},
        )
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    def test_toggle_flag_non_admin_returns_403(self):
        """Non-admin authenticated user receives HTTP 403 Forbidden."""
        resp = client.post(
            "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle",
            params={"enabled": "false"},
            headers=_user_headers(),
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert "Admin role required" in resp.json().get("detail", "")

    def test_toggle_flag_admin_succeeds(self):
        """Admin can toggle flags successfully."""
        resp = client.post(
            "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle",
            params={"enabled": "false"},
            headers=_admin_headers(),
        )
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["success"] is True
        assert data["data"]["enabled"] is False

    def test_toggle_nonexistent_flag_returns_404(self):
        resp = client.post(
            "/api/v1/ops/flags/FEATURE_UNKNOWN_XYZ/toggle",
            params={"enabled": "false"},
            headers=_admin_headers(),
        )
        assert resp.status_code == status.HTTP_404_NOT_FOUND


# ===========================================================================
# 6. Additional Ops Kill Switch Endpoints (Paper Trading & Spending Import)
# ===========================================================================
class TestAdditionalOpsKillSwitches:
    """Validate paper trading and spending import kill switches."""

    def test_paper_trading_order_disabled_returns_503(self):
        set_flag("FEATURE_PAPER_TRADING", False)

        order_payload = {
            "idempotency_key": "idem-killswitch-test-1",
            "instrument_id": "AAPL",
            "side": "BUY",
            "quantity": 5,
        }
        resp = client.post(
            "/api/v1/paper/orders",
            json=order_payload,
            headers=_user_headers(),
        )
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = resp.json()
        assert data["success"] is False
        assert data["error_code"] == "FEATURE_DISABLED"

    def test_spending_import_disabled_returns_503(self):
        set_flag("FEATURE_SPENDING_IMPORT", False)

        csv_content = b"date,amount,description\n2026-10-15,45.50,Test Groceries\n"
        resp = client.post(
            "/api/v1/spending/imports",
            files={"file": ("test.csv", csv_content, "text/csv")},
            headers=_user_headers(),
        )
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = resp.json()
        assert data["success"] is False
        assert data["error_code"] == "FEATURE_DISABLED"

    def test_paper_trading_kill_switch_read_only_access_and_zero_side_effects(self):
        """When paper trading is disabled, read endpoints return 200 and no state changes."""
        from datetime import datetime, timezone

        repository = MemoryPaperTradingRepository()
        service = PaperTradingService(
            repository,
            FixedPaperQuotes(price=100.0),
            Settings(paper_trading_initial_cash=Decimal("5000.00"), paper_trading_fee_bps=10),
            clock=lambda: datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc),
            market_open=lambda _exchange, _now: True,
        )
        app.dependency_overrides[get_paper_trading_service] = lambda: service

        user_hdr = _user_headers(user_id=401)

        try:
            # 1. Initially check account
            acc_resp_before = client.get("/api/v1/paper/account", headers=user_hdr)
            assert acc_resp_before.status_code == status.HTTP_200_OK
            assert acc_resp_before.json()["data"]["cash_balance"] == "5000.00"
            assert acc_resp_before.json()["data"]["positions"] == []

            # 2. Disable write kill switch
            set_flag("FEATURE_PAPER_TRADING", False)

            # 3. Post order -> blocked 503
            order_payload = {
                "idempotency_key": "idem-killswitch-sideeffect-1",
                "instrument_id": "AAPL",
                "side": "BUY",
                "quantity": 10,
            }
            post_resp = client.post("/api/v1/paper/orders", json=order_payload, headers=user_hdr)
            assert post_resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            assert post_resp.json()["error_code"] == "FEATURE_DISABLED"

            # 4. Verify read-only endpoints remain fully functional with 200 OK
            acc_resp_after = client.get("/api/v1/paper/account", headers=user_hdr)
            assert acc_resp_after.status_code == status.HTTP_200_OK
            # Verify ZERO state mutation / side effects
            assert acc_resp_after.json()["data"]["cash_balance"] == "5000.00"
            assert acc_resp_after.json()["data"]["positions"] == []

            pos_resp = client.get("/api/v1/paper/positions", headers=user_hdr)
            assert pos_resp.status_code == status.HTTP_200_OK
            assert pos_resp.json()["data"] == []

            # Verify repository has 0 orders
            assert len(repository.list_orders("401", limit=10)) == 0
        finally:
            app.dependency_overrides.pop(get_paper_trading_service, None)

    def test_spending_import_kill_switch_read_only_access_and_zero_side_effects(self):
        """When spending import is disabled, read endpoints return 200 and no records added."""
        user_hdr = _user_headers(user_id=502)
        initial_txs = spending_repository.list_transactions("502")
        initial_count = len(initial_txs)

        # 1. Disable import kill switch
        set_flag("FEATURE_SPENDING_IMPORT", False)

        # 2. Post import -> blocked 503
        csv_content = b"date,amount,description\n2026-10-15,45.50,Test Groceries\n"
        resp = client.post(
            "/api/v1/spending/imports",
            files={"file": ("test.csv", csv_content, "text/csv")},
            headers=user_hdr,
        )
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert resp.json()["error_code"] == "FEATURE_DISABLED"

        # 3. Read endpoints remain operational (200 OK)
        tx_resp = client.get("/api/v1/spending/transactions", headers=user_hdr)
        assert tx_resp.status_code == status.HTTP_200_OK
        assert tx_resp.json()["success"] is True

        trend_resp = client.get("/api/v1/spending/trends", headers=user_hdr)
        assert trend_resp.status_code == status.HTTP_200_OK
        assert trend_resp.json()["success"] is True

        # 4. Verify ZERO new transactions added to repository
        assert len(spending_repository.list_transactions("502")) == initial_count


# ===========================================================================
# 7. Operational Audit Logging & Secret Leak Prevention Tests
# ===========================================================================
class TestAdminAuditLogging:
    """Validate audit logs for flag toggling and absence of sensitive tokens."""

    def test_flag_toggle_audit_logging_and_sanitization(self, caplog):
        """Audit log records admin user_id, flag transition, correlation_id without secrets."""
        from unittest.mock import patch

        from app.routers import ops_hardening

        admin_token = create_access_token(
            data={"sub": "admin@finex.test", "user_id": 888, "roles": ["admin"]}
        )
        headers = {
            "Authorization": f"Bearer {admin_token}",
            "X-Correlation-ID": "audit-trace-corr-999",
        }

        with patch.object(
            ops_hardening.logger, "info", wraps=ops_hardening.logger.info
        ) as spy_info:
            resp = client.post(
                "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle",
                params={"enabled": "false"},
                headers=headers,
            )
            assert resp.status_code == status.HTTP_200_OK

            # Toggle back to True
            resp2 = client.post(
                "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle",
                params={"enabled": "true"},
                headers=headers,
            )
            assert resp2.status_code == status.HTTP_200_OK

        # Collect audit log messages from spy calls and/or caplog records
        audit_messages: list[str] = []
        for call in spy_info.call_args_list:
            if call[0]:
                msg_format = call[0][0]
                args = call[0][1:]
                formatted = msg_format % args if args else msg_format
                if "AUDIT:" in formatted:
                    audit_messages.append(formatted)

        if not audit_messages:
            for r in caplog.records:
                if r.name == "app.routers.ops_hardening" and "AUDIT:" in r.getMessage():
                    audit_messages.append(r.getMessage())

        assert len(audit_messages) == 2

        # Check first record: True -> False
        rec1_msg = audit_messages[0]
        assert "FEATURE_AI_ASSISTANT" in rec1_msg
        assert "toggled from True to False" in rec1_msg
        assert "admin user_id=888" in rec1_msg
        assert "correlation_id=audit-trace-corr-999" in rec1_msg

        # Check second record: False -> True
        rec2_msg = audit_messages[1]
        assert "FEATURE_AI_ASSISTANT" in rec2_msg
        assert "toggled from False to True" in rec2_msg
        assert "admin user_id=888" in rec2_msg
        assert "correlation_id=audit-trace-corr-999" in rec2_msg

        # Security check: Ensure raw auth token or secret never leaks into logs
        all_captured_text = (
            " ".join(audit_messages) + " " + caplog.text + " " + str(spy_info.mock_calls)
        )
        assert admin_token not in all_captured_text
        assert "Bearer" not in all_captured_text
