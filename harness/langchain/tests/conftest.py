from pathlib import Path

import pytest

from report_agent.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "examples"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    # The ticket-adapter loads its own config from process env (env > .env >
    # ~/.ticket-adaptor). Pin those vars to tmp values so each test is isolated.
    monkeypatch.setenv("TICKET_PLATFORM", "plane")
    monkeypatch.setenv("PLANE_BACKEND", "mock")
    monkeypatch.setenv("PLANE_WORKSPACE_SLUG", "test-ws")
    monkeypatch.setenv("PLANE_PROJECT_ID", "test-project")
    monkeypatch.setenv("PLANE_PROJECT_IDENTIFIER", "TST")
    monkeypatch.setenv("PLANE_WEB_URL", "http://plane.test")
    monkeypatch.setenv("TICKET_DEFAULT_STATE", "Backlog")
    monkeypatch.setenv("PLANE_MOCK_STORE", str(tmp_path / "plane_mock.json"))
    return Settings(
        llm_mode="mock",
        db_path=tmp_path / "report_agent.db",
        dedupe_similarity_threshold=0.82,
    )