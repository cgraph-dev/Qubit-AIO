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
