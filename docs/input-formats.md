# Input Formats

Detection order: JSON structured (native) -> JSON structured (legacy contract) -> free-form text (LangChain extraction).

## 1. Structured JSON (`defect-report/1.0`)

Single defect: `report_type: "single"` + `defect`; summary: `report_type: "summary"` + `defects: [...]`. A JSON object with a top-level `title` is also treated as a single defect.

```json
{
  "schema_version": "defect-report/1.0",
  "report_type": "single",
  "report_id": "DR-2026-1210-01",
  "source": "manual-qa",
  "reporter": "qa.li",
  "defect": {
    "title": "GPU reset fails with SMU timeout on Navi48-14",
    "description": "Running `amd-smi reset` ...",
    "severity": "P1",
    "component": "GPU / SMU",
    "platform": "Navi48-14",
    "environment": "Ubuntu 24.04, kernel 6.8.0-45, ROCm 6.3",
    "test_tool": "IGT",
    "testcase": "igt@amdgpu/reset",
    "steps_to_reproduce": ["Boot Navi48-14", "Run one suspend/resume cycle", "Execute `amd-smi reset -d 0`"],
    "expected": "GPU reset completes within 10 seconds",
    "actual": "Reset times out; dmesg shows `amdgpu: SMU response timed out`",
    "evidence": ["dmesg: ...", "Jarvis report #512840"],
    "labels": ["smu", "gpu-reset"],
    "source_ref": "RSL-41902"
  }
}
```

Full example: `examples/single_defect.json`. All fields except `title` are optional; when `priority` is omitted it is derived deterministically from `severity` (P0/critical -> urgent, P1/high -> high, P2/medium -> medium, P3/low -> low, unknown -> `none`). Optional classification and identity fields: `issue_type` (one of the best-practices §2 types; default `investigation`), `signature` (deterministic failure signature used for dedupe identity), `test_config` (dict of structured test configuration), `performance_metrics` (list of `{metric, baseline, current, change, status, degradation}`), `regression_info` (dict such as `last_known_good_build`).

Summary report shape:

```json
{
  "schema_version": "defect-report/1.0",
  "report_type": "summary",
  "report_id": "TR-2026-12-28",
  "summary": "regression round 42",
  "defects": [
    {"title": "Defect A", "severity": "P2", "component": "Display"},
    {"title": "Defect B", "severity": "critical", "platform": "Navi48-07"}
  ]
}
```

## 2. Legacy contract JSON (`report-agent-input/1.0`)

Compatible with the previous `report_agent_inputs/*.json` format (`case_snapshot` / `final_disposition` / `evidence_registry` / `stages` etc.), mapped to a single defect automatically. Example: `examples/legacy_report_agent_input.json`.

## 3. Free-form text / Markdown

- **Summary report**: sections headed `## Defect N: <title>` (or `### 1. ...`). Inside a section:
  - Metadata lines: `- Severity: P1`, `- Type: functional-failure`, `- Component: ...`, `- Platform: ...`, `- Environment: ...`, `- Testcase: ...`, `- Test tool: ...`, `- Labels: a, b`, `- Reference: ...`, structured test configuration (`- Model: ...`, `- Framework: ...`, `- ROCm Version: ...`, `- Docker Image: ...`, ...)
  - Content blocks: `Steps:`, `Expected:`, `Actual:`, `Evidence:`
  - Report header: `- Report ID: ...`, `- Result: ...`
  - Examples: `examples/summary_report.md`, `examples/followup_report.md`
- **Single report**: the first heading line (or `Defect Report: ...` / `# ...`) becomes the title; the rest follows the same structure. Example: `examples/single_report.txt`
- With a real model configured, arbitrarily formatted free text is extracted by the LLM; offline mock mode uses the rule-based parser (`harness/langchain/src/report_agent/mock_llm.py`).
- The failure signature (dedupe identity) is derived by the pipeline from the extracted fields (`issue_type`, `test_tool`, `testcase`, `component`, `platform`, error phrase); a model-supplied signature is not used as identity for text input. Only structured JSON payloads may set an explicit `signature`, which wins.

When `report_id` is not provided explicitly, it is derived from the input content hash (`auto-xxxxxxxxxxxx`), which keeps reruns of the same input idempotent.

## 4. AI benchmark data (for regression analysis)

`examples/ai_benchmark/benchmark-summary-*.json` are benchmark summaries produced by the evaluation pipeline (model, hardware/software config, benchmark commands, `performance_metrics`, `resource_metrics`, `extra.optimal_concurrency_search.trials`, etc.). See `skills/regression-analysis/SKILL.md` for the regression judgment procedure and `docs/benchmark-regression-analysis.md` for a worked example.
