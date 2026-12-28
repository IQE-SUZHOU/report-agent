from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

Priority = Literal["urgent", "high", "medium", "low", "none"]
ReportType = Literal["single_defect", "test_summary"]
OutcomeAction = Literal["created", "duplicate_commented", "already_recorded", "failed"]
ReviewStatus = Literal["pending", "approved", "rejected"]

NATIVE_SCHEMA = "defect-report/1.0"
LEGACY_SCHEMA = "report-agent-input/1.0"


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ExtractedDefect(BaseModel):
    """Structured defect produced by the LLM extraction chain."""

    title: str = Field(description="Concise defect title, same language as the report")
    description: str = Field(default="", description="Defect detail/summary in markdown. Do not invent facts.")
    severity: str | None = Field(default=None, description="Severity as written in the report, e.g. P1, major, critical")
    priority: Priority | None = Field(
        default=None, description="Plane priority inferred from severity when unambiguous, otherwise null"
    )
    component: str | None = Field(default=None, description="Owning component/subsystem, e.g. 'GPU / SMU'")
    platform: str | None = Field(default=None, description="Hardware platform or device under test, e.g. Navi48-14")
    environment: str | None = Field(default=None, description="OS / kernel / driver / toolchain details")
    test_tool: str | None = Field(default=None, description="Test framework or tool, e.g. IGT, KFDAISTest")
    testcase: str | None = Field(default=None, description="Failing test case name")
    steps_to_reproduce: list[str] = Field(default_factory=list, description="Ordered reproduction steps")
    expected: str | None = Field(default=None, description="Expected result")
    actual: str | None = Field(default=None, description="Actual observed result")
    evidence: list[str] = Field(default_factory=list, description="Log lines, report ids, links from the source")
    labels: list[str] = Field(default_factory=list, description="Short topical tags from the report")
    source_ref: str | None = Field(default=None, description="Reference id/link in the source, e.g. RSL-41313 or CI run #123")


class ExtractionResult(BaseModel):
    report_type: ReportType = Field(
        description="'single_defect' when the input describes one defect, 'test_summary' when it covers a test run with one or more defects"
    )
    report_id: str | None = Field(default=None, description="Explicit report id found in the text, otherwise null")
    summary: str | None = Field(default=None, description="Overall summary of the report or test run")
    defects: list[ExtractedDefect] = Field(description="Every distinct defect found in the report")


class Defect(BaseModel):
    """Normalized defect ready to be filed into Plane."""

    title: str
    description: str = ""
    severity: str | None = None
    priority: Priority = "medium"
    component: str | None = None
    platform: str | None = None
    environment: str | None = None
    test_tool: str | None = None
    testcase: str | None = None
    steps_to_reproduce: list[str] = Field(default_factory=list)
    expected: str | None = None
    actual: str | None = None
    evidence: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    source_ref: str | None = None
    fingerprint: str = ""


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
