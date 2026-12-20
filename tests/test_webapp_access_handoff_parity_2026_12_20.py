"""Latest-upstream Webapp/Web Access parity: runtime status/control, one-use
handoff tickets, launch/window pages, experiments refusal and host-terminal gate.

Hermetic: temp XDG/QUBIT_HOME tree, in-process HTTP server, no network/live service.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

pytestmark = pytest.mark.unit

TOKEN = "test-token"


def _cfg(tmp_path, monkeypatch, *, token=TOKEN, state_sub="state"):
    from voicebridge import config as C

    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        (tmp_path / var.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("QUBIT_HOME", str(home / ".qubit"))
    state = tmp_path / state_sub
    state.mkdir(parents=True, exist_ok=True)
    p = tmp_path / "voice.yaml"
    p.write_text(
        "logging:\n"
        "  jsonl: true\n"
        f"  jsonl_path: '{state.as_posix()}'\n"
        "webui:\n"
        f"  token: {token}\n"
    )
    return C.Config.load(p), state


@pytest.fixture(autouse=True)
def _reset_webapp_tickets():
    from voicebridge import webapp_compat as WC

    WC.reset_for_tests()
    yield
    WC.reset_for_tests()


def _http(port, method, path, body=None, token=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method, data=data)
    if token:
        req.add_header("X-Qubit-Session-Token", token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    for key, value in (headers or []):
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
            if "json" in ctype:
                return r.status, json.loads(raw), r.headers
            return r.status, raw.decode("utf-8", "replace"), r.headers
    except urllib.error.HTTPError as e:
        raw = e.read()
        code = e.code
        headers_out = e.headers
        e.close()
        try:
            return code, json.loads(raw), headers_out
        except ValueError:
            return code, raw.decode("utf-8", "replace"), headers_out


def _start_server(tmp_path, monkeypatch):
    from voicebridge.webui import WebUI

    cfg, state = _cfg(tmp_path, monkeypatch)

    class _FakeOrch:
        _route = "local"
        _web_active = 0
        task = type("T", (), {"active": False})()

        def __init__(self):
            self.cfg = cfg
            self._t0 = time.time()

    ui = WebUI(_FakeOrch(), host="127.0.0.1", port=0, state_dir=state)
    ui.start()
    return ui, ui._server.server_address[1]


# ------------------------------------------------------------------ routes
def test_routes_openapi_and_ws_gate_are_canonical():
    from voicebridge import qubit_compat as QC
    from voicebridge import webui

    expected = {
        ("GET", "/api/webapp-access/status"): "h_webapp_access_status",
        ("POST", "/api/webapp-access/start"): "h_webapp_access_start",
        ("POST", "/api/webapp-access/stop"): "h_webapp_access_stop",
        ("POST", "/api/webapp-access/restart"): "h_webapp_access_restart",
        ("POST", "/api/webapp/window-ticket"): "h_webapp_window_ticket",
        ("POST", "/api/webapp/socket-ticket"): "h_webapp_socket_ticket",
        ("POST", "/api/webapp/experiments/evaluate"): "h_webapp_experiments_evaluate",
        ("GET", "/webapp/launch"): "h_webapp_launch_page",
        ("GET", "/webapp/window"): "h_webapp_window_page",
        ("POST", "/webapp/window-session"): "h_webapp_window_session",
    }
    for (method, path), handler in expected.items():
        route, _ = QC.match(method, path)
        assert route is not None, (method, path)
        assert route["handler"] == handler
        assert route["disposition"] == "implemented"

    gate, _ = QC.match("GET", "/api/host-terminal")
    assert gate is not None and gate["disposition"] == "gated"
    assert gate["gate"]["code"] == "PTY_NO_SHELL"
    assert webui.QUBIT_WS_GATE_CODES.get("/api/host-terminal") == "PTY_NO_SHELL"
    assert webui.qubit_ws_gate_code("/agent/api/host-terminal") == "PTY_NO_SHELL"

    for path in ("/api/webapp-access", "/api/webapp"):
        assert path in webui.QUBIT_READ_AUTHORITY

    _code, oas = QC.dispatch(None, "GET", "/openapi.json")
    paths = oas["paths"]
    for method, path in (
        ("get", "/api/webapp-access/status"),
        ("post", "/api/webapp-access/start"),
        ("post", "/api/webapp-access/stop"),
        ("post", "/api/webapp-access/restart"),
        ("post", "/api/webapp/window-ticket"),
        ("post", "/api/webapp/socket-ticket"),
        ("post", "/api/webapp/experiments/evaluate"),
        ("get", "/webapp/launch"),
        ("get", "/webapp/window"),
        ("post", "/webapp/window-session"),
    ):
        assert method in paths.get(path, {}) or any(
            candidate.lower() == path.lower()
            for candidate in paths if "{" in candidate), path
    assert "get" in paths.get("/api/host-terminal", {})
    assert paths["/api/host-terminal"]["get"]["deprecated"] is True


# --------------------------------------------------------------- status/state
def test_status_reports_real_runtime_config_and_no_secret(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    from voicebridge import webapp_compat as WC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(QC, "_nous_signed_in", lambda: False)
    monkeypatch.setattr(QC, "_lan_address", lambda: None)

    code, out = QC.dispatch(cfg, "GET", "/api/webapp-access/status")
    assert code == 200
    assert out["ok"] is True and out["state"] == "OK"
    assert out["implemented"] is True
    assert out["available"] is True
    assert out["enabled"] is False and out["mode"] is None
    assert out["gateway"]["state"] == "stopped"
    assert out["local"]["loopback_only"] is True
    assert out.get("code") != "WEBAPP_ACCESS_NOT_IMPLEMENTED"
    assert TOKEN not in json.dumps(out)

    home = WC.home_for_cfg(cfg)
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text("webapp:\n  enabled: true\n  host: invalid\n",
                                      encoding="utf-8")
    code, out = QC.dispatch(cfg, "GET", "/api/webapp-access/status")
    assert code == 200
    assert out["available"] is False
    assert out["state"] == "UNAVAILABLE"
    assert out["code"] == "WEBAPP_CONFIG_INVALID"
    assert "webapp.host" in out["reason"]


def test_start_stop_restart_state_transitions_confirm_estop_and_remote_refusal(
        tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    from voicebridge import webapp_compat as WC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(QC, "_nous_signed_in", lambda: False)
    monkeypatch.setattr(QC, "_lan_address", lambda: None)

    code, staged = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {}, {"mode": "local"})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED"
    assert QC.dispatch(cfg, "GET", "/api/webapp-access/status")[1]["enabled"] is False

    code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {},
                            {"mode": "local", "confirmation_id": staged["confirmation_id"]})
    assert code == 200 and out["ok"] is True, out
    assert out["enabled"] is True and out["mode"] == "local"
    assert out["action"] == "started"
    home = WC.home_for_cfg(cfg)
    doc = (home / "config.yaml").read_text(encoding="utf-8")
    assert "webapp:" in doc and "enabled: true" in doc

    code, out = QC.dispatch(cfg, "GET", "/api/webapp-access/status")
    assert code == 200 and out["enabled"] is True and out["mode"] == "local"

    code, staged = QC.dispatch(cfg, "POST", "/api/webapp-access/stop", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED"
    code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/stop", {},
                            {"confirmation_id": staged["confirmation_id"]})
    assert code == 200 and out["ok"] is True
    assert out["enabled"] is False and out["mode"] is None
    assert out["action"] == "stopped"

    code, staged = QC.dispatch(cfg, "POST", "/api/webapp-access/restart", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED"
    code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/restart", {},
                            {"confirmation_id": staged["confirmation_id"]})
    assert code == 200 and out["ok"] is True
    assert out["action"] == "restarted"
    assert out["restart_started"] is False
    assert out["restart"]["applied"] is False
    assert out["enabled"] is False

    monkeypatch.setattr(QC, "_estop", lambda _cfg: True)
    code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {},
                            {"mode": "local", "confirm": True})
    assert code == 403 and out["code"] == "EMERGENCY_STOP"
    monkeypatch.setattr(QC, "_estop", lambda _cfg: False)

    remote = {"client_host": "192.168.1.50", "peer_is_loopback": False,
              "host_header": "192.168.1.50:8890"}
    for path, body in (("/api/webapp-access/start", {"mode": "local", "confirm": True}),
                       ("/api/webapp-access/stop", {"confirm": True}),
                       ("/api/webapp-access/restart", {"confirm": True}),
                       ("/api/webapp/window-ticket", {})):
        code, out = QC.dispatch(cfg, "POST", path, {}, body, context=remote)
        assert code == 403 and out["code"] == "WEBAPP_OWNER_LOCAL_ONLY", (path, out)


def test_start_modes_require_account_lan_and_valid_public_url(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(QC, "_nous_signed_in", lambda: False)
    monkeypatch.setattr(QC, "_lan_address", lambda: "192.168.1.20")

    for mode in ("lan", "public"):
        body = {"mode": mode, "public_url": "https://app.example.test", "confirm": True}
        code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {}, body)
        assert code == 400 and out["code"] == "WEBAPP_SIGN_IN_REQUIRED"

    monkeypatch.setattr(QC, "_nous_signed_in", lambda: True)
    monkeypatch.setattr(QC, "_lan_address", lambda: None)
    code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {},
                            {"mode": "lan", "confirm": True})
    assert code == 400 and out["code"] == "WEBAPP_LAN_UNAVAILABLE"

    for bad in ("http://app.example.test", "https://127.0.0.1", "not a url"):
        code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {},
                                {"mode": "public", "public_url": bad, "confirm": True})
        assert code == 400 and out["code"] == "WEBAPP_PUBLIC_URL_INVALID", (bad, out)

    code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {},
                            {"mode": "public", "public_url": "https://app.example.test",
                             "confirm": True})
    assert code == 200 and out["mode"] == "public"
    assert out["public_url"] == "https://app.example.test"
    assert out["enabled"] is True


def test_unknown_mode_and_profile_refusal(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    code, out = QC.dispatch(cfg, "POST", "/api/webapp-access/start", {},
                            {"mode": "bogus", "confirm": True})
    assert code == 400 and out["code"] == "WEBAPP_ACCESS_MODE_INVALID"

    code, out = QC.dispatch(cfg, "GET", "/api/webapp-access/status",
                            {"profile": "../escape"}, {})
    assert code in (400, 404), out


# ------------------------------------------------------------------ tickets
def test_window_ticket_single_use_expiry_and_rotation(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    from voicebridge import webapp_compat as WC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(QC, "_nous_signed_in", lambda: False)
    monkeypatch.setattr(QC, "_lan_address", lambda: None)
    home = WC.home_for_cfg(cfg)

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/window-ticket", {}, {})
    assert code == 200 and set(out) == {"ticket"}
    ticket = out["ticket"]
    assert ticket != TOKEN and len(ticket) == 43
    assert TOKEN not in repr(WC._window_tickets)

    assert WC.redeem_window_ticket(home, TOKEN, ticket) == TOKEN
    assert WC.redeem_window_ticket(home, TOKEN, ticket) is None

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/window-ticket", {}, {})
    ticket = out["ticket"]
    now = time.monotonic()
    monkeypatch.setattr(WC, "time", SimpleNamespace(
        monotonic=lambda: now + WC.WINDOW_TICKET_TTL_SECONDS + 1))
    assert WC.redeem_window_ticket(home, TOKEN, ticket) is None
    monkeypatch.setattr(WC, "time", time)

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/window-ticket", {}, {})
    ticket = out["ticket"]
    cfg.data["webui"]["token"] = "rotated-token"
    assert WC.redeem_window_ticket(home, "rotated-token", ticket) is None

    launch = WC.mint_launch_ticket(home, "rotated-token")
    fake = SimpleNamespace(client_host="127.0.0.1", peer_is_loopback=True,
                           host_header="127.0.0.1:8890", scheme="http",
                           origin_values=["http://127.0.0.1:8890"],
                           headers={"X-Qubit-Window-Ticket": launch})
    code, out = QC.dispatch(cfg, "POST", "/webapp/window-session", {},
                            {"ticket": launch}, context=fake)
    assert code == 200 and out == {"token": "rotated-token"}


def test_window_ticket_requires_configured_token(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg, _state = _cfg(tmp_path, monkeypatch, token="")
    code, out = QC.dispatch(cfg, "POST", "/api/webapp/window-ticket", {}, {})
    assert code == 403 and out["code"] == "WEBAPP_TOKEN_NOT_CONFIGURED"
    assert "ticket" not in out


def test_window_session_origin_host_and_single_use_validation(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    from voicebridge import webapp_compat as WC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    home = WC.home_for_cfg(cfg)
    ticket = WC.mint_window_ticket(home, TOKEN)

    def ctx(**over):
        base = {"client_host": "127.0.0.1", "peer_is_loopback": True,
                "host_header": "127.0.0.1:8890", "scheme": "http",
                "origin_values": ["http://127.0.0.1:8890"],
                "headers": {"X-Qubit-Window-Ticket": ticket}}
        base.update(over)
        return base

    cases = [
        (ctx(origin_values=[]), 403),
        (ctx(origin_values=["null"]), 403),
        (ctx(origin_values=["http://127.0.0.1:9999"]), 403),
        (ctx(origin_values=["https://127.0.0.1:8890"]), 403),
        (ctx(origin_values=["http://evil.example"]), 403),
        (ctx(origin_values=["http://127.0.0.1:8890", "http://127.0.0.1:8890"]), 403),
        (ctx(host_header="evil.example:8890", origin_values=["http://evil.example:8890"]), 400),
        (ctx(client_host="10.0.0.8", peer_is_loopback=False), 403),
    ]
    for case, expected in cases:
        code, out = QC.dispatch(cfg, "POST", "/webapp/window-session", {},
                                {"ticket": ticket}, context=case)
        assert code == expected, (case, out)
        assert TOKEN not in json.dumps(out)
    code, out = QC.dispatch(cfg, "POST", "/webapp/window-session", {},
                            {"ticket": ticket}, context=ctx())
    assert code == 200 and out == {"token": TOKEN}
    code, out = QC.dispatch(cfg, "POST", "/webapp/window-session", {},
                            {"ticket": ticket}, context=ctx())
    assert code == 403 and out["code"] == "WEBAPP_WINDOW_EXPIRED"
    assert TOKEN not in json.dumps(out)


def test_socket_ticket_single_batch_scope_single_use_expiry_and_rotation(
        tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    from voicebridge import webapp_compat as WC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    home = WC.home_for_cfg(cfg)

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket",
                            {"socket": "gateway"}, {})
    assert code == 200 and set(out) == {"ticket", "ttl_seconds"}
    assert out["ttl_seconds"] == WC.SOCKET_TICKET_TTL_SECONDS
    ticket = out["ticket"]
    assert WC.consume_socket_ticket(home, TOKEN, "gateway", ticket) == {
        "socket": "gateway", "profile_home": None}
    assert WC.consume_socket_ticket(home, TOKEN, "gateway", ticket) is None

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket",
                            {"socket": "gateway"}, {})
    ticket = out["ticket"]
    assert WC.consume_socket_ticket(home, TOKEN, "host-terminal", ticket) is None

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket",
                            {"socket": "gateway"}, {})
    ticket = out["ticket"]
    now = time.monotonic()
    monkeypatch.setattr(WC, "time", SimpleNamespace(
        monotonic=lambda: now + WC.SOCKET_TICKET_TTL_SECONDS + 1))
    assert WC.consume_socket_ticket(home, TOKEN, "gateway", ticket) is None
    monkeypatch.setattr(WC, "time", time)

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket",
                            {"socket": "gateway"}, {"sockets": ["gateway", "gateway"]})
    assert code == 200, out
    assert set(out) == {"tickets", "ttl_seconds"}
    assert [entry["socket"] for entry in out["tickets"]] == ["gateway", "gateway"]
    assert len({entry["ticket"] for entry in out["tickets"]}) == 2
    first = out["tickets"][0]["ticket"]
    assert WC.consume_socket_ticket(home, TOKEN, "gateway", first)
    assert WC.consume_socket_ticket(home, TOKEN, "gateway", first) is None

    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket", {},
                            {"socket": "speak-stream", "count": 2})
    assert code == 200 and len(out["tickets"]) == 2
    for entry in out["tickets"]:
        assert entry["socket"] == "speak-stream"

    for bad in ("", "display", "events", "speak"):
        code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket",
                                {"socket": bad}, {})
        assert code == 400 and out["code"] == "WEBAPP_SOCKET_INVALID", bad
    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket", {},
                            {"sockets": ["gateway", "bogus"]})
    assert code == 400 and out["code"] == "WEBAPP_SOCKET_INVALID"
    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket",
                            {"socket": "gateway", "plugin": "p"}, {"count": 2})
    assert code == 400 and out["code"] == "WEBAPP_SOCKET_SCOPE_INVALID"
    code, out = QC.dispatch(cfg, "POST", "/api/webapp/socket-ticket",
                            {"socket": "gateway", "profile": "missing-profile"}, {})
    assert code in (400, 404), out


# ---------------------------------------------------------------- experiments
def test_experiments_evaluate_is_typed_honest_refusal(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    for body in ({}, {"experiments": []}, {"experiments": ["Bad!"]},
                 {"experiments": ["a"] * 6},
                 {"experiments": ["offer"], "surface": "desktop"},
                 {"experiments": ["offer"], "userId": "other"}):
        code, out = QC.dispatch(cfg, "POST", "/api/webapp/experiments/evaluate", {}, body)
        assert code == 400 and out["code"] == "WEBAPP_EXPERIMENTS_INVALID", body
    code, out = QC.dispatch(cfg, "POST", "/api/webapp/experiments/evaluate", {},
                            {"experiments": ["offer", "webapp-smoke-v1"]})
    assert code == 403 and out["code"] == "WEBAPP_EXPERIMENTS_UNAVAILABLE"
    assert out["ok"] is False and "variants" not in out


def test_page_handlers_embed_no_session_token():
    from voicebridge import qubit_compat as QC

    for path, marker in (("/webapp/launch", "This launch link"),
                         ("/webapp/window", "BroadcastChannel")):
        code, out = QC.dispatch(None, "GET", path)
        assert code == 200 and out["content_type"].startswith("text/html")
        assert marker in out["html"]
        assert "sessionStorage.setItem" in out["html"]
        assert TOKEN not in out["html"]


# ----------------------------------------------------------------- HTTP flow
def test_http_pages_window_handoff_and_auth(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    ui, port = _start_server(tmp_path, monkeypatch)
    monkeypatch.setattr(QC, "_nous_signed_in", lambda: False)
    monkeypatch.setattr(QC, "_lan_address", lambda: None)
    base = f"http://127.0.0.1:{port}"
    try:
        for page in ("/webapp/launch", "/webapp/window"):
            status, text, headers = _http(port, "GET", page)
            assert status == 200
            assert TOKEN not in text and TOKEN not in str(headers)
            assert "sessionStorage.setItem" in text
            assert headers.get("Cache-Control") == "no-store"
            assert headers.get("Referrer-Policy") == "no-referrer"

        status, out, _ = _http(port, "GET", "/webapp/window-session")
        assert status == 405 and TOKEN not in json.dumps(out)

        status, _out, _ = _http(port, "POST", "/api/webapp/window-ticket", {}, token=None)
        assert status == 401
        status, out, headers = _http(port, "POST", "/api/webapp/window-ticket", {},
                                     token=TOKEN)
        assert status == 200 and set(out) == {"ticket"}
        assert headers.get("Cache-Control") == "no-store"
        ticket = out["ticket"]

        status, out, _ = _http(
            port, "POST", "/webapp/window-session", None,
            headers=[("Origin", "http://evil.example"), ("X-Qubit-Window-Ticket", ticket)])
        assert status == 403 and TOKEN not in json.dumps(out)
        status, out, headers = _http(
            port, "POST", "/webapp/window-session", None,
            headers=[("Origin", base), ("X-Hermes-Window-Ticket", ticket)])
        assert status == 200 and out == {"token": TOKEN}, out
        assert headers.get("Cache-Control") == "no-store"
        status, out, _ = _http(
            port, "POST", "/webapp/window-session", None,
            headers=[("Origin", base), ("X-Hermes-Window-Ticket", ticket)])
        assert status == 403 and TOKEN not in json.dumps(out)

        status, _out, _ = _http(port, "POST", "/api/webapp/socket-ticket?socket=gateway", {})
        assert status == 401
        status, out, headers = _http(port, "POST", "/api/webapp/socket-ticket?socket=gateway",
                                     {}, token=TOKEN)
        assert status == 200 and set(out) == {"ticket", "ttl_seconds"}
        assert headers.get("Cache-Control") == "no-store"
        assert out["ticket"] != TOKEN

        status, out, _ = _http(port, "POST", "/api/webapp/experiments/evaluate",
                               {"experiments": ["offer"]}, token=TOKEN)
        assert status == 403 and out["code"] == "WEBAPP_EXPERIMENTS_UNAVAILABLE"
        status, out, _ = _http(port, "POST", "/api/webapp/experiments/evaluate",
                               {"experiments": ["offer"], "pad": "x" * 2100}, token=TOKEN)
        assert status == 413 and out["code"] == "WEBAPP_EXPERIMENTS_TOO_LARGE"
        status, _out, _ = _http(port, "POST", "/api/webapp/experiments/evaluate",
                                {"experiments": ["offer"]})
        assert status == 401
    finally:
        ui.stop()


def test_http_access_transitions_confirm_flow_and_host_terminal_refusal(
        tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    ui, port = _start_server(tmp_path, monkeypatch)
    monkeypatch.setattr(QC, "_nous_signed_in", lambda: False)
    monkeypatch.setattr(QC, "_lan_address", lambda: None)
    try:
        for path in ("/api/webapp-access/status", "/agent/api/webapp-access/status"):
            status, _out, _ = _http(port, "GET", path)
            assert status == 401
        for method, path in (("POST", "/api/webapp-access/start"),
                             ("POST", "/api/webapp-access/stop"),
                             ("POST", "/api/webapp-access/restart")):
            status, _out, _ = _http(port, method, path, {})
            assert status == 401, path

        status, out, _ = _http(port, "GET", "/api/webapp-access/status", token=TOKEN)
        assert status == 200 and out["implemented"] is True and out["enabled"] is False

        status, staged, _ = _http(port, "POST", "/api/webapp-access/start",
                                  {"mode": "local"}, token=TOKEN)
        assert status == 409 and staged["code"] == "CONFIRM_REQUIRED"
        status, out, _ = _http(port, "POST", "/api/webapp-access/start",
                               {"mode": "local", "confirm": True}, token=TOKEN)
        assert status == 200 and out["enabled"] is True and out["mode"] == "local"

        status, out, _ = _http(port, "POST", "/agent/api/webapp-access/stop",
                               {"confirm": True}, token=TOKEN)
        assert status == 200 and out["enabled"] is False

        status, staged, _ = _http(port, "POST", "/api/webapp-access/restart",
                                  {}, token=TOKEN)
        assert status == 409
        status, out, _ = _http(port, "POST", "/api/webapp-access/restart",
                               {"confirmation_id": staged["confirmation_id"]}, token=TOKEN)
        assert status == 200 and out["action"] == "restarted"

        status, out, _ = _http(port, "GET", "/api/host-terminal", token=TOKEN)
        assert status == 403 and out["code"] == "PTY_NO_SHELL"
        status, _out, _ = _http(port, "GET", "/api/host-terminal")
        assert status == 401
    finally:
        ui.stop()


# ----------------------------------------------------------- fake requests
def test_dispatch_fake_request_context_and_direct_window_session_without_context(
        tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    from voicebridge import webapp_compat as WC

    cfg, _state = _cfg(tmp_path, monkeypatch)
    home = WC.home_for_cfg(cfg)
    ticket = WC.mint_window_ticket(home, TOKEN)
    request = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.4"),
        headers={"Host": "10.0.0.4:8890", "X-Qubit-Window-Ticket": ticket},
        url=SimpleNamespace(scheme="http", netloc="10.0.0.4:8890"),
    )
    code, out = QC.dispatch(cfg, "POST", "/webapp/window-session", {}, {}, request=request)
    assert code == 403 and out["code"] == "WEBAPP_HANDOFF_LOCAL_ONLY"

    # In-process dispatch without an HTTP context stays usable for tests/tools.
    code, out = QC.dispatch(cfg, "POST", "/webapp/window-session", {}, {"ticket": ticket})
    assert code == 200 and out == {"token": TOKEN}
    code, out = QC.dispatch(cfg, "POST", "/webapp/window-session", {}, {"ticket": ticket})
    assert code == 403
