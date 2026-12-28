from report_agent.dedupe import fingerprint, match_duplicate, normalize_title, title_similarity
from report_agent.models import Defect
from report_agent.render import (
    build_description_html,
    comment_marker_html,
    has_comment_marker,
    marker_html,
    parse_marker,
)
from ticket_adapter import PlaneIssue


def _defect(title, component="GPU / VCN", platform="Navi48-14"):
    return Defect(
        title=title,
        component=component,
        platform=platform,
        fingerprint=fingerprint(title, component, platform),
    )


def _issue(name, defect=None, report_id="R-1", issue_id="iss-1"):
    html = ""
    if defect is not None:
        html = build_description_html(defect, report_id=report_id, report_type="single_defect")
    return PlaneIssue(id=issue_id, name=name, description_html=html)


def test_normalize_and_fingerprint_stability():
    assert normalize_title("  GPU-Reset: SMU_TIMEOUT!! ") == "gpu reset smu timeout"
    a = fingerprint("GPU Reset fails", "GPU / SMU", "Navi48-14")
    b = fingerprint("gpu reset fails", " gpu / smu ", "navi48-14")
    c = fingerprint("GPU Reset fails", "GPU / SMU", "Navi48-07")
    assert a == b
    assert a != c


def test_title_similarity():
    base = "GPU reload fails with VCN IB self-test timeout"
    assert title_similarity(base, base) == 1.0
    assert title_similarity(base, "GPU reload fails with VCN self-test timeout") >= 0.82
    assert title_similarity(base, "KFDAISTest read-back data pattern mismatch") < 0.3


def test_marker_roundtrip():
    defect = _defect("GPU reset fails")
    html = build_description_html(defect, report_id="R-9", report_type="single_defect", source="ci")
    marker = parse_marker(html)
    assert marker is not None
    assert marker.fp == defect.fingerprint
    assert marker.report_id == "R-9"
    assert marker.component == "GPU / VCN"
    assert marker.platform == "Navi48-14"
    assert marker_html(defect, "R-9") in html

    comment = comment_marker_html("R-9", defect.fingerprint)
    assert has_comment_marker(comment, "R-9", defect.fingerprint)
    assert not has_comment_marker(comment, "R-10", defect.fingerprint)


def test_match_duplicate_by_fingerprint_and_similarity():
    defect = _defect("GPU reload fails with VCN IB self-test timeout")
    existing = _issue(defect.title, defect, report_id="R-1")

    match, reason = match_duplicate(defect, [existing], 0.82)
    assert match is existing
    assert reason == "same fingerprint"

    near = _defect("GPU reload fails with VCN self-test timeout")
    match, reason = match_duplicate(near, [existing], 0.82)
    assert match is existing
    assert "similar title" in reason

    unrelated = _defect("KFDAISTest read-back data pattern mismatch", "Memory / KFD", "Navi48-07")
    match, _ = match_duplicate(unrelated, [existing], 0.82)
    assert match is None


def test_match_duplicate_respects_environment():
    defect = _defect("GPU reset fails", "GPU / SMU", "Navi48-14")
    existing = _issue(defect.title, defect)

    other_env = _defect("GPU reset fails", "Display / IPKVM", "Navi48-09")
    match, _ = match_duplicate(other_env, [existing], 0.82)
    assert match is None

    no_marker = _issue(defect.title)
    match, _ = match_duplicate(other_env, [no_marker], 0.82)
    assert match is no_marker
