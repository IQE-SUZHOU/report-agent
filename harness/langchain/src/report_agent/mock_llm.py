from __future__ import annotations

import re

from .dedupe import derive_signature
from .models import ISSUE_TYPES, ExtractedDefect, ExtractionResult

_DEFECT_HEADING_RE = re.compile(
    r"^(?:(?:\d+[\.\)]\s*)?(?:defect|bug|issue)\s*(?:#?\s*\d+)?|\d+[\.\)])\s*[:\-]?\s*(.+)$",
    re.IGNORECASE,
)

_META_KEYS = {
    "severity": "severity",
    "priority": "priority",
    "component": "component",
    "platform": "platform",
    "environment": "environment",
    "testcase": "testcase",
    "test case": "testcase",
    "test tool": "test_tool",
    "test_tool": "test_tool",
    "labels": "labels",
    "tags": "labels",
    "reference": "source_ref",
    "ref": "source_ref",
    "source ref": "source_ref",
    "case id": "source_ref",
    "report id": "report_id",
    "report_id": "report_id",
    "report no": "report_id",
    "type": "issue_type",
    "issue type": "issue_type",
    "issue_type": "issue_type",
    "signature": "signature",
    "failure signature": "signature",
    "model": "tc:model",
    "framework": "tc:framework",
    "framework version": "tc:framework_version",
    "rocm version": "tc:rocm_version",
    "hardware": "tc:hardware",
    "gpu count": "tc:gpu_count",
    "precision": "tc:precision",
    "tensor parallelism": "tc:tensor_parallelism",
    "batch size": "tc:batch_size",
    "input length": "tc:input_length",
    "output length": "tc:output_length",
    "concurrency": "tc:concurrency",
    "docker image": "tc:docker_image",
    "commit sha": "tc:commit_sha",
}

_META_LINE_RE = re.compile(r"^\s*[-*]?\s*\*{0,2}([A-Za-z][A-Za-z _-]*?)\*{0,2}\s*:\s*(.+?)\s*$")

_BLOCK_HEADS = [
    ("steps", re.compile(r"^\s*\*{0,2}(?:steps?(?:\s+to\s+reproduce)?|repro(?:duction)?\s+steps?)\*{0,2}\s*:?\s*(.*)$", re.IGNORECASE)),
    ("expected", re.compile(r"^\s*\*{0,2}expected(?:\s+(?:result|behaviou?r))?\*{0,2}\s*:?\s*(.*)$", re.IGNORECASE)),
    ("actual", re.compile(r"^\s*\*{0,2}actual(?:\s+(?:result|behaviou?r))?\*{0,2}\s*:?\s*(.*)$", re.IGNORECASE)),
    ("evidence", re.compile(r"^\s*\*{0,2}(?:evidence|logs?|attachments?)\*{0,2}\s*:?\s*(.*)$", re.IGNORECASE)),
]

_REPORT_ID_RE = re.compile(
    r"(?:report\s*(?:id|no\.?|number))\s*:\s*([A-Za-z0-9][A-Za-z0-9_\-\.]*)",
    re.IGNORECASE,
)
_SUMMARY_LINE_RE = re.compile(r"^\s*[-*]?\s*\*{0,2}(?:result|summary)\*{0,2}\s*:\s*(.+?)\s*$", re.IGNORECASE)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[\.\)])\s+(.*)$")
_LABEL_SPLIT_RE = re.compile(r"\s*[,;]\s*")
_TITLE_LINE_RE = re.compile(r"^\*{0,2}title\*{0,2}\s*:\s*(.+?)\s*$", re.IGNORECASE)
_TITLE_PREFIX_RE = re.compile(r"^(?:defect\s+report|bug\s+report)\s*[:\-]?\s*", re.IGNORECASE)
_PROMPT_PREFIX_RE = re.compile(r"^\s*Report content to analyze\s*:\s*", re.IGNORECASE)


def _clean_title(title: str) -> str:
    text = title.replace("*", " ").strip().strip(":- ")
    text = re.sub(r"\s+", " ", text)
    return text[:160] or "Untitled defect"


def _strip_bullet(line: str) -> str:
    match = _BULLET_RE.match(line)
    if match:
        return match.group(1).strip().strip("*").strip()
    return line.strip().strip("*").strip()


def _match_block_head(line: str) -> tuple[str, str] | None:
    for name, pattern in _BLOCK_HEADS:
        match = pattern.match(line)
        if match:
            return name, match.group(1).strip().strip("*").strip()
    return None


