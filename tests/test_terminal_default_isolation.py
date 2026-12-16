import pytest
import yaml

from voicebridge.pty_ws import _write_terminal_profile_config, terminal_profile_env


@pytest.mark.parametrize("model", ["local", {"default": "local", "provider": "strata"},
                                  {"model": "local"}, {"name": "local"}])
def test_browser_reconnect_keeps_gateway_route(tmp_path, model):
    path = tmp_path / "config.yaml"
    original = yaml.safe_dump({"model": model})
    path.write_text(original)
    guard = {"ok": True, "provider": "other", "model": "pinned"}
    assert terminal_profile_env(guard=guard)["HERMES_MODEL"] == "pinned"
    assert not _write_terminal_profile_config(tmp_path, guard)
    assert path.read_text() == original


def test_empty_home_still_gets_initial_route(tmp_path):
    guard = {"provider": "strata", "model": "local", "base_url": "http://localhost:8090/v1"}
    assert _write_terminal_profile_config(tmp_path, guard)
    assert yaml.safe_load((tmp_path / "config.yaml").read_text())["model"]["default"] == "local"
