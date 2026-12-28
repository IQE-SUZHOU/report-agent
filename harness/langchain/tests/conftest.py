from pathlib import Path

import pytest

from report_agent.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "examples"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        llm_mode="mock",
        plane_backend="mock",
        plane_workspace_slug="test-ws",
        plane_project_id="test-project",
        plane_project_identifier="TST",
        plane_web_url="http://plane.test",
        ticket_default_state="Backlog",
        plane_mock_store=tmp_path / "plane_mock.json",
        db_path=tmp_path / "report_agent.db",
        dedupe_similarity_threshold=0.82,
    )
