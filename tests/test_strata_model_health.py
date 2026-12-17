import json
from unittest.mock import patch

import pytest

from voicebridge.lifecycle import _runtime_model_record


def probe(url="http://127.0.0.1:8090/v1", offline=False):
    cfg = {"intent": {"runner": {"alias": "test-35b", "url": url}}}
    return _runtime_model_record(cfg, offline=offline)


@pytest.mark.parametrize("model,expected", [
    ({"id": "test-35b", "owned_by": "strata", "status": {"value": "loaded"}}, "OK"),
    ({"id": "test-35b", "owned_by": "strata"}, "UNAVAILABLE"),
    ({"id": "test-35b", "status": "loading"}, "UNAVAILABLE"),
    ({"id": "test-35b-old", "status": "loaded"}, "MISSING"),
])
def test_model_readiness_without_artifact_digest(model, expected):
    with patch("http.client.HTTPConnection") as factory:
        conn = factory.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"data": [model]}).encode()
        record = probe()
        assert record["state"] == expected
        assert record["checksum"] is None
        conn.request.assert_called_once_with("GET", "/v1/models")
        conn.close.assert_called_once()


def test_no_external_or_offline_discovery():
    with patch("http.client.HTTPConnection") as factory:
        assert probe(offline=True)["state"] == "UNAVAILABLE"
        assert probe("http://example.org/v1")["state"] == "UNAVAILABLE"
        factory.assert_not_called()


def test_failure_never_reports_ready():
    with patch("http.client.HTTPConnection") as factory:
        factory.return_value.request.side_effect = TimeoutError()
        assert probe()["state"] == "UNAVAILABLE"
