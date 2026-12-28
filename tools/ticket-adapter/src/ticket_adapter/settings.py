from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class TicketAdapterSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ticket_platform: str = "plane"
    ticket_api_key: str | None = None
    ticket_base_url: str = ""
    ticket_default_state: str = "Backlog"

    plane_backend: Literal["mock", "http"] = "mock"
    plane_workspace_slug: str = "mock-workspace"
    plane_project_id: str = "mock-project"
    plane_project_identifier: str = "OPS"
    plane_web_url: str | None = None
    plane_mock_store: Path = Path("data/plane_mock.json")