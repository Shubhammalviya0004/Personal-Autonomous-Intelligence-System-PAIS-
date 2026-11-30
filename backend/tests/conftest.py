import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import Settings
from app.llm.service import Completion


class RecordingProvider:
    """Injected test double only; never selected by application configuration."""

    def __init__(self):
        self.calls = []
        self.responses = []

    async def complete(self, **kwargs):
        self.calls.append(kwargs)
        if self.responses:
            message = self.responses.pop(0)
        else:
            message = {"role": "assistant", "content": "Test provider completed"}
        return Completion(message, 100, 20)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        storage_dir=tmp_path / "storage",
        workspace_dir=tmp_path / "workspace",
        database_url="sqlite:///" + (tmp_path / "pais.db").as_posix(),
        enable_scheduler=False,
        jwt_secret="a-test-secret-with-at-least-32-characters",
        max_input_tokens=24000,
        task_token_budget=40000,
    )


@pytest.fixture
def provider():
    return RecordingProvider()


@pytest.fixture
def app(settings, provider):
    return create_app(settings, provider=provider, migrate_database=False)


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client


def register(client, email="one@example.com"):
    response = client.post("/api/auth/register", json={"email": email, "password": "a-long-test-password"})
    assert response.status_code == 201, response.text
    data = response.json()
    return {"Authorization": "Bearer " + data["access_token"]}, data["user"]["id"]


@pytest.fixture
def account(client):
    return register(client)
