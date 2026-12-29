# Defect output contract

Each extracted defect is normalized into a `Defect` object (`report_agent.models.Defect`) before filing. Use [../assets/defect-output.example.json](../assets/defect-output.example.json) as the output template.

## Field reference

| Field | Type | Constraint | Source |
|---|---|---|---|
| `title` | string | Required; <= 160 chars; numbering prefixes stripped; presentation only | Report / extracted |
| `description` | string | Markdown symptom and impact summary; never invent facts | Report / extracted |
| `severity` | string or null | Severity as written in the report (`P0`-`P5`, `critical`, `major`, ...) | Report |
| `priority` | enum | `urgent` / `high` / `medium` / `low` / `none`; explicit priority wins; unknown severity -> `none` | `defects.resolve_priority` |
| `issue_type` | enum or null | One of `models.ISSUE_TYPES`; `null` is treated as `investigation` at filing | Classification rule in SKILL.md |
| `signature` | string or null | Lower-case ` \| ` separated; derived when missing; see SKILL.md | `dedupe.derive_signature` |
| `component` | string or null | Owning component / subsystem, e.g. `GPU / VCN` | Report |
| `platform` | string or null | Hardware platform or device under test, e.g. `Navi48-14` | Report |
| `environment` | string or null | OS / kernel / driver / toolchain details | Report |
| `test_tool` | string or null | Test framework or tool, e.g. `IGT`, `KFDAISTest` | Report |
| `testcase` | string or null | Failing test case name | Report |
| `test_config` | object (string values) | Canonical keys listed below; only values stated in the report | Report |
| `performance_metrics` | array of rows | Row fields: `metric`, `baseline`, `current`, `change`, `status`, `degradation` | Report / regression verdict |
| `regression_info` | object (string values) | Canonical keys listed below | Report / regression verdict |
| `steps_to_reproduce` | array of strings | Ordered steps | Report |
| `expected` | string or null | Expected result | Report |
| `actual` | string or null | Observed actual result | Report |
| `evidence` | array of strings | Only logs / report ids / links present in the source | Report |
| `labels` | array of strings | 2-5 topical tags; max 5 kept (`defects.MAX_LABELS`); no `type:` / `source:` prefixes | Report / extraction |
| `source_ref` | string or null | Reference id or link from the report (e.g. `RSL-41313`, `CI run #123`) | Report |
| `fingerprint` | string | Derived, never supplied by the extractor; 12 hex chars (`dedupe.defect_fingerprint`) | `dedupe.py` |

## Canonical keys

`test_config`: `model`, `framework`, `framework_version`, `rocm_version`, `hardware`, `gpu_count`, `precision`, `tensor_parallelism`, `batch_size`, `input_length`, `output_length`, `concurrency`, `docker_image`, `commit_sha`.

`regression_info`: `last_known_good_build`, `first_known_bad_build`, `regression_threshold`, `reproduction_rate`, `number_of_runs`.

`performance_metrics` row: `metric`, `baseline`, `current`, `change`, `status`, `degradation`.

## Extraction notes

- Input formats: native JSON (`schema_version: defect-report/1.0`), legacy `report-agent-input/1.0`, and free-form text / Markdown. A JSON object with a top-level `title` is treated as a single defect.
- `report_id`: use the explicit id from the source; otherwise the pipeline computes `auto-<sha256(input)[:12]>`, so repeated analysis of the same input yields the same id.
- `summary`: only populated for `test_summary` reports; overview of the report or test run.
- Offline mock mode parses free-form reports with a constrained Markdown grammar: `- Key: value` metadata lines (including `Type:`, `Signature:`, `test-config` keys), `Steps:` / `Expected:` / `Actual:` / `Evidence:` blocks, and `## Defect N: <title>` sections. Arbitrary prose requires a real model (`LLM_MODE=openai`).
- Do not include pipeline-managed labels (`report-agent`, `needs-review`, `source:agent`, `reviewed`, `review-rejected`) or any `type:*` / `source:*` label; the filing pipeline adds them.
