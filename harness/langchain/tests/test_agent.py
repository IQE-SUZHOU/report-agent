import json
import re
from pathlib import Path

from report_agent.agent import ReportAgent
from report_agent.defects import to_defect
from report_agent.models import ExtractedDefect, ExtractionResult, MetricComparison
from report_agent.render import build_description_html, parse_marker
from report_agent.store import Store
from ticket_adapter import build_backend

from conftest import EXAMPLES


class _BoomTool:
    def invoke(self, _args):
        raise RuntimeError("ticket backend unavailable")


class _FixedChain:
    def __init__(self, result):
        self.result = result

    def invoke(self, _inputs):
        return self.result


def _strip_html_comments(store_path):
    """Simulate a Plane instance that strips HTML comments from descriptions and comments."""
    path = Path(store_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    comment_re = re.compile(r"<!--.*?-->", re.DOTALL)
    for issue in data.get("issues", []):
        issue["description_html"] = comment_re.sub("", issue.get("description_html", ""))
        for comment in issue.get("comments", []):
            comment["comment_html"] = comment_re.sub("", comment.get("comment_html", ""))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def test_single_json_creates_ticket_and_review(settings):
    agent = ReportAgent(settings)
    result = agent.run(source=EXAMPLES / "single_defect.json")

    assert result.report_type == "single_defect"
    assert result.input_mode == "json"
    assert result.llm_mode == "mock"
    assert result.counts == {"total": 1, "created": 1, "duplicate_commented": 0, "already_recorded": 0, "failed": 0}

    outcome = result.outcomes[0]
    assert outcome.action == "created"
    assert outcome.plane_issue_identifier == "TST-1"
    assert outcome.review_id

    backend = build_backend()
    tickets = backend.list_tickets()
    assert len(tickets) == 1
    ticket = tickets[0]
    assert ticket.title == "GPU reset fails with SMU timeout on Navi48-14"
    assert ticket.priority == "high"
    assert ticket.state == "Backlog"
    assert set(ticket.labels) == {
        "report-agent",
        "needs-review",
        "source:agent",
        "type:functional-failure",
        f"fp:{outcome.fingerprint}",
        "smu",
        "gpu-reset",
    }
    assert "<h3>Steps to Reproduce</h3>" in ticket.description_html
    marker = parse_marker(ticket.description_html)
    assert marker is not None and marker.report_id == "DR-2026-1210-01"
    assert not backend.list_comments(ticket.id)

    pending = agent.store.list_reviews(status="pending")
    assert len(pending) == 1
    assert pending[0].id == outcome.review_id
    assert pending[0].plane_issue_id == outcome.plane_issue_id


def test_rerun_same_report_is_idempotent(settings):
    agent = ReportAgent(settings)
    first = agent.run(source=EXAMPLES / "single_defect.json")
    second = agent.run(source=EXAMPLES / "single_defect.json")

    assert second.counts["already_recorded"] == 1
    assert second.counts["created"] == 0
    assert second.outcomes[0].plane_issue_id == first.outcomes[0].plane_issue_id
    assert len(agent.backend.list_tickets()) == 1
    assert not agent.backend.list_comments(first.outcomes[0].plane_issue_id)
    assert len(agent.store.list_reviews()) == 1


def test_summary_markdown_creates_one_ticket_per_defect(settings):
    agent = ReportAgent(settings)
    result = agent.run(source=EXAMPLES / "summary_report.md")

    assert result.report_type == "test_summary"
    assert result.report_id == "TR-2026-12-28"
    assert result.input_mode == "text"
    assert result.counts["total"] == 3
    assert result.counts["created"] == 3
    tickets = agent.backend.list_tickets()
    assert [ticket.key for ticket in tickets] == ["TST-1", "TST-2", "TST-3"]
    assert [ticket.priority for ticket in tickets] == ["high", "medium", "medium"]
    assert len(agent.store.list_reviews(status="pending")) == 3


def test_followup_report_comments_duplicate_and_creates_new(settings):
    agent = ReportAgent(settings)
    agent.run(source=EXAMPLES / "summary_report.md")
    followup = agent.run(source=EXAMPLES / "followup_report.md")

    assert followup.outcomes[0].action == "duplicate_commented"
    assert followup.outcomes[0].plane_issue_identifier == "TST-1"
    assert followup.outcomes[1].action == "created"
    assert followup.outcomes[1].plane_issue_identifier == "TST-4"
    assert len(agent.backend.list_tickets()) == 4
    assert len(agent.store.list_reviews()) == 4

    comments = agent.backend.list_comments(followup.outcomes[0].plane_issue_id)
    assert len(comments) == 1
    assert "TR-2026-12-29" in comments[0].body_html
    assert "report-agent-comment:" in comments[0].body_html

    rerun = agent.run(source=EXAMPLES / "followup_report.md")
    assert rerun.counts["already_recorded"] == 2
    assert rerun.counts["duplicate_commented"] == 0
    assert len(agent.backend.list_comments(followup.outcomes[0].plane_issue_id)) == 1


def test_near_duplicate_title_matches_existing_ticket(settings):
    agent = ReportAgent(settings)
    first = agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-A",
            "defect": {
                "title": "GPU reload fails with VCN IB self-test timeout",
                "component": "GPU / VCN",
                "platform": "Navi48-14",
            },
        }
    )
    assert first.outcomes[0].action == "created"

    second = agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-B",
            "defect": {
                "title": "GPU reload fails with VCN self-test timeout",
                "component": "GPU / VCN",
                "platform": "Navi48-14",
            },
        }
    )
    assert second.outcomes[0].action == "duplicate_commented"
    assert second.outcomes[0].plane_issue_id == first.outcomes[0].plane_issue_id
    assert len(agent.backend.list_tickets()) == 1


