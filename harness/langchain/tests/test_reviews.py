import html

import pytest

from report_agent.agent import ReportAgent
from report_agent.reviews import ReviewEdits, ReviewError, ReviewNotFound, ReviewService, ReviewStateError
from ticket_adapter import build_backend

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

    ticket = agent.backend.get_ticket(outcome.plane_issue_id)
    assert "needs-review" not in ticket.labels
    assert "reviewed" in ticket.labels
    assert "report-agent" in ticket.labels
    comments = agent.backend.list_comments(ticket.id)
    assert len(comments) == 1
    assert "Human review approved" in comments[0].body_html
    assert "looks correct" in comments[0].body_html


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

    ticket = agent.backend.get_ticket(outcome.plane_issue_id)
    assert ticket.title == "GPU reset times out in SMU on Navi48-14"
    assert ticket.priority == "urgent"
    assert "Updated summary" in ticket.description_html
    assert "fp=" in ticket.description_html
    comments = agent.backend.list_comments(ticket.id)
    assert any("Human review updated" in comment.body_html for comment in comments)


def test_approve_with_edits_applies_edits_then_approves(settings):
    agent, service, outcome = _setup(settings)
    item = service.approve(
        outcome.review_id,
        reviewer="alice",
        edits=ReviewEdits(priority="low", title="GPU reset fails with SMU timeout (retitled)"),
    )
    assert item.status == "approved"
    ticket = agent.backend.get_ticket(outcome.plane_issue_id)
    assert ticket.title == "GPU reset fails with SMU timeout (retitled)"
    assert ticket.priority == "low"
    assert "reviewed" in ticket.labels
    assert "needs-review" not in ticket.labels


def test_reject_cancels_ticket_and_marks_review(settings):
    agent, service, outcome = _setup(settings)
    item = service.reject(outcome.review_id, reviewer="carol", note="not a real defect")
    assert item.status == "rejected"
    ticket = agent.backend.get_ticket(outcome.plane_issue_id)
    assert ticket.state == "Cancelled"
    assert "review-rejected" in ticket.labels
    assert "needs-review" not in ticket.labels
    comments = agent.backend.list_comments(ticket.id)
    assert any("Human review rejected" in comment.body_html for comment in comments)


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
    assert len(build_backend(settings).list_tickets()) == 3


def test_edit_audit_comment_has_marker_and_is_retry_safe(settings):
    agent, service, outcome = _setup(settings)
    edits = ReviewEdits(priority="urgent", title="GPU reset times out in SMU")
    service.edit(outcome.review_id, edits, reviewer="bob")
    comments = agent.backend.list_comments(outcome.plane_issue_id)
    assert len(comments) == 1
    body = html.unescape(comments[0].body_html)
    assert "Human review updated" in body
    assert "report-agent-review:" in body
    assert "priority: high -> urgent" in body
    assert f"review_id={outcome.review_id}" in body

    # retrying the same edit is a no-op and does not duplicate the audit comment
    service.edit(outcome.review_id, edits, reviewer="bob")
    assert len(agent.backend.list_comments(outcome.plane_issue_id)) == 1

    # a later, different edit adds a new audit comment with its own change list
    service.edit(outcome.review_id, ReviewEdits(priority="low"), reviewer="bob")
    comments = agent.backend.list_comments(outcome.plane_issue_id)
    assert len(comments) == 2
    assert "priority: urgent -> low" in html.unescape(comments[1].body_html)


def test_approve_retry_after_partial_failure_does_not_duplicate_comment(settings, monkeypatch):
    agent, service, outcome = _setup(settings)
    original = service.store.update_review
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database temporarily unavailable")
        return original(*args, **kwargs)

    monkeypatch.setattr(service.store, "update_review", flaky)
    with pytest.raises(RuntimeError):
        service.approve(outcome.review_id, reviewer="alice", note="ok")

    # the ticket side effects happened; the review record is still pending, so the retry re-applies them
    item = service.approve(outcome.review_id, reviewer="alice", note="ok")
    assert item.status == "approved"
    comments = agent.backend.list_comments(outcome.plane_issue_id)
    assert len(comments) == 1
    assert "Human review approved" in comments[0].body_html
    assert "report-agent-review:" in comments[0].body_html
