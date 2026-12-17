from unittest.mock import Mock, patch

import pytest

from voicebridge.office_launcher import status


@pytest.mark.parametrize("url", ["http://localhost:0/", "http://[::1]:0/", "http://127.0.0.1:65536/"])
def test_invalid_port_never_probes_another_service(url):
    cfg = Mock()
    cfg.get.return_value = url
    with patch("voicebridge.office_launcher.http.client.HTTPConnection") as connect:
        assert status(cfg) == {"state": "invalid", "url": None}
        connect.assert_not_called()


def test_explicit_port_and_launch_target_match():
    cfg = Mock()
    cfg.get.return_value = "http://[::1]:4747"
    with patch("voicebridge.office_launcher.http.client.HTTPConnection") as connect:
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"ok":true,"name":"Qubit Office"}'
        assert status(cfg) == {"state": "running", "url": "http://[::1]:4747/"}
        connect.assert_called_once_with("::1", 4747, timeout=1.5)
        connect.return_value.request.assert_called_once_with("GET", "/health")
        connect.return_value.close.assert_called_once()


def test_repeated_click_joins_existing_job(monkeypatch):
    from voicebridge import office_launcher as office

    cfg = Mock()
    cfg.get.return_value = office.DEFAULT_URL
    monkeypatch.setattr(office, "_job", None)
    with patch.object(office, "status", return_value={"state":"stopped", "url":office.DEFAULT_URL}), \
            patch.object(office.threading, "Thread") as thread:
        assert not office.launcher(cfg).get("busy")
        assert office.launcher(cfg, start=True)["busy"]
        assert office.launcher(cfg, start=True)["busy"]
        thread.return_value.start.assert_called_once()


def test_never_install_over_running_or_invalid_target():
    from voicebridge import office_launcher as office

    for state in ("invalid", "running"):
        with patch.object(office, "status", return_value={"state":state}), \
                patch.object(office.threading, "Thread") as thread:
            assert office.launcher(Mock(), start=True)["state"] == state
            thread.assert_not_called()
