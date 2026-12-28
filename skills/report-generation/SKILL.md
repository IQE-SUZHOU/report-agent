---
name: report-generation
description: Write analyzed defects into Plane ticket content (title, HTML description, labels, state, comments) and produce run result summaries. Use for creating tickets, recurrence comments, human review audit comments, and report output.
---

# Report Generation

## Ticket description structure (description_html)

Assemble in this order (see `harness/langchain/src/report_agent/render.py`):

1. `<h2>Defect Report</h2>`
2. Defect description (Markdown -> HTML)
3. `<h3>Steps to Reproduce</h3><ol>...</ol>` (when steps exist)
4. `<h3>Expected Result</h3>` / `<h3>Actual Result</h3>`
5. `<h3>Environment</h3><ul>`: Severity / Priority / Component / Platform / Environment / Test tool / Testcase / Reference (non-empty fields only)
6. `<h3>Evidence</h3><ul>`
7. `<h3>Source</h3>`: report id + report type + source
8. Fingerprint marker: `<!-- report-agent:fp=<fingerprint>;report_id=<report id>;component=<component>;platform=<platform> -->`

The fingerprint marker is the basis for dedupe and idempotency and **must not be omitted**; keep it when editing descriptions manually.

## Creating a ticket

- Title: defect `title` (cleaned)
- Priority: `priority` (`urgent` / `high` / `medium` / `low` / `none`)
- Labels: `report-agent`, `needs-review` + the defect's own labels (deduplicated, reserved labels ignored)
- Initial state: `TICKET_DEFAULT_STATE` (default `Backlog`)

## Comment templates (comment_html)

- **Recurrence comment** (same defect in a new report): `Defect observed again` + Report (report_id / type / source) + Severity / Priority + Environment + Observed + Evidence + trailing marker `<!-- report-agent-comment:report_id=...;fp=... -->`
- **Review audit comment**: `[report-agent] Human review approved / Human review rejected / Human review updated · Reviewer · Time` + note

## Review flow (async, non-blocking)

- After filing: add `needs-review` label + local review record `pending`; the automated flow finishes immediately without waiting
- `approve`: remove `needs-review`, add `reviewed`, append audit comment (may carry edits)
- `reject`: set ticket state to `Cancelled` (cancelled group), add `review-rejected`, append audit comment
- `edit`: update title / description / priority (stays pending)

## Run result (RunResult)

- `outcome.action`: `created` / `duplicate_commented` / `already_recorded` / `failed`
- Each outcome carries `plane_issue_identifier`, `plane_issue_url`, `review_id` (for created)
- `counts`: `total / created / duplicate_commented / already_recorded / failed`
- A single failed defect is marked `failed` without affecting the rest of the batch

## Output style

- Write titles and descriptions in the report's original language; never invent logs or ids
- List evidence item by item; keep original reference ids (e.g. RSL-41313, Jenkins #96412)
- For reviewers: keep Severity and Reference so the original report can be traced
