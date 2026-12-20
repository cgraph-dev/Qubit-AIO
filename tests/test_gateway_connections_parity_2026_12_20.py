"""Focused parity closure: local saved gateway connections, OAuth and SSH reach.

Covers the 14 latest-Hermes ``/api/gateway-connections`` compat routes: a real
persisted registry under the Qubit home with secret redaction, confirmation and
e-stop gates, typed errors, safe OAuth callback validation with mocked HTTP,
and mocked SSH/HTTP reach through the safe subprocess transport.
"""
from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNTIME = REPO_ROOT / "qubit_runtime"
for entry in (str(RUNTIME), str(REPO_ROOT)):
    if entry in sys.path:
        sys.path.remove(entry)
    sys.path.insert(0, entry)


EXPECTED_ROUTES = [
    ("GET", "/api/gateway-connections"),
    ("POST", "/api/gateway-connections"),
    ("POST", "/api/gateway-connections/last-used"),
    ("POST", "/api/gateway-connections/launch-mode"),
    ("DELETE", "/api/gateway-connections/{connection_id}"),
    ("GET", "/api/gateway-connections/{connection_id}/oauth"),
    ("DELETE", "/api/gateway-connections/{connection_id}/oauth"),
    ("POST", "/api/gateway-connections/{connection_id}/oauth/start"),
    ("POST", "/api/gateway-connections/{connection_id}/oauth/complete"),
    ("POST", "/api/gateway-connections/{connection_id}/primary"),
    ("GET", "/api/gateway-connections/{connection_id}/ssh"),
    ("POST", "/api/gateway-connections/{connection_id}/ssh"),
    ("DELETE", "/api/gateway-connections/{connection_id}/ssh"),
    ("POST", "/api/gateway-connections/{connection_id}/test"),
]


