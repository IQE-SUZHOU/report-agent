from __future__ import annotations

import hashlib
import re

from pydantic import BaseModel

from .models import Defect, Priority, ReviewItem, utcnow_iso
from ticket_adapter import TicketBackend, build_backend
from .render import build_description_html, build_review_comment_html, has_review_marker
from .settings import Settings
from .store import Store
from .tools import build_ticket_tools


class ReviewError(RuntimeError):
    pass


class ReviewNotFound(ReviewError):
    pass


class ReviewStateError(ReviewError):
    pass


AUDIT_KEY_DECIDED = "decided"


class ReviewEdits(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: Priority | None = None

    def empty(self) -> bool:
        return self.title is None and self.description is None and self.priority is None


def _change_key(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:12]


class ReviewService:
    """Post-filing, asynchronous human review. Never called from the automated filing path."""

    def __init__(
        self,
        settings: Settings,
        *,
        backend: TicketBackend | None = None,
        store: Store | None = None,
    ) -> None:
        self.settings = settings
        self.backend = backend or build_backend(settings)
        self.store = store or Store(settings.db_path)
        self.tools = build_ticket_tools(self.backend, settings)

    def list(self, status: str | None = None) -> list[ReviewItem]:
        return self.store.list_reviews(status=status)

    def get(self, review_id: str) -> ReviewItem:
        item = self.store.get_review(review_id)
        if item is None:
            raise ReviewNotFound(f"review {review_id} not found")
        return item

    def _require_pending(self, review_id: str) -> ReviewItem:
        item = self.get(review_id)
        if item.status != "pending":
            raise ReviewStateError(f"review {review_id} is already {item.status}")
        return item

    def _apply_edits(self, review: ReviewItem, edits: ReviewEdits) -> tuple[list[str], list[str]]:
        snapshot = dict(review.snapshot)
        defect_data = dict(snapshot.get("defect") or {})
        changes: dict = {}
        changed: list[str] = []
        change_lines: list[str] = []
        old_title = defect_data.get("title") or review.title
        old_description = defect_data.get("description") or ""
        old_priority = defect_data.get("priority") or ""

        if edits.title is not None:
            title = re.sub(r"\s+", " ", edits.title).strip()
            if not title:
                raise ReviewError("title must not be empty")
            if title != old_title:
                changes["title"] = title
                defect_data["title"] = title
                changed.append("title")
                change_lines.append(f'title: "{old_title}" -> "{title}"')
        if edits.description is not None:
            description = edits.description.strip()
            if description != old_description:
                defect_data["description"] = description
                changed.append("description")
                change_lines.append("description updated")
        if edits.priority is not None:
            if edits.priority != old_priority:
                changes["priority"] = edits.priority
                defect_data["priority"] = edits.priority
                changed.append("priority")
                change_lines.append(f"priority: {old_priority} -> {edits.priority}")

        if not changed:
            return changed, change_lines

        defect = Defect.model_validate(defect_data)
        if "description" in changed:
            changes["description_html"] = build_description_html(
                defect,
                report_id=snapshot.get("report_id", ""),
                report_type=snapshot.get("report_type", "single_defect"),
                source=snapshot.get("source"),
            )
        self.tools["update_defect_ticket"].invoke({"ticket_id": review.plane_issue_id, **changes})
        snapshot["defect"] = defect.model_dump()
        self.store.update_review(review.id, snapshot=snapshot, title=defect.title)
        return changed, change_lines

    def _append_audit(
        self,
        review: ReviewItem,
        action: str,
        reviewer: str | None,
        note: str | None,
        changes: list[str],
        key: str,
    ) -> None:
        """Append the review audit comment once per (review_id, action, key) — safe to retry."""
        comments = self.backend.list_comments(review.plane_issue_id)
        if any(has_review_marker(comment.body_html, review.id, action, key) for comment in comments):
            return
        self.backend.add_comment(
            review.plane_issue_id,
            build_review_comment_html(
                action, reviewer, note, review_id=review.id, change_key=key, changes=changes
            ),
        )

    def edit(self, review_id: str, edits: ReviewEdits, *, reviewer: str | None = None) -> ReviewItem:
        review = self._require_pending(review_id)
        if edits.empty():
            raise ReviewError("no fields to edit: provide title, description or priority")
        changed, lines = self._apply_edits(review, edits)
        if not changed:
            # repeating the same edit is a no-op: do not append a duplicate audit comment
            return self.get(review_id)
        self._append_audit(
            review, "edited", reviewer, f"fields updated: {', '.join(changed)}", lines, _change_key(lines)
        )
        return self.get(review_id)

    def approve(
        self,
        review_id: str,
        *,
        reviewer: str | None = None,
        note: str | None = None,
        edits: ReviewEdits | None = None,
    ) -> ReviewItem:
        review = self._require_pending(review_id)
        change_lines: list[str] = []
        if edits is not None and not edits.empty():
            _, change_lines = self._apply_edits(review, edits)
        self.tools["update_defect_ticket"].invoke(
            {
                "ticket_id": review.plane_issue_id,
                "add_labels": [self.settings.review_approved_label],
                "remove_labels": [self.settings.review_pending_label],
            }
        )
        self._append_audit(review, "approved", reviewer, note, change_lines, AUDIT_KEY_DECIDED)
        updated = self.store.update_review(
            review.id, status="approved", reviewer=reviewer, note=note, decided_at=utcnow_iso()
        )
        assert updated is not None
        return updated

    def reject(
        self,
        review_id: str,
        *,
        reviewer: str | None = None,
        note: str | None = None,
    ) -> ReviewItem:
        review = self._require_pending(review_id)
        cancelled = self.backend.resolve_state(group="cancelled")
        self.tools["update_defect_ticket"].invoke(
            {
                "ticket_id": review.plane_issue_id,
                "state": cancelled.name,
                "add_labels": [self.settings.review_rejected_label],
                "remove_labels": [self.settings.review_pending_label],
            }
        )
        self._append_audit(review, "rejected", reviewer, note, [], AUDIT_KEY_DECIDED)
        updated = self.store.update_review(
            review.id, status="rejected", reviewer=reviewer, note=note, decided_at=utcnow_iso()
        )
        assert updated is not None
        return updated
