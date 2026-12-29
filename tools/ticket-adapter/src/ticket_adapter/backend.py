from __future__ import annotations

from typing import Any, Protocol

from .models import Comment, Label, Project, State, Ticket, TicketCreate, TicketError, TicketUpdate


class TicketBackend(Protocol):
    """Platform-neutral ticket operations (Plane today; Jira / Azure DevOps planned).

    Labels and states are addressed by name, never by platform-specific ids, so
    the same contract works on platforms where labels are plain strings. Each
    backend resolves names to native ids internally and maps native workflow
    states onto the canonical groups in models.STATE_GROUPS.
    """

    @property
    def backend_name(self) -> str: ...

    def list_projects(self) -> list[Project]: ...

    def list_labels(self) -> list[Label]: ...

    def ensure_labels(self, names: list[str]) -> dict[str, str]: ...

    def list_states(self) -> list[State]: ...

    def resolve_state(self, *, name: str | None = None, group: str | None = None) -> State: ...

    def list_tickets(self) -> list[Ticket]: ...

    def get_ticket(self, ticket_id: str) -> Ticket | None: ...

    def search_tickets(self, query: str, limit: int = 10) -> list[Ticket]: ...

    def create_ticket(self, data: TicketCreate) -> Ticket: ...

    def update_ticket(self, ticket_id: str, data: TicketUpdate) -> Ticket: ...

    def add_comment(self, ticket_id: str, body_html: str) -> Comment: ...

    def list_comments(self, ticket_id: str) -> list[Comment]: ...


def build_backend(settings: Any | None = None) -> TicketBackend:
    """Create the backend selected by settings.ticket_platform; new platforms register here.

    With no settings, the adapter loads its own configuration (process env > local
    .env > ~/.ticket-adaptor > defaults), so callers do not pass config in. An
    explicit settings object may be injected (CLI / tests).
    """
    if settings is None:
        from .settings import TicketAdapterSettings

        settings = TicketAdapterSettings()
    platform = getattr(settings, "ticket_platform", "plane")
    if platform == "plane":
        from .plane import build_plane_backend

        return build_plane_backend(settings)
    raise TicketError(f"unsupported ticket platform {platform!r} (supported: plane)")