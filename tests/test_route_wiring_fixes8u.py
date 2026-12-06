"""Focused route-wiring regressions for the isolated dashboard sweep (8U).

Each test pins one defect fixed in ``voicebridge/webui.py`` /
``voicebridge/qubit_compat.py`` against the LIVE listener (or the in-process
dispatcher where the transport is not under test):

1. every ``/agent/`` write (not just ``/agent/api/``) reaches the compat
   dispatcher (POST/PUT/PATCH/DELETE);
2. ``HEAD /agent/api/files/stream`` reaches the real download handler (its
   typed ``path required`` refusal when no path is given), never a bare 404;
3. the SPA e-stop alias ``/agent/api/power`` reaches the one power authority;
4. cron GET and POST read/write the SAME schedules store (no split-brain);
5. the skill/toolset/cron confirmation contracts carry a POPULATED,
   settle-able ``confirmation_id`` and DELETE reads ``confirm`` from body/query.

Hermetic: tmp XDG state only; no network. Security gates stay asserted.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import time

import pytest


def _cfg(tmp_path, monkeypatch, backend: bool = True):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    p = tmp_path / "voice.yaml"
    p.write_text(
        f"logging:\n  jsonl_path: '{state}'\n"
        f"webui:\n  token: test-token\n"
        f"  qubit_backend: {'true' if backend else 'false'}\n")
    return C.Config.load(p), state


class _FakeOrch:
    _route = "local"
    _web_active = 0
    task = type("T", (), {"active": False})()

    def __init__(self, cfg):
        self.cfg = cfg
        self._t0 = time.time()


def _live(tmp_path, monkeypatch, backend: bool = True):
    from voicebridge.webui import WebUI

    cfg, state = _cfg(tmp_path, monkeypatch, backend)
    ui = WebUI(_FakeOrch(cfg), host="127.0.0.1", port=0, state_dir=state)
    ui.start()
    return ui, ui._server.server_address[1]


def _req(port, method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    headers = {"X-Qubit-Session-Token": "test-token"}
    data = json.dumps(body) if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=data, headers=headers)
    resp = conn.getresponse()
    out = (resp.status, resp.read())
    conn.close()
    return out


def _json_body(raw):
    return json.loads(raw.decode("utf-8")) if raw else None


# ------------------------------------------------------------------ defect 1
def test_editable_config_schema_matches_supported_controls(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config"
    try:
        code, raw = _req(port, "GET", route + "/schema?profile=work")
        full = _json_body(raw)["fields"]
        assert code == 200 and "terminal.backend" in full and "dashboard.basic_auth.password_hash" in full
        code, raw = _req(port, "GET", route + "/schema?profile=work&editable=1")
        editable = _json_body(raw)["fields"]
        assert code == 200 and "terminal.backend" not in editable
        assert "dashboard.basic_auth.password_hash" not in editable
        assert editable["agent.coding_context"]["options"] == ["auto", "focus", "on", "off"]
        assert editable["voice.submit_mode"]["options"] == ["direct", "draft"]
        assert editable["voice.voice_chat_mode"]["options"] == ["chained", "gpt-live"]
        assert editable["wake_word.capture"]["options"] == ["auto", "local", "client"]
        assert editable["wake_word.surface"]["options"] == ["auto", "cli", "tui", "gui"]
        assert editable["attachments.storage"]["options"] == ["qubit-home", "workspace"]
        assert editable["lsp.wait_mode"]["options"] == ["document", "full"]
        assert editable["local_runtime.backend"]["options"] == ["auto", "cuda", "vulkan", "metal", "hip", "cpu"]
        assert editable["moa.privacy_filter"]["options"] == ["", "display", "full"]
        assert editable["gateway.service_install_choice"]["options"] == ["", "install", "decline"]
        assert "gateway.multiplex_profiles" in full and "gateway.multiplex_profiles" not in editable
        timeout = editable["auxiliary.compression.no_progress_timeout"]
        assert timeout["type"] == "number" and timeout["nullable"] is True
        key = "auxiliary.compression.no_progress_timeout"
        def save(value):
            return _req(port, "PUT", route + "?profile=work", {"config": {key: value}, "confirm": True})
        assert save(90)[0] == 200
        code, raw = save(0)
        assert code == 403 and _json_body(raw)["code"] == "BAD_CONFIG_VALUE"
        assert save(None)[0] == 200
    finally:
        ui.stop()


def test_config_moa_privacy_filter_can_edit_legacy_boolean(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("moa:\n  privacy_filter: true\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    try:
        code, raw = _req(port, "GET", route)
        assert code == 200 and _json_body(raw)["moa"]["privacy_filter"] == "full"
        for value in ("display", ""):
            code, raw = _req(port, "PUT", route, {
                "config": {"moa.privacy_filter": value}, "confirm": True,
            })
            assert code == 200
            code, raw = _req(port, "GET", route)
            assert code == 200 and _json_body(raw)["moa"]["privacy_filter"] == value
    finally:
        ui.stop()


def test_config_vault_provider_credentials_require_variable_names(tmp_path, monkeypatch):
    import yaml

    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    config_path = home / "config.yaml"
    config_path.write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    bad_name = "fixture contains a space"
    try:
        for key in ("secrets.bitwarden.access_token_env", "secrets.onepassword.service_account_token_env",
                    "vault.onepassword.service_account_token_env"):
            code, raw = _req(port, "PUT", route, {"config": {key: bad_name}})
            assert code == 403 and _json_body(raw)["code"] == "BAD_CONFIG_VALUE"
            assert bad_name not in raw.decode()
            code, raw = _req(port, "PUT", route, {
                "config": {key: "FIXTURE_BOOTSTRAP_VAR"}, "confirm": True,
            })
            assert code == 200 and _json_body(raw)["config"][key] == "[REDACTED]"
            stored = yaml.safe_load(config_path.read_text())
            for segment in key.split("."):
                stored = stored[segment]
            assert stored == "FIXTURE_BOOTSTRAP_VAR"
        assert bad_name not in config_path.read_text()
    finally:
        ui.stop()


def test_config_gateway_service_choice_can_return_to_prompting(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("gateway:\n  service_install_choice: decline\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    key = "gateway.service_install_choice"
    try:
        code, raw = _req(port, "PUT", route, {"config": {key: ""}, "confirm": True})
        assert code == 200 and _json_body(raw)["config"][key] is None
        code, raw = _req(port, "GET", route)
        assert code == 200 and _json_body(raw)["gateway"]["service_install_choice"] is None
        code, raw = _req(port, "PUT", route, {"config": {key: "later"}})
        assert code == 403 and _json_body(raw)["code"] == "BAD_CONFIG_VALUE"
    finally:
        ui.stop()


def test_config_agent_model_guidance_accepts_all_supported_types(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    try:
        for field in ("execution_guidance", "intent_ack_continuation", "tool_use_enforcement"):
            key = "agent." + field
            for value, expected in ((True, True), (["fixture"], ["fixture"]),
                                    ("models: Alpha, Beta", ["Alpha", "Beta"]), ("", "auto")):
                code, raw = _req(port, "PUT", route, {"config": {key: value}, "confirm": True})
                assert code == 200 and _json_body(raw)["config"][key] == expected
            code, raw = _req(port, "PUT", route, {"config": {key: [False, "fixture"]}})
            assert code == 403 and _json_body(raw)["code"] == "BAD_CONFIG_VALUE"
    finally:
        ui.stop()


def test_config_discord_ids_and_action_allowlist_round_trip(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("discord:\n  dm_role_auth_guild: 112233445566778899\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    try:
        code, raw = _req(port, "GET", route)
        assert code == 200 and _json_body(raw)["discord"]["dm_role_auth_guild"] == "112233445566778899"
        for key, value, expected in (("dm_role_auth_guild", "112233445566778901", "112233445566778901"),
                                     ("server_actions", ["list_guilds"], ["list_guilds"]),
                                     ("server_actions", [], []), ("server_actions", None, ""),
                                     ("dm_role_auth_guild", None, "")):
            path = "discord." + key
            code, raw = _req(port, "PUT", route, {"config": {path: value}, "confirm": True})
            assert code == 200 and _json_body(raw)["config"][path] == expected
            code, raw = _req(port, "GET", route)
            assert code == 200 and _json_body(raw)["discord"][key] == expected
        code, raw = _req(port, "PUT", route, {"config": {"discord.dm_role_auth_guild": True}})
        assert code == 403 and _json_body(raw)["code"] == "BAD_CONFIG_VALUE"
    finally:
        ui.stop()


def test_config_computer_use_permissions_accept_supported_modes(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    key = "computer_use.permission_mode"
    try:
        code, raw = _req(port, "PUT", route, {"config": {key: "unsupported"}})
        assert code == 403 and _json_body(raw)["code"] == "BAD_CONFIG_VALUE"
        code, raw = _req(port, "PUT", route, {"config": {key: "bounded"}, "confirm": True})
        assert code == 200 and _json_body(raw)["config"][key] == "bounded"
        code, raw = _req(port, "PUT", route, {"config": {key: ""}, "confirm": True})
        assert code == 200 and _json_body(raw)["config"][key] == "standard"
    finally:
        ui.stop()


def test_wake_input_device_can_change_between_supported_types(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("wake_word:\n  input_device: 2\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    try:
        def save(value):
            return _req(port, "PUT", route, {
                "config": {"wake_word.input_device": value}, "confirm": True,
            })

        assert save("Fixture microphone")[0] == 200
        assert save(3)[0] == 200
        code, raw = save(True)
        assert code == 403 and _json_body(raw)["code"] == "BAD_CONFIG_VALUE"
        assert save("   ")[0] == 200
        code, raw = _req(port, "GET", route)
        assert code == 200 and _json_body(raw)["wake_word"]["input_device"] is None
    finally:
        ui.stop()


def test_config_draft_blocks_a_stale_field_before_staging(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    path = home / "config.yaml"
    path.write_text("agent:\n  max_turns: 30\nbrowser:\n  headed: false\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    route = "/agent/api/config?profile=work"
    try:
        code, raw = _req(port, "GET", route + "&draft=1")
        draft = _json_body(raw)
        assert code == 200 and draft["config"]["agent"]["max_turns"] == 30
        assert "webui.token" not in draft["field_versions"]
        path.write_text("agent:\n  max_turns: 52\nbrowser:\n  headed: false\n")
        code, raw = _req(port, "PUT", route, {
            "config": {"agent": {"max_turns": 41}},
            "field_versions": {"agent.max_turns": draft["field_versions"]["agent.max_turns"]},
        })
        assert code == 409 and _json_body(raw)["code"] == "CONFIG_EDIT_CONFLICT"
        assert not _json_body(raw).get("confirmation_id")
        patch = {
            "config": {"browser": {"headed": True}},
            "field_versions": {"browser.headed": draft["field_versions"]["browser.headed"]},
        }
        code, raw = _req(port, "PUT", route, patch)
        assert code == 409 and _json_body(raw)["code"] == "CONFIRM_REQUIRED"
        code, raw = _req(port, "PUT", route, {**patch, "confirmation_id": _json_body(raw)["confirmation_id"]})
        assert code == 200 and _json_body(raw)["ok"]
        record = _json_body(_req(port, "GET", route)[1])
        assert record["agent"]["max_turns"] == 52 and record["browser"]["headed"] is True
    finally:
        ui.stop()


def test_all_agent_writes_reach_compat_not_bare_404(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        # POST /agent/auth/logout is registered in qubit_compat; before the fix
        # only /agent/api/ was routed and this was a bare 404.
        st, raw = _req(port, "POST", "/agent/auth/logout", {})
        assert st == 200, (st, raw[:200])
        assert _json_body(raw)["ok"] is True

        # The other fork-declared /agent/auth/* writes now reach their handlers
        # too (typed envelopes, never a bare 404).
        st, raw = _req(port, "POST", "/agent/auth/password-login", {})
        assert st == 401 and _json_body(raw)["code"] == "AUTH_INVALID_CREDENTIALS"
        st, raw = _req(port, "POST", "/agent/auth/native/token", {})
        assert st == 400 and _json_body(raw)["code"] == "AUTH_MISSING_CODE"
        st, raw = _req(port, "POST", "/agent/auth/native/refresh", {})
        assert st == 400 and _json_body(raw)["code"] == "AUTH_MISSING_REFRESH"

        # PUT /agent/... reaches the compat handler (typed refusal, not 404).
        st, raw = _req(port, "PUT", "/agent/api/profiles/ghost/description",
                       {"description": "x"})
        assert st not in (404,) and b"not found" not in raw, (st, raw[:200])

        # PATCH reaches the rename handler, which reports a missing profile.
        # Its typed 404 distinguishes this from an unmatched route.
        st, raw = _req(port, "PATCH", "/agent/api/profiles/ghost", {"name": "y"})
        assert st == 404 and _json_body(raw)["code"] == "PROFILE_NOT_FOUND", (st, raw[:200])

        # DELETE /agent/... reaches the compat cron handler.
        st, raw = _req(port, "DELETE", "/agent/api/cron/jobs/999")
        assert st not in (404,) and b"not found" not in raw, (st, raw[:200])
    finally:
        ui.stop()


# ------------------------------------------------------------------ defect 2
def test_head_agent_route_returns_typed_gate_no_body(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        # D5: /api/files/stream is a real brokered binary download now, so a
        # request with no ``path`` is a typed 400 (never a bare 404); HEAD
        # carries headers only.
        st, raw = _req(port, "HEAD", "/agent/api/files/stream")
        assert st == 400, (st, raw[:200])
        assert raw == b"", raw[:200]  # HEAD carries headers only
        st, raw = _req(port, "GET", "/agent/api/files/stream")
        assert st == 400 and _json_body(raw)["code"] == "MALFORMED"
    finally:
        ui.stop()


# ------------------------------------------------------------------ defect 3
def test_spa_power_alias_is_the_same_estop_authority(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        # Confirm-gated: without confirmation the latch is NOT engaged.
        st, raw = _req(port, "POST", "/agent/api/power", {"action": "reset"})
        out = _json_body(raw)
        assert st == 200 and out["state"] == "denied"
        assert out["code"] == "CONFIRMATION_REQUIRED", out

        # Latched through the SPA alias.
        st, raw = _req(port, "POST", "/agent/api/power",
                       {"action": "emergency-stop", "confirmed": True})
        assert st == 200 and _json_body(raw)["state"] == "OK", raw[:200]

        # The one e-stop authority now refuses a mutating compat route. The
        # compat confirm gate is the single mutation gate and emits
        # EMERGENCY_STOP (dashboard_ops uses ESTOP_LATCHED only on its own
        # registry lane); both are the same latched e-stop authority.
        st, raw = _req(port, "POST", "/agent/api/skills",
                       {"name": "x", "content": "# x", "license": "MIT"})
        assert st == 403 and _json_body(raw)["code"] == "EMERGENCY_STOP", raw[:200]

        # Lifted through the SAME alias; mutations resume.
        st, raw = _req(port, "POST", "/agent/api/power",
                       {"action": "reset", "confirmed": True})
        assert st == 200 and _json_body(raw)["state"] == "OK", raw[:200]

        # Read path is served by the compat handler, not a bare 404.
        st, raw = _req(port, "GET", "/agent/api/power")
        assert st == 200 and _json_body(raw)["state"] == "OK", raw[:200]
    finally:
        ui.stop()


# ------------------------------------------------------------------ defect 4
def test_cron_read_and_write_share_one_store(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        st, raw = _req(port, "POST", "/agent/api/cron/jobs",
                       {"confirm": True, "name": "sweep-job", "prompt": "do x",
                        "when": "every 60 minutes"})
        assert st == 200, (st, raw[:200])

        # Before the fix GET was fork-proxied and returned [] while the create
        # landed in voicebridge.schedules. The read now observes the write.
        st, raw = _req(port, "GET", "/agent/api/cron/jobs")
        assert st == 200, (st, raw[:200])
        jobs = _json_body(raw)
        assert isinstance(jobs, list) and len(jobs) == 1, jobs
        assert jobs[0]["name"] == "sweep-job", jobs[0]
    finally:
        ui.stop()


# ------------------------------------------------------------------ defect 5
def test_skill_create_confirm_contract_is_settleable(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        st, raw = _req(port, "POST", "/agent/api/skills",
                       {"name": "demo",
                        "content": "---\nname: demo\ndescription: demo skill\n---\n# Demo\n",
                        "license": "MIT"})
        out = _json_body(raw)
        assert st == 409 and out["code"] == "CONFIRM_REQUIRED", (st, out)
        assert out["confirmation_id"], out  # populated, not ""

        st, raw = _req(port, "POST", "/agent/api/ops/confirm",
                       {"confirmation_id": out["confirmation_id"]})
        done = _json_body(raw)
        assert st == 200 and done["state"] == "executed", (st, done)

        st, raw = _req(port, "GET", "/agent/api/skills")
        names = [s["name"] for s in _json_body(raw)]
        assert "demo" in names, names
    finally:
        ui.stop()


def test_skill_hub_install_confirm_contract_is_settleable(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        man = tmp_path / "local-skill.json"
        man.write_text(json.dumps({
            "skill_id": "local-tool", "name": "local-tool",
            "version": "1.0.0", "description": "reviewed",
            "source": "qubit-local", "revision": "1", "license": "MIT",
            "content_hash": hashlib.sha256(b"# tool\n").hexdigest(),
            "capabilities": ["skill.demo"], "scopes": ["skill:read"],
            "tier": "reversible", "rollback": "remove the skill"}))
        st, raw = _req(port, "POST", "/agent/api/skills/hub/install",
                       {"identifier": str(man)})
        out = _json_body(raw)
        assert st == 409 and out["code"] == "CONFIRM_REQUIRED", (st, out)
        assert out["confirmation_id"], out

        st, raw = _req(port, "POST", "/agent/api/ops/confirm",
                       {"confirmation_id": out["confirmation_id"]})
        done = _json_body(raw)
        assert st == 200 and done["state"] == "executed", (st, done)
        assert done["skill_id"] == "local-tool", done
    finally:
        ui.stop()


def test_toolset_toggle_confirm_contract_persists(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        st, raw = _req(port, "PUT", "/agent/api/tools/toolsets/web",
                       {"enabled": False})
        out = _json_body(raw)
        assert st == 409 and out["code"] == "CONFIRM_REQUIRED", (st, out)
        assert out["confirmation_id"], out

        st, raw = _req(port, "POST", "/agent/api/ops/confirm",
                       {"confirmation_id": out["confirmation_id"]})
        done = _json_body(raw)
        assert st == 200 and done["state"] == "executed", (st, done)
        assert done["enabled"] is False, done

        # The read path shows the persisted state (was a hard-coded True no-op).
        st, raw = _req(port, "GET", "/agent/api/tools/toolsets")
        rows = {r["name"]: r["enabled"] for r in _json_body(raw)}
        assert rows.get("web") is False, rows
    finally:
        ui.stop()


def test_cron_delete_reads_confirm_from_query_and_body(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        def _create(name):
            st, raw = _req(port, "POST", "/agent/api/cron/jobs",
                           {"confirm": True, "name": name, "prompt": "p",
                            "when": "every 60 minutes"})
            assert st == 200, (st, raw[:200])
            return _json_body(raw)["id"]

        # Query-string settle.
        jid = _create("delete-query")
        st, raw = _req(port, "DELETE", f"/agent/api/cron/jobs/{jid}?confirm=true")
        assert st == 200 and _json_body(raw)["ok"] is True, (st, raw[:200])

        # JSON-body settle (the body must be parsed for DELETE).
        jid = _create("delete-body")
        st, raw = _req(port, "DELETE", f"/agent/api/cron/jobs/{jid}",
                       {"confirm": True})
        assert st == 200 and _json_body(raw)["ok"] is True, (st, raw[:200])

        st, raw = _req(port, "GET", "/agent/api/cron/jobs")
        assert _json_body(raw) == [], _json_body(raw)
    finally:
        ui.stop()


# ----------------------------------------------------------- gates stay on
def test_security_gates_are_unchanged(tmp_path, monkeypatch):
    ui, port = _live(tmp_path, monkeypatch)
    try:
        st, raw = _req(port, "GET", "/agent/api/config/raw")
        assert st == 403 and _json_body(raw)["code"] == "SECRET_NEVER_SERVED"

        # Unauthenticated /agent writes still 401.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        conn.request("POST", "/agent/auth/logout", body=b"{}",
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        assert resp.status == 401, resp.status
        resp.read()
        conn.close()
    finally:
        ui.stop()


def test_named_settings_and_keys_round_trip_over_http(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    (root / "config.yaml").write_text("agent:\n  max_turns: 10\n")
    (home / "config.yaml").write_text("agent:\n  max_turns: 20\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)

    def request(method, path, body=None):
        status, raw = _req(port, method, "/agent/api/" + path, body)
        return status, _json_body(raw)

    try:
        scoped = "config?profile=work"
        code, row = request("GET", scoped)
        assert code == 200 and row["agent"]["max_turns"] == 20
        patch = {"config": {"agent": {"max_turns": 30}}}
        code, staged = request("PUT", scoped, patch)
        assert code == 409 and staged["confirmation_id"]
        code, done = request("PUT", scoped, {**patch, "confirmation_id": staged["confirmation_id"]})
        assert code == 200 and done["applied_to_home"], done
        code, scoped_config = request("GET", scoped)
        assert code == 200 and scoped_config["agent"]["max_turns"] == 30
        assert request("GET", "config?profile=default")[1]["agent"]["max_turns"] == 10

        keys = "env?profile=work"
        raw_key = {"key": "LOCAL_FIXTURE_CUSTOM", "value": "fixture-only value", "confirm": True}
        code, status = request("PUT", keys, raw_key)
        assert code == 200 and "fixture-only value" not in str(status)
        code, scoped_keys = request("GET", keys)
        assert code == 200 and scoped_keys["LOCAL_FIXTURE_CUSTOM"]["is_set"]
        assert "fixture-only value" not in str(scoped_keys)
        assert "LOCAL_FIXTURE_CUSTOM" not in request("GET", "env?profile=default")[1]
        code, _ = request("DELETE", keys, {"key": "LOCAL_FIXTURE_CUSTOM", "confirm": True})
        assert code == 200
        assert "LOCAL_FIXTURE_CUSTOM" not in request("GET", keys)[1]
    finally:
        ui.stop()


def test_named_config_save_waits_for_the_profile_writer_lock(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event

    from filelock import FileLock

    from voicebridge import qubit_compat

    root = tmp_path / "runtime"
    home = root / "profiles" / "work"
    home.mkdir(parents=True)
    config_path = home / "config.yaml"
    config_path.write_text("agent:\n  max_turns: 20\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    save_started = Event()
    original_save = qubit_compat._save_scoped_config

    def observe_save(home, values, revision=None):
        save_started.set()
        return original_save(home, values, revision)

    monkeypatch.setattr(qubit_compat, "_save_scoped_config", observe_save)
    path = "/agent/api/config?profile=work"
    patch = {"config": {"browser": {"headed": True}}}
    try:
        code, pending = _req(port, "PUT", path, patch)
        assert code == 409
        confirmed = {**patch, "confirmation_id": _json_body(pending)["confirmation_id"]}
        with ThreadPoolExecutor(max_workers=1) as pool:
            with FileLock(home / "config.yaml.lock"):
                pending_save = pool.submit(_req, port, "PUT", path, confirmed)
                assert save_started.wait(5)
                with pytest.raises(TimeoutError):
                    pending_save.result(timeout=0.2)
                config_path.write_text("agent:\n  max_turns: 41\n")
            code, response = pending_save.result(timeout=10)
        assert code == 200 and _json_body(response)["applied_to_home"]
        code, response = _req(port, "GET", path)
        stored = _json_body(response)
        assert code == 200 and stored["browser"]["headed"] is True
        assert stored["agent"]["max_turns"] == 41
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_context_override_sets_and_clears_native_model_key(tmp_path, monkeypatch, profile):
    import yaml

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    config_path = home / "config.yaml"
    model = {"default": "fixture-model", "provider": "custom", "base_url": "http://127.0.0.1:1/v1"}
    config_path.write_text(yaml.safe_dump({"model": model}))
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        for value in (32768, 0):
            patch = {"config": {"model_context_length": value}}
            code, pending = _req(port, "PUT", path, patch)
            assert code == 409
            code, result = _req(
                port, "PUT", path, {**patch, "confirmation_id": _json_body(pending)["confirmation_id"]},
            )
            assert code == 200 and _json_body(result)["applied_to_home"]
            code, saved = _req(port, "GET", path)
            assert code == 200 and _json_body(saved)["model_context_length"] == value
            stored = yaml.safe_load(config_path.read_text())
            expected = {**model, "context_length": value} if value else model
            assert stored["model"] == expected
            assert "model_context_length" not in stored
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_model_edit_preserves_the_native_route(tmp_path, monkeypatch, profile):
    import yaml

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    config_path = home / "config.yaml"
    model = {
        "default": "fixture-model",
        "provider": "custom",
        "base_url": "${QUBIT_MODEL_TEST_ENDPOINT}",
        "context_length": 32768,
        "api_mode": "chat_completions",
    }
    config_path.write_text(yaml.safe_dump({"model": model}))
    monkeypatch.setenv("QUBIT_HOME", str(root))
    monkeypatch.setenv("QUBIT_MODEL_TEST_ENDPOINT", "http://127.0.0.1:1/v1")
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    patch = {"config": {"model": "fixture-next"}}
    try:
        code, pending = _req(port, "PUT", path, patch)
        assert code == 409
        code, result = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(pending)["confirmation_id"]},
        )
        assert code == 200 and _json_body(result)["applied_to_home"]
        assert yaml.safe_load(config_path.read_text())["model"] == {**model, "default": "fixture-next"}
        code, result = _req(port, "GET", path)
        assert code == 200 and _json_body(result)["model"] == "fixture-next"
        assert _json_body(result)["model_context_length"] == 32768
        config_path.write_text(yaml.safe_dump({
            "model": {**model, "default": "fixture-from-cli", "context_length": 65536},
        }))
        code, result = _req(port, "GET", path)
        assert code == 200 and _json_body(result)["model"] == "fixture-from-cli"
        assert _json_body(result)["model_context_length"] == 65536
        code, pending = _req(port, "PUT", path, patch)
        assert code == 409 and _json_body(pending)["code"] == "CONFIRM_REQUIRED"
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_voice_shortcut_round_trips_without_exposing_credentials(tmp_path, monkeypatch, profile):
    import yaml

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    config = home / "config.yaml"
    secret = "sk-qubit-fixture-abcdefghijklmnopqrstuvwxyz"
    config.write_text(yaml.safe_dump({
        "voice": {"record_key": "ctrl+b"},
        "auxiliary": {"vision": {"api_key": secret}},
    }))
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        code, response = _req(port, "GET", path)
        assert code == 200 and _json_body(response)["voice"]["record_key"] == "ctrl+b"
        assert secret.encode() not in response
        patch = {"config": {"voice": {"record_key": "alt+space"}}}
        code, response = _req(port, "PUT", path, patch)
        assert code == 409
        code, response = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
        )
        assert code == 200 and _json_body(response)["applied_to_home"]
        code, response = _req(port, "GET", path)
        assert code == 200 and _json_body(response)["voice"]["record_key"] == "alt+space"
        assert secret.encode() not in response
        code, response = _req(port, "PUT", path, {"config": {"voice": {"record_key": secret}}})
        assert code == 403 and _json_body(response)["code"] == "SECRET_WRITE_REFUSED"
        assert secret.encode() not in response
        assert yaml.safe_load(config.read_text())["voice"]["record_key"] == "alt+space"
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_proxy_dropdown_preserves_source_labels_and_masks_key(tmp_path, monkeypatch, profile):
    from voicebridge.webui import _redact_settings_response

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    secret = "sk-qubit-fixture-abcdefghijklmnopqrstuvwxyz"
    (home / "config.yaml").write_text(
        f"proxy:\n  credential_source: env\n  upstream_api_key: {secret}\n",
    )
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        code, response = _req(port, "GET", path)
        assert code == 200 and _json_body(response)["proxy"]["credential_source"] == "env"
        assert secret.encode() not in response
        patch = {"config": {"proxy": {"credential_source": "bitwarden"}}}
        code, response = _req(port, "PUT", path, patch)
        assert code == 409
        code, response = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
        )
        assert code == 200 and _json_body(response)["applied_to_home"]
        code, response = _req(port, "GET", path)
        assert code == 200 and _json_body(response)["proxy"]["credential_source"] == "bitwarden"
        assert secret.encode() not in response
        assert _redact_settings_response({"proxy": {"credential_source": secret}}) == {
            "proxy": {"credential_source": "[REDACTED]"},
        }
    finally:
        ui.stop()


def test_default_config_can_save_native_values_equal_to_bridge_defaults(tmp_path, monkeypatch):
    root = tmp_path / "runtime"
    root.mkdir()
    (root / "config.yaml").write_text("tts:\n  provider: edge\n  openai:\n    voice: alloy\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = "/agent/api/config?profile=default"
    patch = {"config": {"tts": {"provider": "piper", "openai": {"voice": "nova"}}}}
    try:
        code, response = _req(port, "GET", path)
        assert code == 200
        assert _json_body(response)["tts"]["provider"] == "edge"
        assert _json_body(response)["tts"]["openai"]["voice"] == "alloy"
        code, response = _req(port, "PUT", path, patch)
        assert code == 409
        code, response = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
        )
        assert code == 200 and _json_body(response)["count"] == 2
        code, response = _req(port, "GET", path)
        assert code == 200
        assert _json_body(response)["tts"]["provider"] == "piper"
        assert _json_body(response)["tts"]["openai"]["voice"] == "nova"
        code, response = _req(port, "PUT", path, patch)
        assert code == 403 and _json_body(response)["code"] == "CONFIG_NO_FIELDS"
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_detection_ports_validate_before_confirmation(tmp_path, monkeypatch, profile):
    import yaml

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    config = home / "config.yaml"
    config.write_text("local_runtime:\n  detect_ports: [18080]\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        for value in (["not-a-port"], [True], [1.5], [0], [65536], "18081"):
            code, response = _req(port, "PUT", path, {"config": {"local_runtime": {"detect_ports": value}}})
            assert code == 403 and _json_body(response)["code"] == "BAD_CONFIG_TYPE"
        assert yaml.safe_load(config.read_text())["local_runtime"]["detect_ports"] == [18080]
        patch = {"config": {"local_runtime": {"detect_ports": ["18081", 18082]}}}
        code, response = _req(port, "PUT", path, patch)
        assert code == 409
        code, response = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
        )
        assert code == 200 and _json_body(response)["applied_to_home"]
        code, response = _req(port, "GET", path)
        assert code == 200 and _json_body(response)["local_runtime"]["detect_ports"] == [18081, 18082]
        assert yaml.safe_load(config.read_text())["local_runtime"]["detect_ports"] == [18081, 18082]
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_first_moa_preset_edit_preserves_sibling_fields(tmp_path, monkeypatch, profile):
    import yaml
    from qubit_cli.config import DEFAULT_CONFIG

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    config = home / "config.yaml"
    config.write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    refs = [{"provider": "openrouter", "model": "openai/gpt-4o-mini"}]
    patch = {"config": {"moa": {"presets": {"default": {"reference_models": refs}}}}}
    try:
        code, response = _req(port, "PUT", path, patch)
        assert code == 409
        code, response = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
        )
        assert code == 200 and _json_body(response)["applied_to_home"]
        code, response = _req(port, "GET", path)
        expected = {**DEFAULT_CONFIG["moa"]["presets"]["default"], "reference_models": refs}
        assert code == 200 and _json_body(response)["moa"]["presets"]["default"] == expected
        assert yaml.safe_load(config.read_text())["moa"]["presets"]["default"] == expected
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_auxiliary_reasoning_validates_before_confirmation(tmp_path, monkeypatch, profile):
    import yaml

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    config = home / "config.yaml"
    config.write_text("auxiliary:\n  vision:\n    reasoning_effort: low\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        invalid = {"config": {"auxiliary": {"vision": {"reasoning_effort": "hgih"}}}}
        code, response = _req(port, "PUT", path, invalid)
        denied = _json_body(response)
        assert code == 403 and denied["code"] == "BAD_CONFIG_VALUE"
        assert "confirmation_id" not in denied
        assert yaml.safe_load(config.read_text())["auxiliary"]["vision"]["reasoning_effort"] == "low"
        for effort in ("high", "none", ""):
            patch = {"config": {"auxiliary": {"vision": {"reasoning_effort": effort}}}}
            code, response = _req(port, "PUT", path, patch)
            assert code == 409
            code, response = _req(
                port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
            )
            assert code == 200 and _json_body(response)["applied_to_home"]
            code, response = _req(port, "GET", path)
            assert code == 200 and _json_body(response)["auxiliary"]["vision"]["reasoning_effort"] == effort
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_cron_worker_limit_validates_and_can_be_cleared(tmp_path, monkeypatch, profile):
    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("cron:\n  max_parallel_jobs: 3\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        for value in (-1, "-1", True, 1.5, "2.5"):
            code, response = _req(port, "PUT", path, {"config": {"cron": {"max_parallel_jobs": value}}})
            assert code == 403 and _json_body(response)["code"] == "BAD_CONFIG_VALUE"
            assert "confirmation_id" not in _json_body(response)
        for value, expected in (("4", 4), (0, 0), ("", None)):
            patch = {"config": {"cron": {"max_parallel_jobs": value}}}
            code, response = _req(port, "PUT", path, patch)
            assert code == 409
            code, response = _req(
                port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
            )
            assert code == 200 and _json_body(response)["applied_to_home"]
            code, response = _req(port, "GET", path)
            assert code == 200 and _json_body(response)["cron"]["max_parallel_jobs"] == expected
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_rejects_unparseable_agent_turn_limits(tmp_path, monkeypatch, profile):
    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("agent:\n  max_turns: 32\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        for value in ("1e309", "+inf", "misspelled", True):
            code, response = _req(port, "PUT", path, {"config": {"agent": {"max_turns": value}}})
            denied = _json_body(response)
            assert code == 403 and denied["code"] == "BAD_CONFIG_VALUE"
            assert "confirmation_id" not in denied
        for value in ("unlimited", 24):
            patch = {"config": {"agent": {"max_turns": value}}}
            code, response = _req(port, "PUT", path, patch)
            assert code == 409
            code, response = _req(
                port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
            )
            assert code == 200 and _json_body(response)["applied_to_home"]
            code, response = _req(port, "GET", path)
            assert code == 200 and _json_body(response)["agent"]["max_turns"] == value
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_resource_attributes_save_literal_keys(tmp_path, monkeypatch, profile):
    import yaml

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    config_path = home / "config.yaml"
    config_path.write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    attrs = {"deployment.environment.name": "qubit-fixture", "service.name": "qubit-test"}
    patch = {"config": {"monitoring": {"gateway_health_export": {"resource_attributes": attrs}}}}
    try:
        code, response = _req(port, "PUT", path, patch)
        assert code == 409
        code, response = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
        )
        assert code == 200 and _json_body(response)["applied_to_home"]
        code, response = _req(port, "GET", path)
        assert code == 200
        assert _json_body(response)["monitoring"]["gateway_health_export"]["resource_attributes"] == attrs
        stored = yaml.safe_load(config_path.read_text())
        assert stored["monitoring"]["gateway_health_export"]["resource_attributes"] == attrs
        from agent.monitoring.otlp_exporter import _runtime_resource_attributes

        stored["monitoring"]["install_id"] = "fixture-install"
        effective = _runtime_resource_attributes(stored, telemetry_scope="gateway_health")
        assert {key: effective[key] for key in attrs} == attrs
    finally:
        ui.stop()


@pytest.mark.parametrize("profile", ["default", "work"])
def test_config_desktop_password_store_displays_selector_without_revealing_secrets(tmp_path, monkeypatch, profile):
    from voicebridge.webui import _redact_settings_response

    root = tmp_path / "runtime"
    home = root if profile == "default" else root / "profiles" / profile
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("desktop:\n  password_store: auto\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    ui, port = _live(tmp_path, monkeypatch)
    path = f"/agent/api/config?profile={profile}"
    try:
        code, response = _req(port, "GET", path)
        assert code == 200 and _json_body(response)["desktop"]["password_store"] == "auto"
        patch = {"config": {"desktop": {"password_store": "gnome-libsecret"}}}
        code, response = _req(port, "PUT", path, patch)
        assert code == 409
        code, response = _req(
            port, "PUT", path, {**patch, "confirmation_id": _json_body(response)["confirmation_id"]},
        )
        assert code == 200 and _json_body(response)["applied_to_home"]
        code, response = _req(port, "GET", path)
        assert code == 200 and _json_body(response)["desktop"]["password_store"] == "gnome-libsecret"
        assert _redact_settings_response({"desktop": {"password_store": "arbitrary-opaque-value", "password": "basic"}}) == {
            "desktop": {"password_store": "[REDACTED]", "password": "[REDACTED]"},
        }
    finally:
        ui.stop()


def test_profile_gateway_and_log_reads_over_http(tmp_path, monkeypatch):
    from voicebridge import gateway_supervisor as GS
    from voicebridge import qubit_runtime

    root = tmp_path / "runtime"
    work = root / "profiles" / "work"
    shared = root / "profiles" / "shared"
    for home in (work, shared):
        (home / "logs").mkdir(parents=True)
        (home / "config.yaml").write_text("{}\n")
        (home / "logs" / "gateway.log").write_text(f"{home.name} log fixture\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from gateway import status as native_status
    from qubit_cli import web_server_gateway as native_routing

    monkeypatch.setattr(native_status, "multiplexer_liveness_for_profile",
                        lambda home: (77, {}) if home == shared else None)
    monkeypatch.setattr(native_routing, "_has_own_gateway", lambda _home: False)
    monkeypatch.setattr(GS, "status", lambda cfg, *, unit_override="", home=None:
                        {"state": "OK", "service_unit": unit_override,
                         "running": True, "available": True, "pid": 31})
    requests = []

    def fake_control(_cfg, action, *, confirmed, actor, unit_override="", home=None):
        requests.append((action, confirmed, unit_override, home))
        if not confirmed:
            return {"ok": False, "code": GS.CONFIRM_CODE, "state": "CONFIRM_REQUIRED"}
        return {"ok": True, "state": "RESTARTING"}

    monkeypatch.setattr(GS, "control", fake_control)
    ui, port = _live(tmp_path, monkeypatch)
    try:
        status, body = _req(port, "GET", "/agent/api/gateway?profile=work")
        assert status == 200 and _json_body(body)["process"]["service_unit"] == "qubit-gateway-work.service"
        status, body = _req(port, "GET", "/agent/api/gateway?profile=shared")
        assert status == 200 and _json_body(body)["process"]["pid"] == 77
        status, _ = _req(port, "POST", "/agent/api/gateway/restart?profile=shared", {"confirm": True})
        assert status == 503 and requests == []
        route = "/agent/api/gateway/restart?profile=work"
        assert _req(port, "POST", route, {"confirm": "false"})[0] == 409
        assert _req(port, "POST", route, {"confirm": True})[0] == 200
        assert requests == [
            ("restart", False, "qubit-gateway-work.service", work),
            ("restart", True, "qubit-gateway-work.service", work),
        ]
        status, body = _req(port, "GET", "/agent/api/logs?file=gateway&profile=work")
        assert status == 200 and _json_body(body)["lines"] == ["work log fixture\n"]
        status, body = _req(port, "GET", "/agent/api/logs?file=gateway&profile=shared")
        assert status == 200 and _json_body(body)["lines"] == ["shared log fixture\n"]
    finally:
        ui.stop()


def test_named_gateway_host_owns_controls_for_default_listener(tmp_path, monkeypatch):
    from voicebridge import gateway_supervisor as GS
    from voicebridge import qubit_runtime

    root = tmp_path / "runtime"
    host = root / "profiles" / "work"
    for home in (root, host):
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from gateway import host_topology
    from qubit_cli import web_server_gateway

    topology = host_topology.HostGatewayTopology(77, ("default", "work"), "host_record", host)
    monkeypatch.setattr(host_topology, "host_gateway_topology", lambda: topology)
    monkeypatch.setattr(web_server_gateway, "_has_own_gateway", lambda _home: False)
    requests = []

    def fake_status(_cfg, *, unit_override="", home=None):
        requests.append(("status", unit_override, home))
        return {"state": "OK", "service_unit": unit_override,
                "running": True, "available": True, "pid": 77}

    def fake_control(_cfg, action, *, confirmed, actor, unit_override="", home=None):
        requests.append((action, unit_override, home))
        assert confirmed
        return {"ok": True, "state": "RESTARTING"}

    monkeypatch.setattr(GS, "status", fake_status)
    monkeypatch.setattr(GS, "control", fake_control)
    ui, port = _live(tmp_path, monkeypatch)
    try:
        for selected in ("", "?profile=default"):
            status, body = _req(port, "GET", "/agent/api/gateway" + selected)
            assert status == 200 and _json_body(body)["process"]["shared"] is True
            assert _json_body(body)["process"]["pid"] == 77
            status, _ = _req(port, "POST", "/agent/api/gateway/restart" + selected, {"confirm": True})
            assert status == 503
        assert requests == []
        status, body = _req(port, "GET", "/agent/api/gateway?profile=work")
        assert status == 200 and _json_body(body)["supervision"] == ""
        status, _ = _req(port, "POST", "/agent/api/gateway/restart?profile=work", {"confirm": True})
        assert status == 200
        assert requests == [
            ("status", "qubit-gateway-work.service", host),
            ("restart", "qubit-gateway-work.service", host),
        ]
    finally:
        ui.stop()


def test_profile_mcp_and_skills_over_http(tmp_path, monkeypatch):
    import yaml

    root = tmp_path / "runtime"
    work = root / "profiles" / "work"
    work.mkdir(parents=True)
    for home in (root, work):
        (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))

    ui, port = _live(tmp_path, monkeypatch)

    def request(method, path, payload=None):
        status, raw = _req(port, method, f"/agent/api/{path}", payload)
        return status, _json_body(raw)

    def approve(staged, sensitive=None):
        status, body = staged
        assert status == 409 and body["confirmation_id"], body
        payload = {"confirmation_id": body["confirmation_id"]}
        if sensitive is not None:
            payload["sensitive"] = sensitive
        status, body = request("POST", "ops/confirm", payload)
        assert status == 200 and body.get("state") == "executed", body

    try:
        mcp = "mcp/servers?profile=work"
        endpoint = "http://127.0.0.1:9/fixture"
        server = {"name": "fixture-mcp", "transport": "http", "url": endpoint,
                  "enabled": False}
        approve(request("POST", mcp, server), sensitive={"profile": "default"})
        assert request("GET", mcp)[1]["servers"][0]["url"] == endpoint
        original = yaml.safe_load((work / "config.yaml").read_text())
        original["mcp_servers"]["fixture-mcp"]["timeout"] = 23
        (work / "config.yaml").write_text(yaml.safe_dump(original))
        new_endpoint = f"{endpoint}-updated"
        assert request("PUT", mcp, {"name": "fixture-mcp", "url": new_endpoint,
                                    "confirm": True})[0] == 200
        native = yaml.safe_load((work / "config.yaml").read_text())["mcp_servers"]["fixture-mcp"]
        assert native["url"] == new_endpoint
        assert native["timeout"] == 23 and native["enabled"] is False
        assert request("GET", "mcp/servers?profile=default")[1]["servers"] == []

        name = "audit-profile-local-fixture"
        skill = f"---\nname: {name}\ndescription: Local test fixture\n---\n\nRead a sample note.\n"
        approve(request("POST", "skills?profile=work", {"name": name, "content": skill}))
        assert any(row["name"] == name for row in request("GET", "skills?profile=work")[1])
        assert all(row["name"] != name for row in request("GET", "skills?profile=default")[1])
        content_path = f"skills/content?profile=work&name={name}"
        assert request("GET", content_path)[1]["content"] == skill
        edited = skill.replace("Read", "Review")
        assert request("PUT", content_path, {"name": name, "content": edited,
                                              "confirm": True})[0] == 200
        assert request("GET", content_path)[1]["content"] == edited
        approve(request("PUT", "skills/toggle?profile=work", {"name": name, "enabled": False}))
        assert name in yaml.safe_load((work / "config.yaml").read_text())["skills"]["disabled"]
        assert yaml.safe_load((root / "config.yaml").read_text()) == {}
        assert request("DELETE", "skills?profile=work", {"name": name, "confirm": True})[0] == 200
        assert request("GET", content_path)[0] == 404
    finally:
        ui.stop()


def test_sessions_history_and_confirmations_follow_the_owning_profile(tmp_path, monkeypatch):
    from voicebridge import qubit_runtime

    root = tmp_path / "runtime"
    work = root / "profiles" / "work"
    work.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from qubit_state import SessionDB

    for home in (root, work):
        (home / "config.yaml").write_text("{}\n")
        db = SessionDB(home / "state.db")
        try:
            db.create_session("same-id", "cli", display_name=home.name)
            db.append_message("same-id", "user", f"message for {home.name}")
            db.create_session("empty-id", "cli")
            db.end_session("empty-id", "done")
            db.create_session("bulk-id", "cli")
            db.append_message("bulk-id", "user", f"bulk record for {home.name}")
            if home == work:
                db.create_session("work-child", "cli", parent_session_id="same-id")
        finally:
            db.close()

    ui, port = _live(tmp_path, monkeypatch)

    def request(method, path, body=None):
        code, raw = _req(port, method, f"/agent/api/{path}", body)
        return code, _json_body(raw)

    try:
        code, named = request("GET", "sessions?profile=work")
        assert code == 200
        assert named["sessions"] and {r["profile"] for r in named["sessions"]} == {"work"}
        assert "empty-id" in {r["id"] for r in named["sessions"]}
        assert request("GET", "sessions/same-id/messages?profile=work")[1]["messages"][0]["content"] == "message for work"
        assert request("GET", "sessions/same-id/export?profile=work")[1]["messages"][0]["content"] == "message for work"
        assert request("GET", "sessions/same-id/latest-descendant?profile=work")[1]["session_id"] == "work-child"
        assert request("GET", "sessions/same-id/latest-descendant?profile=current")[1]["session_id"] == "same-id"
        assert request("PATCH", "sessions/same-id?profile=current", {"profile": "work", "name": "conflict"})[0] == 400
        assert request("PATCH", "sessions/same-id", {"profile": "work", "name": "Renamed"})[0] == 200
        assert request("GET", "sessions/same-id?profile=work")[1]["title"] == "Renamed"
        assert request("GET", "sessions/same-id?profile=current")[1]["title"] == "runtime"

        assert request("GET", "sessions/empty/count?profile=work")[1]["count"] == 1
        code, pending = request("DELETE", "sessions/empty?profile=work")
        assert code == 409 and pending["confirmation_id"]
        code, result = request("POST", "ops/confirm", {
            "confirmation_id": pending["confirmation_id"], "sensitive": {"profile": "current"},
        })
        assert code == 200 and result["state"] == "executed", result
        assert request("GET", "sessions/empty/count?profile=work")[1]["count"] == 0
        assert request("GET", "sessions/empty/count?profile=current")[1]["count"] == 1

        code, pending = request("DELETE", "sessions/same-id?profile=work")
        assert code == 409 and pending["confirmation_id"]
        cid = pending["confirmation_id"]
        assert request("DELETE", f"sessions/same-id?profile=current&confirmation_id={cid}&confirm=true")[0] == 409
        assert request("DELETE", f"sessions/bulk-id?profile=work&confirmation_id={cid}&confirm=true")[0] == 409
        code, result = request("POST", "ops/confirm", {
            "confirmation_id": cid, "sensitive": {"profile": "current", "id": "bulk-id"},
        })
        assert code == 200 and result["state"] == "executed", result
        assert request("GET", "sessions/same-id?profile=work")[0] == 404
        assert request("GET", "sessions/same-id?profile=current")[0] == 200
        assert request("PATCH", "qubit/chat/sessions/same-id?profile=work", {"archived": False})[0] == 200
        assert request("GET", "sessions/same-id?profile=work")[0] == 200
        assert request("DELETE", f"sessions/same-id?profile=work&confirmation_id={cid}&confirm=true")[0] == 409
        assert request("GET", "sessions/same-id?profile=work")[0] == 200

        code, pending = request("POST", "sessions/bulk-delete", {"profile": "work", "ids": ["bulk-id"]})
        assert code == 409 and pending["confirmation_id"]
        code, out = request("POST", "sessions/bulk-delete?profile=current", {
            "ids": ["same-id"], "confirmation_id": pending["confirmation_id"], "confirm": True,
        })
        assert code == 409, out
        assert request("GET", "sessions/same-id?profile=current")[0] == 200
        code, result = request("POST", "ops/confirm", {
            "confirmation_id": pending["confirmation_id"],
            "sensitive": {"profile": "current", "ids": ["same-id"]},
        })
        assert code == 200 and result["state"] == "executed", result
        assert request("GET", "sessions/bulk-id?profile=work")[0] == 404
        assert request("GET", "sessions/bulk-id?profile=current")[0] == 200
        assert request("GET", "sessions/same-id?profile=work")[0] == 200
    finally:
        ui.stop()


def test_named_session_activity_and_artifacts_follow_the_exact_profile(tmp_path, monkeypatch):
    from voicebridge import chat_stores, chat_transport, qubit_runtime, session_activity

    root = tmp_path / "runtime"
    root.mkdir()
    (root / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from qubit_state import SessionDB
    from qubit_cli.web_server_profiles import _qubit_home_scope

    cfg, _state = _cfg(tmp_path, monkeypatch)
    for profile in ("work", "sibling"):
        home = root / "profiles" / profile
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("{}\n")
        db = SessionDB(home / "state.db")
        try:
            db.create_session("same-id", "cli")
            db.append_message("same-id", "assistant", f"Transcript belongs to {profile}.")
        finally:
            db.close()
        with _qubit_home_scope(home):
            assert chat_transport.record_activity(cfg, "same-id", f"activity for {profile}")["state"] == "OK"
            chat_transport.draft_store(cfg).put("same-id", "notes.txt", f"draft for {profile}")
            comments = chat_transport.comment_store(cfg)
            comments.add_comment("same-id", f"comment for {profile}")
            comments.add_ci_detail("same-id", check="fixture", status="success", detail=f"CI for {profile}")
        session_activity.store(cfg, runtime_home=home).record("orphan-id", "note", detail="orphan activity")
        chat_stores.FileDraftStore(home).put("orphan-id", "notes.txt", "orphan draft")
        chat_stores.CommentStore(home).add_comment("orphan-id", "orphan comment")

    listener_reads = []
    monkeypatch.setattr("voicebridge.git_scope.status", lambda *_a, **_k: listener_reads.append("git"))
    monkeypatch.setattr("voicebridge.media_gen.status", lambda *_a, **_k: listener_reads.append("media"))
    ui, port = _live(tmp_path, monkeypatch)

    def request(profile, surface, *, sid="same-id", method="GET", body=None):
        route = f"/agent/api/qubit/chat/sessions/{sid}{surface}"
        separator = "&" if "?" in route else "?"
        code, raw = _req(port, method, f"{route}{separator}profile={profile}", body)
        return code, _json_body(raw)

    try:
        for profile in ("work", "sibling"):
            code, activity = request(profile, "/activity")
            assert code == 200, activity
            assert profile in activity["summary"]["text"]
            assert activity["counts"]["summary"] == 1
            assert [row["detail"] for row in activity["events"]] == [f"activity for {profile}"]
            assert activity["git_scope"]["state"] == activity["media"]["state"] == "UNAVAILABLE"
            code, drafts = request(profile, "/drafts?include_content=false")
            assert code == 200 and drafts["total"] == 1 and "content" not in drafts["drafts"][0]
            code, draft = request(profile, "/draft?path=notes.txt")
            assert code == 200 and draft["draft"]["content"] == f"draft for {profile}", draft
            assert request(profile, "/comments")[1]["comments"][0]["body"] == f"comment for {profile}"
            assert request(profile, "/ci")[1]["ci"][0]["detail"] == f"CI for {profile}"
        for surface in ("/activity", "/drafts", "/draft?path=notes.txt", "/comments", "/ci"):
            assert request("work", surface, sid="orphan-id")[0] == 404
        assert request("work", "", method="PATCH", body={"archived": True})[0] == 200
        assert request("work", "/activity")[0] == 404
        assert request("work", "/comments")[0] == 404
        assert request("sibling", "/activity")[0] == 200
        assert request("work", "", method="PATCH", body={"archived": False})[0] == 200
        assert request("work", "/activity")[1]["events"][0]["detail"] == "activity for work"
        assert request("work", "/comments")[1]["comments"][0]["body"] == "comment for work"
        assert listener_reads == []
    finally:
        ui.stop()


def test_named_session_search_import_and_prune_preserve_sibling_and_archive(tmp_path, monkeypatch):
    from voicebridge import qubit_runtime

    root = tmp_path / "runtime"
    root.mkdir()
    (root / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from qubit_state import SessionDB

    homes = {profile: root / "profiles" / profile for profile in ("work", "sibling")}
    old = time.time() - 10 * 86400
    for profile, home in homes.items():
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("{}\n")
        with SessionDB(home / "state.db") as db:
            for sid in ("prune-id", "archive-id", "pinned-id", "older-root", "open-id"):
                db.create_session(sid, "cli")
                db.append_message(sid, "user", f"lookup{profile} history for {sid}", timestamp=old)
                if sid != "open-id":
                    db.end_session(sid, "compression" if sid == "older-root" else "done")
            db.create_session("recent-child", "cli", parent_session_id="older-root")
            db.append_message("recent-child", "assistant", "Recent reply")
            db.set_session_archived("archive-id", True)
            db.set_session_pinned("pinned-id", True)
            db._execute_write(lambda conn: conn.execute(
                "UPDATE sessions SET started_at=?, last_activity_at=? WHERE id<>'recent-child'", (old, old)))

    ui, port = _live(tmp_path, monkeypatch)

    def request(method, endpoint, profile="work", body=None):
        separator = "&" if "?" in endpoint else "?"
        code, raw = _req(port, method, f"/agent/api/{endpoint}{separator}profile={profile}", body)
        return code, _json_body(raw)

    try:
        stats = request("GET", "sessions/stats")[1]
        assert (stats["total"], stats["active_store"], stats["archived"]) == (5, 4, 1), stats
        assert request("GET", "sessions/search?q=lookupwork")[1]["sessions"]
        assert not request("GET", "sessions/search?q=lookupwork", "sibling")[1]["sessions"]
        assert request("GET", "sessions/archive-id")[0] == 404
        assert request("PATCH", "qubit/chat/sessions/archive-id", body={"archived": False})[0] == 200
        assert request("GET", "sessions/archive-id/messages")[1]["messages"][0]["content"].startswith("lookupwork")
        assert request("PATCH", "qubit/chat/sessions/archive-id", body={"archived": True})[0] == 200

        code, exported = request("GET", "sessions/prune-id/export")
        assert code == 200 and exported["messages"][0]["content"].startswith("lookupwork")
        code, imported = request("POST", "sessions/import", "sibling", {"sessions": [exported]})
        assert code == 200 and imported["imported"] == 0 and imported["skipped"] == 1
        assert request("GET", "sessions/prune-id/messages", "sibling")[1]["messages"][0]["content"].startswith("lookupsibling")

        criteria = {"older_than_days": 5, "source": "cli"}
        code, preview = request("POST", "sessions/prune", body={**criteria, "dry_run": True})
        assert code == 200 and preview["removed"] == 0 and preview["skipped_open"] == 1, preview
        assert [row["id"] for row in preview["sessions"]] == ["prune-id"], preview
        for invalid in (0, False, True, "nan", "inf"):
            assert request("POST", "sessions/prune", body={"older_than_days": invalid, "dry_run": True})[0] == 400
        code, staged = request("POST", "sessions/prune", body=criteria)
        assert code == 409 and staged["confirmation_id"], staged
        confirm = {**criteria, "confirmation_id": staged["confirmation_id"]}
        assert request("POST", "sessions/prune", "sibling", confirm)[0] == 409
        assert request("POST", "sessions/prune", body={**confirm, "older_than_days": 2})[0] == 409
        assert request("GET", "sessions/prune-id")[0] == 200
        code, applied = request("POST", "sessions/prune", body=confirm)
        assert code == 200 and applied["removed"] == 1, applied
        assert request("POST", "sessions/prune", body=confirm)[0] == 409
        with SessionDB(homes["work"] / "state.db") as named_db, SessionDB(homes["sibling"] / "state.db") as sibling_db:
            assert named_db.get_session("prune-id") is None
            assert sibling_db.get_session("prune-id") is not None
            assert named_db.get_session("archive-id")["archived"]
            assert named_db.get_session("pinned-id")["pinned"]
            assert named_db.get_session("open-id")["ended_at"] is None
            assert named_db.get_session("recent-child")["parent_session_id"] == "older-root"

        # Restore a portable transcript into a fresh ID, then check exact replay is additive.
        restored = {**exported, "id": "imported-id"}
        code, imported = request("POST", "sessions/import", body={"sessions": [restored]})
        assert code == 200 and imported["imported_ids"] == ["imported-id"], imported
        assert request("GET", "sessions/imported-id/messages")[1]["messages"][0]["content"].startswith("lookupwork")
        assert request("GET", "sessions/imported-id", "sibling")[0] == 404
        assert request("POST", "sessions/import", body={"sessions": [restored]})[1]["skipped"] == 1
    finally:
        ui.stop()


def test_qubit_chat_lifecycle_and_worker_boundary_use_the_selected_profile(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from voicebridge import chat_transport as CT, qubit_compat as HC, qubit_runtime
    from voicebridge.chat_stores import CommentStore, FileDraftStore

    root = tmp_path / "runtime"
    work = root / "profiles" / "work"
    work.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from qubit_state import SessionDB
    from tui_gateway import owner_forward

    for home in (root, work):
        (home / "config.yaml").write_text("model:\n  default: fixture-model\n")
        db = SessionDB(home / "state.db")
        try:
            db.create_session("same-chat", "cli", display_name=f"Chat in {home.name}")
            db.append_message("same-chat", "user", f"transcript in {home.name}")
        finally:
            db.close()
    FileDraftStore(work).put("same-chat", "fixture.txt", "named draft")
    CommentStore(work).add_comment("same-chat", "named comment")
    def unavailable(_home):
        raise owner_forward.OwnerNotRunning("no fixture gateway")

    monkeypatch.setattr(owner_forward, "discover_owner", unavailable)
    events = []
    monkeypatch.setattr(HC, "_publish_chat_frame", lambda _cfg, name, value: events.append((name, value)))

    def unexpected_execution(*_args, **_kwargs):
        raise AssertionError("The listener worker must not accept a named-profile turn")

    for name in ("stream_preflight", "cancel", "turn", "retry_last"):
        monkeypatch.setattr(CT, name, unexpected_execution)

    ui, port = _live(tmp_path, monkeypatch)

    def request(method, path, payload=None):
        status, raw = _req(port, method, f"/agent/api/qubit/chat{path}", payload)
        return status, _json_body(raw)

    try:
        base = "/sessions"
        named = "?profile=work"
        assert request("GET", base + named)[1]["sessions"][0]["name"] == "Chat in work"
        assert request("GET", base + "/same-chat")[1]["session"]["name"] == "Chat in runtime"
        assert request("GET", base + "/same-chat" + named)[1]["session"]["name"] == "Chat in work"
        assert request("GET", base + "/same-chat/messages" + named)[1]["messages"][0]["content"] == "transcript in work"
        status, export = request("GET", base + "/same-chat/export" + named)
        assert status == 200 and export["messages"][0]["content"] == "transcript in work"
        assert request("GET", base + "/same-chat/drafts" + named)[1]["drafts"][0]["path"] == "fixture.txt"
        assert request("GET", base + "/same-chat/drafts")[1]["drafts"] == []
        assert request("GET", base + "/same-chat/comments" + named)[1]["comments"][0]["body"] == "named comment"
        assert request("GET", base + "/same-chat/comments")[1]["comments"] == []
        export["session"]["id"] = "import-fixture"
        status, imported = request("POST", base + "/import" + named, {"envelope": export})
        assert status == 200 and imported["imported"] == 1, imported
        assert request("GET", base + "/import-fixture")[0] == 404
        assert request("GET", base + "/import-fixture/messages" + named)[1]["total"] == 1

        status, created = request("POST", base + named, {"name": "Named test"})
        assert status == 200 and created["session"]["model"] == "fixture-model", created
        sid = created["session"]["id"]
        db = SessionDB(work / "state.db")
        try:
            assert db.get_session(sid)["source"] == "gui"
        finally:
            db.close()
        assert not events
        assert request("GET", f"{base}/{sid}")[0] == 404
        assert request("GET", f"{base}/{sid}{named}")[0] == 200
        assert request("DELETE", f"{base}/{sid}{named}&confirm=false")[0] == 409
        assert request("DELETE", f"{base}/{sid}{named}&confirm=true")[0] == 200
        assert request("GET", f"{base}/{sid}{named}")[0] == 404
        assert not events

        turn = {"text": "fixture", "session": "same-chat"}
        for endpoint in ("", "/stream", "/image"):
            status, out = request("POST", endpoint + named, turn)
            assert status == 409 and out["code"] == "CHAT_PROFILE_WORKER_UNAVAILABLE", out
        status, out = request("POST", "/retry" + named, turn)
        assert status == 400 and out["code"] == "MALFORMED", out
        status, out = request("POST", "/retry" + named, {**turn, "retry_of": "failed", "submission_id": "new"})
        assert status == 409 and out["code"] == "CHAT_PROFILE_WORKER_UNAVAILABLE", out
        assert request("POST", "/cancel" + named, {"session": "same-chat"})[1]["code"] == "CHAT_NO_ACTIVE_TURN"
        assert request("GET", base + "/same-chat/messages")[1]["total"] == 1
        assert request("GET", base + "/same-chat/messages" + named)[1]["total"] == 1

        # Create while the dashboard sees no owner, then open using the real gateway authority.
        status, draft = request("POST", base + named, {"name": "Offline draft"})
        assert status == 200
        draft_id = draft["session"]["id"]
        from gateway import run
        from gateway.config import GatewayConfig
        from gateway.session import SessionStore
        from gateway.session_authority import initialize_session_authority
        from gateway.session_controls import AuthorityConnection
        from qubit_constants import reset_qubit_home_override, set_qubit_home_override

        monkeypatch.setattr(run, "_load_gateway_config",
                            lambda: {"model": {"provider": "openrouter", "default": "fixture-model"}})

        async def open_draft():
            token = set_qubit_home_override(work)
            store = SessionStore(work / "sessions", GatewayConfig())
            try:
                db = store._db
                db.create_session("old-dashboard", "dashboard")
                db.append_message("old-dashboard", "user", "preserved history")
                runner = SimpleNamespace(session_store=store, _session_db=db, adapters={}, _draining=False,
                                         _adapter_for_source=lambda source: None,
                                         _cached_agent_for=lambda route: None)
                authority = await initialize_session_authority(runner, profile_id="work", instance_id="fixture")
                identity = {"user_id": "owner", "provider": "local", "profile_id": "work",
                            "instance_id": "fixture", "native_bootstrap": True}
                owner = AuthorityConnection(authority, object(), identity)
                try:
                    reply = await owner.dispatch({"id": 1, "method": "session.resume",
                                                  "params": {"session_id": draft_id}})
                    assert reply.get("result", {}).get("stored_session_id") == draft_id, reply
                    assert db.get_session(draft_id)["chat_id"] == draft_id
                    history = await owner.dispatch({"id": 2, "method": "session.resume",
                                                    "params": {"session_id": "old-dashboard"}})
                    assert history["result"]["messages"][0]["content"] == "preserved history"
                    refused = await owner.dispatch({"id": 3, "method": "prompt.submit",
                                                    "params": {"session_id": "old-dashboard", "text": "later",
                                                               "submission_id": "fixture"}})
                    assert refused["error"]["data"]["reason"] == "session_read_only"
                    assert db.get_session("old-dashboard")["chat_id"] is None
                finally:
                    await owner.close()
            finally:
                store.close_all_db_handles()
                reset_qubit_home_override(token)

        asyncio.run(open_draft())
    finally:
        ui.stop()


@pytest.mark.parametrize("with_image", [False, True])
def test_named_qubit_chat_stream_uses_its_gateway_admission(tmp_path, monkeypatch, with_image):
    import asyncio
    import base64
    from contextlib import asynccontextmanager

    from voicebridge import chat_transport as CT, profile_chat, qubit_runtime

    root = tmp_path / "runtime"
    work = root / "profiles" / "work"
    work.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from qubit_state import SessionDB
    from tui_gateway import owner_forward

    for home in (root, work):
        (home / "config.yaml").write_text("{}\n")
        db = SessionDB(home / "state.db")
        db.create_session("same-chat", "gui")
        db.close()

    calls = []
    image = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAFElEQVR4nGN8JqLBAANMDEgANwcAOmYBKqTjcAwAAAAASUVORK5CYII="
    staging = work / "cache" / "images" / "upload_fixture.png"

    def discover(home):
        assert home == work
        return "fixture-owner"

    class Client:
        def __init__(self):
            self.events = asyncio.Queue()
            self.waiting = True

        async def rpc(self, method, **kwargs):
            calls.append((method, kwargs))
            if method == "session.create":
                assert kwargs["source"] == "gui" and kwargs["request_id"] and "title" not in kwargs
                db = SessionDB(work / "state.db")
                db.create_session("native-chat", "gui")
                db.close()
                return {"stored_session_id": "native-chat"}
            if method == "session.resume":
                return {"session_id": "owner-live-handle", "stored_session_id": "same-chat"}
            if method == "image.attach_bytes":
                assert kwargs == {"session_id": "owner-live-handle", "data": image}
                staging.parent.mkdir(parents=True)
                staging.write_bytes(base64.b64decode(image.split(",", 1)[1]))
                return {"path": str(staging), "mime": "image/png"}
            if method == "prompt.submit":
                if with_image:
                    assert kwargs["attachments"] == [{"path": str(staging), "mime": "image/png"}]
                    assert staging.is_file()
                    assert kwargs["model_override"] == {
                        "model": "fixture-model", "provider": "fixture-provider", "reasoning": "high"}
                else:
                    assert "attachments" not in kwargs
                    assert kwargs["model_override"] == {"reasoning": "low"}
                return {"admission_id": "ours", "status": "queued"}
            if method == "prompt.receipt" and self.waiting:
                self.waiting = False
                for admission_id, kind, payload in (
                    ("foreign", "message.delta", {"text": "foreign delta"}),
                    ("ours", "message.delta", {"text": "named delta"}),
                    ("ours", "message.complete", {}),
                ):
                    self.events.put_nowait({"params": {"admission_id": admission_id,
                                                       "type": kind, "payload": payload}})
                return {"status": "queued"}
            if method == "prompt.receipt":
                assert kwargs == {"session_id": "owner-live-handle", "admission_id": "ours",
                                  "include_result": True}
                db = SessionDB(work / "state.db")
                db.append_message("same-chat", "user", "fixture question")
                db.append_message("same-chat", "assistant", "named reply")
                db.close()
                return {"status": "terminal", "outcome": "completed",
                        "result": {"final_response": "named reply"}}
            raise AssertionError(method)

    @asynccontextmanager
    async def connect(home, endpoint):
        assert home == work and endpoint == "fixture-owner"
        yield Client()

    def unexpected_legacy_preflight(*_args, **_kwargs):
        raise AssertionError("Named turns must bypass the listener's worker")

    monkeypatch.setattr(owner_forward, "discover_owner", discover)
    monkeypatch.setattr(owner_forward, "connect_owner", connect)
    monkeypatch.setattr(CT, "stream_preflight", unexpected_legacy_preflight)
    monkeypatch.setattr(profile_chat, "_RECEIPT_INTERVAL", 0.01)
    monkeypatch.setattr(profile_chat, "_HEARTBEAT_INTERVAL", 0)
    ui, port = _live(tmp_path, monkeypatch)
    try:
        sessions = "/agent/api/qubit/chat/sessions"
        status, raw = _req(port, "POST", sessions + "?profile=work", {})
        assert status in (200, 201) and b"native-chat" in raw
        assert _req(port, "GET", sessions + "/native-chat?profile=work")[0] == 200
        assert _req(port, "GET", sessions + "/native-chat")[0] == 404
        assert [method for method, _ in calls] == ["session.create"]
        calls.clear()
        stream = "/agent/api/qubit/chat/stream?profile=work"
        turn = {"session": "same-chat", "text": "fixture question"}
        status, raw = _req(port, "POST", stream, {**turn, "image_data_url": image.replace("/png", "/gif")})
        assert status == 400 and _json_body(raw)["code"] == "BAD_IMAGE"
        status, raw = _req(port, "POST", stream, {**turn, "image_data_url": "data:image/png;base64,iVBORw0KGgo="})
        assert status == 400 and _json_body(raw)["code"] == "BAD_IMAGE"
        for invalid in ({"provider": "fixture-provider"}, {"reasoning": "not-an-effort"}):
            status, raw = _req(port, "POST", stream, {**turn, **invalid})
            assert status == 400 and _json_body(raw)["code"] == "CHAT_TURN_OPTIONS_INVALID"
        assert calls == []
        if with_image:
            turn.update(image_data_url=image, model="fixture-model",
                        provider="fixture-provider", reasoning="high")
        else:
            turn["reasoning"] = "low"
        status, raw = _req(port, "POST", stream, turn)
        assert status == 200
        assert b": keep-alive\n\n" in raw and b"event: heartbeat" not in raw
        assert b"event: delta" in raw and b"named delta" in raw and b"foreign delta" not in raw
        assert b"event: done" in raw and b"named reply" in raw
        assert [method for method, _ in calls] == [
            "session.resume", *(["image.attach_bytes"] if with_image else []),
            "prompt.submit", "prompt.receipt", "prompt.receipt"]
        assert not staging.exists()
        path = "/agent/api/qubit/chat/sessions/same-chat/messages"
        assert _json_body(_req(port, "GET", path + "?profile=work")[1])["total"] == 2
        assert _json_body(_req(port, "GET", path)[1])["total"] == 0
    finally:
        ui.stop()


@pytest.mark.parametrize("stop", ["explicit", "emergency", "emergency_during_submit"])
def test_profile_chat_cancel_targets_only_the_admitted_turn(tmp_path, monkeypatch, stop):
    import asyncio
    from contextlib import asynccontextmanager, closing
    from pathlib import Path

    from voicebridge import power, profile_chat, qubit_runtime

    qubit_runtime.ensure_path()
    from tui_gateway import owner_forward

    cfg, state = _cfg(tmp_path, monkeypatch)
    assert Path(power.power_control_store(cfg).health()["path"]).is_relative_to(state)
    control = power.power_control(cfg)
    calls = []

    class Client:
        def __init__(self):
            self.events = asyncio.Queue()

        async def rpc(self, method, **kwargs):
            calls.append((method, kwargs))
            if method == "session.resume":
                return {"session_id": "live", "stored_session_id": "same-chat"}
            if method == "prompt.submit":
                if stop == "emergency_during_submit":
                    control.emergency_stop()
                    assert [m for m, _ in calls] == ["session.resume", "prompt.submit"]
                return {"admission_id": "selected", "status": "queued"}
            if method == "prompt.cancel":
                return {"status": "terminal", "outcome": "cancelled"}
            raise AssertionError(method)

    @asynccontextmanager
    async def connect(home, endpoint):
        assert home == tmp_path and endpoint == "owner"
        yield Client()

    monkeypatch.setattr(owner_forward, "connect_owner", connect)
    monkeypatch.setattr(owner_forward, "discover_owner", lambda _home: "owner")

    with closing(profile_chat.events(tmp_path, "owner", "same-chat", "query", cfg=cfg)) as events:
        assert next(events)["event"] == "start"
        assert profile_chat.cancel(tmp_path / "sibling", "same-chat")[0] == 404
        if stop == "explicit":
            assert profile_chat.cancel(tmp_path, "same-chat")[0] == 200
        elif stop == "emergency":
            control.emergency_stop()
        assert calls[-1] == ("prompt.cancel", {"session_id": "live", "admission_id": "selected"})
    assert profile_chat.cancel(tmp_path, "same-chat")[0] == 404
    assert control.active_runs() == []


def test_profile_chat_heartbeats_during_pending_admission_and_receipt(tmp_path, monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager

    from voicebridge import profile_chat, qubit_runtime

    qubit_runtime.ensure_path()
    from tui_gateway import owner_forward

    calls = []

    class Client:
        async def rpc(self, method, **params):
            calls.append((method, params))
            if method == "session.resume":
                return {"session_id": "chat", "stored_session_id": "chat"}
            if method == "prompt.submit":
                await asyncio.sleep(0.06)
                return {"status": "terminal", "admission_id": "turn"}
            assert method == "prompt.receipt"
            await asyncio.sleep(0.06)
            return {"status": "terminal", "outcome": "complete",
                    "result": {"final_response": "saved answer"}}

    @asynccontextmanager
    async def connect(_home, _endpoint):
        yield Client()

    monkeypatch.setattr(owner_forward, "connect_owner", connect)
    monkeypatch.setattr(profile_chat, "_HEARTBEAT_INTERVAL", 0.02)
    messages = list(profile_chat.events(
        tmp_path, "owner", "chat", "question", submission_id="quiet-test",
    ))
    names = [message["event"] for message in messages]
    assert "heartbeat" in names[:names.index("start")]
    assert "heartbeat" in names[names.index("start") + 1:-1]
    assert names[-1] == "done" and messages[-1]["reply"] == "saved answer"
    assert [method for method, _ in calls] == ["session.resume", "prompt.submit", "prompt.receipt"]
    assert calls[1][1]["submission_id"] == "quiet-test"


def test_profile_chat_closes_pending_gateway_read_on_stream_disconnect(tmp_path, monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager

    from voicebridge import profile_chat, qubit_runtime

    qubit_runtime.ensure_path()
    from tui_gateway import owner_forward

    calls = []
    disconnected = []

    class Client:
        async def rpc(self, method, **_params):
            calls.append(method)
            if method == "session.resume":
                return {"session_id": "chat", "stored_session_id": "chat"}
            assert method == "prompt.submit"
            await asyncio.sleep(0.1)
            return {"status": "queued", "admission_id": "turn"}

    @asynccontextmanager
    async def connect(_home, _endpoint):
        try:
            yield Client()
        finally:
            disconnected.append(True)

    monkeypatch.setattr(owner_forward, "connect_owner", connect)
    monkeypatch.setattr(profile_chat, "_HEARTBEAT_INTERVAL", 0.02)
    stream = profile_chat.events(tmp_path, "owner", "chat", "question")
    try:
        assert next(stream)["event"] == "heartbeat"
    finally:
        stream.close()
    assert calls == ["session.resume", "prompt.submit"]
    assert disconnected == [True]
    assert profile_chat.cancel(tmp_path, "chat")[0] == 404


def test_profile_chat_disconnect_does_not_resubmit(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager

    from voicebridge import profile_chat, qubit_runtime

    qubit_runtime.ensure_path()
    from qubit_cli.gateway_client import GatewayClientError
    from tui_gateway import owner_forward

    submits = []

    class Client:
        async def rpc(self, method, **kwargs):
            if method == "session.resume":
                return {"session_id": "live", "stored_session_id": "chat"}
            assert method == "prompt.submit"
            submits.append(kwargs)
            raise GatewayClientError("fixture disconnect after submission")

    @asynccontextmanager
    async def connect(home, endpoint):
        assert home == tmp_path and endpoint == "owner"
        yield Client()

    monkeypatch.setattr(owner_forward, "connect_owner", connect)
    events = list(profile_chat.events(tmp_path, "owner", "chat", "question"))
    assert len(submits) == 1 and submits[0]["submission_id"]
    assert events[0]["code"] == "CHAT_ADMISSION_UNCONFIRMED"
    assert profile_chat.cancel(tmp_path, "chat")[0] == 404


@pytest.mark.parametrize("source", ["gui", "local"])
def test_named_dashboard_approval_is_scoped_and_generation_bound(tmp_path, monkeypatch, source):
    from contextlib import asynccontextmanager, closing

    from voicebridge import qubit_runtime

    root = tmp_path / "runtime"
    work = root / "profiles" / "work"
    work.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(root))
    qubit_runtime.ensure_path()
    from qubit_state import SessionDB
    from tui_gateway import owner_forward

    for home in (root, work):
        (home / "config.yaml").write_text("{}\n")
        with closing(SessionDB(home / "state.db")) as db:
            db.create_session("same-chat", source)
            if source == "local":
                db._write_sql("UPDATE sessions SET created_source='desktop' WHERE id=?", ("same-chat",))

    prompt = {"kind": "approval", "prompt_id": "request-1", "execution_generation": 4,
              "command": "fixture action", "description": "fixture reason",
              "choices": ["once", "deny", "always"]}
    settled = []

    class Client:
        async def rpc(self, method, **params):
            assert params["session_id"] == "same-chat"
            if method == "approval.pending":
                return {"approvals": [] if settled else [{"request_id": "request-1"}]}
            if method == "session.resume":
                assert params["omit_messages"]
                return {"session_id": "same-chat", "stored_session_id": "same-chat",
                        "prompts": [] if settled else [prompt]}
            assert method == "approval.respond"
            settled.append(params)
            return {"status": "resolved"}

    @asynccontextmanager
    async def connect(home, endpoint):
        assert home == work and endpoint == "fixture-owner"
        yield Client()

    monkeypatch.setattr(owner_forward, "discover_owner", lambda _home: "fixture-owner")
    monkeypatch.setattr(owner_forward, "connect_owner", connect)
    ui, port = _live(tmp_path, monkeypatch)
    try:
        endpoint = "/agent/api/qubit/chat/sessions/same-chat/approval"
        assert _req(port, "GET", endpoint)[0] == 404
        scoped = endpoint + "?profile=work"
        status, raw = _req(port, "GET", scoped)
        assert status == 200 and _json_body(raw)["approval"] == {
            "prompt_id": "request-1", "execution_generation": 4, "command": "fixture action",
            "description": "fixture reason", "choices": ["once", "deny"],
        }
        response = {"prompt_id": "request-1", "execution_generation": 4, "choice": "once"}
        assert _req(port, "POST", scoped, {**response, "profile": "default"})[0] == 400
        assert _req(port, "POST", scoped, {**response, "choice": "always"})[0] == 400
        assert _req(port, "POST", scoped, {**response, "execution_generation": 3})[0] == 409
        assert settled == []
        assert _req(port, "POST", scoped, response)[0] == 200
        assert settled == [{"session_id": "same-chat", **response}]
        assert _req(port, "POST", scoped, response)[0] == 409
        assert _json_body(_req(port, "GET", scoped)[1])["approval"] is None
    finally:
        ui.stop()
