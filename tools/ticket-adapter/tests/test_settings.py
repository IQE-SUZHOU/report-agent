from pathlib import Path

from ticket_adapter.settings import USER_CONFIG_FILE, TicketAdapterSettings


def test_default_env_file_places_user_config_as_fallback():
    files = TicketAdapterSettings.model_config["env_file"]
    assert files[0] == USER_CONFIG_FILE == Path.home() / ".ticket-adaptor"
    assert files[1] == ".env"


def test_user_config_fills_keys_absent_from_local_env(tmp_path):
    user = tmp_path / "user.env"
    proj = tmp_path / "proj.env"
    user.write_text("PLANE_PROJECT_IDENTIFIER=USR\nTICKET_DEFAULT_STATE=New\n")
    proj.write_text("TICKET_DEFAULT_STATE=Backlog\n")
    settings = TicketAdapterSettings(_env_file=(user, proj))
    assert settings.ticket_default_state == "Backlog"  # local wins on overlap
    assert settings.plane_project_identifier == "USR"  # user fallback


def test_process_env_overrides_both_files(tmp_path, monkeypatch):
    user = tmp_path / "user.env"
    proj = tmp_path / "proj.env"
    user.write_text("TICKET_DEFAULT_STATE=New\n")
    proj.write_text("TICKET_DEFAULT_STATE=Backlog\n")
    monkeypatch.setenv("TICKET_DEFAULT_STATE", "Triage")
    settings = TicketAdapterSettings(_env_file=(user, proj))
    assert settings.ticket_default_state == "Triage"


def test_missing_user_config_file_is_tolerated(tmp_path):
    proj = tmp_path / "proj.env"
    proj.write_text("PLANE_PROJECT_IDENTIFIER=OPS\n")
    settings = TicketAdapterSettings(_env_file=(tmp_path / "absent.env", proj))
    assert settings.plane_project_identifier == "OPS"