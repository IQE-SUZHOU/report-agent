---
name: failure-analysis
description: Analyze a single defect report or summary test report and extract normalized defects (title, description, priority, component, platform, reproduction steps, evidence) ready to be filed. Use for CI failures, driver/firmware test failures, AI benchmark anomalies, and similar defect reports.
---

# Failure Analysis

## When to use

- A single defect report arrives (structured JSON, legacy `report-agent-input/1.0` contract, Markdown, or plain text)
- A summary test report arrives and must be split into independent defects
- Existing defects need their severity / priority / component re-evaluated

## Input detection

1. **Structured JSON** (`schema_version: defect-report/1.0`): `report_type: single` + `defect`, or `report_type: summary` + `defects[]`; a JSON object with a top-level `title` is also treated as a single defect
2. **Legacy contract** `report-agent-input/1.0`: mapped to one defect from `case_snapshot` / `final_disposition` / `evidence_registry` / `stages`
3. **Free-form text / Markdown**:
   - Summary: split on `## Defect N: <title>` (or `### 1. ...`) headings
   - Single: the first heading line becomes the title

## Output shape (Defect)

| Field | Description |
|---|---|
| `report_type` | `single_defect` / `test_summary` |
| `report_id` | Explicit report id from the source; otherwise `auto-<sha256(input)[:12]>` |
| `title` | Concise defect title in the report's language, without numbering prefixes like "Defect 1:" |
| `description` | Symptom and impact summary (markdown); never invent facts |
| `severity` | Severity as written in the report (P0-P5 / critical / major / ...) |
| `priority` | Plane priority (see mapping table) |
| `component` / `platform` / `environment` / `test_tool` / `testcase` | Extracted from the report; empty when missing |
| `steps_to_reproduce` / `expected` / `actual` / `evidence` | Extract what the report states; empty when missing |
| `labels` | 2-5 topical tags |
| `source_ref` | Reference id or link from the report (e.g. RSL-41313, CI run #123) |

## Rules

- Do not merge distinct defects and do not drop any; a defect that appears multiple times is emitted once
- Never invent facts; leave missing fields empty instead of guessing
- Summary reports (`test_summary`) also carry `summary`: an overview of the report / test run
- Severity -> Plane priority mapping (an explicit `priority` in the report wins):

| Report severity | Plane priority |
|---|---|
| P0 / critical / blocker / urgent / sev0 | urgent |
| P1 / high / major / sev1 | high |
| P2 / medium / normal / moderate / sev2 | medium |
| P3 / low / minor / sev3 | low |
| P4 / trivial / P5 / none | low / none |
| Unknown | medium (default) |

- Fingerprint: `sha256(normalized title | component | platform)[:12]`; normalization = NFKC + lowercase + strip punctuation + collapse whitespace
- Dedupe hint: an existing ticket with the same fingerprint, or title similarity >= threshold (default 0.82) without component/platform conflict, is treated as a duplicate (follow-up actions are defined in `regression-analysis` and `report-generation`)

## Quality checklist

- [ ] Every independent defect in a summary report has its own entry
- [ ] Titles have no numbering prefixes or stray whitespace
- [ ] `priority` is consistent with `severity`
- [ ] Evidence contains only logs / report ids that appear in the source
- [ ] `report_id` is stable (repeated analysis of the same input yields the same id)

## Reference implementation

- `harness/langchain/src/report_agent/ingest.py`: structured input and legacy contract parsing
- `harness/langchain/src/report_agent/defects.py`: priority mapping and label cleanup
- `harness/langchain/src/report_agent/llm.py` / `mock_llm.py`: extraction prompt and offline rule-based extractor
