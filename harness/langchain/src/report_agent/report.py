from __future__ import annotations

import html
import re
from pathlib import Path

from pydantic import BaseModel, Field

from ticket_adapter import TicketBackend

from .defects import effective_issue_type
from .models import Defect, RegressionVerdict, ReviewItem, utcnow_iso
from .render import build_description_html
from .settings import PROJECT_ROOT
from .store import Store

DEFAULT_REPORT_TEMPLATE = (
    PROJECT_ROOT / "skills" / "report-generation" / "assets" / "template-run-report.html"
)

REPORT_PLACEHOLDERS: tuple[str, ...] = (
    "report_title",
    "report_id",
    "run_id",
    "generated_at",
    "report_type",
    "input_mode",
    "llm_mode",
    "summary_html",
    "counts_html",
    "defects_html",
    "regression_html",
    "failures_html",
)

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
_COUNT_ORDER = ("total", "created", "duplicate_commented", "already_recorded", "failed")
_COUNT_LABELS = {
    "total": "Total",
    "created": "Created",
    "duplicate_commented": "Duplicate commented",
    "already_recorded": "Already recorded",
    "failed": "Failed",
}


class ReportError(RuntimeError):
    pass


class ReportRunNotFound(ReportError):
    pass


class ReportDefectEntry(BaseModel):
    index: int
    title: str
    fingerprint: str = ""
    action: str
    issue_type: str | None = None
    priority: str | None = None
    severity: str | None = None
    component: str | None = None
    platform: str | None = None
    signature: str | None = None
    labels: list[str] = Field(default_factory=list)
    ticket_key: str | None = None
    ticket_url: str | None = None
    review_status: str | None = None
    reviewer: str | None = None
    review_note: str | None = None
    detail: str | None = None
    error: str | None = None
    description_html: str | None = None


class ReportDocument(BaseModel):
    report_title: str
    report_id: str
    run_id: str
    generated_at: str
    report_type: str
    input_mode: str
    llm_mode: str
    summary: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    defects: list[ReportDefectEntry] = Field(default_factory=list)
    regression: RegressionVerdict | None = None


def _defect_from_review(review: ReviewItem | None) -> Defect | None:
    if review is None:
        return None
    raw = (review.snapshot or {}).get("defect")
    if not isinstance(raw, dict):
        return None
    try:
        return Defect.model_validate(raw)
    except Exception:
        return None


def _ticket_description(backend: TicketBackend | None, ticket_id: str | None) -> str | None:
    if backend is None or not ticket_id:
        return None
    try:
        ticket = backend.get_ticket(ticket_id)
    except Exception:
        return None
    return ticket.description_html if ticket is not None and ticket.description_html else None


def build_report_document(
    store: Store,
    run_id: str,
    *,
    generated_at: str | None = None,
    backend: TicketBackend | None = None,
) -> ReportDocument:
    run = store.get_run(run_id)
    if run is None:
        raise ReportRunNotFound(f"run {run_id} not found")

    details = store.get_run_details(run_id)
    stored_defects = list(details["defects"]) if details else []
    defects_by_index = {index: defect for index, defect in enumerate(stored_defects)}
    source = details["source"] if details else None
    regression = details["verdict"] if details else None

    reviews = store.list_reviews_for_run(run_id)
    reviews_by_id = {item.id: item for item in reviews}
    reviews_by_index = {item.defect_index: item for item in reviews}

    entries: list[ReportDefectEntry] = []
    for outcome in run.outcomes:
        review = reviews_by_id.get(outcome.review_id) if outcome.review_id else None
        if review is None:
            review = reviews_by_index.get(outcome.index)
        defect = _defect_from_review(review) or defects_by_index.get(outcome.index)
        defect_source = source
        if review is not None and (review.snapshot or {}).get("source"):
            defect_source = review.snapshot.get("source") or source

        description_html: str | None = None
        if defect is not None:
            description_html = build_description_html(
                defect,
                report_id=run.report_id,
                report_type=run.report_type,
                source=defect_source,
            )
        else:
            description_html = _ticket_description(backend, outcome.plane_issue_id)

        title = (
            (defect.title if defect is not None else None)
            or (review.title if review is not None else None)
            or outcome.title
        )
        entries.append(
            ReportDefectEntry(
                index=outcome.index,
                title=title,
                fingerprint=outcome.fingerprint or (defect.fingerprint if defect is not None else ""),
                action=outcome.action,
                issue_type=(
                    effective_issue_type(defect)
                    if defect is not None
                    else None
                ),
                priority=(defect.priority if defect is not None else outcome.priority),
                severity=(defect.severity if defect is not None else outcome.severity),
                component=defect.component if defect is not None else None,
                platform=defect.platform if defect is not None else None,
                signature=defect.signature if defect is not None else None,
                labels=list(defect.labels) if defect is not None else [],
                ticket_key=(
                    outcome.plane_issue_identifier
                    or (review.plane_issue_identifier if review is not None else None)
                ),
                ticket_url=(
                    outcome.plane_issue_url or (review.plane_issue_url if review is not None else None)
                ),
                review_status=review.status if review is not None else None,
                reviewer=review.reviewer if review is not None else None,
                review_note=review.note if review is not None else None,
                detail=outcome.detail,
                error=outcome.error,
                description_html=description_html,
            )
        )

    report_title = f"Test Report: {run.report_id}" if run.report_id else f"Test Report: {run.run_id}"
    return ReportDocument(
        report_title=report_title,
        report_id=run.report_id,
        run_id=run.run_id,
        generated_at=generated_at or utcnow_iso(),
        report_type=run.report_type,
        input_mode=run.input_mode,
        llm_mode=run.llm_mode,
        summary=run.summary,
        counts=dict(run.counts),
        defects=entries,
        regression=regression,
    )


