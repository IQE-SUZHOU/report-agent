# Run HTML report contract

`report_agent.report.build_report_document` assembles a run-level `ReportDocument`; `render_report_html` renders it into a single self-contained HTML file using [../assets/template-run-report.html](../assets/template-run-report.html) (path overridable via `REPORT_TEMPLATE_PATH`).

## Data source

- Run metadata, counts, and outcomes: SQLite `runs` table.
- Full defect objects and optional `RegressionVerdict`: `run_details` table (saved by `ReportAgent.run`).
- Review status, reviewer, note: `reviews` table (latest snapshot wins, including review edits).
- Fallback for runs without `run_details`: review snapshots, then the current ticket description from the ticket backend. Outcome-only entries are rendered when no defect object is available.

## Template placeholders

The template may use only these placeholders; `render_report_html` raises an error for unknown tokens and tests require the placeholder set to match `report.REPORT_PLACEHOLDERS` exactly:

| Placeholder | Content |
|---|---|
| `{{report_title}}` | `Test Report: <report_id>` (used in `<title>` and `<h1>`) |
| `{{report_id}}` | Report id |
| `{{run_id}}` | Run id |
| `{{generated_at}}` | Render timestamp (UTC ISO, injectable for deterministic tests) |
| `{{report_type}}` | `single_defect` / `test_summary` |
| `{{input_mode}}` | `json` / `legacy_json` / `text` |
| `{{llm_mode}}` | `mock` / `openai` |
| `{{summary_html}}` | Optional report summary paragraph |
| `{{counts_html}}` | Count cards: `total`, `created`, `duplicate_commented`, `already_recorded`, `failed` |
| `{{defects_html}}` | Defect cards (one per outcome, in run order) |
| `{{regression_html}}` | `Regression Analysis` section; empty when the run has no verdict |
| `{{failures_html}}` | `Failures` section; empty when no outcome has `action == failed` |

## Sections

1. **Overview**: Report ID / Run ID / Report Type / Input Mode / LLM Mode / Generated At, plus optional report summary.
2. **Counts**: five cards in the order `total`, `created`, `duplicate_commented`, `already_recorded`, `failed`.
3. **Defects**: one card per outcome with title, action badge, `issue_type` (default `investigation`), priority, severity, review status badge, component, platform, signature, fingerprint, ticket link (key + safe `http(s)`/relative URL), reviewer/note, detail, error, labels, and the embedded ticket description inside a collapsible `<details>` block.
4. **Regression Analysis** (only when a `RegressionVerdict` is stored): verdict, confidence, comparable flag, summary, metric table (Metric / Baseline / Current / Change / Status), comparability issues, reliability issues, changed items, ruled-out items, supporting evidence, verification steps, signature.
5. **Failures** (only when an outcome failed): title, fingerprint, and error.

## Rendering rules

- Static headings are English; dynamic content stays in the report's original language.
- Every dynamic field is HTML-escaped with `html.escape(..., quote=True)`. The embedded `description_html` is trusted HTML produced by `render.build_description_html`.
- Ticket URLs are only rendered as links when they are `http://`, `https://`, or root-relative (`/...`); other schemes are shown as plain text.
- The template is self-contained: inline CSS only, no external fonts/CDN/scripts, no `<script>` elements.
- Rendering is deterministic for a given `ReportDocument` (inject `generated_at` to pin the timestamp).
- CLI: `report-agent run <input> --report-out <path>`, `report-agent report --run <run_id> [--out <path>]` (default `REPORT_OUTPUT_DIR/report-<run_id>.html`), and `report-agent regression ... --file --report-out <path>`.
- API: `GET /api/runs/{run_id}/report.html` returns `text/html`.
