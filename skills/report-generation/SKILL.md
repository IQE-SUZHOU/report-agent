---
name: report-generation
description: Render analyzed defects into ticket content (title, HTML description, labels, state, comments, markers) and produce run result summaries. Use for creating tickets, recurrence comments, human review audit comments, and report output.
---

# Report Generation

## Overview

Turn normalized `Defect` objects into ticket descriptions, labels, comments, and run results deterministically. Templates are selected from `issue_type`; every artifact is reproducible from the input `Defect`, and markers keep dedupe and review retries idempotent.

## When to Use

- Creating a ticket from an analyzed `Defect` (`description_html`, labels, priority, state).
- Appending a recurrence comment to an existing ticket (`duplicate_commented`).
- Handling a human review action (`approve`, `reject`, `edit`) and its audit comment.
- Producing the `RunResult` summary for a report run.

## Authority

Team label taxonomy, issue types, priority criteria, and templates live in `docs/ticket-management-best-practices.md` (§2, §3, §5, §7). Code authority: `harness/langchain/src/report_agent/render.py`, `agent.py`, and `reviews.py`.

## Template selection (hard constraint)

| `issue_type` | Template |
|---|---|
| `performance-regression`, `accuracy-regression` | A: performance regression |
| `functional-failure`, `flaky-test` | B: functional failure |
| `script-error`, `infrastructure`, `environment`, `improvement`, `task` | C: script or infrastructure issue |
| `investigation` / unset | Generic: defect report |

The mapping is defined in `render.TEMPLATE_BY_ISSUE_TYPE` and must cover every `models.ISSUE_TYPES` value.

## Ticket description templates (`description_html`)

Copyable skeletons: [assets/template-a.md](assets/template-a.md), [assets/template-b.md](assets/template-b.md), [assets/template-c.md](assets/template-c.md), [assets/template-generic.md](assets/template-generic.md).

Section order:
- **A** — `Summary` -> `Test Configuration` -> `Performance Comparison` -> `Regression Information` -> `Steps to Reproduce` -> `Expected Result` -> `Actual Result` -> `Evidence` -> `Source` -> fingerprint marker.
- **B** — `Summary` -> `Environment` -> `Steps to Reproduce` -> `Expected Result` -> `Actual Result` -> `Evidence` -> `Source` -> fingerprint marker.
- **C** — `Summary` -> `Affected Component` -> `Steps to Reproduce` -> `Expected Behaviour` -> `Actual Behaviour` -> `Evidence` -> `Source` -> fingerprint marker.
- **Generic** — `Defect Report` -> `Steps to Reproduce` -> `Expected Result` -> `Actual Result` -> `Environment` -> `Evidence` -> `Source` -> fingerprint marker.

Rendering contract ([references/rendering-contract.md](references/rendering-contract.md)):
- `Summary` / `Defect Report` is `<h2>`; every other section heading is `<h3>`.
- All non-description fields are HTML-escaped; `description` is rendered Markdown -> HTML.
- Empty sections are omitted; `Source` is always rendered (`report <report_id> · <report_type>` plus `source: <source>` when known).
- `test_config` and `regression_info` render in the canonical key order defined in `render.TEST_CONFIG_ORDER` / `_REGRESSION_INFO_ORDER`; label overrides: `ROCm Version`, `GPU Count`, `Docker Image`, `Commit SHA`.
- Static section headings stay English; content stays in the report's original language.
- No timestamps inside the description: an identical `Defect` renders byte-identical HTML on rerun.
- The fingerprint marker is always the last line.

## Creating a ticket

- Title: defect `title` (cleaned).
- Priority: canonical `urgent` / `high` / `medium` / `low` / `none`; unknown impact stays `none` (best-practices §7).
- Labels: the pipeline always adds `report-agent`, `needs-review`, `source:agent`, and exactly one `type:<issue_type>` (default `type:investigation`); the defect's own labels are appended after deduplication. Report-supplied `type:*` / `source:*` / managed labels never override the pipeline: `type:*` may only promote to `issue_type` at ingestion, `source:*` is dropped.
- Initial state: `TICKET_DEFAULT_STATE` (default `Backlog`).
- Where information belongs (best-practices §3): priority/state as native fields; stable categories as labels; versions, precision, parallelism, image, commit, and root cause in the description; Jenkins / log / artifact / report links in evidence.

