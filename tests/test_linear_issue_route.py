"""Latest-Hermes Linear issue preview route (``GET /api/linear/issue``).

Drives the real compat dispatcher and the ported preview module with mocked
upstream HTTP/connector calls: validation -> 400, unconnected -> 404, outage
-> 502, rate limit -> 429, cached payload for a workspace-matched issue, bare
personal-key Authorization header, bounded timeout, no secret in payloads or
errors, and per-profile secret scope.
"""
from __future__ import annotations

import email.message
import io
import json
import urllib.error

import pytest

from voicebridge import linear_issue_preview as LP
from voicebridge import qubit_compat as HC

SECRET = "lin_api_supersecretvalue"


def _issue(**over):
    issue = {
        "identifier": "HADESK-455",
        "title": "Show Linear previews in chat",
        "description": "## Goal\n\n<!-- hidden -->Show **live** state.",
        "url": "https://linear.app/nous/issue/HADESK-455/show-linear-previews",
        "priority": 2,
        "priorityLabel": "High",
        "updatedAt": "2026-12-05T08:00:44.000Z",
        "state": {"name": "In Progress", "type": "started", "color": "#f2c94c"},
        "assignee": {"name": "Ada Lovelace", "displayName": "ada"},
        "team": {"key": "HADESK", "name": "Desktop"},
        "project": {"name": "Polish"},
        "labels": {"nodes": [
            {"name": "Feature", "color": "#BB87FC"},
            {"name": "UI", "color": "red"},
            {"name": "Chat", "color": "#abc"},
            {"name": "Extra", "color": "#000000"},
        ]},
    }
    issue.update(over)
    return issue


def _data(org="nous", **over):
    data = {"issue": _issue(**over)}
    if org is not None:
        data["organization"] = {"urlKey": org}
    return data


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    LP.clear_cache()
    monkeypatch.delenv("LINEAR_API_KEY", raising=False)
    monkeypatch.setattr(LP, "_connector_ready", lambda: False)
    yield
    LP.clear_cache()


def _headers(**values):
    message = email.message.Message()
    for name, value in values.items():
        message[name.replace("_", "-")] = str(value)
    return message


class _Response:
    def __init__(self, headers, body):
        self.headers = headers
        self._body = body

    def read(self):
        return json.dumps(self._body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Urlopen:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []
        self.timeouts = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        status, headers, body = (
            self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])
        if status >= 400:
            raw = json.dumps(body).encode() if body is not None else b""
            raise urllib.error.HTTPError(
                request.full_url, status, "error", headers, io.BytesIO(raw))
        return _Response(headers, body)


def _with_key(monkeypatch, key=SECRET):
    monkeypatch.setattr(LP, "_api_key", lambda: key)


# ------------------------------------------------------------------ routes

def test_linear_route_registered_and_in_openapi():
    route, _ = HC.match("GET", "/api/linear/issue")
    assert route is not None, "route missing"
    assert route["disposition"] == "implemented", route
    assert route["handler"] == "h_linear_issue", route
    assert "h_linear_issue" in HC.HANDLERS
    code, doc = HC.dispatch(None, "GET", "/openapi.json", {}, {})
    assert code == 200 and "/api/linear/issue" in doc["paths"]


@pytest.mark.parametrize("params", [
    {}, {"workspace": "nous"}, {"identifier": "ABC-1"},
    {"workspace": "../x", "identifier": "ABC-1"},
    {"workspace": "nous", "identifier": "ABC-0"},
    {"workspace": "nous", "identifier": "ABC-١"},
])
def test_route_rejects_malformed_reference_with_400(monkeypatch, params):
    monkeypatch.setattr(LP, "_api_fetch",
                        lambda *a: pytest.fail("must not go upstream"))
    code, out = HC.dispatch(None, "GET", "/api/linear/issue", params, {})
    assert code == 400 and out["ok"] is False, (params, code, out)


def test_route_unconfigured_profile_is_404_not_route_missing(monkeypatch):
    monkeypatch.setattr(LP, "_api_key", lambda: None)
    monkeypatch.setattr(LP, "_connector_ready", lambda: False)
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "ABC-1"}, {})
    assert code == 404, (code, out)
    assert out["detail"] == LP.NOT_CONNECTED_DETAIL
    assert out["code"] == "LINEAR_NOT_CONNECTED"


def test_route_returns_normalized_payload(monkeypatch):
    _with_key(monkeypatch)
    upstream = _Urlopen((200, _headers(), {"data": _data()}))
    monkeypatch.setattr(LP.urllib.request, "urlopen", upstream)
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "hadesk-455"}, {})
    assert code == 200 and out["ok"] is True, (code, out)
    assert out["identifier"] == "HADESK-455"
    assert out["workspace"] == "nous"
    assert out["title"] == "Show Linear previews in chat"
    assert out["stateName"] == "In Progress"
    assert out["stateType"] == "started"
    assert out["stateColor"] == "#f2c94c"
    assert out["priority"] == 2 and out["priorityLabel"] == "High"
    assert out["assignee"] == "Ada Lovelace"
    assert out["teamKey"] == "HADESK" and out["teamName"] == "Desktop"
    assert out["projectName"] == "Polish"
    assert out["labels"] == [
        {"name": "Feature", "color": "#BB87FC"},
        {"name": "UI", "color": ""},
        {"name": "Chat", "color": "#abc"},
    ]
    assert out["bodyExcerpt"] == "Show live state."
    assert out["url"] == "https://linear.app/nous/issue/HADESK-455/show-linear-previews"
    assert out["updatedAt"] == "2026-12-05T08:00:44.000Z"
    assert SECRET not in json.dumps(out)


