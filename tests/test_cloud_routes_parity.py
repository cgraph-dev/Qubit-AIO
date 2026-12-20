"""Latest-Hermes Cloud parity: the six ``/api/cloud/*`` routes on the Qubit backend.

Hermetic: a real local HTTP server stands in for the Portal; the route handlers,
the Qubit auth store, the gateway-connections store and the machine-pass cache
are the production modules. No live service or external network is touched.
"""
from __future__ import annotations

import base64
import json
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import pytest

AGENTS = {"org": {"id": "o1", "slug": "a", "name": "A"}, "agents": [
    {"id": "ag1", "name": "work", "status": "RUNNING", "dashboardUrl": "https://work.example.test",
     "dashboardGatewayState": "active", "isSleeping": True, "health": "HEALTHY", "secretField": "never relayed"},
    {"id": "ag2", "name": "new", "status": "PROVISIONING"}]}
DETAIL = {"agent": {"id": "ag3", "name": "fresh", "status": "STARTING", "dashboardUrl": None,
                    "dashboardGatewayState": "unknown", "isSleeping": None, "health": "UNKNOWN",
                    "lastError": None, "statusChangedAt": "2026-12-05T00:00:00Z"}}


def _jwt(claims) -> str:
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return ".".join([b64({"alg": "none"}), b64({"exp": int(time.time()) + 3600, **claims}), "sig"])


class _Portal(ThreadingHTTPServer):
    answers: dict
    multi_team = False


