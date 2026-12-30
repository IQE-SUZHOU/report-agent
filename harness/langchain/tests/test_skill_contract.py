from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import get_args

import pytest

from report_agent import defects, dedupe, llm, models, regression, render, reviews, skills as report_skills
from report_agent.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
SKILLS = ROOT / "skills"
DOCS = ROOT / "docs"

_SKILL_NAMES = ("failure-analysis", "regression-analysis", "report-generation")
_ALLOWED_SKILL_DIRS = {"references", "assets", "scripts"}
_VALID_PRIORITIES = set(get_args(models.Priority))

_TEMPLATE_ASSETS = {
    "performance": "assets/template-a.md",
    "functional": "assets/template-b.md",
    "script": "assets/template-c.md",
    "generic": "assets/template-generic.md",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _skill_files(skill: str) -> list[Path]:
    return sorted(path for path in (SKILLS / skill).rglob("*") if path.is_file())


def _skill_text(skill: str) -> str:
    return "\n".join(
        _read(path) for path in _skill_files(skill) if path.suffix in {".md", ".json", ".html"}
    )


def _table_rows(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(set(cell) <= {"-", " ", ":"} for cell in cells):
            continue
        rows.append(cells)
    return rows


def _markdown_headings(text: str) -> list[tuple[int, str]]:
    headings: list[tuple[int, str]] = []
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"^(#{2,3})\s+(.+?)\s*$", line)
        if match:
            headings.append((len(match.group(1)), match.group(2)))
    return headings


def _sample_defect(template: str) -> models.Defect:
    common = dict(
        title="Sample defect",
        description="Sample description.",
        severity="P1",
        priority="high",
        component="GPU / VCN",
        platform="Navi48-14",
        environment="Ubuntu 24.04",
        test_tool="IGT",
        testcase="igt@gem_reload",
        steps_to_reproduce=["step one", "step two"],
        expected="expected result",
        actual="actual result",
        evidence=["log line one"],
        labels=["sample"],
        source_ref="RSL-1",
    )
    if template == "performance":
        return models.Defect(
            **common,
            issue_type="performance-regression",
            test_config={"model": "Qwen/Qwen3.5-9B", "framework": "vllm"},
            performance_metrics=[
                models.MetricComparison(
                    metric="median_ttft_ms", baseline="1", current="2", change="+100.0%"
                )
            ],
            regression_info={"number_of_runs": "1"},
        )
    if template == "functional":
        return models.Defect(**common, issue_type="functional-failure")
    if template == "script":
        return models.Defect(**common, issue_type="script-error")
    return models.Defect(**common, issue_type="investigation")


# ---- skill format ----


@pytest.mark.parametrize("skill", _SKILL_NAMES)
def test_skill_follows_agent_skill_format(skill):
    base = SKILLS / skill
    skill_md = base / "SKILL.md"
    assert skill_md.is_file()
    for entry in base.iterdir():
        if entry.is_dir():
            assert entry.name in _ALLOWED_SKILL_DIRS, entry
        else:
            assert entry.name == "SKILL.md", entry

    text = _read(skill_md)
    assert text.startswith("---\n")
    end = text.find("\n---\n", 4)
    assert end != -1
    frontmatter = text[4:end]
    body = text[end + len("\n---\n") :]

    name_match = re.search(r"^name:\s*(\S+)\s*$", frontmatter, re.MULTILINE)
    assert name_match is not None
    assert name_match.group(1) == skill
    assert re.fullmatch(r"[a-z0-9-]+", name_match.group(1))

    desc_match = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE)
    assert desc_match is not None
    description = desc_match.group(1).strip()
    assert description and not description.startswith(("|", ">"))
    assert len(description) <= 1024
    assert "Use " in description

    assert len(body.splitlines()) < 500

    for path in _skill_files(skill):
        if path.suffix in {".md", ".json", ".html"}:
            assert "TODO:" not in _read(path)

    for rel in re.findall(r"\]\(([^)]+)\)", text):
        target = rel.split("#", 1)[0]
        if not target or "://" in target or target.startswith("mailto:"):
            continue
        assert (base / target).resolve().is_file(), (skill, rel)