def test_different_environment_is_not_merged(settings):
    agent = ReportAgent(settings)
    first = agent.run(
        payload={
            "report_id": "R-1",
            "title": "Display flickers during resume",
            "component": "Display",
            "platform": "Navi48-01",
        }
    )
    second = agent.run(
        payload={
            "report_id": "R-2",
            "title": "Display flickers during resume",
            "component": "Display",
            "platform": "Navi48-09",
        }
    )
    assert first.outcomes[0].action == "created"
    assert second.outcomes[0].action == "created"
    assert len(agent.backend.list_tickets()) == 2


def test_legacy_input_creates_ticket(settings):
    agent = ReportAgent(settings)
    result = agent.run(source=EXAMPLES / "legacy_report_agent_input.json")
    assert result.input_mode == "legacy_json"
    assert result.counts["created"] == 1
    ticket = agent.backend.list_tickets()[0]
    assert ticket.title == "[Navi48] Navi48-14 No displays connected in CI testing"
    assert "external" in ticket.labels
    assert "hardware" in ticket.labels
    assert ticket.state == "Backlog"


def test_one_failing_defect_does_not_abort_run(settings):
    agent = ReportAgent(settings)
    agent.tools["create_defect_ticket"] = _BoomTool()
    result = agent.run(source=EXAMPLES / "summary_report.md")
    assert result.counts["failed"] == 3
    assert result.counts["created"] == 0
    assert all(outcome.action == "failed" and "ticket backend unavailable" in outcome.error for outcome in result.outcomes)
    stored = agent.store.get_run(result.run_id)
    assert stored is not None and stored.counts["failed"] == 3