def _cfg(tmp_path, monkeypatch, *, port: int = 9120):
    from voicebridge import config as C

    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        (tmp_path / var.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    home = tmp_path / "qhome"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("QUBIT_HOME", str(home))
    p = tmp_path / "voice.yaml"
    p.write_text(
        "logging:\n  jsonl: false\n"
        f"webui:\n  token: t\n  port: {port}\n",
        encoding="utf-8",
    )
    return C.Config.load(p), home


def _save(cfg, HC, **fields):
    body = {"kind": "remote", "label": "Homelab", "url": "http://h:1",
            "token": "secret-token-value", "confirm": True}
    body.update(fields)
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections", {}, body)
    assert code == 200, out
    return out["connection"]


class FakeRemote:
    """The remote gateway's native PKCE status/token/refresh endpoints."""

    def __init__(self):
        self.challenges: dict[str, str] = {}
        self.refresh_status = 200
        self.calls: list[tuple[str, dict]] = []
        self.serial = 0

    def issue_code(self, authorize_url: str) -> tuple[str, str]:
        query = {k: v[0] for k, v in parse_qs(urlparse(authorize_url).query).items()}
        code = f"code-{len(self.challenges)}"
        self.challenges[code] = query["code_challenge"]
        return code, query["state"]

    def _tokens(self, expires_in: int) -> dict:
        self.serial += 1
        return {
            "access_token": f"at-{self.serial}",
            "refresh_token": f"rt-{self.serial}",
            "token_type": "Bearer",
            "expires_at": int(time.time()) + expires_in,
            "provider": "basic",
            "user_id": "u1",
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/hermes")
        body = json.loads(request.content or b"{}")
        self.calls.append((path, {**dict(request.headers), **body}))
        if path == "/api/status":
            return httpx.Response(200, json={"auth_flows": ["cookie", "native_pkce"]})
        if path == "/auth/native/token":
            challenge = self.challenges.pop(body.get("code"), None)
            digest = hashlib.sha256(str(body.get("code_verifier")).encode()).digest()
            if challenge != base64.urlsafe_b64encode(digest).rstrip(b"=").decode():
                return httpx.Response(400, json={"detail": "bad code"})
            return httpx.Response(200, json=self._tokens(3600))
        if path == "/auth/native/refresh":
            if self.refresh_status != 200:
                return httpx.Response(self.refresh_status, json={"error": "expired"})
            return httpx.Response(200, json=self._tokens(3600))
        return httpx.Response(404)


def test_normalizer_matches_the_shared_upstream_fixture():
    from qubit_cli.gateway_connections_normalize import (
        merge_connection_input, normalize_connection_input,
        normalize_registry)

    fixture = Path(__file__).parent / "fixtures" / "gateway_connections" / "normalize_cases.json"
    cases = json.loads(fixture.read_text())
    for name, raw in cases["inputs"].items():
        assert normalize_registry(raw) == cases["expected"][name], name
    registry = normalize_registry(cases["saveRegistry"])
    for payload, expected in zip(cases["saves"], cases["expectedSaves"], strict=True):
        existing = next((c for c in registry["connections"]
                         if payload.get("id") and c["id"] == payload["id"]), None)
        try:
            got = {"entry": normalize_connection_input(
                merge_connection_input(payload, existing), registry)}
        except Exception as exc:
            got = {"error": str(exc)}
        assert got == expected, payload


# ------------------------------------------------------------------ routes
def test_all_gateway_connection_routes_are_implemented_and_in_openapi(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg, _home = _cfg(tmp_path, monkeypatch)
    for method, template in EXPECTED_ROUTES:
        path = template.replace("{connection_id}", "sample")
        route, params = HC.match(method, path)
        assert route is not None, (method, path)
        assert route["disposition"] == "implemented"
        if "{connection_id}" in template:
            assert params["connection_id"] == "sample"

    code, doc = HC.h_openapi(cfg, {}, {}, {})
    assert code == 200
    assert doc["openapi"] == "3.0.3"
    for method, template in EXPECTED_ROUTES:
        entry = doc["paths"].get(template, {}).get(method.lower())
        assert entry is not None, (method, template)
        assert entry["deprecated"] is False
        assert "[implemented]" in entry["description"]


# --------------------------------------------------------- store + CRUD
def test_registry_persists_redacts_secrets_and_enforces_confirm(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from qubit_cli import gateway_connections as store

    cfg, home = _cfg(tmp_path, monkeypatch)
    assert store.store_path() == home.resolve() / "gateway-connections.json"

    code, listed = HC.dispatch(cfg, "GET", "/api/gateway-connections", {}, {})
    assert code == 200
    assert listed["secureTokenStorage"] is True
    assert listed["connections"] == [{
        "id": "local", "kind": "local", "label": "This device",
        "tokenSet": False, "tokenPreview": None, "headerNames": [],
    }]
    assert listed["quarantined"] == []

    # Confirm boundary: the first mutation stages on the shared journal and writes nothing.
    payload = {
        "kind": "remote", "label": "Homelab", "url": "10.0.0.5:9119",
        "token": "secret-token-value",
        "headers": {"CF-Access-Client-Secret": "header-secret", "Cookie": "drop-me"},
    }
    code, staged = HC.dispatch(cfg, "POST", "/api/gateway-connections", {}, payload)
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert staged["confirmation_id"]
    assert not store.store_path().exists()

    code, saved = HC.dispatch(
        cfg, "POST", "/api/gateway-connections", {},
        {**payload, "confirmation_id": staged["confirmation_id"]})
    assert code == 200 and saved["ok"] is True, saved
    assert "secret-token-value" not in json.dumps(saved)
    assert "header-secret" not in json.dumps(saved)
    connection = saved["connection"]
    assert connection["id"] == "homelab"
    assert connection["url"] == "http://10.0.0.5:9119"
    assert connection["tokenSet"] is True and connection["tokenPreview"]
    assert connection["headerNames"] == ["CF-Access-Client-Secret"]
    assert saved["registry"]["connections"][1]["headerNames"] == ["CF-Access-Client-Secret"]

    # Real persisted store, owner-only, secrets in envelopes only on disk.
    on_disk = json.loads(store.store_path().read_text())
    assert (store.store_path().stat().st_mode & 0o777) == 0o600
    assert on_disk["revision"] == 1
    assert "revision" not in saved["registry"]
    assert "token" not in saved["registry"]["connections"][1]
    assert "headers" not in saved["registry"]["connections"][1]
    row = on_disk["connections"][1]
    assert row["token"] == {"encoding": "plain", "value": "secret-token-value"}
    assert row["headers"]["CF-Access-Client-Secret"] == {
        "encoding": "plain", "value": "header-secret"}
    assert "Cookie" not in row["headers"]

    # Edits keep omitted secrets, accept a null header keep, and reject collisions.
    code, edited = HC.dispatch(cfg, "POST", "/api/gateway-connections", {}, {
        "id": "homelab", "kind": "remote", "label": "Renamed",
        "headers": {"CF-Access-Client-Secret": None, "X-Extra": "v"},
        "confirm": True,
    })
    assert code == 200, edited
    assert edited["connection"]["tokenSet"] is True
    assert edited["connection"]["headerNames"] == ["CF-Access-Client-Secret", "X-Extra"]

    code, dup = HC.dispatch(cfg, "POST", "/api/gateway-connections", {}, {
        "kind": "remote", "label": "RENAMED", "url": "http://other:1",
        "token": "t", "confirm": True})
    assert code == 400 and "Renamed" in dup["detail"], dup
    code, tokenless = HC.dispatch(cfg, "POST", "/api/gateway-connections", {}, {
        "kind": "remote", "label": "Tokenless", "url": "http://c:1",
        "confirm": True})
    assert code == 400 and "session token is required" in tokenless["detail"], tokenless
    code, bad_body = HC.dispatch(cfg, "POST", "/api/gateway-connections", {},
                                 ["not", "an", "object"])
    assert code == 400 and bad_body["code"] == "MALFORMED", bad_body

    # Launch mode, primary, last-used are each confirm-gated and persisted.
    code, staged = HC.dispatch(cfg, "POST", "/api/gateway-connections/launch-mode",
                               {}, {"mode": "last-used"})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections/launch-mode",
                            {}, {"mode": "last-used", "confirm": True})
    assert code == 200 and out["registry"]["launchMode"] == "last-used", out
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections/launch-mode",
                            {}, {"mode": "sometimes", "confirm": True})
    assert code == 400 and out["code"] == "GATEWAY_CONNECTION_INVALID", out
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections/last-used",
                            {}, {"id": "homelab", "confirm": True})
    assert code == 200 and out["registry"]["lastUsed"] == "homelab", out
    code, out = HC.dispatch(cfg, "POST",
                            "/api/gateway-connections/homelab/primary", {},
                            {"confirm": True})
    assert code == 200 and out["registry"]["primary"] == "homelab", out

    # Typed errors: unknown ids and non-removable local entry.
    code, out = HC.dispatch(cfg, "POST",
                            "/api/gateway-connections/nope/primary", {}, {})
    assert code == 404 and out["code"] == "GATEWAY_CONNECTION_NOT_FOUND", out
    code, out = HC.dispatch(cfg, "DELETE",
                            "/api/gateway-connections/nope", {}, {})
    assert code == 404 and out["code"] == "GATEWAY_CONNECTION_NOT_FOUND", out
    code, out = HC.dispatch(cfg, "DELETE",
                            "/api/gateway-connections/local", {}, {"confirm": True})
    assert code == 400 and out["code"] == "GATEWAY_CONNECTION_INVALID", out

    code, out = HC.dispatch(cfg, "DELETE",
                            "/api/gateway-connections/homelab", {},
                            {"confirm": True})
    assert code == 200 and out["ok"] is True
    assert [c["id"] for c in out["registry"]["connections"]] == ["local"]
    assert out["registry"]["primary"] == "local"
    assert json.loads(store.store_path().read_text())["connections"][1:] == []


def test_corrupt_store_is_kept_aside_and_busy_maps_to_503(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from qubit_cli import gateway_connections as store

    cfg, home = _cfg(tmp_path, monkeypatch)
    store.store_path().parent.mkdir(parents=True, exist_ok=True)
    store.store_path().write_text("{not json", encoding="utf-8")
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections/launch-mode",
                            {}, {"mode": "last-used", "confirm": True})
    assert code == 200 and out["registry"]["launchMode"] == "last-used", out
    assert list(home.resolve().glob("gateway-connections.json.corrupt-*"))

    import qubit_cli.gateway_connections as gc

    def _busy(_mode):
        raise gc.ConnectionStoreBusy("gateway connections store is busy")

    monkeypatch.setattr(gc, "set_launch_mode", _busy)
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections/launch-mode",
                            {}, {"mode": "primary", "confirm": True})
    assert code == 503 and out["code"] == "GATEWAY_CONNECTION_BUSY", out


