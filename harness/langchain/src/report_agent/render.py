from __future__ import annotations

import html
import re
from dataclasses import dataclass

import markdown as md

from .models import Defect, utcnow_iso

_MARKER_RE = re.compile(r"<!--\s*report-agent:(.*?)-->", re.DOTALL)
_COMMENT_MARKER_RE = re.compile(r"<!--\s*report-agent-comment:(.*?)-->", re.DOTALL)


@dataclass
class Marker:
    fp: str = ""
    report_id: str = ""
    component: str = ""
    platform: str = ""


def _sanitize_marker_value(value: str | None) -> str:
    text = (value or "").strip().replace("-->", "-").replace(";", ",")
    return re.sub(r"\s+", " ", text)


def marker_html(defect: Defect, report_id: str) -> str:
    return (
        "<!-- report-agent:"
        f"fp={_sanitize_marker_value(defect.fingerprint)};"
        f"report_id={_sanitize_marker_value(report_id)};"
        f"component={_sanitize_marker_value(defect.component)};"
        f"platform={_sanitize_marker_value(defect.platform)}"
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
        f"report_id={_sanitize_marker_value(report_id)};"
        f"fp={_sanitize_marker_value(fingerprint)}"
        " -->"
    )


def has_comment_marker(comment_html: str, report_id: str, fingerprint: str) -> bool:
    match = _COMMENT_MARKER_RE.search(comment_html or "")
    if not match:
        return False
    return (
        f"report_id={_sanitize_marker_value(report_id)}" in match.group(1)
        and f"fp={_sanitize_marker_value(fingerprint)}" in match.group(1)
    )


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def _markdown_to_html(text: str) -> str:
    return md.markdown(text, extensions=["extra", "sane_lists"], output_format="html")


def build_description_html(
    defect: Defect,
    *,
    report_id: str,
    report_type: str,
    source: str | None = None,
) -> str:
    parts: list[str] = ["<h2>Defect Report</h2>"]

    if defect.description:
        parts.append(_markdown_to_html(defect.description))

    if defect.steps_to_reproduce:
        items = "".join(f"<li>{_esc(step)}</li>" for step in defect.steps_to_reproduce)
        parts.append(f"<h3>Steps to Reproduce</h3><ol>{items}</ol>")

    if defect.expected:
        parts.append(f"<h3>Expected Result</h3><p>{_esc(defect.expected)}</p>")

    if defect.actual:
        parts.append(f"<h3>Actual Result</h3><p>{_esc(defect.actual)}</p>")

    env_rows = [
        ("Severity", defect.severity),
        ("Priority", defect.priority),
        ("Component", defect.component),
        ("Platform", defect.platform),
        ("Environment", defect.environment),
        ("Test tool", defect.test_tool),
        ("Testcase", defect.testcase),
        ("Reference", defect.source_ref),
    ]
    env_items = "".join(f"<li><b>{_esc(label)}</b>: {_esc(value)}</li>" for label, value in env_rows if value)
    if env_items:
        parts.append(f"<h3>Environment</h3><ul>{env_items}</ul>")

    if defect.evidence:
        items = "".join(f"<li>{_esc(item)}</li>" for item in defect.evidence)
        parts.append(f"<h3>Evidence</h3><ul>{items}</ul>")

    source_bits = [f"report {report_id}", report_type]
    if source:
        source_bits.append(f"source: {source}")
    parts.append(f"<h3>Source</h3><p>{_esc(' · '.join(source_bits))}</p>")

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


def build_review_comment_html(action: str, reviewer: str | None, note: str | None) -> str:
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
    return f"<p>[report-agent] {text}</p>"