@pytest.mark.parametrize("skill", _SKILL_NAMES)
def test_skill_references_the_authority_doc(skill):
    text = _read(SKILLS / skill / "SKILL.md")
    assert "ticket-management-best-practices.md" in text


# ---- runtime skill loading ----


def test_extraction_prompt_is_assembled_from_failure_analysis_skill():
    prompt = report_skills.failure_analysis_prompt(SKILLS)
    for heading in ("## Workflow", "## Rules", "# Defect output contract"):
        assert heading in prompt, heading
    for issue_type in models.ISSUE_TYPES:
        assert f"`{issue_type}`" in prompt, issue_type
    assert str(defects.TITLE_MAX_LEN) in prompt
    assert str(defects.MAX_LABELS) in prompt
    assert dedupe.SIGNATURE_SEPARATOR in prompt
    assert '"fingerprint"' in prompt
    assert '"single_defect"' in prompt and '"test_summary"' in prompt
    assert not prompt.lstrip().startswith("---")
    assert "\nname: failure-analysis\n" not in prompt


def test_extraction_chain_system_message_is_the_skill_prompt(settings):
    chain = llm.build_extraction_chain(settings)
    system = chain.first.messages[0]
    assert system.content == report_skills.failure_analysis_prompt(settings.skills_dir)
    assert "Failure Analysis" in system.content


def test_extraction_prompt_reads_configured_skills_dir(tmp_path):
    skill_dir = tmp_path / "failure-analysis"
    shutil.copytree(SKILLS / "failure-analysis", skill_dir)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(_read(skill_md) + "\nRuntime marker: skill-dir-override\n", encoding="utf-8")

    prompt = report_skills.failure_analysis_prompt(tmp_path)
    assert "skill-dir-override" in prompt

    (skill_dir / "references" / "output-contract.md").unlink()
    with pytest.raises(FileNotFoundError, match="output-contract.md"):
        report_skills.failure_analysis_prompt(tmp_path)


# ---- failure-analysis contract ----


def test_priority_table_matches_code():
    text = _read(SKILLS / "failure-analysis" / "SKILL.md")
    checked = 0
    for cells in _table_rows(text):
        if len(cells) != 2:
            continue
        severity_cell, priority_cell = cells
        priority = priority_cell.strip("`").split("(")[0].strip()
        if priority not in _VALID_PRIORITIES:
            continue
        lower = severity_cell.lower()
        if "unknown" in lower or "missing" in lower:
            assert defects.resolve_priority(None, None) == priority
            checked += 1
            continue
        for token in [part.strip() for part in severity_cell.split("/")]:
            if not token:
                continue
            assert defects.priority_for_severity(token) == priority, (token, priority)
            checked += 1
    assert checked >= 10


def test_failure_analysis_lists_all_issue_types_and_constraints():
    text = _read(SKILLS / "failure-analysis" / "SKILL.md")
    for issue_type in models.ISSUE_TYPES:
        assert f"`{issue_type}`" in text, issue_type
    assert str(defects.TITLE_MAX_LEN) in text
    assert str(defects.MAX_LABELS) in text
    assert dedupe.SIGNATURE_SEPARATOR in text
    for prefix in defects.RESERVED_LABEL_PREFIXES:
        assert prefix in text


def test_defect_output_example_matches_schema():
    data = json.loads(_read(SKILLS / "failure-analysis" / "assets" / "defect-output.example.json"))
    assert set(data) == set(models.Defect.model_fields)
    defect = models.Defect.model_validate(data)
    assert defect.issue_type in models.ISSUE_TYPES
    assert defect.priority in _VALID_PRIORITIES
    assert defect.signature and dedupe.SIGNATURE_SEPARATOR in defect.signature
    assert defect.fingerprint == dedupe.defect_fingerprint(defect)
    assert 0 < len(defect.labels) <= defects.MAX_LABELS
    assert not any(defects.is_reserved_label(label) for label in defect.labels)