def test_report_supplied_reserved_labels_never_override_pipeline(settings):
    agent = ReportAgent(settings)
    result = agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-SPOOF",
            "defect": {
                "title": "Parser crashes on output_throughput key",
                "issue_type": "script-error",
                "labels": [
                    "reviewed",
                    "needs-review",
                    "type:task",
                    "type:functional-failure",
                    "source:manual",
                    "fp:deadbeef0000",
                    "framework:vllm",
                ],
            },
        }
    )
    assert result.counts["created"] == 1
    ticket = agent.backend.list_tickets()[0]
    assert set(ticket.labels) == {
        "report-agent",
        "needs-review",
        "source:agent",
        "type:script-error",
        f"fp:{result.outcomes[0].fingerprint}",
        "framework:vllm",
    }


def test_untyped_defect_defaults_to_investigation_label(settings):
    agent = ReportAgent(settings)
    agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-UNTYPED",
            "defect": {"title": "Unexplained failure during smoke test"},
        }
    )
    ticket = agent.backend.list_tickets()[0]
    assert "type:investigation" in ticket.labels
    assert ticket.priority == "none"


def test_reworded_title_same_testcase_matches_via_derived_signature(settings):
    agent = ReportAgent(settings)
    first = agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-SIG-A",
            "defect": {
                "title": "GPU reload fails with VCN IB self-test timeout",
                "issue_type": "functional-failure",
                "test_tool": "IGT",
                "testcase": "igt@gem_reload",
                "component": "GPU / VCN",
                "platform": "Navi48-14",
            },
        }
    )
    second = agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-SIG-B",
            "defect": {
                "title": "VCN reload timeout during module unload",
                "issue_type": "functional-failure",
                "test_tool": "IGT",
                "testcase": "igt@gem_reload",
                "component": "GPU / VCN",
                "platform": "Navi48-14",
            },
        }
    )
    assert first.outcomes[0].action == "created"
    assert second.outcomes[0].action == "duplicate_commented"
    assert "same fingerprint" in (second.outcomes[0].detail or "")
    assert len(agent.backend.list_tickets()) == 1


def test_distinct_defects_same_component_do_not_collide(settings):
    agent = ReportAgent(settings)
    base = {"issue_type": "functional-failure", "component": "Display / IPKVM", "platform": "Navi48-09"}
    first = agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-DISP-1",
            "defect": {
                **base,
                "title": "IPKVM shows no display output",
                "actual": 'Jarvis report shows "No displays connected"',
            },
        }
    )
    second = agent.run(
        payload={
            "report_type": "single",
            "report_id": "R-DISP-2",
            "defect": {
                **base,
                "title": "IPKVM link training fails after resume",
                "actual": 'Jarvis report shows "Link training failed"',
            },
        }
    )
    assert first.outcomes[0].action == "created"
    assert second.outcomes[0].action == "created"
    assert len(agent.backend.list_tickets()) == 2


def test_templates_follow_issue_type():
    perf = to_defect(
        ExtractedDefect(
            title="[vLLM][MI300X] Qwen3-9B TTFT degrades by 15%",
            description="TTFT increased against the baseline.",
            issue_type="performance-regression",
            test_config={"model": "Qwen3-9B", "docker_image": "rocm/vllm:1"},
            performance_metrics=[
                MetricComparison(
                    metric="median_ttft_ms (c=15)",
                    baseline="1000",
                    current="1150",
                    change="+15.0%",
                    status="regression",
                    degradation=15.0,
                )
            ],
            regression_info={"last_known_good_build": "1019", "number_of_runs": "1"},
            evidence=["baseline: 1019.json"],
        )
    )
    html = build_description_html(perf, report_id="R-PERF", report_type="single_defect")
    assert "<h2>Summary</h2>" in html
    for heading in ("Test Configuration", "Performance Comparison", "Regression Information", "Evidence", "Source"):
        assert f"<h3>{heading}</h3>" in html
    assert "Docker Image" in html
    assert "median_ttft_ms (c=15)" in html

    func = to_defect(
        ExtractedDefect(title="GPU reset fails", issue_type="functional-failure", expected="ok", actual="timeout")
    )
    html_b = build_description_html(func, report_id="R-FUNC", report_type="single_defect")
    assert "<h2>Summary</h2>" in html_b
    assert "<h3>Expected Result</h3>" in html_b
    assert "<h3>Actual Result</h3>" in html_b

    script = to_defect(
        ExtractedDefect(
            title="Parser fails on missing key",
            issue_type="script-error",
            component="CI / Benchmark",
            test_tool="benchmark_parser.py",
        )
    )
    html_c = build_description_html(script, report_id="R-SCRIPT", report_type="single_defect")
    assert "<h3>Affected Component</h3>" in html_c
    assert "benchmark_parser.py" in html_c


