import json

import pytest

from ticket_adapter.cli import main
from ticket_adapter.settings import TicketAdapterSettings


@pytest.fixture
def cli(tmp_path):
    settings = TicketAdapterSettings(
        plane_backend="mock",
        plane_workspace_slug="ws",
        plane_project_id="proj-1",
        plane_project_identifier="OPS",
        plane_web_url="http://plane.test",
        plane_default_state="Backlog",
        plane_mock_store=tmp_path / "plane.json",
    )

    def run(*argv):
        return main(list(argv), settings=settings)

    return run


def _json_out(capsys):
    return json.loads(capsys.readouterr().out)


def test_cli_create_list_get_search_update_comment(tmp_path, cli, capsys):
    description = tmp_path / "desc.md"
    description.write_text("## Summary\n\nGPU reset hangs after suspend.", encoding="utf-8")

    code = cli(
        "issues",
        "create",
        "--title",
        "GPU reset fails with SMU timeout",
        "--description-file",
        str(description),
        "--priority",
        "high",
        "--labels",
        "report-agent,needs-review",
        "--json",
    )
    assert code == 0
    issue = _json_out(capsys)
    assert issue["identifier"] == "OPS-1"
    assert issue["priority"] == "high"
    assert issue["state_name"] == "Backlog"
    assert set(issue["label_names"]) == {"report-agent", "needs-review"}
    assert "<h2>Summary</h2>" in issue["description_html"]
    issue_id = issue["id"]

    assert cli("issues", "list", "--json") == 0
    listed = _json_out(capsys)
    assert [item["id"] for item in listed] == [issue_id]

    assert cli("issues", "get", issue_id, "--json") == 0
    assert _json_out(capsys)["name"] == "GPU reset fails with SMU timeout"

    assert cli("issues", "search", "GPU reset fails with SMU timeout", "--json") == 0
    assert _json_out(capsys)[0]["id"] == issue_id

    assert cli(
        "issues",
        "update",
        issue_id,
        "--title",
        "GPU reset times out in SMU",
        "--priority",
        "urgent",
        "--add-labels",
        "reviewed",
        "--remove-labels",
        "needs-review",
        "--json",
    ) == 0
    updated = _json_out(capsys)
    assert updated["name"] == "GPU reset times out in SMU"
    assert updated["priority"] == "urgent"
    assert updated["label_names"] == ["report-agent", "reviewed"]

    assert cli("issues", "comment", issue_id, "--body", "Observed again on build 42", "--json") == 0
    comment = _json_out(capsys)
    assert "Observed again" in comment["comment_html"]

    assert cli("issues", "comments", issue_id, "--json") == 0
    comments = _json_out(capsys)
    assert len(comments) == 1

    assert cli("labels", "ensure", "custom-a", "custom-b", "--json") == 0
    mapping = _json_out(capsys)
    assert set(mapping) == {"custom-a", "custom-b"}

    assert cli("labels", "list", "--json") == 0
    names = set(_json_out(capsys).values())
    assert {"report-agent", "reviewed", "custom-a"} <= names

    assert cli("states", "list", "--json") == 0
    assert [state["name"] for state in _json_out(capsys)][:2] == ["Backlog", "Todo"]

    assert cli("states", "resolve", "--group", "cancelled", "--json") == 0
    state = _json_out(capsys)
    assert state["name"] == "Cancelled" and state["id"] == "state-cancelled"


def test_cli_errors(cli, capsys):
    assert cli("issues", "get", "iss-missing") == 2
    assert "not found" in capsys.readouterr().err

    assert cli("issues", "update", "iss-missing") == 2
    assert "nothing to update" in capsys.readouterr().err

    assert cli("issues", "create", "--title", "   ") == 2
    assert "title" in capsys.readouterr().err

    assert cli("issues", "comment", "iss-x") == 2
    assert "provide exactly one" in capsys.readouterr().err
