from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_mode: Literal["auto", "mock", "openai"] = "auto"
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.0
    llm_extra_body: dict[str, Any] | None = None

    ticket_platform: str = "plane"
    ticket_api_key: str | None = None
    ticket_base_url: str = ""
    ticket_default_state: str = "Backlog"

    plane_backend: Literal["mock", "http"] = "mock"
    plane_workspace_slug: str = "mock-workspace"
    plane_project_id: str = "mock-project"
    plane_project_identifier: str = "OPS"
    plane_web_url: str | None = None
    plane_mock_store: Path = PROJECT_ROOT / "data" / "plane_mock.json"

    db_path: Path = PROJECT_ROOT / "data" / "report_agent.db"

    agent_label: str = "report-agent"
    agent_source_label: str = "source:agent"
    review_pending_label: str = "needs-review"
    review_approved_label: str = "reviewed"
    review_rejected_label: str = "review-rejected"
    dedupe_similarity_threshold: float = 0.82

    def resolved_llm_mode(self) -> Literal["mock", "openai"]:
        if self.llm_mode == "auto":
            return "openai" if self.openai_api_key else "mock"
        return self.llm_mode

    def managed_labels(self) -> set[str]:
        return {
            self.agent_label.casefold(),
            self.agent_source_label.casefold(),
            self.review_pending_label.casefold(),
            self.review_approved_label.casefold(),
            self.review_rejected_label.casefold(),
        }
