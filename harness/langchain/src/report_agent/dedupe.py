from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING

from ticket_adapter.textsim import normalize_title, title_similarity

from .models import DEFAULT_ISSUE_TYPE, Defect
from .render import Marker, label_fingerprint, parse_marker

if TYPE_CHECKING:
    from ticket_adapter import Ticket

_QUOTED_RE = re.compile(r"`([^`]{3,120})`|\"([^\"]{3,120})\"|“([^”]{3,120})”")
_BRACKETED_RE = re.compile(r"\[[^\]]*\]")
_VOLATILE_TOKEN_RE = re.compile(r"\b\d[\w.]*", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z\u4e00-\u9fff][a-z0-9\u4e00-\u9fff]*")
_LOG_PREFIXES = {"dmesg", "kernel", "log", "logs", "stdout", "stderr"}
SIGNATURE_SEPARATOR = " | "


def fingerprint(title: str, component: str | None = None, platform: str | None = None) -> str:
    payload = "|".join(
        [
            normalize_title(title),
            (component or "").strip().lower(),
            (platform or "").strip().lower(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _sig_part(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split()).strip().lower()


def extract_error_phrase(actual: str | None, evidence: list[str] | None = None) -> str:
    """Pick a stable error phrase from the reported actual result or evidence."""
    for text in [actual, *(evidence or [])]:
        if not text:
            continue
        match = _QUOTED_RE.search(str(text))
        if match:
            phrase = next(group for group in match.groups() if group)
            normalized = _sig_part(phrase)[:80].strip()
            if normalized:
                return normalized
    for item in evidence or []:
        if not item:
            continue
        cleaned = _VOLATILE_TOKEN_RE.sub(" ", _BRACKETED_RE.sub(" ", str(item)))
        words = _WORD_RE.findall(cleaned.lower())
        if words and words[0] in _LOG_PREFIXES:
            words = words[1:]
        if words:
            return " ".join(words[:8])
    return ""


def derive_signature(
    *,
    issue_type: str | None = None,
    test_tool: str | None = None,
    testcase: str | None = None,
    component: str | None = None,
    platform: str | None = None,
    actual: str | None = None,
    evidence: list[str] | None = None,
) -> str | None:
    """Deterministic signature for a defect without an explicit one.

    Always contains a discriminating segment (testcase or error phrase) so distinct
    defects in the same component/platform never collapse into one identity.
    """
    issue = _sig_part(issue_type) or DEFAULT_ISSUE_TYPE
    if _sig_part(testcase):
        segments = [issue, _sig_part(test_tool), _sig_part(testcase), _sig_part(component), _sig_part(platform)]
        return SIGNATURE_SEPARATOR.join(segment for segment in segments if segment)
    phrase = extract_error_phrase(actual, evidence)
    if phrase:
        segments = [issue, _sig_part(test_tool), _sig_part(component), _sig_part(platform), phrase]
        return SIGNATURE_SEPARATOR.join(segment for segment in segments if segment)
    return None


def normalize_signature(signature: str) -> str:
    return SIGNATURE_SEPARATOR.join(
        part for part in (normalize_title(segment) for segment in signature.split("|")) if part
    )


def identity_signature(defect: Defect) -> str:
    """Deterministic failure identity, decoupled from the human-readable title.

    Priority: explicit failure signature -> testcase tuple -> empty (caller falls back to the title hash).
    """
    if defect.signature and defect.signature.strip():
        normalized = normalize_signature(defect.signature)
        if normalized:
            return f"sig{SIGNATURE_SEPARATOR}{normalized}"
    if defect.testcase and defect.testcase.strip():
        parts = [defect.test_tool, defect.testcase, defect.component, defect.platform]
        normalized = SIGNATURE_SEPARATOR.join(normalize_title(part) for part in parts if part and part.strip())
        if normalized:
            return f"test{SIGNATURE_SEPARATOR}{normalized}"
    return ""


def defect_fingerprint(defect: Defect) -> str:
    signature = identity_signature(defect)
    if signature:
        return hashlib.sha256(signature.encode("utf-8")).hexdigest()[:12]
    return fingerprint(defect.title, defect.component, defect.platform)


def _env_compatible(defect: Defect, marker: Marker | None) -> bool:
    if marker is None:
        return True
    if defect.component and marker.component and defect.component.strip().casefold() != marker.component.strip().casefold():
        return False
    if defect.platform and marker.platform and defect.platform.strip().casefold() != marker.platform.strip().casefold():
        return False
    return True


def match_duplicate(defect: Defect, candidates: list[Ticket], threshold: float) -> tuple[Ticket | None, str]:
    """Pick the most likely existing ticket for a defect, with a human-readable reason."""
    best: tuple[float, Ticket] | None = None
    for issue in candidates:
        marker = parse_marker(issue.description_html)
        stored_fp = (marker.fp if marker else "").strip().casefold() or label_fingerprint(issue.labels)
        if stored_fp and stored_fp == defect.fingerprint.strip().casefold():
            return issue, "same fingerprint"
        sim = title_similarity(issue.title, defect.title)
        if sim < threshold or not _env_compatible(defect, marker):
            continue
        if sim >= 1.0:
            return issue, f"identical title (similarity={sim:.2f})"
        if best is None or sim > best[0]:
            best = (sim, issue)
    if best is not None:
        return best[1], f"similar title (similarity={best[0]:.2f})"
    return None, ""
