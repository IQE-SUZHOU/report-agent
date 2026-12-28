from __future__ import annotations

from typing import Any, Protocol

from .models import IssueCreate, IssueUpdate, PlaneComment, PlaneIssue


class PlaneClient(Protocol):
    def ensure_labels(self, names: list[str]) -> dict[str, str]: ...

    def label_names(self) -> dict[str, str]: ...

    def list_states(self) -> list[dict]: ...

    def resolve_state(self, *, name: str | None = None, group: str | None = None) -> tuple[str, str]: ...

    def list_issues(self) -> list[PlaneIssue]: ...

    def get_issue(self, issue_id: str) -> PlaneIssue | None: ...

    def search_issues(self, query: str, limit: int = 10) -> list[PlaneIssue]: ...

    def create_issue(self, data: IssueCreate) -> PlaneIssue: ...

    def update_issue(self, issue_id: str, data: IssueUpdate) -> PlaneIssue: ...

    def add_comment(self, issue_id: str, comment_html: str) -> PlaneComment: ...

    def list_comments(self, issue_id: str) -> list[PlaneComment]: ...


def build_client(settings: Any) -> PlaneClient:
    """Create a Plane client from any settings object exposing the plane_* attributes."""
    if settings.plane_backend == "http":
        from .http import HttpPlaneClient

        return HttpPlaneClient(
            base_url=settings.plane_base_url,
            api_key=settings.plane_api_key,
            workspace_slug=settings.plane_workspace_slug,
            project_id=settings.plane_project_id,
            project_identifier=settings.plane_project_identifier,
            web_url=settings.plane_web_url,
        )
    from .mock import MockPlaneClient

    return MockPlaneClient(
        settings.plane_mock_store,
        project_id=settings.plane_project_id,
        project_identifier=settings.plane_project_identifier,
        workspace_slug=settings.plane_workspace_slug,
        web_url=settings.plane_web_url,
    )
