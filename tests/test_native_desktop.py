from io import BytesIO
import os
from unittest.mock import Mock

import pytest
from PIL import Image, ImageGrab

from voicebridge import computer_use as cu, native_desktop as native

@pytest.fixture(autouse=True)
def interactive_session(monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)



def test_region(monkeypatch):
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    grab = Mock(return_value=Image.new("RGB", (11, 5)))
    monkeypatch.setattr(ImageGrab, "grab", grab)
    with pytest.raises(ValueError):
        native.capture((0, 0, float("nan"), 1))
    grab.assert_not_called()
    assert Image.open(BytesIO(native.capture((0.25, 0, 1, 1)))).size == (8, 5)


def test_no_capture_without_consent(monkeypatch):
    grab = Mock()
    monkeypatch.setattr(cu, "_estop", lambda _: False)
    assert cu.snapshot(None, grabber=grab)["state"] == "denied"
    grab.assert_not_called()


def test_hyprland_multiple_outputs(monkeypatch):
    monkeypatch.setattr(native.sys, "platform", "linux")
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "demo")
    run = Mock(return_value=b"[{},{}]")
    monkeypatch.setattr(native.subprocess, "check_output", run)
    with pytest.raises(RuntimeError):
        native.capture()
    assert run.call_count == 1


@pytest.mark.parametrize("app", native.APPS)
def test_launch_gate(app, monkeypatch):
    monkeypatch.setattr(cu, "_estop", lambda _: False)
    # Hermetic: never touch a host-installed voice unit during the launch test.
    monkeypatch.setattr(native, "start_voice", lambda: None)
    monkeypatch.setattr(native, "command", lambda _, env: ["fixed"])
    monkeypatch.setenv("QUBIT_BAO_TEST", "secret")
    spawn = Mock()
    spawn.return_value.wait.return_value = 0
    monkeypatch.setattr(native.subprocess, "Popen", spawn)
    launcher = native.launcher_for(app)
    assert native.launcher_for(app + " --bad") is None
    assert cu.launch_app(None, app, launcher=launcher)["state"] == "denied"
    assert not launcher(app, "remote")["ok"]
    spawn.assert_not_called()
    assert cu.launch_app(None, app, confirmed=True, launcher=launcher)["state"] == "OK"
    assert "QUBIT_BAO_TEST" not in spawn.call_args.kwargs["env"]
    monkeypatch.setattr(cu, "_estop", lambda _: True)
    assert cu.launch_app(None, app, confirmed=True, launcher=launcher)["state"] == "ESTOP"
    assert spawn.call_count == 1


@pytest.mark.skipif(not os.getenv("QUBIT_TEST_XVFB"), reason="isolated Xvfb only")
def test_virtual_display():
    assert Image.open(BytesIO(native.capture())).size == (800, 600)


def test_task_is_one_request(monkeypatch, tmp_path):
    monkeypatch.setattr(cu, "_estop", lambda _: False)
    run = Mock()
    monkeypatch.setattr(native.subprocess, "run", run)
    monkeypatch.setattr(native, "ROOT", tmp_path)
    with pytest.raises(PermissionError):
        native.run_task(None, "opensky", "hello", False)
    with pytest.raises(ValueError):
        native.run_task(None, "opensky", "hello\nworld", True)
    run.assert_not_called()
    native.run_task(None, "opensky", "--help", True)
    assert run.call_args.kwargs["input"] == b"--help\n"
    assert "--help" not in run.call_args.args[0]


def test_assistant_probe_isolated_failures(monkeypatch, tmp_path):
    monkeypatch.setattr(native, "ROOT", tmp_path)
    monkeypatch.setattr(native, "command", lambda app: ["mock"])
    run = Mock(return_value=Mock(stdout=b"Usage: opensky-cli", stderr=b""))
    monkeypatch.setattr(native.subprocess, "run", run)
    result = native.probe_assistants()
    assert result["state"] == "FAILED"
    assert result["apps"]["opensky"]["cli"]
    assert run.call_args.args[0][-1] == "--help"


def test_setup_requires_confirmation_and_deduplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(cu, "_estop", lambda _: False)
    monkeypatch.setattr(native, "ROOT", tmp_path)
    monkeypatch.setattr(native, "_setup_process", None)
    monkeypatch.setenv("QUBIT_BAO_TEST", "secret")
    spawn = Mock()
    spawn.return_value.poll.return_value = None
    monkeypatch.setattr(native.subprocess, "Popen", spawn)
    launcher = native.launcher_for(native.SETUP)
    assert cu.launch_app(None, native.SETUP, launcher=launcher)["state"] == "denied"
    assert not launcher(native.SETUP, "remote")["ok"]
    spawn.assert_not_called()
    for _ in range(2):
        assert cu.launch_app(None, native.SETUP, confirmed=True, launcher=launcher)["state"] == "OK"
    spawn.assert_called_once()
    assert spawn.call_args.args[0] == [native.sys.executable, str(native.INSTALLER), "--auto"]
    assert "QUBIT_BAO_TEST" not in spawn.call_args.kwargs["env"]


