"""Canonical Qubit MCP server registry (client-side inventory + config).

Qubit' dashboard exposes CRUD/enable/test/auth for MCP servers the agent can
connect to. Qubit never mounts an unauthenticated external MCP server, but the
*configuration* of those servers is a real, reviewable capability: this module
records the requested server definitions in one canonical store
(``<state_dir>/mcp_servers.json``) with validation and reference-only
credentials.

Client invocation is real but strictly gated. ``test`` validates the recorded
config and then verifies the live server with a bounded ``tools/list`` probe;
``invoke`` calls an allowlisted tool and ``invoke_method`` brokers the
resources/prompts methods. Every one of them runs the shared e-stop + durable
confirmation gate first, and every connection goes through the ONE brokered
transport (:mod:`voicebridge.mcp_client`). A server that is not enabled and
runnable is inventory-only and is never connected to.

Reads are merged with the operator's ``mcp.servers`` config so the inventory
the CLI/dashboard already show stays authoritative; the store adds the rows the
dashboard created.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import mcp_client as MC
from . import read_cache as RC
from .qubit_runtime import artifact_profile_home as profile_home

SCHEMA = "qubit-mcp-servers/1"
STORE_NAME = "mcp_servers.json"
MAX_SERVERS = 100
MAX_FIELD_CHARS = 512
MAX_CAPABILITIES = 64

_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
_CAP_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}$")
_TRANSPORTS = ("stdio", "http")
_AUTHS = ("none", "header", "oauth")
_REF_RE = re.compile(r"^(vault|env|file):")

# Client-invocation disposition. Qubit's MCP authority is inventory/config plus
# a single brokered client transport (``voicebridge.mcp_client``). A server is
# invocable ONLY when it is explicitly enabled, records a runnable transport
# (stdio ``command`` / http ``url``), and declares a non-empty tool allowlist
# (``capabilities``). Anything else keeps the typed, fail-closed OPERATOR_ONLY
# refusal: no connection is opened and no process is spawned.
INVOKE_SCHEMA = "qubit-mcp-invocation/1"
INVOKE_OPERATOR_CODE = "MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED"
INVOKE_READY_CODE = "MCP_INVOCATION_READY"
INVOKE_ESTOP_CODE = "MCP_ESTOP"
INVOKE_CONFIRM_CODE = "MCP_CONFIRM_REQUIRED"
DASHBOARD_INVOKE_APPROVAL = "qubit.mcp.invoke"
_DASHBOARD_APPROVAL_KEY = secrets.token_bytes(32)
INVOKE_NOT_FOUND_CODE = "MCP_NOT_FOUND"
CONFIG_CHANGED = "MCP_CONFIG_CHANGED"
_CONFIG_CHANGED_DETAIL = (
    "The runtime MCP configuration changed. Review the server definition "
    "and save the intended settings before connecting from the dashboard."
)
INVOKE_REASON = ("MCP_NOT_CONNECTED_NO_CLIENT_INVOCATION: this server is not "
                 "explicitly enabled with a declared tool allowlist; Qubit "
                 "opens no MCP connection and exposes no client tool "
                 "invocation for it")
INVOKE_READY_REASON = ("ready: enabled, runnable transport, and a declared tool "
                       "allowlist; invocation runs through the brokered MCP "
                       "client (e-stop + confirmation gated)")
INVOKE_PREREQUISITE = ("enable the server, record a stdio command or http url, "
                       "and declare its allowed tools in `capabilities`")
INVOKE_COUNTERPART = ("voicebridge.plugin_runtime (in-process loopback MCP host "
                      "over host-bound handlers)")

# Discovery / resources / prompts. These are server-level operations through the
# same brokered client (``voicebridge.mcp_client``): e-stop + shared-journal
# confirmation, then the method gate (supported transport + enabled + runnable).
# ``tools/list`` is how the live server's tools are discovered; the result is
# only ever what the server returned, never a fabricated tool.
DISCOVER_SCHEMA = "qubit-mcp-discovery/1"
DISCOVER_PROBE_CODE = "MCP_DISCOVERY_OK"
#: Bounded default for a live ``tools/list`` probe (a hung server cannot wedge a
#: caller; the transport still hard-kills the process group on timeout).
PROBE_TIMEOUT_S = 8.0
#: Server-level methods the registry will broker. Mirrors the client's
#: sanctioned set so a caller cannot smuggle an arbitrary JSON-RPC method.
OPERATION_METHODS = MC.SUPPORTED_METHODS
#: Read-only dashboard capability reads mapped to their sanctioned client
#: method. These are list operations, so they carry the lighter method gate
#: (enabled + runnable), not the tool allowlist.
CAPABILITY_METHODS = {
    "resources": MC.RESOURCE_LIST_METHOD,
    "prompts": MC.PROMPT_LIST_METHOD,
    "resource-templates": MC.RESOURCE_TEMPLATES_METHOD,
}
DISCOVER_PREREQUISITE = ("enable the server and record a stdio command or http "
                         "url so Qubit can open a brokered client connection")


class McpServerError(Exception):
    """Typed MCP-registry failure (``code``/``detail``)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def runtime_home(cfg: Any) -> Path:
    from . import qubit_runtime as QR

    return profile_home() or Path(QR.runtime_home_for_cfg(cfg))


@contextmanager
def registry_write(cfg: Any):
    """Serialize registry read-modify-write with any paired config publication."""
    path = _store_path(cfg)
    from qubit_cli.config import _env_write_lock
    path.parent.mkdir(parents=True, exist_ok=True)
    with _env_write_lock(path):
        yield


def _store_path(cfg: Any) -> Path:
    return (profile_home() or Path(cfg.state_dir())) / STORE_NAME