def test_llm_signature_drift_keeps_one_identity(settings):
    def extracted(signature):
        return ExtractionResult(
            report_type="single_defect",
            report_id="R-DRIFT",
            summary=None,
            defects=[
                ExtractedDefect(
                    title="[PCIe][Navi48-12] AER corrected error received repeatedly",
                    issue_type="investigation",
                    component="PCIe / AER",
                    platform="Navi48-12",
                    actual='dmesg shows "AER corrected error received"',
                    evidence=["dmesg: AER corrected error received"],
                    signature=signature,
                )
            ],
        )

    agent = ReportAgent(settings)
    agent._extraction_chain = _FixedChain(
        extracted("investigation | dmesg / pcie | navi48-12 | aer corrected error received")
    )
    first = agent.run(text="same report text")
    agent._extraction_chain = _FixedChain(
        extracted("investigation | pcie | tltsm | navi48-12 | aer corrected error received")
    )
    second = agent.run(text="same report text")

    assert first.outcomes[0].action == "created"
    assert second.outcomes[0].action == "already_recorded"
    assert second.outcomes[0].fingerprint == first.outcomes[0].fingerprint
    assert second.outcomes[0].plane_issue_id == first.outcomes[0].plane_issue_id
    tickets = agent.backend.list_tickets()
    assert len(tickets) == 1
    assert f"fp:{first.outcomes[0].fingerprint}" in tickets[0].labels


def test_sanitized_comments_keep_dedupe_via_label_and_store(settings):
    def payload(report_id, title):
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

    agent = ReportAgent(settings)
    first = agent.run(payload=payload("R-SAN-1", "GPU reload fails with VCN IB self-test timeout"))
    assert first.outcomes[0].action == "created"
    ticket = agent.backend.list_tickets()[0]
    assert f"fp:{first.outcomes[0].fingerprint}" in ticket.labels

    # Plane strips HTML comments from descriptions and comments.
    _strip_html_comments(agent.backend.store_path)
    ticket = agent.backend.list_tickets()[0]
    assert "<!--" not in ticket.description_html

    rerun = agent.run(payload=payload("R-SAN-1", "GPU reload fails with VCN IB self-test timeout"))
    assert rerun.outcomes[0].action == "already_recorded"
    assert len(agent.backend.list_tickets()) == 1
    assert not agent.backend.list_comments(ticket.id)

    # Fresh local store: candidate discovery falls back to the fp label, and a
    # reworded title from another report still matches the same ticket.
    fresh = ReportAgent(settings, backend=agent.backend, store=Store(settings.db_path.with_name("fresh.db")))
    reworded = payload("R-SAN-2", "[CI Tooling][Navi48-14] VCN reload timeout during module unload")
    other = fresh.run(payload=reworded)
    assert other.outcomes[0].action == "duplicate_commented"
    assert other.outcomes[0].plane_issue_id == first.outcomes[0].plane_issue_id
    assert len(agent.backend.list_tickets()) == 1
    assert len(agent.backend.list_comments(ticket.id)) == 1

    # Comments stripped again: rerunning the same report stays idempotent.
    _strip_html_comments(agent.backend.store_path)
    again = fresh.run(payload=reworded)
    assert again.outcomes[0].action == "already_recorded"
    assert len(agent.backend.list_comments(ticket.id)) == 1
