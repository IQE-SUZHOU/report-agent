from __future__ import annotations

import re

from .dedupe import fingerprint
from .models import Defect, ExtractedDefect, Priority

_SEVERITY_TO_PRIORITY: dict[str, Priority] = {
    "p0": "urgent",
    "critical": "urgent",
    "blocker": "urgent",
    "urgent": "urgent",
    "sev0": "urgent",
    "p1": "high",
    "high": "high",
    "major": "high",
    "sev1": "high",
    "p2": "medium",
    "medium": "medium",
    "normal": "medium",
    "moderate": "medium",
    "sev2": "medium",
    "p3": "low",
    "low": "low",
    "minor": "low",
    "sev3": "low",
    "p4": "low",
    "trivial": "low",
    "p5": "none",
    "none": "none",
}

_VALID_PRIORITIES = {"urgent", "high", "medium", "low", "none"}

_SEVERITY_TOKEN = re.compile(r"(p[0-5]|critical|blocker|urgent|high|major|medium|normal|moderate|low|minor|trivial|none|sev[0-3])")


def priority_for_severity(severity: str | None) -> Priority | None:
    if not severity:
        return None
    match = _SEVERITY_TOKEN.search(severity.strip().lower())
    if not match:
        return None
    return _SEVERITY_TO_PRIORITY.get(match.group(1))


def resolve_priority(severity: str | None, priority: str | None) -> Priority:
    if priority and priority.strip().lower() in _VALID_PRIORITIES:
        return priority.strip().lower()  # type: ignore[return-value]
    mapped = priority_for_severity(severity)
    return mapped or "medium"


def clean_label(label: str) -> str:
    return re.sub(r"\s+", " ", label).strip()


def clean_labels(labels: list[str], exclude: set[str] | None = None) -> list[str]:
    excluded = {item.casefold() for item in (exclude or set())}
    seen: set[str] = set()
    result: list[str] = []
    for raw in labels:
        label = clean_label(raw)
        if not label or label.casefold() in excluded or label.casefold() in seen:
            continue
        seen.add(label.casefold())
        result.append(label)
    return result


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def _clean_list(values: list[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        text = clean_label(value)
        if text:
            result.append(text)
    return result


def to_defect(raw: ExtractedDefect, *, exclude_labels: set[str] | None = None) -> Defect:
    title = re.sub(r"\s+", " ", raw.title or "").strip()
    if not title:
        raise ValueError("defect title must not be empty")
    component = _clean_text(raw.component)
    platform = _clean_text(raw.platform)
    severity = _clean_text(raw.severity)
    description = (raw.description or "").strip()
    defect = Defect(
        title=title,
        description=description,
        severity=severity,
        priority=resolve_priority(severity, raw.priority),
        component=component,
        platform=platform,
        environment=_clean_text(raw.environment),
        test_tool=_clean_text(raw.test_tool),
        testcase=_clean_text(raw.testcase),
        steps_to_reproduce=_clean_list(raw.steps_to_reproduce),
        expected=_clean_text(raw.expected),
        actual=_clean_text(raw.actual),
        evidence=_clean_list(raw.evidence),
        labels=clean_labels(raw.labels, exclude=exclude_labels),
        source_ref=_clean_text(raw.source_ref),
    )
    defect.fingerprint = fingerprint(defect.title, defect.component, defect.platform)
    return defect