def test_estop_refuses_mutations_but_allows_reads(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg, _home = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(HC, "_estop", lambda _cfg: True)
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections", {}, {
        "kind": "remote", "label": "Blocked", "url": "http://x:1",
        "token": "t", "confirm": True})
    assert code == 403 and out["code"] == "EMERGENCY_STOP", out
    code, listed = HC.dispatch(cfg, "GET", "/api/gateway-connections", {}, {})
    assert code == 200 and [c["id"] for c in listed["connections"]] == ["local"]


# ------------------------------------------------------------- OAuth
@pytest.fixture
def oauth_remote(monkeypatch, tmp_path):
    from qubit_cli import gateway_connections_oauth as oauth

    cfg, home = _cfg(tmp_path, monkeypatch)
    fake = FakeRemote()
    monkeypatch.setattr(
        oauth, "_client",
        lambda: httpx.Client(transport=httpx.MockTransport(fake.handle)))
    monkeypatch.setattr(oauth, "_flights", {})
    monkeypatch.setattr(oauth, "_completed", {})
    return cfg, home, fake


def test_oauth_sign_in_routes_validate_callbacks_and_never_expose_tokens(oauth_remote):
    from voicebridge import qubit_compat as HC
    from qubit_cli import gateway_connections as store
    from qubit_cli import gateway_connections_oauth as oauth

    cfg, _home, remote = oauth_remote
    saved = _save(cfg, HC, label="Remote", url="https://remote.example:8443/hermes",
                  authMode="oauth", token="", headers={"CF-Access-Client-Id": "cf-id"})
    cid = saved["id"]

    code, started = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/oauth/start", {}, {})
    assert code == 200 and started["ok"] is True, started
    authorize = urlparse(started["authorizeUrl"])
    query = {k: v[0] for k, v in parse_qs(authorize.query).items()}
    assert f"{authorize.scheme}://{authorize.netloc}{authorize.path}" == \
        "https://remote.example:8443/hermes/auth/native/authorize"
    assert query["redirect_uri"] == \
        "http://127.0.0.1:9120/webapp/gateway-connections/oauth/callback"
    assert query["code_challenge_method"] == "S256"
    code, again = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/oauth/start", {}, {})
    assert code == 200 and again == started

    auth_code, state = remote.issue_code(started["authorizeUrl"])
    valid = f"http://127.0.0.1:9120{oauth.CALLBACK_PATH}?code={auth_code}&state={state}"

    # Unsafe / wrong callback addresses are refused (400) before any redemption.
    second = _save(cfg, HC, label="Second", url="https://second.example",
                   authMode="oauth", token="")["id"]
    bad_urls = [
        f"https://evil.example/other?code={auth_code}&state={state}",
        f"https://evil.example{oauth.CALLBACK_PATH}?code={auth_code}&state={state}",
        f"http://user@127.0.0.1:9120{oauth.CALLBACK_PATH}?code={auth_code}&state={state}",
        "not a url",
    ]
    for bad in bad_urls:
        code, refused = HC.dispatch(
            cfg, "POST", f"/api/gateway-connections/{cid}/oauth/complete",
            {}, {"url": bad})
        assert code == 400 and refused["code"] == "GATEWAY_CONNECTION_INVALID", (bad, refused)
    code, refused = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{second}/oauth/complete",
        {}, {"url": valid})
    assert code == 400, refused
    assert not [p for p, _ in remote.calls if p == "/auth/native/token"]
    assert not store.tokens_path().exists()

    code, done = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/oauth/complete",
        {}, {"url": valid})
    assert code == 200 and done["connectionId"] == cid, done
    token_call = next(h for p, h in remote.calls if p == "/auth/native/token")
    assert token_call["cf-access-client-id"] == "cf-id"
    tokens = json.loads(store.tokens_path().read_text())["tokens"][cid]
    assert tokens["accessToken"] == "at-1" and tokens["refreshToken"] == "rt-1"
    assert (store.tokens_path().stat().st_mode & 0o777) == 0o600

    code, status = HC.dispatch(
        cfg, "GET", f"/api/gateway-connections/{cid}/oauth", {}, {})
    assert code == 200 and status["ok"] is True and status["signedIn"] is True, status
    assert "at-1" not in json.dumps(status)

    # Sign-out is confirm-gated and clears the stored token set.
    code, staged = HC.dispatch(
        cfg, "DELETE", f"/api/gateway-connections/{cid}/oauth", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert json.loads(store.tokens_path().read_text())["tokens"][cid]["accessToken"] == "at-1"
    code, out = HC.dispatch(
        cfg, "DELETE", f"/api/gateway-connections/{cid}/oauth", {}, {"confirm": True})
    assert code == 200 and out["ok"] is True, out
    assert json.loads(store.tokens_path().read_text())["tokens"] == {}
    code, status = HC.dispatch(
        cfg, "GET", f"/api/gateway-connections/{cid}/oauth", {}, {})
    assert code == 200 and status["signedIn"] is False, status


def test_oauth_refresh_updates_tokens_and_401_drops_sign_in(oauth_remote):
    from voicebridge import qubit_compat as HC
    from qubit_cli import gateway_connections as store
    from qubit_cli import gateway_connections_oauth as oauth
    from qubit_cli import gateway_connections_reach as reach

    cfg, _home, remote = oauth_remote
    cid = _save(cfg, HC, label="Remote", url="https://remote.example:8443/hermes",
                authMode="oauth", token="")["id"]
    started = oauth.start_sign_in(cid, bound_host="127.0.0.1", bound_port=9120)
    code_value, state = remote.issue_code(started["authorizeUrl"])
    oauth.complete_sign_in(code=code_value, state=state)
    assert store.read_tokens(cid)["accessToken"] == "at-1"

    stored = store.read_tokens(cid)
    store.write_tokens(cid, {**stored, "expiresAt": int(time.time()) + 5})
    base_url, headers = reach.resolve_target(cid)
    assert base_url == "https://remote.example:8443/hermes"
    assert headers == {"Authorization": "Bearer at-2"}
    assert store.read_tokens(cid)["refreshToken"] == "rt-2"

    store.write_tokens(cid, {**store.read_tokens(cid), "expiresAt": int(time.time()) + 5})
    remote.refresh_status = 401
    with pytest.raises(oauth.NotSignedIn):
        reach.resolve_target(cid)
    assert store.read_tokens(cid) is None


def test_oauth_start_requires_a_bound_listener_port(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg, _home = _cfg(tmp_path, monkeypatch, port=0)
    cid = _save(cfg, HC, label="Remote", url="https://remote.example",
                authMode="oauth", token="")["id"]
    code, out = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/oauth/start", {}, {})
    assert code == 503 and out["code"] == "GATEWAY_CONNECTION_LISTENER_UNBOUND", out


def test_oauth_callback_page_helper_keeps_security_headers():
    from qubit_cli.oauth_callback_page import (
        CALLBACK_SECURITY_HEADERS, render_oauth_callback_page)

    assert CALLBACK_SECURITY_HEADERS["Cache-Control"] == "no-store"
    assert CALLBACK_SECURITY_HEADERS["Referrer-Policy"] == "no-referrer"
    page = render_oauth_callback_page(
        heading="<script>x</script>", subtitle="odd <b>", status="error")
    assert "&lt;script&gt;" in page and "<script>" not in page
    assert "Hermes" not in page and "Nous" not in page


# ----------------------------------------------------------- HTTP probe
@pytest.fixture
def status_server():
    seen = []
    state = {"status": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("X-Hermes-Session-Token")))
            self.send_response(state["status"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"version": "fixture-version"}).encode())

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield SimpleNamespace(base_url=f"http://127.0.0.1:{server.server_port}",
                                  token="fixture-tunnel-token", seen=seen, state=state)
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_connection_test_route_probes_local_and_remote_without_leaking_token(
        tmp_path, monkeypatch, status_server):
    from voicebridge import qubit_compat as HC

    cfg, _home = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "POST", "/api/gateway-connections/local/test", {}, {})
    assert code == 200 and out["ok"] is True and out["baseUrl"] is None, out

    saved = _save(cfg, HC, label="TokenGw", url=status_server.base_url,
                  token="fixture-token")
    code, out = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{saved['id']}/test", {}, {})
    assert code == 200 and out == {
        "ok": True, "baseUrl": status_server.base_url,
        "version": "fixture-version"}, out
    assert status_server.seen == [("/api/status", "fixture-token")]
    assert "fixture-token" not in json.dumps(out)

    status_server.state["status"] = 401
    code, out = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{saved['id']}/test", {}, {})
    assert code == 400 and out["code"] == "GATEWAY_CONNECTION_INVALID", out
    assert "refused the saved credential" in out["detail"]

    code, out = HC.dispatch(
        cfg, "POST", "/api/gateway-connections/missing/test", {}, {})
    assert code == 404 and out["code"] == "GATEWAY_CONNECTION_NOT_FOUND", out


