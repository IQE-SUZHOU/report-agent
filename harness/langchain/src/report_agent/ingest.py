from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ValidationError

from .defects import to_defect
from .models import LEGACY_SCHEMA, NATIVE_SCHEMA, ExtractedDefect, ParsedReport, ReportType

_META_KEYS = {
    "schema_version",
    "report_type",
    "report_id",
    "source",
    "reporter",
    "summary",
    "generated_at",
    "defect",
    "defects",
}


class InputError(ValueError):
    pass


class RawInput(BaseModel):
    text: str
    payload: dict | None = None
    content_hash: str = ""


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_raw(
    source: str | Path | None = None,
    *,
    text: str | None = None,
    payload: dict | None = None,
) -> RawInput:
    provided = sum(item is not None for item in (source, text, payload))
    if provided == 0:
        raise InputError("provide one of: source file path, text, or report payload")
    if provided > 1:
        raise InputError("provide only one of: source file path, text, or report payload")

    if payload is not None:
        if not isinstance(payload, dict):
            raise InputError("structured report payload must be a JSON object")
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return RawInput(text=canonical, payload=payload, content_hash=_hash_text(canonical))

    if source is not None:
        path = Path(source)
        if not path.is_file():
            raise InputError(f"input file not found: {path}")
        try:
            raw_text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise InputError(f"cannot read input file {path}: {exc}") from exc
    else:
        raw_text = text or ""

    if not raw_text.strip():
        raise InputError("report input is empty")

    stripped = raw_text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            canonical = json.dumps(parsed, ensure_ascii=False, sort_keys=True)
            return RawInput(text=canonical, payload=parsed, content_hash=_hash_text(canonical))

    return RawInput(text=raw_text, content_hash=_hash_text(raw_text))


def _auto_report_id(content_hash: str) -> str:
    return f"auto-{content_hash[:12]}"


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _validate_defects(items: list, exclude_labels: set[str] | None = None) -> list:
    if not isinstance(items, list) or not items:
        raise InputError("report contains no defects")
    defects = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise InputError(f"defect at index {index} must be a JSON object")
        try:
            extracted = ExtractedDefect.model_validate(item)
        except ValidationError as exc:
            raise InputError(f"defect at index {index} is invalid: {exc.errors()[0]['msg']}") from exc
        try:
            defects.append(to_defect(extracted, exclude_labels=exclude_labels))
        except ValueError as exc:
            raise InputError(f"defect at index {index} is invalid: {exc}") from exc
    return defects


def parse_structured(payload: dict, content_hash: str) -> ParsedReport | None:
    """Parse native structured reports and legacy report-agent-input/1.0 payloads.

    Returns None when the JSON does not look like a report, so the caller can fall back to LLM extraction.
    """
    schema_version = payload.get("schema_version")
    if schema_version == LEGACY_SCHEMA:
        return _parse_legacy(payload, content_hash)
    if schema_version not in (None, NATIVE_SCHEMA) and not any(k in payload for k in ("report_type", "defect", "defects")):
        return None
    if schema_version is None and not any(k in payload for k in ("report_type", "defect", "defects", "title")):
        return None

    report_type_raw = str(payload.get("report_type") or "").strip().lower()
    has_defect = isinstance(payload.get("defect"), dict)
    defects_raw = payload.get("defects")

    if report_type_raw in ("single", "single_defect"):
        report_type: ReportType = "single_defect"
        items = [payload["defect"]] if has_defect else [_strip_meta(payload)]
    elif report_type_raw in ("summary", "test_summary"):
        report_type = "test_summary"
        items = defects_raw if isinstance(defects_raw, list) else []
    elif has_defect:
        report_type = "single_defect"
        items = [payload["defect"]]
    elif isinstance(defects_raw, list):
        report_type = "test_summary"
        items = defects_raw
    elif "title" in payload:
        report_type = "single_defect"
        items = [_strip_meta(payload)]
    else:
        raise InputError(
            "structured report must contain 'defect' (single) or 'defects' (summary), or set report_type"
        )

    defects = _validate_defects(items)
    return ParsedReport(
        report_id=_optional_str(payload.get("report_id")) or _auto_report_id(content_hash),
        report_type=report_type,
        input_mode="json",
        source=_optional_str(payload.get("source")),
        reporter=_optional_str(payload.get("reporter")),
        summary=_optional_str(payload.get("summary")),
        content_hash=content_hash,
        defects=defects,
    )


def _strip_meta(payload: dict) -> dict:
    return {key: value for key, value in payload.items() if key not in _META_KEYS}