def test_setup_distinguishes_voice_and_hyprland(monkeypatch):
    monkeypatch.setattr(native.sys, "platform", "linux")
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "demo")
    monkeypatch.setattr(native.subprocess, "check_output", Mock(return_value=b"[{},{}]"))
    monkeypatch.setattr(native, "voice_ready", lambda: True)
    info = cu.desktop_ops()["assistant_setup"]
    assert info["voice"] and info["outputs"] == 2 and info["os"] == "Linux"


def test_hyprland_uses_interactive_window_without_overlay(monkeypatch, tmp_path):
    import sys
    monkeypatch.setattr(native.sys, "platform", "linux")
    monkeypatch.setattr(native, "ROOT", tmp_path)
    monkeypatch.setattr(native, "deskdive_binary", lambda: tmp_path / "deskdive")
    monkeypatch.setitem(sys.modules, "tkinter", Mock())
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "test")
    monkeypatch.setenv("DISPLAY", ":9")
    argv = native.command("deskdive")
    assert argv[1].endswith("deskdive_window.py")
    assert argv[2:] == [str(tmp_path / "deskdive"), "run", "--headless", "--session", "x11"]
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE")
    monkeypatch.setattr(native.shutil, "which", lambda name: name)
    assert "--headless" not in native.command("deskdive")


def test_service_launch_uses_new_xorg_session(monkeypatch):
    monkeypatch.setattr(native.sys, "platform", "linux")
    monkeypatch.setenv("INVOCATION_ID", "service")
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "old")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    monkeypatch.setenv("DISPLAY", ":1")
    monkeypatch.setattr(native.subprocess, "check_output", Mock(return_value=(
        b'{"DISPLAY":":7","XDG_SESSION_TYPE":"x11","XAUTHORITY":"/tmp/cookie",'
        b'"WAYLAND_DISPLAY":"stale","HYPRLAND_INSTANCE_SIGNATURE":"old","PRIVATE":"hidden"}')))
    env = native.desktop_environment()
    assert env["DISPLAY"] == ":7"
    assert env["XAUTHORITY"] == "/tmp/cookie"
    assert not {"PRIVATE", "WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE"} & env.keys()
    monkeypatch.setattr(native, "deskdive_binary", lambda: "deskdive")
    monkeypatch.setattr(native.shutil, "which", lambda name: name)
    assert "--headless" not in native.command("deskdive", env)


def test_service_without_user_manager_keeps_display(monkeypatch):
    monkeypatch.setattr(native.sys, "platform", "linux")
    monkeypatch.setenv("INVOCATION_ID", "service")
    monkeypatch.setenv("DISPLAY", ":8")
    monkeypatch.setattr(native.subprocess, "check_output", Mock(side_effect=OSError))
    assert native.desktop_environment()["DISPLAY"] == ":8"


def test_local_voice_is_scoped_to_session(tmp_path, monkeypatch):
    from voicebridge import deskdive_voice as voice

    monkeypatch.setattr(voice.sys, "platform", "linux")
    monkeypatch.setattr(voice.sys, "argv", ["deskdive_voice", "--check"])
    monkeypatch.setattr(voice.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(voice, "ROOT", tmp_path)
    monkeypatch.setattr(voice, "deskdive_binary", lambda: "deskdive")
    base = tmp_path / ".monstarx-studio/opensky/whisper-v1"
    (base / "models").mkdir(parents=True)
    (base / "models/ggml-base.bin").touch()
    (base / "whisper-server").touch()
    original = tmp_path / "local.toml"
    original.write_text('speech = "disabled"')
    server = Mock()
    monkeypatch.setattr(voice.subprocess, "Popen", Mock(return_value=server))
    monkeypatch.setattr(voice, "wait_ready", Mock())
    configs = []

    def doctor(cmd, env):
        assert cmd[1] == "doctor"
        configs.append(cmd[-1])
        assert 'speech = "local_voice"' in cmd[-1].read_text()
        return 0

    monkeypatch.setattr(voice.subprocess, "call", doctor)
    assert voice.main() == 0
    assert not configs[0].exists()
    assert original.read_text() == 'speech = "disabled"'
    server.terminate.assert_called_once()