## Fingerprint marker

`<!-- report-agent:fp=<fingerprint>;report_id=<report id>;component=<component>;platform=<platform> -->`

- Machine-owned: single trailing marker. Inside values `-->` is replaced with `-`, `;` with `,`, and whitespace is collapsed (`render.sanitize_marker_value`). Do not edit or remove the marker when editing descriptions manually.
- The local `ticket_links` index (SQLite) keeps fingerprint -> ticket mappings, so a marker removed by hand can be recovered by fingerprint.

## Comment templates (`comment_html`)

Copyable skeletons: [assets/comment-templates.md](assets/comment-templates.md).

- **Recurrence comment** (same defect in a new report): `Defect observed again` + Report (report_id / type / source) + Severity / Priority + Environment + Observed + Evidence + trailing marker `<!-- report-agent-comment:report_id=...;fp=... -->`.
- **Review audit comment**: `[report-agent] Human review approved` / `Human review rejected` / `Human review updated` · Reviewer · Time (UTC) + note + change list (old -> new values) + trailing marker `<!-- report-agent-review:review_id=...;action=...;key=... -->`.
- Retry-safe: an audit comment is appended only when no comment with the same marker exists. `approve` and `reject` use key `decided` (`reviews.AUDIT_KEY_DECIDED`); `edit` uses a hash of the change list, so repeating the same edit does not duplicate the comment while a different edit adds a new one.
- Comment marker values are sanitized with the same rule as the description marker (`-->` -> `-`, `;` -> `,`).

## Review flow (async, non-blocking)

- After filing: add `needs-review` label + local review record `pending`; the automated flow finishes immediately without waiting.
- `approve`: remove `needs-review`, add `reviewed`, append the audit comment (optional edits are applied first).
- `reject`: move the ticket to the cancelled state group, add `review-rejected`, append the audit comment. The state is resolved by group (not a hardcoded name), so team-configured states such as `Duplicate` / `Invalid` in the cancelled group work unchanged.
- `edit`: update title / description / priority (stays pending), append an audit comment with the change list; a repeated identical edit is a no-op.
- Ordering inside each action: idempotent label/state updates -> marked audit comment (deduplicated) -> local review record. A retry after a partial failure must not duplicate comments.

## Run result (`RunResult`)

- `outcome.action`: `created` / `duplicate_commented` / `already_recorded` / `failed`.
- Each outcome carries `plane_issue_identifier`, `plane_issue_url`, `review_id` (for created) — legacy field names; the neutral ticket model exposes `key` and `url`.
- `counts`: `total` / `created` / `duplicate_commented` / `already_recorded` / `failed`.
- A single failed defect is marked `failed` without affecting the rest of the batch.

## Output style

- Write titles and descriptions in the report's original language; never invent logs or ids.
- List evidence item by item; keep original reference ids (e.g. RSL-41313, Jenkins #96412).
- For reviewers: keep Severity and Reference so the original report can be traced.

## Acceptance checklist

- [ ] Fingerprint marker appears exactly once and is the last line.
- [ ] The same `Defect` renders byte-identical HTML (no timestamps in the description).
- [ ] Pipeline labels are always present: `report-agent`, `needs-review`, `source:agent`, exactly one `type:<issue_type>`.
- [ ] Report-supplied `type:` / `source:` / managed labels never override pipeline labels.
- [ ] Rerunning the same report creates no new ticket and no new comment.
- [ ] Retrying a review action does not duplicate the audit comment.
- [ ] `reject` resolves the cancelled state group.
- [ ] Evidence contains only facts and ids that appear in the source.

## Resources

- [references/rendering-contract.md](references/rendering-contract.md): rendering and key-order contract.
- [assets/template-a.md](assets/template-a.md), [assets/template-b.md](assets/template-b.md), [assets/template-c.md](assets/template-c.md), [assets/template-generic.md](assets/template-generic.md): ticket description templates.
- [assets/comment-templates.md](assets/comment-templates.md): recurrence and review audit comment templates.
- Code: `harness/langchain/src/report_agent/render.py`, `agent.py`, `reviews.py`.