def _parse_section(title: str, body: str) -> ExtractedDefect:
    fields: dict[str, str | None] = {
        "severity": None,
        "priority": None,
        "issue_type": None,
        "signature": None,
        "component": None,
        "platform": None,
        "environment": None,
        "testcase": None,
        "test_tool": None,
        "source_ref": None,
    }
    test_config: dict[str, str] = {}
    labels: list[str] = []
    steps: list[str] = []
    expected_parts: list[str] = []
    actual_parts: list[str] = []
    evidence: list[str] = []
    prose: list[str] = []
    block: str | None = None

    def push(target: str, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if target == "steps":
            steps.append(text)
        elif target == "expected":
            expected_parts.append(text)
        elif target == "actual":
            actual_parts.append(text)
        elif target == "evidence":
            evidence.append(text)

    for raw_line in body.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            block = None
            continue
        meta = _META_LINE_RE.match(line)
        if meta and meta.group(1).strip().lower() in _META_KEYS:
            key = _META_KEYS[meta.group(1).strip().lower()]
            value = meta.group(2).strip()
            block = None
            if key == "labels":
                labels.extend(item for item in _LABEL_SPLIT_RE.split(value) if item)
            elif key == "report_id":
                pass
            elif key.startswith("tc:"):
                test_config[key.split(":", 1)[1]] = value
            elif key == "issue_type":
                candidate = value.strip().lower()
                if candidate in ISSUE_TYPES:
                    fields["issue_type"] = candidate
            else:
                fields[key] = value
            continue
        head = _match_block_head(line)
        if head is not None:
            block, inline = head
            push(block, inline)
            continue
        if block is not None:
            if _BULLET_RE.match(line):
                push(block, _strip_bullet(line))
            elif block in ("expected", "actual"):
                push(block, line.strip())
            continue
        prose.append(line.strip())

    actual_text = " ".join(actual_parts) or None
    signature = fields["signature"]
    if not signature:
        signature = derive_signature(
            issue_type=fields["issue_type"],
            test_tool=fields["test_tool"],
            testcase=fields["testcase"],
            component=fields["component"],
            platform=fields["platform"],
            actual=actual_text,
            evidence=evidence,
        )
    return ExtractedDefect(
        title=title,
        description="\n".join(prose),
        severity=fields["severity"],
        priority=fields["priority"].strip().lower() if fields["priority"] else None,
        issue_type=fields["issue_type"],  # type: ignore[arg-type]
        signature=signature,
        component=fields["component"],
        platform=fields["platform"],
        environment=fields["environment"],
        test_tool=fields["test_tool"],
        testcase=fields["testcase"],
        test_config=test_config,
        steps_to_reproduce=steps,
        expected=" ".join(expected_parts) or None,
        actual=actual_text,
        evidence=evidence,
        labels=labels,
        source_ref=fields["source_ref"],
    )


def _split_sections(text: str) -> tuple[list[tuple[str, str]], str]:
    """Return (defect sections, preamble text)."""
    sections: list[tuple[str, list[str]]] = []
    preamble_lines: list[str] = []
    current_title: str | None = None
    current_body: list[str] = []

    for line in text.splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            heading_text = heading.group(2).strip()
            match = _DEFECT_HEADING_RE.match(heading_text) if level >= 2 else None
            if match:
                if current_title is not None:
                    sections.append((current_title, current_body))
                current_title = _clean_title(match.group(1))
                current_body = []
                continue
            if current_title is not None:
                if level <= 2:
                    sections.append((current_title, current_body))
                    current_title = None
                    current_body = []
                else:
                    current_body.append(f"{heading_text}:")
                continue
            preamble_lines.append(line)
            continue
        if current_title is not None:
            current_body.append(line)
        else:
            preamble_lines.append(line)

    if current_title is not None:
        sections.append((current_title, current_body))
    return [(title, "\n".join(body)) for title, body in sections], "\n".join(preamble_lines)


def _single_title(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip()
        else:
            match = _TITLE_LINE_RE.match(stripped)
            title = match.group(1) if match else stripped
        title = _TITLE_PREFIX_RE.sub("", title).strip()
        return _clean_title(title)
    return "Untitled defect"


def _strip_title_line(text: str) -> str:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#") or _TITLE_LINE_RE.match(stripped) or _TITLE_PREFIX_RE.match(stripped):
            return "\n".join(lines[index + 1 :])
        return text
    return ""


def _extract_summary(preamble: str) -> str | None:
    for line in preamble.splitlines():
        match = _SUMMARY_LINE_RE.match(line)
        if match:
            return match.group(1).strip()
    for line in preamble.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            candidate = stripped.lstrip("-* ").strip()
            if candidate and not _META_LINE_RE.match(stripped):
                return candidate
    return None


def extract_report(text: str) -> ExtractionResult:
    """Deterministic offline stand-in for the LLM extraction chain (used when no model key is configured)."""
    sections, preamble = _split_sections(text)
    report_id_match = _REPORT_ID_RE.search(text)
    report_id = report_id_match.group(1) if report_id_match else None

    if sections:
        defects = [_parse_section(title, body) for title, body in sections]
        report_type = "test_summary" if len(defects) > 1 else "single_defect"
        summary = _extract_summary(preamble) if report_type == "test_summary" else None
        return ExtractionResult(report_type=report_type, report_id=report_id, summary=summary, defects=defects)

    title = _single_title(text)
    defect = _parse_section(title, _strip_title_line(text))
    return ExtractionResult(report_type="single_defect", report_id=report_id, summary=None, defects=[defect])


def extract_from_messages(value: object) -> ExtractionResult:
    if hasattr(value, "to_messages"):
        messages = value.to_messages()
        for message in reversed(messages):
            if getattr(message, "type", "") == "human":
                content = message.content
                if isinstance(content, list):
                    text = " ".join(
                        str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content
                    )
                else:
                    text = str(content)
                text = _PROMPT_PREFIX_RE.sub("", text)
                return extract_report(text)
        return ExtractionResult(report_type="single_defect", report_id=None, summary=None, defects=[])
    if isinstance(value, dict):
        return extract_report(str(value.get("text", "")))
    return extract_report(str(value))
