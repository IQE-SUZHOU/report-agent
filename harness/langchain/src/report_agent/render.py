from __future__ import annotations

import html
import re
from dataclasses import dataclass

import markdown as md

from .models import Defect, utcnow_iso

_MARKER_RE = re.compile(r"<!--\s*report-agent:(.*?)-->", re.DOTALL)
_COMMENT_MARKER_RE = re.compile(r"<!--\s*report-agent-comment:(.*?)-->", re.DOTALL)
_REVIEW_MARKER_RE = re.compile(r"<!--\s*report-agent-review:(.*?)-->", re.DOTALL)

TEMPLATE_BY_ISSUE_TYPE: dict[str, str] = {
    "performance-regression": "performance",
    "accuracy-regression": "performance",
    "functional-failure": "functional",
    "flaky-test": "functional",
    "script-error": "script",
    "infrastructure": "script",
    "environment": "script",
    "improvement": "script",
    "task": "script",
    "investigation": "generic",
}

TEST_CONFIG_ORDER = (
    "model",
    "framework",
    "framework_version",
    "rocm_version",
    "hardware",
    "gpu_count",
    "precision",
    "tensor_parallelism",
    "batch_size",
    "input_length",
    "output_length",
    "concurrency",
    "docker_image",
    "commit_sha",
)
REGRESSION_INFO_ORDER = (
    "last_known_good_build",
    "first_known_bad_build",
    "regression_threshold",
    "reproduction_rate",
    "number_of_runs",
)
KEY_LABEL_OVERRIDES = {
    "rocm_version": "ROCm Version",
    "gpu_count": "GPU Count",
    "docker_image": "Docker Image",
    "commit_sha": "Commit SHA",
}


@dataclass
class Marker:
    fp: str = ""
    report_id: str = ""
    component: str = ""
    platform: str = ""


def sanitize_marker_value(value: str | None) -> str:
    text = (value or "").strip().replace("-->", "-").replace(";", ",")
    return re.sub(r"\s+", " ", text)


FP_LABEL_PREFIX = "fp:"


def fingerprint_label(fingerprint: str) -> str:
    """Managed label carrying the fingerprint; survives HTML sanitization that strips comments."""
    return f"{FP_LABEL_PREFIX}{sanitize_marker_value(fingerprint)}"


def label_fingerprint(labels: list[str]) -> str:
    for label in labels:
        low = label.strip().casefold()
        if low.startswith(FP_LABEL_PREFIX):
            return low[len(FP_LABEL_PREFIX) :].strip()
    return ""


def marker_html(defect: Defect, report_id: str) -> str:
    return (
        "<!-- report-agent:"
        f"fp={sanitize_marker_value(defect.fingerprint)};"
        f"report_id={sanitize_marker_value(report_id)};"
        f"component={sanitize_marker_value(defect.component)};"
        f"platform={sanitize_marker_value(defect.platform)}"
        " -->"
    )


def parse_marker(description_html: str) -> Marker | None:
    match = _MARKER_RE.search(description_html or "")
    if not match:
        return None
    values: dict[str, str] = {}
    for part in match.group(1).split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        values[key.strip()] = value.strip()
    return Marker(
        fp=values.get("fp", ""),
        report_id=values.get("report_id", ""),
        component=values.get("component", ""),
        platform=values.get("platform", ""),
    )


def comment_marker_html(report_id: str, fingerprint: str) -> str:
    return (
        "<!-- report-agent-comment:"
        f"report_id={sanitize_marker_value(report_id)};"
        f"fp={sanitize_marker_value(fingerprint)}"
        " -->"
    )


def has_comment_marker(comment_html: str, report_id: str, fingerprint: str) -> bool:
    match = _COMMENT_MARKER_RE.search(comment_html or "")
    if not match:
        return False
    return (
        f"report_id={sanitize_marker_value(report_id)}" in match.group(1)
        and f"fp={sanitize_marker_value(fingerprint)}" in match.group(1)
    )


def review_marker_html(review_id: str, action: str, key: str = "") -> str:
    return (
        "<!-- report-agent-review:"
        f"review_id={sanitize_marker_value(review_id)};"
        f"action={sanitize_marker_value(action)};"
        f"key={sanitize_marker_value(key)}"
        " -->"
    )


def has_review_marker(comment_html: str, review_id: str, action: str, key: str = "") -> bool:
    match = _REVIEW_MARKER_RE.search(comment_html or "")
    if not match:
        return False
    body = match.group(1)
    return (
        f"review_id={sanitize_marker_value(review_id)}" in body
        and f"action={sanitize_marker_value(action)}" in body
        and f"key={sanitize_marker_value(key)}" in body
    )


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def _markdown_to_html(text: str) -> str:
    return md.markdown(text, extensions=["extra", "sane_lists"], output_format="html")