# ------------------------------------------------------------ SSH reach
def test_ssh_transport_validates_targets_and_runs_list_argv_with_timeout(monkeypatch):
    from qubit_cli import gateway_connections_ssh_transport as T

    endpoint = T.SshEndpoint(host="box.example", user="me", port=22,
                             control_path="/c/s.sock")
    args = T.build_exec_args(endpoint, "true")
    opts = [args[i + 1] for i, a in enumerate(args) if a == "-o"]
    assert "BatchMode=yes" in opts
    assert "StrictHostKeyChecking=accept-new" in opts
    assert "ControlMaster=auto" in opts
    assert args[args.index("--") + 1] == "me@box.example"
    assert T.forward_spec(4000, 5000) == "127.0.0.1:4000:127.0.0.1:5000"

    for host, user, port in [
        ("-oProxyCommand=x", "", 22), ("ssh box", "", 22), ("box", "-l", 22),
        ("box", "a b", 22), ("box", "", 0), ("box", "", 70000),
        ("box", "", "22"), ("ho$t", "", 22), ("", "", 22),
    ]:
        with pytest.raises(T.SshReachError):
            T.validate_ssh_target(host, user, port)
    with pytest.raises(T.SshReachError) as exc:
        T.validate_ssh_target("box:hunter2", "", 22)
    assert "hunter2" not in str(exc.value)
    for key in ["-oFoo", "/k/id\n"]:
        with pytest.raises(T.SshReachError):
            T.validate_key_path(key)

    redacted = T.redact_secrets(
        "HERMES_DASHBOARD_SESSION_TOKEN=abc X-Hermes-Session-Token: def "
        "Authorization: Bearer ghi me@box:secret me@box:22")
    for secret in ("abc", "def", "ghi", "secret"):
        assert secret not in redacted
    assert "me@box:22" in redacted

    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=0, stdout=b"ok\n", stderr=b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = T.run_ssh("/usr/bin/ssh", ["--", "box.example", "true"], timeout_s=3.5)
    assert result.ok and result.stdout == "ok\n"
    argv, kwargs = calls[0]
    assert argv == ["/usr/bin/ssh", "--", "box.example", "true"]
    assert kwargs["timeout"] == 3.5
    assert kwargs["check"] is False
    assert kwargs["capture_output"] is True
    assert "shell" not in kwargs


