import pytest

from report_agent.defects import MAX_LABELS, TITLE_MAX_LEN, priority_for_severity, resolve_priority, to_defect
from report_agent.dedupe import fingerprint
from report_agent.ingest import InputError, load_raw, parse_structured
from report_agent.mock_llm import extract_report
from report_agent.models import ExtractedDefect

from conftest import EXAMPLES


def _single_payload():
    return {
        "schema_version": "defect-report/1.0",
        "report_type": "single",
        "report_id": "DR-1",
        "source": "manual-qa",
        "defect": {
            "title": "GPU reset fails with SMU timeout",
            "description": "Reset hangs",
            "severity": "P1",
            "component": "GPU / SMU",
            "platform": "Navi48-14",
            "steps_to_reproduce": ["boot", "reset"],
            "labels": ["smu", "smu", " gpu-reset "],
        },
    }


def _summary_payload():
    return {
        "schema_version": "defect-report/1.0",
        "report_type": "summary",
        "report_id": "SR-1",
        "summary": "regression round 42",
        "defects": [
            {"title": "Defect A", "severity": "P2", "component": "Display"},
            {"title": "Defect B", "severity": "critical", "platform": "Navi48-07"},
        ],
    }


def test_priority_mapping():
    assert priority_for_severity("P0") == "urgent"
    assert priority_for_severity("critical") == "urgent"
    assert priority_for_severity("P1 / high") == "high"
    assert priority_for_severity("major") == "high"
    assert priority_for_severity("P2") == "medium"
    assert priority_for_severity("minor") == "low"
    assert priority_for_severity(None) is None
    assert priority_for_severity("unknown-level") is None
    assert resolve_priority("P1", None) == "high"
    assert resolve_priority(None, None) == "none"
    assert resolve_priority("P3", "urgent") == "urgent"


def test_to_defect_normalizes_and_fingerprints():
    raw = ExtractedDefect.model_validate(_single_payload()["defect"])
    defect = to_defect(raw)
    assert defect.title == "GPU reset fails with SMU timeout"
    assert defect.priority == "high"
    assert defect.labels == ["smu", "gpu-reset"]
    assert len(defect.fingerprint) == 12
    again = to_defect(raw)
    assert again.fingerprint == defect.fingerprint


def test_to_defect_caps_labels_and_bounds_title():
    raw = ExtractedDefect.model_validate(
        {
            "title": "Defect 1: " + "x" * 200,
            "labels": [f"tag-{i}" for i in range(8)],
        }
    )
    defect = to_defect(raw)
    assert len(defect.title) == TITLE_MAX_LEN
    assert defect.title.startswith("xxx")
    assert defect.labels == [f"tag-{i}" for i in range(MAX_LABELS)]


def test_to_defect_issue_type_signature_and_test_config():
    raw = ExtractedDefect.model_validate(
        {
            "title": "Defect 1: GPU reload fails",
            "issue_type": "functional-failure",
            "signature": "functional-failure | igt | igt@gem_reload | vcn | timeout",
            "test_config": {"Model": "Qwen/Qwen3.5-9B", "Docker-Image": "rocm/vllm:1", "empty": " "},
            "labels": ["type:task", "source:manual", "vcn", "needs-review"],
        }
    )
    defect = to_defect(raw)
    assert defect.title == "GPU reload fails"
    assert defect.issue_type == "functional-failure"
    assert defect.signature == "functional-failure | igt | igt@gem_reload | vcn | timeout"
    assert defect.test_config == {"model": "Qwen/Qwen3.5-9B", "docker_image": "rocm/vllm:1"}
    # reserved label namespaces are stripped; managed labels are filtered later at filing
    assert defect.labels == ["vcn", "needs-review"]


def test_type_label_promotes_to_issue_type_only_when_unset():
    raw = ExtractedDefect.model_validate(
        {
            "title": "Parser fails",
            "labels": ["type:script-error", "type:functional-failure", "source:agent", "fp:deadbeef0000"],
        }
    )
    defect = to_defect(raw)
    assert defect.issue_type == "script-error"
    assert defect.labels == []


