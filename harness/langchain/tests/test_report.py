from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from report_agent.__main__ import _COMMANDS, build_parser
from report_agent.agent import ReportAgent
from report_agent.api import create_app
from report_agent.models import DefectOutcome, RunResult
from report_agent.regression import compare_benchmarks, verdict_to_defect
from report_agent.report import (
    REPORT_PLACEHOLDERS,
    ReportDocument,
    ReportError,
    ReportRunNotFound,
    build_report_document,
    render_report_html,
)
from report_agent.reviews import ReviewService
from report_agent.store import Store

from conftest import EXAMPLES

TEMPLATE = EXAMPLES.parent / "skills" / "report-generation" / "assets" / "template-run-report.html"


class _BoomTool:
    def invoke(self, _args):
        raise RuntimeError("ticket backend unavailable")


def _load(name):
    return json.loads((EXAMPLES / "ai_benchmark" / name).read_text(encoding="utf-8"))


def _render(settings, document):
    return render_report_html(document, template_path=settings.report_template_path)


def test_report_document_and_html_for_summary_run(settings):
    agent = ReportAgent(settings)
    result = agent.run(source=EXAMPLES / "summary_report.md")
    document = build_report_document(
        agent.store,
        result.run_id,
        generated_at="2026-01-01T00:00:00Z",
        backend=agent.backend,
    )

    assert document.report_title == "Test Report: TR-2026-12-28"
    assert document.counts["created"] == 3
    assert len(document.defects) == 3
    first = document.defects[0]
    assert first.issue_type == "functional-failure"
    assert first.priority == "high"
    assert first.ticket_key == "TST-1"
    assert first.review_status == "pending"
    assert first.description_html
    assert "<h2>Summary</h2>" in first.description_html
    assert "report-agent:fp=" in first.description_html

    html_text = _render(settings, document)
    assert html_text.startswith("<!DOCTYPE html>")
    assert "<title>Test Report: TR-2026-12-28</title>" in html_text
    assert "2026-01-01T00:00:00Z" in html_text
    assert result.run_id in html_text
    assert "GPU reload fails with VCN IB self-test timeout" in html_text
    assert "Ticket description" in html_text
    assert "review: pending" in html_text
    assert "TST-1" in html_text
    assert "{{" not in html_text
    assert "<script" not in html_text.lower()
    assert "Regression Analysis" not in html_text
    assert ">Failures<" not in html_text
    assert _render(settings, document) == html_text


def test_report_reflects_review_state(settings):
    agent = ReportAgent(settings)
    result = agent.run(source=EXAMPLES / "single_defect.json")
    review = agent.store.list_reviews_for_run(result.run_id)[0]
    services = ReviewService(settings, backend=agent.backend, store=agent.store)
    services.approve(review.id, reviewer="alice", note="looks good")

    document = build_report_document(
        agent.store,
        result.run_id,
        generated_at="2026-01-01T00:00:00Z",
        backend=agent.backend,
    )
    entry = document.defects[0]
    assert entry.review_status == "approved"
    assert entry.reviewer == "alice"
    assert entry.review_note == "looks good"

    html_text = _render(settings, document)
    assert "review: approved" in html_text
    assert "reviewer: alice" in html_text
    assert "looks good" in html_text


def test_report_includes_regression_verdict(settings):
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["performance_metrics"]["median_ttft_ms"] = 6453.51 * 1.25
    verdict = compare_benchmarks(baseline, candidate, baseline_ref="1019", candidate_ref="1021")
    defect = verdict_to_defect(verdict, baseline, candidate, baseline_ref="1019", candidate_ref="1021")
    assert defect is not None

    agent = ReportAgent(settings)
    payload = {
        "report_type": "single",
        "report_id": "regression-1019-vs-1021",
        "source": "regression-analysis",
        "defect": defect.model_dump(),
    }
    result = agent.run(payload=payload, verdict=verdict)
    document = build_report_document(
        agent.store,
        result.run_id,
        generated_at="2026-01-01T00:00:00Z",
        backend=agent.backend,
    )
    assert document.regression is not None
    assert document.regression.verdict == "regression"

    html_text = _render(settings, document)
    assert ">Regression Analysis</h2>" in html_text
    assert "confidence: low" in html_text
    assert "median_ttft_ms" in html_text
    assert "Changed Items" in html_text
    assert "Verification Steps" in html_text
    assert "performance-regression |" in html_text


def test_report_lists_failures_and_escapes_dynamic_content(settings):
    agent = ReportAgent(settings)
    agent.tools["create_defect_ticket"] = _BoomTool()
    payload = {
        "report_type": "single",
        "report_id": "XSS-1",
        "defect": {
            "title": "<script>alert(1)</script>",
            "severity": "P2",
            "issue_type": "functional-failure",
        },
    }
    result = agent.run(payload=payload)
    assert result.counts["failed"] == 1
    document = build_report_document(
        agent.store,
        result.run_id,
        generated_at="fixed",
        backend=agent.backend,
    )
    assert document.defects[0].action == "failed"
    assert document.defects[0].error

    html_text = _render(settings, document)
    assert ">Failures</h2>" in html_text
    assert "ticket backend unavailable" in html_text
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text


