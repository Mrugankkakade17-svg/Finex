from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.principal import Principal, get_current_principal
from app.repositories.ai_conversation_repository import AIConversationRepository
from app.routers.ai_assistant import router
from app.services.ai_service import ai_service


def test_chat_persists_and_lists_owner_scoped_conversation(tmp_path):
    previous_repository = ai_service.conversation_repo
    ai_service.conversation_repo = AIConversationRepository(tmp_path / "conversations.sqlite3")
    current_user = {"id": "user-a"}
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_principal] = lambda: Principal(user_id=current_user["id"])
    client = TestClient(app)
    try:
        created = client.post("/api/v1/ai/chat", json={"message": "Explain diversification"})
        assert created.status_code == 200
        response = created.json()["data"]
        conversation_id = response["conversation_id"]

        listed = client.get("/api/v1/ai/conversations")
        assert listed.status_code == 200
        summary = listed.json()["data"][0]
        assert summary["conversation_id"] == conversation_id
        assert summary["message_count"] == 2
        assert summary["title"] == "Explain diversification"

        continued = client.post(
            "/api/v1/ai/chat",
            json={"message": "And what about risk?", "conversation_id": conversation_id},
        )
        assert continued.status_code == 200

        detail = client.get(f"/api/v1/ai/conversations/{conversation_id}")
        assert detail.status_code == 200
        messages = detail.json()["data"]["messages"]
        assert [message["role"] for message in messages] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]
        assert messages[0]["content"] == "Explain diversification"
        assert messages[1]["metadata"]["intent"] == "CONCEPT_EDUCATION"
        assert messages[2]["content"] == "And what about risk?"

        current_user["id"] = "user-b"
        assert client.get("/api/v1/ai/conversations").json()["data"] == []
        assert client.get(f"/api/v1/ai/conversations/{conversation_id}").status_code == 404
    finally:
        client.close()
        app.dependency_overrides.clear()
        ai_service.conversation_repo = previous_repository


def test_conversation_history_requires_authentication():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/api/v1/ai/conversations").status_code == 401