def test_unknown_severity_maps_to_none_priority():
    defect = to_defect(ExtractedDefect.model_validate({"title": "Something broke"}))
    assert defect.priority == "none"
    assert defect.issue_type is None


def test_invalid_issue_type_is_rejected():
    with pytest.raises(InputError):
        parse_structured(
            {"report_type": "single", "defect": {"title": "X", "issue_type": "made-up"}},
            "hash",
        )


def test_to_defect_derives_signature_from_testcase_and_preserves_explicit():
    explicit = to_defect(
        ExtractedDefect.model_validate(
            {"title": "GPU fails", "testcase": "igt@gem_reload", "signature": "custom | signature | x"}
        )
    )
    assert explicit.signature == "custom | signature | x"

    derived = to_defect(
        ExtractedDefect.model_validate(
            {
                "title": "GPU fails",
                "issue_type": "functional-failure",
                "test_tool": "IGT",
                "testcase": "igt@gem_reload",
                "component": "GPU / VCN",
                "platform": "Navi48-14",
            }
        )
    )
    assert derived.signature == "functional-failure | igt | igt@gem_reload | gpu / vcn | navi48-14"

    reworded = to_defect(
        ExtractedDefect.model_validate(
            {
                "title": "Completely different wording",
                "issue_type": "functional-failure",
                "test_tool": "IGT",
                "testcase": "igt@gem_reload",
                "component": "GPU / VCN",
                "platform": "Navi48-14",
            }
        )
    )
    assert reworded.fingerprint == derived.fingerprint


def test_to_defect_derives_signature_from_error_phrase_without_testcase():
    raw = ExtractedDefect.model_validate(
        {
            "title": "Display smoke test fails",
            "issue_type": "functional-failure",
            "component": "Display / IPKVM",
            "platform": "Navi48-09",
            "actual": 'Jarvis report shows "No displays connected"',
        }
    )
    defect = to_defect(raw)
    assert defect.signature == "functional-failure | display / ipkvm | navi48-09 | no displays connected"

    other = to_defect(
        ExtractedDefect.model_validate(
            {
                "title": "Display smoke test fails",
                "issue_type": "functional-failure",
                "component": "Display / IPKVM",
                "platform": "Navi48-09",
                "actual": 'Jarvis report shows "Pixel clock drift"',
            }
        )
    )
    assert other.signature != defect.signature
    assert other.fingerprint != defect.fingerprint


def test_to_defect_leaves_signature_empty_without_discriminating_facts():
    defect = to_defect(
        ExtractedDefect.model_validate(
            {"title": "GPU reset fails", "component": "GPU / SMU", "platform": "Navi48-14"}
        )
    )
    assert defect.signature is None
    assert defect.fingerprint == fingerprint("GPU reset fails", "GPU / SMU", "Navi48-14")


def test_parse_native_single_and_summary():
    raw = load_raw(payload=_single_payload())
    parsed = parse_structured(raw.payload, raw.content_hash)
    assert parsed is not None
    assert parsed.report_type == "single_defect"
    assert parsed.report_id == "DR-1"
    assert parsed.input_mode == "json"
    assert len(parsed.defects) == 1
    assert parsed.defects[0].priority == "high"

    raw = load_raw(payload=_summary_payload())
    parsed = parse_structured(raw.payload, raw.content_hash)
    assert parsed is not None
    assert parsed.report_type == "test_summary"
    assert parsed.summary == "regression round 42"
    assert [d.title for d in parsed.defects] == ["Defect A", "Defect B"]
    assert [d.priority for d in parsed.defects] == ["medium", "urgent"]


def test_parse_native_validation_errors():
    with pytest.raises(InputError):
        parse_structured({"report_type": "summary", "defects": []}, "hash")
    with pytest.raises(InputError):
        parse_structured({"report_type": "single", "defect": {"title": "   "}}, "hash")
    assert parse_structured({"hello": "world"}, "hash") is None


