"""Run against a temporary local Compose project, never against a production database."""

import secrets
from uuid import uuid4
import httpx


def main():
    with httpx.Client(base_url="http://127.0.0.1:8080", timeout=30) as client:
        assert client.get("/healthz").json()["status"] == "ok"
        page = client.get("/")
        assert page.status_code == 200 and "PAIS" in page.text
        response = client.post(
            "/api/auth/register",
            json={"email": f"smoke-{uuid4().hex}@example.invalid", "password": secrets.token_urlsafe(24)},
        )
        assert response.status_code == 201, response.text
        headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        rotated = client.post(
            "/api/auth/refresh", headers={"X-PAIS-CSRF": "1", "Origin": "http://127.0.0.1:8080"}
        )
        assert rotated.status_code == 200, rotated.text
        memory = client.post(
            "/api/memories",
            headers=headers,
            json={"content": "Compose smoke-test evidence", "memory_type": "semantic"},
        )
        assert memory.status_code == 201, memory.text
        memory_id = memory.json()["id"]
        matches = client.post("/api/memories/search", headers=headers, json={"query": "Compose evidence"})
        assert matches.status_code == 200 and matches.json()[0]["id"] == memory_id
        project = client.post("/api/projects", headers=headers, json={"name": "Temporary smoke project"})
        assert project.status_code == 201, project.text
        assert client.delete("/api/memories/" + memory_id, headers=headers).status_code == 200
        assert client.get("/api/memories", headers=headers).json() == []
        print(
            "Linux Compose smoke passed: frontend, backend, migrations, registration, refresh/CSRF, owned memory CRUD/search and projects."
        )


if __name__ == "__main__":
    main()