def template_for(defect: Defect) -> str:
    return TEMPLATE_BY_ISSUE_TYPE.get(defect.issue_type or "investigation", "generic")


def humanize_key(key: str) -> str:
    if key in KEY_LABEL_OVERRIDES:
        return KEY_LABEL_OVERRIDES[key]
    words = key.replace("-", "_").split("_")
    text = " ".join(word.capitalize() for word in words if word)
    return text.replace("Rocm", "ROCm").replace("Gpu", "GPU")


def _ordered_items(mapping: dict[str, str], order: tuple[str, ...]) -> list[tuple[str, str]]:
    seen: set[str] = set()
    rows: list[tuple[str, str]] = []
    for key in order:
        value = str(mapping.get(key, "")).strip()
        if value:
            rows.append((key, value))
            seen.add(key)
    for key in sorted(mapping):
        if key in seen:
            continue
        value = str(mapping[key] or "").strip()
        if value:
            rows.append((key, value))
    return rows


def _metadata_items(defect: Defect) -> list[tuple[str, str]]:
    rows = [
        ("Severity", defect.severity),
        ("Priority", defect.priority),
        ("Component", defect.component),
        ("Platform", defect.platform),
        ("Environment", defect.environment),
        ("Test tool", defect.test_tool),
        ("Testcase", defect.testcase),
        ("Reference", defect.source_ref),
    ]
    return [(label, value) for label, value in rows if value]


def _test_config_items(defect: Defect) -> list[tuple[str, str]]:
    return [(humanize_key(key), value) for key, value in _ordered_items(defect.test_config, TEST_CONFIG_ORDER)]


def _bullet_html(heading: str, items: list[tuple[str, str]]) -> list[str]:
    if not items:
        return []
    lis = "".join(f"<li><b>{_esc(label)}</b>: {_esc(value)}</li>" for label, value in items)
    return [f"<h3>{_esc(heading)}</h3><ul>{lis}</ul>"]


def _steps_html(defect: Defect) -> list[str]:
    if not defect.steps_to_reproduce:
        return []
    items = "".join(f"<li>{_esc(step)}</li>" for step in defect.steps_to_reproduce)
    return [f"<h3>Steps to Reproduce</h3><ol>{items}</ol>"]


def _block_html(heading: str, value: str | None) -> list[str]:
    if not value:
        return []
    return [f"<h3>{_esc(heading)}</h3><p>{_esc(value)}</p>"]


def _evidence_html(defect: Defect) -> list[str]:
    if not defect.evidence:
        return []
    items = "".join(f"<li>{_esc(item)}</li>" for item in defect.evidence)
    return [f"<h3>Evidence</h3><ul>{items}</ul>"]


def _source_html(report_id: str, report_type: str, source: str | None) -> list[str]:
    source_bits = [f"report {report_id}", report_type]
    if source:
        source_bits.append(f"source: {source}")
    return [f"<h3>Source</h3><p>{_esc(' · '.join(source_bits))}</p>"]


def _render_generic(defect: Defect, report_id: str, report_type: str, source: str | None) -> list[str]:
    parts = ["<h2>Defect Report</h2>"]
    if defect.description:
        parts.append(_markdown_to_html(defect.description))
    parts.extend(_steps_html(defect))
    parts.extend(_block_html("Expected Result", defect.expected))
    parts.extend(_block_html("Actual Result", defect.actual))
    parts.extend(_bullet_html("Environment", _metadata_items(defect) + _test_config_items(defect)))
    parts.extend(_evidence_html(defect))
    parts.extend(_source_html(report_id, report_type, source))
    return parts


def _render_performance(defect: Defect, report_id: str, report_type: str, source: str | None) -> list[str]:
    parts = ["<h2>Summary</h2>"]
    if defect.description:
        parts.append(_markdown_to_html(defect.description))
    elif defect.actual:
        parts.append(f"<p>{_esc(defect.actual)}</p>")
    config_rows = _test_config_items(defect) + _metadata_items(defect)
    if config_rows:
        rows = "".join(f"<tr><td>{_esc(label)}</td><td>{_esc(value)}</td></tr>" for label, value in config_rows)
        parts.append(
            f"<h3>Test Configuration</h3><table><tr><th>Property</th><th>Value</th></tr>{rows}</table>"
        )
    if defect.performance_metrics:
        rows = "".join(
            f"<tr><td>{_esc(row.metric)}</td><td>{_esc(row.baseline)}</td><td>{_esc(row.current)}</td>"
            f"<td>{_esc(row.change)}</td></tr>"
            for row in defect.performance_metrics
        )
        parts.append(
            "<h3>Performance Comparison</h3><table><tr><th>Metric</th><th>Baseline</th><th>Current</th>"
            f"<th>Change</th></tr>{rows}</table>"
        )
    if defect.regression_info:
        items = "".join(
            f"<li><b>{_esc(humanize_key(key))}</b>: {_esc(value)}</li>"
            for key, value in _ordered_items(defect.regression_info, REGRESSION_INFO_ORDER)
        )
        parts.append(f"<h3>Regression Information</h3><ul>{items}</ul>")
    parts.extend(_steps_html(defect))
    parts.extend(_block_html("Expected Result", defect.expected))
    parts.extend(_block_html("Actual Result", defect.actual))
    parts.extend(_evidence_html(defect))
    parts.extend(_source_html(report_id, report_type, source))
    return parts


