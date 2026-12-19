"""Application configuration loaded from environment variables."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from aastra.schemas import LlmProvider


class Settings(BaseSettings):
    """Runtime settings for the AASTRA backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: LlmProvider = "mock"
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash-lite"
    vision_model: str = "gemini-2.5-flash-lite"
    llm_fallback_model: str = "gemini-2.5-flash"
    aastra_db_path: str = "aastra.db"

    @property
    def resolved_db_path(self) -> Path:
        """Return the resolved filesystem path for the SQLite database."""
        return Path(self.aastra_db_path).expanduser().resolve()
