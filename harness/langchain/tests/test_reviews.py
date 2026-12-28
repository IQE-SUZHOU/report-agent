import pytest

from report_agent.agent import ReportAgent
from report_agent.reviews import ReviewEdits, ReviewError, ReviewNotFound, ReviewService, ReviewStateError
from ticket_adapter import build_client

from conftest import EXAMPLES


def _setup(settings):
    agent = ReportAgent(settings)
    result = agent.run(source=EXAMPLES / "single_defect.json")
    service = ReviewService(settings)
    return agent, service, result.outcomes[0]


def test_pending_review_is_created_after_filing(settings):
    _agent, service, outcome = _setup(settings)
    pending = service.list(status="pending")
    assert len(pending) == 1
    item = pending[0]
    assert item.id == outcome.review_id
    assert item.plane_issue_id == outcome.plane_issue_id
    assert item.title == "GPU reset fails with SMU timeout on Navi48-14"
    assert item.snapshot["report_id"] == "DR-2026-1210-01"
    assert item.status == "pending"


def test_approve_updates_labels_and_comment(settings):
    agent, service, outcome = _setup(settings)
    item = service.approve(outcome.review_id, reviewer="alice", note="looks correct")
    assert item.status == "approved"
    assert item.reviewer == "alice"
    assert item.note == "looks correct"
    assert item.decided_at

    issue = agent.plane.get_issue(outcome.plane_issue_id)
    assert "needs-review" not in issue.label_names
    assert "reviewed" in issue.label_names
    assert "report-agent" in issue.label_names
    comments = agent.plane.list_comments(issue.id)
    assert len(comments) == 1
    assert "Human review approved" in comments[0].comment_html
    assert "looks correct" in comments[0].comment_html


def test_edit_before_decision_updates_ticket(settings):
    agent, service, outcome = _setup(settings)
    edited = service.edit(
        outcome.review_id,
        ReviewEdits(title="GPU reset times out in SMU on Navi48-14", description="Updated summary", priority="urgent"),
        reviewer="bob",
    )
    assert edited.status == "pending"
    assert edited.title == "GPU reset times out in SMU on Navi48-14"
    assert edited.snapshot["defect"]["priority"] == "urgent"

    issue = agent.plane.get_issue(outcome.plane_issue_id)
    assert issue.name == "GPU reset times out in SMU on Navi48-14"
    assert issue.priority == "urgent"
    assert "Updated summary" in issue.description_html
    assert "fp=" in issue.description_html
    comments = agent.plane.list_comments(issue.id)
    assert any("Human review updated" in comment.comment_html for comment in comments)


def test_approve_with_edits_applies_edits_then_approves(settings):
    agent, service, outcome = _setup(settings)
    item = service.approve(
        outcome.review_id,
        reviewer="alice",
        edits=ReviewEdits(priority="low", title="GPU reset fails with SMU timeout (retitled)"),
    )
    assert item.status == "approved"
    issue = agent.plane.get_issue(outcome.plane_issue_id)
    assert issue.name == "GPU reset fails with SMU timeout (retitled)"
    assert issue.priority == "low"
    assert "reviewed" in issue.label_names
    assert "needs-review" not in issue.label_names


def test_reject_cancels_ticket_and_marks_review(settings):
    agent, service, outcome = _setup(settings)
    item = service.reject(outcome.review_id, reviewer="carol", note="not a real defect")
    assert item.status == "rejected"
    issue = agent.plane.get_issue(outcome.plane_issue_id)
    assert issue.state_name == "Cancelled"
    assert "review-rejected" in issue.label_names
    assert "needs-review" not in issue.label_names
    comments = agent.plane.list_comments(issue.id)
    assert any("Human review rejected" in comment.comment_html for comment in comments)


def test_review_state_errors(settings):
    _agent, service, outcome = _setup(settings)
    with pytest.raises(ReviewNotFound):
        service.get("rev-missing")
    with pytest.raises(ReviewError):
        service.edit(outcome.review_id, ReviewEdits())
    with pytest.raises(ReviewError):
        service.edit(outcome.review_id, ReviewEdits(title="   "))

    service.approve(outcome.review_id, reviewer="alice")
    with pytest.raises(ReviewStateError):
        service.approve(outcome.review_id, reviewer="alice")
    with pytest.raises(ReviewStateError):
        service.reject(outcome.review_id, reviewer="alice")
    with pytest.raises(ReviewStateError):
        service.edit(outcome.review_id, ReviewEdits(priority="low"))


def test_review_never_blocks_filing(settings):
    # filing completes synchronously; review endpoints only act on already-created tickets
    agent = ReportAgent(settings)
    result = agent.run(source=EXAMPLES / "summary_report.md")
    assert result.counts["created"] == 3
    assert len(agent.store.list_reviews(status="pending")) == 3
    assert len(build_client(settings).list_issues()) == 3
