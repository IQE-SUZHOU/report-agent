from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# User-level fallback config (dotenv format). Precedence: process env > local
# .env > ~/.ticket-adaptor > field defaults. The LAST file in the tuple wins, so
# the local .env is placed last and the user file acts as a fallback.
USER_CONFIG_FILE = Path.home() / ".ticket-adaptor"


class TicketAdapterSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(USER_CONFIG_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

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