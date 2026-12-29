# Rendering contract

Code authority: `harness/langchain/src/report_agent/render.py`. The template assets under `assets/` must keep the same heading order as the renderer.

## Heading structure

- `Summary` (templates A, B, C) and `Defect Report` (generic) render as `<h2>`.
- Every other section heading renders as `<h3>`.
- Static section headings stay English; field content stays in the report's original language.

## Section data

- `Test Configuration` (A) and `Environment` (B) / `Affected Component` (C) / `Environment` (generic): metadata labels in order `Severity`, `Priority`, `Component`, `Platform`, `Environment`, `Test tool`, `Testcase`, `Reference`, followed by `test_config` rows.
- `Performance Comparison` (A): rows are `performance_metrics` with columns `Metric`, `Baseline`, `Current`, `Change` (uses `metric`, `baseline`, `current`, `change`).
- `Regression Information` (A): `regression_info` bullets.
- `Steps to Reproduce`: ordered list from `steps_to_reproduce`.
- `Expected Result` / `Actual Result` (A, B, generic) and `Expected Behaviour` / `Actual Behaviour` (C): paragraphs from `expected` / `actual`.
- `Evidence`: unordered list from `evidence`.
- `Source`: always rendered as `report <report_id> · <report_type>` plus ` · source: <source>` when `source` is known.

## Canonical key order

`render.TEST_CONFIG_ORDER`:

`model`, `framework`, `framework_version`, `rocm_version`, `hardware`, `gpu_count`, `precision`, `tensor_parallelism`, `batch_size`, `input_length`, `output_length`, `concurrency`, `docker_image`, `commit_sha`

`render.REGRESSION_INFO_ORDER`:

`last_known_good_build`, `first_known_bad_build`, `regression_threshold`, `reproduction_rate`, `number_of_runs`

Unknown keys are appended alphabetically after the canonical keys. Empty values are dropped.

## Key label humanization

`render.humanize_key` title-cases underscore-separated words, with overrides: `rocm_version` -> `ROCm Version`, `gpu_count` -> `GPU Count`, `docker_image` -> `Docker Image`, `commit_sha` -> `Commit SHA`. Examples: `framework_version` -> `Framework Version`, `tensor_parallelism` -> `Tensor Parallelism`.

## Escaping, omission, and determinism

- Every non-description field is HTML-escaped (`html.escape(value, quote=True)`); `description` is rendered Markdown -> HTML (`markdown` extra + sane_lists).
- Empty sections are omitted; `Summary` / `Defect Report` is always present; `Source` is always present.
- No timestamps appear inside the description; an identical `Defect` renders byte-identical HTML on rerun.
- The fingerprint marker is always the last line.

## Markers

- Description marker: `<!-- report-agent:fp=<fingerprint>;report_id=<report id>;component=<component>;platform=<platform> -->` (`render.marker_html`).
- Recurrence comment marker: `<!-- report-agent-comment:report_id=<report id>;fp=<fingerprint> -->` (`render.comment_marker_html`).
- Review audit marker: `<!-- report-agent-review:review_id=<review id>;action=<approved|rejected|edited>;key=<change key> -->` (`render.review_marker_html`).
- Sanitization (`render.sanitize_marker_value`): `-->` -> `-`, `;` -> `,`, whitespace collapsed to a single space.

## Comments

- Recurrence comment (`render.build_recurrence_comment_html`): `Defect observed again (filed by report-agent)`, `Report: <report_id> (<report_type>) · source: <source>`, `Severity: <severity> · Priority: <priority>`, optional `Environment: ...`, optional `Observed: ...`, optional evidence list, trailing comment marker inside a paragraph.
- Review audit comment (`render.build_review_comment_html`): `[report-agent] Human review approved` / `Human review rejected` / `Human review updated` · `Reviewer: <reviewer>` · `Time: <utc-iso>`, optional note, optional change list (`title: "old" -> "new"`, `description updated`, `priority: old -> new`), trailing review marker inside a paragraph.
