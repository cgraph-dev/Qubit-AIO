"""Focused 2026-12-20 parity closure: skills lock/update-all, MCP tools, plugin auto-update.

Policy stays intact: remote skill-hub updates and plugin update-all remain typed
``BLOCKED_REMOTE_SOURCE`` refusals; these routes only persist local state.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNTIME = REPO_ROOT / "qubit_runtime"
for entry in (str(REPO_ROOT), str(RUNTIME)):
    if entry in sys.path:
        sys.path.remove(entry)
    sys.path.insert(0, entry)


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        (tmp_path / var.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    home = tmp_path / "qhome"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("QUBIT_HOME", str(home))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _manifest() -> dict:
    return {
        "skill_id": "local-tool",
        "version": "1.0.0",
        "name": "Local Tool",
        "description": "A locally reviewed tool",
        "source": "local:checkout",
        "revision": "1",
        "license": "MIT",
        "content_hash": "a" * 64,
        "capabilities": ["files.read"],
        "scopes": ["files:read"],
        "tier": "reversible",
        "sensitivity": "internal",
        "approval_policy": "confirm",
        "timeout_s": 30,
        "resource_limits": {},
        "audit_events": ["skill.install"],
        "compatibility": "",
        "rollback": "remove the skill",
    }


def _write_skill(home: Path, name: str = "my-skill", frontmatter_name: str | None = None) -> Path:
    skill_dir = home / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {frontmatter_name or name}\ndescription: fixture skill\n---\n\nBody.\n",
        encoding="utf-8",
    )
    return skill_dir


# ── Skills: lock route / semantics ───────────────────────────────────────

def test_skills_lock_route_is_implemented_and_persists_curator_lock(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    home = tmp_path / "qhome"
    skill_dir = _write_skill(home)
    route, _ = HC.match("PUT", "/api/skills/lock")
    assert route is not None and route["disposition"] == "implemented"
    assert route["handler"] == "h_skills_lock"

    code, out = HC.dispatch(cfg, "GET", "/api/skills", {}, {})
    assert code == 200, out
    row = next(r for r in out if r["name"] == "my-skill")
    assert row["locked"] is False, row

    # Confirm-gated + e-stop checked through the shared compat contract.
    code, staged = HC.dispatch(cfg, "PUT", "/api/skills/lock", {},
                               {"name": "my-skill", "locked": True})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert staged["confirmation_id"], staged
    assert not (home / "skills" / ".usage.json").exists()

    code, out = HC.dispatch(cfg, "PUT", "/api/skills/lock", {},
                            {"name": "my-skill", "locked": True, "confirm": True})
    assert code == 200 and out["ok"] is True and out["locked"] is True, out
    sidecar = json.loads((home / "skills" / ".usage.json").read_text())
    assert sidecar[skill_dir.name] == {"locked": True}, sidecar

    code, out = HC.dispatch(cfg, "GET", "/api/skills", {}, {})
    row = next(r for r in out if r["name"] == "my-skill")
    assert row["locked"] is True, row

    code, out = HC.dispatch(cfg, "PUT", "/api/skills/lock", {},
                            {"name": "my-skill", "locked": False, "confirm": True})
    assert code == 200 and out["locked"] is False, out
    assert json.loads((home / "skills" / ".usage.json").read_text())[skill_dir.name]["locked"] is False


def test_skills_lock_typed_errors_and_damaged_sidecar(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    home = tmp_path / "qhome"
    _write_skill(home)

    code, out = HC.dispatch(cfg, "PUT", "/api/skills/lock", {},
                            {"name": "ghost", "locked": True, "confirm": True})
    assert (code, out["code"]) == (404, "NOT_FOUND"), (code, out)
    code, out = HC.dispatch(cfg, "PUT", "/api/skills/lock", {},
                            {"locked": True, "confirm": True})
    assert (code, out["code"]) == (400, "MALFORMED"), (code, out)
    code, out = HC.dispatch(cfg, "PUT", "/api/skills/lock", {},
                            {"name": "my-skill", "locked": "yes", "confirm": True})
    assert (code, out["code"]) == (400, "MALFORMED"), (code, out)

    sidecar = home / "skills" / ".usage.json"
    sidecar.write_text("{not json", encoding="utf-8")
    code, out = HC.dispatch(cfg, "PUT", "/api/skills/lock", {},
                            {"name": "my-skill", "locked": True, "confirm": True})
    assert code == 500 and out["code"] == "SKILL_LOCK_FAILED", (code, out)
    assert sidecar.read_text(encoding="utf-8") == "{not json"


def test_skills_update_all_is_local_and_remote_policy_stays_gated(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    man = tmp_path / "skill.json"
    man.write_text(json.dumps(_manifest()))
    code, out = HC.dispatch(cfg, "POST", "/api/skills/hub/install", {},
                            {"identifier": str(man), "confirm": True})
    assert code == 200 and out["status"] == "staged", (code, out)

    # Update-all stages through the shared confirmation contract.
    code, staged = HC.dispatch(cfg, "POST", "/api/skills/hub/update", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert staged["confirmation_id"], staged

    # No network may be touched by the local update-all path.
    import socket

    def _no_net(*args, **kwargs):
        raise AssertionError("local update-all must not fetch remote sources")

    monkeypatch.setattr(socket, "socket", _no_net)
    code, out = HC.dispatch(cfg, "POST", "/api/skills/hub/update", {},
                            {"confirm": True})
    assert code == 200 and out["ok"] is True, (code, out)
    assert out["state"] == "CURRENT" and out["remote_fetch"] == "BLOCKED_REMOTE_SOURCE"
    row = next(r for r in out["results"] if r["name"] == "local-tool")
    assert row["status"] == "current", out
    assert any("already current" in line for line in out["action_log"]), out
    assert out["detail"]

    # Remote identifiers and the update-check route remain typed refusals.
    code, out = HC.dispatch(cfg, "POST", "/api/skills/hub/update", {},
                            {"name": "github:owner/repo/x", "confirm": True})
    assert (code, out["code"]) == (403, "BLOCKED_REMOTE_SOURCE"), (code, out)
    code, out = HC.dispatch(cfg, "GET", "/api/skills/hub/updates", {}, {})
    assert (code, out["code"]) == (403, "BLOCKED_REMOTE_SOURCE"), (code, out)
    route, _ = HC.match("GET", "/api/skills/hub/updates")
    assert route is not None and route["disposition"] == "gated"


# ── MCP: PUT /api/mcp/servers/{name}/tools ───────────────────────────────

def test_mcp_tools_route_persists_include_exclude_and_validation(tmp_path, monkeypatch):
    from voicebridge import mcp_servers as MS
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    route, _ = HC.match("PUT", "/api/mcp/servers/srv/tools")
    assert route is not None and route["disposition"] == "implemented"
    assert route["handler"] == "mcp_set_tools"

    code, out = HC.dispatch(
        cfg, "POST", "/api/mcp/servers", {},
        {"name": "srv", "transport": "stdio", "command": "srv-mcp",
         "enabled": True, "capabilities": ["a"], "confirm": True})
    assert code == 200, (code, out)

    # Confirmation required before any write.
    code, staged = HC.dispatch(cfg, "PUT", "/api/mcp/servers/srv/tools", {},
                               {"include": ["a", "b*"]})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert staged["confirmation_id"], staged

    code, out = HC.dispatch(cfg, "PUT", "/api/mcp/servers/srv/tools", {},
                            {"include": ["a", "b*"], "exclude": ["c"],
                             "confirm": True})
    assert code == 200 and out["ok"] is True, (code, out)
    assert out["tools"] == {"include": ["a", "b*"]}, out

    code, listed = HC.dispatch(cfg, "GET", "/api/mcp/servers", {}, {})
    row = next(s for s in listed["servers"] if s["name"] == "srv")
    assert row["tools"] == {"include": ["a", "b*"]}, row
    runtime = yaml.safe_load((MS.runtime_home(cfg) / "config.yaml").read_text(encoding="utf-8"))
    assert runtime["mcp_servers"]["srv"]["tools"] == {"include": ["a", "b*"]}
    assert not MS._runtime_changed(
        MS._load(cfg)["servers"]["srv"], MS._runtime_config_servers(cfg)["srv"])

    # An exclude-only filter persists and an empty exclude clears the filter.
    code, out = HC.dispatch(cfg, "PUT", "/api/mcp/servers/srv/tools", {},
                            {"exclude": ["danger"], "confirm": True})
    assert code == 200 and out["tools"] == {"exclude": ["danger"]}, (code, out)
    code, out = HC.dispatch(cfg, "PUT", "/api/mcp/servers/srv/tools", {},
                            {"exclude": [], "confirm": True})
    assert code == 200 and out["tools"] is None, (code, out)
    runtime = yaml.safe_load((MS.runtime_home(cfg) / "config.yaml").read_text(encoding="utf-8"))
    assert "tools" not in runtime["mcp_servers"]["srv"]

    # Invalid input is a typed 400 and leaves the stored filter untouched.
    code, out = HC.dispatch(cfg, "PUT", "/api/mcp/servers/srv/tools", {},
                            {"include": ["ok", ""], "confirm": True})
    assert (code, out["code"]) == (400, "MCP_BAD_INPUT"), (code, out)
    code, out = HC.dispatch(cfg, "PUT", "/api/mcp/servers/srv/tools", {},
                            {"include": "not-a-list", "confirm": True})
    assert (code, out["code"]) == (400, "MCP_BAD_INPUT"), (code, out)
    code, out = HC.dispatch(cfg, "PUT", "/api/mcp/servers/ghost/tools", {},
                            {"include": ["a"], "confirm": True})
    assert (code, out["code"]) == (404, "MCP_NOT_FOUND"), (code, out)


def test_mcp_tools_route_updates_config_declared_server_in_place(tmp_path, monkeypatch):
    from voicebridge import mcp_servers as MS
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    home = tmp_path / "qhome"
    (home / "config.yaml").write_text(
        "mcp_servers:\n  declared:\n    command: declared-mcp\n    enabled: true\n",
        encoding="utf-8",
    )
    code, out = HC.dispatch(cfg, "GET", "/api/mcp/servers", {}, {})
    assert code == 200, out
    row = next(s for s in out["servers"] if s["name"] == "declared")
    assert row["editable"] is False and row["tools"] is None, row

    code, out = HC.dispatch(cfg, "PUT", "/api/mcp/servers/declared/tools", {},
                            {"include": ["read"], "confirm": True})
    assert code == 200 and out["tools"] == {"include": ["read"]}, (code, out)
    runtime = yaml.safe_load((home / "config.yaml").read_text(encoding="utf-8"))
    assert runtime["mcp_servers"]["declared"]["tools"] == {"include": ["read"]}
    assert runtime["mcp_servers"]["declared"]["command"] == "declared-mcp"
    assert "declared" not in (MS._load(cfg)["servers"])
    code, listed = HC.dispatch(cfg, "GET", "/api/mcp/servers", {}, {})
    row = next(s for s in listed["servers"] if s["name"] == "declared")
    assert row["tools"] == {"include": ["read"]}, row


# ── Plugins: auto-update state route; update-all stays gated ─────────────

def test_plugin_auto_update_routes_persist_state_and_profile(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    home = tmp_path / "qhome"
    get_route, _ = HC.match("GET", "/api/dashboard/plugins/auto-update")
    put_route, _ = HC.match("PUT", "/api/dashboard/plugins/auto-update")
    assert get_route and get_route["disposition"] == "implemented"
    assert put_route and put_route["disposition"] == "implemented"

    code, out = HC.dispatch(cfg, "GET", "/api/dashboard/plugins/auto-update", {}, {})
    assert code == 200 and out["auto_apply"] is False and out["check_hours"] == 24.0, out

    code, out = HC.dispatch(cfg, "PUT", "/api/dashboard/plugins/auto-update", {},
                            {"enabled": True})
    assert code == 409 and out["code"] == "CONFIRM_REQUIRED", (code, out)
    code, out = HC.dispatch(cfg, "PUT", "/api/dashboard/plugins/auto-update", {},
                            {"enabled": "yes", "confirm": True})
    assert (code, out["code"]) == (400, "MALFORMED"), (code, out)

    marker = home / "plugin-update-checks" / "last-run"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("0", encoding="utf-8")
    code, out = HC.dispatch(cfg, "PUT", "/api/dashboard/plugins/auto-update", {},
                            {"enabled": True, "confirm": True})
    assert code == 200 and out["auto_apply"] is True, (code, out)
    assert not marker.exists(), "enabling auto-update clears the cadence marker"
    saved = yaml.safe_load((home / "config.yaml").read_text(encoding="utf-8"))
    assert saved["plugins"]["auto_apply"] is True
    code, out = HC.dispatch(cfg, "GET", "/api/dashboard/plugins/auto-update", {}, {})
    assert code == 200 and out["auto_apply"] is True, out

    # Named profile writes its own home without leaking the launch profile.
    profile_home = home / "profiles" / "work"
    profile_home.mkdir(parents=True, exist_ok=True)
    (profile_home / "config.yaml").write_text("{}\n", encoding="utf-8")
    code, out = HC.dispatch(cfg, "GET", "/api/dashboard/plugins/auto-update",
                            {"profile": "work"}, {})
    assert code == 200 and out["auto_apply"] is False, out
    code, out = HC.dispatch(cfg, "PUT", "/api/dashboard/plugins/auto-update",
                            {"profile": "work"}, {"enabled": True, "confirm": True})
    assert code == 200 and out["auto_apply"] is True, out
    work = yaml.safe_load((profile_home / "config.yaml").read_text(encoding="utf-8"))
    assert work["plugins"]["auto_apply"] is True
    code, out = HC.dispatch(cfg, "PUT", "/api/dashboard/plugins/auto-update", {},
                            {"enabled": False, "confirm": True})
    assert code == 200 and out["auto_apply"] is False, out
    code, out = HC.dispatch(cfg, "GET", "/api/dashboard/plugins/auto-update",
                            {"profile": "work"}, {})
    assert code == 200 and out["auto_apply"] is True, out


def test_plugin_update_all_remains_typed_remote_refusal(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "POST", "/api/dashboard/agent-plugins/update-all", {},
                            {"confirm": True})
    assert (code, out["code"]) == (403, "BLOCKED_REMOTE_SOURCE"), (code, out)
    route, _ = HC.match("POST", "/api/dashboard/agent-plugins/update-all")
    assert route is not None and route["disposition"] == "gated"
    assert route["gate"]["code"] == "BLOCKED_REMOTE_SOURCE"
