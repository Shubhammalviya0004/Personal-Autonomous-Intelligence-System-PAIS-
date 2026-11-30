import json
import sqlite3
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import create_app
from app.database.models import SyncOutbox, ScheduledJob, Task
from conftest import register


def test_default_budget_can_complete_simple_chat(settings, provider):
    settings.task_token_budget = 12000
    settings.max_input_tokens = 16000
    with TestClient(create_app(settings, provider=provider, migrate_database=False)) as client:
        headers, _ = register(client)
        conversation = client.post("/api/conversations", headers=headers, json={}).json()
        result = client.post(
            "/api/chat/stream",
            headers=headers,
            json={
                "conversation_id": conversation["id"],
                "message": "Hello",
                "idempotency_key": "default-budget-key",
            },
        )
        assert '"status": "completed"' in result.text, result.text
        assert len(provider.calls) == 1


def test_daily_application_budget_denies_provider(client, account, app, provider):
    headers, _ = account
    app.state.settings.daily_budget_usd = 0.000001
    conversation = client.post("/api/conversations", headers=headers, json={}).json()
    result = client.post(
        "/api/chat/stream",
        headers=headers,
        json={
            "conversation_id": conversation["id"],
            "message": "Hello",
            "idempotency_key": "tiny-spend-budget",
        },
    )
    assert "spending budget exhausted" in result.text
    assert not provider.calls


def test_semantic_outbox_contract_retry_and_authoritative_filter(client, account, app):
    headers, user_id = account

    class Array:
        def tolist(self):
            return [[0.1, 0.2]]

    class Encoder:
        def encode(self, texts):
            return Array()

    class Collection:
        fail = True
        identifiers = []
        filters = []

        def upsert(self, **kwargs):
            if self.fail:
                raise ConnectionError("injected fixture failure")
            self.identifiers += kwargs["ids"]

        def delete(self, **kwargs):
            self.identifiers = [i for i in self.identifiers if i not in kwargs["ids"]]

        def query(self, **kwargs):
            self.filters.append(kwargs["where"])
            return {
                "ids": [self.identifiers + ["foreign-or-deleted-id"]],
                "distances": [[0.1] * (len(self.identifiers) + 1)],
            }

    collection = Collection()
    derived = app.state.derived
    derived._collection, derived._encoder = collection, Encoder()
    app.state.settings.enable_semantic = True
    memory = app.state.memory.create(user_id, "Verified retrieval fact")
    assert derived.sync() == 0
    with app.state.db.session() as session:
        job = session.scalar(select(SyncOutbox))
        assert job.status == "pending" and job.attempts == 1 and job.last_error == "ConnectionError"
    collection.fail = False
    assert derived.sync() == 1
    retrieved = app.state.memory.search(user_id, "retrieval")
    assert [m["id"] for m in retrieved] == [memory["id"]]
    assert collection.filters[-1] == {"user_id": user_id}
    app.state.memory.delete(user_id, memory["id"])
    assert app.state.memory.search(user_id, "retrieval") == []
    assert derived.sync() == 1
    assert collection.identifiers == []


def test_graph_contract_scopes_every_query(client, account, app):
    _, user_id = account

    class Driver:
        calls = []

        def execute_query(self, query, **parameters):
            self.calls.append((query, parameters))
            return ([{"memory_id": "not-owned", "entity": "foreign", "relation": "PREFERS"}], None, None)

        def close(self):
            pass

    driver = Driver()
    app.state.settings.neo4j_uri = "bolt://fixture-only"
    app.state.derived._graph = driver
    app.state.memory.create(
        user_id, "Preferred backend: FastAPI", subject="backend", memory_type="preference"
    )
    assert app.state.derived.sync() == 1
    assert app.state.derived.graph_search(user_id, "backend")["relationships"] == []
    assert all(parameters["u"] == user_id for _, parameters in driver.calls)


@pytest.mark.asyncio
async def test_scheduler_deduplicates_due_job(client, account, app):
    from app.database.models import now

    _, user_id = account
    with app.state.db.session() as session:
        job = ScheduledJob(user_id=user_id, objective="Review goals", interval_minutes=60, next_run_at=now())
        session.add(job)
    launched = []
    original = app.state.manager.launch

    async def launch(identifier):
        launched.append(identifier)

    app.state.manager.launch = launch
    try:
        await app.state.scheduler.tick()
        await app.state.scheduler.tick()
    finally:
        app.state.manager.launch = original
    assert len(launched) == 1
    with app.state.db.session() as session:
        assert len(session.scalars(select(Task)).all()) == 1


def test_backup_uses_sqlite_api_and_application_lease(settings, tmp_path):
    import importlib.util

    module_path = Path(__file__).resolve().parents[2] / "scripts" / "backup.py"
    spec = importlib.util.spec_from_file_location("pais_backup", module_path)
    backup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backup)
    settings.prepare()
    database_path = settings.database_url.removeprefix("sqlite:///")
    with sqlite3.connect(database_path) as connection:
        connection.execute("CREATE TABLE backup_evidence (content TEXT)")
        connection.execute("INSERT INTO backup_evidence VALUES ('actual persisted data')")
    destination = backup.backup(settings, tmp_path / "backup")
    with sqlite3.connect(destination / "pais.db") as connection:
        assert (
            connection.execute("SELECT content FROM backup_evidence").fetchone()[0] == "actual persisted data"
        )
    assert json.loads((destination / "manifest.json").read_text())["version"] == 1
    with pytest.raises(FileExistsError):
        backup.backup(settings, destination)
