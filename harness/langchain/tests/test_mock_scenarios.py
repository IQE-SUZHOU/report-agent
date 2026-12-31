import json
import logging
from pathlib import Path

from report_agent.agent import ReportAgent
from report_agent.render import parse_marker

from conftest import EXAMPLES

TESTDATA = EXAMPLES / "testdata"
logger = logging.getLogger(__name__)


def _delete_issue(store_path, issue_id):
    """Simulate deleting a ticket on Plane by removing it from the mock store file."""
    path = Path(store_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["issues"] = [item for item in data.get("issues", []) if item["id"] != issue_id]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("deleted mock Plane issue %s from %s", issue_id, path)


def _log_run(label, result):
    logger.info(
        "[%s] run=%s report=%s type=%s input=%s llm=%s counts=%s",
        label,
        result.run_id,
        result.report_id,
        result.report_type,
        result.input_mode,
        result.llm_mode,
        result.counts,
    )
    for outcome in result.outcomes:
        logger.info(
            "[%s] outcome[%d] action=%s key=%s fingerprint=%s detail=%s",
            label,
            outcome.index,
            outcome.action,
            outcome.plane_issue_identifier,
            outcome.fingerprint,
            outcome.detail,
        )


def _log_tickets(label, agent):
    tickets = agent.backend.list_tickets()
    logger.info(
        "[%s] tickets(%d)=%s",
        label,
        len(tickets),
        [(ticket.key, ticket.priority, ticket.title) for ticket in tickets],
    )
    logger.info("[%s] pending_reviews=%d", label, len(agent.store.list_reviews(status="pending")))


def _single_payload(report_id, title):
    return {
        "report_type": "single",
        "report_id": report_id,
        "defect": {
            "title": title,
            "issue_type": "functional-failure",
            "test_tool": "IGT",
            "testcase": "igt@gem_reload",
            "component": "GPU / VCN",
            "platform": "Navi48-14",
        },
    }


def test_accuracy_regression_json_mock_scenario(settings):
    logger.info("scenario: structured accuracy regression JSON")
    agent = ReportAgent(settings)
    result = agent.run(source=TESTDATA / "structured_accuracy_regression.json")
    _log_run("accuracy-regression", result)

    assert result.report_type == "single_defect"
    assert result.input_mode == "json"
    assert result.report_id == "TD-2026-1230-01"
    assert result.counts == {"total": 1, "created": 1, "duplicate_commented": 0, "already_recorded": 0, "failed": 0}

    outcome = result.outcomes[0]
    ticket = agent.backend.list_tickets()[0]
    logger.info(
        "accuracy ticket key=%s priority=%s labels=%s",
        ticket.key,
        ticket.priority,
        sorted(ticket.labels),
    )
    assert ticket.priority == "high"
    assert "type:accuracy-regression" in ticket.labels
    assert f"fp:{outcome.fingerprint}" in ticket.labels
    for heading in ("Test Configuration", "Performance Comparison", "Regression Information"):
        assert f"<h3>{heading}</h3>" in ticket.description_html
    assert "MMLU 5-shot accuracy" in ticket.description_html
    marker = parse_marker(ticket.description_html)
    assert marker is not None and marker.report_id == "TD-2026-1230-01"
    _log_tickets("accuracy-regression", agent)
    assert len(agent.store.list_reviews(status="pending")) == 1


def test_structured_summary_json_mock_scenario(settings):
    logger.info("scenario: structured summary JSON (3 defects)")
    agent = ReportAgent(settings)
    result = agent.run(source=TESTDATA / "structured_summary.json")
    _log_run("structured-summary", result)

    assert result.report_type == "test_summary"
    assert result.report_id == "TD-2026-1230-02"
    assert result.input_mode == "json"
    assert result.counts["total"] == 3
    assert result.counts["created"] == 3

    tickets = agent.backend.list_tickets()
    assert [ticket.key for ticket in tickets] == ["TST-1", "TST-2", "TST-3"]
    assert [ticket.priority for ticket in tickets] == ["high", "medium", "low"]
    type_labels = {label for ticket in tickets for label in ticket.labels if label.startswith("type:")}
    assert type_labels == {
        "type:performance-regression",
        "type:functional-failure",
        "type:improvement",
    }
    assert "<h3>Performance Comparison</h3>" in tickets[0].description_html
    _log_tickets("structured-summary", agent)
    assert len(agent.store.list_reviews(status="pending")) == 3

    logger.info("rerunning structured summary to verify idempotency")
    rerun = agent.run(source=TESTDATA / "structured_summary.json")
    _log_run("structured-summary-rerun", rerun)
    assert rerun.counts["already_recorded"] == 3
    assert rerun.counts["created"] == 0
    assert len(agent.backend.list_tickets()) == 3
    assert len(agent.store.list_reviews(status="pending")) == 3


def test_ci_nightly_markdown_mock_llm_scenario(settings):
    logger.info("scenario: CI nightly Markdown via mock LLM (4 defects)")
    agent = ReportAgent(settings)
    result = agent.run(source=TESTDATA / "ci_nightly_summary.md")
    _log_run("ci-nightly", result)

    assert result.report_type == "test_summary"
    assert result.report_id == "TD-2026-1230-03"
    assert result.input_mode == "text"
    assert result.llm_mode == "mock"
    assert result.counts["total"] == 4
    assert result.counts["created"] == 4

    tickets = agent.backend.list_tickets()
    assert [ticket.priority for ticket in tickets] == ["high", "medium", "high", "medium"]
    type_labels = {label for ticket in tickets for label in ticket.labels if label.startswith("type:")}
    assert type_labels == {
        "type:script-error",
        "type:infrastructure",
        "type:environment",
        "type:flaky-test",
    }
    assert "<h3>Affected Component</h3>" in tickets[0].description_html
    assert "<h3>Environment</h3>" in tickets[3].description_html
    _log_tickets("ci-nightly", agent)

    logger.info("rerunning CI nightly Markdown to verify idempotency")
    rerun = agent.run(source=TESTDATA / "ci_nightly_summary.md")
    _log_run("ci-nightly-rerun", rerun)
    assert rerun.counts["already_recorded"] == 4
    assert rerun.counts["created"] == 0
    assert len(agent.backend.list_tickets()) == 4


def test_followup_ci_nightly_mock_llm_scenario(settings):
    logger.info("scenario: CI nightly followup report (duplicate comment + new ticket)")
    agent = ReportAgent(settings)
    initial = agent.run(source=TESTDATA / "ci_nightly_summary.md")
    _log_run("ci-nightly", initial)
    followup = agent.run(source=TESTDATA / "followup_ci_nightly.md")
    _log_run("ci-nightly-followup", followup)

    assert followup.report_id == "TD-2026-1230-04"
    assert followup.counts == {
        "total": 2,
        "created": 1,
        "duplicate_commented": 1,
        "already_recorded": 0,
        "failed": 0,
    }
    assert followup.outcomes[0].action == "duplicate_commented"
    assert followup.outcomes[0].plane_issue_identifier == "TST-1"
    assert followup.outcomes[1].action == "created"
    assert followup.outcomes[1].plane_issue_identifier == "TST-5"
    assert len(agent.backend.list_tickets()) == 5

    comments = agent.backend.list_comments(followup.outcomes[0].plane_issue_id)
    logger.info("duplicate ticket %s comments=%d", followup.outcomes[0].plane_issue_identifier, len(comments))
    assert len(comments) == 1
    assert "TD-2026-1230-04" in comments[0].body_html
    assert "report-agent-comment:" in comments[0].body_html

    logger.info("rerunning followup report to verify idempotency")
    rerun = agent.run(source=TESTDATA / "followup_ci_nightly.md")
    _log_run("ci-nightly-followup-rerun", rerun)
    assert rerun.counts["already_recorded"] == 2
    assert rerun.counts["duplicate_commented"] == 0
    assert len(agent.backend.list_comments(followup.outcomes[0].plane_issue_id)) == 1


def test_investigation_free_text_mock_llm_scenario(settings):
    logger.info("scenario: free-text investigation report (no Type field)")
    agent = ReportAgent(settings)
    result = agent.run(source=TESTDATA / "investigation_single.txt")
    _log_run("investigation", result)

    assert result.report_type == "single_defect"
    assert result.input_mode == "text"
    assert result.llm_mode == "mock"
    assert result.report_id.startswith("auto-")
    assert result.counts["created"] == 1

    ticket = agent.backend.list_tickets()[0]
    logger.info("investigation ticket key=%s priority=%s labels=%s", ticket.key, ticket.priority, sorted(ticket.labels))
    assert ticket.title == "PCIe AER corrected errors flood dmesg under idle load"
    assert ticket.priority == "medium"
    assert "type:investigation" in ticket.labels
    assert "<h2>Defect Report</h2>" in ticket.description_html
    marker = parse_marker(ticket.description_html)
    assert marker is not None and marker.report_id == result.report_id
    _log_tickets("investigation", agent)


def test_rerun_after_ticket_deleted_on_plane_recreates(settings):
    logger.info("scenario: Plane ticket deleted, rerun recreates a new ticket")
    agent = ReportAgent(settings)
    first = agent.run(source=EXAMPLES / "single_defect.json")
    _log_run("deleted-first", first)
    assert first.outcomes[0].action == "created"
    old_issue_id = first.outcomes[0].plane_issue_id
    assert first.outcomes[0].plane_issue_identifier == "TST-1"

    _delete_issue(agent.backend.store_path, old_issue_id)

    second = agent.run(source=EXAMPLES / "single_defect.json")
    _log_run("deleted-second", second)
    assert second.outcomes[0].action == "created"
    assert second.outcomes[0].plane_issue_id != old_issue_id
    assert second.outcomes[0].plane_issue_identifier == "TST-2"
    assert second.outcomes[0].fingerprint == first.outcomes[0].fingerprint
    assert second.outcomes[0].review_id != first.outcomes[0].review_id

    tickets = agent.backend.list_tickets()
    assert len(tickets) == 1
    assert tickets[0].id == second.outcomes[0].plane_issue_id
    assert f"fp:{second.outcomes[0].fingerprint}" in tickets[0].labels
    marker = parse_marker(tickets[0].description_html)
    assert marker is not None and marker.report_id == "DR-2026-1210-01"
    _log_tickets("deleted-second", agent)

    logger.info("rerunning after recreation to verify idempotency")
    third = agent.run(source=EXAMPLES / "single_defect.json")
    _log_run("deleted-third", third)
    assert third.outcomes[0].action == "already_recorded"
    assert third.outcomes[0].plane_issue_id == second.outcomes[0].plane_issue_id
    assert len(agent.backend.list_tickets()) == 1

    latest = agent.store.find_latest_link(second.outcomes[0].fingerprint)
    logger.info("latest local ticket_link=%s", latest["plane_issue_id"] if latest else None)
    assert latest is not None and latest["plane_issue_id"] == second.outcomes[0].plane_issue_id


def test_deleted_ticket_after_recurrence_comment_is_recreated(settings):
    logger.info("scenario: ticket deleted after a recurrence comment, rerun recreates it")
    agent = ReportAgent(settings)
    first = agent.run(payload=_single_payload("R-DEL-1", "GPU reload fails with VCN IB self-test timeout"))
    _log_run("recurrence-first", first)
    assert first.outcomes[0].action == "created"

    followup = agent.run(payload=_single_payload("R-DEL-2", "VCN reload timeout during module unload"))
    _log_run("recurrence-followup", followup)
    assert followup.outcomes[0].action == "duplicate_commented"
    assert len(agent.backend.list_comments(first.outcomes[0].plane_issue_id)) == 1

    _delete_issue(agent.backend.store_path, first.outcomes[0].plane_issue_id)

    replay = agent.run(payload=_single_payload("R-DEL-2", "VCN reload timeout during module unload"))
    _log_run("recurrence-replay", replay)
    assert replay.outcomes[0].action == "created"
    assert replay.outcomes[0].plane_issue_id != first.outcomes[0].plane_issue_id
    assert replay.outcomes[0].fingerprint == first.outcomes[0].fingerprint
    assert len(agent.backend.list_tickets()) == 1
    _log_tickets("recurrence-replay", agent)
