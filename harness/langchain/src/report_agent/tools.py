from __future__ import annotations

from langchain_core.tools import BaseTool, tool

from ticket_adapter import IssueCreate, IssueUpdate, PlaneClient
from .settings import Settings

_ISSUE_SEARCH_FIELDS = {
    "id",
    "identifier",
    "name",
    "description_html",
    "priority",
    "state_id",
    "state_name",
    "label_ids",
    "label_names",
    "url",
}


def build_plane_tools(plane: PlaneClient, settings: Settings) -> dict[str, BaseTool]:
    @tool
    def search_existing_tickets(query: str) -> list[dict]:
        """Search Plane for existing tickets whose title matches a defect query."""
        return [
            issue.model_dump(include=_ISSUE_SEARCH_FIELDS)
            for issue in plane.search_issues(query, limit=10)
        ]

    @tool
    def create_defect_ticket(name: str, description_html: str, priority: str, label_names: list[str]) -> dict:
        """Create a Plane defect ticket with labels ensured and the default state applied."""
        label_ids = plane.ensure_labels(label_names)
        state_id, _ = plane.resolve_state(name=settings.plane_default_state)
        issue = plane.create_issue(
            IssueCreate(
                name=name,
                description_html=description_html,
                priority=priority,
                label_ids=[label_ids[label] for label in label_names if label in label_ids],
                state_id=state_id,
            )
        )
        return issue.model_dump()

    @tool
    def comment_on_ticket(issue_id: str, comment_html: str) -> dict:
        """Append an HTML comment to an existing Plane ticket."""
        return plane.add_comment(issue_id, comment_html).model_dump()

    @tool
    def update_defect_ticket(
        issue_id: str,
        name: str | None = None,
        description_html: str | None = None,
        priority: str | None = None,
        state_id: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> dict:
        """Update fields, state or labels of an existing Plane ticket."""
        add_ids = list(plane.ensure_labels(add_labels or []).values()) if add_labels else []
        remove_ids: list[str] = []
        if remove_labels:
            known = {label_name.casefold(): label_id for label_id, label_name in plane.label_names().items()}
            remove_ids = [
                known[label.casefold()] for label in remove_labels if label.casefold() in known
            ]
        issue = plane.update_issue(
            issue_id,
            IssueUpdate(
                name=name,
                description_html=description_html,
                priority=priority,
                state_id=state_id,
                add_label_ids=add_ids,
                remove_label_ids=remove_ids,
            ),
        )
        return issue.model_dump()

    tools = [
        search_existing_tickets,
        create_defect_ticket,
        comment_on_ticket,
        update_defect_ticket,
    ]
    return {item.name: item for item in tools}
