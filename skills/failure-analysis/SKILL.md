---
name: failure-analysis
description: Analyze a single defect report or summary test report and extract normalized defects (title, description, priority, issue_type, failure signature, test configuration, reproduction steps, evidence) ready to be filed. Use for CI failures, driver/firmware test failures, AI benchmark anomalies, and similar defect reports.
---

# Failure Analysis

## Overview

Convert one raw report or a summary test report into one or more normalized `Defect` objects that follow the team taxonomy and are ready for ticket filing. Apply the rules below at extraction time; ticket rendering belongs to `report-generation`, and baseline comparison belongs to `regression-analysis`.

## When to Use

- A single defect report arrives as structured JSON (`schema_version: defect-report/1.0`), legacy `report-agent-input/1.0`, Markdown, or plain text.
- A summary test report arrives and must be split into independently actionable defects.
- A benchmark comparison produced a `RegressionVerdict` that must be mapped to a `Defect` (handoff from `regression-analysis`).

## Authority

Team workflow, label taxonomy, issue types, title conventions, ticket templates, and regression thresholds live in `docs/ticket-management-best-practices.md`. This skill applies them at extraction time. Code authority: `harness/langchain/src/report_agent/models.py`, `ingest.py`, `defects.py`, `dedupe.py`, and `mock_llm.py`.

At runtime `llm.build_extraction_chain` composes the LLM extraction system prompt from this skill package — this `SKILL.md` body, `references/output-contract.md`, and `assets/defect-output.example.json` — loaded from `SKILLS_DIR` (default `skills/`), so edits to these files change model behavior without touching code. `mock_llm.py` is the deterministic offline stand-in for the same workflow.

## Workflow

1. **Detect the input format**:
   - Structured JSON (`schema_version: defect-report/1.0`): `report_type: single` + `defect`, or `report_type: summary` + `defects[]`; a JSON object with a top-level `title` is also treated as a single defect.
   - Legacy contract `report-agent-input/1.0`: map `case_snapshot` / `final_disposition` / `evidence_registry` / `stages` to one defect.
   - Free-form text / Markdown: split summary reports on `## Defect N: <title>` (or `### 1. ...`) headings; for a single report the first heading line becomes the title.
2. **Split by granularity** (see Rules) so each output entry is one independently actionable problem.
3. **Extract fields** using [references/output-contract.md](references/output-contract.md) as the field reference and [assets/defect-output.example.json](assets/defect-output.example.json) as the output template.
4. **Classify** the defect with exactly one `issue_type`.
5. **Leave `signature` unset**: the pipeline derives the failure signature deterministically from the extracted fields (`dedupe.derive_signature`); the title is presentation only.
6. **Map severity to canonical priority**; an explicit priority in the report wins.
7. **Run the quality checklist** before emitting the result.

## Rules

### Granularity: one independently actionable problem per ticket

- One script/tool breaking many jobs -> ONE entry; list the affected jobs or scope in `description` or `evidence`.
- One framework defect affecting multiple models -> ONE primary entry listing the affected models.
- One model with independent failures in two frameworks -> separate entries.
- One model with two independent defects -> separate entries.
- Identical occurrences collapse to one entry; never drop a distinct defect.

### Classification (hard constraint)

`issue_type` MUST be exactly one of: `performance-regression`, `functional-failure`, `accuracy-regression`, `script-error`, `infrastructure`, `environment`, `flaky-test`, `investigation`, `improvement`, `task`. Use `investigation` when the evidence is inconclusive; revise it during triage.

- The pipeline adds `type:<issue_type>`, `source:agent`, and the managed identity label `fp:<fingerprint>` itself. Do NOT emit `type:`, `source:`, or `fp:` labels in `labels`.
- A report-supplied `type:*` label is ignored, except that the first valid `type:*` label promotes to `issue_type` when `issue_type` is unset; `source:*` and `fp:*` labels are dropped.
- Enforced in code by `models.IssueType` and `defects._split_reserved_labels`.

### Identity: signature first, title is presentation

`signature` is deterministic, lower-case, and pipe-separated (` | `, `dedupe.SIGNATURE_SEPARATOR`), never containing volatile values (build ids, dates, percentages, timestamps). The pipeline derives it in code from the extracted fields (`defects.to_defect` -> `dedupe.derive_signature`): a model-supplied `signature` is neither required nor trusted for text extraction; an explicit signature in a structured JSON payload always wins.

Signature grammar (`dedupe.derive_signature`):
- With testcase: `<issue_type> | <test_tool> | <testcase> | <component> | <platform>`
- Without testcase: `<issue_type> | <test_tool> | <component> | <platform> | <error phrase>`
  - `<error phrase>` = quoted/backticked error text from `actual` / `evidence`, or the cleaned first evidence line (bracketed tags, numeric ids, and log prefixes stripped; at most 8 words).