def test_ssh_routes_tunnel_lifecycle_confirm_and_errors(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from qubit_cli import gateway_connections_ssh as ssh

    cfg, _home = _cfg(tmp_path, monkeypatch, port=9120)
    saved = _save(cfg, HC, kind="ssh", label="SSH Box", url="", token="",
                  host="fixture.example", user="fixture", remoteProfile="research")
    cid = saved["id"]
    assert saved["kind"] == "ssh" and saved["host"] == "fixture.example"

    code, out = HC.dispatch(cfg, "GET", f"/api/gateway-connections/{cid}/ssh", {}, {})
    assert code == 200 and out == {"ok": True, "connected": False}, out

    code, out = HC.dispatch(cfg, "GET", "/api/gateway-connections/nope/ssh", {}, {})
    assert code == 404 and out["code"] == "GATEWAY_CONNECTION_NOT_FOUND", out
    code, out = HC.dispatch(cfg, "GET",
                            "/api/gateway-connections/local/ssh", {}, {})
    assert code == 400 and out["code"] == "GATEWAY_CONNECTION_INVALID", out

    attempts = []
    monkeypatch.setattr(ssh, "ensure_tunnel", lambda entry: attempts.append(entry))
    code, staged = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/ssh", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert attempts == []

    monkeypatch.setattr(ssh, "tunnel_status", lambda _cid: {
        "localPort": 4000, "remotePort": 5000, "pid": 123,
        "reused": False, "hermesVersion": "1.0", "host": "fixture.example"})
    code, out = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/ssh", {}, {"confirm": True})
    assert code == 200 and out["ok"] is True and out["connected"] is True, out
    assert out["localPort"] == 4000 and out["host"] == "fixture.example"
    assert attempts and attempts[0]["remoteProfile"] == "research"

    def _fail(_entry):
        raise ssh.SshReachError("auth-failed", "SSH authentication failed.")

    monkeypatch.setattr(ssh, "ensure_tunnel", _fail)
    code, out = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/ssh", {}, {"confirm": True})
    assert code == 502 and out["code"] == "GATEWAY_CONNECTION_SSH_FAILED", out
    assert out["kind"] == "auth-failed"

    disconnected = []
    monkeypatch.setattr(ssh, "disconnect", lambda _cid: disconnected.append(_cid) or True)
    code, staged = HC.dispatch(
        cfg, "DELETE", f"/api/gateway-connections/{cid}/ssh", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    code, out = HC.dispatch(
        cfg, "DELETE", f"/api/gateway-connections/{cid}/ssh", {}, {"confirm": True})
    assert code == 200 and out == {"ok": True, "disconnected": True}, out
    assert disconnected == [cid]


def test_ssh_test_route_uses_tunnel_and_authenticated_probe_without_mutating(
        tmp_path, monkeypatch, status_server):
    from voicebridge import qubit_compat as HC
    from qubit_cli import gateway_connections_ssh as ssh

    cfg, _home = _cfg(tmp_path, monkeypatch)
    saved = _save(cfg, HC, kind="ssh", label="SSH Box", url="", token="",
                  host="fixture.example", user="fixture")
    cid = saved["id"]
    before = HC.dispatch(cfg, "GET", "/api/gateway-connections", {}, {})[1]

    monkeypatch.setattr(
        ssh, "ensure_tunnel",
        lambda entry: SimpleNamespace(base_url=status_server.base_url,
                                      token=status_server.token))
    code, out = HC.dispatch(
        cfg, "POST", f"/api/gateway-connections/{cid}/test", {}, {})
    assert code == 200 and out == {
        "ok": True, "baseUrl": status_server.base_url,
        "version": "fixture-version"}, out
    assert status_server.seen == [("/api/status", status_server.token)]
    assert status_server.token not in json.dumps(out)
    after = HC.dispatch(cfg, "GET", "/api/gateway-connections", {}, {})[1]
    assert after == before


# --------------------------------------------------------- HTTP auth
def test_http_gateway_connections_requires_session_token(tmp_path, monkeypatch):
    import urllib.error
    import urllib.request

    from voicebridge.webui import WebUI

    cfg, _home = _cfg(tmp_path, monkeypatch)
    cfg.data["webui"].update(host="127.0.0.1", token="tok123")

    class StubOrch:
        pass

    orch = StubOrch()
    orch.cfg = cfg
    w = WebUI(orchestrator=orch, port=0, state_dir=tmp_path / "state")
    w.start()
    try:
        base = f"http://127.0.0.1:{w._server.server_address[1]}"
        url = f"{base}/agent/api/gateway-connections"
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(url, timeout=5)
        assert ei.value.code == 401
        ei.value.close()
        req = urllib.request.Request(
            url, headers={"X-Qubit-Session-Token": "tok123"})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read())
        assert data["secureTokenStorage"] is True
        assert [c["id"] for c in data["connections"]] == ["local"]
    finally:
        w.stop()
