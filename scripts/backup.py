"""Consistent local SQLite backup; run with the application stopped for a full recovery set."""

import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from filelock import FileLock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings  # noqa: E402


def backup(settings, destination):
    if not settings.database_url.startswith("sqlite:///"):
        raise ValueError("Use pg_dump for PostgreSQL")
    settings.prepare()
    destination = Path(destination).resolve()
    storage, workspace = settings.storage_dir.resolve(), settings.workspace_dir.resolve()
    if destination.is_relative_to(storage) or destination.is_relative_to(workspace):
        raise ValueError("Backup destination must be outside runtime storage and workspace")
    with FileLock(str(storage / ".instance.lock"), timeout=0):
        destination.mkdir(parents=True, exist_ok=False)
        database = Path(settings.database_url.removeprefix("sqlite:///")).resolve()
        for source, name in [(database, "pais.db"), (storage / "checkpoints.db", "checkpoints.db")]:
            if source.is_file():
                with sqlite3.connect(source) as original, sqlite3.connect(destination / name) as copied:
                    original.backup(copied)
        for name in ["artifacts", "uploads"]:
            if (storage / name).is_dir():
                shutil.copytree(storage / name, destination / name)
        if workspace.is_dir():
            shutil.copytree(workspace, destination / "workspace")
        if (storage / ".jwt-secret").is_file():
            shutil.copy2(storage / ".jwt-secret", destination / ".jwt-secret")
        (destination / "manifest.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "database": "pais.db",
                    "derived_stores": "Rebuild Chroma and Neo4j from authoritative SQL/outbox after restore",
                },
                indent=2,
            )
        )
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination")
    args = parser.parse_args()
    print(backup(Settings(), args.destination))