- When `issue_type` is unset it defaults to `investigation`; keep classification consistent across recurring reports because derived signatures include it.
- With neither a testcase nor an error phrase, leave `signature` empty and let the title-hash fallback apply.
- A derived signature always carries a discriminating segment (testcase or error phrase), so distinct defects in the same component/platform never collide.

Examples:
- `script-error | benchmark_parser.py | KeyError | output_throughput`
- `performance-regression | vllm | llama-3.1-70b | mi300x | fp16 | tp8 | workload-profile | throughput | release-branch`
- `functional-failure | igt | igt@gem_reload | gpu / vcn | navi48-14`
- `functional-failure | display / ipkvm | navi48-09 | no displays connected`

Fingerprint derivation order (`dedupe.defect_fingerprint`): `signature` (explicit or derived) -> `test_tool | testcase | component | platform` -> `sha256(normalized title | component | platform)[:12]`. Normalization = NFKC + lowercase + strip punctuation + collapse whitespace.

Dedupe threshold: same fingerprint/signature = confirmed duplicate; title similarity >= 0.82 (default, `DEDUPE_SIMILARITY_THRESHOLD`) with compatible component/platform = probable duplicate. Follow-up actions are defined in `regression-analysis` and `report-generation`.

### Priority (severity -> canonical ticket priority)

An explicit `priority` in the report wins. Unknown severity maps to `none` (impact unknown) — never guess a higher priority.

| Report severity | Ticket priority |
|---|---|
| P0 / critical / blocker / urgent / sev0 | urgent |
| P1 / high / major / sev1 | high |
| P2 / medium / normal / moderate / sev2 | medium |
| P3 / low / minor / sev3 | low |
| P4 / trivial | low |
| P5 / none | none |
| Unknown / missing | none |

### Title (hard constraint)

- Max 160 characters; whitespace collapsed; leading numbering prefixes such as `Defect 1:` / `1.` stripped (`defects.TITLE_MAX_LEN`, `defects._clean_title`).
- LLM CI reports use `[Framework or system][GPU or component] Observed problem`, for example `[vLLM][MI300X] Llama-3.1-70B throughput drops by 15%`.
- Other domains keep the report's original language; never use the title as dedupe identity.

### Labels and other fields

- `labels`: 2-5 short topical tags grounded in the report; at most 5 are kept (`defects.MAX_LABELS`). Classification lives in `issue_type`, not in tags; never emit `type:*` / `source:*` / `fp:*` or pipeline-managed labels.
- `test_config` only contains values the report states, using canonical keys: `model`, `framework`, `framework_version`, `rocm_version`, `hardware`, `gpu_count`, `precision`, `tensor_parallelism`, `batch_size`, `input_length`, `output_length`, `concurrency`, `docker_image`, `commit_sha`.
- `regression_info` keys: `last_known_good_build`, `first_known_bad_build`, `regression_threshold`, `reproduction_rate`, `number_of_runs`.
- `performance_metrics` rows: `metric`, `baseline`, `current`, `change`, `status`, `degradation`.
- Never invent facts; leave missing fields empty instead of guessing. Evidence contains only logs / report ids / links that appear in the source.
- Summary reports (`test_summary`) also carry `summary`: an overview of the report or test run.
- Offline mock mode parses free-form text with a constrained Markdown grammar (`- Key: value` metadata lines, `Steps:/Expected:/Actual:/Evidence:` blocks, `## Defect N: <title>` sections); arbitrary prose requires a real model.

## Quality Checklist

- [ ] Every independently actionable problem has its own entry; nothing dropped.
- [ ] `issue_type` is exactly one valid value (default `investigation`).
- [ ] Titles have no numbering prefixes or stray whitespace; LLM CI titles follow `[Framework][GPU] ...`.
- [ ] The extracted fields let the pipeline derive a deterministic `signature` whenever the report names a failing testcase or an error phrase (`signature` itself stays unset).
- [ ] `priority` is consistent with `severity` per the table; unknown severity -> `none`.
- [ ] `labels` contain no `type:` / `source:` entries and are at most 5.
- [ ] `test_config` only contains stated values with canonical keys.
- [ ] Evidence contains only logs / report ids that appear in the source.
- [ ] `report_id` is stable (repeated analysis of the same input yields the same id).

## Resources

- [references/output-contract.md](references/output-contract.md): full `Defect` field contract and extraction notes.
- [assets/defect-output.example.json](assets/defect-output.example.json): normalized `Defect` JSON template.
- Reference implementation: `harness/langchain/src/report_agent/ingest.py` (input and legacy parsing), `defects.py` (title/label/priority normalization, reserved labels), `dedupe.py` (signature and fingerprint), `skills.py` / `llm.py` (extraction prompt assembled from this skill package), `mock_llm.py` (offline extractor), `regression.py` (verdict-to-defect mapping).
