from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


class PlaneError(RuntimeError):
    pass


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class PlaneIssue(BaseModel):
    id: str
    sequence_id: int = 0
    identifier: str = ""
    name: str
    description_html: str = ""
    priority: str = "medium"
    state_id: str = ""
    state_name: str | None = None
    state_group: str | None = None
    label_ids: list[str] = Field(default_factory=list)
    label_names: list[str] = Field(default_factory=list)
    url: str = ""
    created_at: str = ""
    updated_at: str = ""


class PlaneComment(BaseModel):
    id: str
    issue_id: str
    comment_html: str
    created_at: str = ""


class IssueCreate(BaseModel):
    name: str
    description_html: str
    priority: str = "medium"
    label_ids: list[str] = Field(default_factory=list)
    state_id: str | None = None


class IssueUpdate(BaseModel):
    name: str | None = None
    description_html: str | None = None
    priority: str | None = None
    state_id: str | None = None
    add_label_ids: list[str] = Field(default_factory=list)
    remove_label_ids: list[str] = Field(default_factory=list)

    def has_changes(self) -> bool:
        return any(
            [
                self.name is not None,
                self.description_html is not None,
                self.priority is not None,
                self.state_id is not None,
                self.add_label_ids,
                self.remove_label_ids,
            ]
        )