@pytest.fixture
def portal():
    seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._answer("GET")

        def do_POST(self):
            self._answer("POST")

        def _answer(self, method):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            seen.append({"method": method, "path": self.path, "headers": dict(self.headers), "body": raw,
                         "form": {k: v[0] for k, v in parse_qs(raw).items()}})
            path = self.path.split("?")[0]
            server = self.server
            assert isinstance(server, _Portal)
            if (method, path) in server.answers:
                self._send(*server.answers[(method, path)])
            elif method == "POST" and path == "/api/oauth/token":
                self._send(200, {"access_token": "minted-agent-token", "expires_in": 300,
                                 "scope": "agent:connect"}, None)
            elif "org=" not in self.path and server.multi_team:
                self._send(409, {"error": "org_selection_required",
                                 "orgs": [{"id": "o1", "slug": "a", "name": "A"}, {"id": "o2", "name": "B"}]})
            else:
                self._send(200, AGENTS)

        def _send(self, status, body, headers=None):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            pass

    server = _Portal(("127.0.0.1", 0), Handler)
    server.answers = {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, seen, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def cloud(tmp_path, monkeypatch, portal):
    from voicebridge import config as C
    from voicebridge import qubit_compat as HC
    from voicebridge import qubit_runtime

    for name in ("QUBIT_HOSTING", "HERMES_HOSTING", "QUBIT_DASHBOARD_OAUTH_CLIENT_ID",
                 "HERMES_DASHBOARD_OAUTH_CLIENT_ID", "QUBIT_DASHBOARD_PUBLIC_URL",
                 "HERMES_DASHBOARD_PUBLIC_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    monkeypatch.setenv("HERMES_SHARED_AUTH_DIR", str(tmp_path / "shared"))
    monkeypatch.setenv("HERMES_PORTAL_BASE_URL", portal[2])
    C.canonical_runtime_home().mkdir(parents=True, exist_ok=True)
    voice = tmp_path / "voice.yaml"
    voice.write_text("logging:\n  jsonl: false\nwebui:\n  token: test-token\n")
    cfg = C.Config.load(voice)
    home = qubit_runtime.use_qubit_home(cfg)
    home.mkdir(parents=True, exist_ok=True)
    qubit_runtime.ensure_path()
    from qubit_cli.cloud_agents import state
    state.reset()
    from qubit_cli import auth as auth_mod
    with auth_mod._RESOLVE_TOKEN_CACHE_LOCK:
        auth_mod._RESOLVE_TOKEN_CACHE.clear()
    expires = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    token = _jwt({"sub": "user-1", "email": "me@example.test"})
    (home / "auth.json").write_text(json.dumps({"version": 1, "active_provider": "nous", "providers": {"nous": {
        "portal_base_url": portal[2], "client_id": "hermes-cli", "token_type": "Bearer",
        "access_token": token, "refresh_token": "rt", "expires_at": expires, "obtained_at": expires,
        "agent_key": token, "agent_key_expires_at": expires}}}))
    return {"cfg": cfg, "home": home, "token": token, "HC": HC, "portal": portal}


def _refresh(env, query="", body=None):
    return env["HC"].dispatch(env["cfg"], "POST", f"/api/cloud/machines/refresh{query}", {}, body or {})


def _listings(seen):
    return [s for s in seen if s["method"] == "GET" and s["path"].startswith("/api/agents")]


# --------------------------------------------------------------------- routes
def test_routes_are_in_the_canonical_compat_table_and_openapi(cloud):
    HC, cfg = cloud["HC"], cloud["cfg"]
    expected = [
        ("GET", "/api/cloud/machines"),
        ("POST", "/api/cloud/machines/refresh"),
        ("GET", "/api/cloud/agents"),
        ("POST", "/api/cloud/agents/ag1/start"),
        ("POST", "/api/cloud/agents/ag1/connect"),
        ("POST", "/api/cloud/agents/ag1/token"),
    ]
    for method, path in expected:
        route, _params = HC.match(method, path)
        assert route is not None and route["disposition"] == "implemented", (method, path)
    code, doc = HC.h_openapi(cfg, {}, {}, {})
    assert code == 200
    for method, path in expected:
        oas = "/api/cloud/agents/{agent_id}/" + path.rsplit("/", 1)[-1] if "agents/ag1" in path else path
        assert method.lower() in doc["paths"][oas], (method, oas)


# --------------------------------------------------------------- discovery/agents
def test_agents_use_the_installs_sign_in_and_redact_secret_fields(cloud):
    env = cloud
    code, out = env["HC"].dispatch(env["cfg"], "GET", "/api/cloud/agents", {}, {})
    assert code == 200, out
    assert out["org"]["slug"] == "a"
    assert out["account"] == {"userId": "user-1", "label": "me@example.test"}
    assert out["agents"] == [
        {"id": "ag1", "name": "work", "status": "RUNNING", "dashboardUrl": "https://work.example.test",
         "dashboardGatewayState": "active", "isSleeping": True, "health": "HEALTHY"},
        {"id": "ag2", "name": "new", "status": "PROVISIONING", "dashboardUrl": None,
         "dashboardGatewayState": "unknown", "isSleeping": None, "health": "UNKNOWN"}]
    last = env["portal"][1][-1]
    assert last["path"] == "/api/agents"
    assert last["headers"]["Authorization"] == f"Bearer {env['token']}"
    assert env["token"] not in json.dumps(out)


def test_multi_team_account_gets_picker_then_chosen_team(cloud):
    env, server = cloud, cloud["portal"][0]
    server.multi_team = True
    code, picker = env["HC"].dispatch(env["cfg"], "GET", "/api/cloud/agents", {}, {})
    assert code == 200 and picker == {"needsOrgSelection": True, "orgs": [
        {"id": "o1", "slug": "a", "name": "A", "isPersonal": False, "role": "MEMBER"},
        {"id": "o2", "slug": None, "name": "B", "isPersonal": False, "role": "MEMBER"}]}
    code, got = env["HC"].dispatch(env["cfg"], "GET", "/api/cloud/agents", {"org": "a"}, {})
    assert code == 200 and [a["id"] for a in got["agents"]] == ["ag1", "ag2"]
    assert env["portal"][1][-1]["path"] == "/api/agents?org=a"


# ------------------------------------------------------------------ signed out
def test_signed_out_install_is_a_typed_sign_in_refusal_not_500(cloud):
    env = cloud
    (env["home"] / "auth.json").unlink()
    from qubit_cli import auth as auth_mod
    with auth_mod._RESOLVE_TOKEN_CACHE_LOCK:
        auth_mod._RESOLVE_TOKEN_CACHE.clear()
    for method, path in (("GET", "/api/cloud/agents"), ("POST", "/api/cloud/agents/ag1/token"),
                         ("POST", "/api/cloud/agents/ag1/start"), ("POST", "/api/cloud/agents/ag1/connect")):
        code, out = env["HC"].dispatch(env["cfg"], method, path, {}, {})
        assert code == 409, (path, code, out)
        assert out == {"detail": {"code": "portal_signin_required",
                                  "message": "Sign in to Nous Portal first."}}, (path, out)
    # The snapshot is the honest empty account list; no portal request was made.
    code, snap = env["HC"].dispatch(env["cfg"], "GET", "/api/cloud/machines", {}, {})
    assert code == 200 and snap["accounts"] == []
    assert env["portal"][1] == []


# ------------------------------------------------------------ machines snapshot
def test_machines_snapshot_refresh_cache_and_sync_store(cloud, monkeypatch):
    env, (server, seen, _url) = cloud, cloud["portal"]
    from qubit_cli.cloud_agents import machines, passes, portal as cloud_portal, state
    from qubit_cli import gateway_connections as store
    from qubit_cli.cloud_agents.self_id import own_identity

    server.answers[("GET", "/api/agents")] = (200, {"org": {"id": "o1", "slug": "a", "name": "A"}, "agents": [
        {"id": "ag1", "name": "work", "status": "RUNNING", "dashboardUrl": "https://work.example.test",
         "dashboardGatewayState": "active", "isSleeping": True, "health": "HEALTHY"},
        {"id": "ag2", "name": "box", "status": "STOPPED", "dashboardUrl": "https://box.example.test",
         "dashboardGatewayState": "unknown", "isSleeping": False, "health": "UNKNOWN"}]}, None)

    # Upstream timing/cache constants are preserved.
    assert (machines.STALE_AFTER_S, machines.SNAPSHOT_WAIT_S, machines.RELIST_WAIT_S) == (60.0, 1.0, 20.0)
    assert (passes._EARLY_S, passes._DEFAULT_TTL_S, cloud_portal._TIMEOUT_S) == (60.0, 300.0, 15.0)

    code, snap = env["HC"].dispatch(env["cfg"], "GET", "/api/cloud/machines", {}, {})
    assert code == 200, snap
    assert snap["portalBaseUrl"] == env["portal"][2] and snap["self"] == {"machineId": None}
    [install] = snap["accounts"]
    assert install["account"]["id"] == "user-1:o1" and install["account"]["source"] == "install"
    assert install["state"] == "ready" and install["account"]["org"]["name"] == "A"
    by_id = {m["id"]: m for m in install["machines"]}
    assert by_id["ag1"]["isSleeping"] is True and by_id["ag1"]["asleep"] is True
    assert by_id["ag1"]["connectionId"]
    # A fresh cache re-reads no portal listing.
    lists = len(_listings(seen))
    code, again = env["HC"].dispatch(env["cfg"], "GET", "/api/cloud/machines", {}, {})
    assert code == 200 and len(_listings(seen)) == lists
    # Auto-saved Cloud rows landed in the shared connections store.
    rows = {r.get("cloudMachineId"): r for r in store.read_registry()["connections"]
            if r.get("cloudMachineId")}
    assert set(rows) == {"ag1", "ag2"} and rows["ag1"]["autoDiscovered"] is True

    # refresh re-lists explicitly and returns the snapshot.
    code, refreshed = _refresh(env, body={"accountId": "user-1:o1"})
    assert code == 200 and len(_listings(seen)) == lists + 1
    assert refreshed["accounts"][0]["state"] == "ready"

    # A failed listing records error state and leaves the last good machines/rows intact.
    server.answers[("GET", "/api/agents")] = (500, {}, None)
    code, failed = _refresh(env)
    assert code == 200 and failed["accounts"][0]["state"] == "error"
    assert {r.get("cloudMachineId") for r in store.read_registry()["connections"]
            if r.get("cloudMachineId")} == {"ag1", "ag2"}

    # A malformed refresh body is refused with a typed 422, never coerced.
    code, bad = _refresh(env, body={"accountId": ""})
    assert code == 422 and bad["detail"]["code"] == "invalid_request"
    code, bad = _refresh(env, body={"extra": "x"})
    assert code == 422 and bad["detail"]["code"] == "invalid_request"

    # Invalidated listing age triggers a background re-list on snapshot; the failed
    # background answer keeps the last good machines and records the error.
    server.answers[("GET", "/api/agents")] = (200, {"org": {"id": "o1", "slug": "a", "name": "A"},
                                                     "agents": [{"id": "ag1", "name": "work",
                                                                 "status": "RUNNING",
                                                                 "dashboardUrl": "https://work.example.test"}]}, None)
    state.store.set_listing("user-1:o1", __import__("dataclasses").replace(
        machines.listing("user-1:o1"), listed_at=time.time() - machines.STALE_AFTER_S - 1))
    code, stale = env["HC"].dispatch(env["cfg"], "GET", "/api/cloud/machines", {}, {})
    assert code == 200 and stale["accounts"][0]["state"] == "ready"
    assert [m["id"] for m in stale["accounts"][0]["machines"]] == ["ag1"]
    assert any(r.get("cloudMachineId") == "ag1" for r in store.read_registry()["connections"])


# ------------------------------------------------------------- start/connect
def test_start_connect_and_portal_refusals(cloud):
    env, (server, seen, _url) = cloud, cloud["portal"]
    server.answers[("POST", "/api/agents/ag3/start")] = (202, DETAIL, None)
    code, out = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag3/start", {}, {})
    assert (code, out) == (202, {"agent": DETAIL["agent"]})

    server.answers[("POST", "/api/agents/ag2/start")] = (
        402, {"error": "insufficient_balance", "error_description": "Top up first.", "minBalanceUsd": 5}, None)
    code, out = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag2/start", {}, {})
    assert code == 402
    assert out == {"detail": {"code": "insufficient_balance", "message": "Top up first.", "minBalanceUsd": 5}}
    assert env["token"] not in json.dumps(out)

    server.answers[("POST", "/api/agents/ag1/start")] = (403, {"error": "insufficient_scope"}, None)
    code, out = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag1/start", {}, {})
    assert code == 403 and out["detail"]["code"] == "insufficient_scope"

    # Connect returns the refreshed snapshot for a listed, connectable machine.
    server.answers.pop(("POST", "/api/agents/ag3/start"), None)
    code, snap = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag1/connect", {}, {})
    assert code == 200 and snap["accounts"][0]["state"] == "ready"
    # An unknown machine is a typed 404 from the live listing, never a fabricated 200.
    code, missing = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag9/connect", {}, {})
    assert code == 404 and missing["detail"]["code"] == "agent_not_found"

    # Malformed ids are refused before any portal URL is built.
    before = len(seen)
    for path in ("/api/cloud/agents/a.b/token", "/api/cloud/agents/ag%201/start",
                 "/api/cloud/agents/%2E%2E/start", f"/api/cloud/agents/{'x' * 129}/token"):
        code, out = env["HC"].dispatch(env["cfg"], "POST", path, {}, {})
        assert code == 400 and out["detail"]["code"] == "invalid_agent_id", (path, code, out)
    assert len(seen) == before


# --------------------------------------------------------------- machine pass
def test_token_exchange_cache_rejection_and_no_secret_logs(cloud, caplog):
    env, (server, seen, _url) = cloud, cloud["portal"]
    # The pass route requires a listing naming the machine.
    code, _snap = _refresh(env)
    assert code == 200
    server.answers[("POST", "/api/oauth/token")] = (200, {
        "access_token": "minted-agent-token", "expires_in": 300, "scope": "agent:connect",
        "issued_token_type": "urn:ietf:params:oauth:token-type:access_token"}, None)

    with caplog.at_level(logging.DEBUG):
        code, body = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag1/token", {}, {})
    assert code == 200, body
    assert body == {"access_token": "minted-agent-token", "expires_in": 300,
                    "scope": "agent:connect", "token_type": "Bearer"}
    sent = [s for s in seen if s["path"] == "/api/oauth/token"][-1]
    assert sent["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    assert sent["form"] == {
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "client_id": "hermes-cli",
        "subject_token": env["token"], "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "audience": "agent:ag1"}
    assert env["token"] not in caplog.text and "minted-agent-token" not in caplog.text

    # Repeat calls reuse one cached pass; a rejected pass is rotated exactly once.
    exchange_count = len([s for s in seen if s["path"] == "/api/oauth/token"])
    for _ in range(4):
        code, again = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag1/token", {}, {})
        assert code == 200 and again["access_token"] == "minted-agent-token"
    assert len([s for s in seen if s["path"] == "/api/oauth/token"]) == exchange_count

    server.answers[("POST", "/api/oauth/token")] = (200, {
        "access_token": "rotated-agent-token", "expires_in": 300, "scope": "agent:connect"}, None)
    code, rotated = env["HC"].dispatch(
        env["cfg"], "POST", "/api/cloud/agents/ag1/token", {}, {"rejectedToken": "minted-agent-token"})
    assert code == 200 and rotated["access_token"] == "rotated-agent-token"
    code, plain = env["HC"].dispatch(env["cfg"], "POST", "/api/cloud/agents/ag1/token", {}, {})
    assert code == 200 and plain["access_token"] == "rotated-agent-token"

    # Portal refusal keeps its status/code; no portal token is echoed.
    server.answers[("POST", "/api/oauth/token")] = (400, {"error": "unauthorized_client"}, None)
    code, refused = env["HC"].dispatch(
        env["cfg"], "POST", "/api/cloud/agents/ag1/token", {}, {"rejectedToken": "rotated-agent-token"})
    assert code == 409 and refused["detail"]["code"] == "exchange_unsupported"
    assert env["token"] not in json.dumps(refused)
    assert "rotated-agent-token" not in json.dumps(refused)

    # The token route is the one response the redaction bypass must allow.
    assert env["HC"].cloud_token_response_ok("POST", "/api/cloud/agents/ag1/token", 200) is True
    assert env["HC"].cloud_token_response_ok("GET", "/api/cloud/agents/ag1/token", 200) is False
    assert env["HC"].cloud_token_response_ok("POST", "/api/cloud/agents/ag1/start", 200) is False


def test_fastapi_cloud_router_uses_the_same_backend(cloud):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from qubit_cli.cloud_agents import state
    from qubit_cli.web_routers import cloud as cloud_router

    state.reset()
    app = FastAPI()
    app.include_router(cloud_router.router)
    http = TestClient(app)
    response = http.get("/api/cloud/agents")
    assert response.status_code == 200 and response.json()["account"]["userId"] == "user-1"
    response = http.get("/api/cloud/machines")
    assert response.status_code == 200 and response.json()["accounts"][0]["account"]["id"] == "user-1:o1"
    response = http.post("/api/cloud/agents/ag1/token", json={})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["access_token"] == "minted-agent-token"
    response = http.post("/api/cloud/agents/a.b/token", json={})
    assert response.status_code == 400 and response.json()["detail"]["code"] == "invalid_agent_id"


def test_live_listener_serves_cloud_routes_and_returns_machine_pass_intact(cloud):
    """The real dashboard listener: read authority, auth gate, and the one
    intentional unredacted machine-pass body (still no-store)."""
    import time as _time
    import urllib.error
    import urllib.request
    from voicebridge.webui import WebUI

    env = cloud
    server = env["portal"][0]
    server.answers[("POST", "/api/oauth/token")] = (
        200, {"access_token": "live-machine-pass-token", "expires_in": 300, "scope": "agent:connect"}, None)
    state = env["home"].parent / "ui-state"
    state.mkdir(exist_ok=True)
    cfg = env["cfg"]

    class _FakeOrch:
        _route = "local"
        _web_active = 0
        task = type("T", (), {"active": False})()

        def __init__(self):
            self.cfg = cfg
            self._t0 = _time.time()

    ui = WebUI(_FakeOrch(), host="127.0.0.1", port=0, state_dir=state)
    ui.start()
    port = ui._server.server_address[1]

    def call(method, path, body=None, token="test-token"):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, data=data)
        if token:
            req.add_header("X-Qubit-Session-Token", token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.headers.get("Cache-Control", ""), r.read()
        except urllib.error.HTTPError as e:
            try:
                return e.code, e.headers.get("Cache-Control", ""), e.read()
            finally:
                e.close()

    try:
        # No dashboard session token -> 401 (never an unauthenticated cloud call).
        code, _cc, _raw = call("GET", "/agent/api/cloud/machines", token="")
        assert code == 401
        # SPA read path and classic read path both serve the snapshot.
        code, _cc, raw = call("GET", "/agent/api/cloud/agents")
        assert code == 200 and json.loads(raw)["account"]["userId"] == "user-1"
        code, _cc, raw = call("GET", "/api/cloud/machines")
        assert code == 200 and json.loads(raw)["accounts"][0]["state"] == "ready"
        # Refresh through the compat POST route.
        code, _cc, raw = call("POST", "/api/cloud/machines/refresh", {})
        assert code == 200 and json.loads(raw)["accounts"][0]["state"] == "ready"
        # Token route returns the machine pass intact with no-store.
        code, cc, raw = call("POST", "/agent/api/cloud/agents/ag1/token", {})
        assert code == 200, raw
        assert cc == "no-store"
        assert json.loads(raw)["access_token"] == "live-machine-pass-token"
    finally:
        ui.stop()


def test_cloud_scope_helpers_and_hosting_detection(cloud, monkeypatch):
    from qubit_cli import auth_nous, hosting
    assert auth_nous.nous_install_scope() == "inference:invoke cloud_agents:manage"
    assert auth_nous.nous_refresh_scope("inference:invoke") == "inference:invoke cloud_agents:manage"
    assert auth_nous.nous_refresh_scope("inference:invoke cloud_agents:manage") is None
    monkeypatch.setenv("HERMES_HOSTING", "nous_cloud")
    assert hosting.hosted_by_nous_cloud() is True
    assert auth_nous.nous_install_scope() == "inference:invoke"
    assert auth_nous.nous_refresh_scope("inference:invoke") is None
    monkeypatch.setenv("HERMES_DASHBOARD_OAUTH_CLIENT_ID", "agent:selfhost-1")
    monkeypatch.delenv("HERMES_HOSTING", raising=False)
    assert hosting.own_cloud_machine_id() == "selfhost-1"
    assert auth_nous.nous_install_scope() == "inference:invoke cloud_agents:manage"