def _load(cfg: Any) -> Dict[str, Any]:
    path = _store_path(cfg)
    if not path.is_file():
        return {"schema": SCHEMA, "servers": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise McpServerError("MCP_STORE_CORRUPT",
                             f"mcp server store unreadable: {exc}") from exc
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA \
            or not isinstance(raw.get("servers"), dict):
        raise McpServerError("MCP_STORE_CORRUPT", "unknown mcp server schema")
    return raw


def _save(cfg: Any, data: Dict[str, Any]) -> None:
    path = _store_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    from qubit_cli.config import _write_env_lines

    _write_env_lines(path, [json.dumps(data, indent=2, sort_keys=True)], preserve_mode=False)


# ── Runtime store sync ──────────────────────────────────────────────────────
# Two stores describe the same MCP servers: this dashboard registry
# (``<state_dir>/mcp_servers.json``) and the vendored runtime's own
# ``<runtime_home>/config.yaml`` ``mcp_servers`` map. The runtime's MCP client
# (``tools/mcp_tool_config._load_mcp_config`` +
# ``tools/mcp_tool_common.mcp_server_enabled``) reads ONLY config.yaml, so a
# dashboard write that skipped it left the runtime connecting a server the
# dashboard showed as off (and vice versa) until the operator hand-edited both.
# Every dashboard write now mirrors to config.yaml; a mirror failure rolls the
# dashboard store back so the two can never disagree.
def _load_runtime_config(cfg: Any) -> Dict[str, Any]:
    """Load the runtime config.yaml for *cfg* (publishing the cfg-scoped home first).

    ``runtime_home_for_cfg`` publishes ``QUBIT_HOME`` so the vendored
    ``qubit_cli.config`` resolves ``get_qubit_home()/config.yaml`` to this cfg's
    runtime home (never the operator's external home), then ``ensure_path`` makes
    the fork importable.
    """
    home = runtime_home(cfg)
    from qubit_cli.config import require_readable_config_before_write

    return require_readable_config_before_write(home / "config.yaml")


def _save_runtime_config(config: Dict[str, Any]) -> None:
    from qubit_cli.config import is_managed, save_config

    if is_managed():
        raise McpServerError("MCP_CONFIG_MANAGED", "The runtime config is managed by the installation.")
    save_config(config)


def _runtime_entry(record: Dict[str, Any], enabled: bool) -> Dict[str, Any]:
    """Translate a dashboard registry record into a runtime ``mcp_servers`` entry.

    Mirrors the connectivity fields the runtime reads, ``enabled``, and the
    non-secret OAuth marker (``auth: oauth`` plus an optional pre-registered
    ``oauth`` block). The marker is not a credential: without it the runtime
    never builds a provider, so a remote OAuth server (Airtable, Notion, …)
    installed from the dashboard would 401 forever. Valid environment
    references become native interpolation templates. Raw credential values
    and the dashboard-specific capability allowlist stay out of this mirror.
    """
    entry: Dict[str, Any] = {"enabled": bool(enabled)}
    if str(record.get("transport") or "stdio").lower() == "http":
        if record.get("url"):
            entry["url"] = str(record["url"])
        if str(record.get("auth") or "").lower() == "oauth":
            entry["auth"] = "oauth"
            oauth = record.get("oauth")
            if isinstance(oauth, dict) and oauth:
                entry["oauth"] = dict(oauth)
    else:
        if record.get("command"):
            entry["command"] = str(record["command"])
        if record.get("args"):
            entry["args"] = [str(arg) for arg in record["args"]]
    from .env_store import valid_name

    tools = record.get("tools")
    if isinstance(tools, dict):
        normalized_tools = normalize_tools_filter(tools)
        if normalized_tools:
            entry["tools"] = normalized_tools
    env = {key: "${env:" + ref[4:] + "}" for key, ref in (record.get("env") or {}).items()
           if isinstance(ref, str) and ref.startswith("env:") and valid_name(ref[4:])}
    if env and "url" not in entry:
        entry["env"] = env
    if "url" in entry and record.get("auth") == "header" and env.get("MCP_AUTH"):
        entry["headers"] = {"Authorization": "Bearer " + env["MCP_AUTH"]}
    return entry


def _sync_runtime_upsert(cfg: Any, name: str, record: Dict[str, Any],
                         changed: Optional[set[str]] = None,
                         previous: Optional[Dict[str, Any]] = None) -> None:
    """Mirror explicitly edited transport fields and preserve native metadata."""
    from qubit_cli.config import _CONFIG_LOCK
    from qubit_cli.web_server_profiles import _qubit_home_scope

    with _qubit_home_scope(runtime_home(cfg)), _CONFIG_LOCK:
        config = _load_runtime_config(cfg)
        servers = config.get("mcp_servers")
        if not isinstance(servers, dict):
            servers = {}
            config["mcp_servers"] = servers
        mirror = _runtime_entry(record, bool(record.get("enabled", False)))
        existing = servers.get(name)
        if not isinstance(existing, dict):
            servers[name] = mirror
        else:
            merged = {**existing, "enabled": mirror["enabled"]}
            changed = changed or set()
            if "tools" in changed:
                if "tools" in mirror:
                    merged["tools"] = mirror["tools"]
                else:
                    merged.pop("tools", None)
            if "transport" in changed and bool(existing.get("url")) != ("url" in mirror):
                obsolete = ("command", "args") if "url" in mirror else ("url", "auth", "oauth", "headers")
                for key in obsolete:
                    merged.pop(key, None)
                changed = changed | set(mirror)
            for key in ("url", "command", "args", "auth", "oauth"):
                if key in mirror and (key in changed or key not in merged):
                    merged[key] = mirror[key]
                elif key in changed:
                    merged.pop(key, None)
            if "auth" in changed and "oauth" not in mirror:
                merged.pop("oauth", None)
            if {"env", "auth", "transport"} & changed:
                prior_mirror = _runtime_entry(previous, False) if previous else {}
                for field in ("env", "headers"):
                    entries = dict(merged.get(field) or {})
                    for key, value in prior_mirror.get(field, {}).items():
                        if entries.get(key) == value:
                            entries.pop(key)
                    entries.update(mirror.get(field, {}))
                    if entries:
                        merged[field] = entries
                    else:
                        merged.pop(field, None)
            servers[name] = merged
        _save_runtime_config(config)


def _sync_runtime_remove(cfg: Any, name: str) -> None:
    """Drop one server without rewriting other native configuration."""
    from qubit_cli.config import _CONFIG_LOCK
    from qubit_cli.web_server_profiles import _qubit_home_scope

    with _qubit_home_scope(runtime_home(cfg)), _CONFIG_LOCK:
        config = _load_runtime_config(cfg)
        servers = config.get("mcp_servers")
        if isinstance(servers, dict) and name in servers:
            del servers[name]
            if not servers:
                config.pop("mcp_servers", None)
            _save_runtime_config(config)


def _commit(cfg: Any, data: Dict[str, Any], runtime_sync: Any) -> None:
    """Persist the dashboard store, then mirror to config.yaml; roll back on failure."""
    path = _store_path(cfg)
    prior = path.read_bytes() if path.is_file() else None
    _save(cfg, data)
    try:
        runtime_sync()
    except Exception as exc:  # noqa: BLE001 - typed, and the stores must not diverge
        if prior is None:
            try:
                path.unlink()
            except OSError:
                pass
        else:
            try:
                from qubit_cli.config import _write_env_lines
                _write_env_lines(path, [prior.decode("utf-8")], preserve_mode=False)
            except OSError:
                pass
        raise McpServerError(
            "MCP_RUNTIME_SYNC_FAILED",
            "the dashboard MCP store changed but the runtime mcp_servers config "
            f"could not be synced; the dashboard write was rolled back: {exc}",
        ) from exc
    RC.invalidate("mcp_servers")


def _bounded(value: Any, limit: int = MAX_FIELD_CHARS) -> str:
    return str(value or "").strip()[:limit]


def _cfg_timeout(cfg: Any, key: str, fallback: float,
                 maximum: float = MC.MAX_TIMEOUT_S) -> float:
    """Resolve a bounded timeout from ``mcp.<key>`` config, else ``fallback``.

    Optional plumbing only: an absent/invalid/non-positive value keeps the
    existing hardcoded default, and every value is clamped to the client's hard
    cap so config can never remove the timeout bound.
    """
    raw = None
    get = getattr(cfg, "get", None)
    if callable(get):
        try:
            raw = get("mcp", key, default=None)
        except Exception:  # noqa: BLE001 - config is never a gate
            raw = None
    try:
        value = float(raw) if raw is not None else float(fallback)
    except (TypeError, ValueError):
        value = float(fallback)
    if value <= 0:
        value = float(fallback)
    return max(0.1, min(value, float(maximum)))


def _audit(op: str, actor: str, detail: Dict[str, Any]) -> None:
    """Redacted audit event; credential values are never passed in."""
    from .logging_setup import log_event

    try:
        log_event(f"mcp.{op}", actor=actor,
                  **{k: _bounded(v, 160) for k, v in detail.items()})
    except Exception:
        pass


def _estop(cfg: Any) -> bool:
    """Same durable latch probe every other surface observes (fail closed)."""
    try:
        from .plugins import estop_engaged
        return bool(estop_engaged(cfg))
    except Exception:
        return True


def _check_name(name: str) -> str:
    clean = _bounded(name, 64)
    if not _NAME_RE.match(clean):
        raise McpServerError("MCP_BAD_INPUT",
                             "name must match ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
    return clean


def normalize_tools_filter(raw: object) -> Optional[Dict[str, List[str]]]:
    """Validate/normalize an upstream ``tools`` filter (``include``/``exclude``).

    ``include`` is a whitelist (an explicit ``[]`` is a real block-all filter);
    when ``include`` is present it wins over ``exclude`` — the same contract the
    vendored runtime's ``mcp_tool_registration`` reader implements. ``exclude:
    []`` clears the filter (``None``).
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise McpServerError(
            "MCP_BAD_INPUT",
            "tools filter must be an object with optional 'include' or 'exclude' lists")
    out: Dict[str, List[str]] = {}
    for key in ("include", "exclude"):
        if key not in raw or raw[key] is None:
            continue
        items = raw[key]
        if not isinstance(items, (list, tuple)):
            raise McpServerError("MCP_BAD_INPUT", f"tools.{key} must be a list of tool names")
        if len(items) > MAX_CAPABILITIES:
            raise McpServerError("MCP_BAD_INPUT",
                                 f"tools.{key} may list at most {MAX_CAPABILITIES} names")
        cleaned: List[str] = []
        for item in items:
            if not isinstance(item, str) or not item.strip():
                raise McpServerError("MCP_BAD_INPUT",
                                     f"tools.{key} entries must be non-empty strings")
            name = item.strip()
            if len(name) > 128 or any(ord(ch) < 32 for ch in name):
                raise McpServerError("MCP_BAD_INPUT",
                                     f"tools.{key} entries must be bounded tool names")
            cleaned.append(name)
        cleaned = list(dict.fromkeys(cleaned))
        if key == "include" or cleaned:
            out[key] = cleaned
    if "include" in out:
        out.pop("exclude", None)
    return out or None


def _validate(record: Dict[str, Any]) -> Dict[str, Any]:
    transport = _bounded(record.get("transport", "stdio"), 16).lower()
    if transport not in _TRANSPORTS:
        raise McpServerError("MCP_BAD_INPUT",
                             f"transport must be one of {_TRANSPORTS}")
    auth = _bounded(record.get("auth", record.get("auth_type", "none")), 16).lower()
    if auth not in _AUTHS:
        raise McpServerError("MCP_BAD_INPUT", f"auth must be one of {_AUTHS}")
    out: Dict[str, Any] = {"transport": transport, "auth": auth}
    if transport == "stdio":
        command = _bounded(record.get("command", ""), 256)
        if not command:
            raise McpServerError("MCP_BAD_INPUT",
                                 "a stdio server needs a command")
        out["command"] = command
        args = record.get("args") or []
        if not isinstance(args, (list, tuple)):
            raise McpServerError("MCP_BAD_INPUT", "args must be a list")
        out["args"] = [_bounded(a, 256) for a in args][:64]
    else:
        url = _bounded(record.get("url", ""), 512)
        if not re.match(r"^https?://", url):
            raise McpServerError("MCP_BAD_INPUT",
                                 "an http server needs an http(s) url")
        out["url"] = url
    oauth = record.get("oauth")
    if oauth is not None:
        if not isinstance(oauth, dict):
            raise McpServerError("MCP_BAD_INPUT",
                                 "oauth must be a mapping")
        if auth != "oauth":
            raise McpServerError("MCP_BAD_INPUT",
                                 "oauth is only valid with auth 'oauth'")
        clean_oauth: Dict[str, Any] = {}
        for key, value in list(oauth.items())[:16]:
            clean_key = _bounded(key, 64)
            if not clean_key:
                continue
            if isinstance(value, bool) or not isinstance(value, (str, int)):
                raise McpServerError(
                    "MCP_BAD_INPUT",
                    "oauth values must be strings or integers")
            clean_oauth[clean_key] = (
                _bounded(value, 512) if isinstance(value, str) else value)
        if clean_oauth:
            out["oauth"] = clean_oauth
    env = record.get("env") or {}
    if isinstance(env, dict):
        refs: Dict[str, str] = {}
        for key, value in list(env.items())[:64]:
            ref = _bounded(value, 256)
            if not _REF_RE.match(ref):
                raise McpServerError(
                    "SECRET_WRITE_REFUSED",
                    f"env {key!r} must be a vault:/env:/file: reference, never "
                    "a raw secret value")
            refs[_bounded(key, 128)] = ref
        if refs:
            out["env"] = refs
    caps = record.get("capabilities", record.get("allowed_tools"))
    if caps is not None:
        if isinstance(caps, str):
            caps = [caps]
        if not isinstance(caps, (list, tuple)):
            raise McpServerError("MCP_BAD_INPUT",
                                 "capabilities must be a list of tool names")
        clean_caps: List[str] = []
        for item in list(caps)[:MAX_CAPABILITIES]:
            name = _bounded(item, 128)
            if not name or not _CAP_RE.match(name):
                raise McpServerError(
                    "MCP_BAD_INPUT",
                    "capabilities entries must be tool names matching "
                    "^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}$")
            clean_caps.append(name)
        out["capabilities"] = clean_caps
    if "tools" in record:
        raw_tools = record.get("tools")
        if raw_tools is not None:
            clean_tools = normalize_tools_filter(raw_tools)
            if clean_tools is not None:
                out["tools"] = clean_tools
    # ``enabled`` is part of the persisted record, not a transient request
    # field: carry it through validation so a create-with-enabled persists and
    # an edit never silently disables an enabled server (D-2).
    out["enabled"] = bool(record.get("enabled", False))
    return out


def _invocable(rec: Dict[str, Any]) -> bool:
    """True when the record passes the shared capability/allowlist gate."""
    return MC.is_invocable(rec)


# ---------------------------------------------------------------------------
# Connectivity evidence — the cached discovery state (read-only, best-effort)
#
# ``connected`` is derived from the SAME cross-process record the agent's MCP
# tool layer consults: the vendored per-server schema cache
# (``tools/mcp_schema_cache``) is written ONLY after a live ``tools/list``
# connect (``tools/mcp_tool_registration._write_schema_cache``). Reading it is
# one small file and opens NO connection, so the dashboard list reflects a real
# live discovery without spawning a probe per row. The on-demand ``/test`` and
# ``/resources`` reads remain the live connectivity checks. Every read is
# strictly fail-soft: an absent/corrupt cache is "nothing recorded", never a
# raise.
# ---------------------------------------------------------------------------
def _discovered_servers() -> Dict[str, Any]:
    """Best-effort map of servers with a recorded live-discovery manifest.

    Returns ``{server_name: cache_entry}`` for every server whose
    ``tools/list`` was successfully connected and recorded. Never raises.
    """
    try:
        from . import qubit_runtime as QR

        QR.ensure_path()
        from tools.mcp_schema_cache import _load_all  # type: ignore

        data = _load_all()
    except Exception:  # noqa: BLE001 - evidence is best-effort, never a gate
        return {}
    out: Dict[str, Any] = {}
    if isinstance(data, dict):
        for name, entry in data.items():
            if isinstance(entry, dict) and entry.get("fingerprint"):
                out[str(name)] = entry
    return out


def _is_connected(rec: Dict[str, Any],
                  discovered: Optional[Dict[str, Any]] = None) -> bool:
    """True when the server has a recorded live-discovery manifest."""
    name = str(rec.get("name") or "").strip()
    if not name:
        return False
    if discovered is None:
        discovered = _discovered_servers()
    return name in discovered


def _public(rec: Dict[str, Any],
            connected: Optional[bool] = None) -> Dict[str, Any]:
    ready = _invocable(rec)
    if connected is None:
        connected = _is_connected(rec)
    return {
        "name": rec.get("name"),
        "transport": rec.get("transport", "stdio"),
        "auth": rec.get("auth", "none"),
        "command": rec.get("command"),
        "args": list(rec.get("args") or []),
        "url": rec.get("url"),
        "env": dict(rec.get("env") or {}),
        "capabilities": list(rec.get("capabilities") or []),
        "tools": rec.get("tools"),
        "enabled": bool(rec.get("enabled", False)),
        "connected": bool(connected),
        "invocable": ready,
        "invocation_code": INVOKE_READY_CODE if ready else INVOKE_OPERATOR_CODE,
        "status": ("connected" if connected else "configured-not-connected"),
        "source": "qubit-registry",
        # A registry row is the canonical store's own record: enable/disable
        # (``set_enabled``) can act on it. Config-declared rows override this to
        # False (PRB-01: they are read-only inventory).
        "editable": True,
        "error": None,
    }


def _boolish(value: Any, default: bool = True) -> bool:
    """Parse the runtime's bool-ish ``enabled`` value (absent/null = on)."""
    if value is None:
        return default
    if isinstance(value, (bool, int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return default


def _runtime_config_path(cfg: Any) -> Optional[Path]:
    """``<QUBIT_HOME>/config.yaml`` for this cfg, or None when unresolvable.

    The MCP client reads the runtime home's own config.yaml; reading the
    voicebridge ``voice.yaml`` here is what hid live servers before. The
    resolver only publishes the home into the environment (no file writes).
    """
    try:
        return runtime_home(cfg) / "config.yaml"
    except Exception:  # noqa: BLE001 - inventory is best-effort
        return None


def _runtime_config_servers(cfg: Any) -> Dict[str, Dict[str, Any]]:
    """Top-level ``mcp_servers`` from the runtime config.yaml, normalised.

    Read-only: the file is parsed, never written. Only connectivity metadata is
    carried; raw ``env`` values are deliberately dropped (a config may hold a
    literal credential — the dashboard never returns one).
    """
    path = _runtime_config_path(cfg)
    if path is None or not path.is_file():
        return {}
    import yaml

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, TypeError, yaml.YAMLError):
        return {}
    servers = raw.get("mcp_servers") if isinstance(raw, dict) else None
    if not isinstance(servers, dict):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for name, entry in servers.items():
        name = str(name or "").strip()
        if not name:
            continue
        entry = entry if isinstance(entry, dict) else {}
        url = str(entry.get("url") or "").strip()
        command = str(entry.get("command") or "").strip()
        args = entry.get("args")
        auth = str(entry.get("auth") or "none").strip().lower()
        tools = None
        if isinstance(entry.get("tools"), dict):
            try:
                tools = normalize_tools_filter(entry.get("tools"))
            except McpServerError:
                tools = None
        out[name] = {
            "name": name,
            "transport": "http" if url else "stdio",
            "auth": auth if auth in _AUTHS else "none",
            "command": command or None,
            "args": [str(a) for a in args] if isinstance(args, (list, tuple)) else [],
            "url": url or None,
            "enabled": _boolish(entry.get("enabled"), default=True),
            # Raw env values stay unread by the served surface.
            "env": {},
            "capabilities": [],
            "tools": tools,
            "source": "qubit-config",
        }
    return out


def _runtime_changed(record: Dict[str, Any], native: Optional[Dict[str, Any]]) -> bool:
    """Detect transport or enabled-state drift without adopting a new endpoint."""
    if native is None:
        return bool(record.get("runtime_mirrored"))
    fields = ("transport", "command", "url", "args", "enabled", "tools")
    return any((record.get(key) or None) != (native.get(key) or None)
               for key in fields)


def _config_get(cfg: Any, *path: str, default: Any = None) -> Any:
    """Read a dotted path from a dict or config object (kwargs-safe)."""
    if isinstance(cfg, dict):
        cur: Any = cfg
        for key in path:
            if not isinstance(cur, dict) or key not in cur:
                return default
            cur = cur[key]
        return cur
    getter = getattr(cfg, "get", None)
    if callable(getter):
        try:
            return getter(*path, default=default)
        except TypeError:
            try:
                return getter(*path)
            except Exception:
                return default
        except Exception:
            return default
    return default


def config_server_records(cfg: Any, *,
                          native: Optional[Dict[str, Dict[str, Any]]] = None
                          ) -> Dict[str, Dict[str, Any]]:
    """Operator-declared MCP servers with their real transport + enabled state.

    The MCP CLIENT reads the runtime home's top-level ``mcp_servers`` key
    (``qubit_runtime/tools/mcp_tool_config.py::_load_mcp_config``); this reader
    must agree or the dashboard lists a different set of servers than the one
    that actually connects. Before this, live servers (``rea``, ``memelord``)
    were listed as ``enabled: false`` with no transport because only the
    voicebridge ``voice.yaml`` was consulted. The legacy nested ``mcp.servers``
    shape is still accepted so a pre-existing declaration stays visible, but it
    remains inventory-only (the runtime client does not load it). PRB-01:
    read-only; never written, never a second authority.
    """
    records = _runtime_config_servers(cfg) if native is None else dict(native)
    legacy = None if profile_home() else _config_get(cfg, "mcp", "servers", default=None)
    if isinstance(legacy, dict):
        for name, entry in legacy.items():
            name = str(name or "").strip()
            if not name or name in records:
                continue
            entry = entry if isinstance(entry, dict) else {}
            url = str(entry.get("url") or "").strip()
            command = str(entry.get("command") or "").strip()
            args = entry.get("args")
            auth = str(entry.get("auth") or "none").strip().lower()
            records[name] = {
                "name": name,
                "transport": "http" if url else "stdio",
                "auth": auth if auth in _AUTHS else "none",
                "command": command or None,
                "args": [str(a) for a in args] if isinstance(args, (list, tuple)) else [],
                "url": url or None,
                # The runtime client never loads this shape: inventory-only.
                "enabled": False,
                "env": {},
                "capabilities": [],
                "tools": None,
                "source": "qubit-config",
            }
    elif isinstance(legacy, list):
        for item in legacy:
            name = str(item if isinstance(item, str)
                       else item.get("name", "") if isinstance(item, dict) else "")
            name = name.strip()
            if name and name not in records:
                records[name] = {
                    "name": name, "transport": "stdio", "auth": "none",
                    "command": None, "args": [], "url": None,
                    "enabled": False, "env": {}, "capabilities": [],
                    "tools": None, "source": "qubit-config",
                }
    return records


def config_server_names(cfg: Any) -> List[str]:
    """Operator-declared MCP server names from the runtime config (read-only)."""
    return sorted(config_server_records(cfg))


def _cached_runtime_status(configured: Dict[str, Dict[str, Any]]
                           ) -> Dict[str, Dict[str, Any]]:
    """Per-server runtime status from the agent's cached state (never connects).

    The vendored ``get_mcp_status`` only reads already-cached runtime state, so
    a parked/failed/connecting server becomes visible without a probe, a
    reconnect, or a retry storm. It is process-local: a separate dashboard
    process has no agent connections and returns nothing, which is honest —
    callers then keep the discovery-cache-derived state.
    """
    try:
        from . import qubit_runtime as QR

        QR.ensure_path()
        from tools.mcp_tool_discovery import get_mcp_status  # type: ignore

        from qubit_constants import get_qubit_home_override, get_process_qubit_home

        target = get_qubit_home_override()
        include_runtime = target is None or Path(target) == get_process_qubit_home()
        rows = get_mcp_status(dict(configured), include_runtime=include_runtime)
    except Exception:  # noqa: BLE001 - status is best-effort, never a gate
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if name:
            out[name] = row
    return out


_CATALOG_OAUTH_URLS: Optional[Dict[str, Dict[str, str]]] = None


def _catalog_oauth_urls() -> Dict[str, Dict[str, str]]:
    """Reviewed catalog HTTP entries keyed by normalized URL (read-only, cached).

    Lets the inventory flag a legacy hand-written entry that points at a
    reviewed OAuth server but lacks ``auth: oauth`` — the Airtable row the
    dashboard catalog used to write. No network, no config write; failures
    return ``{}`` and the row keeps its honest configured state.
    """
    global _CATALOG_OAUTH_URLS
    if _CATALOG_OAUTH_URLS is not None:
        return _CATALOG_OAUTH_URLS
    out: Dict[str, Dict[str, str]] = {}
    try:
        from . import qubit_runtime as QR

        QR.ensure_path()
        from qubit_cli import mcp_catalog  # type: ignore

        for entry in mcp_catalog.list_catalog():
            if str(getattr(entry.transport, "type", "")).lower() != "http":
                continue
            url = str(getattr(entry.transport, "url", "") or "").strip().rstrip("/")
            if url:
                out[url] = {"name": str(getattr(entry, "name", "") or ""),
                            "auth": str(getattr(entry.auth, "type", "") or "none").lower()}
    except Exception:  # noqa: BLE001 - inventory must never fail on the catalog
        out = {}
    _CATALOG_OAUTH_URLS = out
    return out


def _oauth_login_hint(name: str, rec: Dict[str, Any]) -> Optional[str]:
    """Typed guidance for an enabled OAuth server with no cached token.

    Read-only: checks the token cache (one ``stat``/read of the per-server
    token file) and never connects or starts a flow. A separate dashboard
    process has no agent connection state, so without this a ``login-required``
    server would render as a bare "not connected" with no actionable reason.
    Returns ``None`` when tokens exist or the state cannot be read (fail-open —
    never fabricate a login requirement).
    """
    if str(rec.get("auth") or "").lower() != "oauth":
        return None
    if not bool(rec.get("enabled", False)):
        return None
    try:
        from . import qubit_runtime as QR

        QR.ensure_path()
        from tools.mcp_oauth import QubitTokenStorage  # type: ignore

        if QubitTokenStorage(name).has_cached_tokens():
            return None
    except Exception:  # noqa: BLE001 - never fabricate a login-required state
        return None
    return (f"No cached OAuth credential for '{name}'. Run `qubit mcp login {name}` "
            "in a terminal to authorize; this process cannot open the browser "
            "flow.")


def _list_servers_uncached(cfg: Any) -> Dict[str, Any]:
    """Configured MCP servers (canonical registry + read-only config records).

    PRB-01: this is the ONE MCP read authority. Dashboard GET, CLI
    ``qubit mcp status``, voice ``mcp``, and ``integration_status.mcp_status``
    all resolve here; ``config_server_records`` is a read-only inventory that is
    merged so a pre-existing operator declaration keeps its real transport and
    enabled state instead of rendering as a disabled empty row.
    """
    data = _load(cfg)
    rows: List[Dict[str, Any]] = []
    seen = set()
    # One read of the cached discovery state for the whole listing (no
    # connection per row; a server whose live tools/list was recorded reads
    # connected, everything else stays honestly disconnected).
    discovered = _discovered_servers()
    native_records = _runtime_config_servers(cfg)
    config_records = config_server_records(cfg, native=native_records)
    changed = set()
    for name, rec in sorted(data["servers"].items()):
        if not isinstance(rec, dict):
            continue
        row = _public(rec, connected=name in discovered)
        native = native_records.get(name)
        if _runtime_changed(rec, native):
            changed.add(name)
            row.update(enabled=bool(native and native["enabled"]), connected=False,
                       invocable=False, invocation_code=CONFIG_CHANGED,
                       status="config-changed", error=_CONFIG_CHANGED_DETAIL)
        rows.append(row)
        seen.add(name)
    for name, rec in sorted(config_records.items()):
        if name in seen:
            continue
        row = _public(rec, connected=name in discovered)
        row["source"] = "qubit-config"
        # Operator-declared rows keep their native configuration authority.
        row["editable"] = False
        rows.append(row)
        seen.add(name)
    # Merge cached runtime state (parked/failed/connecting/lazy) without ever
    # opening a connection. Only fields the served row already has are changed.
    runtime = _cached_runtime_status(
        {name: rec for name, rec in config_records.items()}
        | {name: rec for name, rec in data["servers"].items()
           if isinstance(rec, dict) and name not in config_records})
    if runtime:
        for row in rows:
            name = str(row.get("name"))
            if name in changed:
                continue
            status_row = runtime.get(name)
            if not status_row:
                continue
            status = str(status_row.get("status") or "")
            if status and status != "configured":
                row["status"] = status
            if status_row.get("connected"):
                row["connected"] = True
            error = status_row.get("error")
            if error:
                try:
                    row["error"] = _redact_probe(error)[:240]
                except Exception:  # noqa: BLE001 - display must not fail
                    row["error"] = str(error)[:240]
    # Typed OAuth guidance for an entry with no runtime state here (the
    # dashboard is a separate process) or a legacy entry that predates the
    # OAuth marker. Both are read-only checks: the reviewed catalog and the
    # token cache, never a connection or a fabricated login result.
    catalog_oauth = _catalog_oauth_urls()
    for row in rows:
        if row["name"] in changed:
            continue
        if row.get("connected") or not bool(row.get("enabled", False)):
            continue
        name = str(row.get("name") or "")
        status = str(row.get("status") or "")
        error = str(row.get("error") or "")
        if str(row.get("auth") or "").lower() != "oauth":
            reviewed = catalog_oauth.get(
                str(row.get("url") or "").strip().rstrip("/"))
            if reviewed and reviewed.get("auth") == "oauth" and status not in (
                    "connecting", "login-required", "misconfigured-oauth"):
                if "auth: oauth" not in error:
                    row["status"] = "misconfigured-oauth"
                    row["error"] = (
                        f"Reviewed catalog server '{reviewed.get('name') or name}' is an "
                        f"OAuth 2.1 server, but this entry has no `auth: oauth`. Set "
                        f"`mcp_servers.{name}.auth: oauth` in config.yaml, then run "
                        f"`qubit mcp login {name}`; retrying without a provider cannot "
                        "succeed.")
            continue
        hint = _oauth_login_hint(name, row)
        if not hint:
            continue
        if status in ("failed", "unavailable", "login-required"):
            if "mcp login" not in error.lower():
                row["error"] = (error + " " + hint).strip()[:240]
        elif status in ("", "configured", "configured-not-connected"):
            row["status"] = "login-required"
            row["error"] = hint
    return {"schema": SCHEMA, "servers": rows, "total": len(rows)}


def list_servers(cfg: Any) -> Dict[str, Any]:
    """Cached read of the ONE MCP inventory (dashboard/CLI/voice/status).

    The canonical read merges the registry, the read-only runtime config, the
    recorded discovery cache and the reviewed catalog; on a warm dashboard that
    is the expensive part of both ``/api/mcp/servers`` and the runtime status
    inventory. The cache key includes the registry file, the runtime
    ``config.yaml`` and the schema cache, so a write through any of those
    invalidates the next read even from another process. :func:`upsert`,
    :func:`delete`, :func:`set_enabled` and discovery also invalidate eagerly.
    """
    try:
        home = runtime_home(cfg)
        runtime_cfg = home / "config.yaml"
        schema_cache = home / "cache" / "mcp_schema_cache.json"
    except Exception:  # noqa: BLE001 - still cacheable by config identity
        runtime_cfg = None
        schema_cache = None
    key = RC.cfg_key(
        cfg, "mcp_servers", _store_path(cfg), runtime_cfg,
        RC.stamp_of(_store_path(cfg), runtime_cfg, schema_cache))
    hit = RC.get(key)
    if hit is not None:
        return hit
    out = _list_servers_uncached(cfg)
    RC.put(key, out, RC.ttl_seconds("mcp_servers", 300.0))
    return out


def sanitize_catalog_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """De-brand one MCP catalog entry at the served boundary (overlay).

    The catalog is authored by the vendored ``qubit_runtime/optional-mcps/
    **/manifest.yaml`` files, which are the provenance record and stay
    byte-faithful. This normalizes only the *visible* prose fields
    (``name`` / ``description`` / ``post_install``) for the dashboard, so the
    MCP page never renders a legacy vendor name as product copy.

    The real third-party install source (``source`` / ``install_url``) is
    retained verbatim — it is genuine provenance and must never be fabricated
    into a Qubit URL. The dashboard presents those links as third-party with
    neutral link text (``frontend/qubit-web/src/pages/McpPage.tsx``).

    NOTE (rebase debt): the served catalog comes from
    ``qubit_compat.h_mcp_catalog_live`` (not owned here); that handler should
    route its entries through this normalizer. Until then the MCP page applies
    the equivalent de-brand at the React render boundary.
    """
    from .qubit_plugins import _rebrand_product

    out = dict(entry)
    for key in ("name", "description", "post_install"):
        value = out.get(key)
        if isinstance(value, str):
            out[key] = _rebrand_product(value)
    return out


def upsert(cfg: Any, name: str, fields: Dict[str, Any],
           confirmed: bool = False) -> Dict[str, Any]:
    clean = _check_name(name)
    with registry_write(cfg):
        data = _load(cfg)
        servers = data["servers"]
        if clean not in servers and len(servers) >= MAX_SERVERS:
            raise McpServerError("MCP_LIMIT", f"server limit ({MAX_SERVERS}) reached")
        existing = servers.get(clean) if isinstance(servers.get(clean), dict) else {}
        merged = {**existing, **fields, "name": clean}
        if "auth_type" in fields and "auth" not in fields:
            merged["auth"] = fields["auth_type"]
        if "auth" in merged and merged["auth"] != "oauth" and "oauth" not in fields:
            merged.pop("oauth", None)
        merged["enabled"] = bool(fields.get("enabled", existing.get("enabled",
                                                                   False)))
        merged.pop("confirm", None)
        clean_record = _validate(merged)
        clean_record["name"] = clean
        clean_record["runtime_mirrored"] = True
        clean_record["updated_at"] = time.time()
        servers[clean] = clean_record
        changed = set(fields)
        if not existing and clean_record["transport"] == "stdio":
            # A new registration owns its argument vector, including an empty one.
            changed.add("args")
        if "auth_type" in changed:
            changed.add("auth")
        _commit(cfg, data, lambda: _sync_runtime_upsert(cfg, clean, clean_record, changed, existing))
        return {"state": "OK", "server": _public(clean_record)}


def delete(cfg: Any, name: str) -> Dict[str, Any]:
    clean = _check_name(name)
    with registry_write(cfg):
        data = _load(cfg)
        existed = clean in data["servers"]
        if not existed and clean in config_server_records(cfg):
            raise McpServerError("MCP_CONFIG_READ_ONLY", "Edit the server in its runtime configuration.")
        if existed:
            native = _runtime_config_servers(cfg).get(clean)
            record = data["servers"][clean]
            if native is not None and isinstance(record, dict) and _runtime_changed(record, native):
                raise McpServerError(CONFIG_CHANGED, _CONFIG_CHANGED_DETAIL)
        data["servers"].pop(clean, None)
        if existed:
            _commit(cfg, data, lambda: _sync_runtime_remove(cfg, clean))
        return {"state": "OK", "name": clean, "removed": existed}


def set_enabled(cfg: Any, name: str, enabled: bool) -> Dict[str, Any]:
    clean = _check_name(name)
    with registry_write(cfg):
        data = _load(cfg)
        rec = data["servers"].get(clean)
        if not isinstance(rec, dict):
            raise McpServerError("MCP_NOT_FOUND", f"no registered server {clean!r}")
        if _runtime_changed(rec, _runtime_config_servers(cfg).get(clean)):
            raise McpServerError(CONFIG_CHANGED, _CONFIG_CHANGED_DETAIL)
        rec["enabled"] = bool(enabled)
        rec["runtime_mirrored"] = True
        rec["updated_at"] = time.time()
        _commit(cfg, data, lambda: _sync_runtime_upsert(cfg, clean, rec))
        return {"state": "OK", "server": _public(rec)}


def set_tools_filter(cfg: Any, name: str, *, include: Any = None,
                     exclude: Any = None) -> Optional[Dict[str, List[str]]]:
    """Persist an upstream-shaped ``tools`` include/exclude filter for a server.

    Registry-owned rows update ``<state_dir>/mcp_servers.json`` and mirror the
    filter into the runtime config ``mcp_servers.<name>.tools``; config-only
    rows update their own runtime config entry in place. Invalid filters raise
    ``MCP_BAD_INPUT`` before any write; managed installs raise
    ``MCP_CONFIG_MANAGED``. Returns the normalized filter (``None`` = cleared).
    """
    clean = _check_name(name)
    raw: Dict[str, Any] = {}
    if include is not None:
        raw["include"] = include
    if exclude is not None:
        raw["exclude"] = exclude
    normalized = normalize_tools_filter(raw if raw else None)
    with registry_write(cfg):
        data = _load(cfg)
        rec = data["servers"].get(clean)
        if isinstance(rec, dict):
            if _runtime_changed(rec, _runtime_config_servers(cfg).get(clean)):
                raise McpServerError(CONFIG_CHANGED, _CONFIG_CHANGED_DETAIL)
            updated = {**rec, "runtime_mirrored": True, "updated_at": time.time()}
            if normalized is None:
                updated.pop("tools", None)
            else:
                updated["tools"] = normalized
            data["servers"][clean] = updated
            _commit(cfg, data,
                    lambda: _sync_runtime_upsert(cfg, clean, updated, {"tools"}, rec))
            return normalized
        records = config_server_records(cfg)
        if clean not in records:
            raise McpServerError("MCP_NOT_FOUND", f"no configured server {clean!r}")
        from qubit_cli.config import _CONFIG_LOCK
        from qubit_cli.web_server_profiles import _qubit_home_scope

        with _qubit_home_scope(runtime_home(cfg)), _CONFIG_LOCK:
            config = _load_runtime_config(cfg)
            servers = config.get("mcp_servers")
            if not isinstance(servers, dict) or not isinstance(servers.get(clean), dict):
                raise McpServerError(
                    "MCP_CONFIG_READ_ONLY",
                    "Edit the server in its runtime configuration.")
            entry = dict(servers[clean])
            if normalized is None:
                entry.pop("tools", None)
            else:
                entry["tools"] = normalized
            servers[clean] = entry
            config["mcp_servers"] = servers
            _save_runtime_config(config)
    RC.invalidate("mcp_servers")
    return normalized


def _redact_probe(text: object) -> str:
    """Redact a probe/error string before it can reach a served response.

    B4-05: the dashboard MCP test body echoes probe failures verbatim, and a
    connection error can embed an ``Authorization`` header value. Delegate to
    the vendored ``redact_mcp_probe_text`` (the reference's own redactor, which
    masks recognized credential header fields + bare auth schemes and then runs
    the generic secret redactor); fall back to the overlay redactor if the fork
    is unavailable. Never raises — an unexpected failure fails closed.
    """
    raw = "" if text is None else str(text)
    if not raw:
        return raw
    try:
        from . import qubit_runtime as QR

        QR.ensure_path()
        from qubit_cli.mcp_config import redact_mcp_probe_text  # type: ignore

        return str(redact_mcp_probe_text(raw))
    except Exception:  # noqa: BLE001 - fail closed, never raise
        try:
            from .redaction import redact_text

            return str(redact_text(raw))
        except Exception:  # noqa: BLE001
            return "«redacted»"


def _probe(cfg: Any, rec: Dict[str, Any], *, timeout_s: Optional[float] = None,
           requested_by: str = "cli:user") -> Dict[str, Any]:
    """Real ``tools/list`` probe through the brokered client.

    Returns a normalized result and never raises a client error: an unreachable
    server is a typed failure (:data:`MC.McpClientError` code), never a
    fabricated tool list. The record must already pass :func:`mcp_client.check_ready`
    (the caller enforces it); this is a read-only discovery.
    """
    if timeout_s is None:
        timeout_s = _cfg_timeout(cfg, "probe_timeout_s", PROBE_TIMEOUT_S)
    try:
        out = MC.discover_tools(cfg, rec, timeout_s=timeout_s,
                                requested_by=requested_by)
    except MC.McpClientError as exc:
        return {"connected": False, "tools": [], "code": exc.code,
                "state": "ERROR",
                "errors": [_redact_probe(f"{exc.code}: {exc.detail}")],
                "detail": _redact_probe(exc.detail)}
    tools = list(out.get("names") or [])
    return {"connected": True, "tools": tools, "code": DISCOVER_PROBE_CODE,
            "state": "OK", "errors": [],
            "detail": f"live tools/list returned {len(tools)} tool(s)"}


def _probeable(rec: Dict[str, Any]) -> bool:
    """True when the record is enabled + runnable enough for a real probe."""
    if not bool(rec.get("enabled")) or not MC.server_ready(rec):
        return False
    try:
        MC.check_ready(rec)
        return True
    except MC.McpClientError:
        return False


def _client_method(cfg: Any, rec: Dict[str, Any], op: str, params: Any, *,
                   timeout_s: Optional[float],
                   requested_by: str) -> Dict[str, Any]:
    """Dispatch one sanctioned method to its explicit brokered-client wrapper."""
    payload = params if isinstance(params, dict) else {}
    if op == MC.DISCOVERY_METHOD:
        return MC.discover_tools(cfg, rec, timeout_s=timeout_s,
                                 requested_by=requested_by)
    if op == MC.RESOURCE_LIST_METHOD:
        return MC.list_resources(cfg, rec, timeout_s=timeout_s,
                                 requested_by=requested_by)
    if op == MC.RESOURCE_READ_METHOD:
        return MC.read_resource(cfg, rec, str(payload.get("uri") or ""),
                                timeout_s=timeout_s,
                                requested_by=requested_by)
    if op == MC.PROMPT_LIST_METHOD:
        return MC.list_prompts(cfg, rec, timeout_s=timeout_s,
                               requested_by=requested_by)
    if op == MC.RESOURCE_TEMPLATES_METHOD:
        return MC.list_resource_templates(cfg, rec, timeout_s=timeout_s,
                                          requested_by=requested_by)
    if op == MC.PROMPT_GET_METHOD:
        args = payload.get("arguments")
        return MC.get_prompt(cfg, rec, str(payload.get("name") or ""),
                             arguments=args if isinstance(args, dict) else None,
                             timeout_s=timeout_s, requested_by=requested_by)
    # Unreachable: invoke_method validates op against OPERATION_METHODS first.
    raise McpServerError("MCP_BAD_INPUT",
                         f"method {op!r} is not a sanctioned client method")


def test(cfg: Any, name: str, *, probe: bool = True,
         timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """Validate a recorded server, then verify it live with a real ``tools/list``.

    The local config is validated first (a typed ``MCP_BAD_INPUT`` record is not
    a success). When the server is enabled and runnable, ``probe`` (default
    True) opens the brokered stdio/http connection and asks the live server for
    its ``tools/list``; the returned ``tools`` are exactly what the server
    advertised, and an unreachable server is the client's typed error
    (``connected`` stays False, ``tools`` stays empty — never a fabricated
    tool). A disabled or unrunnable server is inventory-only and is not probed
    (``MCP_NOT_CONNECTED``).
    """
    clean = _check_name(name)
    rec = _stored_record(cfg, clean)
    if not isinstance(rec, dict):
        # A server declared only in the operator's config is still real
        # inventory: validate it locally rather than 404ing.
        configured = set(config_server_names(cfg))
        if clean not in configured:
            raise McpServerError("MCP_NOT_FOUND",
                                 f"no registered server {clean!r}")
        return {"state": "OK", "code": "MCP_NOT_CONNECTED", "name": clean,
                "valid": True, "ok": False, "connected": False, "tools": [],
                "errors": [],
                "probe": "local-validation", "network_probe": False,
                "detail": "config-declared server; inventory is locally valid; "
                          "Qubit does not open an unauthenticated connection"}
    errors: List[str] = []
    try:
        _validate(rec)
    except McpServerError as exc:
        errors.append(_redact_probe(exc.detail))
    out: Dict[str, Any] = {
        "state": "OK" if not errors else "INVALID",
        "code": "MCP_NOT_CONNECTED",
        "name": clean,
        "valid": not errors,
        # Honest success flag: only a probe that actually connected is a
        # success. The dashboard keys its success toast/panel on ``ok``; a
        # locally-valid but unconnected server must not read as connected.
        "ok": False,
        "connected": False,
        "tools": [],
        "errors": errors,
        "probe": "local-validation",
        "network_probe": False,
        "detail": "config is recorded and locally valid; an unauthenticated MCP "
                  "connection is not opened",
    }
    if errors or not probe or not _probeable(rec):
        return out
    if _estop(cfg):
        out.update({
            "state": "BLOCKED",
            "code": INVOKE_ESTOP_CODE,
            "detail": "emergency stop is latched; the live tools/list probe was "
                      "not attempted",
        })
        return out
    result = _probe(cfg, rec, timeout_s=timeout_s)
    out.update({
        "ok": bool(result["connected"]),
        "connected": bool(result["connected"]),
        "tools": list(result["tools"]),
        "code": str(result["code"]),
        "state": "OK" if result["connected"] else "UNREACHABLE",
        "probe": "tools/list (live)",
        "network_probe": True,
        "detail": str(result["detail"]),
    })
    if result["errors"]:
        out["errors"] = errors + [str(e) for e in result["errors"]]
    return out


def discover(cfg: Any, name: str, *, persist: bool = False,
             confirmed: bool = False, confirmation_id: str = "",
             requested_by: str = "cli:user",
             timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """Real ``tools/list`` discovery through the brokered MCP client.

    Runs the same e-stop + shared-journal confirmation gate as a tool call. The
    server must be enabled and runnable. ``persist=True`` records the live
    server's tool names as the explicit ``capabilities`` allowlist (an
    operator-confirmed, audited act); the default only reports them. An
    unreachable server raises the client's typed :class:`McpServerError` code —
    no tool is ever invented.
    """
    clean = _check_name(name)
    _authorize(cfg, "mcp.discover", name=clean, confirmed=confirmed,
               confirmation_id=confirmation_id, requested_by=requested_by)
    rec = _stored_record(cfg, clean)
    if not isinstance(rec, dict):
        raise McpServerError(INVOKE_NOT_FOUND_CODE,
                             f"no registered server {clean!r}")
    try:
        MC.check_ready(rec)
    except MC.McpClientError as exc:
        _audit("discover.denied", requested_by,
               {"name": clean, "code": exc.code})
        raise McpServerError(exc.code, exc.detail) from exc
    result = _probe(cfg, rec, timeout_s=timeout_s, requested_by=requested_by)
    if not result["connected"]:
        _audit("discover.denied", requested_by,
               {"name": clean, "code": str(result["code"])})
        raise McpServerError(str(result["code"]), str(result["detail"]))
    tools = [t for t in result["tools"] if _CAP_RE.match(str(t))]
    tools = tools[:MAX_CAPABILITIES]
    if persist:
        with registry_write(cfg):
            stored = _stored_record(cfg, clean)
            if stored != rec:
                raise McpServerError(CONFIG_CHANGED, _CONFIG_CHANGED_DETAIL)
            data = _load(cfg)
            data["servers"][clean] = {**stored, "capabilities": tools, "updated_at": time.time()}
            _save(cfg, data)
            RC.invalidate("mcp_servers")
    _audit("discover", requested_by,
           {"name": clean, "tools": str(len(tools)), "persisted": str(persist)})
    row = next((s for s in list_servers(cfg).get("servers", [])
                if s.get("name") == clean), {})
    return {
        "state": "OK",
        "schema": DISCOVER_SCHEMA,
        "name": clean,
        "transport": str(rec.get("transport") or ""),
        "connected": True,
        "invocable": bool(row.get("invocable")),
        "tools": tools,
        "tool_count": len(tools),
        "persisted": bool(persist),
        "code": DISCOVER_PROBE_CODE,
        "requested_by": _bounded(requested_by, 64),
        "authority": ("voicebridge.mcp_client.discover_tools (brokered MCP "
                      "client; e-stop + shared confirmation)"),
        "detail": f"live tools/list returned {len(tools)} tool(s)",
    }


def set_auth_ref(cfg: Any, name: str, ref: str) -> Dict[str, Any]:
    """Record a credential REFERENCE for a server (never a raw secret).

    The reference is stored under ``env.MCP_AUTH`` and surfaces verbatim
    (reference only) through :func:`list_servers`, so the write and the read
    round-trip. The canonical client resolves ``env:``/``file:``/``oauth:``
    references; ``vault:`` is carried honestly but has no Qubit-side resolver
    (``voicebridge.mcp_client._resolve_ref``), so the connect fails closed
    rather than spoofing a credential. ``oauth:`` is never accepted here —
    it is written only by the approved-flow bridge (``qubit_compat``).
    """
    clean = _check_name(name)
    with registry_write(cfg):
        data = _load(cfg)
        rec = data["servers"].get(clean)
        if not isinstance(rec, dict):
            raise McpServerError("MCP_NOT_FOUND", f"no registered server {clean!r}")
        if _runtime_changed(rec, _runtime_config_servers(cfg).get(clean)):
            raise McpServerError(CONFIG_CHANGED, _CONFIG_CHANGED_DETAIL)
        value = _bounded(ref, 256)
        if not _REF_RE.match(value):
            raise McpServerError("SECRET_WRITE_REFUSED",
                                 "auth accepts a vault:/env:/file: reference only, "
                                 "never a raw token")
        prior = dict(rec)
        env = dict(rec.get("env") or {})
        env["MCP_AUTH"] = value
        rec["env"] = env
        rec["auth"] = "header"
        rec["runtime_mirrored"] = True
        rec.pop("oauth", None)
        rec["updated_at"] = time.time()
        _commit(cfg, data, lambda: _sync_runtime_upsert(cfg, clean, rec, {"auth", "env"}, prior))
        return {"state": "OK", "name": clean, "reference": value,
                "reference_set": True, "auth": "header"}


def auth_status(cfg: Any, name: str) -> Dict[str, Any]:
    """Read-only credential-reference status for one server (never a value).

    Resolves through the canonical registry so the read matches the write. The
    ``resolvable`` flag is honest: ``env:``/``file:`` resolve at connect time;
    ``vault:``/``ref:`` are carried but have no Qubit-side resolver.
    """
    clean = _check_name(name)
    row = next((s for s in list_servers(cfg).get("servers", [])
                if s.get("name") == clean), None)
    if row is None:
        raise McpServerError(INVOKE_NOT_FOUND_CODE,
                             f"no registered server {clean!r}")
    ref = str((row.get("env") or {}).get("MCP_AUTH", "") or "")
    resolvable = False
    if ref:
        try:
            from . import env_store as ES

            resolvable = ES.is_resolvable_reference(ref)
        except Exception:  # noqa: BLE001 - status read never fails hard
            resolvable = False
    return {"state": "OK", "name": clean, "auth": row.get("auth", "none"),
            "reference_set": bool(ref), "reference": ref or None,
            "resolvable": resolvable}


# ---------------------------------------------------------------------------
# Client invocation (fail-closed)
#
# ``invoke`` is the ONE entry point for a tool call and ``invoke_method`` for the
# sanctioned server-level methods (``tools/list`` discovery, resources/prompts).
# Both run the shared durable confirmation + audit gate first; a server that is
# not enabled/runnable (or, for a tool call, does not allowlist the tool)
# returns the typed ``MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED`` refusal naming
# the exact prerequisite, and nothing is connected or spawned. Only when the
# gate passes is the brokered client transport opened (bounded timeout; stdio
# process group killed on timeout; output redacted). No credential value is read,
# returned, or logged (only ``env:``/``file:``/``vault:`` references are ever
# present in the registry).
# ---------------------------------------------------------------------------
def _approval_journal(cfg: Any):
    from .approvals import ApprovalJournal

    return ApprovalJournal(Path(cfg.state_dir()) / "approvals.jsonl",
                           default_ttl_s=120.0)


def _invocation_approval_lock(cfg: Any):
    from qubit_cli.config import _env_write_lock

    # Serialize MCP settlement separately from ApprovalJournal's own lock.
    # Journal writes acquire approvals.jsonl.lock while this guard is held.
    return _env_write_lock(Path(cfg.state_dir()) / "mcp-invocation-approvals")


def _consume_journal_approval(cfg: Any, capability: str, confirmation_id: str,
                              scope: Dict[str, str], request_proof: str = "") -> bool:
    from .approvals import EXECUTING, IN_PROGRESS

    with _invocation_approval_lock(cfg):
        journal = _approval_journal(cfg)
        item = journal.get(confirmation_id.strip())
        if item is None or item.decision not in (None, "approve"):
            return False
        meta = item.meta or {}
        if item.capability == DASHBOARD_INVOKE_APPROVAL:
            if (capability != "mcp.invoke" or not request_proof
                    or not hmac.compare_digest(str(meta.get("request_proof", "")), request_proof)):
                return False
        elif item.capability != capability:
            return False
        bound_scope = meta.get("mcp_target")
        if bound_scope != scope and (bound_scope is not None or profile_home() is not None):
            return False
        if item.state == IN_PROGRESS:
            item = journal.respond(item.id, "approve")
        if item.state != EXECUTING or item.expires_at <= time.time():
            return False
        journal.finish(item.id)
        return True


def _authorize(cfg: Any, capability: str, *, name: str, tool: str = "",
               confirmed: bool, confirmation_id: str, requested_by: str,
               request_proof: str = "") -> None:
    """One gate: e-stop -> shared durable journal confirmation, fail closed."""
    if _estop(cfg):
        raise McpServerError(INVOKE_ESTOP_CODE, "emergency stop is latched")
    scope = {"home": str(runtime_home(cfg).resolve()), "server": name, "tool": tool}
    if confirmation_id:
        try:
            accepted = _consume_journal_approval(cfg, capability, confirmation_id, scope, request_proof)
        except Exception:
            accepted = False
        if not accepted:
            raise McpServerError(
                INVOKE_CONFIRM_CODE,
                "confirmation is unavailable for this profile, server or operation")
        return
    if not confirmed:
        raise McpServerError(
            INVOKE_CONFIRM_CODE,
            f"{capability} requires explicit --confirm or a human approval id")
    try:
        journal = _approval_journal(cfg)
        actor = _bounded(requested_by, 64)
        item = journal.create(capability, f"{capability} via {actor}",
                              ttl_s=120.0, session="mcp", actor=actor, mcp_target=scope)
        journal.respond(item.id, "approve")
        journal.finish(item.id)
    except Exception as exc:  # noqa: BLE001 - fail closed at the boundary
        raise McpServerError(
            INVOKE_CONFIRM_CODE,
            "shared confirmation unavailable: " + _bounded(exc, 120)) from exc
    _audit("confirm", requested_by,
           {"capability": capability, "confirmation_id": item.id})


def invocation_status(cfg: Any, name: str) -> Dict[str, Any]:
    """Read-only invocation disposition for one configured server.

    Resolves the server through the ONE authority (:func:`list_servers`) and
    reports the typed disposition. No connection is opened and no process is
    spawned. A server that is explicitly enabled, runnable, and carries a
    non-empty tool allowlist is reported ``INVOCABLE``; every other server
    keeps the typed, fail-closed ``OPERATOR_ONLY`` refusal.
    """
    clean = _check_name(name)
    row = next((s for s in list_servers(cfg).get("servers", [])
                if s.get("name") == clean), None)
    if row is None:
        raise McpServerError(INVOKE_NOT_FOUND_CODE,
                             f"no configured server {clean!r}")
    if bool(row.get("invocable")):
        return {
            "state": "INVOCABLE",
            "schema": INVOKE_SCHEMA,
            "name": clean,
            "transport": row.get("transport"),
            "enabled": bool(row.get("enabled")),
            "connected": bool(row.get("connected")),
            "invocable": True,
            "code": INVOKE_READY_CODE,
            "reason": INVOKE_READY_REASON,
            "operator_prerequisite": "",
            "qubit_counterpart": INVOKE_COUNTERPART,
            "authority": "voicebridge.mcp_servers.list_servers",
        }
    blocked_by = ""
    try:
        MC.check_invocable(row, "")
    except MC.McpClientError as exc:
        blocked_by = exc.code
    return {
        "state": "OPERATOR_ONLY",
        "schema": INVOKE_SCHEMA,
        "name": clean,
        "transport": row.get("transport"),
        "enabled": bool(row.get("enabled")),
        "connected": bool(row.get("connected")),
        "invocable": False,
        "code": INVOKE_OPERATOR_CODE,
        "reason": INVOKE_REASON,
        "blocked_by": blocked_by,
        "operator_prerequisite": INVOKE_PREREQUISITE,
        "qubit_counterpart": INVOKE_COUNTERPART,
        "authority": "voicebridge.mcp_servers.list_servers",
    }


def _stored_record(cfg: Any, name: str) -> Optional[Dict[str, Any]]:
    rec = _load(cfg)["servers"].get(name)
    if not isinstance(rec, dict):
        return None
    if _runtime_changed(rec, _runtime_config_servers(cfg).get(name)):
        raise McpServerError(CONFIG_CHANGED, _CONFIG_CHANGED_DETAIL)
    return rec


def _capability_disposition(name: str, method: str, code: str,
                            detail: str) -> Dict[str, Any]:
    """Honest typed disposition for a capability read that cannot connect."""
    return {
        "state": "OPERATOR_ONLY",
        "schema": INVOKE_SCHEMA,
        "name": name,
        "operation": method,
        "connected": False,
        "invocable": False,
        "code": code,
        "result": None,
        "names": [],
        "count": 0,
        "operator_prerequisite": DISCOVER_PREREQUISITE,
        "qubit_counterpart": INVOKE_COUNTERPART,
        "authority": "voicebridge.mcp_servers.list_servers",
        "detail": detail,
    }


def list_capability(cfg: Any, name: str, capability: str, *,
                    timeout_s: Optional[float] = None,
                    requested_by: str = "dashboard:user") -> Dict[str, Any]:
    """Read-only drain of one server-level list method (resources/prompts/templates).

    Resolves the server through the ONE registry authority, then drains the
    real list through the brokered :mod:`voicebridge.mcp_client` transport.
    This is a read, so it needs no confirmation; the shared e-stop and the
    method gate (supported transport + enabled + runnable) still apply. A
    server that is inventory-only returns the honest typed OPERATOR_ONLY
    disposition naming the prerequisite — never a fabricated empty list.
    Unknown servers raise ``MCP_NOT_FOUND``; a transport failure raises the
    client's typed code.
    """
    clean = _check_name(name)
    method = CAPABILITY_METHODS.get(str(capability))
    if method is None:
        raise McpServerError("MCP_BAD_INPUT",
                             f"capability {capability!r} is not a supported read")
    rec = _stored_record(cfg, clean)
    if not isinstance(rec, dict):
        # A server declared only in the operator config is real inventory but
        # records no runnable transport, so it cannot be drained.
        if clean not in set(config_server_names(cfg)):
            raise McpServerError(INVOKE_NOT_FOUND_CODE,
                                 f"no registered server {clean!r}")
        return _capability_disposition(
            clean, method, "MCP_NOT_CONNECTED",
            "config-declared server records no runnable transport; Qubit opens "
            "no MCP connection for it")
    if _estop(cfg):
        return _capability_disposition(
            clean, method, INVOKE_ESTOP_CODE, "emergency stop is latched")
    try:
        MC.check_method(rec, method)
    except MC.McpClientError as exc:
        return _capability_disposition(clean, method, exc.code, exc.detail)
    if timeout_s is None:
        timeout_s = _cfg_timeout(cfg, "timeout_s", MC.DEFAULT_TIMEOUT_S)
    try:
        out = _client_method(cfg, rec, method, {}, timeout_s=timeout_s,
                             requested_by=requested_by)
    except MC.McpClientError as exc:
        _audit("list.denied", requested_by,
               {"name": clean, "method": method, "code": exc.code})
        raise McpServerError(exc.code, exc.detail) from exc
    result: Dict[str, Any] = {
        "state": "OK",
        "schema": INVOKE_SCHEMA,
        "name": clean,
        "operation": method,
        "transport": str(rec.get("transport") or ""),
        "connected": True,
        "invocable": True,
        "result": out.get("result"),
        "text": out.get("text"),
        "names": out.get("names"),
        "count": out.get("count"),
        "duration_ms": out.get("duration_ms"),
        "requested_by": _bounded(requested_by, 64),
        "redacted": True,
        "authority": ("voicebridge.mcp_client.call_method (brokered MCP client; "
                      "read-only list)"),
        "detail": "real MCP client list; output redacted",
    }
    _audit("list", requested_by,
           {"name": clean, "method": method,
            "transport": result["transport"], "state": "OK"})
    return result


def _dashboard_request_proof(record: Optional[Dict[str, Any]], args: Dict[str, Any]) -> str:
    try:
        serialized = json.dumps([record, args], sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise McpServerError("MCP_BAD_INPUT", "arguments must be a JSON object") from exc
    return hmac.digest(_DASHBOARD_APPROVAL_KEY, serialized.encode(), "sha256").hex()


def stage_dashboard_invocation(cfg: Any, name: str, tool: str, args: Dict[str, Any]):
    """Stage an exact form replay without persisting the tool arguments."""
    if _estop(cfg):
        raise McpServerError(INVOKE_ESTOP_CODE, "emergency stop is latched")
    clean = _check_name(name)
    rec = _stored_record(cfg, clean)
    if rec is None:
        raise McpServerError(INVOKE_NOT_FOUND_CODE, f"no brokered server {clean!r}")
    try:
        MC.check_invocable(rec, tool)
    except MC.McpClientError as exc:
        raise McpServerError(exc.code, exc.detail) from exc
    home = runtime_home(cfg).resolve()
    return _approval_journal(cfg).create(
        DASHBOARD_INVOKE_APPROVAL, f"Call MCP tool {tool!r} on {clean!r} in profile {home.name!r}.",
        session="dashboard", actor="dashboard:user",
        mcp_target={"home": str(home), "server": clean, "tool": tool},
        request_proof=_dashboard_request_proof(rec, args))


def cancel_dashboard_invocation(cfg: Any, confirmation_id: str, session: str) -> bool:
    from .approvals import DENIED, IN_PROGRESS

    with _invocation_approval_lock(cfg):
        journal = _approval_journal(cfg)
        item = journal.get(confirmation_id)
        if (item is None or item.capability != DASHBOARD_INVOKE_APPROVAL
                or item.state != IN_PROGRESS or (item.meta or {}).get("session") != session):
            return False
        return journal.respond(confirmation_id, "deny").state == DENIED


def invoke(cfg: Any, name: str, *, tool: str = "",
           args: Optional[Dict[str, Any]] = None, confirmed: bool = False,
           confirmation_id: str = "",
           requested_by: str = "cli:user",
           timeout_s: Optional[float] = None, dashboard_replay: bool = False) -> Dict[str, Any]:
    """Canonical MCP client-invocation entry point (CLI, voice, gateway).

    Order: emergency stop -> shared-journal confirmation -> the server exists
    in the canonical registry -> the shared capability/allowlist gate. A server
    that is explicitly enabled, runnable, and allowlists the requested tool runs
    through the brokered :mod:`voicebridge.mcp_client` transport (bounded
    timeout; stdio process group killed on timeout; output redacted). Any other
    server returns the typed, fail-closed ``OPERATOR_ONLY`` refusal — nothing is
    connected, spawned, or sent, and no credential value is read or returned.

    Transport failures raise :class:`McpServerError` carrying the client's typed
    code (``MCP_CONNECT_FAILED`` / ``MCP_TIMEOUT`` / ``MCP_PROTOCOL_ERROR`` /
    ``MCP_TOOL_NOT_ALLOWED`` / ``MCP_SECRET_UNRESOLVED``).
    """
    clean = _check_name(name)
    request_proof = ""
    rec = None
    if dashboard_replay and confirmation_id:
        rec = _stored_record(cfg, clean)
        request_proof = _dashboard_request_proof(rec, args or {})
    _authorize(cfg, "mcp.invoke", name=clean, tool=tool, confirmed=confirmed,
               confirmation_id=confirmation_id, requested_by=requested_by,
               request_proof=request_proof)
    if not request_proof:
        rec = _stored_record(cfg, clean)
    if isinstance(rec, dict) and _invocable(rec):
        if timeout_s is None:
            timeout_s = _cfg_timeout(cfg, "timeout_s", MC.DEFAULT_TIMEOUT_S)
        try:
            out = MC.call_server(cfg, rec, tool, args=args, timeout_s=timeout_s,
                                 requested_by=requested_by)
        except MC.McpClientError as exc:
            _audit("invoke.denied", requested_by,
                   {"name": clean, "tool": _bounded(tool, 128),
                    "code": exc.code})
            raise McpServerError(exc.code, exc.detail) from exc
        state = str(out.get("state", "OK"))
        result = {
            "state": state,
            "schema": INVOKE_SCHEMA,
            "name": clean,
            "tool": _bounded(tool, 128),
            "transport": str(rec.get("transport") or ""),
            "connected": True,
            "invocable": True,
            "is_error": bool(out.get("is_error")),
            "result": out.get("result"),
            "text": out.get("text"),
            "code": "" if state == "OK" else MC.TOOL_ERROR_CODE,
            "duration_ms": out.get("duration_ms"),
            "requested_by": _bounded(requested_by, 64),
            "redacted": True,
            "authority": ("voicebridge.mcp_client.call_server (brokered MCP "
                          "client transport; e-stop + shared confirmation)"),
            "detail": "real MCP client invocation; output redacted",
        }
        _audit("invoke", requested_by,
               {"name": clean, "tool": _bounded(tool, 128),
                "transport": result["transport"], "state": state})
        return result
    out = invocation_status(cfg, clean)
    _audit("invoke", requested_by,
           {"name": out["name"], "tool": _bounded(tool, 128),
            "transport": str(out.get("transport") or "")})
    out = dict(out)
    out.update({"tool": _bounded(tool, 128),
                "args_provided": bool(args),
                "requested_by": _bounded(requested_by, 64),
                "detail": "no MCP connection was opened and no process was "
                          "spawned; this is a policy refusal, not a tool call"})
    return out


def invoke_cli(cfg: Any, name: str, *, tool: str = "",
               args: Optional[Dict[str, Any]] = None, confirmed: bool = False,
               confirmation_id: str = "",
               timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """CLI entry point: :func:`invoke` attributed to ``cli:user``."""
    return invoke(cfg, name, tool=tool, args=args, confirmed=confirmed,
                  confirmation_id=confirmation_id, requested_by="cli:user",
                  timeout_s=timeout_s)


def invoke_method(cfg: Any, name: str, method: str, *,
                  params: Optional[Dict[str, Any]] = None,
                  confirmed: bool = False, confirmation_id: str = "",
                  requested_by: str = "cli:user",
                  timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """Broker one sanctioned server-level MCP method (resources/prompts).

    Runs the shared e-stop + confirmation gate, then the method gate (supported
    transport + enabled + runnable). ``tools/list`` discovery, the
    ``resources`` reads, and the ``prompts`` reads go through here. A server
    that is not registered is ``MCP_NOT_FOUND``; a disabled/unrunnable server
    returns the typed OPERATOR_ONLY disposition naming the prerequisite.
    Transport failures raise :class:`McpServerError` with the client's typed
    code.
    """
    clean = _check_name(name)
    op = str(method or "").strip()
    if op not in OPERATION_METHODS:
        raise McpServerError("MCP_BAD_INPUT",
                             f"method {op!r} is not a sanctioned client method")
    _authorize(cfg, f"mcp.{op}", name=clean, confirmed=confirmed,
               confirmation_id=confirmation_id, requested_by=requested_by)
    rec = _stored_record(cfg, clean)
    if not isinstance(rec, dict):
        raise McpServerError(INVOKE_NOT_FOUND_CODE,
                             f"no registered server {clean!r}")
    try:
        MC.check_method(rec, op)
    except MC.McpClientError as exc:
        out = invocation_status(cfg, clean)
        out = dict(out)
        out.update({"operation": op, "operator_prerequisite":
                    f"{DISCOVER_PREREQUISITE} (blocked by {exc.code})"})
        _audit("method.denied", requested_by,
               {"name": clean, "method": op, "code": exc.code})
        return out
    if timeout_s is None:
        timeout_s = _cfg_timeout(cfg, "timeout_s", MC.DEFAULT_TIMEOUT_S)
    try:
        out = _client_method(cfg, rec, op, params, timeout_s=timeout_s,
                             requested_by=requested_by)
    except MC.McpClientError as exc:
        _audit("method.denied", requested_by,
               {"name": clean, "method": op, "code": exc.code})
        raise McpServerError(exc.code, exc.detail) from exc
    state = str(out.get("state", "OK"))
    result: Dict[str, Any] = {
        "state": state,
        "schema": INVOKE_SCHEMA,
        "name": clean,
        "operation": op,
        "transport": str(rec.get("transport") or ""),
        "connected": True,
        "invocable": True,
        "is_error": bool(out.get("is_error")),
        "result": out.get("result"),
        "text": out.get("text"),
        "names": out.get("names"),
        "count": out.get("count"),
        "code": "" if state == "OK" else MC.PROTOCOL_CODE,
        "duration_ms": out.get("duration_ms"),
        "requested_by": _bounded(requested_by, 64),
        "redacted": True,
        "authority": ("voicebridge.mcp_client.call_method (brokered MCP client; "
                      "e-stop + shared confirmation)"),
        "detail": "real MCP client method invocation; output redacted",
    }
    _audit("method", requested_by,
           {"name": clean, "method": op,
            "transport": result["transport"], "state": state})
    return result


def invoke_voice(cfg: Any, name: str, *, tool: str = "",
                 args: Optional[Dict[str, Any]] = None, confirmed: bool = False,
                 confirmation_id: str = "",
                 timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """Voice entry point: :func:`invoke` attributed to ``voice:user``."""
    return invoke(cfg, name, tool=tool, args=args, confirmed=confirmed,
                  confirmation_id=confirmation_id, requested_by="voice:user",
                  timeout_s=timeout_s)