def test_report_falls_back_for_runs_without_details(settings):
    store = Store(settings.db_path)
    result = RunResult(
        run_id="run-legacy",
        report_id="LEGACY-1",
        report_type="single_defect",
        input_mode="json",
        llm_mode="mock",
        summary=None,
        counts={
            "total": 1,
            "created": 0,
            "duplicate_commented": 1,
            "already_recorded": 0,
            "failed": 0,
        },
        outcomes=[
            DefectOutcome(
                index=0,
                title="Legacy defect",
                fingerprint="abc123",
                action="duplicate_commented",
                plane_issue_identifier="TST-9",
                plane_issue_url="http://plane.test/TST-9",
                priority="low",
                severity="P3",
            )
        ],
        created_at="2026-01-01T00:00:00Z",
    )
    store.save_run(result)

    document = build_report_document(store, "run-legacy", generated_at="2026-01-01T00:00:00Z")
    assert document.defects[0].title == "Legacy defect"
    assert document.defects[0].priority == "low"
    assert document.defects[0].description_html is None
    html_text = render_report_html(document)
    assert "Legacy defect" in html_text
    assert "TST-9" in html_text
    assert "{{" not in html_text

    with pytest.raises(ReportRunNotFound):
        build_report_document(store, "run-missing")


def test_report_template_contract_and_errors():
    template = TEMPLATE.read_text(encoding="utf-8")
    tokens = set(re.findall(r"\{\{\s*([a-z_]+)\s*\}\}", template))
    assert tokens == set(REPORT_PLACEHOLDERS)

    document = ReportDocument(
        report_title="Test Report: R-1",
        report_id="R-1",
        run_id="run-1",
        generated_at="2026-01-01T00:00:00Z",
        report_type="single_defect",
        input_mode="json",
        llm_mode="mock",
    )
    with pytest.raises(ReportError):
        render_report_html(document, template="<html>{{unknown}}</html>")
    with pytest.raises(FileNotFoundError):
        render_report_html(document, template_path=EXAMPLES / "missing-template.html")


def test_cli_run_and_report_commands(settings, tmp_path):
    parser = build_parser()
    run_out = tmp_path / "run.html"
    args = parser.parse_args(
        ["run", str(EXAMPLES / "single_defect.json"), "--report-out", str(run_out)]
    )
    assert _COMMANDS["run"](args, settings) == 0
    assert run_out.is_file()
    html_text = run_out.read_text(encoding="utf-8")
    assert "GPU reset fails with SMU timeout on Navi48-14" in html_text

    run_id = Store(settings.db_path).list_runs()[0].run_id
    rebuilt_out = tmp_path / "rebuilt.html"
    report_args = parser.parse_args(["report", "--run", run_id, "--out", str(rebuilt_out)])
    assert _COMMANDS["report"](report_args, settings) == 0
    rebuilt = rebuilt_out.read_text(encoding="utf-8")
    assert "GPU reset fails with SMU timeout on Navi48-14" in rebuilt
    assert "{{" not in rebuilt

    scoped = settings.model_copy(update={"report_output_dir": tmp_path / "reports"})
    default_args = parser.parse_args(["report", "--run", run_id])
    assert _COMMANDS["report"](default_args, scoped) == 0
    assert (tmp_path / "reports" / f"report-{run_id}.html").is_file()


def test_cli_regression_report_out(settings, tmp_path):
    baseline_path = EXAMPLES / "ai_benchmark" / "benchmark-summary-1019.json"
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["performance_metrics"]["median_ttft_ms"] = 6453.51 * 1.25
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

    out = tmp_path / "regression.html"
    parser = build_parser()
    args = parser.parse_args(
        [
            "regression",
            str(baseline_path),
            str(candidate_path),
            "--file",
            "--report-out",
            str(out),
        ]
    )
    assert _COMMANDS["regression"](args, settings) == 0
    assert out.is_file()
    html_text = out.read_text(encoding="utf-8")
    assert ">Regression Analysis</h2>" in html_text
    assert "median_ttft_ms" in html_text

    bad_args = parser.parse_args(["regression", str(baseline_path), str(candidate_path), "--report-out", str(out)])
    with pytest.raises(ValueError):
        _COMMANDS["regression"](bad_args, settings)


def test_api_report_endpoint(settings):
    client = TestClient(create_app(settings))
    summary_text = (EXAMPLES / "summary_report.md").read_text(encoding="utf-8")
    response = client.post("/api/reports", json={"text": summary_text})
    assert response.status_code == 200
    run_id = response.json()["run_id"]

    report = client.get(f"/api/runs/{run_id}/report.html")
    assert report.status_code == 200
    assert report.headers["content-type"].startswith("text/html")
    assert "Test Report: TR-2026-12-28" in report.text
    assert "GPU reload fails with VCN IB self-test timeout" in report.text
    assert "review: pending" in report.text
    assert "{{" not in report.text

    assert client.get("/api/runs/run-missing/report.html").status_code == 404
