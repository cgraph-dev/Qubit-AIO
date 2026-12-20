"""Focused parity tests for latest-Hermes relay account linking.

Covers the four ``/api/messaging/relay*`` compat routes, their gateway
``relay-link`` control-socket transport (fake socket; missing gateway; typed
refusals), and the ported ``gateway.relay.link`` verb semantics. No external
Team Gateway/Portal call is made from tests.
"""
from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
_RUNTIME_ROOT = str(REPO_ROOT / "qubit_runtime")
# pytest.ini puts ``tests/`` on sys.path; its ``tests/gateway`` package would
# otherwise shadow the vendored runtime's top-level ``gateway`` package.
for _p in (str(REPO_ROOT), _RUNTIME_ROOT):
    while _p in sys.path:
        sys.path.remove(_p)
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, _RUNTIME_ROOT)


@pytest.fixture()
def short_home():
    root = Path(tempfile.mkdtemp(prefix="qr-", dir="/tmp"))
    try:
        yield root / "qhome"
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _cfg(tmp_path, monkeypatch, home=None):
    from voicebridge import config as C

    home = home or (tmp_path / "qhome")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    monkeypatch.setenv("QUBIT_HOME", str(home))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


class _FakeControlSocket:
    """Minimal control-socket double: one JSON line in, one JSON answer out."""

    def __init__(self, home: Path, answer_for):
        self.path = home / "gateway.sock"
        self.answer_for = answer_for
        self.requests = []
        self._stop = threading.Event()
        self._sock = None
        self._thread = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.path.unlink()
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(str(self.path))
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                data = bytearray()
                while b"\n" not in data:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                try:
                    request = json.loads(bytes(data).split(b"\n", 1)[0] or b"{}")
                except ValueError:
                    request = {}
                params = request.get("params") or {}
                self.requests.append({"verb": request.get("verb"), "params": params})
                result = self.answer_for(params)
                conn.sendall(json.dumps({"ok": True, "result": result}).encode() + b"\n")

    def __exit__(self, *exc):
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self.path.exists():
            try:
                self.path.unlink()
            except OSError:
                pass