def test_failure_analysis_documents_signature_derivation():
    from report_agent.dedupe import derive_signature

    text = _read(SKILLS / "failure-analysis" / "SKILL.md")
    assert "<issue_type> | <test_tool> | <testcase> | <component> | <platform>" in text
    assert "<error phrase>" in text
    derived = derive_signature(
        issue_type="functional-failure",
        test_tool="IGT",
        testcase="igt@gem_reload",
        component="GPU / VCN",
        platform="Navi48-14",
    )
    assert derived == "functional-failure | igt | igt@gem_reload | gpu / vcn | navi48-14"
    assert derived in text
    phrase_signature = derive_signature(
        issue_type="functional-failure",
        component="Display / IPKVM",
        platform="Navi48-09",
        actual='Jarvis report shows "No displays connected"',
    )
    assert phrase_signature == "functional-failure | display / ipkvm | navi48-09 | no displays connected"
    assert phrase_signature in text


def test_dedupe_threshold_matches_skills():
    default = str(Settings.model_fields["dedupe_similarity_threshold"].default)
    assert default in _read(SKILLS / "failure-analysis" / "SKILL.md")
    assert default in _read(SKILLS / "regression-analysis" / "SKILL.md")


# ---- regression-analysis contract ----


def test_issue_types_match_best_practices_taxonomy():
    text = _read(DOCS / "ticket-management-best-practices.md")
    documented = set(re.findall(r"type:([a-z][a-z0-9-]*)", text))
    assert documented == set(models.ISSUE_TYPES)


def test_regression_thresholds_match_best_practices():
    text = _read(DOCS / "ticket-management-best-practices.md")

    def pct(value: float) -> str:
        return f"{int(value)}%"

    assert f"Below {pct(regression.TIER_RECORD)}" in text
    assert f"{pct(regression.TIER_RECORD)} to below {pct(regression.TIER_MONITOR)}" in text
    assert f"{pct(regression.TIER_MONITOR)} to below {pct(regression.TIER_RERUN)}" in text
    assert f"{pct(regression.TIER_RERUN)} to below {pct(regression.TIER_ALERT)}" in text
    assert f"{pct(regression.TIER_ALERT)} or more" in text

    skill = _read(SKILLS / "regression-analysis" / "SKILL.md")
    assert f"Below {pct(regression.TIER_RECORD)}" in skill
    assert f"{pct(regression.TIER_RECORD)} to below {pct(regression.TIER_MONITOR)}" in skill
    assert f"{pct(regression.TIER_MONITOR)} to below {pct(regression.TIER_RERUN)}" in skill
    assert f"{pct(regression.TIER_RERUN)} to below {pct(regression.TIER_ALERT)}" in skill
    assert f"{pct(regression.TIER_ALERT)} or more" in skill


def test_regression_skill_matches_code_contract():
    text = _read(SKILLS / "regression-analysis" / "SKILL.md")
    contract = _read(SKILLS / "regression-analysis" / "references" / "verdict-contract.md")
    checklist = _read(SKILLS / "regression-analysis" / "references" / "root-cause-checklist.md")

    for field in models.RegressionVerdict.model_fields:
        assert f"`{field}`" in contract, field
    for value in (*get_args(models.Verdict), *get_args(models.Confidence)):
        assert f"`{value}`" in contract, value
    for metric in regression.MAIN_METRICS:
        assert metric in text, metric
    for field in regression.COMPARABLE_FIELDS:
        assert field in text, field
    for label in regression.METRIC_LABELS.values():
        assert label in text, label
    assert "KV_CACHE_WARN_THRESHOLD" in text
    assert (
        "performance-regression | <framework> | <model> | <gpu> | <precision> | tp<TP> "
        "| <measurement_basis> | <metric> | <branch>"
    ) in text

    for token in (
        "hardwareConfigs",
        "softwareConfigs",
        "container_info.image_name",
        "software_version",
        "commands.client_command",
        "commands.server_command",
        "parameters",
        "extra.measurement_basis",
        "extra.num_prompts",
        "hip_runtime_version",
        "aiter_available",
        "aiter_version",
        "prefix_cache_hit_rate_percent",
        "optimal_concurrency_search",
        "optimal_concurrency",
        "ttft_threshold_ms",
        "probe_workload",
        "search_method",
    ):
        assert token in checklist, token


