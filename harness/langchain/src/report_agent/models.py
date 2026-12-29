from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field, field_validator

Priority = Literal["urgent", "high", "medium", "low", "none"]
ReportType = Literal["single_defect", "test_summary"]
OutcomeAction = Literal["created", "duplicate_commented", "already_recorded", "failed"]
ReviewStatus = Literal["pending", "approved", "rejected"]
IssueType = Literal[
    "performance-regression",
    "functional-failure",
    "accuracy-regression",
    "script-error",
    "infrastructure",
    "environment",
    "flaky-test",
    "investigation",
    "improvement",
    "task",
]
ISSUE_TYPES: tuple[str, ...] = get_args(IssueType)
DEFAULT_ISSUE_TYPE = "investigation"
Verdict = Literal["regression", "no_regression", "inconclusive"]
Confidence = Literal["high", "medium", "low"]

NATIVE_SCHEMA = "defect-report/1.0"
LEGACY_SCHEMA = "report-agent-input/1.0"


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _string_mapping(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, str] = {}
    for key, item in value.items():
        if item is None:
            continue
        text = str(item).strip()
        if text:
            result[str(key)] = text
    return result


class MetricComparison(BaseModel):
    """One row of a performance comparison table."""

    metric: str
    baseline: str = ""
    current: str = ""
    change: str = ""
    status: str = ""
    degradation: float | None = None

    @field_validator("metric", "baseline", "current", "change", "status", mode="before")
    @classmethod
    def _stringify(cls, value: Any) -> str:
        return "" if value is None else str(value)


class ExtractedDefect(BaseModel):
    """Structured defect produced by the LLM extraction chain."""

    title: str = Field(description="Concise defect title, same language as the report")
    description: str = Field(default="", description="Defect detail/summary in markdown. Do not invent facts.")
    severity: str | None = Field(default=None, description="Severity as written in the report, e.g. P1, major, critical")
    priority: Priority | None = Field(
        default=None, description="Ticket priority inferred from severity when unambiguous, otherwise null"
    )
    issue_type: IssueType | None = Field(
        default=None,
        description="One primary classification: performance-regression, functional-failure, accuracy-regression, "
        "script-error, infrastructure, environment, flaky-test, investigation, improvement, task; null when inconclusive",
    )
    signature: str | None = Field(
        default=None,
        description="Deterministic lower-case '|' separated failure signature, e.g. "
        "'script-error | benchmark_parser.py | KeyError | output_throughput' or "
        "'performance-regression | vllm | llama-3.1-70b | mi300x | fp16 | tp8 | workload-profile | throughput | release-branch'",
    )
    component: str | None = Field(default=None, description="Owning component/subsystem, e.g. 'GPU / SMU'")
    platform: str | None = Field(default=None, description="Hardware platform or device under test, e.g. Navi48-14")
    environment: str | None = Field(default=None, description="OS / kernel / driver / toolchain details")
    test_tool: str | None = Field(default=None, description="Test framework or tool, e.g. IGT, KFDAISTest")
    testcase: str | None = Field(default=None, description="Failing test case name")
    test_config: dict[str, str] = Field(
        default_factory=dict,
        description="Structured test configuration when stated: model, framework, framework_version, rocm_version, "
        "hardware, gpu_count, precision, tensor_parallelism, batch_size, input_length, output_length, concurrency, "
        "docker_image, commit_sha",
    )
    performance_metrics: list[MetricComparison] = Field(
        default_factory=list,
        description="Performance comparison rows (metric, baseline, current, change) for regression defects",
    )
    regression_info: dict[str, str] = Field(
        default_factory=dict,
        description="Regression context: last_known_good_build, first_known_bad_build, regression_threshold, "
        "reproduction_rate, number_of_runs",
    )
    steps_to_reproduce: list[str] = Field(default_factory=list, description="Ordered reproduction steps")
    expected: str | None = Field(default=None, description="Expected result")
    actual: str | None = Field(default=None, description="Observed actual result")
    evidence: list[str] = Field(default_factory=list, description="Log lines, report ids, links from the source")
    labels: list[str] = Field(default_factory=list, description="Short topical tags from the report")
    source_ref: str | None = Field(default=None, description="Reference id/link in the source, e.g. RSL-41313 or CI run #123")

    @field_validator("test_config", "regression_info", mode="before")
    @classmethod
    def _coerce_mapping(cls, value: Any) -> dict[str, str]:
        return _string_mapping(value)

    @field_validator("performance_metrics", mode="before")
    @classmethod
    def _coerce_metrics(cls, value: Any) -> list:
        return value if isinstance(value, list) else []


class ExtractionResult(BaseModel):
    report_type: ReportType = Field(
        description="'single_defect' when the input describes one defect, 'test_summary' when it covers a test run with one or more defects"
    )
    report_id: str | None = Field(default=None, description="Explicit report id found in the text, otherwise null")
    summary: str | None = Field(default=None, description="Overall summary of the report or test run")
    defects: list[ExtractedDefect] = Field(description="Every distinct defect found in the report")


class Defect(BaseModel):
    """Normalized defect ready to be filed into a ticket."""

    title: str
    description: str = ""
    severity: str | None = None
    priority: Priority = "none"
    issue_type: IssueType | None = None
    signature: str | None = None
    component: str | None = None
    platform: str | None = None
    environment: str | None = None
    test_tool: str | None = None
    testcase: str | None = None
    test_config: dict[str, str] = Field(default_factory=dict)
    performance_metrics: list[MetricComparison] = Field(default_factory=list)
    regression_info: dict[str, str] = Field(default_factory=dict)
    steps_to_reproduce: list[str] = Field(default_factory=list)
    expected: str | None = None
    actual: str | None = None
    evidence: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    source_ref: str | None = None
    fingerprint: str = ""


class RegressionVerdict(BaseModel):
    """Structured outcome of a baseline-vs-candidate benchmark comparison."""

    verdict: Verdict
    confidence: Confidence = "low"
    comparable: bool = True
    comparability_issues: list[str] = Field(default_factory=list)
    reliability_issues: list[str] = Field(default_factory=list)
    metric_table: list[MetricComparison] = Field(default_factory=list)
    changed_items: list[str] = Field(default_factory=list)
    ruled_out_items: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    verification_steps: list[str] = Field(default_factory=list)
    signature: str = ""
    summary: str = ""


class ParsedReport(BaseModel):
    report_id: str
    report_type: ReportType
    input_mode: Literal["json", "legacy_json", "text"]
    source: str | None = None
    reporter: str | None = None
    summary: str | None = None
    content_hash: str = ""
    defects: list[Defect]


class DefectOutcome(BaseModel):
    index: int
    title: str
    fingerprint: str
    action: OutcomeAction
    plane_issue_id: str | None = None
    plane_issue_identifier: str | None = None
    plane_issue_url: str | None = None
    review_id: str | None = None
    priority: Priority | None = None
    severity: str | None = None
    detail: str | None = None
    error: str | None = None


class RunResult(BaseModel):
    run_id: str
    report_id: str
    report_type: ReportType
    input_mode: str
    llm_mode: str
    plane_backend: str
    summary: str | None = None
    counts: dict[str, int]
    outcomes: list[DefectOutcome]
    created_at: str


class ReviewItem(BaseModel):
    id: str
    run_id: str
    defect_index: int
    plane_issue_id: str
    plane_issue_identifier: str | None = None
    plane_issue_url: str | None = None
    title: str
    snapshot: dict
    status: ReviewStatus
    created_at: str
    updated_at: str
    decided_at: str | None = None
    reviewer: str | None = None
    note: str | None = None
