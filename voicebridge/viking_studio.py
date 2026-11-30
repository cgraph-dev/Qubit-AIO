"""Additive, authenticated HTTP handlers for the embedded OpenViking Studio.

The Qubit dashboard's ``/open-viking`` page embeds the upstream OpenViking
Studio (a Vite SPA on the configured loopback server) in an iframe and
asks the backend two questions over the SPA's ``/agent/api/...`` prefix:

* ``GET /api/qubit/viking/studio-health`` — is the OpenViking server up, and
  what version / auth mode is it running? Probed SERVER-SIDE (browser CORS
  and reachability are not the truth here).
* ``GET /api/qubit/viking/studio-wiring`` — is this Qubit wired to OpenViking
  as its memory provider? Read from the effective user config
  (``memory.provider``).

These handlers are reached only through the dashboard's authenticated
``/agent/api/...`` dispatch (``webui._qubit_api``), alongside the
``/api/voice-edit`` and ``/api/device`` families. They add no listener and no
second session/audit store.

Wire shape is a plain ``(status, payload)`` tuple so the caller (webui) can
render it without importing webui internals — the same contract
``voicebridge.voice_edit.routes.handle`` uses.
"""
from __future__ import annotations

import urllib.error
from urllib.parse import urlsplit
from typing import Any, Dict, Optional, Tuple

_ROUTE_HEALTH = "/api/qubit/viking/studio-health"
_ROUTE_WIRING = "/api/qubit/viking/studio-wiring"


def _connection_settings(endpoint: Optional[str] = None) -> Dict[str, Any]:
    from voicebridge.qubit_runtime import ensure_path
    ensure_path()
    from plugins.memory.openviking import (
        _load_qubit_openviking_config, _normalize_openviking_url, _resolve_connection_settings,
    )
    settings = _resolve_connection_settings(_load_qubit_openviking_config())
    if endpoint is not None:
        settings["endpoint"] = _normalize_openviking_url(endpoint)
    return settings


def _studio_address(endpoint: str) -> Tuple[str, str]:
    """Return the exact loopback origin and its Studio base URL."""
    parsed = urlsplit(endpoint)
    host = parsed.hostname
    if parsed.scheme not in {"http", "https"} or host not in {"localhost", "127.0.0.1", "::1"}:
        return "", ""
    port = f":{parsed.port}" if parsed.port is not None else ""
    authority = "[::1]" if host == "::1" else host
    origin = f"{parsed.scheme}://{authority}{port}"
    return origin, origin + parsed.path.rstrip("/")


def studio_frame_origin() -> str:
    """Give the dashboard shell a CSP source for the configured loopback server."""
    try:
        return _studio_address(_connection_settings()["endpoint"])[0]
    except Exception:
        return ""


def _truthy(value: Any) -> bool:
    """OpenViking reports ``healthy`` as a bool, but a string 'true' is truth."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "ok")


def studio_health(endpoint: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
    """Probe OpenViking server-side; return the page's ``result`` envelope.

    Success -> ``{ok:True, version, auth_mode, error:""}``.
    Failure -> ``ok:False`` with the REAL error string and HTTP 200, because
    the SPA renders the ``result.ok`` flag rather than treating a down
    OpenViking as a failed dashboard call.
    """
    result = {"ok": False, "version": "", "auth_mode": "", "studio_base": "", "error": ""}
    try:
        settings = _connection_settings(endpoint)
        result["studio_base"] = _studio_address(settings.get("endpoint", ""))[1]
        from plugins.memory.openviking import _VikingClient

        payload = _VikingClient(**settings).health_payload()
        if not isinstance(payload, dict) or not payload:
            raise ValueError("OpenViking /health returned an empty or non-object payload")
        healthy = _truthy(payload.get("healthy")) or \
            str(payload.get("status", "")).strip().lower() == "ok"
        result.update(ok=healthy, version=str(payload.get("version") or ""),
                      auth_mode=str(payload.get("auth_mode") or ""))
        if not healthy:
            result["error"] = "OpenViking /health reported " + str(payload.get("status") or payload)
    except urllib.error.HTTPError as exc:
        result["error"] = f"OpenViking /health HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - surface the real string
        result["error"] = f"{type(exc).__name__}: {exc}"
    return 200, {"result": result}


def studio_wiring(cfg: Any = None) -> Tuple[int, Dict[str, Any]]:
    """Report configured external provider, not session activation or recall.

    agent_init reads the top-level memory.provider from load_config(); nested
    memory.semantic.provider belongs to the bridge semantic adapter, not this
    external provider. Use the same default/managed configuration reader.
    """
    try:
        from voicebridge.qubit_runtime import ensure_path
        ensure_path()
        from qubit_cli.config import load_config_readonly
        from tools.memory_tool import get_builtin_memory_config
        memory = get_builtin_memory_config(load_config_readonly())
        provider = memory.get("provider", "")
        if not isinstance(provider, str):
            raise ValueError("memory.provider must be a string")
        return 200, {"result": {"memory": {"provider": provider},
                                "scope": "configured", "error": ""}}
    except Exception as exc:
        return 200, {"result": {"memory": {"provider": ""},
                                "scope": "configured", "error": f"{type(exc).__name__}: {exc}"}}


def handle(cfg: Any, method: str, api_path: str,
           body: Any = None) -> Optional[Tuple[int, Dict[str, Any]]]:
    """Dispatch a viking-studio route, or return None when it is not ours."""
    path = (api_path or "").rstrip("/")
    method = method.upper()
    if path == _ROUTE_HEALTH:
        if method not in ("GET", "HEAD"):
            return 405, {"ok": False, "code": "METHOD_NOT_ALLOWED",
                         "detail": "GET only"}
        return studio_health()
    if path == _ROUTE_WIRING:
        if method not in ("GET", "HEAD"):
            return 405, {"ok": False, "code": "METHOD_NOT_ALLOWED",
                         "detail": "GET only"}
        return studio_wiring(cfg)
    return None
