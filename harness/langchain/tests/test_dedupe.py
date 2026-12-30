from report_agent.dedupe import (
    defect_fingerprint,
    derive_signature,
    extract_error_phrase,
    fingerprint,
    identity_signature,
    match_duplicate,
    normalize_title,
    title_similarity,
)
from report_agent.models import Defect
from report_agent.render import (
    build_description_html,
    comment_marker_html,
    fingerprint_label,
    label_fingerprint,
    has_comment_marker,
    has_review_marker,
    marker_html,
    parse_marker,
    review_marker_html,
)
from ticket_adapter import Ticket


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
    return Ticket(id=issue_id, title=name, description_html=html)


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


def test_identity_signature_decouples_dedupe_from_title():
    signature = "functional-failure | igt | igt@gem_reload | vcn | timeout"
    a = Defect(title="GPU reload fails with VCN IB self-test timeout", signature=signature)
    b = Defect(title="VCN reload timeout (rewritten title)", signature=signature)
    assert identity_signature(a).startswith("sig | ")
    assert defect_fingerprint(a) == defect_fingerprint(b)

    c = Defect(title="Totally different wording", test_tool="IGT", testcase="igt@gem_reload", component="GPU / VCN", platform="Navi48-14")
    d = Defect(title="Another entirely different title", test_tool="igt", testcase="IGT@gem_reload", component="gpu / vcn", platform="navi48-14")
    assert identity_signature(c).startswith("test | ")
    assert defect_fingerprint(c) == defect_fingerprint(d)

    e = Defect(title="GPU reset fails", component="GPU / SMU", platform="Navi48-14")
    assert identity_signature(e) == ""
    assert defect_fingerprint(e) == fingerprint("GPU reset fails", "GPU / SMU", "Navi48-14")


def test_review_marker_roundtrip():
    marker = review_marker_html("rev-1", "approved", "decided")
    assert "report-agent-review:" in marker
    assert has_review_marker(marker, "rev-1", "approved", "decided")
    assert not has_review_marker(marker, "rev-1", "approved", "other-key")
    assert not has_review_marker(marker, "rev-2", "approved", "decided")
    assert not has_review_marker("<p>plain comment</p>", "rev-1", "approved", "decided")


def test_derive_signature_from_testcase_or_error_phrase():
    assert (
        derive_signature(
            issue_type="functional-failure",
            test_tool="IGT",
            testcase="igt@gem_reload",
            component="GPU / VCN",
            platform="Navi48-14",
        )
        == "functional-failure | igt | igt@gem_reload | gpu / vcn | navi48-14"
    )
    assert (
        derive_signature(component="Display / IPKVM", platform="Navi48-09", actual='report shows "No displays connected"')
        == "investigation | display / ipkvm | navi48-09 | no displays connected"
    )
    assert extract_error_phrase(None, ["dmesg: [ 842.117] amdgpu: [VCN] IB self-test timed out"]) == (
        "amdgpu ib self test timed out"
    )
    assert derive_signature(testcase=None, actual=None, evidence=[]) is None
    # same component/platform, different testcases -> distinct signatures (no collision)
    assert derive_signature(testcase="igt@a", component="GPU", platform="X") != derive_signature(
        testcase="igt@b", component="GPU", platform="X"
    )


def test_match_duplicate_by_fingerprint_label_without_marker():
    defect = _defect("GPU reload fails with VCN IB self-test timeout")
    ticket = Ticket(
        id="iss-2",
        title="Completely reworded title",
        description_html="<p>sanitized description without markers</p>",
        labels=[fingerprint_label(defect.fingerprint)],
    )
    match, reason = match_duplicate(defect, [ticket], 0.82)
    assert match is ticket
    assert reason == "same fingerprint"
    assert label_fingerprint(["reviewed", "FP:" + defect.fingerprint.upper()]) == defect.fingerprint
