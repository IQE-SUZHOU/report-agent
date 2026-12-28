from __future__ import annotations

from langchain_core.tools import BaseTool, tool

from ticket_adapter import TicketBackend, TicketCreate, TicketUpdate
from .settings import Settings

_TICKET_SEARCH_FIELDS = {
    "id",
    "key",
    "title",
    "description_html",
    "priority",
    "state",
    "state_group",
    "labels",
    "url",
}


def build_ticket_tools(backend: TicketBackend, settings: Settings) -> dict[str, BaseTool]:
    @tool
    def search_existing_tickets(query: str) -> list[dict]:
        """Search the ticket platform for existing tickets whose title matches a defect query."""
        return [
            ticket.model_dump(include=_TICKET_SEARCH_FIELDS)
            for ticket in backend.search_tickets(query, limit=10)
        ]

    @tool
    def create_defect_ticket(title: str, description_html: str, priority: str, labels: list[str]) -> dict:
        """Create a defect ticket with labels ensured and the default state applied."""
        ticket = backend.create_ticket(
            TicketCreate(
                title=title,
                description_html=description_html,
                priority=priority,
                labels=labels,
                state=settings.ticket_default_state,
            )
        )
        return ticket.model_dump()

    @tool
    def comment_on_ticket(ticket_id: str, comment_html: str) -> dict:
        """Append an HTML comment to an existing ticket."""
        return backend.add_comment(ticket_id, comment_html).model_dump()

    @tool
    def update_defect_ticket(
        ticket_id: str,
        title: str | None = None,
        description_html: str | None = None,
        priority: str | None = None,
        state: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> dict:
        """Update fields, state or labels of an existing ticket."""
        ticket = backend.update_ticket(
            ticket_id,
            TicketUpdate(
                title=title,
                description_html=description_html,
                priority=priority,
                state=state,
                add_labels=add_labels or [],
                remove_labels=remove_labels or [],
            ),
        )
        return ticket.model_dump()

    tools = [
        search_existing_tickets,
        create_defect_ticket,
        comment_on_ticket,
        update_defect_ticket,
    ]
    return {item.name: item for item in tools}