def test_parse_top_level_single_json():
    raw = load_raw(payload={"title": "Standalone defect", "severity": "P3"})
    parsed = parse_structured(raw.payload, raw.content_hash)
    assert parsed is not None
    assert parsed.report_type == "single_defect"
    assert parsed.defects[0].title == "Standalone defect"
    assert parsed.defects[0].priority == "low"
    assert parsed.report_id.startswith("auto-")


def test_legacy_report_agent_input_adapter():
    raw = load_raw(source=EXAMPLES / "legacy_report_agent_input.json")
    parsed = parse_structured(raw.payload, raw.content_hash)
    assert parsed is not None
    assert parsed.input_mode == "legacy_json"
    assert parsed.report_type == "single_defect"
    assert parsed.report_id == "RI-20260414-RSL36586"
    assert parsed.source == "IQE-VALIDATION/PIPE-20260414-0004"
    defect = parsed.defects[0]
    assert defect.title == "[Navi48] Navi48-14 No displays connected in CI testing"
    assert defect.priority == "medium"
    assert defect.platform == "Navi48-14"
    assert defect.source_ref == "Azure DevOps 36586"
    assert len(defect.evidence) == 5
    assert "hardware" in defect.labels


def test_mock_extract_summary_report():
    text = (EXAMPLES / "summary_report.md").read_text(encoding="utf-8")
    result = extract_report(text)
    assert result.report_type == "test_summary"
    assert result.report_id == "TR-2026-12-28"
    assert result.summary and "142 passed" in result.summary
    assert [d.title for d in result.defects] == [
        "GPU reload fails with VCN IB self-test timeout",
        "KFDAISTest read-back data pattern mismatch",
        "IPKVM shows no display output on Navi48-09",
    ]
    first = result.defects[0]
    assert first.severity == "P1"
    assert first.issue_type == "functional-failure"
    assert first.signature == "functional-failure | igt | igt@gem_reload | gpu / vcn | navi48-14"
    assert result.defects[2].testcase is None
    assert result.defects[2].signature == "functional-failure | display / ipkvm | navi48-09 | no displays connected"
    assert first.component == "GPU / VCN"
    assert first.platform == "Navi48-14"
    assert first.testcase == "igt@gem_reload"
    assert first.labels == ["gpu-reload", "vcn", "firmware"]
    assert first.source_ref == "RSL-41313"
    assert len(first.steps_to_reproduce) == 3
    assert first.expected and "VCN self-test passes" in first.expected
    assert first.actual and "times out" in first.actual
    assert any("IB self-test timed out" in item for item in first.evidence)
    assert first.description.startswith("Running `igt --run gem_reload`")
    assert result.defects[1].expected and "Read-back data matches" in result.defects[1].expected


def test_mock_extract_single_text_report():
    text = (EXAMPLES / "single_report.txt").read_text(encoding="utf-8")
    result = extract_report(text)
    assert result.report_type == "single_defect"
    assert len(result.defects) == 1
    defect = result.defects[0]
    assert defect.title == "amdgpu ring timeout during suspend stress test"
    assert defect.severity == "P1"
    assert defect.component == "GPU / RLC"
    assert defect.platform == "Navi48-11"
    assert defect.source_ref == "RSL-41742"
    assert len(defect.steps_to_reproduce) == 3
    assert any("ring gfx_0.0.0 timeout" in item for item in defect.evidence)
    assert "Defect Report" not in defect.description
    assert defect.signature == "functional-failure | igt | igt@suspend_stress | gpu / rlc | navi48-11"


def test_load_raw_variants(tmp_path):
    path = tmp_path / "report.md"
    path.write_text("Some free text", encoding="utf-8")
    raw = load_raw(source=path)
    assert raw.payload is None
    assert raw.text == "Some free text"

    raw = load_raw(text='{"report_type": "single", "defect": {"title": "T"}}')
    assert raw.payload is not None
    assert raw.payload["defect"]["title"] == "T"

    raw = load_raw(text="{not valid json")
    assert raw.payload is None

    with pytest.raises(InputError):
        load_raw(text="   ")
    with pytest.raises(InputError):
        load_raw(source=tmp_path / "missing.md")
    with pytest.raises(InputError):
        load_raw(text="a", source=path)