def _parse_legacy(payload: dict, content_hash: str) -> ParsedReport:
    case = payload.get("case_snapshot") if isinstance(payload.get("case_snapshot"), dict) else {}
    disposition = payload.get("final_disposition") if isinstance(payload.get("final_disposition"), dict) else {}
    stages = {
        str(stage.get("stage_id")): stage for stage in payload.get("stages") or [] if isinstance(stage, dict)
    }
    triage = (stages.get("2") or {}).get("payload") or {}
    root_cause = triage.get("root_cause") if isinstance(triage.get("root_cause"), dict) else {}
    classification = disposition.get("classification") if isinstance(disposition.get("classification"), dict) else {}
    pipeline_run = payload.get("pipeline_run") if isinstance(payload.get("pipeline_run"), dict) else {}
    hints = disposition.get("report_hints") if isinstance(disposition.get("report_hints"), dict) else {}

    case_id = _optional_str(payload.get("case_id")) or _optional_str(case.get("ticket_id")) or "unknown"
    title = _optional_str(case.get("title")) or f"{case_id} defect"

    description_parts: list[str] = []
    if _optional_str(root_cause.get("summary")):
        description_parts.append(str(root_cause["summary"]).strip())
    if _optional_str(root_cause.get("detail")):
        description_parts.append(str(root_cause["detail"]).strip())
    fix_status = _optional_str(disposition.get("fix_status"))
    verification = _optional_str(disposition.get("verification_status"))
    if fix_status or verification:
        description_parts.append(f"Fix status: {fix_status or 'n/a'} · Verification: {verification or 'n/a'}")
    residual_risks = [str(item) for item in disposition.get("residual_risks") or [] if str(item).strip()]
    if residual_risks:
        description_parts.append("Residual risks: " + "; ".join(residual_risks))

    env_bits: list[str] = []
    for label, key in (
        ("OS", "os"),
        ("Kernel", "kernel"),
        ("Driver", "driver"),
        ("Test tool", "test_tool"),
        ("CI run", "ci_run"),
        ("Testcase", "testcase"),
    ):
        if _optional_str(case.get(key)):
            env_bits.append(f"{label}: {case[key]}")

    evidence = [
        f"{item.get('id', '')}: {item.get('excerpt', '')} ({item.get('source', '')})".strip()
        for item in payload.get("evidence_registry") or []
        if isinstance(item, dict) and (item.get("excerpt") or item.get("source"))
    ]

    labels: list[str] = []
    for value in [disposition.get("route"), case.get("failure_category"), *(hints.get("themes") or [])]:
        text = _optional_str(value)
        if text and text not in labels:
            labels.append(text)

    component = _optional_str(classification.get("component"))
    if not component:
        type_path = [str(part) for part in classification.get("type_path") or [] if str(part).strip()]
        component = " / ".join(type_path) or None

    ticket_system = _optional_str(case.get("ticket_system")) or "ticket"
    ticket_id = _optional_str(case.get("ticket_id")) or _optional_str(payload.get("case_id"))
    source_ref = f"{ticket_system} {ticket_id}".strip() if ticket_id else case_id

    raw_defect = ExtractedDefect(
        title=title,
        description="\n\n".join(description_parts),
        severity=_optional_str(case.get("severity")),
        component=component,
        platform=_optional_str(case.get("platform")),
        environment="; ".join(env_bits) or None,
        test_tool=_optional_str(case.get("test_tool")),
        testcase=_optional_str(case.get("testcase")),
        evidence=evidence,
        labels=labels,
        source_ref=source_ref,
    )
    defects = _validate_defects([raw_defect.model_dump()])

    pipeline_id = _optional_str(pipeline_run.get("pipeline_id"))
    pipeline_run_id = _optional_str(pipeline_run.get("pipeline_run_id"))
    source = "/".join(bit for bit in (pipeline_id, pipeline_run_id) if bit) or None

    summary_bits = [f"{case_id} · route={disposition.get('route') or 'unknown'}"]
    if _optional_str(case.get("ticket_status")):
        summary_bits.append(f"ticket_status={case['ticket_status']}")
    if _optional_str(payload.get("generated_at")):
        summary_bits.append(f"generated_at={payload['generated_at']}")

    return ParsedReport(
        report_id=_optional_str(payload.get("report_input_id")) or _auto_report_id(content_hash),
        report_type="single_defect",
        input_mode="legacy_json",
        source=source,
        reporter="iqe-pipeline",
        summary=" · ".join(summary_bits),
        content_hash=content_hash,
        defects=defects,
    )