def test_direct_api_request_shape_timeout_and_bare_auth(monkeypatch):
    _with_key(monkeypatch)
    upstream = _Urlopen((200, _headers(), {"data": _data()}))
    monkeypatch.setattr(LP.urllib.request, "urlopen", upstream)
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "hadesk-455"}, {})
    assert code == 200, (code, out)
    (request,) = upstream.requests
    assert request.full_url == "https://api.linear.app/graphql"
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == SECRET
    assert upstream.timeouts == [LP.REQUEST_TIMEOUT_S]
    body = json.loads(request.data)
    assert body == {"query": LP._ISSUE_QUERY,
                    "variables": {"id": "HADESK-455"}}


def test_bearer_token_is_kept_as_is(monkeypatch):
    _with_key(monkeypatch, "Bearer oauth-token")
    upstream = _Urlopen((200, _headers(), {"data": _data()}))
    monkeypatch.setattr(LP.urllib.request, "urlopen", upstream)
    assert HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "HADESK-455"}, {})[0] == 200
    assert upstream.requests[0].get_header("Authorization") == "Bearer oauth-token"


def test_workspace_mismatch_never_leaks_other_org_issue(monkeypatch):
    _with_key(monkeypatch)
    monkeypatch.setattr(
        LP.urllib.request, "urlopen",
        _Urlopen((200, _headers(), {"data": _data(org="other-org")})))
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "HADESK-455"}, {})
    assert code == 404 and out["detail"] == LP.NOT_FOUND_DETAIL, (code, out)


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_key_without_connector_reports_not_connected(
        monkeypatch, status):
    _with_key(monkeypatch)
    monkeypatch.setattr(
        LP.urllib.request, "urlopen",
        _Urlopen((status, _headers(), None)))
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "ABC-1"}, {})
    assert code == 404 and out["detail"] == LP.NOT_CONNECTED_DETAIL, (code, out)


def test_rate_limit_maps_to_429_and_cools_down(monkeypatch):
    _with_key(monkeypatch)
    upstream = _Urlopen((429, _headers(Retry_After=600), None))
    monkeypatch.setattr(LP.urllib.request, "urlopen", upstream)
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "ABC-1"}, {})
    assert code == 429 and out["detail"] == LP.RATE_LIMITED_DETAIL, (code, out)
    code2, out2 = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "ABC-2"}, {})
    assert code2 == 429 and out2["detail"] == LP.RATE_LIMITED_DETAIL
    assert len(upstream.requests) == 1


def test_outage_and_network_failure_map_to_502(monkeypatch):
    _with_key(monkeypatch)
    monkeypatch.setattr(
        LP.urllib.request, "urlopen",
        _Urlopen((503, _headers(), None)))
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "ABC-1"}, {})
    assert code == 502 and out["detail"] == LP.UNAVAILABLE_DETAIL, (code, out)
    LP.clear_cache()
    monkeypatch.setattr(
        LP.urllib.request, "urlopen",
        lambda request, timeout=None: (_ for _ in ()).throw(
            urllib.error.URLError("unreachable")))
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "ABC-1"}, {})
    assert code == 502 and out["detail"] == LP.UNAVAILABLE_DETAIL, (code, out)


def test_rejected_key_falls_back_to_hosted_connector(monkeypatch):
    _with_key(monkeypatch)
    monkeypatch.setattr(
        LP.urllib.request, "urlopen",
        _Urlopen((401, _headers(), None)))
    calls = []

    def connector(identifier):
        calls.append(identifier)
        return [{"data": {"data": _data()}, "error": None}]

    monkeypatch.setattr(LP, "_connector_ready", lambda: True)
    monkeypatch.setattr(LP, "_connector_execute", connector)
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "HADESK-455"}, {})
    assert code == 200 and out["title"] == "Show Linear previews in chat", (code, out)
    assert calls == ["HADESK-455"]


def test_errors_and_logs_never_carry_the_key(monkeypatch, caplog):
    _with_key(monkeypatch)

    def explode(identifier, key):
        raise RuntimeError(f"weird failure with {key}")

    monkeypatch.setattr(LP, "_api_fetch", explode)
    caplog.set_level("DEBUG")
    code, out = HC.dispatch(
        None, "GET", "/api/linear/issue",
        {"workspace": "nous", "identifier": "ABC-1"}, {})
    assert code == 502 and out["detail"] == LP.UNAVAILABLE_DETAIL, (code, out)
    assert SECRET not in json.dumps(out)
    assert SECRET not in caplog.text.split("Traceback")[0]


def test_api_key_is_read_from_the_requesting_profile_scope(monkeypatch):
    from agent.secret_scope import reset_secret_scope, set_secret_scope

    calls = []

    def fake_fetch(identifier, key):
        calls.append(key)
        return _data()

    monkeypatch.setattr(LP, "_api_fetch", fake_fetch)
    token = set_secret_scope({"LINEAR_API_KEY": "profile-b-secret"},
                             profile_home="/profiles/b")
    try:
        payload = LP.get_issue_preview("nous", "ABC-1")
    finally:
        reset_secret_scope(token)
    assert payload["title"]
    assert calls == ["profile-b-secret"]
