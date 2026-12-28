from types import SimpleNamespace

import pytest

from ticket_adapter import PlaneMockBackend, TicketError, build_backend
from ticket_adapter.settings import TicketAdapterSettings


def test_default_platform_is_plane(tmp_path):
    settings = TicketAdapterSettings(plane_mock_store=tmp_path / "plane.json")
    assert settings.ticket_platform == "plane"
    backend = build_backend(settings)
    assert isinstance(backend, PlaneMockBackend)


def test_http_backend_selection(tmp_path):
    settings = TicketAdapterSettings(plane_backend="http", ticket_api_key="k", plane_mock_store=tmp_path / "x.json")
    backend = build_backend(settings)
    assert type(backend).__name__ == "PlaneHttpBackend"


def test_unsupported_platform_raises():
    settings = SimpleNamespace(ticket_platform="jira")
    with pytest.raises(TicketError, match="unsupported ticket platform 'jira'"):
        build_backend(settings)


def test_settings_without_platform_attr_defaults_to_plane(tmp_path):
    settings = SimpleNamespace(
        plane_backend="mock",
        plane_mock_store=tmp_path / "plane.json",
        plane_project_id="p",
        plane_project_identifier="OPS",
        plane_workspace_slug="ws",
        plane_web_url=None,
    )
    assert isinstance(build_backend(settings), PlaneMockBackend)