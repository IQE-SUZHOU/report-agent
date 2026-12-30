from __future__ import annotations

import re

from .dedupe import defect_fingerprint, derive_signature
from .models import DEFAULT_ISSUE_TYPE, ISSUE_TYPES, Defect, ExtractedDefect, MetricComparison, Priority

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

_TITLE_PREFIX_RE = re.compile(
    r"^(?:(?:defect|bug|issue)\s*#?\s*\d+\s*[:.\-]\s*|\d+[\.\)]\s+)", re.IGNORECASE
)
TITLE_MAX_LEN = 160
MAX_LABELS = 5

RESERVED_LABEL_PREFIXES = ("type:", "source:", "fp:")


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
    # unknown impact stays "none" (see ticket-management-best-practices §7); a reviewer assigns priority later
    return mapped or "none"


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


def is_reserved_label(label: str) -> bool:
    return clean_label(label).casefold().startswith(RESERVED_LABEL_PREFIXES)


def effective_issue_type(defect: Defect) -> str:
    return defect.issue_type or DEFAULT_ISSUE_TYPE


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


def _clean_title(raw_title: str) -> str:
    title = re.sub(r"\s+", " ", raw_title or "").strip()
    title = _TITLE_PREFIX_RE.sub("", title).strip()
    return title[:TITLE_MAX_LEN].strip()


def _clean_mapping(mapping: dict[str, str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in (mapping or {}).items():
        normalized_key = re.sub(r"[\s\-]+", "_", str(key).strip().lower())
        normalized_key = re.sub(r"_+", "_", normalized_key).strip("_")
        text = str(value).strip() if value is not None else ""
        if normalized_key and text:
            result[normalized_key] = text
    return result


def _split_reserved_labels(
    labels: list[str], issue_type: str | None
) -> tuple[list[str], str | None]:
    """Drop pipeline-managed label namespaces; promote a single valid `type:*` label to issue_type."""
    kept: list[str] = []
    promoted: str | None = None
    for raw in labels:
        label = clean_label(raw)
        if not label:
            continue
        low = label.casefold()
        if low.startswith("type:"):
            candidate = low.split(":", 1)[1].strip()
            if promoted is None and issue_type is None and candidate in ISSUE_TYPES:
                promoted = candidate
            continue
        if low.startswith("source:") or low.startswith("fp:"):
            continue
        kept.append(label)
    return kept, promoted


def _clean_metrics(metrics: list[MetricComparison] | None) -> list[MetricComparison]:
    cleaned: list[MetricComparison] = []
    for item in metrics or []:
        metric = clean_label(item.metric)
        if not metric:
            continue
        cleaned.append(
            MetricComparison(
                metric=metric,
                baseline=item.baseline.strip(),
                current=item.current.strip(),
                change=item.change.strip(),
                status=item.status.strip(),
                degradation=item.degradation,
            )
        )
    return cleaned


def to_defect(raw: ExtractedDefect, *, exclude_labels: set[str] | None = None) -> Defect:
    title = _clean_title(raw.title or "")
    if not title:
        raise ValueError("defect title must not be empty")
    component = _clean_text(raw.component)
    platform = _clean_text(raw.platform)
    severity = _clean_text(raw.severity)
    description = (raw.description or "").strip()
    labels, promoted_type = _split_reserved_labels(raw.labels, raw.issue_type)
    issue_type = raw.issue_type or promoted_type
    environment = _clean_text(raw.environment)
    test_tool = _clean_text(raw.test_tool)
    testcase = _clean_text(raw.testcase)
    actual = _clean_text(raw.actual)
    evidence = _clean_list(raw.evidence)
    signature = _clean_text(raw.signature)
    if not signature:
        signature = derive_signature(
            issue_type=issue_type,
            test_tool=test_tool,
            testcase=testcase,
            component=component,
            platform=platform,
            actual=actual,
            evidence=evidence,
        )
    defect = Defect(
        title=title,
        description=description,
        severity=severity,
        priority=resolve_priority(severity, raw.priority),
        issue_type=issue_type,  # type: ignore[arg-type]
        signature=signature,
        component=component,
        platform=platform,
        environment=environment,
        test_tool=test_tool,
        testcase=testcase,
        test_config=_clean_mapping(raw.test_config),
        performance_metrics=_clean_metrics(raw.performance_metrics),
        regression_info=_clean_mapping(raw.regression_info),
        steps_to_reproduce=_clean_list(raw.steps_to_reproduce),
        expected=_clean_text(raw.expected),
        actual=actual,
        evidence=evidence,
        labels=clean_labels(labels, exclude=exclude_labels)[:MAX_LABELS],
        source_ref=_clean_text(raw.source_ref),
    )
    defect.fingerprint = defect_fingerprint(defect)
    return defect
