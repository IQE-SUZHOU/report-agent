from __future__ import annotations

import uuid

from .defects import clean_labels, effective_issue_type, is_reserved_label, to_defect
from .dedupe import match_duplicate
from .ingest import InputError, RawInput, load_raw, parse_structured
from .llm import build_extraction_chain
from .models import (
    Defect,
    DefectOutcome,
    ExtractionResult,
    ParsedReport,
    RegressionVerdict,
    ReviewItem,
    RunResult,
    utcnow_iso,
)
from ticket_adapter import Ticket, TicketBackend, build_backend
from .render import (
    build_description_html,
    build_recurrence_comment_html,
    fingerprint_label,
    has_comment_marker,
    parse_marker,
)
from .settings import Settings
from .store import Store
from .tools import build_ticket_tools


class ReportAgent:
    """Turns single defect reports and test summaries into defect tickets with dedupe and a non-blocking review queue."""

    def __init__(
        self,
        settings: Settings,
        *,
        backend: TicketBackend | None = None,
        store: Store | None = None,
    ) -> None:
        self.settings = settings
        self.backend = backend or build_backend()
        self.store = store or Store(settings.db_path)
        self.llm_mode = settings.resolved_llm_mode()
        self.tools = build_ticket_tools(self.backend)
        self._extraction_chain = None

    def run(
        self,
        source: str | None = None,
        *,
        text: str | None = None,
        payload: dict | None = None,
        verdict: RegressionVerdict | None = None,
    ) -> RunResult:
        raw = load_raw(source, text=text, payload=payload)
        report = self.understand(raw)
        run_id = f"run-{uuid.uuid4().hex[:12]}"

        outcomes: list[DefectOutcome] = []
        for index, defect in enumerate(report.defects):
            try:
                outcomes.append(self._file_defect(run_id, report, index, defect))
            except Exception as exc:  # one failing defect must not abort the run
                outcomes.append(
                    DefectOutcome(
                        index=index,
                        title=defect.title,
                        fingerprint=defect.fingerprint,
                        action="failed",
                        priority=defect.priority,
                        severity=defect.severity,
                        error=str(exc),
                    )
                )

        counts = {"total": len(outcomes), "created": 0, "duplicate_commented": 0, "already_recorded": 0, "failed": 0}
        for outcome in outcomes:
            counts[outcome.action] += 1

        result = RunResult(
            run_id=run_id,
            report_id=report.report_id,
            report_type=report.report_type,
            input_mode=report.input_mode,
            llm_mode=self.llm_mode,
            summary=report.summary,
            counts=counts,
            outcomes=outcomes,
            created_at=utcnow_iso(),
        )
        self.store.save_run(result)
        self.store.save_run_details(
            result.run_id, defects=report.defects, verdict=verdict, source=report.source
        )
        return result

    # ---- understanding ----

    def understand(self, raw: RawInput) -> ParsedReport:
        if raw.payload is not None:
            parsed = parse_structured(raw.payload, raw.content_hash)
            if parsed is not None:
                return parsed
        extracted: ExtractionResult = self._get_extraction_chain().invoke({"text": raw.text})
        return self._from_extraction(raw, extracted)

    def _get_extraction_chain(self):
        if self._extraction_chain is None:
            self._extraction_chain = build_extraction_chain(self.settings)
        return self._extraction_chain

    def _from_extraction(self, raw: RawInput, extracted: ExtractionResult) -> ParsedReport:
        if not extracted.defects:
            raise InputError("no defects could be extracted from the report")
        defects: list[Defect] = []
        for index, item in enumerate(extracted.defects):
            # Identity is derived in code from the extracted fields; the model-supplied
            # signature drifts across runs and is never trusted as the dedupe identity.
            try:
                defects.append(to_defect(item.model_copy(update={"signature": None})))
            except ValueError as exc:
                raise InputError(f"extracted defect at index {index} is invalid: {exc}") from exc
        report_id = (extracted.report_id or "").strip() or f"auto-{raw.content_hash[:12]}"
        return ParsedReport(
            report_id=report_id,
            report_type=extracted.report_type,
            input_mode="text",
            content_hash=raw.content_hash,
            summary=extracted.summary,
            defects=defects,
        )

    # ---- filing ----

    def _find_duplicate(self, defect: Defect) -> tuple[Ticket, str] | None:
        candidates: list[Ticket] = []
        seen: set[str] = set()
        link = self.store.find_latest_link(defect.fingerprint)
        if link and link.get("plane_issue_id"):
            issue = self.backend.get_ticket(link["plane_issue_id"])
            if issue is not None:
                candidates.append(issue)
                seen.add(issue.id)
        # The managed fp:<fingerprint> label survives Plane HTML sanitization that
        # strips comment markers, so tickets are also found by label.
        wanted_label = fingerprint_label(defect.fingerprint).casefold()
        for issue in self.backend.list_tickets():
            if issue.id in seen:
                continue
            if any(label.strip().casefold() == wanted_label for label in issue.labels):
                candidates.append(issue)
                seen.add(issue.id)
        rows = self.tools["search_existing_tickets"].invoke({"query": defect.title})
        for row in rows:
            issue = Ticket.model_validate(row)
            if issue.id in seen:
                continue
            candidates.append(issue)
            seen.add(issue.id)
        match, reason = match_duplicate(defect, candidates, self.settings.dedupe_similarity_threshold)
        if match is None:
            return None
        return match, reason

    def _file_defect(self, run_id: str, report: ParsedReport, index: int, defect: Defect) -> DefectOutcome:
        duplicate = self._find_duplicate(defect)
        if duplicate is not None:
            issue, reason = duplicate
            marker = parse_marker(issue.description_html)
            if marker and marker.report_id == report.report_id:
                return self._existing_outcome(
                    index, defect, issue, "already_recorded", f"already filed by report {report.report_id} ({reason})"
                )
            link = self.store.find_report_link(report.report_id, defect.fingerprint)
            if link and link.get("plane_issue_id") == issue.id:
                return self._existing_outcome(
                    index, defect, issue, "already_recorded", f"already linked to this ticket by report {report.report_id} ({reason})"
                )
            comments = self.backend.list_comments(issue.id)
            if any(
                has_comment_marker(comment.body_html, report.report_id, defect.fingerprint)
                for comment in comments
            ):
                return self._existing_outcome(
                    index, defect, issue, "already_recorded", f"report {report.report_id} already linked via comment ({reason})"
                )
            comment_html = build_recurrence_comment_html(
                defect, report_id=report.report_id, report_type=report.report_type, source=report.source
            )
            self.tools["comment_on_ticket"].invoke({"ticket_id": issue.id, "comment_html": comment_html})
            return self._existing_outcome(
                index, defect, issue, "duplicate_commented", f"matched {issue.key}: {reason}"
            )

        managed = self.settings.managed_labels()
        own_labels = clean_labels([label for label in defect.labels if not is_reserved_label(label)], exclude=managed)
        labels = clean_labels(
            [
                self.settings.agent_label,
                self.settings.review_pending_label,
                self.settings.agent_source_label,
                f"type:{effective_issue_type(defect)}",
                fingerprint_label(defect.fingerprint),
                *own_labels,
            ]
        )
        description_html = build_description_html(
            defect, report_id=report.report_id, report_type=report.report_type, source=report.source
        )
        created = self.tools["create_defect_ticket"].invoke(
            {
                "title": defect.title,
                "description_html": description_html,
                "priority": defect.priority,
                "labels": labels,
            }
        )
        now = utcnow_iso()
        review = ReviewItem(
            id=f"rev-{uuid.uuid4().hex[:10]}",
            run_id=run_id,
            defect_index=index,
            plane_issue_id=created["id"],
            plane_issue_identifier=created.get("key"),
            plane_issue_url=created.get("url"),
            title=defect.title,
            snapshot={
                "defect": defect.model_dump(),
                "report_id": report.report_id,
                "report_type": report.report_type,
                "source": report.source,
            },
            status="pending",
            created_at=now,
            updated_at=now,
        )
        self.store.create_review(review)
        return DefectOutcome(
            index=index,
            title=defect.title,
            fingerprint=defect.fingerprint,
            action="created",
            plane_issue_id=created["id"],
            plane_issue_identifier=created.get("key"),
            plane_issue_url=created.get("url"),
            review_id=review.id,
            priority=defect.priority,
            severity=defect.severity,
            detail="ticket created; queued for async review",
        )

    @staticmethod
    def _existing_outcome(
        index: int, defect: Defect, issue: Ticket, action: str, detail: str
    ) -> DefectOutcome:
        return DefectOutcome(
            index=index,
            title=defect.title,
            fingerprint=defect.fingerprint,
            action=action,  # type: ignore[arg-type]
            plane_issue_id=issue.id,
            plane_issue_identifier=issue.key,
            plane_issue_url=issue.url,
            priority=defect.priority,
            severity=defect.severity,
            detail=detail,
        )
