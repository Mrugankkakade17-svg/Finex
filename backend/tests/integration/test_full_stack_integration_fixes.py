"""Regression tests covering FinEx full-stack integration fixes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.llm.deterministic_adapter import DeterministicFallbackAdapter
from app.config import database
from app.config.settings import AppEnv, Settings
from app.main import create_app
from app.ports.adapters.sqlite_local_application import SQLiteLocalApplicationStore
from app.ports.llm_provider import LLMProvider, LLMRequest, LLMResponse
from app.repositories.alert_repository import AlertRepository
from app.services.ai_service import AIService


def test_databricks_get_connection_fails_fast_when_unconfigured() -> None:
    with pytest.raises(ConnectionError, match="not configured"):
        database.get_connection()


def test_market_quotes_endpoint_returns_truthful_freshness_currency_and_errors() -> None:
    app = create_app(Settings(app_env=AppEnv.LOCAL))
    client = TestClient(app)

    aapl = client.get("/api/v1/market/quotes/AAPL")
    assert aapl.status_code == 200, aapl.text
    aapl_body = aapl.json()
    assert aapl_body["success"] is True
    assert aapl_body["data"]["symbol"] == "AAPL"
    assert aapl_body["data"]["currency"] == "USD"
    assert aapl_body["data"]["price"] > 0
    assert aapl_body["data"]["freshness"] in {"DELAYED", "CACHED", "END_OF_DAY"}
    assert aapl_body["meta"]["dataStatus"] != "LIVE"

    reliance = client.get("/api/v1/market/quotes/RELIANCE.NS")
    assert reliance.status_code == 200, reliance.text
    rel_data = reliance.json()["data"]
    assert rel_data["symbol"] == "RELIANCE.NS"
    assert rel_data["currency"] == "INR"
    assert rel_data["price"] > 0

    down = client.get("/api/v1/market/quotes/DOWN")
    assert down.status_code == 200, down.text
    down_data = down.json()["data"]
    assert down_data["freshness"] == "UNAVAILABLE"
    assert down_data["price"] is None

    unknown = client.get("/api/v1/market/quotes/UNKNOWNSYMBOL99")
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "SYMBOL_NOT_SUPPORTED"


def test_sqlite_sibling_alert_tables_do_not_corrupt_local_store_and_principal_resolves(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "integrated-local.sqlite3"
    settings = Settings(app_env=AppEnv.LOCAL, local_app_enabled=True, local_db_path=db_path)

    # First exercise AlertRepository (creates alerts, preferences, events & indexes).
    monkeypatch.setenv("APP_PERSISTENCE", "sqlite")
    monkeypatch.setenv("LOCAL_DB_PATH", str(db_path))
    alert_repo = AlertRepository(db_path=db_path)
    rules = alert_repo.list_rules("local-test-user")
    assert len(rules) >= 1

    # SQLiteLocalApplicationStore must accept sibling tables & indexes cleanly on shared db_path
    app = create_app(settings)
    client = TestClient(app)

    login = client.post("/api/v1/local-auth/mock-login", json={"alias": "learner-a"})
    assert login.status_code == 200, login.text
    token = login.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Simulate cold app.state.local_application_store=None on principal fallback path
    app.state.local_application_store = None
    alerts_resp = client.get("/api/v1/alerts/rules", headers=headers)
    assert alerts_resp.status_code == 200, alerts_resp.text
    assert alerts_resp.json()["success"] is True

    # Ensure SQLiteLocalApplicationStore still validates cleanly after alerts writes
    store = SQLiteLocalApplicationStore(db_path)
    session_resp = client.get("/api/v1/local-onboarding/state", headers=headers)
    assert session_resp.status_code == 200, session_resp.text
    assert store is not None


@pytest.mark.asyncio
async def test_ai_service_deterministic_and_paraphrased_responses_pass_grounding() -> None:
    offline_service = AIService(llm_provider=DeterministicFallbackAdapter())

    for query in (
        "What is market volatility?",
        "How does dollar-cost averaging work?",
        "Explain asset allocation and diversification",
    ):
        resp = await offline_service.generate_chat_response_async(query=query, user_id="u-1")
        assert resp.intent == "CONCEPT_EDUCATION", f"Unexpected refusal for: {query}"
        assert len(resp.citations) >= 1
        assert resp.safe_fallback_used is True

    class _ParaphraseLLM(LLMProvider):
        async def generate(self, request: LLMRequest) -> LLMResponse:
            return LLMResponse(
                output={
                    "intent": "CONCEPT_EDUCATION",
                    "answer_text": (
                        "Asset allocation is an investment strategy that helps investors balance "
                        "risk and reward across an investment horizon."
                    ),
                    "citations": ["chunk-edu-001"],
                    "limitations_disclaimer": "Educational insight only.",
                    "safe_fallback_used": False,
                },
                model="mock-paraphrase",
                prompt_id=request.prompt_id,
                prompt_version=request.prompt_version,
                retriever_version=None,
                citations=["chunk-edu-001"],
                fallback_used=False,
            )

    paraphrase_service = AIService(llm_provider=_ParaphraseLLM())
    paraphrase_resp = await paraphrase_service.generate_chat_response_async(
        query="Why use asset allocation?",
        user_id="u-1",
    )
    assert paraphrase_resp.intent == "CONCEPT_EDUCATION"
    assert paraphrase_resp.safe_fallback_used is False
    assert "investors" in paraphrase_resp.answer_text