def _render_functional(defect: Defect, report_id: str, report_type: str, source: str | None) -> list[str]:
    parts = ["<h2>Summary</h2>"]
    if defect.description:
        parts.append(_markdown_to_html(defect.description))
    parts.extend(_bullet_html("Environment", _metadata_items(defect) + _test_config_items(defect)))
    parts.extend(_steps_html(defect))
    parts.extend(_block_html("Expected Result", defect.expected))
    parts.extend(_block_html("Actual Result", defect.actual))
    parts.extend(_evidence_html(defect))
    parts.extend(_source_html(report_id, report_type, source))
    return parts


def _render_script(defect: Defect, report_id: str, report_type: str, source: str | None) -> list[str]:
    parts = ["<h2>Summary</h2>"]
    if defect.description:
        parts.append(_markdown_to_html(defect.description))
    parts.extend(_bullet_html("Affected Component", _metadata_items(defect) + _test_config_items(defect)))
    parts.extend(_steps_html(defect))
    parts.extend(_block_html("Expected Behaviour", defect.expected))
    parts.extend(_block_html("Actual Behaviour", defect.actual))
    parts.extend(_evidence_html(defect))
    parts.extend(_source_html(report_id, report_type, source))
    return parts


_RENDERERS = {
    "generic": _render_generic,
    "performance": _render_performance,
    "functional": _render_functional,
    "script": _render_script,
}


def build_description_html(
    defect: Defect,
    *,
    report_id: str,
    report_type: str,
    source: str | None = None,
) -> str:
    parts = _RENDERERS[template_for(defect)](defect, report_id, report_type, source)
    parts.append(marker_html(defect, report_id))
    return "\n".join(parts)


def build_recurrence_comment_html(
    defect: Defect,
    *,
    report_id: str,
    report_type: str,
    source: str | None = None,
) -> str:
    lines = [
        "<p><b>Defect observed again</b> (filed by report-agent)</p>",
        f"<p>Report: {_esc(report_id)} ({_esc(report_type)})"
        + (f" · source: {_esc(source)}" if source else "")
        + "</p>",
        f"<p>Severity: {_esc(defect.severity or 'n/a')} · Priority: {_esc(defect.priority)}</p>",
    ]
    if defect.environment:
        lines.append(f"<p>Environment: {_esc(defect.environment)}</p>")
    if defect.actual:
        lines.append(f"<p>Observed: {_esc(defect.actual)}</p>")
    if defect.evidence:
        items = "".join(f"<li>{_esc(item)}</li>" for item in defect.evidence)
        lines.append(f"<ul>{items}</ul>")
    lines.append(f"<p>{comment_marker_html(report_id, defect.fingerprint)}</p>")
    return "\n".join(lines)


def build_review_comment_html(
    action: str,
    reviewer: str | None,
    note: str | None,
    *,
    review_id: str | None = None,
    change_key: str = "",
    changes: list[str] | None = None,
) -> str:
    labels = {
        "approved": "Human review approved",
        "rejected": "Human review rejected",
        "edited": "Human review updated",
    }
    head = labels.get(action, f"Human review ({action})")
    bits = [f"<b>{_esc(head)}</b>"]
    if reviewer:
        bits.append(f"Reviewer: {_esc(reviewer)}")
    bits.append(f"Time: {_esc(utcnow_iso())}")
    text = " · ".join(bits)
    if note:
        text += f"<br/>{_esc(note)}"
    parts = [f"<p>[report-agent] {text}</p>"]
    if changes:
        items = "".join(f"<li>{_esc(line)}</li>" for line in changes)
        parts.append(f"<ul>{items}</ul>")
    if review_id:
        parts.append(f"<p>{review_marker_html(review_id, action, change_key)}</p>")
    return "\n".join(parts)
