import pytest

from ticket_adapter import TicketCreate, TicketError, TicketUpdate
from ticket_adapter.plane.mock import PlaneMockBackend


@pytest.fixture
def plane(tmp_path):
    return PlaneMockBackend(
        tmp_path / "plane.json",
        project_id="proj-1",
        project_identifier="OPS",
        workspace_slug="ws",
        web_url="http://plane.test",
    )


def test_list_projects(plane):
    projects = plane.list_projects()
    assert len(projects) == 1
    assert projects[0].id == "proj-1"
    assert projects[0].key == "OPS"
    assert projects[0].url == "http://plane.test/ws/projects/proj-1"


def test_labels_are_created_once(plane):
    first = plane.ensure_labels(["report-agent", "needs-review"])
    second = plane.ensure_labels(["report-agent", "custom"])
    assert first["report-agent"] == second["report-agent"]
    assert second["custom"] not in first.values()
    labels = plane.list_labels()
    assert sorted(label.name for label in labels) == ["custom", "needs-review", "report-agent"]


def test_resolve_state(plane):
    state = plane.resolve_state(name="Backlog")
    assert state.name == "Backlog" and state.id == "state-backlog" and state.group == "backlog"
    state = plane.resolve_state(name="does-not-exist")
    assert state.name == "Backlog"
    state = plane.resolve_state(group="cancelled")
    assert state.name == "Cancelled"
    with pytest.raises(TicketError):
        plane.resolve_state(group="nope")
    states = plane.list_states()
    assert [state.name for state in states][:2] == ["Backlog", "Todo"]


def test_ticket_lifecycle_and_persistence(tmp_path):
    store_path = tmp_path / "plane.json"
    plane = PlaneMockBackend(store_path, project_id="proj-1", project_identifier="OPS", workspace_slug="ws")
    created = plane.create_ticket(
        TicketCreate(
            title="GPU reset fails",
            description_html="<p>details</p>",
            priority="high",
            labels=["report-agent", "smu"],
            state="Backlog",
        )
    )
    assert created.key == "OPS-1"
    assert created.labels == ["report-agent", "smu"]
    assert created.state == "Backlog"
    assert created.state_group == "backlog"
    assert created.url.endswith(f"/ws/projects/proj-1/issues/{created.id}")

    reloaded = PlaneMockBackend(store_path, project_id="proj-1", project_identifier="OPS", workspace_slug="ws")
    fetched = reloaded.get_ticket(created.id)
    assert fetched is not None and fetched.title == "GPU reset fails"

    updated = reloaded.update_ticket(
        created.id,
        TicketUpdate(
            title="GPU reset fails (edited)",
            priority="urgent",
            add_labels=["reviewed"],
            remove_labels=["smu"],
        ),
    )
    assert updated.title == "GPU reset fails (edited)"
    assert updated.priority == "urgent"
    assert updated.labels == ["report-agent", "reviewed"]

    comment = reloaded.add_comment(created.id, "<p>hello</p>")
    assert comment.ticket_id == created.id
    comments = reloaded.list_comments(created.id)
    assert len(comments) == 1 and comments[0].body_html == "<p>hello</p>"

    assert [ticket.id for ticket in reloaded.search_tickets("GPU reset fails", limit=5)] == [created.id]
    assert reloaded.search_tickets("completely unrelated title") == []
    assert reloaded.get_ticket("iss-missing") is None
    with pytest.raises(TicketError):
        reloaded.update_ticket("iss-missing", TicketUpdate(title="x"))


def test_create_defaults_to_backlog_and_ensures_labels(plane):
    created = plane.create_ticket(TicketCreate(title="No explicit state", labels=["fresh-label"]))
    assert created.state_group == "backlog"
    assert created.labels == ["fresh-label"]


def test_unknown_state_name_is_rejected(plane):
    with pytest.raises(TicketError):
        plane.create_ticket(TicketCreate(title="x", state="Does Not Exist"))
    created = plane.create_ticket(TicketCreate(title="y"))
    with pytest.raises(TicketError):
        plane.update_ticket(created.id, TicketUpdate(state="Does Not Exist"))


def test_state_transition_by_name(plane):
    created = plane.create_ticket(TicketCreate(title="triage me"))
    updated = plane.update_ticket(created.id, TicketUpdate(state="In Progress"))
    assert updated.state == "In Progress"
    assert updated.state_group == "started"