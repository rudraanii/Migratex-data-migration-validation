"""Shared isolation fixtures for MigrateX database and API test suites."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

from fastapi.testclient import TestClient
import pytest

from src.api.main import create_app
from src.database.connection import DatabaseManager


@pytest.fixture
def isolated_db_manager(tmp_path: Path) -> Iterator[DatabaseManager]:
    """Provide isolated SQLite legacy, modern, and metadata DBs per test."""
    manager = DatabaseManager(
        legacy_url=f"sqlite:///{(tmp_path / 'legacy.sqlite').as_posix()}",
        modern_url=f"sqlite:///{(tmp_path / 'modern.sqlite').as_posix()}",
        metadata_url=f"sqlite:///{(tmp_path / 'metadata.sqlite').as_posix()}",
    )
    manager.create_all_tables()
    try:
        yield manager
    finally:
        manager.dispose()


@pytest.fixture
def api_client(isolated_db_manager: DatabaseManager) -> Iterator[TestClient]:
    """Provide an HTTPX/FastAPI TestClient backed by isolated databases."""
    app = create_app(db_manager=isolated_db_manager)
    with TestClient(app) as client:
        yield client