def test_verdict_example_matches_schema():
    data = json.loads(_read(SKILLS / "regression-analysis" / "assets" / "verdict.example.json"))
    assert set(data) == set(models.RegressionVerdict.model_fields)
    verdict = models.RegressionVerdict.model_validate(data)
    assert verdict.verdict in get_args(models.Verdict)
    assert verdict.confidence in get_args(models.Confidence)
    assert verdict.signature.startswith("performance-regression |")
    for row in data["metric_table"]:
        assert set(row) == set(models.MetricComparison.model_fields)


# ---- report-generation contract ----


def test_template_mapping_covers_all_issue_types():
    assert set(render.TEMPLATE_BY_ISSUE_TYPE) == set(models.ISSUE_TYPES)


def test_template_mapping_matches_skill_table():
    text = _read(SKILLS / "report-generation" / "SKILL.md")
    mapping: dict[str, str] = {}
    for cells in _table_rows(text):
        if len(cells) != 2:
            continue
        issue_cell, template_cell = cells
        if template_cell.startswith("A:"):
            key = "performance"
        elif template_cell.startswith("B:"):
            key = "functional"
        elif template_cell.startswith("C:"):
            key = "script"
        elif template_cell.startswith("Generic"):
            key = "generic"
        else:
            continue
        for issue_type in re.findall(r"`([a-z][a-z0-9-]+)`", issue_cell):
            if issue_type in models.ISSUE_TYPES:
                mapping[issue_type] = key
    assert mapping == render.TEMPLATE_BY_ISSUE_TYPE


def test_report_generation_skill_matches_settings_and_markers():
    text = _read(SKILLS / "report-generation" / "SKILL.md")
    for field in (
        "agent_label",
        "agent_source_label",
        "review_pending_label",
        "review_approved_label",
        "review_rejected_label",
    ):
        default = Settings.model_fields[field].default
        assert default in text, (field, default)

    assert "report-agent:fp=" in text
    assert "report-agent-comment:" in text
    assert "report-agent-review:" in text
    assert reviews.AUDIT_KEY_DECIDED in text

    assert "fp:" in text
    assert render.fingerprint_label("abc123") == "fp:abc123"
    assert render.label_fingerprint(["reviewed", "FP:ABC123"]) == "abc123"
    assert "fp:" in defects.RESERVED_LABEL_PREFIXES

    assert "report-agent:fp=" in render.marker_html(models.Defect(title="t", fingerprint="abc"), "R-1")
    assert "report-agent-comment:" in render.comment_marker_html("R-1", "abc")
    assert "report-agent-review:" in render.review_marker_html("rev-1", "approved", "decided")


@pytest.mark.parametrize("template", sorted(_TEMPLATE_ASSETS))
def test_template_assets_match_renderer_sections(template):
    asset = SKILLS / "report-generation" / _TEMPLATE_ASSETS[template]
    expected = _markdown_headings(_read(asset))
    html = render.build_description_html(
        _sample_defect(template), report_id="R-1", report_type="single_defect"
    )
    actual = [(int(level), text) for level, text in re.findall(r"<h([23])>(.*?)</h\1>", html)]
    assert actual == expected


def test_report_generation_skill_lists_all_section_headings():
    text = _read(SKILLS / "report-generation" / "SKILL.md")
    headings = (
        "Summary",
        "Test Configuration",
        "Performance Comparison",
        "Regression Information",
        "Environment",
        "Steps to Reproduce",
        "Expected Result",
        "Actual Result",
        "Affected Component",
        "Expected Behaviour",
        "Actual Behaviour",
        "Evidence",
        "Source",
    )
    for heading in headings:
        assert heading in text, heading


