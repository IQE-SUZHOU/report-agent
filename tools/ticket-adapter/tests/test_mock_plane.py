import pytest

from ticket_adapter.mock import MockPlaneClient
from ticket_adapter.models import IssueCreate, IssueUpdate, PlaneError


@pytest.fixture
def plane(tmp_path):
    return MockPlaneClient(
        tmp_path / "plane.json",
        project_id="proj-1",
        project_identifier="OPS",
        workspace_slug="ws",
        web_url="http://plane.test",
    )


def test_labels_are_created_once(plane):
    first = plane.ensure_labels(["report-agent", "needs-review"])
    second = plane.ensure_labels(["report-agent", "custom"])
    assert first["report-agent"] == second["report-agent"]
    assert second["custom"] not in first.values()
    names = plane.label_names()
    assert sorted(names.values()) == ["custom", "needs-review", "report-agent"]


def test_resolve_state(plane):
    state_id, name = plane.resolve_state(name="Backlog")
    assert name == "Backlog" and state_id == "state-backlog"
    state_id, name = plane.resolve_state(name="does-not-exist")
    assert name == "Backlog"
    state_id, name = plane.resolve_state(group="cancelled")
    assert name == "Cancelled"
    with pytest.raises(PlaneError):
        plane.resolve_state(group="nope")
    states = plane.list_states()
    assert [state["name"] for state in states][:2] == ["Backlog", "Todo"]


def test_issue_lifecycle_and_persistence(tmp_path):
    store_path = tmp_path / "plane.json"
    plane = MockPlaneClient(store_path, project_id="proj-1", project_identifier="OPS", workspace_slug="ws")
    labels = plane.ensure_labels(["report-agent", "smu"])
    created = plane.create_issue(
        IssueCreate(
            name="GPU reset fails",
            description_html="<p>details</p>",
            priority="high",
            label_ids=[labels["report-agent"], labels["smu"]],
            state_id=plane.resolve_state(name="Backlog")[0],
        )
    )
    assert created.identifier == "OPS-1"
    assert created.sequence_id == 1
    assert created.label_names == ["report-agent", "smu"]
    assert created.state_group == "backlog"
    assert created.url.endswith(f"/ws/projects/proj-1/issues/{created.id}")

    reloaded = MockPlaneClient(store_path, project_id="proj-1", project_identifier="OPS", workspace_slug="ws")
    fetched = reloaded.get_issue(created.id)
    assert fetched is not None and fetched.name == "GPU reset fails"

    updated = reloaded.update_issue(
        created.id,
        IssueUpdate(
            name="GPU reset fails (edited)",
            priority="urgent",
            add_label_ids=reloaded.ensure_labels(["reviewed"]).values(),
            remove_label_ids=[labels["smu"]],
        ),
    )
    assert updated.name == "GPU reset fails (edited)"
    assert updated.priority == "urgent"
    assert updated.label_names == ["report-agent", "reviewed"]

    comment = reloaded.add_comment(created.id, "<p>hello</p>")
    assert comment.issue_id == created.id
    comments = reloaded.list_comments(created.id)
    assert len(comments) == 1 and comments[0].comment_html == "<p>hello</p>"

    assert [issue.id for issue in reloaded.search_issues("GPU reset fails", limit=5)] == [created.id]
    assert reloaded.search_issues("completely unrelated title") == []
    assert reloaded.get_issue("iss-missing") is None
    with pytest.raises(PlaneError):
        reloaded.update_issue("iss-missing", IssueUpdate(name="x"))
