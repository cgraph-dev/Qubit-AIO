from io import BytesIO
import os
from unittest.mock import Mock

import pytest
from PIL import Image, ImageGrab

from voicebridge import computer_use as cu, native_desktop as native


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
    monkeypatch.setattr(native, "command", lambda _: ["fixed"])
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
