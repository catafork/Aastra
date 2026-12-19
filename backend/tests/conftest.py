"""Pytest fixtures providing an isolated temp SQLite database and FastAPI TestClient."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aastra.config import Settings
from aastra.main import create_app


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Return a fresh isolated SQLite file path for each test."""
    return tmp_path / "test_aastra.db"


@pytest.fixture
def test_settings(temp_db_path: Path) -> Settings:
    """Create deterministic mock-mode settings bound to the temporary database."""
    return Settings(
        llm_provider="mock",
        llm_api_key="super-secret-do-not-leak",
        llm_model="gemini-2.5-flash",
        vision_model="gemini-2.5-flash",
        aastra_db_path=str(temp_db_path),
    )


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    """Create a FastAPI TestClient running lifespan hooks on the temp database."""
    app = create_app(settings=test_settings)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