# ---- HTML rendering ----


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _safe_href(url: str | None) -> str | None:
    text = (url or "").strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered.startswith(("http://", "https://")):
        return html.escape(text, quote=True)
    if text.startswith("/") and not text.startswith("//"):
        return html.escape(text, quote=True)
    return None


def _summary_html(summary: str | None) -> str:
    if not summary:
        return ""
    return f'<p class="report-summary">{_esc(summary)}</p>'


def _counts_html(counts: dict[str, int]) -> str:
    cards: list[str] = []
    for key in _COUNT_ORDER:
        value = counts.get(key, 0)
        cards.append(
            f'<div class="card card-{key}">'
            f'<span class="card-value">{_esc(value)}</span>'
            f'<span class="card-label">{_esc(_COUNT_LABELS[key])}</span>'
            "</div>"
        )
    return "".join(cards)


def _defect_card(entry: ReportDefectEntry) -> str:
    badges = [f'<span class="badge action-{_esc(entry.action)}">{_esc(entry.action)}</span>']
    if entry.issue_type:
        badges.append(f'<span class="badge">{_esc(entry.issue_type)}</span>')
    if entry.priority:
        badges.append(f'<span class="badge">priority: {_esc(entry.priority)}</span>')
    if entry.severity:
        badges.append(f'<span class="badge">severity: {_esc(entry.severity)}</span>')
    if entry.review_status:
        badges.append(
            f'<span class="badge status-{_esc(entry.review_status)}">review: {_esc(entry.review_status)}</span>'
        )

    meta: list[str] = []

    def add(label: str, value_html: str) -> None:
        if value_html:
            meta.append(f"<div><dt>{label}</dt><dd>{value_html}</dd></div>")

    add("Component", _esc(entry.component))
    add("Platform", _esc(entry.platform))
    add("Signature", f"<code>{_esc(entry.signature)}</code>" if entry.signature else "")
    add("Fingerprint", f"<code>{_esc(entry.fingerprint)}</code>" if entry.fingerprint else "")
    ticket_html = ""
    if entry.ticket_key or entry.ticket_url:
        href = _safe_href(entry.ticket_url)
        key = _esc(entry.ticket_key or entry.ticket_url)
        ticket_html = f'<a href="{href}" rel="noopener noreferrer">{key}</a>' if href else key
    add("Ticket", ticket_html)
    review_bits: list[str] = []
    if entry.reviewer:
        review_bits.append(f"reviewer: {_esc(entry.reviewer)}")
    if entry.review_note:
        review_bits.append(f"note: {_esc(entry.review_note)}")
    add("Review", " · ".join(review_bits))
    add("Detail", _esc(entry.detail))
    add("Error", f'<span class="error">{_esc(entry.error)}</span>' if entry.error else "")
    if entry.labels:
        add("Labels", " ".join(f'<span class="badge">{_esc(label)}</span>' for label in entry.labels))

    meta_html = f'<dl class="defect-meta">{"".join(meta)}</dl>' if meta else ""
    details_html = ""
    if entry.description_html:
        details_html = (
            '<details class="description-details">'
            "<summary>Ticket description</summary>"
            f'<div class="description">{entry.description_html}</div>'
            "</details>"
        )
    return (
        f'<article class="defect" id="defect-{entry.index + 1}">'
        f'<header class="defect-head"><h3>#{entry.index + 1} {_esc(entry.title)}</h3>'
        f'<div class="badges">{"".join(badges)}</div></header>'
        f"{meta_html}{details_html}</article>"
    )


