from __future__ import annotations

from typing import Any

from ..backend import TicketBackend


def build_plane_backend(settings: Any) -> TicketBackend:
    if settings.plane_backend == "http":
        from .http import PlaneHttpBackend

        return PlaneHttpBackend(
            base_url=settings.ticket_base_url or "https://api.plane.so",
            api_key=settings.ticket_api_key,
            workspace_slug=settings.plane_workspace_slug,
            project_id=settings.plane_project_id,
            project_identifier=settings.plane_project_identifier,
            web_url=settings.plane_web_url,
            default_state=settings.ticket_default_state,
        )
    from .mock import PlaneMockBackend

    return PlaneMockBackend(
        settings.plane_mock_store,
        project_id=settings.plane_project_id,
        project_identifier=settings.plane_project_identifier,
        workspace_slug=settings.plane_workspace_slug,
        web_url=settings.plane_web_url,
        default_state=settings.ticket_default_state,
    )