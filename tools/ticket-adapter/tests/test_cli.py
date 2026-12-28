import json

import pytest

from ticket_adapter.cli import main
from ticket_adapter.settings import TicketAdapterSettings


@pytest.fixture
def cli(tmp_path):
    settings = TicketAdapterSettings(
        ticket_platform="plane",
        plane_backend="mock",
        plane_workspace_slug="ws",
        plane_project_id="proj-1",
        plane_project_identifier="OPS",
        plane_web_url="http://plane.test",
        ticket_default_state="Backlog",
        plane_mock_store=tmp_path / "plane.json",
    )

    def run(*argv):
        return main(list(argv), settings=settings)

    return run


def _json_out(capsys):
    return json.loads(capsys.readouterr().out)


def test_cli_projects_list(cli, capsys):
    assert cli("projects", "list", "--json") == 0
    projects = _json_out(capsys)
    assert projects == [
        {"id": "proj-1", "key": "OPS", "name": "OPS", "url": "http://plane.test/ws/projects/proj-1"}
    ]


def test_cli_create_list_get_search_update_comment(cli, capsys, tmp_path):
    description = tmp_path / "desc.md"
    description.write_text("## Summary\n\nGPU reset hangs after suspend.", encoding="utf-8")

    code = cli(
        "tickets",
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
    ticket = _json_out(capsys)
    assert ticket["key"] == "OPS-1"
    assert ticket["priority"] == "high"
    assert ticket["state"] == "Backlog"
    assert set(ticket["labels"]) == {"report-agent", "needs-review"}
    assert "<h2>Summary</h2>" in ticket["description_html"]
    ticket_id = ticket["id"]

    assert cli("tickets", "list", "--json") == 0
    listed = _json_out(capsys)
    assert [item["id"] for item in listed] == [ticket_id]

    assert cli("tickets", "get", ticket_id, "--json") == 0
    assert _json_out(capsys)["title"] == "GPU reset fails with SMU timeout"

    assert cli("tickets", "search", "GPU reset fails with SMU timeout", "--json") == 0
    assert _json_out(capsys)[0]["id"] == ticket_id

    assert cli(
        "tickets",
        "update",
        ticket_id,
        "--title",
        "GPU reset times out in SMU",
        "--priority",
        "urgent",
        "--state",
        "In Progress",
        "--add-labels",
        "reviewed",
        "--remove-labels",
        "needs-review",
        "--json",
    ) == 0
    updated = _json_out(capsys)
    assert updated["title"] == "GPU reset times out in SMU"
    assert updated["priority"] == "urgent"
    assert updated["state"] == "In Progress"
    assert updated["labels"] == ["report-agent", "reviewed"]

    assert cli("tickets", "comment", ticket_id, "--body", "Observed again on build 42", "--json") == 0
    comment = _json_out(capsys)
    assert "Observed again" in comment["body_html"]

    assert cli("tickets", "comments", ticket_id, "--json") == 0
    comments = _json_out(capsys)
    assert len(comments) == 1

    assert cli("labels", "ensure", "custom-a", "custom-b", "--json") == 0
    mapping = _json_out(capsys)
    assert set(mapping) == {"custom-a", "custom-b"}

    assert cli("labels", "list", "--json") == 0
    names = {label["name"] for label in _json_out(capsys)}
    assert {"report-agent", "reviewed", "custom-a"} <= names

    assert cli("states", "list", "--json") == 0
    assert [state["name"] for state in _json_out(capsys)][:2] == ["Backlog", "Todo"]

    assert cli("states", "resolve", "--group", "cancelled", "--json") == 0
    state = _json_out(capsys)
    assert state == {"id": "state-cancelled", "name": "Cancelled", "group": "cancelled"}


def test_cli_create_with_explicit_state(cli, capsys):
    assert cli("tickets", "create", "--title", "triage item", "--state", "Todo", "--json") == 0
    ticket = _json_out(capsys)
    assert ticket["state"] == "Todo"
    assert ticket["state_group"] == "unstarted"


def test_cli_errors(cli, capsys):
    assert cli("tickets", "get", "iss-missing") == 2
    assert "not found" in capsys.readouterr().err

    assert cli("tickets", "update", "iss-missing") == 2
    assert "nothing to update" in capsys.readouterr().err

    assert cli("tickets", "create", "--title", "   ") == 2
    assert "title" in capsys.readouterr().err

    assert cli("tickets", "create", "--title", "x", "--state", "No Such State") == 2
    assert "state not found" in capsys.readouterr().err

    assert cli("tickets", "comment", "iss-x") == 2
    assert "provide exactly one" in capsys.readouterr().err