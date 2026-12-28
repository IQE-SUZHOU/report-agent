from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

PRIORITIES = ("urgent", "high", "medium", "low", "none")
STATE_GROUPS = ("backlog", "unstarted", "started", "completed", "cancelled")


class TicketError(RuntimeError):
    pass


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Project(BaseModel):
    id: str
    key: str = ""
    name: str = ""
    url: str = ""


class Label(BaseModel):
    id: str
    name: str


class State(BaseModel):
    id: str
    name: str
    group: str = ""


class Ticket(BaseModel):
    id: str
    key: str = ""
    title: str
    description_html: str = ""
    priority: str = "medium"
    state: str = ""
    state_group: str = ""
    labels: list[str] = Field(default_factory=list)
    url: str = ""
    created_at: str = ""
    updated_at: str = ""


class Comment(BaseModel):
    id: str
    ticket_id: str
    body_html: str
    created_at: str = ""


class TicketCreate(BaseModel):
    title: str
    description_html: str = ""
    priority: str = "medium"
    labels: list[str] = Field(default_factory=list)
    state: str | None = None


class TicketUpdate(BaseModel):
    title: str | None = None
    description_html: str | None = None
    priority: str | None = None
    state: str | None = None
    add_labels: list[str] = Field(default_factory=list)
    remove_labels: list[str] = Field(default_factory=list)

    def has_changes(self) -> bool:
        return any(
            [
                self.title is not None,
                self.description_html is not None,
                self.priority is not None,
                self.state is not None,
                self.add_labels,
                self.remove_labels,
            ]
        )