import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from filelock import FileLock

from app.main import create_app


def test_restart_waits_for_previous_owner_to_release_storage(settings, provider):
    settings.prepare()
    lock_path = str(settings.storage_dir / ".instance.lock")
    owner = subprocess.Popen(
        [
            sys.executable,
            "-u",
            "-c",
            "import sys, time; from filelock import FileLock; "
            "lock = FileLock(sys.argv[1]); lock.acquire(timeout=0); "
            "print('ready', flush=True); time.sleep(1); lock.release()",
            lock_path,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert owner.stdout.readline().strip() == "ready"
        with TestClient(create_app(settings, provider=provider, migrate_database=False)) as client:
            assert client.get("/healthz").status_code == 200
        assert owner.wait(timeout=5) == 0
    finally:
        if owner.poll() is None:
            owner.terminate()
        owner.communicate(timeout=5)


def test_duplicate_backend_fails_without_interrupting_existing_owner(settings, provider):
    with TestClient(create_app(settings, provider=provider, migrate_database=False)) as first:
        with pytest.raises(RuntimeError, match="PAIS storage is in use"):
            with TestClient(create_app(settings, provider=provider, migrate_database=False)):
                pytest.fail("A second backend must not acquire the application lease")
        assert first.get("/healthz").status_code == 200


def test_failed_database_initialization_releases_storage_lease(settings, provider, monkeypatch):
    def fail_database(_):
        raise ValueError("Database initialization failed")

    monkeypatch.setattr("app.main.Database", fail_database)
    with pytest.raises(ValueError, match="Database initialization failed"):
        with TestClient(create_app(settings, provider=provider, migrate_database=False)):
            pytest.fail("Startup must fail when the database cannot initialize")

    with FileLock(str(settings.storage_dir / ".instance.lock"), timeout=0):
        pass
