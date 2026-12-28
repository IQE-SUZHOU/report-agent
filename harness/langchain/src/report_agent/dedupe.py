from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from ticket_adapter.textsim import normalize_title, title_similarity

from .models import Defect
from .render import Marker, parse_marker

if TYPE_CHECKING:
    from ticket_adapter import PlaneIssue


def fingerprint(title: str, component: str | None = None, platform: str | None = None) -> str:
    payload = "|".join(
        [
            normalize_title(title),
            (component or "").strip().lower(),
            (platform or "").strip().lower(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _env_compatible(defect: Defect, marker: Marker | None) -> bool:
    if marker is None:
        return True
    if defect.component and marker.component and defect.component.strip().casefold() != marker.component.strip().casefold():
        return False
    if defect.platform and marker.platform and defect.platform.strip().casefold() != marker.platform.strip().casefold():
        return False
    return True


def match_duplicate(defect: Defect, candidates: list[PlaneIssue], threshold: float) -> tuple[PlaneIssue | None, str]:
    """Pick the most likely existing ticket for a defect, with a human-readable reason."""
    best: tuple[float, PlaneIssue] | None = None
    for issue in candidates:
        marker = parse_marker(issue.description_html)
        if marker and marker.fp and marker.fp == defect.fingerprint:
            return issue, "same fingerprint"
        sim = title_similarity(issue.name, defect.title)
        if sim < threshold or not _env_compatible(defect, marker):
            continue
        if sim >= 1.0:
            return issue, f"identical title (similarity={sim:.2f})"
        if best is None or sim > best[0]:
            best = (sim, issue)
    if best is not None:
        return best[1], f"similar title (similarity={best[0]:.2f})"
    return None, ""
