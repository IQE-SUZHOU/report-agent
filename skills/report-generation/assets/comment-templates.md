# Comment templates

## Recurrence comment

Used for `duplicate_commented` when a matching ticket exists and the report is new.

```html
<p><b>Defect observed again</b> (filed by report-agent)</p>
<p>Report: <report_id> (<report_type>) · source: <source></p>
<p>Severity: <severity> · Priority: <priority></p>
<p>Environment: <environment></p>
<p>Observed: <actual></p>
<ul><li><evidence item></li></ul>
<p><!-- report-agent-comment:report_id=<report_id>;fp=<fingerprint> --></p>
```

## Review audit comment

Used for `approved`, `rejected`, and `edited`. The marker key is `decided` for approve/reject and a hash of the change list for edit.

```html
<p>[report-agent] <b>Human review approved</b> · Reviewer: <reviewer> · Time: <utc-iso></p>
<p><note></p>
<ul><li><change line></li></ul>
<p><!-- report-agent-review:review_id=<review id>;action=<approved|rejected|edited>;key=<change key> --></p>
```

Action headings:
- `approved` -> `Human review approved`
- `rejected` -> `Human review rejected`
- `edited` -> `Human review updated`
