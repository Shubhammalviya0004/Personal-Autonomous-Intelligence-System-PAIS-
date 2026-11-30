from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import create_app
from app.database.models import LLMUsage
from conftest import register


def test_authentication_and_refresh_rotation(client, account):
    headers, _ = account
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.get("/api/tasks").status_code == 401
    old_refresh = client.cookies.get("pais_refresh")
    assert client.post("/api/auth/refresh").status_code == 403
    rotated = client.post("/api/auth/refresh", headers={"X-PAIS-CSRF": "1"})
    assert rotated.status_code == 200
    assert old_refresh != client.cookies.get("pais_refresh")
    client.cookies.set("pais_refresh", old_refresh)
    assert client.post("/api/auth/refresh", headers={"X-PAIS-CSRF": "1"}).status_code == 401
    assert "password_hash" not in client.get("/api/auth/me", headers=headers).text


def test_bad_credentials(client, account):
    response = client.post(
        "/api/auth/login", json={"email": "one@example.com", "password": "incorrect-password"}
    )
    assert response.status_code == 401
    assert (
        client.post("/api/auth/register", json={"email": "two@example.com", "password": "short"}).status_code
        == 422
    )


def test_chat_persistence_idempotency_and_context(client, account, provider, app):
    headers, _ = account
    conversation = client.post("/api/conversations", headers=headers, json={}).json()
    body = {
        "conversation_id": conversation["id"],
        "message": "My preferred backend framework is FastAPI.",
        "idempotency_key": str(uuid4()),
    }
    response = client.post("/api/chat/stream", headers=headers, json=body)
    assert response.status_code == 200
    assert "event: task_started" in response.text and "event: completed" in response.text
    assert "reasoning_content" not in response.text
    replay = client.post("/api/chat/stream", headers=headers, json=body)
    assert replay.headers["X-Task-ID"] == response.headers["X-Task-ID"]
    assert len(provider.calls) == 1
    history = client.get("/api/conversations/" + conversation["id"], headers=headers).json()
    assert len(history["messages"]) == 2
    memory = client.get("/api/memories", headers=headers).json()[0]
    assert "FastAPI" in memory["content"]
    second = client.post("/api/conversations", headers=headers, json={}).json()
    client.post(
        "/api/chat/stream",
        headers=headers,
        json={
            **body,
            "conversation_id": second["id"],
            "message": "Which backend framework do I prefer?",
            "idempotency_key": str(uuid4()),
        },
    )
    system = provider.calls[-1]["messages"][0]["content"]
    assert "FastAPI" in system and memory["source_id"] in system
    assert (
        client.post("/api/chat/stream", headers=headers, json={**body, "message": "different"}).status_code
        == 409
    )
    with app.state.db.session() as session:
        assert session.scalar(select(LLMUsage)).provider_usage_reported


def test_two_users_are_isolated(client, account):
    first, _ = account
    conversation = client.post("/api/conversations", headers=first, json={}).json()
    memory = client.post("/api/memories", headers=first, json={"content": "Private knowledge"}).json()
    project = client.post("/api/projects", headers=first, json={"name": "Private project"}).json()
    body = {"conversation_id": conversation["id"], "message": "hello", "idempotency_key": str(uuid4())}
    response = client.post("/api/chat/stream", headers=first, json=body)
    task_id = response.headers["X-Task-ID"]
    second, _ = register(client, "two@example.com")
    for path in [
        "/conversations/" + conversation["id"],
        "/projects/" + project["id"],
        "/tasks/" + task_id,
        "/tasks/" + task_id + "/events",
    ]:
        assert client.get("/api" + path, headers=second).status_code == 404
    assert (
        client.patch("/api/memories/" + memory["id"], headers=second, json={"content": "steal"}).status_code
        == 404
    )
    assert client.get("/api/conversations", headers=second).json() == []
    assert client.get("/api/memories", headers=second).json() == []
    assert (
        client.post(
            "/api/chat/stream", headers=second, json={**body, "idempotency_key": str(uuid4())}
        ).status_code
        == 404
    )
    assert client.post("/api/tasks/" + task_id + "/cancel", headers=second).status_code == 404


def test_small_task_budget_stops_before_provider(client, account, provider):
    headers, _ = account
    conversation = client.post("/api/conversations", headers=headers, json={}).json()
    response = client.post(
        "/api/chat/stream",
        headers=headers,
        json={
            "conversation_id": conversation["id"],
            "message": "Solve a very complex problem",
            "token_budget": 64,
            "idempotency_key": str(uuid4()),
        },
    )
    assert "budget_exhausted" in response.text
    assert provider.calls == []


def test_model_policy_no_silent_pro(client, account, provider):
    headers, _ = account
    conversation = client.post("/api/conversations", headers=headers, json={}).json()
    response = client.post(
        "/api/chat/stream",
        headers=headers,
        json={
            "conversation_id": conversation["id"],
            "message": "hello",
            "reasoning": True,
            "idempotency_key": str(uuid4()),
        },
    )
    assert response.status_code == 403 and not provider.calls
    assert "api_key" not in client.get("/api/settings", headers=headers).text


def test_restart_persists_history_and_checkpoints(settings, provider):
    app = create_app(settings, provider=provider, migrate_database=False)
    with TestClient(app) as client:
        headers, _ = register(client)
        conversation = client.post("/api/conversations", headers=headers, json={}).json()
        response = client.post(
            "/api/chat/stream",
            headers=headers,
            json={
                "conversation_id": conversation["id"],
                "message": "persist this",
                "idempotency_key": str(uuid4()),
            },
        )
        task_id = response.headers["X-Task-ID"]
    with TestClient(create_app(settings, provider=provider, migrate_database=False)) as client:
        assert (
            len(client.get("/api/conversations/" + conversation["id"], headers=headers).json()["messages"])
            == 2
        )
        assert client.get("/api/tasks/" + task_id, headers=headers).json()["status"] == "completed"
        import sqlite3

        with sqlite3.connect(settings.storage_dir / "checkpoints.db") as database:
            assert (
                database.execute("SELECT count(*) FROM checkpoints WHERE thread_id=?", (task_id,)).fetchone()[
                    0
                ]
                > 0
            )


def test_request_limit_and_refresh_origin(client, account):
    headers, _ = account
    assert client.post("/api/memories", headers=headers, content="x" * 1_000_001).status_code == 413
    assert (
        client.post(
            "/api/auth/refresh", headers={"X-PAIS-CSRF": "1", "Origin": "https://evil.example"}
        ).status_code
        == 403
    )
