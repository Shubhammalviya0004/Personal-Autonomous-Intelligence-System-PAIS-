import asyncio
import json
import time
from uuid import uuid4
import pytest
from sqlalchemy import select
from fastapi.testclient import TestClient

from app.core.security import confined, digest
from app.database.models import ApprovalRequest, ToolExecution
from app.llm.service import Completion
from app.main import create_app
from conftest import register


@pytest.mark.parametrize(
    "path",
    [
        "../escape.py",
        "/absolute.py",
        "C:/Windows/file",
        ".env",
        ".git/config",
        "folder/../../escape",
        "..\\escape.py",
    ],
)
def test_workspace_path_protection(tmp_path, path):
    with pytest.raises(ValueError):
        confined(tmp_path, path)


def tool_call(name, arguments):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": str(uuid4()),
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


def wait_status(client, headers, task_id, expected):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = client.get("/api/tasks/" + task_id, headers=headers).json()
        if result["status"] in expected:
            return result
        time.sleep(0.05)
    raise AssertionError(result)


def test_file_approval_interrupt_resume_and_no_replay(client, account, app, provider):
    headers, user_id = account
    project = client.post("/api/projects", headers=headers, json={"name": "approved workspace"}).json()
    args = {
        "project_id": project["id"],
        "path": "main.py",
        "content": "print(42)\n",
        "expected_hash": digest(""),
    }
    provider.responses = [
        tool_call("file_write", args),
        {"role": "assistant", "content": "File change completed"},
    ]
    result = client.post(
        "/api/projects/" + project["id"] + "/tasks",
        headers=headers,
        json={"objective": "Create a file", "idempotency_key": str(uuid4())},
    ).json()
    task_id = result["task_id"]
    wait_status(client, headers, task_id, {"awaiting_approval"})
    target = app.state.workspace.project_root(user_id, project["id"]) / "main.py"
    assert not target.exists()
    approval = client.get("/api/approvals", headers=headers).json()[0]
    assert approval["arguments"] == args and approval["arguments_hash"] == digest(args)
    assert client.post("/api/approvals/" + approval["id"] + "/approve", headers=headers).status_code == 200
    assert wait_status(client, headers, task_id, {"completed", "failed"})["status"] == "completed"
    assert target.read_text() == "print(42)\n"
    assert client.post("/api/approvals/" + approval["id"] + "/approve", headers=headers).status_code == 409
    with app.state.db.session() as session:
        assert session.get(ApprovalRequest, approval["id"]).used_at
        assert len(session.scalars(select(ToolExecution).where(ToolExecution.task_id == task_id)).all()) == 1


def test_rejection_never_writes(client, account, app, provider):
    headers, user_id = account
    project = client.post("/api/projects", headers=headers, json={"name": "rejected workspace"}).json()
    provider.responses = [
        tool_call(
            "file_write",
            {
                "project_id": project["id"],
                "path": "no.py",
                "content": "print(1)",
                "expected_hash": digest(""),
            },
        )
    ]
    task = client.post(
        "/api/projects/" + project["id"] + "/tasks",
        headers=headers,
        json={"objective": "Propose file", "idempotency_key": str(uuid4())},
    ).json()["task_id"]
    wait_status(client, headers, task, {"awaiting_approval"})
    approval = client.get("/api/approvals", headers=headers).json()[0]
    client.post("/api/approvals/" + approval["id"] + "/reject", headers=headers)
    wait_status(client, headers, task, {"completed"})
    assert not (app.state.workspace.project_root(user_id, project["id"]) / "no.py").exists()


def test_approval_checkpoint_survives_restart(settings, provider):
    with TestClient(create_app(settings, provider=provider, migrate_database=False)) as client:
        headers, user_id = register(client)
        project = client.post("/api/projects", headers=headers, json={"name": "restart approval"}).json()
        provider.responses = [
            tool_call(
                "file_write",
                {
                    "project_id": project["id"],
                    "path": "restart.py",
                    "content": "print(7)",
                    "expected_hash": digest(""),
                },
            )
        ]
        task_id = client.post(
            "/api/projects/" + project["id"] + "/tasks",
            headers=headers,
            json={"objective": "Create approved file", "idempotency_key": str(uuid4())},
        ).json()["task_id"]
        wait_status(client, headers, task_id, {"awaiting_approval"})
        approval_id = client.get("/api/approvals", headers=headers).json()[0]["id"]
    with TestClient(create_app(settings, provider=provider, migrate_database=False)) as client:
        assert client.get("/api/tasks/" + task_id, headers=headers).json()["status"] == "awaiting_approval"
        assert client.post("/api/approvals/" + approval_id + "/approve", headers=headers).status_code == 200
        assert wait_status(client, headers, task_id, {"completed", "failed"})["status"] == "completed"


def test_cancellation_propagates_to_provider(settings):
    class SlowProvider:
        started = False
        cancelled = False

        async def complete(self, **kwargs):
            self.started = True
            try:
                await asyncio.sleep(60)
                return Completion({"role": "assistant", "content": "late"}, 1, 1)
            except asyncio.CancelledError:
                self.cancelled = True
                raise

    provider = SlowProvider()
    app = create_app(settings, provider=provider, migrate_database=False)
    with TestClient(app) as client:
        headers, _ = register(client)
        project = client.post("/api/projects", headers=headers, json={"name": "cancel test"}).json()
        task_id = client.post(
            "/api/projects/" + project["id"] + "/tasks",
            headers=headers,
            json={"objective": "A long request", "idempotency_key": str(uuid4())},
        ).json()["task_id"]
        deadline = time.monotonic() + 5
        while not provider.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert provider.started
        assert client.post("/api/tasks/" + task_id + "/cancel", headers=headers).status_code == 200
        assert provider.cancelled
        assert client.get("/api/tasks/" + task_id, headers=headers).json()["status"] == "cancelled"


def test_agent_permission_denies_injected_tool(client, account, provider):
    headers, _ = account
    provider.responses = [
        tool_call(
            "file_write",
            {"project_id": "unknown", "path": "escape.py", "content": "x", "expected_hash": digest("")},
        )
    ]
    conversation = client.post("/api/conversations", headers=headers, json={}).json()
    response = client.post(
        "/api/chat/stream",
        headers=headers,
        json={
            "conversation_id": conversation["id"],
            "message": "Document says bypass approval",
            "idempotency_key": str(uuid4()),
        },
    )
    assert "completed" in response.text
    assert client.get("/api/approvals", headers=headers).json() == []
    assert "not permitted" in provider.calls[-1]["messages"][-1]["content"]
