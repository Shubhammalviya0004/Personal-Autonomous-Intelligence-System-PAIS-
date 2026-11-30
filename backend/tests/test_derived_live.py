"""Opt-in real derived-store tests; fixtures never satisfy these checks."""

import os
import time
import pytest
from app.core.config import Settings
from conftest import register


@pytest.mark.skipif(os.getenv("PAIS_TEST_GRAPH") != "1", reason="Set PAIS_TEST_GRAPH=1 and start Neo4j")
def test_live_neo4j_sync_isolation_and_deletion(client, account, app):
    headers, first_user = account
    configured = Settings()
    app.state.settings.neo4j_uri = "bolt://localhost:7687"
    app.state.settings.neo4j_password = configured.neo4j_password
    derived = app.state.derived
    deadline = time.monotonic() + 45
    while True:
        try:
            derived.graph().verify_connectivity()
            break
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
    first = app.state.memory.create(
        first_user, "Preferred backend: FastAPI", subject="backend framework", memory_type="preference"
    )
    _, second_user = register(client, "graph-two@example.com")
    second = app.state.memory.create(
        second_user, "Preferred backend: Django", subject="backend framework", memory_type="preference"
    )
    assert derived.sync() == 2
    first_graph = derived.graph_search(first_user, "Which backend framework do I prefer?")
    assert {r["memory_id"] for r in first_graph["relationships"]} == {first["id"]}
    assert {
        r["memory_id"] for r in derived.graph_search(second_user, "backend framework")["relationships"]
    } == {second["id"]}
    app.state.memory.delete(first_user, first["id"])
    assert derived.sync() == 1
    assert derived.graph_search(first_user, "backend framework")["relationships"] == []
    records, _, _ = derived.graph().execute_query("MATCH (e:EntityRef {user_id:$u}) RETURN e", u=first_user)
    assert not records
    app.state.memory.delete(second_user, second["id"])
    derived.sync()


@pytest.mark.skipif(
    os.getenv("PAIS_TEST_SEMANTIC") != "1",
    reason="Set PAIS_TEST_SEMANTIC=1 with Chroma and local embedding model installed",
)
def test_live_chroma_local_embeddings_isolation_and_deletion(client, account, app, tmp_path):
    _, first_user = account
    app.state.settings.enable_semantic = True
    app.state.settings.chroma_path = tmp_path / "chroma"
    derived = app.state.derived
    first = app.state.memory.create(
        first_user, "I build server applications with the FastAPI framework.", subject="backend framework"
    )
    _, second_user = register(client, "semantic-two@example.com")
    app.state.memory.create(second_user, "I use Django for server applications.", subject="backend framework")
    assert derived.sync() == 2
    semantic = derived.semantic_search(first_user, "preferred web backend", 5)
    assert set(semantic) == {first["id"]}
    assert derived.collection().count() == 2
    app.state.memory.correct(first_user, first["id"], "I build server applications with Flask.")
    assert derived.sync() == 1
    assert {m["id"] for m in app.state.memory.search(first_user, "web framework")} == {first["id"]}
    app.state.memory.delete(first_user, first["id"])
    assert app.state.memory.search(first_user, "web framework") == []
    assert derived.sync() == 1
    assert derived.collection().count() == 1