def test_rendering_contract_matches_renderer_order_and_labels():
    contract = _read(SKILLS / "report-generation" / "references" / "rendering-contract.md")
    template_a = _read(SKILLS / "report-generation" / "assets" / "template-a.md")
    for key in render.TEST_CONFIG_ORDER + render.REGRESSION_INFO_ORDER:
        assert f"`{key}`" in contract, key
    for label in render.KEY_LABEL_OVERRIDES.values():
        assert f"`{label}`" in contract, label
    for key in render.TEST_CONFIG_ORDER:
        assert render.humanize_key(key) in template_a, key
    for key in render.REGRESSION_INFO_ORDER:
        assert render.humanize_key(key) in template_a, key


def test_marker_values_are_sanitized():
    defect = models.Defect(title="t", fingerprint="fp", component="GPU; VCN --> x", platform="P;1")
    marker = render.marker_html(defect, "R;1")
    assert "report_id=R,1;" in marker
    assert "component=GPU, VCN - x;" in marker
    assert "platform=P,1" in marker


def test_comment_templates_match_renderer():
    asset = _read(SKILLS / "report-generation" / "assets" / "comment-templates.md")
    assert "report-agent-comment:" in asset
    assert "report-agent-review:" in asset
    assert "Defect observed again" in asset

    recurrence = render.build_recurrence_comment_html(
        models.Defect(title="t", fingerprint="abc"),
        report_id="R-1",
        report_type="single_defect",
    )
    assert "Defect observed again" in recurrence
    assert "report-agent-comment:" in recurrence

    for action, label in (
        ("approved", "Human review approved"),
        ("rejected", "Human review rejected"),
        ("edited", "Human review updated"),
    ):
        html = render.build_review_comment_html(
            action,
            "reviewer",
            "note",
            review_id="rev-1",
            change_key=reviews.AUDIT_KEY_DECIDED,
            changes=['title: "a" -> "b"'],
        )
        assert label in html
        assert "report-agent-review:" in html
        assert label in asset


def test_rendering_is_deterministic_and_timestamp_free():
    defect = models.Defect(title="t", issue_type="functional-failure", expected="ok", actual="bad")
    first = render.build_description_html(defect, report_id="R-1", report_type="single_defect")
    second = render.build_description_html(defect, report_id="R-1", report_type="single_defect")
    assert first == second
    assert "Time:" not in first


def test_run_report_template_matches_code_contract():
    from report_agent import report

    template = _read(SKILLS / "report-generation" / "assets" / "template-run-report.html")
    tokens = set(re.findall(r"\{\{\s*([a-z_]+)\s*\}\}", template))
    assert tokens == set(report.REPORT_PLACEHOLDERS)
    assert not re.search(r"<script", template, re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=[\"']https?://|@import\s+url\(", template, re.IGNORECASE)

    contract = _read(SKILLS / "report-generation" / "references" / "report-contract.md")
    for placeholder in report.REPORT_PLACEHOLDERS:
        assert f"{{{{{placeholder}}}}}" in contract, placeholder
    for heading in ("Overview", "Counts", "Defects", "Regression Analysis", "Failures"):
        assert heading in template or heading in contract, heading

    skill = _read(SKILLS / "report-generation" / "SKILL.md")
    assert "template-run-report.html" in skill
    assert "report-contract.md" in skill
    assert "REPORT_OUTPUT_DIR" in skill
    assert report.DEFAULT_REPORT_TEMPLATE.is_file()


def test_ticket_management_skill_commands_parse():
    from ticket_adapter.cli import build_parser

    parser = build_parser()
    samples = [
        ["projects", "list"],
        ["tickets", "list"],
        ["tickets", "get", "T-1"],
        ["tickets", "search", "gpu"],
        ["tickets", "create", "--title", "x"],
        ["tickets", "update", "T-1", "--title", "y"],
        ["tickets", "comment", "T-1", "--body", "hi"],
        ["tickets", "comments", "T-1"],
        ["labels", "list"],
        ["labels", "ensure", "a"],
        ["states", "list"],
        ["states", "resolve", "--group", "started"],
    ]
    skill = _read(ROOT / "tools" / "ticket-adapter" / "skills" / "ticket-management" / "SKILL.md")
    for sample in samples:
        parser.parse_args(sample)
        assert f"ticket-adapter {sample[0]} {sample[1]}" in skill
