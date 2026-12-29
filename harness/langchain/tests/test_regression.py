import copy
import json

import pytest

from report_agent.agent import ReportAgent
from report_agent.regression import compare_benchmarks, verdict_to_defect
from report_agent.render import parse_marker

from conftest import EXAMPLES


def _load(name):
    return json.loads((EXAMPLES / "ai_benchmark" / name).read_text(encoding="utf-8"))


def test_example_1019_vs_1021_is_no_regression_with_attribution():
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    verdict = compare_benchmarks(baseline, candidate, baseline_ref="1019", candidate_ref="1021")

    assert verdict.verdict == "no_regression"
    assert verdict.comparable is True
    assert verdict.confidence == "low"  # floating nightly image + trial-level request mismatch
    assert any("trial" in issue for issue in verdict.comparability_issues)
    assert any("Pin the container image" in step for step in verdict.verification_steps)
    main_rows = [row for row in verdict.metric_table if row.metric.startswith(("median_", "output_"))]
    assert main_rows and all(row.status in {"improved", "ok"} for row in main_rows)
    assert any("container_info.image_name" in item for item in verdict.changed_items)
    for group in ("hardwareConfigs", "softwareConfigs", "commands.server_command", "parameters"):
        assert group in verdict.ruled_out_items
    assert verdict.signature.startswith("performance-regression | vllm | Qwen/Qwen3.5-9B")
    assert verdict_to_defect(verdict, baseline, candidate) is None


def test_ten_percent_degradation_is_regression():
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["performance_metrics"]["output_token_throughput_tok_s"] = 76.23 * 0.9
    verdict = compare_benchmarks(baseline, candidate)
    row = next(r for r in verdict.metric_table if r.metric.startswith("output_token_throughput_tok_s (c=15)"))
    assert row.status == "regression"
    assert row.degradation == pytest.approx(10.0, abs=0.2)
    assert verdict.verdict == "regression"
    assert verdict.confidence == "low"


def test_warning_tier_stays_inconclusive_until_confirmed():
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["performance_metrics"]["median_ttft_ms"] = 6453.51 * 1.07
    verdict = compare_benchmarks(baseline, candidate)
    row = next(r for r in verdict.metric_table if r.metric.startswith("median_ttft_ms (c=15)"))
    assert row.status == "warning"
    assert verdict.verdict == "inconclusive"
    assert any("Rerun" in step for step in verdict.verification_steps)


def test_alert_tier_produces_high_priority_template_a_defect():
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["performance_metrics"]["median_ttft_ms"] = 6453.51 * 1.25
    verdict = compare_benchmarks(baseline, candidate, baseline_ref="1019", candidate_ref="1021")
    assert verdict.verdict == "regression"

    worst = max((row for row in verdict.metric_table if row.status == "regression"), key=lambda row: row.degradation)
    assert worst.degradation == pytest.approx(25.0, abs=0.1)

    defect = verdict_to_defect(verdict, baseline, candidate, baseline_ref="1019", candidate_ref="1021")
    assert defect is not None
    assert defect.issue_type == "performance-regression"
    assert defect.priority == "high"
    assert defect.title.startswith("[vLLM]")
    assert "25%" in defect.title
    assert defect.signature.startswith("performance-regression | vllm | Qwen/Qwen3.5-9B")
    assert defect.test_config["model"] == "Qwen/Qwen3.5-9B"
    assert defect.test_config["concurrency"] == "15"
    assert defect.regression_info["last_known_good_build"] == baseline["testMetadata"]["id"]
    assert defect.regression_info["first_known_bad_build"] == candidate["testMetadata"]["id"]
    assert any(row.status == "regression" for row in defect.performance_metrics)
    assert "framework:vllm" in defect.labels
    assert "symptom:latency-increase" in defect.labels


def test_failed_candidate_status_is_a_reliability_regression():
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["status"] = "failed"
    verdict = compare_benchmarks(baseline, candidate)
    assert verdict.verdict == "regression"
    assert any("candidate run status" in issue for issue in verdict.reliability_issues)


def test_kv_cache_drop_is_warning_only():
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    main = max(candidate["test_results"], key=lambda row: row["parameters"]["maximum_request_concurrency"])
    main["resource_metrics"]["available_kv_cache_gib"] *= 0.9
    verdict = compare_benchmarks(baseline, candidate)
    kv_row = next(row for row in verdict.metric_table if row.metric.startswith("available_kv_cache_gib"))
    assert kv_row.status == "warning"
    assert verdict.verdict == "no_regression"


def test_incomparable_pairs_yield_inconclusive():
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["parameters"]["input-len"] = 1024
    candidate["test_results"][0]["extra"]["measurement_basis"] = "warm_prefix_cache"
    verdict = compare_benchmarks(baseline, candidate)
    assert verdict.verdict == "inconclusive"
    assert verdict.comparable is False
    assert verdict.comparability_issues


def test_unpaired_results_yield_inconclusive():
    baseline = {
        "test_results": [
            {
                "model_name": "m",
                "task_type": "t",
                "framework_mode": "f",
                "index": 1,
                "parameters": {"maximum_request_concurrency": 1},
                "performance_metrics": {"median_ttft_ms": 10},
            }
        ]
    }
    candidate = copy.deepcopy(baseline)
    candidate["test_results"][0]["index"] = 99
    verdict = compare_benchmarks(baseline, candidate)
    assert verdict.verdict == "inconclusive"
    assert verdict.comparable is False


def test_missing_test_results_yield_inconclusive():
    verdict = compare_benchmarks({"test_results": []}, {"test_results": []})
    assert verdict.verdict == "inconclusive"
    assert verdict.comparable is False


def test_regression_defect_files_template_a_ticket(settings):
    baseline = _load("benchmark-summary-1019.json")
    candidate = _load("benchmark-summary-1021.json")
    candidate["test_results"][1]["performance_metrics"]["output_token_throughput_tok_s"] = 76.23 * 0.75
    verdict = compare_benchmarks(baseline, candidate, baseline_ref="1019", candidate_ref="1021")
    defect = verdict_to_defect(verdict, baseline, candidate, baseline_ref="1019", candidate_ref="1021")
    assert defect is not None

    payload = {
        "report_type": "single",
        "report_id": "regression-1019-vs-1021",
        "source": "regression-analysis",
        "defect": defect.model_dump(),
    }
    agent = ReportAgent(settings)
    result = agent.run(payload=payload)
    assert result.counts["created"] == 1
    ticket = agent.backend.list_tickets()[0]
    assert "type:performance-regression" in ticket.labels
    assert "source:agent" in ticket.labels
    for heading in ("Test Configuration", "Performance Comparison", "Regression Information"):
        assert f"<h3>{heading}</h3>" in ticket.description_html
    marker = parse_marker(ticket.description_html)
    assert marker is not None and marker.report_id == "regression-1019-vs-1021"


def test_cli_parser_accepts_regression():
    from report_agent.__main__ import build_parser

    args = build_parser().parse_args(["regression", "a.json", "b.json", "--file", "--json"])
    assert args.command == "regression"
    assert args.baseline == "a.json"
    assert args.candidate == "b.json"
    assert args.file is True
