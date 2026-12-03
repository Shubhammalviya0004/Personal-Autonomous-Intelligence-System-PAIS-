from pathlib import Path

import pytest

from app.core.config import PROJECT_ROOT, Settings


def test_configuration_and_account_database_do_not_depend_on_working_directory(tmp_path, monkeypatch):
    original = Settings()
    (tmp_path / ".env").write_text("PAIS_DATABASE_URL=sqlite:///wrong-account-database.db\n")
    monkeypatch.chdir(tmp_path)

    settings = Settings()

    assert settings.database_url == original.database_url
    assert settings.storage_dir == original.storage_dir
    assert settings.workspace_dir == original.workspace_dir
    assert settings.chroma_path == original.chroma_path


def test_relative_runtime_paths_resolve_from_project_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///./storage/pais.db",
        storage_dir="storage",
        workspace_dir="workspace",
        chroma_path="storage/chroma",
    )

    assert settings.database_url == "sqlite:///" + (PROJECT_ROOT / "storage/pais.db").as_posix()
    assert settings.storage_dir == PROJECT_ROOT / "storage"
    assert settings.workspace_dir == PROJECT_ROOT / "workspace"
    assert settings.chroma_path == PROJECT_ROOT / "storage/chroma"


@pytest.mark.parametrize("url", ["sqlite:///:memory:", "postgresql+psycopg://localhost/pais"])
def test_non_file_databases_are_preserved(url):
    assert Settings(_env_file=None, database_url=url).database_url == url


def test_absolute_runtime_paths_are_preserved(tmp_path):
    database = "sqlite:///" + (tmp_path / "pais.db").as_posix()
    settings = Settings(
        _env_file=None,
        database_url=database,
        storage_dir=tmp_path / "storage",
        workspace_dir=tmp_path / "workspace",
        chroma_path=tmp_path / "chroma",
    )

    assert settings.database_url == database
    assert settings.storage_dir == Path(tmp_path / "storage")
    assert settings.workspace_dir == Path(tmp_path / "workspace")
    assert settings.chroma_path == Path(tmp_path / "chroma")