def _defects_html(entries: list[ReportDefectEntry]) -> str:
    if not entries:
        return '<p class="muted">No defects in this run.</p>'
    return "".join(_defect_card(entry) for entry in entries)


def _list_html(heading: str, items: list[str]) -> str:
    if not items:
        return ""
    lis = "".join(f"<li>{_esc(item)}</li>" for item in items)
    return f"<h3>{_esc(heading)}</h3><ul>{lis}</ul>"


def _regression_html(verdict: RegressionVerdict | None) -> str:
    if verdict is None:
        return ""
    rows = "".join(
        "<tr>"
        f"<td>{_esc(row.metric)}</td>"
        f"<td>{_esc(row.baseline)}</td>"
        f"<td>{_esc(row.current)}</td>"
        f"<td>{_esc(row.change)}</td>"
        f'<td><span class="badge status-{_esc(row.status)}">{_esc(row.status)}</span></td>'
        "</tr>"
        for row in verdict.metric_table
    )
    if rows:
        table = (
            '<table class="metric-table"><thead><tr><th>Metric</th><th>Baseline</th>'
            "<th>Current</th><th>Change</th><th>Status</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>"
        )
    else:
        table = '<p class="muted">No metric rows.</p>'

    parts = [
        '<section class="panel regression" id="regression">',
        "<h2>Regression Analysis</h2>",
        '<div class="verdict-head">'
        f'<span class="badge verdict-{_esc(verdict.verdict)}">{_esc(verdict.verdict)}</span>'
        f'<span class="badge">confidence: {_esc(verdict.confidence)}</span>'
        f'<span class="badge">comparable: {"yes" if verdict.comparable else "no"}</span>'
        "</div>",
    ]
    if verdict.summary:
        parts.append(f'<p class="report-summary">{_esc(verdict.summary)}</p>')
    parts.append(table)
    parts.append(_list_html("Comparability Issues", verdict.comparability_issues))
    parts.append(_list_html("Reliability Issues", verdict.reliability_issues))
    parts.append(_list_html("Changed Items", verdict.changed_items))
    parts.append(_list_html("Ruled Out Items", verdict.ruled_out_items))
    parts.append(_list_html("Supporting Evidence", verdict.supporting_evidence))
    parts.append(_list_html("Verification Steps", verdict.verification_steps))
    if verdict.signature:
        parts.append(f'<p class="signature">Signature: <code>{_esc(verdict.signature)}</code></p>')
    parts.append("</section>")
    return "".join(parts)


def _failures_html(entries: list[ReportDefectEntry]) -> str:
    failures = [entry for entry in entries if entry.action == "failed"]
    if not failures:
        return ""
    items: list[str] = []
    for entry in failures:
        bits = [f"<strong>#{entry.index + 1} {_esc(entry.title)}</strong>"]
        if entry.fingerprint:
            bits.append(f"<code>{_esc(entry.fingerprint)}</code>")
        if entry.error:
            bits.append(f'<span class="error">{_esc(entry.error)}</span>')
        items.append(f"<li>{' — '.join(bits)}</li>")
    return (
        '<section class="panel failures" id="failures">'
        f'<h2>Failures</h2><ul>{"".join(items)}</ul></section>'
    )


def render_report_html(
    document: ReportDocument,
    *,
    template: str | None = None,
    template_path: Path | None = None,
) -> str:
    template_text = template
    if template_text is None:
        path = Path(template_path) if template_path is not None else DEFAULT_REPORT_TEMPLATE
        if not path.is_file():
            raise FileNotFoundError(f"report template not found: {path}")
        template_text = path.read_text(encoding="utf-8")

    replacements = {
        "report_title": _esc(document.report_title),
        "report_id": _esc(document.report_id),
        "run_id": _esc(document.run_id),
        "generated_at": _esc(document.generated_at),
        "report_type": _esc(document.report_type),
        "input_mode": _esc(document.input_mode),
        "llm_mode": _esc(document.llm_mode),
        "summary_html": _summary_html(document.summary),
        "counts_html": _counts_html(document.counts),
        "defects_html": _defects_html(document.defects),
        "regression_html": _regression_html(document.regression),
        "failures_html": _failures_html(document.defects),
    }
    unknown = set(_PLACEHOLDER_RE.findall(template_text)) - set(replacements)
    if unknown:
        raise ReportError(f"unknown report template placeholders: {', '.join(sorted(unknown))}")
    return _PLACEHOLDER_RE.sub(lambda match: replacements[match.group(1)], template_text)