def test_relay_routes_registered_in_canonical_table_and_openapi(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    expected = [
        ("GET", "/api/messaging/relay", "h_messaging_relay_status"),
        ("POST", "/api/messaging/relay/telegram/link",
         "h_messaging_relay_request"),
        ("GET", "/api/messaging/relay/link/ABC123", "h_messaging_relay_state"),
        ("DELETE", "/api/messaging/relay/telegram/accounts/u%201",
         "h_messaging_relay_unlink"),
    ]
    for method, path, handler in expected:
        route, _ = HC.match(method, path)
        assert route is not None, (method, path)
        assert route["disposition"] == "implemented"
        assert route["handler"] == handler, (method, path, route)
        assert callable(HC.HANDLERS.get(handler)), handler
    cfg = _cfg(tmp_path, monkeypatch)
    code, doc = HC.dispatch(cfg, "GET", "/openapi.json", {}, {})
    assert code == 200
    paths = doc["paths"]
    assert "get" in paths["/api/messaging/relay"]
    assert "post" in paths["/api/messaging/relay/{platform}/link"]
    assert "get" in paths["/api/messaging/relay/link/{code}"]
    assert "delete" in paths[
        "/api/messaging/relay/{platform}/accounts/{platform_user_id}"]


def test_gateway_not_answering_is_typed_503_on_every_relay_route(
        tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    calls = [
        ("GET", "/api/messaging/relay", {}, {}),
        ("POST", "/api/messaging/relay/telegram/link", {}, {}),
        ("GET", "/api/messaging/relay/link/ABC", {}, {}),
        ("DELETE", "/api/messaging/relay/telegram/accounts/123", {}, {}),
    ]
    for method, path, query, body in calls:
        code, out = HC.dispatch(cfg, method, path, query, body)
        assert code == 503, (method, path, code, out)
        assert out["code"] == "gateway_not_answering", out
        assert out["ok"] is False
        assert "gateway" in out["detail"].lower()


def test_provisioned_link_state_and_unlink_roundtrip_fake_control_socket(
        tmp_path, monkeypatch, short_home):
    from voicebridge import qubit_compat as HC

    home = short_home
    cfg = _cfg(tmp_path, monkeypatch, home)

    def answer_for(params):
        action = params.get("action")
        if action == "status":
            return {
                "ok": True, "managed_by": "connector",
                "portal_url": "https://portal.example/agents",
                "platforms": [{
                    "platform": "telegram", "bot_url": "https://t.me/SharedBot",
                    "accounts": [{"id": "u-1", "username": "alice"}],
                }],
            }
        if action == "request":
            return {
                "ok": True, "platform": params["platform"], "code": "ABC123",
                "command": "/link ABC123",
                "expires_at": "2026-12-20T23:00:00Z",
                "bot_url": "https://t.me/SharedBot",
            }
        if action == "state":
            return {"ok": True, "state": "pending", "reason": None}
        if action == "unlink":
            return {"ok": True, "unlinked": True}
        return {"ok": False, "error": "unknown_action",
                "message": "Unknown relay-link action."}

    with _FakeControlSocket(home, answer_for) as fake:
        code, out = HC.dispatch(cfg, "GET", "/api/messaging/relay", {}, {})
        assert code == 200 and out["ok"] is True, out
        assert out["platforms"][0]["accounts"][0]["id"] == "u-1"

        code, out = HC.dispatch(
            cfg, "POST", "/api/messaging/relay/telegram/link", {}, {})
        assert code == 200 and out["command"] == "/link ABC123", out

        code, out = HC.dispatch(
            cfg, "GET", "/api/messaging/relay/link/ABC123", {}, {})
        assert code == 200 and out["state"] == "pending", out

        code, out = HC.dispatch(
            cfg, "DELETE",
            "/api/messaging/relay/telegram/accounts/user%20one", {}, {})
        assert code == 200 and out["unlinked"] is True, out

    assert [r["verb"] for r in fake.requests] == ["relay-link"] * 4
    assert fake.requests[1]["params"] == {
        "action": "request", "platform": "telegram"}
    assert fake.requests[3]["params"] == {
        "action": "unlink", "platform": "telegram",
        "platform_user_id": "user one"}


@pytest.mark.parametrize(("error", "expected_status"), [
    ("relay_not_provisioned", 503),
    ("connector_unreachable", 503),
    ("connector_unavailable", 503),
    ("platform_not_fronted", 409),
    ("managed_by_portal", 409),
    ("relay_not_authorized", 409),
])
def test_control_socket_refusals_map_to_upstream_statuses(
        tmp_path, monkeypatch, short_home, error, expected_status):
    from voicebridge import qubit_compat as HC

    home = short_home
    cfg = _cfg(tmp_path, monkeypatch, home)

    def answer_for(params):
        return {"ok": False, "error": error,
                "message": f"refused: {error}", "status": 401}

    with _FakeControlSocket(home, answer_for):
        code, out = HC.dispatch(
            cfg, "POST", "/api/messaging/relay/telegram/link", {}, {})
    assert code == expected_status, (code, out)
    assert out["ok"] is False and out["code"] == error
    assert out["detail"] == f"refused: {error}"


def test_link_verb_unknown_action_and_platform_not_fronted(monkeypatch):
    from voicebridge import qubit_runtime as QR
    QR.ensure_path()
    from gateway.relay import link

    assert link.relay_link_verb({"action": "bogus"}) == {
        "ok": False, "error": "unknown_action",
        "message": "Unknown relay-link action."}

    monkeypatch.setattr(link, "request_link", lambda platform: (_ for _ in ()).throw(
        link.RelayLinkError("platform_not_fronted", "nope")))
    out = link.relay_link_verb({"action": "request", "platform": "slack"})
    assert out["ok"] is False and out["error"] == "platform_not_fronted"


def test_relay_link_provisioned_request_state_status_unlink(monkeypatch):
    from voicebridge import qubit_runtime as QR
    QR.ensure_path()
    from gateway.relay import link
    from gateway import relay as relay_pkg

    monkeypatch.setenv("GATEWAY_RELAY_URL", "ws://127.0.0.1:9999/relay")
    monkeypatch.setenv("GATEWAY_RELAY_ID", "gw-test")
    monkeypatch.setenv("GATEWAY_RELAY_SECRET", "secret-test")
    monkeypatch.setenv("GATEWAY_RELAY_PLATFORMS", "telegram,discord")
    monkeypatch.setenv("GATEWAY_RELAY_BOT_IDS", json.dumps({
        "telegram": {"username": "@SharedBot"},
        "discord": {"botId": "42"},
    }))
    monkeypatch.setattr(relay_pkg, "relay_fronted_platforms",
                        lambda: {"telegram", "discord"})
    posts = []
    monkeypatch.setattr(link, "managed_by", lambda: "connector")

    def fake_post(path, body):
        posts.append((path, body))
        if path == "/manage/link":
            return {"code": "ABC123",
                    "expiresAt": "2026-12-20T23:00:00Z"}
        if path == "/manage/link/state":
            return {"state": "pending", "reason": None}
        if path == "/manage/link-status":
            return {"statuses": [{
                "platform": "telegram",
                "accounts": [{"id": "u-1"}],
            }]}
        if path == "/manage/unlink":
            return {"ok": True}
        raise AssertionError(path)

    monkeypatch.setattr(link, "_post", fake_post)

    minted = link.relay_link_verb({"action": "request", "platform": "telegram"})
    assert minted == {
        "ok": True, "platform": "telegram", "code": "ABC123",
        "command": "/link ABC123",
        "expires_at": "2026-12-20T23:00:00Z",
        "bot_url": "https://t.me/SharedBot",
    }
    assert posts[-1] == ("/manage/link", {"platform": "telegram"})

    state = link.relay_link_verb({"action": "state", "code": "ABC123"})
    assert state == {"ok": True, "state": "pending", "reason": None}
    assert posts[-1] == ("/manage/link/state", {"code": "ABC123"})

    status = link.relay_link_verb({"action": "status"})
    assert status["ok"] is True and status["managed_by"] == "connector"
    assert status["platforms"] == [
        {"platform": "discord", "bot_url": "https://discord.com/users/42",
         "accounts": []},
        {"platform": "telegram", "bot_url": "https://t.me/SharedBot",
         "accounts": [{"id": "u-1"}]},
    ]

    unlinked = link.relay_link_verb(
        {"action": "unlink", "platform": "telegram", "platform_user_id": "u-1"})
    assert unlinked == {"ok": True, "unlinked": True}
    assert posts[-1] == (
        "/manage/unlink", {"platform": "telegram", "platformUserId": "u-1"})


def test_portal_managed_agent_refuses_minting_and_never_posts_link(monkeypatch):
    from voicebridge import qubit_runtime as QR
    QR.ensure_path()
    from gateway.relay import link
    from gateway import relay as relay_pkg

    monkeypatch.setattr(relay_pkg, "relay_fronted_platforms", lambda: {"telegram"})
    monkeypatch.setattr(link, "managed_by", lambda: "portal")
    monkeypatch.setattr(link, "_post", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("must not mint a code for a Portal-managed agent")))
    out = link.relay_link_verb({"action": "request", "platform": "telegram"})
    assert out["ok"] is False and out["error"] == "managed_by_portal"


def test_bearer_base_guards_unconfigured_unencrypted_and_unprovisioned(monkeypatch):
    from voicebridge import qubit_runtime as QR
    QR.ensure_path()
    from gateway.relay import link
    from gateway import relay as relay_pkg

    for var in ("GATEWAY_RELAY_URL", "GATEWAY_RELAY_ID",
                "GATEWAY_RELAY_SECRET", "GATEWAY_RELAY_ALLOW_DIRECT_PLATFORMS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(relay_pkg, "relay_url", lambda: None)
    with pytest.raises(link.RelayLinkError) as exc:
        link._bearer_and_base()
    assert exc.value.code == "relay_not_configured"

    monkeypatch.setattr(relay_pkg, "relay_url", lambda: "ws://relay.example/relay")
    with pytest.raises(link.RelayLinkError) as exc:
        link._bearer_and_base()
    assert exc.value.code == "relay_url_not_encrypted"

    monkeypatch.setattr(relay_pkg, "relay_url", lambda: "ws://127.0.0.1:9999/relay")
    monkeypatch.setattr(relay_pkg, "relay_connection_auth", lambda: (None, None))
    with pytest.raises(link.RelayLinkError) as exc:
        link._bearer_and_base()
    assert exc.value.code == "relay_not_provisioned"

    monkeypatch.setattr(relay_pkg, "relay_connection_auth",
                        lambda: ("gw-test", "secret-test"))
    token, base = link._bearer_and_base()
    assert base == "http://127.0.0.1:9999"
    assert token and token != "secret-test"
