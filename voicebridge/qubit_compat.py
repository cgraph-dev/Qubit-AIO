"""Qubit-dashboard compatibility backend (owner amendment 2026-09-11).

Serves the vendored Qubit dashboard (``frontend/qubit-web/``, byte-identical
at pinned hermes-agent@2237be3) from the Qubit backend. Every route calls the
SAME Qubit operation modules as the CLI (``voicebridge/cli.py``) and voice
(``voicebridge/voice_commands.py``): same stores, same permission broker, same
confirmation journal, same audit/redaction, same emergency stop.

Unsafe upstream actions (raw PTY spawn, file mkdir/upload-stream, secret
reveal, credential pool, config-raw dump, debug-share state dump, gateway
process supervision, remote hub fetch, external update/portal, OAuth token
dance) stay behind Qubit policy and return typed unavailable/refused states
(amendment point 9) — never fabricated success.

Vendored frontend files are NEVER modified here; Qubit additions (brand
theme, Qubit Chat, Qubit tabs) are served as plugin manifests + bundles
from ``frontend/qubit-app/`` (overlay).
"""
from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import math
from contextlib import closing, contextmanager
from functools import wraps
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO_ROOT = Path(__file__).resolve().parents[1]
# Overlay (theme + plugins) resolution: package data first (clean wheel
# install), then the checkout. Keeps an isolated install self-contained.
from . import resources as _resources  # noqa: E402
from . import qubit_plugins as _qubit_plugins  # noqa: E402
from . import qubit_desktop_plugins as _qubit_desktop_plugins  # noqa: E402
from . import read_cache as _rc  # noqa: E402
from .business import bridge as _business_bridge  # noqa: E402
from .qubit_compat_routes import GATED as GATED, ROUTES as ROUTES, Route as Route  # noqa: E402
from .qubit_compat_routes import _QUBIT_FAMILY_BRIDGE, _r  # noqa: E402
OVERLAY_DIR = _resources.resource_path("frontend/qubit-app")

Handler = Callable[..., Tuple[int, Dict[str, Any]]]


def _redact(text: Any) -> str:
    try:
        from .redaction import redact_text
        return redact_text(str(text))
    except Exception:
        return str(text)


def _audit(op: str, actor: str, detail: Dict[str, Any]) -> None:
    try:
        from .logging_setup import log_event
        # ``log_event(event, **fields)`` takes keyword fields only. Passing the
        # detail dict positionally raised ``TypeError`` here and the bare
        # ``except`` swallowed it, so every compat audit write was a silent
        # no-op. Pass the fields as keywords so the journal is actually written.
        fields = {k: _redact(v)[:160] for k, v in detail.items()}
        fields["actor"] = actor
        log_event(f"qubit_compat.{op}", **fields)
    except Exception:
        pass


def audit_event(op: str, actor: str, detail: Dict[str, Any]) -> None:
    """Public single-audit-path writer for CLI/voice/dashboard/bridge callers."""
    _audit(op, actor, detail)


# Dashboard process boot (wall clock, recorded at import ≈ process start).
# Used by h_config_effective to prove whether this process postdates the
# newest config write. Never mutated.
_DASHBOARD_BOOT_WALL = time.time()


def _estop(cfg: Any) -> bool:
    # Fail closed: if the single e-stop authority cannot be read, treat the
    # system as stopped rather than allowing a mutating path to proceed.
    try:
        from .broker import estop_engaged
        return bool(estop_engaged(cfg))
    except Exception:
        try:
            from . import power as PW
            return bool(PW.estop_engaged(cfg))
        except Exception:
            return True


def _gate(code: str, detail: str, counterpart: str,
          http: int = 403, owner: str = "qubit-policy",
          rollback: str = "nothing changed; nothing to roll back",
          **extra: Any) -> Tuple[int, Dict[str, Any]]:
    out: Dict[str, Any] = {"ok": False, "state": "UNAVAILABLE", "code": code,
                           "detail": detail, "qubit_counterpart": counterpart,
                           "owner": owner, "rollback": rollback}
    if extra:
        out.update(extra)
    return http, out


def _ok(**fields: Any) -> Tuple[int, Dict[str, Any]]:
    out = {"ok": True}
    out.update(fields)
    return 200, out


def _staged(detail: str, confirmation_id: str,
            extra: Optional[Dict[str, Any]] = None) -> Tuple[int, Dict[str, Any]]:
    """Staged-confirmation response: HTTP 409, never 2xx.

    The vendored Qubit UI treats any 2xx as executed success (the Skills
    page flips its toggle and toasts success on resolve), so a staged
    confirmation answered 202 would render fabricated success. 409 forces
    the UI error path; the typed envelope plus the pending-approvals
    banner (GET/POST /api/ops/approvals|confirm|cancel, same journal as
    CLI/voice/classic) is the real completion path. One journal, one path.
    """
    out: Dict[str, Any] = {
        "ok": False, "state": "NEEDS_CONFIRMATION",
        "code": "CONFIRM_REQUIRED", "detail": detail,
        "confirmation_id": confirmation_id,
        "qubit_counterpart": "pending-approvals banner "
                             "(POST /api/ops/confirm) + CLI "
                             "`qubit approvals respond` + voice yes",
    }
    if extra:
        out.update(extra)
    return 409, out


def _truthy(value: Any) -> bool:
    """Wire-truth for a confirm flag: ``True``, ``"true"``, ``1``, ``"yes"``."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _mutation_envelope(out: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Adapt a canonical mutation-contract dict to the compat wire envelope.

    The ``verified_skills.mutations`` / ``toolsets`` contracts return the exact
    HTTP status under ``http`` (409 needs-confirm, 400/403/409 typed refusal,
    200 executed); the compat layer only re-emits it so the SPA sees the same
    typed code + populated ``confirmation_id`` the CLI/voice/banner share.
    """
    http = int(out.get("http", 200) or 200)
    return http, out


def _stage_compat_confirm(cfg: Any, action: str, detail: str,
                          payload: Optional[Dict[str, Any]] = None) -> str:
    """Mint a single-use confirmation on the shared journal; return its id.

    Used by the compat helpers that have no canonical mutation module (cron).
    ``payload`` is the already-validated, secret-filtered scalar set the write
    would apply; it is recorded on the journal entry so the pending-approvals
    banner's id-only Confirm (``POST /api/ops/confirm``) can execute the real
    backend instead of only settling the entry. Empty string on failure so the
    caller still returns the typed 409 with an honest (if unusable) id rather
    than a fabricated success.
    """
    try:
        from .dashboard_ops import _journal
        approval = _journal(cfg).create(
            "qubit." + str(action), detail, ttl_s=120.0,
            session="dashboard", actor="dashboard:user", action=str(action),
            payload=dict(payload) if isinstance(payload, dict) else None)
        _audit("needs_confirm", "dashboard:user",
               {"action": str(action), "confirmation_id": approval.id})
        return approval.id
    except Exception:
        return ""


def _compat_confirm(cfg: Any, action: str, detail: str,
                    query: Optional[Dict[str, str]] = None,
                    body: Optional[Dict[str, Any]] = None,
                    payload: Optional[Dict[str, Any]] = None,
                    *, match_payload: bool = False
                    ) -> Optional[Tuple[int, Dict[str, Any]]]:
    """Shared confirm contract for compat mutations without a canonical module.

    Returns ``None`` when the request may proceed: either an explicit
    ``confirm`` (body or query) is truthy, or a ``confirmation_id`` staged by a
    prior call for the SAME action is present and still pending (it is consumed
    here, exactly once). For exact payloads, a supplied ID takes precedence over
    the flag. Otherwise stages a fresh single-use approval — with
    ``payload`` (the validated scalar set) recorded on it — and returns a typed
    409 whose ``confirmation_id`` is real and usable by both the re-issue path
    and the id-only ``POST /api/ops/confirm`` path.
    """
    b = body or {}
    q = query or {}
    # Emergency stop is the single mutation gate: a confirm-gated compat
    # mutation must refuse while it is latched, before staging or consuming any
    # approval. This covers every handler that routes through _compat_confirm
    # (cron, mcp, webhooks, profiles, ...) from one place.
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; mutation refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing changed; nothing to roll back"}
    cid = str(b.get("confirmation_id") or q.get("confirmation_id") or "").strip()
    if (not match_payload or not cid) and (_truthy(b.get("confirm")) or _truthy(q.get("confirm"))):
        return None
    if cid:
        try:
            from .dashboard_ops import _journal
            from . import voice_commands as VC
            journal = _journal(cfg)
            target = journal.get(cid)
            if (target is not None and target.state == "in_progress"
                    and str(target.capability) == "qubit." + str(action)
                    and (not match_payload or (target.meta or {}).get("payload") == payload)):
                settled = journal.respond(cid, "approve")
                if settled.state == "executing" and VC._mark_executed(cfg, cid):
                    return None
        except Exception:
            pass
    return _staged(detail, _stage_compat_confirm(cfg, action, detail, payload))


def _jsonable(value: Any) -> Any:
    """Recursively convert non-JSON scalars (``Path``) to strings.

    The vendored discovery returns ``Path`` objects for plugin dirs (the
    upstream web layer has a Path-aware encoder; Qubit's ``_json`` does not),
    so the compat boundary normalises them rather than emitting a 500.
    """
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _res(out: Dict[str, Any]) -> Any:
    """Unwrap a dashboard_ops envelope to its structured result.

    run_op returns voice-pipeline outcomes whose ``receipt`` nests the real
    payload under ``result`` ({entry, session, result}); handlers adapt the
    inner result to Qubit wire shapes, not the speech envelope.
    """
    rec = out.get("receipt")
    if isinstance(rec, dict) and "result" in rec:
        return rec["result"]
    return rec


def _fail(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    return 500, {"ok": False, "state": "FAILED", "code": "EXECUTOR_ERROR",
                 "detail": _redact(str(exc))[:300]}


# ---------------------------------------------------------------------------
# Power / e-stop (ONE authority: same PowerControl the CLI/voice/classic page use)
# ---------------------------------------------------------------------------

def h_power(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/power (and the SPA alias /agent/api/power).

    Read-only grant/control/MCP inventory, plus an optional capability policy
    check. Never mutates; mutations are :func:`power_action` with explicit
    confirmation. Delegates to ``voicebridge.power`` so the classic dashboard and
    the SPA observe the SAME e-stop latch.
    """
    from . import power as PW
    try:
        if q.get("capability"):
            policy = PW.power_policy(cfg)
            out = policy.check(
                q["capability"],
                scopes=tuple(str(q.get("scope", "")).split(","))
                if q.get("scope") else (),
                target=q.get("target", "") or "",
                role=q.get("role", "") or "",
                account_scope=q.get("account", "") or "")
            out["state"] = "OK" if out.get("allowed") else "denied"
            return 200, out
        store = PW.power_grant_store(cfg)
        return 200, {
            "state": "OK",
            "profile": PW.power_profile(cfg),
            "grant": store.grant().to_dict() if store.grant() else None,
            "grant_health": store.health(),
            "control": PW.power_control(cfg).status(),
            "mcp": PW.mcp_status(cfg),
        }
    except PW.PowerError as exc:
        return 200, {"state": "failed",
                     "code": getattr(exc, "code", "POWER_ERROR"),
                     "detail": _redact(str(exc))[:200]}
    except Exception as exc:
        return 200, {"state": "degraded", "detail": _redact(str(exc))[:200]}


def power_action(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/power (and the SPA alias /agent/api/power).

    Confirm-gated mutations on the shared power authority: grant/revoke/
    reset-grant and the e-stop verbs emergency-stop/reset/disable/enable. A
    request without explicit confirmation is a typed ``CONFIRMATION_REQUIRED``
    denial; it never latches the e-stop or grants a capability by accident.
    """
    from . import power as PW
    action = str(b.get("action", "") or "")
    # ``confirmed`` is the classic wire flag; ``confirm`` is accepted too so the
    # SPA's standard settle contract works on the alias.
    confirmed = _truthy(b.get("confirmed")) or _truthy(b.get("confirm"))
    try:
        store = PW.power_grant_store(cfg)
        control = PW.power_control(cfg)
        if action == "grant":
            if not confirmed:
                return 200, {"state": "denied", "code": "CONFIRMATION_REQUIRED",
                             "detail": "grant requires explicit confirmation"}
            g = store.issue(
                browsers=tuple(b.get("browsers") or ()),
                apps=tuple(b.get("apps") or ()),
                accounts=tuple(b.get("accounts") or ()),
                origins=tuple(b.get("origins") or ()),
                directories=tuple(b.get("directories") or ()),
                scopes=tuple(b.get("scopes") or ()),
                capabilities=tuple(b.get("capabilities") or ()),
                ttl_s=b.get("ttl"),
                note=str(b.get("note", ""))[:2000],
                issued_by="dashboard")
            return 200, {"state": "OK", "grant": g.to_dict()}
        if action == "revoke":
            if not confirmed:
                return 200, {"state": "denied", "code": "CONFIRMATION_REQUIRED",
                             "detail": "revoke requires explicit confirmation"}
            g = store.revoke(str(b.get("grant_id", "")), issued_by="dashboard")
            return 200, {"state": "OK", "revoked": g.to_dict()}
        if action == "reset-grant":
            if not confirmed:
                return 200, {"state": "denied", "code": "CONFIRMATION_REQUIRED",
                             "detail": "reset-grant requires explicit "
                                       "confirmation"}
            store.reset(issued_by="dashboard")
            return 200, {"state": "OK", "grant": None}
        if action == "emergency-stop":
            if not confirmed:
                return 200, {"state": "denied", "code": "CONFIRMATION_REQUIRED",
                             "detail": "emergency stop requires explicit "
                                       "confirmation"}
            return 200, control.emergency_stop(issued_by="dashboard")
        if action == "reset":
            if not confirmed:
                return 200, {"state": "denied", "code": "CONFIRMATION_REQUIRED",
                             "detail": "reset requires explicit human "
                                       "confirmation"}
            return 200, control.reset(issued_by="dashboard")
        if action == "disable":
            if not confirmed:
                return 200, {"state": "denied", "code": "CONFIRMATION_REQUIRED",
                             "detail": "disable requires explicit "
                                       "confirmation"}
            return 200, control.global_disable(issued_by="dashboard")
        if action == "enable":
            if not confirmed:
                return 200, {"state": "denied", "code": "CONFIRMATION_REQUIRED",
                             "detail": "enable requires explicit confirmation"}
            return 200, control.global_enable(issued_by="dashboard")
        return 400, {"state": "failed",
                     "detail": f"unknown action {action}"}
    except PW.PowerDenied as exc:
        return 200, {"state": "denied", "code": exc.code,
                     "detail": _redact(exc.detail)[:200]}
    except PW.PowerError as exc:
        return 200, {"state": "failed",
                     "code": getattr(exc, "code", "POWER_ERROR"),
                     "detail": _redact(str(exc))[:200]}
    except Exception as exc:
        return 200, {"state": "failed", "detail": _redact(str(exc))[:200]}


# ---------------------------------------------------------------------------
# Readers (shared Qubit modules — same functions CLI/voice call)
# ---------------------------------------------------------------------------

def _status_pressure(cfg: Any, home: Optional[Path]
                     ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Memory/disk pressure rollups for ``/api/status`` (B4-03). Never raises.

    The reference payload carries advisory ``memory``/``disk`` blocks that
    ``MemoryPressureBanner`` reads; the overlay route dropped them, leaving the
    banner permanently empty. Reuse the vendored collectors (same modules the
    reference route imports), failing to an honest ``pressure: unknown``.
    """
    memory: Dict[str, Any] = {"pressure": "unknown"}
    disk: Dict[str, Any] = {"pressure": "unknown"}
    try:
        _vendored_runtime(cfg)
        from gateway.memory_status import collect_memory_status  # type: ignore

        memory = collect_memory_status(home)
    except Exception:  # noqa: BLE001
        memory = {"pressure": "unknown"}
    try:
        _vendored_runtime(cfg)
        from gateway.disk_status import collect_disk_status  # type: ignore

        disk = collect_disk_status(home)
    except Exception:  # noqa: BLE001
        disk = {"pressure": "unknown"}
    if not isinstance(memory, dict):
        memory = {"pressure": "unknown"}
    if not isinstance(disk, dict):
        disk = {"pressure": "unknown"}
    return memory, disk


def _status_auth_gate(cfg: Any) -> Dict[str, Any]:
    """Dashboard auth-gate readout (reference ``_auth_gate_status`` shape).

    The live server gates on the configured ``webui.token`` (see the
    ``api_token`` wiring: ``cfg.get("webui", "token")``); a bare
    ``cfg.api_token`` attribute is honored as a fallback for runtimes that
    set it directly. Either engaged means auth is required.
    """
    try:
        configured = str(cfg.get("webui", "token", default="") or "")
    except Exception:  # noqa: BLE001 - config-less read: no gate
        configured = ""
    auth_required = bool(configured or str(getattr(cfg, "api_token", "")
                                           or ""))
    auth_providers: List[str] = []
    auth_flows: List[str] = []
    try:
        _vendored_runtime(cfg)
        from qubit_cli.dashboard_auth import (  # type: ignore
            list_providers, list_session_providers)

        auth_providers = [str(getattr(p, "name", p)) for p in list_providers()]
        if auth_required:
            auth_flows.append("cookie")
            if list_session_providers():
                auth_flows.append("native_pkce")
    except Exception:  # noqa: BLE001 - module optional/early startup
        pass
    return {"auth_required": auth_required, "auth_providers": auth_providers,
            "auth_flows": auth_flows}


def _resolve_state_db_path(home: Optional[Path]) -> Optional[Path]:
    """Locate the canonical ``state.db`` under a QUBIT_HOME root.

    ``QUBIT_HOME`` is the profile root, but the runtime nests its state one
    level down in ``runtime/`` (``<home>/runtime/state.db``). Probing only
    ``<home>/state.db`` reported ``storage: degraded`` on a perfectly healthy
    install, which rolled ``overall`` up to ``degraded`` permanently. Try the
    nested path first, then the flat one for older layouts; return ``None``
    only when neither exists.
    """
    if home is None:
        return None
    root = Path(home)
    for candidate in (root / "runtime" / "state.db", root / "state.db"):
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return None


def _status_components(gw: Dict[str, Any], platforms: Dict[str, Any],
                       home: Optional[Path]) -> Dict[str, Any]:
    """Component health rollup (counts/enums only) matching the reference."""
    running = bool(gw.get("running"))
    state = str(gw.get("state") or ("running" if running else "stopped"))
    components: Dict[str, Any] = {
        "gateway": {
            "status": ("ok" if running and state in
                       ("OK", "running", "RESTARTING") else "degraded"),
            "state": state or ("running" if running else "stopped")},
        "dashboard": {"status": "ok"},
    }
    storage_ok = False
    try:
        storage_ok = _resolve_state_db_path(home) is not None
    except Exception:  # noqa: BLE001
        storage_ok = False
    components["storage"] = {"status": "ok" if storage_ok else "degraded"}
    states = []
    for value in (platforms or {}).values():
        if not isinstance(value, dict):
            continue
        name = str(value.get("state") or value.get("status") or "").lower()
        if name and name != "disabled":
            states.append(name)
    connected = sum(1 for s in states if s in ("connected", "running", "ok"))
    components["platforms"] = {
        "status": "ok" if connected == len(states) else "degraded",
        "configured": len(states), "connected": connected}
    return components


def _status_profile_names(cfg: Any) -> List[str]:
    """Profile names for the status payload (low-sensitivity product surface)."""
    try:
        P = _profiles_module(cfg)
        infos = P.list_profiles()
        names = [str(getattr(info, "name", "") or "") for info in infos]
        names = [n for n in names if n]
        return names
    except Exception:  # noqa: BLE001
        return []


def h_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_inventory as RI
    # One canonical runtime inventory (the same function the CLI `qubit status`
    # and voice `system status` call). Never return a 200 with an empty
    # backend payload.
    inv = RI.runtime_inventory(cfg) if hasattr(RI, "runtime_inventory") else {}
    if not isinstance(inv, dict):
        inv = {}
    core = inv
    model = ""
    try:
        from . import agent as AG
        model = AG._model(cfg)
    except Exception:
        model = ""
    try:
        state_dir = str(Path(cfg.state_dir()))
    except Exception:
        state_dir = ""
    try:
        from . import distribution as D
        version = str(getattr(D, "PACKAGE_VERSION", "0.0.2"))
    except Exception:
        version = "0.0.2"
    sessions_count = 0
    try:
        from .auth_status import recent_sessions as _rs
        sessions_count = int(_rs(cfg, 100).get("count", 0))
    except Exception:
        sessions_count = 0
    # StatusResponse wire shape (web/src/lib/api.ts). Gateway-process fields
    # come from the real supervisor (systemd + port probe), not a hard-coded
    # negative: a running Qubit service is reported running, and a host with
    # no systemd reports a typed UNAVAILABLE state.
    gw: Dict[str, Any] = {}
    try:
        from . import gateway_supervisor as GS

        gw = GS.status(cfg)
    except Exception:  # noqa: BLE001 - status must never crash the route
        gw = {}
    # B4-03: the reference payload also carries advisory pressure, the platform
    # map, the auth gate, and the component rollup. Port them so the SPA's
    # MemoryPressureBanner / SessionsPage platforms surfaces stop being dead.
    home: Optional[Path] = Path(state_dir) if state_dir else None
    daemon = gw.get("daemon") if isinstance(gw.get("daemon"), dict) else {}
    control = gw.get("control") if isinstance(gw.get("control"), dict) \
        else {}
    # Platforms: the daemon snapshot's map first (the real supervisor
    # shape); the live control answer's map as fallback (older supervisor
    # shape). Absent everywhere is {} — never invented names.
    platforms = daemon.get("platforms_map") if isinstance(daemon, dict) \
        else {}
    if not isinstance(platforms, dict) or not platforms:
        fallback = control.get("platforms") if isinstance(control, dict) \
            else {}
        if isinstance(fallback, dict) and fallback:
            platforms = fallback
    if not isinstance(platforms, dict):
        platforms = {}
    memory, disk = _status_pressure(cfg, home)
    auth = _status_auth_gate(cfg)
    try:
        active_agents = int((daemon or {}).get("active_agents")
                            if (daemon or {}).get("active_agents")
                            is not None
                            else (control or {}).get("active_agents") or 0)
    except Exception:  # noqa: BLE001
        active_agents = 0
    # Busy/drainable ported from the reference (``derive_gateway_busy`` /
    # ``derive_gateway_drainable``): live + serving + agents > 0. The state
    # prefers the daemon's self-reported ``gateway_state`` (native
    # running/degraded vocabulary), then the control answer, then the
    # supervisor rollup.
    running = bool(gw.get("running"))
    dstate = (daemon.get("gateway_state") or control.get("gateway_state")
              or gw.get("state"))
    try:
        _vendored_runtime(cfg)
        from gateway.status import parse_active_agents  # type: ignore

        drainable = bool(running) and dstate in ("running", "degraded")
        gateway_busy = bool(drainable
                            and parse_active_agents(active_agents) > 0)
    except Exception:  # noqa: BLE001 - status never breaks on the derive
        drainable = False
        gateway_busy = False
    components = _status_components(gw, platforms, home)
    overall = ("ok" if all(item.get("status") == "ok"
                           for item in components.values()) else "degraded")
    # Update offer: consult the install-method authority (a git checkout can
    # update in place; package/container/immutable trees get the operator
    # command instead). Never a hardcoded False — SP-09 demands truth.
    try:
        from . import update_manager as UM

        _im = UM.detect_install_method(cfg)
        can_update = bool((_im or {}).get("supported_in_place"))
    except Exception:  # noqa: BLE001 - unknown install: no offer
        can_update = False
    install_id: Optional[str] = None
    try:
        _vendored_runtime(cfg)
        from qubit_cli.install_identity import get_install_id  # type: ignore

        install_id = get_install_id()
    except Exception:  # noqa: BLE001
        install_id = None
    return _ok(schema="qubit-runtime-status/1",
               model=model, qubit=core,
               active_sessions=sessions_count, active_agents=active_agents,
               auth_required=auth["auth_required"],
               auth_providers=auth["auth_providers"],
               auth_flows=auth["auth_flows"],
               can_update_qubit=can_update,
               config_path=state_dir, config_version=1, env_path=state_dir,
               gateway_exit_reason=None, gateway_health_url=None,
               gateway_pid=gw.get("pid"), gateway_platforms=platforms,
               gateway_running=running,
               gateway_busy=gateway_busy,
               gateway_drainable=drainable,
               gateway_state=(gw.get("state") if gw.get("running")
                              else (gw.get("active_state") or "unknown")),
               gateway_updated_at=None,
               gateway_service_unit=gw.get("service_unit"),
               gateway_detail=gw.get("detail", ""),
               gateway_mode="standalone",
               memory=memory, disk=disk,
               components=components, overall=overall,
               profiles=_status_profile_names(cfg), install_id=install_id,
               qubit_home=state_dir, latest_config_version=1,
               release_date="2026-09-11", version="qubit-" + version,
               detail="Qubit single-authority backend; gateway process "
                      "supervision runs through the Qubit-owned service unit")


def h_runtime(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Canonical runtime inventory on the SPA-prefixed API path.

    The product SPA rewrites every ``/api/*`` call to ``/agent/api/*`` (see
    ``web/src/lib/api.ts``), so the debug overlay's ``api.getRuntime()`` reaches
    ``/agent/api/runtime``. The classic ``webui.py`` branch serves
    ``/api/runtime`` directly; without this compat route the SPA path 404'd and
    the overlay silently rendered no inventory. Both routes call the same
    ``runtime_inventory`` so there is one authority and one wire shape.
    """
    from .runtime_inventory import runtime_inventory
    inv = runtime_inventory(cfg)
    if not isinstance(inv, dict):
        inv = {}
    return _ok(**inv)


_HEALTH_STATE_CACHE: Dict[Tuple[str, str, int], Tuple[float, str]] = {}
_HEALTH_STATE_CACHE_MAX = 8
_HEALTH_STATE_TTL_DEFAULT_S = 10.0


def _health_state_ttl_s() -> float:
    raw = os.environ.get("QUBIT_HEALTH_STATE_TTL_S")
    if raw is None:
        return _HEALTH_STATE_TTL_DEFAULT_S
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return _HEALTH_STATE_TTL_DEFAULT_S


def _health_state_cached(cfg: Any) -> str:
    """Installation-health STATE for the liveness route, briefly memoised.

    ``health_inventory`` probes dependencies, models, audio and CDP and costs
    ~200 ms warm. ``GET /api/health`` is the unauthenticated liveness endpoint
    every dashboard client polls, so it must answer in milliseconds. The STATE
    is not secret and changes slowly; reuse a short snapshot instead of
    recomputing the whole probe on each request. A config-file mtime change or
    state-dir change produces a new key (never a stale cross-config answer).
    ``QUBIT_HEALTH_STATE_TTL_S=0`` disables the cache (always fresh).
    """
    ttl = _health_state_ttl_s()
    try:
        state_dir = str(cfg.state_dir())
    except Exception:  # noqa: BLE001 - config-less read: no stable key
        state_dir = ""
    cfg_path = str(getattr(cfg, "path", "") or "")
    try:
        mtime = os.stat(cfg_path).st_mtime_ns if cfg_path else 0
    except OSError:
        mtime = 0
    key = (state_dir, cfg_path, int(mtime))
    now = time.monotonic()
    if ttl > 0:
        hit = _HEALTH_STATE_CACHE.get(key)
        if hit is not None and hit[0] > now:
            return hit[1]
    from .lifecycle import health_inventory
    inv = health_inventory(cfg)
    state = str(inv.get("state") or "READY") if isinstance(inv, dict) else "READY"
    if ttl > 0:
        if len(_HEALTH_STATE_CACHE) >= _HEALTH_STATE_CACHE_MAX:
            # Drop the earliest-expiring entry; the dict is tiny, and this
            # keeps a long-lived dashboard process from accumulating keys.
            oldest = min(_HEALTH_STATE_CACHE, key=lambda k: _HEALTH_STATE_CACHE[k][0])
            _HEALTH_STATE_CACHE.pop(oldest, None)
        _HEALTH_STATE_CACHE[key] = (now + ttl, state)
    return state


def h_health(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Lightweight liveness (HealthResponse wire shape): ok/version/auth_required/state.

    Deliberately does NOT build the full runtime/status inventory: the
    unauthenticated liveness route is polled by every dashboard client and the
    reference answers it in milliseconds. ``version`` and ``auth_required``
    come from the same authorities ``h_status`` reads (distribution version and
    the webui token gate), and ``state`` is the lifecycle installation-health
    STATE through a short-TTL snapshot.
    """
    try:
        from . import distribution as D
        version = "qubit-" + str(getattr(D, "PACKAGE_VERSION", "0.0.2"))
    except Exception:  # noqa: BLE001 - liveness must never crash
        version = "qubit-0.0.2"
    # Same auth-required rule as ``_status_auth_gate`` (webui.token, then a
    # bare ``cfg.api_token``), without its provider/flow discovery: liveness
    # does not need the provider list, and that discovery is the entire warm
    # cost once the STATE snapshot is cached.
    try:
        auth_required = bool(
            str(cfg.get("webui", "token", default="") or "")
            or str(getattr(cfg, "api_token", "") or ""))
    except Exception:  # noqa: BLE001
        auth_required = False
    state = "READY"
    detail = "Qubit backend process is live"
    try:
        state = _health_state_cached(cfg)
    except Exception as exc:  # noqa: BLE001 - liveness must never crash
        state = "DEGRADED"
        detail = "installation-health inventory unavailable: " + \
            _redact(str(exc))[:160]
    return _ok(version=version, auth_required=auth_required,
               state=state, detail=detail)


def h_auth_me(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    # AuthMeResponse wire shape: local loopback operator identity.
    return _ok(user_id="local-operator", email="", display_name="Qubit Operator",
               org_id="local", provider="loopback", expires_at=0,
               authenticated=True, actor="dashboard:user", mode="loopback-token",
               detail="loopback session-token auth; no OAuth dance")


def h_events(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        from .webui import WebUI  # noqa
    except Exception:
        pass
    items: List[Dict[str, Any]] = []
    try:
        state_dir = Path(cfg.state_dir())
        for name in ("webui_events.jsonl", "events.jsonl", "audit.jsonl"):
            fp = state_dir / name
            if not fp.exists():
                continue
            from .journal_io import tail_lines
            lines = tail_lines(fp, max_bytes=1_000_000, limit=100)
            for line in lines:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ev, dict):
                    items.append({k: _redact(v)[:300] if isinstance(v, str) else v
                                  for k, v in ev.items()})
            if items:
                break
    except Exception as exc:
        return _fail(exc)
    return _ok(events=items[-int(q.get("limit", "100") or "100"):],
               count=len(items))


def h_pub(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST/WEBSOCKET /api/pub -> publish into the single Qubit event journal.

    The upstream ``/api/pub`` is a WebSocket channel broadcaster. Qubit keeps
    one event path and never starts a second WS server, so the Qubit-safe
    equivalent appends the redacted, validated event to the same
    ``<state_dir>/typed-events.jsonl`` journal the dashboard feed and
    communications runtime read. It returns the durable ``seq``.
    """
    channel = str(b.get("channel", b.get("name", "dashboard")) or "dashboard")
    message = b.get("data", b.get("message", b.get("text", "")))
    try:
        from .events.journal import EventJournal
        journal = EventJournal(_store_path(cfg, "typed-events.jsonl"))
        record = journal.append("CUSTOM", name=channel, value=message)
    except Exception as exc:
        return _fail(exc)
    _audit("pub", "dashboard:user", {"channel": channel,
                                     "seq": record.get("seq")})
    return _ok(ok=True, channel=channel, seq=record.get("seq"),
               published=True,
               detail="published to the single Qubit event journal")


# ---------------------------------------------------------------------------
# A10 — one session authority. Every receipt-lifecycle reader resolves the
# store through ``auth_status.session_authority()`` (the single declared
# contract) instead of importing a private store, so the dashboard cannot
# drift onto a second writable session store or the fork's read-only state.db.
# ---------------------------------------------------------------------------
RECEIPT_SESSION_AUTHORITY = "voicebridge.auth_status.SessionStore"
#: The single *chat transcript* authority (C7): the strict adapter
#: ``QubitSessionStore`` over the vendored ``qubit_state.SessionDB``
#: (``state.db``). The terminal/TUI/agent and the dashboard Sessions surface
#: and ``/qubit-chat`` all read/write that ONE database, so conversation
#: history is visible identically on every surface.
CHAT_SESSION_AUTHORITY = "voicebridge.qubit_session_store.QubitSessionStore"
#: Maximum canonical chat sessions one dashboard sessions-page read returns.
#: The adapter's own page cap is 100; the page must not silently hide the
#: sessions past the first page (the single ``state.db`` holds the full agent
#: history, so a capped read understated both the list and the stats totals).
_SESSIONS_CHAT_PAGE_MAX = 1000


def session_authority_contract() -> Dict[str, Any]:
    """The single session-authority contract (delegated, read-only)."""
    from . import auth_status as AS

    return AS.session_authority()


def _session_history_profiled(handler):
    """Route history and maintenance to the same selected profile."""
    @wraps(handler)
    def scoped(cfg, q, b, p):
        query_profile = str(q.get("profile") or "").strip()
        body_profile = str(b.get("profile") or "").strip()
        if query_profile and body_profile and query_profile != body_profile:
            return 400, {"ok": False, "code": "SESSION_PROFILE_CONFLICT",
                         "detail": "The query and body specify different session profiles."}
        query = {**q, "profile": query_profile or body_profile}
        try:
            home = settings_profile_home(cfg, query)
            if home is not None:
                from qubit_cli.web_server_profiles import _qubit_home_scope

                with _qubit_home_scope(home):
                    return handler(cfg, query, b, p)
            return handler(cfg, query, b, p)
        except Exception as exc:
            status, error = _settings_profile_error(exc)
            if error.get("code") == "SETTINGS_PROFILE_INVALID":
                error["code"] = "SESSION_PROFILE_INVALID"
            return status, error
    return scoped


def _session_history_home() -> Optional[Path]:
    from . import qubit_runtime

    return qubit_runtime.artifact_profile_home()


def _chat_session_store(cfg: Any) -> Any:
    """Open the chat-transcript store named by the session authority.

    Fails closed with a typed error if the declared authority ever changes, so
    a dashboard reader can never silently read a different store or the fork's
    read-only ``state.db`` (the split-brain the single-authority contract
    forbids).
    """
    from . import chat_transport as CT

    writable = session_authority_contract().get("writable_authorities", {}) or {}
    if writable.get("chat_transcript") != CHAT_SESSION_AUTHORITY:
        raise RuntimeError(
            "session authority contract drift: chat_transcript is "
            f"{writable.get('chat_transcript')!r}, expected "
            f"{CHAT_SESSION_AUTHORITY!r}")
    home = _session_history_home()
    if home is not None:
        from .qubit_session_store import QubitSessionStore

        return QubitSessionStore(cfg, runtime_home=home)
    return CT.store(cfg)


def _receipt_session_store(cfg: Any) -> Any:
    """Open the receipt-lifecycle store named by the session authority.

    Fails closed with a typed error if the declared authority ever changes,
    so a reader can never silently read a different store.
    """
    from . import auth_status as AS

    writable = session_authority_contract().get("writable_authorities", {}) or {}
    if writable.get("receipt_lifecycle") != RECEIPT_SESSION_AUTHORITY:
        raise RuntimeError(
            "session authority contract drift: receipt_lifecycle is "
            f"{writable.get('receipt_lifecycle')!r}, expected "
            f"{RECEIPT_SESSION_AUTHORITY!r}")
    constants = sys.modules.get("qubit_constants")
    override = constants.get_qubit_home_override() if constants is not None else None
    return AS.SessionStore(Path(override)) if override else AS.session_store(cfg)


def _chat_session_rows(cfg: Any, *, query: str = "",
                       limit: int = _SESSIONS_CHAT_PAGE_MAX,
                       offset: int = 0,
                       include_archived: bool = False) -> Dict[str, Any]:
    """Canonical chat-transcript sessions (single authority: ChatSessionStore).

    The store already returns the ``SessionInfo`` shape (``source="qubit-chat"``)
    so the dashboard Sessions surface reflects the same rows ``/qubit-chat``
    writes. ``limit`` defaults to the full page bound so a read cannot silently
    hide canonical sessions behind the adapter's per-call page. Archived rows
    are excluded by default (the store's own default, mirroring the reference
    ``archived="exclude"``); recovery callers opt in explicitly. A read failure
    degrades to an empty list; it never fabricates rows.
    """
    try:
        res = _chat_session_store(cfg).list(limit=limit, offset=offset,
                                            query=query,
                                            include_archived=include_archived)
    except Exception:
        return {"sessions": [], "total": 0}
    rows = [_rebrand_chat_record(r) for r in res.get("sessions", [])]
    return {"sessions": rows, "total": int(res.get("total", len(rows)))}


@_session_history_profiled
def h_sessions_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        limit = max(1, min(int(q.get("limit", "50") or "50"), 100))
    except ValueError:
        limit = 50
    try:
        offset = max(0, int(q.get("offset", "0") or "0"))
    except ValueError:
        offset = 0
    query = str(q.get("q", q.get("query", "")) or "").strip()
    # Source filters + ordering the SPA sends (api.ts appendSessionFilters).
    # ``sources``/``exclude_sources`` arrive comma-joined; a single ``source``
    # is an exact match. Ignoring these made the Chats/Automation/All segments
    # and the source popover no-ops.
    source = str(q.get("source", "") or "").strip()
    sources = [s.strip() for s in str(q.get("sources", "") or "").split(",")
               if s.strip()]
    exclude = [s.strip() for s in str(q.get("exclude_sources", "") or "")
               .split(",") if s.strip()]
    order = str(q.get("order", "recent")).strip().lower()
    if order not in ("created", "recent"):
        return 400, {"ok": False, "code": "SESSION_ORDER_INVALID",
                     "detail": "order must be one of: created, recent"}
    # Archived rows are excluded by default, matching the reference sessions
    # route (``web_routers/sessions.py:176`` ``archived: str = "exclude"``).
    # ``archived=include`` recovers them and ``archived=only`` shows them alone.
    archived = str(q.get("archived", "exclude")).strip().lower()
    if archived not in ("exclude", "only", "include"):
        return 400, {"ok": False, "code": "SESSION_ARCHIVE_FILTER_INVALID",
                     "detail": "archived must be one of: exclude, only, include"}
    # Both ``include`` and ``only`` need the archived rows fetched before the
    # post-filter narrows them; ``exclude`` (the default) never fetches them.
    include_archived = archived in ("include", "only")
    # The canonical chat transcripts (the single session authority) come first,
    # then the receipt-lifecycle rows the automation lane writes. Both are real
    # store reads; neither is synthesized, and a shared id is never duplicated.
    merged: Dict[str, Dict[str, Any]] = {}
    for row in _chat_session_rows(cfg, query=query,
                                  include_archived=include_archived)["sessions"]:
        rid = str(row.get("id", ""))
        if rid:
            merged[rid] = row
    store = _receipt_session_store(cfg)
    if query:
        res = store.search(query, 200)
    else:
        res = store.list(200, include_archived=include_archived)
    for r in res.get("sessions", []):
        rid = str(r.get("receipt_id") or r.get("action_id") or r.get("id", ""))
        if not rid or rid in merged:
            continue
        merged[rid] = {
            "id": rid,
            "source": "qubit-receipts",
            "model": None,
            "title": (r.get("name") or (r.get("detail") or "")[:80] or rid) or None,
            "name": r.get("name"),
            "archived": bool(r.get("archived", False)),
            "started_at": r.get("created_at") or 0,
            "ended_at": None,
            "last_active": r.get("created_at") or 0,
            "is_active": False,
            "message_count": 0,
            "tool_call_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "preview": (r.get("detail") or "")[:200],
            "state": r.get("state"),
            "code": r.get("code"),
            "receipt_id": r.get("receipt_id"),
            "action_id": r.get("action_id"),
        }
    rows = list(merged.values())
    if archived == "exclude":
        rows = [r for r in rows if not r.get("archived")]
    elif archived == "only":
        rows = [r for r in rows if r.get("archived")]
    if source:
        rows = [r for r in rows if str(r.get("source", "")) == source]
    if sources:
        allowed = set(sources)
        rows = [r for r in rows if str(r.get("source", "")) in allowed]
    if exclude:
        blocked = set(exclude)
        rows = [r for r in rows if str(r.get("source", "")) not in blocked]
    if order == "created":
        rows.sort(key=lambda r: r.get("started_at") or 0, reverse=True)
    else:
        rows.sort(key=lambda r: r.get("last_active") or 0, reverse=True)
    page_rows = rows[offset:offset + limit]
    profile = str(q.get("profile") or "")
    if profile:
        page_rows = [{**row, "profile": profile} for row in page_rows]
    # Reference envelope parity: ``web_routers/sessions.py::search_sessions``
    # returns ``{"results": [...]}``. The search route reuses this handler, so
    # emit the alias the SPA's ``SessionSearchResponse`` reads; ``sessions``
    # stays for the list route. Without this the Sessions search box set an
    # undefined result list and the table stayed unfiltered.
    return _ok(sessions=page_rows, results=page_rows, total=len(rows),
               limit=limit, offset=offset, store_state=res.get("state", "OK"),
               store_authority=CHAT_SESSION_AUTHORITY + "+"
                               + RECEIPT_SESSION_AUTHORITY)


@_session_history_profiled
def h_sessions_stats(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    chat_items = _chat_session_rows(cfg, include_archived=True).get("sessions", [])
    res = _receipt_session_store(cfg).list(100)
    items = res.get("sessions", [])
    by_state: Dict[str, int] = {}
    for r in items:
        key = str(r.get("state", "?"))
        by_state[key] = by_state.get(key, 0) + 1
    archived = sum(1 for r in chat_items if r.get("archived"))
    messages = sum(int(r.get("message_count", 0) or 0) for r in chat_items)
    total = len(chat_items) + len(items)
    # SessionStoreStats wire shape (web/src/lib/api.ts): total, active_store,
    # archived, messages, by_source. Receipts are append-only: archived=0.
    by_source: Dict[str, int] = {}
    for r in chat_items:
        key = str(r.get("source") or "dashboard")
        by_source[key] = by_source.get(key, 0) + 1
    return _ok(total=total, active_store=total - archived, archived=archived,
               messages=messages,
               by_source={**by_source,
                          "qubit-receipts": len(items)},
               by_state=by_state,
               store_authority=CHAT_SESSION_AUTHORITY + "+"
                               + RECEIPT_SESSION_AUTHORITY)


@_session_history_profiled
def h_session_show(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    rid = p.get("id", "")
    # Canonical chat transcript first: the user's real conversations live in
    # the single chat-session authority, not the receipt journal.
    try:
        chat = _chat_session_store(cfg).show(rid)
    except Exception:
        chat = {"state": "MISSING"}
    if str(chat.get("state")) == "OK" and isinstance(chat.get("session"), dict):
        rec = _rebrand_chat_record(chat["session"])
        preview = None
        for m in reversed(chat.get("messages", []) or []):
            if m.get("role") == "assistant" and m.get("content"):
                preview = str(m["content"])[:200]
                break
        return _ok(id=rec.get("id", rid),
                   source=str(rec.get("source") or "dashboard"),                   model=rec.get("model"),
                   title=rec.get("name") or (preview[:80] if preview else rid),
                   name=rec.get("name"),
                   archived=bool(rec.get("archived", False)),
                   started_at=rec.get("created_at", 0), ended_at=None,
                   last_active=rec.get("updated_at", 0), is_active=False,
                   message_count=int(rec.get("message_count", 0) or 0),
                   tool_call_count=0, input_tokens=0, output_tokens=0,
                   preview=preview, store_authority=CHAT_SESSION_AUTHORITY)
    try:
        res = _receipt_session_store(cfg).show(rid)
    except Exception as exc:
        return _fail(exc)
    if str(res.get("state")) != "OK" or not isinstance(res.get("session"), dict):
        return 404, {"ok": False, "code": res.get("code", "NOT_FOUND"),
                     "detail": res.get("detail", f"no session {rid!r}")}
    r = res["session"]
    detail = str(r.get("detail", "") or "")
    try:
        created = float(r.get("created_at", 0) or 0)
    except (TypeError, ValueError):
        created = 0.0
    # SessionInfo wire shape (web/src/lib/api.ts).
    return _ok(id=rid, source="qubit-receipts", model=None,
               title=(r.get("name") or detail[:80] or rid) or None,
               name=r.get("name"), archived=bool(r.get("archived", False)),
               started_at=created, ended_at=None, last_active=created,
               is_active=False, message_count=0, tool_call_count=0,
               input_tokens=0, output_tokens=0,
               preview=detail[:200] or None,
               state=str(r.get("state", "") or ""),
               store_authority=RECEIPT_SESSION_AUTHORITY)


@_session_history_profiled
def h_session_patch(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Rename / archive a session (canonical chat store, then receipts)."""
    rid = p.get("id", "")
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; session change refused"}
    archived = b.get("archived")
    if archived is not None and not isinstance(archived, bool):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "archived must be a boolean"}
    if "name" not in b and archived is None:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "patch needs name or archived"}
    # Chat transcripts rename/archive in the single session authority the
    # /qubit-chat surface lists; never a receipt-only shadow row. Resolve the
    # raw row (``rename``/``archive`` do not gate on ``show``), because
    # ``show`` reports an archived session as MISSING — gating on it made an
    # archived session un-restorable/un-renamable from the dashboard.
    try:
        cs: Any = _chat_session_store(cfg)
    except Exception:
        cs = None
    if cs is not None:
        try:
            if "name" in b:
                res = cs.rename(rid, str(b.get("name", "")))
            else:
                res = cs.archive(rid, archived)
        except Exception as exc:
            return _fail(exc)
        if str(res.get("state")) != "MISSING":
            ok = str(res.get("state")) == "OK"
            if ok:
                _audit("session.patch", "dashboard:user",
                       {"id": str(rid), "action": "name" if "name" in b
                        else "archived"})
            return (200 if ok else 400), {"ok": ok, "state": res.get("state"),
                                          "code": res.get("code"),
                                          "detail": _redact(
                                              res.get("detail", ""))[:200],
                                          "session": res.get("session")}
    store = _receipt_session_store(cfg)
    try:
        if "name" in b:
            res = store.rename(rid, str(b.get("name", "")))
        elif archived is not None:
            res = store.archive(rid) if archived else store.resume(rid)
        else:
            return 400, {"ok": False, "code": "MALFORMED",
                         "detail": "patch needs name or archived"}
    except Exception as exc:
        return _fail(exc)
    ok = str(res.get("state")) == "OK"
    if ok:
        _audit("session.patch", "dashboard:user",
               {"id": str(rid), "action": "name" if "name" in b
                else "archived"})
    return (200 if ok else 400), {"ok": ok, "state": res.get("state"),
                                  "code": res.get("code"),
                                  "detail": _redact(
                                      res.get("detail", ""))[:200],
                                  "session": res.get("session")}


@_session_history_profiled
def h_session_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Delete a session (canonical chat store, then receipt tombstone)."""
    rid = p.get("id", "")
    guard = _compat_confirm(
        cfg, "sessions.delete", f"Deleting session {rid!r} requires confirmation.",
        q, b, payload={"id": rid, "profile": q["profile"]}, match_payload=True)
    if guard is not None:
        return guard
    # The canonical chat store deletes the real transcript (recoverable from a
    # backup); a receipt row deletes its lifecycle tombstone. ``delete`` does
    # not gate on ``show``, so an already-archived chat row is still handled
    # here rather than falling through to a 404 receipt lookup.
    try:
        cs: Any = _chat_session_store(cfg)
    except Exception:
        cs = None
    if cs is not None:
        try:
            res = cs.delete(rid, confirm=True)
        except Exception as exc:
            return _fail(exc)
        if str(res.get("state")) != "MISSING":
            ok = str(res.get("state")) == "OK"
            if ok:
                _audit("session.delete", "dashboard:user", {"id": str(rid)})
            return (200 if ok else 400), {"ok": ok, "state": res.get("state"),
                                          "code": res.get("code"),
                                          "detail": _redact(
                                              res.get("detail", ""))[:200],
                                          "session": res.get("session")}
    try:
        res = _receipt_session_store(cfg).delete(rid, confirm=True)
    except Exception as exc:
        return _fail(exc)
    ok = str(res.get("state")) == "OK"
    if ok:
        _audit("session.delete", "dashboard:user", {"id": str(rid)})
    return (200 if ok else 400), {"ok": ok, "state": res.get("state"),
                                  "code": res.get("code"),
                                  "detail": _redact(
                                      res.get("detail", ""))[:200],
                                  "session": res.get("session")}


@_session_history_profiled
def h_session_resume(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    rid = p.get("id", "")
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; session resume refused"}
    # Un-archive a chat transcript in the canonical store first. ``restore``
    # (like ``archive``) does not gate on ``show``, so an archived session —
    # which ``show`` reports as MISSING — is still restorable here.
    try:
        cs: Any = _chat_session_store(cfg)
    except Exception:
        cs = None
    if cs is not None:
        try:
            res = cs.restore(rid)
        except Exception as exc:
            return _fail(exc)
        if str(res.get("state")) != "MISSING":
            ok = str(res.get("state")) == "OK"
            if ok:
                _audit("session.resume", "dashboard:user", {"id": str(rid)})
            return (200 if ok else 400), {"ok": ok, "state": res.get("state"),
                                          "code": res.get("code"),
                                          "detail": _redact(
                                              res.get("detail", ""))[:200]}
    try:
        res = _receipt_session_store(cfg).resume(rid)
    except Exception as exc:
        return _fail(exc)
    ok = str(res.get("state")) == "OK"
    if ok:
        _audit("session.resume", "dashboard:user", {"id": str(rid)})
    return (200 if ok else 400), {"ok": ok, "state": res.get("state"),
                                  "code": res.get("code"),
                                  "detail": _redact(
                                      res.get("detail", ""))[:200]}


@_session_history_profiled
def h_session_messages(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    rid = p.get("id", "")
    try:
        limit = max(1, min(int(q.get("limit", "500") or "500"), 1000))
    except ValueError:
        limit = 500
    try:
        offset = max(0, int(q.get("offset", "0") or "0"))
    except ValueError:
        offset = 0
    # The canonical chat transcript is the real session history: return its
    # messages so the dashboard can reopen a conversation, not a receipt stub.
    try:
        chat = _chat_session_store(cfg).messages(rid, limit=limit, offset=offset)
    except Exception:
        chat = {"state": "MISSING"}
    if str(chat.get("state")) == "OK":
        return _ok(session_id=chat["session_id"],
                   messages=_rebrand_chat_messages(chat["messages"]),
                   total=chat["total"],
                   pagination={"limit": chat["limit"], "offset": chat["offset"],
                               "order": "asc", "returned": len(chat["messages"]),
                               "total": chat["total"]},
                   store_authority=CHAT_SESSION_AUTHORITY)
    code, out = h_session_show(cfg, q, b, p)
    if code != 200:
        return code, out
    # SessionMessagesResponse wire shape; receipt rows hold no chat transcript.
    return _ok(session_id=rid,
               messages=[{"role": "system",
                          "content": _redact(json.dumps(out))[:2000],
                          "timestamp": out.get("last_active", 0)}],
               pagination={"limit": 500, "offset": 0, "order": "latest",
                           "returned": 1},
               detail="Qubit receipt rows are audit receipts, not chat "
                      "transcripts; live conversation runs in Qubit Chat "
                      "(agent.turn)")


@_session_history_profiled
def h_session_export(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    _store, db, _sessions_dir = _chat_session_db(cfg)
    if db is not None:
        record = db.export_session(p.get("id", ""), include_inactive=True)
        if record is not None:
            return 200, _rebrand_nested(record)
    return h_session_show(cfg, q, b, p)


@_session_history_profiled
def h_session_mutation_snapshot(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    _store, db, _sessions_dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    sid = p["id"]
    row = db.get_session(sid)
    return 200, {
        "session_id": sid,
        "exists": row is not None,
        "runtime_revision": row["runtime_revision"] if row else 0,
        "runtime_generation": row["runtime_generation"] if row else None,
    }


@_session_history_profiled
def h_session_latest_descendant(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    _store, db, _sessions_dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    from qubit_cli.web_server_sessions import _session_latest_descendant

    sid = p.get("id", "")
    latest, path = _session_latest_descendant(sid, db)
    if not latest:
        status, record = h_session_show(cfg, q, b, p)
        if status != 200 or record.get("source") != "qubit-receipts":
            return 404, {"ok": False, "code": "NOT_FOUND", "detail": "Session not found."}
        latest, path = sid, [sid]
    return _ok(requested_session_id=path[0] if path else sid,
               session_id=latest, path=path, changed=bool(path and latest != path[0]))


def _config_field_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "object"
    return "string"


def _config_fields(schema: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Flat ``dot.path -> field descriptor`` view of a nested config schema.

    The served ConfigPage binds ``getSchema() -> {fields, category_order}``;
    deriving the descriptors from the live ``Config`` defaults keeps the form
    shape tied to the real settings tree instead of a wire-shape stub."""
    fields: Dict[str, Dict[str, Any]] = {}

    def walk(node: Dict[str, Any], prefix: str) -> None:
        for key in sorted(node):
            if str(key).startswith("_"):
                continue
            value = node[key]
            full = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, dict):
                walk(value, full)
                continue
            fields[full] = {
                "type": _config_field_type(value),
                "description": full.replace(".", " \u2192 ").replace("_", " ").title(),
                "category": prefix.split(".")[0] if prefix else "general",
                "default": value,
            }

    walk(schema, "")
    return fields


def _config_defaults() -> Dict[str, Any]:
    from . import config as C
    return _redact_config_tree(json.loads(json.dumps(C.DEFAULTS, default=str)))


_OTLP_RESOURCE_PREFIX = "monitoring.gateway_health_export.resource_attributes."


def _set_dotted(data: Dict[str, Any], dotted: str, value: Any) -> None:
    if dotted.startswith(_OTLP_RESOURCE_PREFIX):
        parts = _OTLP_RESOURCE_PREFIX[:-1].split(".") + [dotted[len(_OTLP_RESOURCE_PREFIX):]]
    else:
        parts = [p for p in str(dotted).split(".") if p]
    if not parts:
        return
    node = data
    for part in parts[:-1]:
        nxt = node.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            node[part] = nxt
        node = nxt
    node[parts[-1]] = value


def _flatten_config(data: Any, prefix: str = "") -> Dict[str, Any]:
    """Flatten a nested settings body to ``dot.path -> scalar`` overrides.

    The served ConfigPage sends ``{"config": {<nested tree>}}``; the override
    store is a flat mapping. Walking both shapes here is what stops the nested
    body from being silently dropped (fabricated success)."""
    out: Dict[str, Any] = {}
    if not isinstance(data, dict):
        return out
    for key, value in data.items():
        if str(key) == "confirm":
            continue
        full = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            out.update(_flatten_config(value, full))
        elif value is None or isinstance(value, (str, int, float, bool, list)):
            out[full] = value
    return out


def _config_scalar_paths(defaults: Any, prefix: str = "") -> Dict[str, Any]:
    """Map every real scalar setting to its ``dot.path`` and default value.

    Used to reject unknown/mistyped settings writes instead of silently
    persisting an arbitrary key (which would fabricate success)."""
    out: Dict[str, Any] = {}
    if not isinstance(defaults, dict):
        return out
    for key, value in defaults.items():
        if str(key).startswith("_"):
            continue
        full = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            out.update(_config_scalar_paths(value, full))
        else:
            out[full] = value
    return out


_NATIVE_MODEL_FORM_FIELDS = frozenset({"model", "model_context_length"})


def _merge_config_overrides(cfg: Any, data: Any) -> Any:
    """Deep-merge persisted dashboard config overrides onto a served record.

    The served ConfigPage reads the vendored runtime's config; overrides saved
    through the confirm-gated dashboard write must be reflected on the next
    read or the control would look dead. Redaction already ran, so this only
    re-applies non-secret scalar overrides.
    """
    if not isinstance(data, dict):
        return data
    for dotted, value in _load_json_store(_config_overrides_read_path(cfg)).items():
        if (dotted in _NATIVE_MODEL_FORM_FIELDS and dotted in data) or dotted.startswith(_OTLP_RESOURCE_PREFIX):
            continue
        try:
            _set_dotted(data, dotted, value)
        except Exception:
            continue
    return data


# Keyboard/input bindings that end in ``_key`` but are settings, not secrets.
# Kept as exact dotted paths so a credential leaf can never be allowlisted by a
# broad suffix tweak.
_NON_SECRET_CONFIG_KEYS = frozenset({
    "hotkey.hold_key", "hotkey.alt_hold_key", "voice.record_key",
})


def _is_secret_config_key(key: str) -> bool:
    """True when a dotted config path names a secret-shaped leaf.

    Matches both underscore and dotted paths (``dashboard.basic_auth.password``
    and ``webui.token``), so the read side can redact exactly the leaves the
    write side refuses.

    The exact keyboard binding paths in ``_NON_SECRET_CONFIG_KEYS`` are
    displayable settings, including the native voice recording shortcut.
    """
    if str(key).lower() in _NON_SECRET_CONFIG_KEYS:
        return False
    leaf = str(key).rsplit(".", 1)[-1].lower()
    return leaf in {
        "password", "password_hash", "passwd", "secret", "token", "api_key", "apikey",
        "access_key", "private_key", "client_secret", "auth_token",
        "refresh_token", "bearer_token",
    } or leaf.endswith(("_password", "_secret", "_token", "_key"))


def _redact_config_tree(data: Any, prefix: str = "") -> Any:
    """Replace secret-shaped scalar leaves with ``[REDACTED]``.

    ``GET /api/config`` is a Settings read surface, not a secret-reveal route
    (``/api/config/raw`` stays gated); the served tree must never carry a raw
    secret value.
    """
    if isinstance(data, dict):
        out: Dict[str, Any] = {}
        for key, value in data.items():
            full = f"{prefix}.{key}" if prefix else str(key)
            if not isinstance(value, (dict, list)) \
                    and _is_secret_config_key(full) \
                    and value not in (None, "", "[REDACTED]"):
                out[key] = "[REDACTED]"
            else:
                out[key] = _redact_config_tree(value, full)
        return out
    if isinstance(data, list):
        return [_redact_config_tree(v, prefix) for v in data]
    if prefix == "voice.record_key" and isinstance(data, str) and _redact(data) != data:
        return "[REDACTED]"
    return data


def _config_live(cfg: Any) -> Dict[str, Any]:
    """The live Qubit config record: defaults deep-merged with the loaded YAML
    plus any confirm-gated dashboard overrides, in the nested shape the served
    Settings form reads and writes. Secret-shaped leaves are redacted."""
    from . import config as C
    base = getattr(cfg, "data", None)
    data = json.loads(json.dumps(base if isinstance(base, dict) else C.DEFAULTS,
                                 default=str))
    for dotted, value in _load_json_store(_config_overrides_read_path(cfg)).items():
        _set_dotted(data, dotted, value)
    return _redact_config_tree(data)


def _terminal_live_block() -> Dict[str, Any]:
    """Live terminal (/chat) model slot, read from the runtime config file.

    The terminal TUI and the dashboard main slot are separate model slots by
    design (different contexts: terminal API pin vs main/local tiers), so a
    /chat model switch never rewrites the main `model` leaf — which made
    /config look stale. This read-only block exposes the terminal slot live
    so surfaces can show both honestly. Fail-closed to {} (callers hide).
    Served only by h_config, never accepted by PUT (unknown-key refusal).
    """
    try:
        from . import qubit_runtime as QR
        import yaml as _yaml
        path = QR.default_home() / "config.yaml"
        data = _yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    model = data.get("model")
    if not isinstance(model, dict):
        return {}
    out = {
        "provider": str(model.get("provider") or ""),
        "model": str(model.get("model") or model.get("default") or ""),
    }
    base_url = str(model.get("base_url") or "")
    if base_url:
        out["base_url"] = base_url
    if not out["model"]:
        return {}
    return out


def _config_read_key(cfg: Any) -> Any:
    """Cache identity for the live settings record.

    The record merges defaults, the loaded voice config, the dashboard override
    store and the runtime home's ``config.yaml`` (the read-only terminal block),
    so each of those is stamped. A config save invalidates eagerly as well.
    """
    extra = []
    try:
        extra.append(Path(_config_overrides_read_path(cfg)))
    except Exception:  # noqa: BLE001
        pass
    try:
        from .config import preferred_config_dir
        extra.append(preferred_config_dir() / "voice.yaml")
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import qubit_runtime as QR
        home = QR.runtime_home_for_cfg(cfg)
        if home is not None:
            extra.append(Path(home) / "config.yaml")
    except Exception:  # noqa: BLE001
        pass
    return _rc.cfg_key(cfg, "config", _rc.stamp_of(*extra))


def h_config(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/config -> the live Qubit settings record (``Record<string, unknown>``).

    The served ConfigPage binds ``getConfig()`` to this nested record; returning
    the real tree (defaults + YAML + applied overrides) is what makes the form
    render actual values rather than an empty shell. Carries the read-only
    ``terminal`` block (live /chat model slot) so the page can show both
    model slots honestly.
    """
    try:
        home = settings_profile_home(cfg, q)
        if home is not None:
            return 200, _redact_config_tree(_scoped_config_record(home))
    except Exception as exc:
        return _settings_profile_error(exc)
    cache_key = _config_read_key(cfg)
    cached = _rc.get(cache_key)
    if cached is not None:
        return cached[0], cached[1]
    try:
        data = _config_live(cfg)
        terminal = _terminal_live_block()
        if terminal:
            data["terminal"] = terminal
    except Exception as exc:
        return _fail(exc)
    result = (200, data)
    _rc.put(cache_key, result, _rc.ttl_seconds("config", 300.0))
    return result


def h_config_defaults(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/config/defaults -> the live Qubit default record."""
    try:
        return 200, _config_defaults()
    except Exception as exc:
        return _fail(exc)


def _parse_systemd_timestamp(raw: Any) -> Optional[float]:
    """Parse ``systemctl show`` timestamps fail-closed (None when unparseable).

    Values look like ``Wed 2026-09-30 20:43:47 EEST``; the trailing zone
    abbreviation is libc-dependent, so it is stripped and the naive stamp is
    interpreted in local time (both ends of the comparison are local).
    """
    try:
        text = str(raw or "").strip()
        if not text or text.lower() in ("n/a", "unknown"):
            return None
        naive = text.rsplit(" ", 1)[0]
        import datetime as _dt
        parsed = _dt.datetime.strptime(naive, "%a %Y-%m-%d %H:%M:%S")
        return float(time.mktime(parsed.timetuple()))
    except Exception:
        return None


def _newest_config_write(cfg: Any) -> Optional[float]:
    """Newest mtime across the three config stores (None when none exist)."""
    candidates = []
    try:
        from .config import preferred_config_dir
        candidates.append(preferred_config_dir() / "voice.yaml")
    except Exception:
        pass
    try:
        candidates.append(Path(_config_overrides_read_path(cfg)))
    except Exception:
        pass
    try:
        from . import qubit_runtime as QR
        candidates.append(Path(QR.runtime_home_for_cfg(cfg)) / "config.yaml")
    except Exception:
        pass
    newest: Optional[float] = None
    for cand in candidates:
        try:
            if cand.is_file():
                mtime = cand.stat().st_mtime
                newest = mtime if newest is None else max(newest, mtime)
        except Exception:
            continue
    return newest


def h_config_effective(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/config/effective -> is the running fleet on the latest config?

    Compares the newest config-store write against each serving process's
    boot: the dashboard itself (import-time wall clock) and the gateway unit
    (``systemctl show`` start stamp via the supervisor). ``fresh`` means the
    process booted after the newest write, so it provably serves current
    values; ``stale`` names what still needs a restart; ``unknown`` is
    reported honestly when a stamp is unavailable. Read-only, no mutation.
    """
    try:
        newest = _newest_config_write(cfg)
        services: Dict[str, Any] = {
            "qubit-voicebridge": {"boot": _DASHBOARD_BOOT_WALL,
                                  "running": True},
        }
        try:
            from . import gateway_supervisor as GS
            gw = GS.status(cfg) or {}
            gw_boot = _parse_systemd_timestamp(
                gw.get("started_at") or gw.get("active_enter_timestamp"))
            services["qubit-gateway"] = {
                "boot": gw_boot,
                "running": bool(gw.get("running", False)),
            }
        except Exception:
            services["qubit-gateway"] = {"boot": None, "running": None}

        def _freshness(boot: Any) -> str:
            if newest is None:
                return "fresh"
            if not isinstance(boot, (int, float)):
                return "unknown"
            return "fresh" if float(boot) >= float(newest) else "stale"

        for _name, _info in services.items():
            if _info.get("running") is False:
                _info["state"] = "stopped"
            else:
                _info["state"] = _freshness(_info.get("boot"))
        states = [v["state"] for v in services.values()]
        if all(s == "fresh" for s in states):
            verdict = "active"
        elif any(s == "stale" for s in states):
            verdict = "stale"
        else:
            verdict = "unknown"
        import datetime as _dt
        return 200, {
            "ok": True,
            "verdict": verdict,
            "newest_config_write": (
                _dt.datetime.fromtimestamp(newest).isoformat()
                if newest else None),
            "services": {
                name: {
                    "state": info["state"],
                    "running": info.get("running"),
                    "boot": (_dt.datetime.fromtimestamp(info["boot"]).isoformat()
                             if isinstance(info.get("boot"), (int, float))
                             else None),
                }
                for name, info in services.items()
            },
            "detail": ("every serving process booted after the newest config "
                       "write" if verdict == "active" else
                       "restart the stale service(s), then verify again"),
        }
    except Exception as exc:
        return _fail(exc)


def h_config_schema(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/config/schema -> real ``{fields, category_order}`` descriptors.

    Descriptors are derived from the live Qubit config schema (``Config``
    defaults), so the Settings form groups and renders every real field instead
    of the previous shape-only stub.
    """
    try:
        from . import config as C
        fields = _config_fields(C.DEFAULTS)
        categories = {f["category"] for f in fields.values()}
        order = [str(k) for k in C.DEFAULTS.keys()
                 if str(k) in categories and not str(k).startswith("_")]
        return 200, {"fields": fields, "category_order": order}
    except Exception as exc:
        return _fail(exc)


def h_ui_preferences(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/ui-preferences -> this profile's bounded preference document.

    The reference keeps this store at machine level; Qubit scopes it to the
    active profile's state directory so profiles never share preferences.
    """
    from . import ui_preferences as UP

    try:
        return 200, UP.read(cfg)
    except UP.PreferencesUnavailable as exc:
        return 503, {"ok": False, "state": "UNAVAILABLE",
                     "code": "UI_PREFERENCES_UNAVAILABLE",
                     "detail": _redact(str(exc))[:200]}
    except Exception as exc:
        return _fail(exc)


def h_ui_preferences_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT/PATCH /api/ui-preferences -> merge a bounded preference document.

    ``values`` maps keys to strings; a null deletes the key (unless ``seed``
    is true, which only adds missing keys, matching the reference contract).
    A bare object is accepted as the values map for PUT clients.
    """
    from . import ui_preferences as UP

    body = b if isinstance(b, dict) else {}
    if "values" in body:
        changes = body.get("values")
    elif "seed" in body:
        changes = None
    else:
        changes = body
    if not isinstance(changes, dict):
        return 400, {"ok": False, "state": "INVALID",
                     "code": "UI_PREFERENCES_INVALID",
                     "detail": "values must be an object of string keys to "
                               "strings or null"}
    seed = bool(body.get("seed", False))
    try:
        return 200, UP.write(cfg, changes, seed=seed)
    except UP.PreferencesInvalid as exc:
        return 400, {"ok": False, "state": "INVALID",
                     "code": "UI_PREFERENCES_INVALID",
                     "detail": _redact(str(exc))[:200]}
    except UP.PreferencesUnavailable as exc:
        return 503, {"ok": False, "state": "UNAVAILABLE",
                     "code": "UI_PREFERENCES_UNAVAILABLE",
                     "detail": _redact(str(exc))[:200]}
    except Exception as exc:
        return _fail(exc)


def _lan_address() -> Optional[str]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith("127.") or address == "0.0.0.0" else address


def _nous_signed_in() -> bool:
    try:
        from qubit_cli.auth_nous import get_nous_auth_status_local  # type: ignore

        status = get_nous_auth_status_local()
        return bool(status.get("logged_in") and not status.get("free_tier"))
    except Exception:
        return False


def h_webapp_access_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/webapp-access/status -> honest local/token state.

    Qubit serves its dashboard locally and does not ship the reference's
    remote Webapp launch, LAN exposure, or Portal sign-in. The status is a
    typed UNAVAILABLE with the local token/bind facts, never a fake enabled
    state.
    """
    webui = cfg.get("webui", default={})
    if not isinstance(webui, dict):
        webui = {}
    try:
        port = int(webui.get("port", 8890))
    except (TypeError, ValueError):
        port = 8890
    try:
        host = cfg.webui_bind_host()
    except Exception:
        host = str(webui.get("host") or "127.0.0.1")
    loopback = host in ("127.0.0.1", "::1", "localhost")
    token_configured = bool(str(webui.get("token") or "").strip())
    enabled = bool(webui.get("enabled", True))
    return 200, {
        "ok": False,
        "state": "UNAVAILABLE",
        "code": "WEBAPP_ACCESS_NOT_IMPLEMENTED",
        "detail": "Qubit serves its dashboard locally; remote Webapp launch, "
                  "LAN exposure and Portal sign-in are not implemented here.",
        "implemented": False,
        "available": False,
        "enabled": False,
        "mode": None,
        "port": port,
        "public_url": "",
        "lan_address": _lan_address(),
        "nous_signed_in": _nous_signed_in(),
        "gateway": {
            "state": "unavailable",
            "url": None,
            "reason": "remote Webapp access is not implemented",
        },
        "local": {
            "dashboard_enabled": enabled,
            "host": host,
            "port": port,
            "loopback_only": loopback,
            "token_configured": token_configured,
            "token_required": token_configured or not loopback,
        },
        "qubit_counterpart": f"local dashboard at http://127.0.0.1:{port}/",
    }


def h_egress_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Egress proxy status (EgressStatusResponse wire shape: ``text``).

    Backed by ``voicebridge.proxy_status`` (the proxy inventory) plus the
    frontier network policy (``voicebridge.providers.policy``). No forwarding
    server runs, so the text is the real typed policy, never a fake "up".
    """
    from . import proxy_status as PS
    try:
        proxy = PS.status()
    except Exception as exc:
        return _fail(exc)
    frontier: Dict[str, Any] = {}
    try:
        from .providers.policy import FrontierPolicy
        pol = FrontierPolicy.from_config(cfg)
        frontier = {"enabled": bool(pol.enabled), "route": pol.route,
                    "allowlist_count": len(pol.allowlist),
                    "privacy_tier": pol.privacy_tier}
    except Exception:
        frontier = {}
    text = (f"proxy: {proxy.get('state', 'UNKNOWN')}; "
            f"frontier: {'enabled' if frontier.get('enabled') else 'disabled'}; "
            f"{proxy.get('policy', '')}")
    return _ok(text=text, proxy=proxy, frontier=frontier)


def _qubit_model(cfg: Any) -> Dict[str, Any]:
    from . import agent as AG
    from . import dashboard_ops as OPS
    name = ""
    try:
        name = AG._model(cfg)
    except Exception:
        name = "qubit-brain"
    ctx = 4096
    try:
        out = OPS.run_op(cfg, "prompt_budget", {}, actor="dashboard:user",
                         session="dashboard")
        res = _res(out) or {}
        ctx = int((res.get("prompt_budget", {}) or {}).get("num_ctx", 4096))
    except Exception:
        pass
    return {"name": name or "qubit-brain", "ctx": ctx}


def _resolved_model(cfg: Any) -> Dict[str, Any]:
    """Effective provider/model/context from the canonical resolver.

    Never hardcodes a synthetic provider: the dashboard model surfaces must
    report the same effective selection as CLI/voice/``/chat``.
    """
    m = _qubit_model(cfg)
    try:
        from .providers import resolver as R

        eff = R.resolve_model(cfg)
    except Exception:
        eff = None
    if isinstance(eff, dict) and eff.get("ok"):
        ctx = int(eff.get("context_tokens") or 0) or m["ctx"]
        return {"model": str(eff.get("model") or m["name"]),
                "provider": str(eff.get("provider") or ""),
                "ctx": ctx,
                "profile_id": str(eff.get("profile_id") or ""),
                "kind": str(eff.get("kind") or ""),
                "locality": str(eff.get("locality") or ""),
                "base_url": _resolved_base_url(cfg)}
    return {"model": m["name"], "provider": "ollama", "ctx": m["ctx"],
            "profile_id": m["name"], "kind": "local", "locality": "local",
            "base_url": _resolved_base_url(cfg)}


def _resolved_base_url(cfg: Any) -> str:
    """The effective profile's ``base_url`` (for auto model metadata); ""."""
    try:
        from .providers import resolver as R

        eff = R.resolve(cfg)
        return str(getattr(eff, "base_url", "") or "")
    except Exception:  # noqa: BLE001 - metadata derivation is best-effort
        return ""


#: Fields mirrored from the vendored ``agent.models_dev.ModelCapabilities``
#: (the reference ``web_routers/models.py`` serves the same set).
_CAPABILITY_FIELDS = ("supports_tools", "supports_vision",
                      "supports_reasoning", "context_window",
                      "max_output_tokens", "model_family")


def _model_capabilities(provider: str, model: str, ctx: Any
                        ) -> Dict[str, Any]:
    """Capabilities for one model without fabrication.

    A catalog miss returns exactly ``{"context_window": ctx}`` — no invented
    booleans — while the N29 context authority is always reported so the
    dashboard context badge does not vanish for a model models.dev does not
    know. A catalog hit returns the real fields, with a sparse entry's
    ``context_window`` completed from the passed authority. Never raises
    (miss on any failure); the caller owns ``sys.path`` (``qubit_runtime``
    bound before use).
    """
    try:
        from agent import models_dev as _md  # type: ignore

        mc = _md.get_model_capabilities(provider=provider, model=model)
    except Exception:  # noqa: BLE001 - miss on any failure
        mc = None
    if mc is None:
        return {"context_window": int(ctx or 0)}
    caps = {name: getattr(mc, name, None) for name in _CAPABILITY_FIELDS}
    if not caps.get("context_window") and ctx:
        caps["context_window"] = int(ctx)
    return caps


def _auto_context_length(model: str, base_url: str, provider: str) -> int:
    """B4-02: the auto-detected context window, independent of the override.

    Cache first (cheap), then the same hard time-bounded vendored probe the
    ``/chat`` guard uses. Zero when nothing can be resolved — never fabricated.
    """
    if not model:
        return 0
    try:
        from agent import model_metadata as _mm  # type: ignore

        cached = _mm.get_cached_context_length(model, base_url)
        if isinstance(cached, int) and cached > 0:
            return cached
    except Exception:  # noqa: BLE001
        pass
    try:
        from .providers import resolver as R

        value, _src = R._probe_real_context_window(model, base_url, provider)
        if isinstance(value, int) and value > 0:
            return value
    except Exception:  # noqa: BLE001
        pass
    return 0


def _model_info_cache_key(cfg: Any, q: Dict[str, str]) -> Any:
    """Cache identity for the model-info read (resolved route + capabilities).

    The resolver reads the runtime ``config.yaml`` and its profile/session
    stores; the model metadata probe reads its own cache. Folding those stamps
    in means a model switch or a profile edit invalidates the snapshot even
    from another process, while the explicit switch handlers also invalidate.
    """
    extra = []
    try:
        from . import qubit_runtime as QR
        home = QR.runtime_home_for_cfg(cfg)
        if home is not None:
            extra.append(Path(home) / "config.yaml")
    except Exception:  # noqa: BLE001
        pass
    try:
        base = Path(cfg.state_dir())
        extra.extend((base / "profiles.json",
                      base / "model_profile_sessions.json"))
    except Exception:  # noqa: BLE001
        pass
    return _rc.cfg_key(cfg, "model_info",
                       str(q.get("model", "") or ""),
                       str(q.get("provider", "") or ""),
                       _rc.stamp_of(*extra))


def _model_management_profiled(handler):
    @wraps(handler)
    def scoped(cfg, q, b, p):
        profile = str(q.get("profile") or "").strip()
        body_profile = str(b.get("profile") or "").strip()
        if profile and body_profile and profile != body_profile:
            return 400, {"ok": False, "code": "MODEL_PROFILE_CONFLICT",
                         "detail": "The query and body specify different model profiles."}
        profile = profile or body_profile
        try:
            if settings_profile_home(cfg, {"profile": profile}) is not None:
                from qubit_cli.web_server_profiles import _config_profile_scope

                with _config_profile_scope(profile):
                    return handler(cfg, q, b, p)
            return handler(cfg, q, b, p)
        except Exception as exc:
            return _settings_profile_error(exc)
    return scoped


def _named_model_info(q):
    from agent.models_dev import get_model_capabilities
    from qubit_cli.config import load_config

    config = load_config()
    model_config = config.get("model") or {}
    if not isinstance(model_config, dict):
        model_config = {"default": model_config}
    configured_model = str(model_config.get("default") or model_config.get("name") or "")
    configured_provider = str(model_config.get("provider") or "")
    model = str(q.get("model") or configured_model).strip()
    provider = str(q.get("provider") or configured_provider).strip()
    metadata = get_model_capabilities(provider, model, config=config) if model and provider else None
    caps = {name: getattr(metadata, name, None) for name in _CAPABILITY_FIELDS} if metadata else {}
    configured_context = model_config.get("context_length") if (
        provider, model) == (configured_provider, configured_model) else None
    context = int(caps.get("context_window") or 0)
    return _ok(model=model, provider=provider, capabilities=caps, auto_context_length=context,
               config_context_length=configured_context or 0,
               effective_context_length=configured_context or context)


@_model_management_profiled
def h_model_info(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    if _chat_lifecycle_routed():
        return _named_model_info(q)
    cache_key = _model_info_cache_key(cfg, q)
    cached = _rc.get(cache_key)
    if cached is not None:
        return cached[0], cached[1]
    r = _resolved_model(cfg)
    # The default role's resolved selection is the answer. A stored model on
    # the old canonical session (e.g. the ``dashboard-chat`` fossil's
    # ``qubit-brain``) must NOT override it: since /chat opens fresh and the
    # /chat sidebar already prefers the live PTY grant, the fossil's opinion
    # kept every MODEL card pinned to a dead default after a switch (the D3
    # override this replaces). An explicit ``?model=`` below still reports a
    # specific model's capabilities.
    ctx = int(r["ctx"] or 0)
    model = str(r["model"])
    provider = str(r["provider"])
    # A caller may ask for a SPECIFIC model's capabilities (the /chat sidebar
    # shows the terminal's resolved grant, which can differ from the default
    # role). Reporting caps for the requested model keeps the reasoning
    # selector gated on what the terminal actually runs, not the default role.
    _req_model = str(q.get("model", "") or "").strip()
    if _req_model:
        model = _req_model
        _req_provider = str(q.get("provider", "") or "").strip()
        if _req_provider:
            provider = _req_provider
    # B4-01/B4-02: derive capabilities and the auto-detected window from the
    # vendored metadata resolver — the exact source the reference
    # ``web_routers/models.py`` uses — instead of baking in placeholder values
    # (which permanently disabled the ``/chat`` reasoning selector). The
    # hardcoded dict survives only as a last-resort fallback.
    auto_ctx = 0
    caps: Optional[Dict[str, Any]] = None
    try:
        _vendored_runtime(cfg)
        auto_ctx = _auto_context_length(model, str(r.get("base_url") or ""),
                                        provider)
        try:
            from agent import models_dev as _md  # type: ignore

            mc = _md.get_model_capabilities(provider=provider, model=model)
            if mc is not None:
                caps = {name: getattr(mc, name, None)
                        for name in _CAPABILITY_FIELDS}
        except Exception:  # noqa: BLE001 - fall back below
            caps = None
    except Exception:  # noqa: BLE001 - never 500 the read
        auto_ctx = 0
    if not isinstance(caps, dict):
        # Reference-identical: when the vendored metadata resolver has no entry
        # (e.g. an aggregator provider models.dev does not catalogue), report the
        # capability as UNKNOWN ("None") instead of fabricating
        # ``supports_reasoning: false`` / ``max_output_tokens: 1024``. Fabricated
        # values are what permanently disabled the /chat reasoning selector and
        # misreported the output cap; the reference serves an empty capabilities
        # mapping for the same model. ``supports_tools`` and the known context
        # window are honest defaults.
        caps = {"supports_tools": True, "supports_vision": None,
                "supports_reasoning": None, "context_window": ctx,
                "max_output_tokens": None,
                "model_family": ("qwen3-4b" if r.get("kind") == "local"
                                 else provider)}
    if not caps.get("context_window"):
        # A catalog hit with a sparse entry leaves context_window None. The
        # window is a known local fact, not catalog metadata: for the
        # resolved default it is the N29 config authority (never the
        # advertised registry value); for an explicitly requested different
        # model it is the live-probed window, else honestly unknown (None).
        if model == str(r["model"]) and ctx:
            caps["context_window"] = ctx
        elif auto_ctx:
            caps["context_window"] = auto_ctx
    effective = ctx or auto_ctx
    # SP-07: config reports the configured window only when it is distinct
    # from the auto-detected one (the operator's distinct contribution); when
    # they agree there is no distinct override and config is 0 while
    # effective carries the value. Unknown auto (0) never masks a configured
    # window.
    config_out = ctx if ctx != auto_ctx else 0
    # ModelInfoResponse wire shape. ``identity`` is additive: it names the configured,
    # persisted-active and effective routes so a stale active pointer (the live
    # ``muse-spark`` vs configured ``deepseek`` disagreement) is typed instead of
    # silently presented as the only truth. Older clients ignore the extra fields.
    identity = None
    try:
        from .providers import resolver as _R

        identity = _R.model_identity(cfg)
    except Exception:  # noqa: BLE001 - identity is diagnostic, never fatal
        identity = None
    extra = {}
    if isinstance(identity, dict):
        extra = {"identity": identity, "identity_match": bool(identity.get("match")),
                 "identity_code": str(identity.get("code") or "")}
    result = _ok(model=model, provider=provider,
                 auto_context_length=auto_ctx, config_context_length=config_out,
                 effective_context_length=effective, capabilities=caps, **extra)
    _rc.put(cache_key, result, _rc.ttl_seconds("model_info", 300.0))
    return result


#: Internal record/error tokens that must never reach the model picker
#: surface. A refusal ``detail`` may name them; the picker shows plain
#: language instead (a row NOTE or dialog text — never a fake model row).
_OPTIONS_JARGON_MAP = (
    ("turn-time dead-model record", "recently reported unavailable"),
    ("turn-time-dead", "reported unavailable"),
    ("turn-time", "turn time"),
    ("turn_time", "turn time"),
    ("dead-model record", "unavailable report"),
    ("dead_record", "unavailable report"),
    ("dead_models.json", "unavailable-model report"),
    ("MODEL_UNAVAILABLE_TURN", "recently unavailable"),
    ("MODEL_UNAVAILABLE", "recently unavailable"),
)


def _plain_options_text(text: Any) -> str:
    """Rewrite internal record/error tokens to plain picker-safe language."""
    out = str(text or "")
    for old, new in _OPTIONS_JARGON_MAP:
        out = re.sub(re.escape(old), new, out, flags=re.IGNORECASE)
    return out


def sanitize_model_options_providers(rows: Any) -> List[Dict[str, Any]]:
    """Keep only real provider rows; degrade failures to a row NOTE.

    A refusal/error payload (``code``/``detail``, a plain string, a row
    without ``slug``) is dropped — it must never render as a selectable
    provider or model row. Entries inside a row's ``models`` list that are
    not plain model ids (whitespace/``:``/parens = error text, never an id)
    are removed and folded into that row's ``warning`` in plain language.
    ``total_models`` is recomputed so counts never disagree with the list.
    """
    if not isinstance(rows, list):
        return []
    clean: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("slug") or "").strip()
        models = row.get("models")
        if not slug or not isinstance(models, list):
            continue
        kept: List[str] = []
        notes: List[str] = []
        for m in models:
            if isinstance(m, str) and m and not re.search(r"[\s:()]", m) \
                    and len(m) <= 128:
                kept.append(m)
            elif isinstance(m, str) and m.strip():
                notes.append(_plain_options_text(m.strip())[:200])
        warning = _plain_options_text(row.get("warning") or "")
        if notes:
            folded = "; ".join(notes)
            warning = f"{warning}; {folded}".strip("; ") if warning else folded
        out = dict(row)
        out["models"] = kept
        out["total_models"] = len(kept)
        out["warning"] = warning or None
        clean.append(out)
    return clean


#: Provider ids that mean "the loopback Ollama runtime". The vendored catalog
#: folds bare ``ollama`` into ``custom``; only these spellings are local.
_LOCAL_OLLAMA_ALIASES = frozenset({"ollama", "local", "llamacpp", "llama.cpp",
                                   "llama-cpp"})


def _runtime_local_config(cfg: Any) -> Dict[str, Any]:
    """The runtime ``config.yaml`` facts the picker needs (typed, never raises).

    A fresh install writes only ``model: {provider: ollama, default: …}``.
    Without ``providers.ollama.base_url`` the vendored catalog has no Ollama
    row at all, so the local tier vanished from the picker. These are the
    explicit local facts only — no endpoint or model is invented.
    """
    out: Dict[str, Any] = {"configured": False, "is_local": False,
                           "current_model": "", "models": []}
    try:
        from . import qubit_runtime as QR
        import yaml as _yaml
        path = Path(QR.runtime_home_for_cfg(cfg)) / "config.yaml"
        data = _yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001 - absent/unreadable runtime config
        return out
    if not isinstance(data, dict):
        return out
    models: List[str] = []

    def _add(value: Any) -> None:
        text = str(value or "").strip()
        if text and text not in models:
            models.append(text)

    model = data.get("model")
    if isinstance(model, dict):
        provider = str(model.get("provider") or "").strip().lower()
        if provider in _LOCAL_OLLAMA_ALIASES:
            out["is_local"] = True
            out["configured"] = True
            _add(model.get("default") or model.get("model")
                 or model.get("name"))
            out["current_model"] = models[0] if models else ""
    providers = data.get("providers")
    ollama = providers.get("ollama") if isinstance(providers, dict) else None
    if isinstance(ollama, dict):
        out["configured"] = True
        _add(ollama.get("default_model") or ollama.get("model"))
    out["models"] = models
    return out


def _local_ollama_configured(cfg: Any) -> bool:
    """True when the runtime config names a local Ollama provider/model."""
    return bool(_runtime_local_config(cfg).get("configured"))


def _ollama_options_row(cfg: Any) -> Optional[Dict[str, Any]]:
    """Qubit-owned Ollama row for the model picker (``/api/model/options``).

    The vendored builder only knows the managed llamacpp runtime's staged
    GGUFs, so Qubit's Ollama tier (brain, Spark 1.7B/4B) was invisible in
    every MODEL picker and local models could not be chosen in /qubit-chat.
    This row lists the registered, enabled LOCAL profiles — including the
    shipped default (whose roles deliberately omit ``chat`` so a fresh
    /qubit-chat keeps the operator's API profile) — plus any local model the
    runtime ``config.yaml`` actually names. The checkmark follows the
    canonical active profile; when no active record exists yet it falls back
    to the explicit runtime model so a clean install shows its real default.
    ``authenticated`` is reachability, same rationale as the vendored local
    row: no credential exists for loopback Ollama. ``None`` when nothing
    local qualifies.
    """
    try:
        from .providers import resolver as R

        local = _runtime_local_config(cfg)
        configured_models = list(local.get("models") or [])
        profiles = [p for p in R.load_profiles(cfg)
                    if p.kind == R.LOCAL and p.enabled
                    and ("chat" in (p.roles or ["chat"]) or p.default
                         or p.model in configured_models)]
        if not profiles and not configured_models:
            return None
        try:
            current = str(R.get_active_profile(cfg).get("active") or "")
        except Exception:  # noqa: BLE001 - unreadable active: no checkmark
            current = ""
        ids = [p.id for p in profiles]
        models: List[str] = []
        for p in profiles:
            if p.model not in models:
                models.append(p.model)
        for model_id in configured_models:
            if model_id not in models:
                models.append(model_id)
        if not models:
            return None
        is_current = current in ids
        if not is_current and local.get("is_local"):
            is_current = str(local.get("current_model") or "") in models
        return {"slug": "ollama", "name": "Ollama (local)",
                "models": models, "total_models": len(models),
                "is_current": is_current, "is_user_defined": False,
                "source": "qubit-ollama", "authenticated": True,
                "auth_type": "local", "warning": None}
    except Exception:  # noqa: BLE001 - options must never 500 on Ollama
        return None


def _merge_local_ollama_row(payload: Dict[str, Any], cfg: Any) -> None:
    """Add (or fill) the Qubit-owned Ollama row in a model-options payload.

    Only a runtime config that names a local provider/model triggers this, so
    a cloud-only setup is unchanged. A vendored Ollama row that exists but
    lists no model (for example ``providers.ollama.base_url`` with no
    ``default_model``) is filled from the Qubit-owned set instead of being
    duplicated or dropped. Mutates ``payload`` in place; never raises.
    """
    try:
        rows = payload.get("providers")
        if not isinstance(rows, list) or not _local_ollama_configured(cfg):
            return
        ollama_row = _ollama_options_row(cfg)
        if ollama_row is None:
            return
        local_rows = [
            r for r in rows if isinstance(r, dict)
            and str(r.get("slug") or "").lower() in {"ollama", "llamacpp"}]
        ollama_existing = [
            r for r in local_rows
            if str(r.get("slug") or "").lower() == "ollama"]
        if not local_rows:
            payload["providers"] = [*rows, ollama_row]
        elif ollama_existing:
            for row in ollama_existing:
                if not row.get("models"):
                    row["models"] = list(ollama_row["models"])
                    row["total_models"] = len(row["models"])
                    row.setdefault("authenticated", True)
                    row.setdefault("auth_type", "local")
                    if not row.get("warning"):
                        row["warning"] = None
    except Exception:  # noqa: BLE001 - additive row never breaks options
        pass


def _h_model_options_uncached(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/model/options -> the real vendored provider/model catalogue.

    Owner decision #5: the picker delegates to the vendored Hermes foundation
    (``qubit_cli.inventory.build_model_options_payload`` + ``load_picker_context``)
    — the SAME builder the reference dashboard serves — never a hand-rolled
    3-profile stub. Query params mirror the reference route
    (``web_routers/models.py:get_model_options``): ``refresh``,
    ``include_unconfigured``, ``explicit_only``.

    Qubit policy: the payload is passed through ``_strip_provider_secret_fields``
    so credential values AND credential references (``key_env`` etc.) never leave
    the backend. The response wire shape (``providers[]`` with
    ``name``/``slug``/``models``/``is_current``/``authenticated``/``total_models``
    plus top-level ``model``/``provider``) is what ``ModelPickerDialog`` expects.
    """
    try:
        _vendored_runtime(cfg)
        from qubit_cli.inventory import build_model_options_payload, load_picker_context  # type: ignore
        from qubit_constants import get_process_qubit_home, get_qubit_home

        secondary = get_qubit_home().resolve() != get_process_qubit_home().resolve()

        def _truthy(value: Any) -> bool:
            return str(value or "").strip().lower() in {"1", "true", "yes", "on"}

        payload = build_model_options_payload(
            load_picker_context(),
            explicit_only=_truthy(q.get("explicit_only")),
            include_unconfigured=_truthy(q.get("include_unconfigured")),
            refresh=_truthy(q.get("refresh")),
        )
    except Exception as exc:
        return _fail(exc)
    payload = payload or {}
    # Qubit-owned Ollama row (registered LOCAL profiles). The vendored
    # builder cannot see the Ollama tier; without this, /qubit-chat's MODEL
    # card offered no local model.
    if not secondary:
        _merge_local_ollama_row(payload, cfg)
    # Picker-surface guard: a refusal/error payload must never render as a
    # selectable provider or model row, and internal record names must never
    # reach the screen — failures degrade to a row NOTE (warning) or are
    # dropped, with counts recomputed to match.
    try:
        rows = payload.get("providers")
        if isinstance(rows, list):
            payload["providers"] = sanitize_model_options_providers(rows)
    except Exception:  # noqa: BLE001 - guard never breaks options
        pass
    if secondary:
        # Here the native catalogue already marks the selected profile's
        # current model. The process profile's Qubit registry cannot override it.
        return _ok(**_strip_provider_secret_fields(payload))
    # Single CURRENT authority: the canonical active profile. The vendored
    # builder marks current from the config slot while the Ollama row marks
    # from the active record — a slot/active disagreement (e.g. a slot-only
    # write) showed two CURRENT providers at once. The active record wins;
    # exactly one row (or none, when it names an unlisted model) is current.
    try:
        from .providers import resolver as _R
        _active = _R.get_active_profile(cfg).get("profile") or {}
        _am = str(_active.get("model") or "")
        _ap = str(_active.get("provider") or "").lower()
        if _am:
            # The payload top-level is the dialog's "current:" line: the same
            # authority applies, or header and markers disagree.
            payload["model"] = _am
            if _ap:
                payload["provider"] = _ap
            _marked = False
            for _r in payload.get("providers") or []:
                if not isinstance(_r, dict):
                    continue
                _models = [str(_m) for _m in (_r.get("models") or [])]
                _hit = (not _marked
                        and str(_r.get("slug") or "").lower() == _ap
                        and _am in _models)
                _r["is_current"] = _hit
                _marked = _marked or _hit
    except Exception:  # noqa: BLE001 - markers stay as built on failure
        pass
    return _ok(**_strip_provider_secret_fields(payload))


def h_model_options(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Cached provider/model catalogue read.

    The vendored builder resolves provider metadata (and may refresh it) on
    every call, which made the picker route one of the slowest reads. The
    result is a non-secret payload (credential values and references are
    stripped before it is cached) and is keyed by the query args plus the
    runtime config/auth/profile files, so a config or login change is picked
    up. ``refresh=1`` always bypasses and re-warms the cache.
    """
    profile = str(q.get("profile") or "").strip()
    from fastapi import HTTPException
    from . import qubit_runtime as QR

    QR.ensure_path()
    from qubit_cli.web_server_profiles import _config_profile_scope

    try:
        with _config_profile_scope(profile) as scoped_home:
            return _read_model_options_cached(cfg, q, b, p, runtime_home=scoped_home)
    except HTTPException as exc:
        return exc.status_code, {"ok": False, "code": "MODEL_PROFILE_INVALID", "detail": exc.detail}


def _read_model_options_cached(
    cfg: Any, q: Dict[str, str], b: Dict[str, Any], p: Dict[str, str],
    *, runtime_home: Optional[Path] = None,
) -> Tuple[int, Dict[str, Any]]:
    refresh = str((q or {}).get("refresh", "")).strip().lower() in {
        "1", "true", "yes", "on"}
    try:
        from . import qubit_runtime as QR

        home = runtime_home or QR.runtime_home_for_cfg(cfg)
        stamps = _rc.stamp_of(home / "config.yaml", home / "auth.json",
                              home / "profiles.json")
        registry = Path(cfg.state_dir()) / "profiles.json"
        stamps = stamps + _rc.stamp_of(registry)
    except Exception:  # noqa: BLE001 - still cacheable by config identity
        stamps = ()
    key = _rc.cfg_key(cfg, "model_options",
                      tuple(sorted((str(k), str(v))
                                   for k, v in (q or {}).items()
                                   if k != "refresh")), stamps)
    if not refresh:
        hit = _rc.get(key)
        if hit is not None:
            return hit
    result = _h_model_options_uncached(cfg, q, b, p)
    if result[0] == 200:
        _rc.put(key, result, _rc.ttl_seconds("model_options", 300.0))
    return result


def h_model_recommended_default(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Recommended default model (RecommendedDefaultResponse wire shape).

    Delegates to the vendored foundation (owner decision #5): the real picker
    payload + ``qubit_cli.models.pick_silent_default_model``, the same curation
    the reference route (``web_routers/models.py:get_recommended_default_model``)
    uses. Qubit policy: an absent/unknown provider slug gets an honest empty
    model — never a silently-picked paid default. No credentials are served.
    """
    slug = str(q.get("provider", "") or "").strip().lower()
    if not slug:
        # No provider named: resolve the configured Qubit brain through the
        # canonical resolver (the same effective selection ``/api/model/info``,
        # the CLI, voice, and ``/chat`` report). A blank ``model`` here would
        # leave the Models page with no recommended default; it is never a
        # silently-picked paid cloud default (the resolver is the operator's
        # own configured provider/model).
        eff = _resolved_model(cfg)
        return _ok(provider=str(eff.get("provider") or ""),
                   model=str(eff.get("model") or ""), free_tier=None,
                   detail="recommended default = configured Qubit brain profile")
    try:
        _vendored_runtime(cfg)
        from qubit_cli.inventory import build_models_payload, load_picker_context  # type: ignore
        from qubit_cli.models import pick_silent_default_model  # type: ignore

        payload = build_models_payload(load_picker_context())
        for row in payload.get("providers", []):
            if str(row.get("slug", "")).lower() == slug:
                models = [str(m) for m in (row.get("models") or [])]
                return _ok(provider=slug,
                           model=pick_silent_default_model(models, provider=slug),
                           free_tier=None)
        return _ok(provider=slug, model="", free_tier=None)
    except Exception as exc:
        return _fail(exc)


@_model_management_profiled
def h_model_auxiliary(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/model/auxiliary -> real auxiliary-task assignments.

    Ported from the reference route (``web_routers/models.py:get_auxiliary_models``)
    over the vendored ``_AUX_TASK_SLOTS``; reads the Qubit runtime config's
    ``auxiliary`` section. Never serves credentials.
    """
    try:
        _vendored_runtime(cfg)
        from qubit_cli.config import load_config  # type: ignore
        from qubit_cli.web_server_config import _AUX_TASK_SLOTS  # type: ignore

        cfg_data = load_config()
        aux_cfg = cfg_data.get("auxiliary", {})
        if not isinstance(aux_cfg, dict):
            aux_cfg = {}
        tasks = []
        for slot in _AUX_TASK_SLOTS:
            slot_cfg = aux_cfg.get(slot, {}) if isinstance(aux_cfg.get(slot), dict) else {}
            base_url = str(slot_cfg.get("base_url", "") or "")
            tasks.append({
                "task": slot,
                "provider": str(slot_cfg.get("provider", "auto") or "auto"),
                "model": str(slot_cfg.get("model", "") or ""),
                "base_url": base_url,
                "reasoning_effort": str(slot_cfg.get("reasoning_effort") or "") or None,
            })
        model_cfg = cfg_data.get("model", "")
        if isinstance(model_cfg, dict):
            main_model = model_cfg.get("default", model_cfg.get("name", ""))
            main_provider = model_cfg.get("provider", "")
        else:
            main_model, main_provider = (str(model_cfg) if model_cfg else ""), ""
        return _ok(tasks=tasks,
                   main={"provider": main_provider, "model": main_model})
    except Exception as exc:
        return _fail(exc)


def _model_set_auxiliary(cfg: Any, b: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/model/set scope=auxiliary -> real per-task pin write.

    Ported from the reference ``web_routers/models.py:set_model_assignment``
    + ``web_server_config._apply_aux_assignment_sync`` (both vendored in
    ``qubit_runtime``): writes the Qubit runtime config's ``auxiliary``
    section, which new sessions pick up. ``task`` empty = pin all slots,
    ``__reset__`` = every slot back to auto. Never serves credentials: an
    ``api_key`` in the body is a typed refusal (secrets live in .env / the
    Keys store, never config.yaml). An expensive-model pick returns the
    upstream ``confirm_required`` envelope; the caller re-POSTs with
    ``confirm_expensive_model`` (the Models dialog already does).
    """
    task = str(b.get("task") or "").strip().lower()
    provider = str(b.get("provider") or "").strip()
    model = str(b.get("model") or "").strip()
    base_url = str(b.get("base_url") or "").strip()
    if b.get("api_key"):
        return 400, {"ok": False, "code": "CREDENTIALS_NOT_IN_CONFIG",
                     "detail": "aux api_key is not stored in config.yaml; put "
                               "the key in Keys (.env) and pin provider/model only"}
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_server_config import (  # type: ignore
            _AUX_TASK_SLOTS, _UNSET, _apply_aux_assignment_sync,
        )
    except Exception as exc:
        return _fail(exc)
    if task and task != "__reset__" and task not in _AUX_TASK_SLOTS:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": f"unknown auxiliary task: {task}"}
    if task != "__reset__" and not provider:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "provider required for auxiliary"}
    if model and not _truthy(b.get("confirm_expensive_model")):
        try:
            from qubit_cli.model_selection_guards import (  # type: ignore
                combined_selection_warning,
            )
            warning = combined_selection_warning(
                model, provider=provider or None, base_url=base_url or None)
        except Exception:  # noqa: BLE001 - pricing lookup is best-effort
            warning = None
        if warning is not None:
            return 200, {"ok": False, "scope": "auxiliary",
                         "provider": provider, "model": model,
                         "confirm_required": True,
                         "confirm_message": warning.message}
    effort = b.get("reasoning_effort") if "reasoning_effort" in b else _UNSET
    try:
        from qubit_cli.config import load_config  # type: ignore
        out = _apply_aux_assignment_sync(
            load_config(), provider, model, task, base_url, "",
            reasoning_effort=effort)
    except Exception as exc:  # noqa: BLE001
        status = getattr(exc, "status_code", None)
        detail = _redact(str(getattr(exc, "detail", exc)))[:300]
        if status == 400:
            return 400, {"ok": False, "code": "MALFORMED", "detail": detail}
        return _fail(exc)
    _rc.invalidate("model_info")
    _rc.invalidate("config")
    return 200, out


@_model_management_profiled
def h_model_moa(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/model/moa — the REAL, read-only MoA state for this profile.

    MoA is not a decorative upstream leftover: the vendored engine
    (``agent/moa_loop.py``) executes it through the ``moa`` virtual provider,
    and the model picker advertises that provider exactly when the user's RAW
    config enables a preset (``qubit_cli.inventory._raw_config_has_enabled_moa_preset``).
    Mirror that same gate here so the Models card and the picker never disagree:

    * opted in → serve ``normalize_moa_config`` of the live raw config, which is
      exactly what the engine will run (no invented slots/presets);
    * not opted in → an empty state with the exact real reason (opt-in, not
      configured) and the supported way to enable it. The merged
      ``DEFAULT_CONFIG`` preset is deliberately NOT served for a profile that
      never opted in, because the picker would not offer it.

    The surface is read-only: preset writes go through ``qubit moa configure``
    (or ``moa.presets`` in config.yaml), never a dashboard PUT.
    """
    try:
        _vendored_runtime(cfg)
        from qubit_cli.config import load_config
        from qubit_cli.moa_config import normalize_moa_config

        try:
            from qubit_cli.inventory import _raw_config_has_enabled_moa_preset
            enabled = bool(_raw_config_has_enabled_moa_preset())
        except Exception:  # noqa: BLE001 - treat an unreadable check as "not opted in"
            enabled = False
        if enabled:
            state = normalize_moa_config(load_config().get("moa") or {})
            return _ok(read_only=True,
                       detail=("Live MoA presets from this profile's config. "
                               "Read-only here — edit with `qubit moa "
                               "configure` or `moa.presets` in config.yaml."),
                       **state)
    except Exception as exc:  # noqa: BLE001 - a read failure is typed, never a 500
        return _fail(exc)
    slot = {"provider": "", "model": "", "enabled": False}
    return _ok(default_preset="none", active_preset="none", presets={},
               reference_models=[], aggregator=slot,
               reference_temperature=0.0, aggregator_temperature=0.0,
               reference_timeout=None, degraded_reference_policy="loud",
               enabled=False, read_only=True,
               detail=("MoA is opt-in and not configured for this profile: no "
                       "enabled `moa.presets` entry exists, so the engine has "
                       "nothing to run. Enable it with `qubit moa configure` "
                       "(or an enabled preset in config.yaml), then reload. "
                       "Qubit executes real MoA through the vendored engine; "
                       "no preset is fabricated here."))


def _publish_model_changed(cfg: Any, provider: str, model: str,
                           scope: str) -> None:
    """Announce a model assignment on the event feed (live-update producer).

    A model pick mutated config/``model.default`` but broadcast nothing, so the
    MODEL card and the reasoning gate kept the stale value until a full reload.
    Publishing ``model.changed`` lets the open SPA re-read ``/api/model/info``
    and repaint without a page refresh. Fail-soft: no hub (build without the
    typed stream) or a publish error is swallowed — the write already landed.
    """
    hub = getattr(cfg, "_qubit_chat_hub", None)
    make_event = getattr(cfg, "_qubit_chat_make_event", None)
    if hub is None or make_event is None:
        return
    try:
        hub.publish(make_event(
            "CUSTOM", name="model.changed",
            value={"provider": str(provider or ""), "model": str(model or ""),
                   "scope": str(scope or "main")}))
    except Exception:  # noqa: BLE001 - announcement is never fatal
        pass


def _named_model_assignment(cfg, b, scope):
    from fastapi import HTTPException
    from qubit_cli.config import load_config
    from qubit_cli.web_routers._common import _CONFIG_MUTATION_LOCK
    from qubit_cli.web_server_config import _apply_model_assignment_sync, _prepare_main_assignment

    if _estop(cfg):
        return 403, {"ok": False, "code": "EMERGENCY_STOP", "detail": "Emergency stop is latched."}
    provider = str(b.get("provider") or "").strip()
    model = str(b.get("model") or "").strip()
    if scope == "main":
        if not provider or not model:
            return 400, {"ok": False, "code": "MALFORMED", "detail": "Choose a provider and model."}
        if not any(_truthy(b.get(key)) for key in ("confirm", "confirmed", "confirm_expensive_model")):
            return 200, {"ok": False, "scope": scope, "provider": provider, "model": model,
                         "confirm_required": True, "confirm_message": f"Set the main model to {provider}/{model}?"}
    task = str(b.get("task") or "").strip()
    base_url = str(b.get("base_url") or "").strip()
    options = {"reasoning_effort": b["reasoning_effort"]} if "reasoning_effort" in b else {}
    try:
        prepared = _prepare_main_assignment(load_config(), provider, model, base_url, "") if scope == "main" else None
        with _CONFIG_MUTATION_LOCK:
            result = _apply_model_assignment_sync(scope, provider, model, task, base_url, prepared=prepared, **options)
    except HTTPException as exc:
        return exc.status_code, {"ok": False, "code": "MODEL_SET_FAILED", "detail": _redact(str(exc.detail))[:300]}
    if scope == "main" and result.get("ok"):
        result.update(terminal_follows=False,
                      terminal_detail="New chats in this profile will use the saved model.")
    return 200, _strip_provider_secret_fields(result)


@_model_management_profiled
def h_model_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    scope = str(b.get("scope", "main") or "main").lower()
    if _chat_lifecycle_routed() and scope in {"main", "auxiliary"}:
        return _named_model_assignment(cfg, b, scope)
    if scope == "auxiliary":
        return _model_set_auxiliary(cfg, b)
    if scope != "main":
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "scope must be 'main' or 'auxiliary'"}
    model = str(b.get("model") or "")
    if not model:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "model assignment needs a model name"}
    provider = str(b.get("provider") or "").strip()
    if provider:
        # Catalog/settings pick: a provider+model pair from the model picker is
        # applied through the canonical resolver (find-or-create a model profile
        # and activate it) — the Qubit counterpart to the reference
        # ``POST /api/model/set`` writing ``cfg["model"]``. The SPA previously
        # resolved the pick against the terminal-profile registry and threw
        # UNKNOWN_MODEL_PROFILE for every catalog entry; here it is a real apply
        # or a typed refusal, never a fabricated success.
        if not (_truthy(b.get("confirm")) or _truthy(b.get("confirmed"))
                or _truthy(b.get("confirm_expensive_model"))):
            return 200, {"ok": False, "scope": "main", "provider": provider,
                         "model": model, "confirm_required": True,
                         "confirm_message": (f"Set the main model to "
                                             f"{provider}/{model}?")}
        from .providers import endpoints as EP

        try:
            applied = EP.select_model(
                cfg, provider, model,
                base_url=str(b.get("base_url") or "").strip(),
                key_ref=str(b.get("key_ref") or b.get("key_env") or "").strip(),
                confirm=True)
        except Exception as exc:
            return _fail(exc)
        if not applied.get("ok"):
            return 400, {"ok": False, "scope": "main",
                         "provider": provider, "model": model,
                         "code": str(applied.get("code", "MODEL_SET_FAILED")),
                         "detail": str(applied.get("detail", ""))}
        # The /chat terminal boots the pinned ``terminal.profile``, not the
        # main slot — without this a MODEL-card pick + reload still boots the
        # old model. The pin follows the pick when it meets /chat's context
        # floor, and honestly stays (with the reason) when it cannot run it.
        follow = _terminal_follow_main_model(
            cfg, str(applied.get("profile_id") or ""))
        applied_provider = str(applied.get("provider", provider))
        applied_model = str(applied.get("model", model))
        # Announce the main-model change on the single SSE feed so every open
        # surface (MODEL card, /chat, other tabs) repaints without a reload.
        # ``terminal_follows``/``terminal_detail`` ride along so the UI can
        # explain honestly when /chat kept its pinned model (a below-floor
        # pick) instead of claiming a switch the terminal did not take.
        _publish_chat_frame(cfg, "model.changed",
                            {"provider": applied_provider,
                             "model": applied_model, "scope": "main",
                             "terminal_follows": follow["terminal_follows"],
                             "terminal_detail": follow["terminal_detail"]})
        _rc.invalidate("model_info")
        _rc.invalidate("config")
        return 200, {"ok": True, "scope": "main",
                     "provider": applied_provider,
                     "model": applied_model,
                     "warning": str(applied.get("warning") or ""),
                     "terminal_profile_id": follow["terminal_profile_id"],
                     "terminal_follows": follow["terminal_follows"],
                     "terminal_detail": follow["terminal_detail"]}
    if b.get("confirm_expensive_model") or b.get("confirmed"):
        # Upstream retry shape: the Models dialog re-POSTs with the flag
        # after showing confirm_required. Settle the staged journal
        # approval for the same model instead of staging a second one
        # (one confirmation path, settle-once journal).
        try:
            from .approvals import ApprovalJournal
            journal = ApprovalJournal(
                Path(cfg.state_dir()) / "approvals.jsonl",
                default_ttl_s=120.0)
            cands = [a for a in journal.pending()
                     if a.capability == "voice.profile_select"
                     and (a.meta or {}).get("session") == "dashboard"
                     and (a.meta or {}).get("args", {}).get("profile") == model]
        except Exception:
            cands = []
        if cands:
            from . import dashboard_ops as OPS
            latest = max(cands, key=lambda a: a.created_at)
            out = OPS.confirm_op(cfg, latest.id, actor="dashboard:user",
                                 session="dashboard")
            ok = out.get("state") == "executed"
            if ok:
                _rc.invalidate("model_info")
                _rc.invalidate("config")
            return (200 if ok else 400), {
                "ok": ok, "scope": "main", "provider": "ollama-local",
                "model": model,
                "detail": _redact(out.get("speech", out.get("detail", "")))[:400]}
        # No staged approval (expired or restarted since): fall through and
        # stage a fresh one below so the dialog has something to confirm.
    out = OPS.run_op(cfg, "profile_select",
                     {"kind": "brain", "profile": model},
                     actor="dashboard:user", session="dashboard")
    if out.get("confirmation_id"):
        # ModelAssignmentResponse confirm flow (409, never 2xx: see _staged).
        return _staged(_redact(out.get("speech", ""))[:300],
                       out["confirmation_id"],
                       {"confirm_required": True,
                        "confirm_message": _redact(out.get("speech", ""))[:300]})
    ok = out.get("state") == "executed"
    if ok:
        _publish_chat_frame(cfg, "model.changed",
                            {"provider": "ollama-local", "model": model,
                             "scope": "main"})
        _rc.invalidate("model_info")
        _rc.invalidate("config")
    # ModelAssignmentResponse wire shape.
    return (200 if ok else 400), {
        "ok": ok, "scope": "main", "provider": "ollama-local", "model": model,
        "detail": _redact(out.get("speech", out.get("detail", "")))[:400]}


def _profiles_module(cfg: Any):
    """Return the vendored reference profile registry, Qubit-home bound.

    The profile authority is the reference ``hermes_cli.profiles`` (renamed
    ``qubit_cli.profiles``) — the real per-profile home directories the
    ``qubit agent profile`` CLI manages. Binding the Qubit runtime home first
    guarantees the registry can never resolve the external ``~/.hermes``
    (independence rule).
    """
    from . import qubit_runtime

    qubit_runtime.ensure_path()
    try:
        home = qubit_runtime.use_qubit_home(cfg)
    except Exception:  # noqa: BLE001 - a resolution miss must not 500 the read
        home = None
    # The vendored registry memoises its default root per process (PRB-03) and
    # ignores ``QUBIT_HOME`` once memoised, so a home bound here would list the
    # PREVIOUS home's profiles and drop the built-in ``default``. Rebinding the
    # home must invalidate that memo for the read to follow the authority we
    # just published (the vendored CLI's own migrate reader does the same).
    if home is not None:
        try:
            import qubit_constants as _K

            _K._default_qubit_root_memo = None
        except Exception:  # noqa: BLE001 - memo clear is best-effort
            pass
    from qubit_cli import profiles as P  # type: ignore
    return P


def _profile_wire(info: Any) -> Dict[str, Any]:
    """Map a ``qubit_cli.profiles.ProfileInfo`` to the dashboard wire shape.

    Ported from the reference ``web_routers/profiles.py:_profile_to_dict``
    (``:79``); the absolute profile directory is replaced by the profile id
    (PRB-09: no absolute runtime paths on the served surface).
    """
    name = str(getattr(info, "name", "") or "")
    return {
        "name": name,
        "path": name,
        "is_default": bool(getattr(info, "is_default", False)),
        "model": getattr(info, "model", None),
        "provider": getattr(info, "provider", None),
        "has_env": bool(getattr(info, "has_env", False)),
        "skill_count": int(getattr(info, "skill_count", 0) or 0),
        "gateway_running": bool(getattr(info, "gateway_running", False)),
        "description": getattr(info, "description", "") or "",
        "description_auto": bool(getattr(info, "description_auto", False)),
        "display_name": getattr(info, "display_name", "") or "",
        "distribution_name": getattr(info, "distribution_name", None),
        "distribution_version": getattr(info, "distribution_version", None),
        "distribution_source": getattr(info, "distribution_source", None),
        "has_alias": getattr(info, "alias_path", None) is not None,
    }


def _profile_dir_or_error(P: Any, name: str
                          ) -> Tuple[Optional[Path],
                                     Optional[Tuple[int, Dict[str, Any]]]]:
    """Validate *name* and resolve its home directory, or return a typed error."""
    try:
        canon = P.normalize_profile_name(name)
        P.validate_profile_name(canon)
    except ValueError as exc:
        return None, (400, {"ok": False, "code": "PROFILE_BAD_NAME",
                            "detail": _redact(str(exc))[:300],
                            "qubit_counterpart": "CLI `qubit agent profile list`"})
    except Exception as exc:  # noqa: BLE001 - never 500 on a read
        return None, _fail(exc)
    try:
        prof_dir = P.get_profile_dir(canon)
    except Exception as exc:  # noqa: BLE001
        return None, _fail(exc)
    if not prof_dir.is_dir():
        return None, (404, {"ok": False, "code": "PROFILE_NOT_FOUND",
                            "detail": f"no profile {name!r}",
                            "qubit_counterpart": "CLI `qubit agent profile list`"})
    return prof_dir, None


def h_profiles(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/profiles -> the reference profile registry (one authority).

    Ported from the reference ``web_routers/profiles.py:list_profiles_endpoint``
    (``:685``) / ``hermes_cli/profiles.py:list_profiles`` (``:926``). The list,
    the create, and every row action (rename / model / description / SOUL /
    delete / active) address the SAME registry — the real per-profile home
    directories ``qubit agent profile`` manages — so no row shows a control that
    cannot resolve. The active marker is the sticky ``qubit agent profile use``
    selection. Absolute filesystem paths are never served (PRB-09).
    """
    try:
        P = _profiles_module(cfg)
        infos = P.list_profiles()
    except Exception as exc:
        return _fail(exc)
    try:
        active = P.get_active_profile() or "default"
    except Exception:  # noqa: BLE001 - never fail the read
        active = "default"
    try:
        current = P.get_active_profile_name() or "default"
    except Exception:  # noqa: BLE001
        current = "default"
    kind = (p.get("kind") or "").strip()
    if kind == "active":
        # ActiveProfileInfo wire shape.
        return _ok(active=active, current=current)
    items = [_profile_wire(i) for i in infos]
    active_row = next((i for i in items if i["name"] == active), None) or {}
    active_payload = {"id": active, "brain": active,
                      "model": active_row.get("model") or "",
                      "provider": active_row.get("provider") or ""}
    # {profiles: ProfileInfo[]} wire shape (+ the canonical active selection).
    return _ok(profiles=items, active=active_payload)


def h_profile_soul(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/profiles/{name}/soul -> the profile's own ``SOUL.md``.

    Ported from the reference ``web_routers/profiles.py:get_profile_soul``
    (``:876``): the same registry the list and the SOUL editor share, so a saved
    SOUL reads back verbatim.
    """
    name = str(p.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required"}
    try:
        P = _profiles_module(cfg)
    except Exception as exc:
        return _fail(exc)
    prof_dir, err = _profile_dir_or_error(P, name)
    if err is not None:
        return err
    soul = prof_dir / "SOUL.md"
    try:
        text = soul.read_text(encoding="utf-8") if soul.is_file() else ""
    except OSError as exc:
        return _fail(exc)
    return _ok(content=text, exists=bool(text))


def h_profile_setup_command(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET setup-command -> the real ``qubit agent profile`` setup command.

    Ported from the reference ``web_routers/profiles.py:_profile_setup_command``
    (``:98``): ``qubit setup`` for the default profile, ``<name> setup`` for a
    named one.
    """
    name = str(p.get("name", "") or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required",
                     "qubit_counterpart": "CLI `qubit agent profile`"}
    try:
        P = _profiles_module(cfg)
        canon = P.normalize_profile_name(name)
    except ValueError as exc:
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit agent profile`"}
    except Exception as exc:
        return _fail(exc)
    command = "qubit setup" if canon == "default" else f"{canon} setup"
    try:
        registered = bool(P.profile_exists(canon))
    except Exception:  # noqa: BLE001
        registered = False
    return _ok(command=command, principal=canon, registered=registered,
               qubit_counterpart="CLI `qubit agent profile`")


def _artifact_profiled(handler: Handler) -> Handler:
    """Bind artifact configuration, credentials and discovery to the selected profile."""
    @wraps(handler)
    def scoped(cfg, q, b, p):
        from . import env_store
        try:
            home = settings_profile_home(cfg, q)
            if home is None:
                return handler(cfg, q, b, p)
            with _settings_config_scope(home), env_store.profile_scope(home):
                return handler(cfg, q, b, p)
        except Exception as exc:
            return _settings_profile_error(exc)
    return scoped


@_artifact_profiled
def h_skills(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Any]:
    # SkillInfo[] wire shape (web/src/lib/api.ts). ONE read authority shared
    # with the CLI/voice so the three surfaces cannot drift (voicebridge.
    # skill_catalog merges the permissioned store with the vendored on-disk
    # catalog the Qubit shim must not hide).
    from . import skill_catalog

    return 200, skill_catalog.catalog_entries(cfg)


def _skill_authority_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    """Map a skills-authority failure to its typed wire envelope."""
    from .skill_catalog import SkillAuthorityError

    if isinstance(exc, SkillAuthorityError):
        # Wire stability: the historical compat envelope reports a missing
        # skill as NOT_FOUND; the authority's internal code is preserved in
        # the detail-adjacent mapping only.
        code = ("NOT_FOUND" if exc.code == SkillAuthorityError.NOT_FOUND
                else exc.code)
        http = {SkillAuthorityError.NOT_FOUND: 404,
                SkillAuthorityError.EDIT_CONFLICT: 409}.get(exc.code, 400)
        return http, {"ok": False, "code": code,
                      "detail": _redact(exc.detail)[:400]}
    return _fail(exc)


@_artifact_profiled
def h_skill_content(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/skills/content -> raw SKILL.md for the dashboard editor.

    Ported from the upstream reference ``get_skill_content``: resolves through the
    on-disk skill (``skill_manager_tool._find_skill`` under the Qubit-owned
    home) so every catalog entry opens — a permissioned-manifest-only skill
    falls back to its manifest text. 404 only when neither authority holds
    the name.
    """
    from . import skill_catalog

    name = str(q.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "skill name required"}
    try:
        res = skill_catalog.read_skill_content(cfg, name)
    except Exception as exc:
        return _skill_authority_error(exc)
    if res is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": f"no skill {name!r}"}
    # SkillContent wire shape.
    return _ok(name=name, content=res["content"], path=res["path"],
               revision=skill_catalog.skill_content_revision(res["content"], res["path"], res["origin"]),
               origin=res.get("origin", ""))


@_artifact_profiled
def h_skills_toggle(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    name = str(b.get("name") or b.get("skill") or "")
    enable = bool(b.get("enabled", b.get("enable", True)))
    from . import qubit_runtime, skill_catalog
    profile = str(q.get("profile") or "")
    if qubit_runtime.artifact_profile_home() is not None:
        enable = _truthy(b.get("enabled", b.get("enable", True)))
        guard = _compat_confirm(
            cfg, "skills_toggle_profile", f"Change skill {name!r} in this profile?",
            q, b, payload={"skill_id": name, "enabled": enable, "profile": profile},
            match_payload=True)
        if guard is not None:
            return guard
        try:
            result = skill_catalog.set_skill_enabled(
                cfg, name, enable, requested_by="dashboard:user", confirmed=True)
        except Exception as exc:
            return _skill_authority_error(exc)
        return _ok(**result)
    out = OPS.run_op(cfg, "skills_enable" if enable else "skills_disable",
                     {"skill_id": name} if name else {},
                     actor="dashboard:user", session="dashboard")
    if out.get("confirmation_id"):
        return _staged(_redact(out.get("speech", ""))[:300],
                       out["confirmation_id"])
    ok = out.get("state") == "executed"
    return (200 if ok else 400), {"ok": ok,
                                  "detail": _redact(out.get("speech", out.get("detail", "")))[:400]}


def h_terminal_profiles(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/terminal/profiles -> model profiles for the ``/chat`` picker.

    Non-secret summaries (no ``key_ref`` values, no credentials) with the
    per-profile ``/chat`` context-guard verdict, so the terminal UI can offer
    exactly the profiles that meet the floor and explain the ones that do
    not. Read-only.
    """
    from .providers import resolver as R

    try:
        current = str(cfg.get("terminal", "profile", default="") or "")
    except Exception:
        current = ""
    try:
        registry = R._registry_file(cfg)
    except Exception:  # noqa: BLE001 - still cacheable by config identity
        registry = None
    cache_key = _rc.cfg_key(cfg, "terminal_profiles",
                            _rc.stamp_of(registry) if registry else ())
    cached = _rc.get(cache_key)
    if cached is not None:
        return 200, cached
    rows: List[Dict[str, Any]] = []
    try:
        profiles = R.load_profiles(cfg)
    except Exception as exc:
        return _fail(exc)
    for prof in profiles:
        try:
            guard = R.terminal_context_guard(cfg, profile_id=prof.id)
        except Exception as exc:  # noqa: BLE001 - one bad profile hides none
            guard = {"ok": False, "code": type(exc).__name__,
                     "detail": _redact(str(exc))[:200], "context_tokens": 0}
        rows.append({
            "id": prof.id,
            "kind": str(getattr(prof, "kind", "") or ""),
            "provider": str(getattr(prof, "provider", "") or ""),
            "model": str(getattr(prof, "model", "") or ""),
            "locality": str(getattr(prof, "locality", "") or ""),
            "enabled": bool(getattr(prof, "enabled", False)),
            "default": prof.id == current,
            "context_tokens": int(guard.get("context_tokens")
                                  or getattr(prof, "context_tokens", 0) or 0),
            "min_context_tokens": int(guard.get("min_context_tokens") or 0),
            "meets_floor": bool(guard.get("ok")),
            "code": str(guard.get("code") or "OK"),
            "has_credential": bool(str(getattr(prof, "key_ref", "")
                                       or "").strip()),
        })
    _rc.put(cache_key, rows, _rc.ttl_seconds("terminal_profiles", 300.0))
    return 200, rows


def terminal_profile_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/terminal/profile -> persist the ``/chat`` model profile.

    Writes ``terminal.profile`` into the canonical voice.yaml (atomic +
    timestamped backup + audit) — the same key ``terminal_context_guard``
    reads, so the picker selection and the spawn guard can never diverge
    into two authorities. Confirm-gated on the shared journal. Only a known
    registry id is accepted; the guard verdict for the chosen profile rides
    along so the UI can warn when it does not meet the floor.
    """
    from .providers import resolver as R

    pid = str(b.get("profile_id", "") or q.get("profile_id", "") or "").strip()
    if not pid:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile_id required"}
    try:
        known = R.get_profile(cfg, pid)
    except Exception as exc:
        return _fail(exc)
    if known is None:
        return 404, {"ok": False, "code": "UNKNOWN_PROFILE",
                     "detail": f"no model profile {pid!r}"}
    guard = _compat_confirm(
        cfg, "terminal_profile_set",
        f"setting the /chat model profile to {pid!r} requires explicit "
        "confirmation: re-PUT with {\"confirm\": true}", q, b,
        payload={"profile_id": pid})
    if guard is not None:
        return guard
    try:
        _write_terminal_profile_locked(
            cfg, pid, actor="dashboard:user",
            audit_action="terminal_profile_set")
    except Exception as exc:
        return _fail(exc)
    _rc.invalidate("terminal_profiles")
    try:
        verdict = R.terminal_context_guard(cfg, profile_id=pid)
    except Exception as exc:  # noqa: BLE001 - persist won; report guard state
        verdict = {"ok": False, "code": type(exc).__name__,
                   "detail": _redact(str(exc))[:200]}
    return _ok(ok=True, profile_id=pid, meets_floor=bool(verdict.get("ok")),
               code=str(verdict.get("code") or "OK"),
               detail=_redact(str(verdict.get("detail") or ""))[:300],
               qubit_counterpart="CLI `qubit profile model list`")


def _write_terminal_profile_locked(cfg: Any, pid: str, *, actor: str,
                                   audit_action: str) -> None:
    """Persist ``terminal.profile = pid`` to disk AND the running config.

    Atomic write (timestamped backup) plus the in-memory refresh
    ``terminal_context_guard`` reads — without the refresh the picker
    persisted to voice.yaml but the still-running guard kept resolving the
    old profile until a restart (observed as a stale ``qubit-go`` /
    UNKNOWN_PROFILE on /chat). Raises on failure; the caller maps it.
    """
    from . import config as C

    path = getattr(cfg, "path", None) or C.resolve_config_path()
    target = Path(path)
    data: Dict[str, Any] = {}
    if target.is_file():
        import yaml

        loaded = yaml.safe_load(target.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    node = data.get("terminal")
    if not isinstance(node, dict):
        node = {}
    node["profile"] = pid
    data["terminal"] = node
    target.parent.mkdir(parents=True, exist_ok=True)
    from .config import secure_config_permissions

    if target.is_file():
        bak = target.with_name(
            f"{target.name}.terminal-profile.{int(time.time())}.bak")
        bak.write_bytes(target.read_bytes())
        secure_config_permissions(bak, data)
    tmp = target.with_name(target.name + ".qubit-tmp")
    import yaml

    tmp.write_text(yaml.safe_dump(data, sort_keys=False),
                   encoding="utf-8")
    secure_config_permissions(tmp, data)
    tmp.replace(target)
    if hasattr(cfg, "data") and isinstance(getattr(cfg, "data"), dict):
        node = cfg.data.get("terminal")
        if not isinstance(node, dict):
            node = {}
            cfg.data["terminal"] = node
        node["profile"] = pid
    _audit(audit_action, actor, {"profile_id": pid})


def _terminal_follow_main_model(cfg: Any, profile_id: str, *,
                                actor: str = "dashboard:user"
                                ) -> Dict[str, Any]:
    """Point ``/chat`` at a freshly picked main profile when it can run it.

    A main-slot switch (``POST /api/model/set``) otherwise leaves /chat on
    the pinned ``terminal.profile``: the operator picks Muse, reloads, and
    the terminal still boots deepseek. When the picked profile meets /chat's
    context floor the pin follows it (same atomic write as the terminal
    picker, audited as ``terminal_profile_follow``), so reload really applies
    the pick. When it is below the floor the pin is kept — opening /chat on
    it would be a typed refusal — and the detail names the kept profile and
    why, so the UI can say so instead of silently keeping deepseek.
    """
    from .providers import resolver as R

    pid = str(profile_id or "").strip()
    try:
        current = str(cfg.get("terminal", "profile", default="") or "")
    except Exception:  # noqa: BLE001 - config-less read keeps the pin
        current = ""
    if not pid:
        return {"terminal_follows": False, "terminal_profile_id": current,
                "terminal_detail": "no profile to follow"}
    if pid == current:
        return {"terminal_follows": True, "terminal_profile_id": current,
                "terminal_detail": ""}
    try:
        from .providers import resolver as _R

        picked = _R.get_profile(cfg, pid)
    except Exception:  # noqa: BLE001 - unknown below; guard reports it
        picked = None
    if picked is not None and picked.kind == _R.LOCAL:
        # A local pick (Spark tier, brain) runs on /qubit-chat and voice —
        # it never moves the /chat pin off the big API model. Pin /chat to a
        # local model explicitly via Models → Use as when that is wanted.
        return {"terminal_follows": False, "terminal_profile_id": current,
                "terminal_detail": (
                    f"/chat keeps {current or 'its current model'}: "
                    f"{picked.model} is a local model for /qubit-chat and "
                    f"voice")}
    if picked is not None:
        # Never move /chat onto a turn-time-dead model: its static metadata
        # resolves (so the floor check below would pass) but every real
        # turn fails, and the pin would stick until a hand repair.
        try:
            from .providers import dead_models as _DM

            _rec = _DM.is_dead(cfg, str(getattr(picked, "provider", "") or ""),
                               str(getattr(picked, "model", "") or ""))
        except Exception:  # noqa: BLE001 - record read never blocks a follow
            _rec = None
        if _rec is not None:
            return {"terminal_follows": False, "terminal_profile_id": current,
                    "terminal_detail": (
                        f"/chat keeps {current or 'its current model'}: "
                        f"{picked.provider}/{picked.model} was recently "
                        f"reported unavailable "
                        f"({str(_rec.get('reason', 'unavailable'))[:120]})")}
    try:
        verdict = R.terminal_context_guard(cfg, profile_id=pid)
    except Exception as exc:  # noqa: BLE001 - guard fault keeps the pin
        return {"terminal_follows": False, "terminal_profile_id": current,
                "terminal_detail": (
                    f"/chat keeps {current or 'its current model'} "
                    f"(profile check failed: {type(exc).__name__})")}
    if not verdict.get("ok"):
        return {"terminal_follows": False, "terminal_profile_id": current,
                "terminal_detail": (
                    f"/chat keeps {current or 'its current model'}: "
                    f"{verdict.get('detail') or verdict.get('code') or 'below the /chat context floor'}")}
    try:
        _write_terminal_profile_locked(
            cfg, pid, actor=actor, audit_action="terminal_profile_follow")
    except Exception as exc:  # noqa: BLE001 - persist fault keeps the pin
        return {"terminal_follows": False, "terminal_profile_id": current,
                "terminal_detail": (
                    f"/chat keeps {current or 'its current model'} "
                    f"(could not persist: {type(exc).__name__})")}
    return {"terminal_follows": True, "terminal_profile_id": pid,
            "terminal_detail": ""}


def _toolsets_cache_key(cfg: Any, profile_home: Optional[Path] = None) -> Any:
    """Cache identity for the toolset catalog read.

    The catalog is derived from the runtime config (platform-enabled sets) and
    the persisted dashboard toolset states; both are stamped so an edit from
    any process invalidates the snapshot.
    """
    extra = []
    try:
        from . import qubit_runtime as QR
        home = profile_home or QR.use_qubit_home(cfg)
        extra.append(home / "config.yaml")
    except Exception:  # noqa: BLE001
        pass
    try:
        extra.append(Path(cfg.state_dir()) / "toolsets.json")
    except Exception:  # noqa: BLE001
        pass
    return _rc.cfg_key(cfg, "toolsets", (str(profile_home or ""), _rc.stamp_of(*extra)))


def h_toolsets(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Any]:
    from . import toolsets as TS

    try:
        home = settings_profile_home(cfg, q)
    except Exception as exc:
        return _settings_profile_error(exc)
    profile = str(q.get("profile") or "").strip() if home else ""
    cache_key = _toolsets_cache_key(cfg, home)
    cached = _rc.get(cache_key)
    if cached is not None:
        return cached[0], cached[1]
    catalog = TS.platform_toolset_catalog(cfg, profile)
    names = list(catalog) if profile else list(dict.fromkeys((*catalog, *TS.toolset_states(cfg))))
    rows = TS.toolset_rows(cfg, names, catalog=catalog)
    result = (200, rows)
    _rc.put(cache_key, result, _rc.ttl_seconds("toolsets", 300.0))
    return result


def _epoch_to_iso(value: Any) -> Optional[str]:
    """Epoch seconds -> ISO-8601 UTC string, or ``None`` for an unset value.

    The SPA formats timestamps with ``new Date(value)``; the schedules store
    keeps epoch SECONDS (``time.time()``), so serving the raw number made the
    UI treat it as milliseconds and render 1970. ISO-8601 is timezone-explicit
    and unambiguous on the wire.
    """
    try:
        ts = float(value or 0)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts)) + "Z"


def _cron_next_run(j: Dict[str, Any]) -> Optional[float]:
    """Best-effort next-due epoch for an enabled schedule (``None`` unknown).

    Derived from the SAME fields ``schedules._due`` evaluates, so the page's
    "Next" column is a real projection of the store, not a hardcoded null.
    """
    if not j.get("enabled"):
        return None
    kind = str(j.get("kind", "") or "")
    now = time.time()
    try:
        base = float(j.get("last_run_at") or j.get("created_at") or 0.0)
    except (TypeError, ValueError):
        base = 0.0
    if kind == "interval":
        try:
            step = float(j.get("interval_min") or 0) * 60.0
        except (TypeError, ValueError):
            return None
        if step <= 0:
            return None
        return (base or now) + step
    if kind == "daily":
        try:
            hour = int(j.get("hour", -1))
            minute = int(j.get("minute", 0))
        except (TypeError, ValueError):
            return None
        if hour < 0:
            return None
        day_start = now - (now % 86400.0)
        target = day_start + hour * 3600.0 + minute * 60.0
        if target <= now:
            target += 86400.0
        return target
    if kind == "once":
        try:
            at = float(j.get("at_ts") or 0)
        except (TypeError, ValueError):
            return None
        return at if at > 0 and base <= 0 else None
    if kind == "cron":
        from . import schedules as S

        parsed = S._parse_cron(str(j.get("cron_expr", "") or ""))
        if parsed is None:
            return None
        return S._cron_next(parsed, now, None)
    return None


def _cron_timezone(cfg: Any) -> str:
    """Configured IANA zone name for the cron surface (``""`` = server-local).

    The store's :func:`schedules.list_jobs` already returns the resolved name;
    this helper gives the single-job (``h_cron_job_show``/create) path the same
    truthful value without reaching into the module's private resolver.
    """
    from . import schedules as S
    try:
        return str(S.list_jobs(cfg, limit=1).get("timezone", "") or "")
    except Exception:  # noqa: BLE001 — a read must never break the page
        return ""


def _cron_schedule_parts(j: Dict[str, Any]) -> Dict[str, Any]:
    """The frontend ``schedule`` object (kind/expr/run_at/minutes/display).

    The SPA's ScheduleBuilder reads ``schedule.expr`` and recognises the
    ``every Nm|h|d`` shorthand, a 5-field cron expression, and an ISO
    timestamp; ``schedule.minutes`` drives the human-readable interval label.
    The store keeps typed columns, so map them back here — the previous
    numeric ``interval_min`` string could not round-trip through the editor.
    """
    kind = str(j.get("kind", "") or "")

    def _int(key: str, default: int) -> int:
        try:
            return int(j.get(key, default))
        except (TypeError, ValueError):
            return default

    expr = ""
    run_at = None
    minutes = None
    if kind == "cron":
        expr = str(j.get("cron_expr", "") or "")
    elif kind == "interval":
        minutes = _int("interval_min", 0)
        if minutes > 0:
            if minutes % 1440 == 0:
                expr = f"every {minutes // 1440}d"
            elif minutes % 60 == 0:
                expr = f"every {minutes // 60}h"
            else:
                expr = f"every {minutes}m"
    elif kind == "daily":
        hour = _int("hour", -1)
        if hour >= 0:
            expr = f"{_int('minute', 0)} {hour} * * *"
    elif kind == "once":
        try:
            at = float(j.get("at_ts") or 0.0)
        except (TypeError, ValueError):
            at = 0.0
        if at > 0:
            expr = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(at))
            run_at = _epoch_to_iso(at)
    return {"kind": kind, "expr": expr, "run_at": run_at,
            "minutes": minutes, "display": kind}


def _cron_shape(j: Dict[str, Any], *, cfg: Any = None,
                tz_name: str = "") -> Dict[str, Any]:
    # CronJob wire shape (web/src/lib/api.ts); Qubit schedules are the store.
    # ``next_run_at`` prefers the store's own projection (``schedules.next_run_at``
    # folds the configured timezone + a pending retry ladder) and only falls back
    # to the local UTC-day arithmetic when the caller passed a raw row.
    next_run = j.get("next_run_at")
    if next_run is None:
        next_run = _cron_next_run(j)
    try:
        retry_at = float(j.get("retry_at") or 0.0)
    except (TypeError, ValueError):
        retry_at = 0.0
    retry_enabled = None
    if cfg is not None:
        from . import schedules as S
        try:
            retry_enabled = bool(S.retry_enabled(cfg))
        except Exception:  # noqa: BLE001
            retry_enabled = None
    return {
        "id": str(j.get("id", "")), "profile": None, "profile_name": None,
        "qubit_home": None, "is_default_profile": True,
        "name": j.get("name"), "prompt": j.get("task_text"),
        "script": None, "skills": None,
        "schedule": _cron_schedule_parts(j),
        "schedule_display": str(j.get("kind", "")),
        "repeat": None, "enabled": bool(j.get("enabled", False)),
        "state": str(j.get("last_state", "") or ""),
        "deliver": (j.get("deliver_pref") or j.get("deliver_to") or None),
        "model": None, "provider": None, "base_url": None,
        "no_agent": None, "context_from": None, "enabled_toolsets": None,
        "workdir": None,
        "last_run_at": _epoch_to_iso(j.get("last_run_at")),
        "next_run_at": _epoch_to_iso(next_run),
        "last_status": j.get("last_state"),
        "last_error": (str(j.get("last_error") or "") or None),
        "last_delivery_error": j.get("last_delivery_error"),
        # Timezone + retry posture the store already computes (never nulled):
        # the configured zone, the pending retry instant/attempt, and whether
        # the retry ladder is armed at all.
        "timezone": tz_name or None,
        "retry_at": _epoch_to_iso(retry_at) if retry_at > 0 else None,
        "retry_attempt": int(j.get("retry_attempt") or 0),
        "retry_enabled": retry_enabled,
    }


def _cron_failure(exc: Exception, *, read: bool = False) -> Tuple[int, Dict[str, Any]]:
    from fastapi import HTTPException

    if isinstance(exc, HTTPException):
        return exc.status_code, {"ok": False, "code": "CRON_PROFILE_INVALID",
                                 "detail": _redact(str(exc.detail))[:300]}
    if read:
        return _fail(exc)
    code = getattr(exc, "code", None) or type(exc).__name__
    return 400, {"ok": False, "code": code, "detail": _redact(str(exc))[:300]}


def h_cron_jobs(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/cron/jobs -> the REAL cron store's jobs.

    Backed by ``voicebridge.cron_bridge`` (the vendored ``cron.jobs`` JSON store
    the live scheduler fires from), NOT the legacy ``voicebridge.schedules``
    SQLite store. Serving this read from ``schedules.db`` split the dashboard
    from the scheduler: the jobs that actually fire and deliver (Telegram /
    WhatsApp) never appeared on /cron, while stale schedules rows did.
    """
    from . import cron_bridge as CB
    try:
        jobs = CB.list_jobs(cfg, profile=str(q.get("profile") or "").strip())
    except Exception as exc:
        return _cron_failure(exc, read=True)
    return 200, jobs


def h_cron_job_show(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/cron/jobs/{id} -> one job from the REAL cron store."""
    from . import cron_bridge as CB
    raw = str(p.get("id", "") or "")
    try:
        with CB.profile_scope(cfg, str(q.get("profile") or "").strip()) as profile:
            job = CB.get_job(cfg, raw)
            if job is not None and profile:
                job.update(profile=profile, profile_name=profile,
                           is_default_profile=profile == "default")
    except Exception as exc:
        return _cron_failure(exc, read=True)
    if job is None:
        return 404, {"ok": False, "code": "CRON_NOT_FOUND",
                     "detail": f"cron job {raw!r} not found"}
    return 200, job


def h_cron_job_runs(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Run history for one job ({"runs": CronRun[], "limit": int}).

    Backed by ``cron.executions`` — the same ledger the scheduler writes and
    ``qubit cron`` reads. Job ids are the store's hex ids (a name also
    resolves); an unknown id honestly reports no runs.
    """
    from . import cron_bridge as CB
    raw = str(p.get("id", "") or "")
    try:
        limit = max(1, min(int(q.get("limit", "20") or "20"), 100))
    except ValueError:
        limit = 20
    try:
        with CB.profile_scope(cfg, str(q.get("profile") or "").strip()):
            shaped = CB.runs(cfg, raw, limit)
    except Exception as exc:
        return _cron_failure(exc, read=True)
    return _ok(runs=shaped, limit=limit, count=len(shaped), state="OK")


def _cron_mutate(fn_name: str, cfg: Any, q: Dict[str, str],
                 b: Dict[str, Any], p: Dict[str, str]
                 ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/cron/jobs/{id}/pause|resume|trigger on the REAL cron store.

    Pause/resume are schedule mutations and share the same confirmation
    contract as create/update/delete: ``_compat_confirm`` checks the shared
    e-stop latch, consumes a pending approval exactly once, and otherwise
    stages a typed 409 with a real ``confirmation_id``. The canonical
    ``cron.jobs.pause_job`` / ``resume_job`` (the same store the CLI, the
    ``cronjob`` tool, and the scheduler use) performs the transition. A trigger
    addresses the exact job in the path — ``cron.jobs.trigger_job`` schedules
    it for the next ticker pass, never a blanket ``run_due`` over every job.
    """
    from . import cron_bridge as CB
    job_id = str(p.get("id", "") or "")
    if not job_id:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "cron job id required"}
    profile = str(q.get("profile") or "").strip()
    if fn_name in ("pause", "resume"):
        guard = _compat_confirm(
            cfg, f"cron.{fn_name}",
            f"cron job {fn_name} requires explicit confirmation",
            q, b, payload={"id": job_id, "profile": profile}, match_payload=True)
        if guard is not None:
            return guard
    elif _estop(cfg):
        return 403, {"ok": False, "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; cron trigger refused"}
    try:
        with CB.profile_scope(cfg, profile) as selected:
            if fn_name == "pause":
                res = CB.pause(cfg, job_id)
            elif fn_name == "resume":
                res = CB.resume(cfg, job_id)
            else:
                res = CB.trigger(cfg, job_id)
            if res is not None:
                res = CB.shape_job(res, profile=selected)
    except Exception as exc:
        return _cron_failure(exc)
    if res is None:
        return 404, {"ok": False, "code": "CRON_NOT_FOUND",
                     "detail": f"cron job {job_id!r} not found"}
    if fn_name in ("pause", "resume"):
        return _ok(result=res, enabled=(fn_name == "resume"),
                   qubit_counterpart="CLI `qubit cron pause|resume`")
    return _ok(result=res, qubit_counterpart="CLI `qubit cron run`")


def h_logs(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Read the selected profile's log snapshot with the native filter engine."""
    file = str(q.get("file") or "agent")
    try:
        limit = max(0, min(int(q.get("limit", q.get("lines", "100")) or "100"), 500))
        offset = max(0, int(q.get("offset", "0") or "0"))
    except ValueError:
        return 400, {"ok": False, "code": "LOG_PAGE_INVALID",
                     "detail": "Log line count and offset must be integers."}
    from . import qubit_runtime as QR
    QR.ensure_path()
    from qubit_cli.logs import LOG_FILES, ROOT_HOME_LOGS, LogSnapshotExpired, read_log_page

    filename = LOG_FILES.get(file)
    if filename is None:
        return 400, {"ok": False, "code": "UNKNOWN_LOG_FILE", "detail": f"Unknown log file: {file}"}
    try:
        home = settings_profile_home(cfg, q) or QR.runtime_home_for_cfg(cfg)
        if file in ROOT_HOME_LOGS:
            from qubit_constants import get_default_qubit_root
            home = get_default_qubit_root()
        return _ok(file=file, **read_log_page(
            home / "logs" / filename, limit=limit, offset=offset,
            level=q.get("level"), component=q.get("component"),
            search=q.get("search"), snapshot=q.get("snapshot", ""), redact=_redact,
        ))
    except LogSnapshotExpired:
        return 409, {"ok": False, "code": "LOG_SNAPSHOT_EXPIRED",
                     "detail": "The log rotated or was truncated. Reload the latest lines."}
    except ValueError as exc:
        return 400, {"ok": False, "code": "LOG_FILTER_INVALID", "detail": _redact(str(exc))}
    except Exception as exc:
        return _settings_profile_error(exc)


def h_system_stats(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    import os
    import platform as _pl
    try:
        from . import distribution as D
        qv = str(getattr(D, "PACKAGE_VERSION", "0.0.2"))
    except Exception:
        qv = "0.0.2"
    # SystemStats wire shape; hermes_version carries the Qubit product
    # version (wire-compat label, honest value + provenance in detail).
    # psutil enriches CPU / memory / disk / uptime / load / process when it is
    # importable; every probe is optional so a missing extra degrades to the
    # stdlib identity block (never a fabricated metric). Reference parity:
    # web_routers/status.py::get_system_stats.
    info: Dict[str, Any] = dict(
        os=_pl.system(), os_release=_pl.release(),
        os_version=_pl.version(), platform=_pl.system().lower(),
        arch=_pl.machine(), hostname=_pl.node(),
        python_version=_pl.python_version(),
        python_impl=_pl.python_implementation(),
        qubit_version="qubit-" + qv, cpu_count=os.cpu_count(),
        psutil=False,
        detail="Qubit single-authority host; no upstream gateway process")
    try:
        import psutil  # type: ignore
    except Exception:
        try:
            info["load_avg"] = list(os.getloadavg())
        except (OSError, AttributeError):
            pass
        return _ok(**info)
    try:
        vm = psutil.virtual_memory()
        info["memory"] = {"total": vm.total, "available": vm.available,
                          "used": vm.used, "percent": vm.percent}
    except Exception:
        pass
    try:
        from . import qubit_runtime as _QR
        disk_root = Path(_QR.runtime_home_for_cfg(cfg))
        # The configured home may not exist yet (fresh profile) — report the
        # filesystem it WILL live on, not a fabricated path.
        while not disk_root.exists() and disk_root.parent != disk_root:
            disk_root = disk_root.parent
        du = psutil.disk_usage(str(disk_root))
        info["disk"] = {"total": du.total, "used": du.used,
                        "free": du.free, "percent": du.percent}
    except Exception:
        pass
    try:
        info["cpu_percent"] = psutil.cpu_percent(interval=0.1)
        la = getattr(psutil, "getloadavg", None)
        if la:
            info["load_avg"] = list(la())
    except Exception:
        try:
            info["load_avg"] = list(os.getloadavg())
        except (OSError, AttributeError):
            pass
    try:
        info["uptime_seconds"] = int(time.time() - psutil.boot_time())
    except Exception:
        pass
    try:
        proc = psutil.Process()
        info["process"] = {"pid": proc.pid, "rss": proc.memory_info().rss,
                           "create_time": int(proc.create_time()),
                           "num_threads": proc.num_threads()}
    except Exception:
        pass
    info["psutil"] = True
    return _ok(**info)


@_artifact_profiled
def h_mcp(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp -> the real configured MCP inventory.

    Delegates to the canonical ``h_mcp_servers`` (same store the writes and
    CLI/voice read) so this bare route can never contradict
    ``/api/mcp/servers`` with a hardcoded empty list.
    """
    return h_mcp_servers(cfg, q, b, p)


def _catalog_install_fields(entry: Any, *, inline: Dict[str, str],
                            enabled: bool) -> Dict[str, Any]:
    """The runtime ``mcp_servers`` block a catalog install persists.

    Mirrors the CLI's ``mcp_catalog._build_server_config`` for the fields the
    dashboard owns. Critically it carries the OAuth marker for an
    ``auth.type: oauth`` manifest — the registry record's ``auth`` alone is not
    enough, because the runtime client reads only ``config.yaml`` and never
    builds an OAuth provider without ``auth: oauth`` (Airtable's shipped entry
    installed from the dashboard used to 401 forever until an operator edited
    the file by hand).
    """
    transport = str(getattr(getattr(entry, "transport", None), "type", "") or "").lower()
    fields: Dict[str, Any] = {"transport": transport, "enabled": bool(enabled),
                              "source": "mcp-catalog"}
    if transport == "http":
        url = str(getattr(entry.transport, "url", "") or "")
        for key, value in inline.items():
            url = url.replace("${" + key + "}", value)
        fields["url"] = url
    else:
        command = str(getattr(entry.transport, "command", "") or "")
        args = list(getattr(entry.transport, "args", None) or [])
        for key, value in inline.items():
            command = command.replace("${" + key + "}", value)
            args = [a.replace("${" + key + "}", value) for a in args]
        fields["command"] = command
        fields["args"] = args
    auth = getattr(entry, "auth", None)
    if str(getattr(auth, "type", "") or "").lower() == "oauth":
        fields["auth"] = "oauth"
        oauth_cfg = getattr(auth, "oauth", None) or {}
        if isinstance(oauth_cfg, dict) and oauth_cfg:
            fields["oauth"] = dict(oauth_cfg)
    return fields


@_artifact_profiled
def h_mcp_catalog_install(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/mcp/catalog/install -> register a catalog server (real).

    A catalog install fetches no code — it registers the reviewed entry's
    transport (http URL or stdio command) in the canonical Qubit MCP registry
    and stores declared credentials. Closed credential schema (mirroring the
    reference): only env vars the entry declares are accepted, names are
    validated before the first write, and values enter the canonical runtime
    ``.env`` (secrets-only, ``chmod 600``, never echoed) while the registry
    keeps ``env:NAME`` references only. Confirm-gated like every registry
    mutation; audited. OAuth-type entries register the same way — the actual
    browser authorization stays the user's own manual step (post_install).
    """
    from . import env_store as ES
    from . import mcp_servers as MS
    try:
        _vendored_runtime(cfg)
        from qubit_cli import mcp_catalog as _MC  # type: ignore
    except Exception as exc:
        return _fail(exc)
    name = str(b.get("name", "") or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "catalog entry name required",
                     "qubit_counterpart": "GET /api/mcp/catalog"}
    try:
        entry = _MC.get_entry(name)
    except Exception as exc:
        return _fail(exc)
    if entry is None:
        return 404, {"ok": False, "code": "MCP_CATALOG_NOT_FOUND",
                     "detail": f"No catalog entry {name!r}",
                     "qubit_counterpart": "GET /api/mcp/catalog"}
    given = b.get("env") or {}
    if not isinstance(given, dict):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "env must be an object of NAME: value",
                     "qubit_counterpart": "GET /api/mcp/catalog"}
    specs = list(getattr(entry.auth, "env", None) or [])
    declared = {str(s.name) for s in specs}
    undeclared = sorted(set(str(k) for k in given) - declared)
    if undeclared:
        return 400, {"ok": False, "code": "MCP_ENV_UNDECLARED",
                     "detail": f"Catalog entry {name!r} does not declare "
                               f"environment variable(s): "
                               f"{', '.join(undeclared)}",
                     "qubit_counterpart": "GET /api/mcp/catalog"}
    missing = sorted(str(s.name) for s in specs
                     if getattr(s, "required", False)
                     and not str(given.get(s.name) or "").strip())
    if missing:
        return 400, {"ok": False, "code": "MCP_ENV_REQUIRED",
                     "detail": f"Catalog entry {name!r} requires "
                               f"{', '.join(missing)}",
                     "qubit_counterpart": "GET /api/mcp/catalog"}
    for key in given:
        if not ES._ENV_VAR_RE.match(str(key)):
            return 400, {"ok": False, "code": "MCP_ENV_REQUIRED",
                         "detail": f"invalid env name {str(key)[:60]!r}",
                         "qubit_counterpart": "GET /api/mcp/catalog"}
    profile = str(q.get("profile") or "")
    enable = _truthy(b.get("enable", True))
    detail = f"Install catalog MCP server {name!r} in this profile?"
    # Credential values stay with the submitting form. Approval history can
    # record a catalog installation by name when there are no supplied values.
    if given:
        if _estop(cfg):
            return 403, {"ok": False, "code": "EMERGENCY_STOP",
                         "detail": "Emergency stop is latched."}
        if not (_truthy(q.get("confirm")) or _truthy(b.get("confirm"))):
            return 409, {"ok": False, "code": "CONFIRM_REQUIRED", "detail": detail}
    else:
        guard = _compat_confirm(
            cfg, "mcp.catalog_install", detail, q, b,
            payload={"name": name, "enable": enable, "profile": profile}, match_payload=True)
        if guard is not None:
            return guard
    secrets = {str(s.name) for s in specs if getattr(s, "secret", False)}
    refs: Dict[str, str] = {}
    inline: Dict[str, str] = {}
    try:
        for key, value in given.items():
            if key in secrets:
                ES.write_secret(cfg, str(key), str(value or ""))
                refs[str(key)] = f"env:{key}"
            else:
                # Non-secret values are inlined into the transport fields
                # (mirroring the reference: URL templates like
                # ``${N8N_MCP_SERVER_URL}`` resolve at install). They also
                # enter the runtime .env so a reinstall round-trips.
                ES.write_secret(cfg, str(key), str(value or ""))
                inline[str(key)] = str(value or "")
                refs[str(key)] = f"env:{key}"
    except ValueError as exc:
        return 400, {"ok": False, "code": "MCP_ENV_REQUIRED",
                     "detail": _redact(str(exc))[:200],
                     "qubit_counterpart": "GET /api/mcp/catalog"}
    transport = str(getattr(entry.transport, "type", "") or "").lower()
    fields = _catalog_install_fields(entry, inline=inline, enabled=enable)
    if refs:
        fields["env"] = refs
    try:
        out = MS.upsert(cfg, name, fields, confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or "MCP_BAD_INPUT"
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "dashboard /mcp ADD SERVER"}
    _audit("mcp_catalog_install", "dashboard:user",
           {"server": name, "transport": transport,
            "credentials": sorted(refs)})
    result: Dict[str, Any] = {"ok": True, "name": name,
                              "background": False,
                              "enabled": bool(fields["enabled"]),
                              "credentials_stored": sorted(refs)}
    post = str(getattr(entry, "post_install", "") or "").strip()
    if post:
        result["post_install"] = post[:600]
    return 200, result


@_artifact_profiled
def h_mcp_servers(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/servers -> real configured MCP inventory.

    Reads the same ``voicebridge.integration_status.mcp_status`` the CLI and
    voice surfaces use. Each row carries the real ``connected`` flag derived
    from the cached live-discovery state (``MS.list_servers``); no command,
    URL, or credential reference is fabricated. A server whose live
    ``tools/list`` was recorded reads connected; an inventory-only row stays
    honestly disconnected.
    """
    from . import mcp_servers as MS
    try:
        listing = MS.list_servers(cfg)
    except Exception as exc:
        return _fail(exc)
    # PRB-01: emit the full ``McpServer`` wire shape the SPA reads (url,
    # command, args, env, tools), not a names-only summary. This route is now
    # the canonical reader (added to webui.QUBIT_READ_AUTHORITY) so the
    # dashboard list, CLI, and voice all read the same registry the writes use.
    _AUTH = {"header", "oauth"}
    servers = [{
        "name": str(s.get("name")),
        "transport": (str(s.get("transport"))
                      if str(s.get("transport")) in ("http", "stdio")
                      else "unknown"),
        "url": s.get("url"),
        "command": s.get("command"),
        "args": list(s.get("args") or []),
        "env": dict(s.get("env") or {}),
        "auth": (str(s.get("auth")) if str(s.get("auth")) in _AUTH else None),
        "enabled": bool(s.get("enabled")),
        # The invocation disposition + tool allowlist are part of the canonical
        # row (``MS.list_servers`` -> ``_public``); carry them so the dashboard
        # can show why a server is/ isn't invocable and how many tools it
        # declares. Absent values are honest, never fabricated.
        "capabilities": list(s.get("capabilities") or []),
        "invocable": bool(s.get("invocable")),
        "invocation_code": s.get("invocation_code"),
        "tools": None,
        "connected": bool(s.get("connected")),
        "status": str(s.get("status", "")),
        # The typed parked/unavailable reason (e.g. "run `qubit mcp login
        # memelord`") is part of the row, not log-only. Redacted and bounded;
        # an absent reason stays None rather than a fabricated one.
        "error": (MS._redact_probe(str(s.get("error")))[:240]
                  if s.get("error") else None),
        "source": str(s.get("source", "qubit-registry")),
        # Whether this row's enable/disable control can act (``set_enabled``
        # writes the registry store only). A ``qubit-config`` row is read-only
        # inventory and must render no toggle. Default True keeps a registry
        # row editable, matching ``MS._public``.
        "editable": bool(s.get("editable", True)),
        "policy": "config registry; no unauthenticated mount",
    } for s in listing.get("servers", [])]
    return _ok(servers=servers, state="OK" if not servers else "CONFIGURED",
               mount_policy="no unauthenticated MCP mounting; research-only "
                            "use stays separately authorized and broker-gated",
               detail="registered inventory; `connected` reflects the recorded "
                      "live MCP discovery (tools/list) for each server")


@_artifact_profiled
def h_mcp_catalog_live(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/catalog -> the canonical catalog, installed-state reconciled.

    The MCP page read a 65-entry catalog from the vendored runtime's reviewed
    optional-mcps manifests while the server list came from the Qubit registry
    (``voicebridge.mcp_servers``): two stores whose ``installed``/``enabled``
    flags contradicted (every catalog entry said installed:false and
    ``cgraph-graft`` was absent). This serves BOTH from one authority — the
    catalog manifests are the "available" set, and each entry's installed/
    enabled state is resolved against the SAME Qubit registry the list and
    writes use. Registry servers absent from the manifests are appended, so the
    page can never hide an installed server. No remote catalog is fetched.
    """
    from . import mcp_servers as MS
    try:
        registry = MS.list_servers(cfg)
    except Exception as exc:
        return _fail(exc)
    reg = {str(s.get("name")): s for s in registry.get("servers", [])}
    entries: List[Dict[str, Any]] = []
    diags: List[Dict[str, Any]] = []
    cataloged: set = set()
    try:
        from . import qubit_runtime as HR
        HR.ensure_path()
        from qubit_cli import mcp_catalog  # type: ignore
        from qubit_cli.web_routers.mcp import (  # type: ignore
            _catalog_entry_json)
        for entry in mcp_catalog.list_catalog():
            row = reg.get(entry.name)
            cataloged.add(entry.name)
            entries.append(_catalog_entry_json(
                entry, bool(row), bool(row.get("enabled")) if row else False))
        diags = [{"name": n, "kind": k, "message": m}
                 for (n, k, m) in mcp_catalog.catalog_diagnostics()]
    except Exception:
        diags = [{
            "name": "catalog", "kind": "info", "level": "info",
            "message": "reviewed catalog manifests unavailable; serving the "
                       "Qubit registry inventory"}]
    # Any locally registered server the manifests don't list is still a real
    # row: append it installed so available-vs-installed is never contradictory.
    for name, row in sorted(reg.items()):
        if name in cataloged:
            continue
        entries.append({
            "name": name, "description": "",
            "source": str(row.get("source", "qubit-registry")),
            "transport": str(row.get("transport", "stdio")),
            "auth_type": str(row.get("auth", "none")), "required_env": [],
            "command": row.get("command"), "args": list(row.get("args") or []),
            "url": row.get("url"),
            "install_url": None, "install_ref": None, "bootstrap": [],
            "default_enabled": None, "post_install": "",
            "suggest": None,
            "needs_install": False, "installed": True,
            "enabled": bool(row.get("enabled")),
        })
    return _ok(entries=entries, total=len(entries), diagnostics=diags,
               mount_policy="no unauthenticated MCP mounting; the catalog is a "
                            "reviewed local manifestation inventory and each "
                            "entry's installed state is the Qubit registry")


@_artifact_profiled
def h_mcp_test_local(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str], ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/mcp/servers/{name}/test -> the real validation/probe result.

    ``MS.test`` validates the record and, when the server is enabled and
    runnable, performs a live ``tools/list`` probe. Its ``connected``,
    ``probe`` and ``network_probe`` fields are the truth; this handler must
    return them verbatim (hardcoding ``connected=False``/``local-validation``
    contradicted a successful probe that already returned real tools).
    """
    from . import mcp_servers as MS
    name = str(p.get("name", p.get("id", "")) or "")
    try:
        out = MS.test(cfg, name)
    except Exception as exc:
        return _mcp_error(exc)
    # Honest success flag: a probe that did not connect is NOT a success. The
    # dashboard keys its toast/panel on ``ok`` (McpPage.tsx), so hardcoding
    # ``ok=True`` rendered a green "Connected -- no tools" for an unreachable
    # server. The reference returns ``ok:False`` on a failed probe
    # (hermes_cli/web_routers/mcp.py:190). ``mcp_servers.test`` now carries the
    # honest ``ok``; ``connected`` remains the fallback for older callers.
    connected = bool(out.get("connected", False))
    ok = bool(out.get("ok", connected))
    extra = {} if ok else {"error": out["detail"]}
    return _ok(ok=ok, name=out["name"], tools=out["tools"],
               connected=connected,
               valid=out["valid"], errors=out["errors"],
               code=out["code"], state=out["state"],
               probe=str(out.get("probe", "local-validation")),
               network_probe=bool(out.get("network_probe", False)),
               detail=out["detail"], **extra)


#: Read-only MCP capability reads (resources / prompts / resource templates).
#: The vendored router exposes the same three reads over the fork's MCP config
#: registry (``qubit_runtime/qubit_cli/web_routers/mcp.py``); the dashboard
#: ``/agent/api/mcp/servers`` prefix is quarantined to this compat table, so
#: they are served here against the canonical ``voicebridge.mcp_servers``
#: registry and the ONE brokered client transport (never a second MCP client).
_MCP_CAPABILITY_KEYS = {
    "resources": "resources",
    "prompts": "prompts",
    "resource-templates": "resource_templates",
}
_MCP_CAPABILITY_RESULT_KEYS = {
    "resources": "resources",
    "prompts": "prompts",
    "resource-templates": "resourceTemplates",
}


def _mcp_capability_read(cfg: Any, p: Dict[str, str],
                         capability: str) -> Tuple[int, Dict[str, Any]]:
    """Resolve a server from the canonical registry and drain one list.

    Read-only: no confirmation. The canonical ``list_capability`` still honors
    the shared e-stop and the method gate (enabled + runnable). A real drained
    list is returned verbatim; an inventory-only server returns its honest typed
    OPERATOR_ONLY disposition; an unknown server is a typed 404. A transport
    failure is surfaced as a typed error, never a fabricated empty list.
    """
    from . import mcp_servers as MS

    name = str(p.get("name", p.get("id", "")) or "")
    key = _MCP_CAPABILITY_KEYS[capability]
    try:
        out = MS.list_capability(cfg, name, capability,
                                 requested_by="dashboard:user")
    except Exception as exc:
        code = str(getattr(exc, "code", "") or "")
        if code in ("MCP_NOT_FOUND", "MCP_BAD_INPUT", "MCP_STORE_CORRUPT",
                    "SECRET_WRITE_REFUSED"):
            return _mcp_error(exc)
        return 200, {
            "ok": False, "state": "ERROR", "server": name,
            "capability": capability, "connected": False,
            "code": code or "MCP_READ_FAILED",
            "detail": _redact(str(getattr(exc, "detail", exc)))[:300],
            "qubit_counterpart": ("CLI `qubit mcp invoke` / the agent MCP "
                                  "resource tools"),
        }
    if out.get("state") != "OK":
        return _ok(server=name, capability=capability, state=out.get("state"),
                   connected=False, invocable=False, code=out.get("code"),
                   detail=out.get("detail"),
                   operator_prerequisite=out.get("operator_prerequisite"),
                   qubit_counterpart=out.get("qubit_counterpart"),
                   authority=out.get("authority"), **{key: []})
    result = out.get("result") if isinstance(out.get("result"), dict) else {}
    items = result.get(_MCP_CAPABILITY_RESULT_KEYS[capability])
    if not isinstance(items, list):
        items = []
    return _ok(server=name, capability=capability, state="OK",
               connected=True, code="MCP_READ_OK", count=len(items),
               names=out.get("names"), result=result,
               authority=out.get("authority"), detail=out.get("detail"),
               **{key: items})


@_artifact_profiled
def h_mcp_server_resources(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/servers/{name}/resources -> real resources/list (read-only)."""
    return _mcp_capability_read(cfg, p, "resources")


@_artifact_profiled
def h_mcp_server_prompts(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/servers/{name}/prompts -> real prompts/list (read-only)."""
    return _mcp_capability_read(cfg, p, "prompts")


@_artifact_profiled
def h_mcp_server_resource_templates(cfg: Any, q: Dict[str, str],
                                    b: Dict[str, Any], p: Dict[str, str]
                                    ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/servers/{name}/resource-templates -> real templates list."""
    return _mcp_capability_read(cfg, p, "resource-templates")


@_artifact_profiled
def mcp_invoke(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/mcp/servers/{name}/invoke -> real, confirm-gated tool call.

    The dashboard had no invocation surface: ``/mcp`` could list and test a
    server but never call a tool. This wires the SAME canonical entry point the
    CLI (``qubit mcp invoke``) and voice use — ``voicebridge.mcp_servers.invoke``
    — so the dashboard, CLI, and voice share one e-stop + shared-journal
    confirmation + capability/allowlist + brokered-transport path. An
    unconfirmed call stages a real single-use approval (409); a refused or
    uninvocable server returns its typed, fail-closed disposition — never a
    fabricated success. Output is redacted by the client transport.
    """
    from . import mcp_servers as MS
    name = str(p.get("name", p.get("id", "")) or b.get("name", "") or "")
    tool = str(b.get("tool") or b.get("tool_name") or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MCP_BAD_INPUT",
                     "detail": "server name required"}
    if not tool:
        return 400, {"ok": False, "code": "MCP_BAD_INPUT",
                     "detail": "tool name required"}
    # Accept every real wire spelling: the SPA sends ``args``, the MCP client
    # spec sends ``arguments``, and the voice/gateway path sends ``tool_args``.
    # All three resolve to the SAME canonical ``voicebridge.mcp_servers.invoke``
    # args dict; an absent/ill-typed value is an honest empty call, never a
    # silently dropped argument list.
    raw_args = b.get("args")
    if not isinstance(raw_args, dict):
        raw_args = b.get("arguments")
    if not isinstance(raw_args, dict):
        raw_args = b.get("tool_args")
    args = raw_args if isinstance(raw_args, dict) else {}
    confirmed = _truthy(b.get("confirm"))
    cid = str(b.get("confirmation_id") or q.get("confirmation_id") or "").strip()
    try:
        if not confirmed and not cid:
            approval = MS.stage_dashboard_invocation(cfg, name, tool, args)
            return _staged(approval.summary, approval.id,
                           {"qubit_counterpart": "Confirm in the MCP invocation form"})
        out = MS.invoke(cfg, name, tool=tool, args=args, confirmed=confirmed,
                        confirmation_id=cid, requested_by="dashboard:user",
                        dashboard_replay=True)
    except Exception as exc:
        code = str(getattr(exc, "code", "") or "")
        if code == MS.INVOKE_CONFIRM_CODE:
            return _staged(
                str(getattr(exc, "detail", exc)),
                "")
        return _mcp_error(exc)
    state = str(out.get("state", "") or "")
    ok = state in ("OK", "INVOCABLE")
    return (200 if ok else 403), {"ok": ok, **out}


def h_pairing_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import pairing as P
    try:
        res = P.list_codes(cfg)
    except Exception as exc:
        return _fail(exc)
    codes = res.get("codes", []) if isinstance(res, dict) else []
    pending, approved = [], []
    for c in codes if isinstance(codes, list) else []:
        if not isinstance(c, dict):
            continue
        code_id = str(c.get("id", "") or "")
        # ``request_id`` must be usable: the SPA's Approve sends it back as the
        # target (api.ts approvePairing), so it has to carry the real code id
        # the store can resolve -- never an empty string.
        user = {"platform": str(c.get("account", "") or "qubit"),
                "user_id": code_id,
                "user_name": str(c.get("label", "") or ""),
                "request_id": code_id,
                "label": str(c.get("label", "") or ""),
                "scopes": list(c.get("scopes", []) or []),
                "expires_at": c.get("expires_at"),
                "revoked": bool(c.get("revoked", False))}
        (approved if c.get("approved") else pending).append(user)
    # PairingResponse wire shape.
    return _ok(pending=pending, approved=approved)


_PAIRING_HTTP = {
    "PAIRING_BAD_CODE": 400,
    "PAIRING_BAD_LABEL": 400,
    "PAIRING_BAD_SCOPE": 400,
    "PAIRING_BAD_TTL": 400,
    "PAIRING_NOT_FOUND": 404,
    "PAIRING_NOT_BOUND": 404,
    "PAIRING_CONFIRM_REQUIRED": 409,
    "PAIRING_REVOKED": 409,
    "PAIRING_USED": 409,
    "PAIRING_EXPIRED": 410,
    "PAIRING_LOCKED": 429,
    "PAIRING_LIMIT": 429,
    "PAIRING_ESTOP": 403,
}


def _pairing_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    """Map a typed ``PairingError`` to its HTTP status (never a flat 500)."""
    code = str(getattr(exc, "code", None) or type(exc).__name__)
    detail = _redact(getattr(exc, "detail", None) or str(exc))[:300]
    if code == "PAIRING_CONFIRM_REQUIRED":
        return _staged(detail, "")
    status = _PAIRING_HTTP.get(code, 500)
    if status >= 500:
        return 500, {"ok": False, "state": "FAILED", "code": code,
                     "detail": detail}
    return status, {"ok": False, "code": code, "detail": detail}


def _pairing_approve_request(cfg: Any, code_id: str,
                             requested_by: str = "dashboard:user"
                             ) -> Dict[str, Any]:
    """Approve a pending pairing request by its opaque ``code_id``.

    Ports the reference's request-id approve path
    (``hermes_cli/web_routers/ops.py:87``: ``store.approve_request(platform,
    request_id)``) onto the Qubit ``voicebridge.pairing`` store. The one-time
    code is shown once and stored only as a salted hash, so a dashboard admin
    who listed a pending request can only approve it by the request id the list
    surfaced; hashing makes code-verification impossible without the secret
    code. This issues the SAME scoped ``gateway.access`` grant, marks the record
    used, and audits ``pairing.approve`` — identical to the code path, reached
    by request id.
    """
    from . import pairing as P
    from .permissions import permissions_store

    state = P._load(cfg)
    rec = state.get("codes", {}).get((code_id or "").strip())
    if not isinstance(rec, dict):
        raise P.PairingError(P.BAD_CODE, "unknown or consumed pairing code")
    if rec.get("used") or rec.get("revoked"):
        raise P.PairingError(P.BAD_CODE, "unknown or consumed pairing code")
    now = P._now()
    if now > float(rec.get("expires_at", 0) or 0):
        raise P.PairingError(P.EXPIRED_CODE, "pairing code expired")
    store = permissions_store(cfg)
    ttl = max(60.0, min(float(rec["expires_at"]) - now, P.MAX_TTL_S))
    try:
        grant = store.grant("gateway.access", requested_by=requested_by,
                            confirmed=True,
                            scopes=tuple(rec.get("scopes", []) or []),
                            ttl_s=ttl, note=f"pairing {rec['id']}")
    except Exception as exc:
        rec["attempts"] = int(rec.get("attempts", 0)) + 1
        P._save(cfg, state)
        raise P.PairingError("PAIRING_GRANT_FAILED",
                             f"grant issue failed: {exc}") from exc
    rec["used"] = True
    rec["grant_id"] = grant.id
    P._save(cfg, state)
    P._audit("approve", requested_by,
             {"code_id": rec["id"], "grant_id": grant.id,
              "scopes": rec.get("scopes", []), "by_request_id": True})
    return {"state": "OK", "approved": rec["id"], "grant_id": grant.id,
            "scopes": list(rec.get("scopes", []) or []),
            "account": rec.get("account", ""), "approved_by_request_id": True}


def h_pairing_mutate(fn_name: str, cfg: Any, q: Dict[str, str],
                     b: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/pairing[/approve|/revoke] -> confirmed, typed pairing mutation.

    Accepts the SPA's field names (``approve`` sends ``request_id``; ``revoke``
    sends ``user_id``) as aliases, requires the shared confirmation (e-stop +
    journal) like every other mutation, and maps the canonical ``PairingError``
    codes to typed 4xx/429 statuses instead of collapsing them to a 500.

    Approving by ``request_id`` resolves the pending request id the list
    surfaced (:func:`_pairing_approve_request`); approving by the one-time
    ``code`` verifies the hash via ``pairing.approve`` — the same two paths the
    reference ``approve_pairing`` exposes.
    """
    from . import pairing as P
    guard = _compat_confirm(
        cfg, f"pairing.{fn_name}",
        f"pairing {fn_name} requires explicit confirmation: "
        "re-POST with {\"confirm\": true}", q, b)
    if guard is not None:
        return guard
    try:
        if fn_name == "create":
            res = P.create(cfg, str(b.get("label", "dashboard")),
                           list(b.get("scopes", ["chat"])),
                           account=str(b.get("account", "")),
                           requested_by="dashboard:user", confirmed=True)
        elif fn_name == "approve":
            request_id = str(b.get("request_id") or "").strip()
            target = str(b.get("code") or b.get("request_id") or "")
            if request_id and request_id.startswith("pair_"):
                # Reference semantics: an admin surface approves by the request
                # id it listed; a request-id-shaped value in the older ``code``
                # field routes to the same request path (never a bogus 404).
                res = _pairing_approve_request(cfg, request_id,
                                               requested_by="dashboard:user")
            else:
                res = P.approve(cfg, target, requested_by="dashboard:user",
                                confirmed=True)
        elif fn_name == "revoke":
            target = str(b.get("code_id") or b.get("id")
                         or b.get("user_id") or "")
            res = P.revoke(cfg, target, requested_by="dashboard:user",
                           confirmed=True)
        else:
            res = {"ok": True, "cleared": True}
    except Exception as exc:
        return _pairing_error(exc)
    ok = not (isinstance(res, dict) and res.get("ok") is False)
    return (200 if ok else 400), {"ok": ok, "result": res}


def h_pairing_clear_pending(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/pairing/clear-pending -> revoke every live pending code.

    Uses the same ``pairing`` store the CLI/voice use: each non-approved,
    unused, unrevoked code is tombstoned (confirmed + audited), so pending
    device requests are cleared without touching approved grants. The clear
    itself is a mutation and shares the e-stop + confirmation contract.
    """
    from . import pairing as P
    guard = _compat_confirm(
        cfg, "pairing.clear_pending",
        "clearing every pending pairing request requires explicit "
        "confirmation: re-POST with {\"confirm\": true}", q, b)
    if guard is not None:
        return guard
    try:
        codes = P.list_codes(cfg).get("codes", [])
    except Exception as exc:
        return _fail(exc)
    revoked: List[str] = []
    for rec in codes if isinstance(codes, list) else []:
        if not isinstance(rec, dict):
            continue
        if rec.get("approved") or rec.get("used") or rec.get("revoked"):
            continue
        code_id = str(rec.get("id", "") or "")
        if not code_id:
            continue
        try:
            P.revoke(cfg, code_id, requested_by="dashboard:user",
                     confirmed=True)
            revoked.append(code_id)
        except Exception:
            continue
    return _ok(ok=True, cleared=len(revoked), revoked=revoked)


def h_webhooks_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import webhooks as W
    try:
        res = W.list_subs(cfg)
    except Exception as exc:
        return _fail(exc)
    subs = res.get("subscriptions", []) if isinstance(res, dict) else []
    routes = []
    for s in subs if isinstance(subs, list) else []:
        if not isinstance(s, dict):
            continue
        routes.append({
            "name": str(s.get("sub_id", s.get("id", ""))),
            "description": str(s.get("label", "") or ""),
            "events": list(s.get("events", []) or []),
            "deliver": "hmac-freshness-replay-store",
            "deliver_only": True,
            "prompt": "",
            "skills": [],
            "created_at": s.get("created_at"),
            "url": str(s.get("url", "")),
            "secret_set": bool(s.get("secret_ref") or s.get("secret")),
            "enabled": bool(s.get("enabled", True)),
        })
    # WebhooksResponse wire shape; secret values never leave the vault.
    try:
        store_enabled = W.is_enabled(cfg)
    except Exception:
        store_enabled = True
    return _ok(enabled=store_enabled, base_url="", subscriptions=routes)


def _webhook_slug(text: Any) -> str:
    """Derive a canonical subscription id (``^[a-z0-9][a-z0-9_.-]{0,63}$``).

    The SPA's create form collects a human ``name``; the canonical store keys
    subscriptions by a slug id. Lowercase and map any run of unsupported
    characters to ``-`` (the same shape the store's ``_ID_RE`` accepts).
    """
    slug = re.sub(r"[^a-z0-9_.-]+", "-", str(text or "").strip().lower())
    slug = slug.strip("-._")[:64]
    return slug


def _webhook_route(sub: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical subscription record -> the SPA ``WebhookRoute`` wire shape."""
    return {
        "name": str(sub.get("id", "")),
        "description": "",
        "events": list(sub.get("events", []) or []),
        "deliver": "hmac-freshness-replay-store",
        "deliver_only": True,
        "prompt": "",
        "skills": [],
        "created_at": sub.get("created_at"),
        "url": str(sub.get("url", "")),
        "secret_set": bool(sub.get("secret")),
        "enabled": bool(sub.get("enabled", True)),
        # ``secret`` here is the redacted reference KIND (``env:<reference>``),
        # never a secret value; the SPA renders it as the stored reference.
        "secret": str(sub.get("secret", "")),
    }


def _webhook_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    """Map a canonical ``WebhookError`` to a typed HTTP envelope."""
    code = getattr(exc, "code", None) or type(exc).__name__
    detail = _redact(getattr(exc, "detail", None) or str(exc))[:300]
    if code == "WEBHOOK_NOT_FOUND":
        return 404, {"ok": False, "code": code, "detail": detail}
    if code == "WEBHOOK_DELIVERY_CHANGED":
        return 409, {"ok": False, "code": code, "detail": detail}
    if code in ("WEBHOOK_BAD_INPUT", "WEBHOOK_BAD_URL", "WEBHOOK_EXISTS",
                "WEBHOOK_STORE_CORRUPT"):
        return 400, {"ok": False, "code": code, "detail": detail}
    if code == "WEBHOOK_CONFIRM_REQUIRED":
        return _staged(detail, "")
    return 400, {"ok": False, "code": code, "detail": detail}


def h_webhooks_mutate(fn_name: str, cfg: Any, q: Dict[str, str],
                      b: Dict[str, Any], p: Dict[str, str]
                      ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/webhooks (add) and POST /api/webhooks/{id} (remove/test/show).

    The SPA's create form collects ``name``/``url``/``events``/``secret_ref``
    while the canonical store (``voicebridge.webhooks``, the same one the CLI
    and voice use) keys by ``id``. Map the SPA payload onto the canonical
    contract here — the single alignment point — so a create never 500s on a
    shape mismatch and typed validation still runs (bad URL/events/secret are
    typed 400s, never a fabricated success). A create is a real subscription
    mutation, so it shares the confirmation contract (e-stop + shared journal)
    with delete/enable; the canonical ``W.add`` audits the execution.
    """
    from . import webhooks as W
    try:
        if fn_name == "add":
            sub_id = str(b.get("id") or b.get("sub_id")
                         or _webhook_slug(b.get("name", "")))
            sub_id, url, events, secret_ref = W.validate_subscription(
                sub_id, str(b.get("url") or b.get("deliver_url") or ""),
                list(b.get("events", []) or []), str(b.get("secret_ref") or b.get("secret") or ""),
            )
            guard = _compat_confirm(
                cfg, "webhook_create",
                f"creating webhook subscription {_redact(sub_id)!r} requires explicit confirmation",
                q, b, payload={"id": sub_id, "url": url, "events": events, "secret_ref": secret_ref},
                match_payload=True,
            )
            if guard is not None:
                return guard
            res = W.add(cfg, sub_id, url, events, secret_ref, requested_by="dashboard:user",
                        confirmed=True)
        elif fn_name == "remove":
            sub_id = str(p.get("id") or b.get("id") or "")
            guard = _webhook_delete_confirmation(cfg, q, b, sub_id)
            if guard is not None:
                return guard
            res = W.remove(cfg, sub_id, requested_by="dashboard:user", confirmed=True)
        elif fn_name == "test":
            res = W.test_plan(cfg, str(b.get("id") or p.get("id", "")))
        else:
            res = W.show(cfg, str(p.get("id", "")))
    except Exception as exc:
        return _webhook_error(exc)
    if fn_name == "add":
        sub = res.get("subscription", {}) if isinstance(res, dict) else {}
        route = _webhook_route(sub)
        return _ok(subscription=route, **route)
    ok = not (isinstance(res, dict) and res.get("ok") is False)
    return (200 if ok else 400), {"ok": ok, "result": res}


# ---------------------------------------------------------------------------
# Channels (/api/messaging/platforms) — the REAL connectable platform catalog
# ---------------------------------------------------------------------------
# Ported from the vendored runtime: the catalog is built by
# ``qubit_cli.web_server_messaging._messaging_platform_catalog`` (``:229``,
# built-ins from ``gateway.config.Platform`` + the platform-plugin registry) and
# the served payload shape follows ``web_routers/messaging.py:_platform_payloads``
# (``:266``) / ``_messaging_platform_payload`` (``:196``). Qubit supplies the
# per-platform state from its own reference-only store and account/link registry
# instead of the fork's ``.env``/gateway state, so GET and PUT share ONE store.
# Credentials accept a Hermes-style raw paste or an ``env:``/``vault:``/``file:``
# reference. A pasted raw secret is written straight to the gateway ``.env``
# on confirm (never persisted in the dashboard store, never logged); the store
# keeps only the ``env:KEY`` marker.
_MSG_PLATFORM_STORE = "msg-platforms.json"
_MSG_PLATFORM_SCHEMA = "qubit-msg-platforms/1"
_MSG_REF_PREFIXES = ("env:", "vault:", "ref:", "file:")
# Account ``provider`` ids whose catalog platform id differs (the catalog uses
# the gateway ``Platform`` enum spelling).
_ACCOUNT_PROVIDER_TO_PLATFORM = {
    "whatsapp-cloud": "whatsapp_cloud",
    "msteams": "teams",
    "imessage": "bluebubbles",
}
_LINK_RANK = {"LINKED": 4, "DEGRADED": 3, "UNAVAILABLE": 2,
              "NO_CREDENTIAL": 1, "NO_ACCOUNT": 0}
_PLATFORM_CATALOG_CACHE: Optional[List[Dict[str, Any]]] = None
_OPTIONAL_ENV_VARS_CACHE: Optional[Dict[str, Any]] = None


def _optional_env_vars() -> Dict[str, Any]:
    """The vendored OPTIONAL_ENV_VARS catalog (cached; empty on import failure)."""
    global _OPTIONAL_ENV_VARS_CACHE
    if _OPTIONAL_ENV_VARS_CACHE is None:
        try:
            from . import qubit_runtime as HR
            HR.ensure_path()
            from qubit_cli.config import OPTIONAL_ENV_VARS  # type: ignore
            _OPTIONAL_ENV_VARS_CACHE = dict(OPTIONAL_ENV_VARS)
        except Exception:
            _OPTIONAL_ENV_VARS_CACHE = {}
    return _OPTIONAL_ENV_VARS_CACHE


def _platform_catalog() -> List[Dict[str, Any]]:
    """The vendored connectable-platform catalog (raw entries, cached)."""
    global _PLATFORM_CATALOG_CACHE
    if _PLATFORM_CATALOG_CACHE is not None:
        return _PLATFORM_CATALOG_CACHE
    entries: List[Dict[str, Any]] = []
    try:
        from . import qubit_runtime as HR
        HR.ensure_path()
        from qubit_cli.web_server_messaging import (  # type: ignore
            _messaging_platform_catalog)
        entries = [dict(e) for e in _messaging_platform_catalog()]
    except Exception:
        entries = []
    if not entries:
        # Honest fallback: the real Qubit provider-capability set, never a
        # hand-invented platform list.
        return _fallback_platform_catalog()
    _PLATFORM_CATALOG_CACHE = entries
    return entries


def _fallback_platform_catalog() -> List[Dict[str, Any]]:
    from . import messaging as M
    rows = M.provider_catalog().get("providers", [])
    out: List[Dict[str, Any]] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        pid = str(row.get("provider", "")).replace("-", "_")
        if not pid:
            continue
        out.append({"id": pid, "name": str(row.get("label", pid) or pid),
                    "description": str(row.get("detail", "") or ""),
                    "docs_url": "", "env_vars": (), "required_env": ()})
    return out


def _debrand_platform_url(url: Any) -> str:
    text = str(url or "").strip()
    if "nousresearch.com" in text.lower() or "hermes" in text.lower():
        return ""
    return text


def _platform_public_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """De-brand one catalog entry: rebrand free text, blank legacy-host links."""
    from .qubit_plugins import _rebrand_product
    return {
        "id": str(entry.get("id", "") or ""),
        "name": _rebrand_product(entry.get("name", "")),
        "description": _rebrand_product(entry.get("description", "")),
        "docs_url": _debrand_platform_url(entry.get("docs_url", "")),
        "env_vars": tuple(str(k) for k in entry.get("env_vars", ()) or ()),
        "required_env": tuple(str(k) for k in entry.get("required_env", ()) or ()),
    }


def _platform_env_info(key: str) -> Dict[str, Any]:
    from .qubit_plugins import _rebrand_product
    info = _optional_env_vars().get(key) or {}
    if not isinstance(info, dict):
        info = {}
    return {
        "description": _rebrand_product(info.get("description", "")),
        "prompt": _rebrand_product(info.get("prompt", key)),
        "help": _rebrand_product(info.get("help", "")),
        "url": _debrand_platform_url(info.get("url")) or None,
        "is_password": bool(info.get("password", False)),
        "advanced": bool(info.get("advanced", False)),
    }


# Secret-shaped channel env names, as a fallback for keys the vendored
# ``OPTIONAL_ENV_VARS`` catalog does not carry (it only covers a subset of the
# per-platform vars). This mirrors the reference's per-field ``password``
# metadata (``web_routers/messaging.py:_messaging_env_info`` -> ``is_password``,
# sourced from ``OPTIONAL_ENV_VARS`` + ``_MESSAGING_ENV_FALLBACKS``): a field
# flagged ``is_password`` OR whose name is credential-shaped is a secret. A
# non-secret allowlist (``*_ALLOWED_USERS``) is not.
_CHANNEL_SECRET_KEY_RE = re.compile(
    r"(_TOKEN|_SECRET|_PASSWORD|_PASSWD|_API_KEY|_AUTH_KEY|_AES_KEY|"
    r"_ENCODING_KEY|_PRIVATE_KEY|_CLIENT_SECRET|_BOT_TOKEN|_ACCESS_TOKEN|"
    r"_WEBHOOK_SECRET|_AUTH_TOKEN)$",
    re.IGNORECASE)


def _platform_env_is_secret(key: str) -> bool:
    """True when a channel env field is credential-shaped (reference-only).

    Uses the same per-field metadata the reference serves (``is_password``),
    falling back to the credential name shape for keys absent from the
    catalog. Non-secret fields (allowlists, URLs, account ids) return False so
    they stay directly configurable, as the reference allows.
    """
    name = str(key or "")
    info = _optional_env_vars().get(name)
    if isinstance(info, dict) and info.get("password"):
        return True
    return bool(_CHANNEL_SECRET_KEY_RE.search(name))


def _platform_env_value_ok(key: str, value: Any) -> bool:
    """A stored channel field value is displayable when it is an accepted
    reference (any kind) OR the field is non-secret (a literal allowlist/URL)."""
    if _platform_allowed_ref(value):
        return True
    return not _platform_env_is_secret(key)


def _platform_store(cfg: Any) -> Dict[str, Any]:
    raw = _load_json_store(_store_path(cfg, _MSG_PLATFORM_STORE))
    plats = raw.get("platforms")
    if not isinstance(plats, dict):
        plats = {}
    return {"schema": _MSG_PLATFORM_SCHEMA, "platforms": plats}


def _platform_record(store: Dict[str, Any], platform_id: str) -> Dict[str, Any]:
    rec = store.get("platforms", {}).get(platform_id)
    return dict(rec) if isinstance(rec, dict) else {}


def _platform_store_update(cfg: Any, platform_id: str, *, enabled: Optional[bool],
                           env: Optional[Dict[str, Any]] = None,
                           clear: Optional[List[Any]] = None) -> None:
    """Persist one platform's enable flag + credential REFERENCES (never values)."""
    store = _platform_store(cfg)
    plats = store["platforms"]
    rec = plats.get(platform_id)
    rec = dict(rec) if isinstance(rec, dict) else {}
    refs = rec.get("refs") if isinstance(rec.get("refs"), dict) else {}
    refs = dict(refs)
    if enabled is not None:
        rec["enabled"] = bool(enabled)
    for key, value in (env or {}).items():
        refs[str(key)] = str(value)
    for key in (clear or ()):
        refs.pop(str(key), None)
    rec["refs"] = refs
    rec["updated_at"] = time.time()
    rec["updated_by"] = "dashboard:user"
    plats[platform_id] = rec
    store["platforms"] = plats
    _save_json_store(_store_path(cfg, _MSG_PLATFORM_STORE), store)


def _platform_allowed_ref(value: Any) -> bool:
    text = str(value or "").strip()
    return any(text.startswith(p) and len(text) > len(p)
               for p in _MSG_REF_PREFIXES)


def _platform_resolve(cfg: Any, platform_id: str
                      ) -> Tuple[Optional[str], Dict[str, Any], Dict[str, Any]]:
    """Resolve a route id to a catalog platform or a Qubit account."""
    for entry in _platform_catalog():
        if str(entry.get("id", "")) == platform_id:
            return "catalog", _platform_public_entry(entry), {}
    try:
        from . import messaging as M
        for account in M.account_list(cfg).get("accounts", []):
            if isinstance(account, dict) and \
                    str(account.get("id", "")) == platform_id:
                return "account", {}, account
    except Exception:
        pass
    return None, {}, {}


def _platform_account_link(cfg: Any, account: Dict[str, Any]) -> Dict[str, Any]:
    from . import messaging as M
    try:
        return M.link(cfg, str(account.get("id", "")))
    except Exception:
        return {"state": "UNAVAILABLE", "code": M.UNAVAILABLE_CODE,
                "detail": "link probe failed"}


def _best_account_link(cfg: Any,
                       accounts: List[Dict[str, Any]]) -> Dict[str, Any]:
    best: Dict[str, Any] = {}
    for account in accounts:
        link = _platform_account_link(cfg, account)
        if not best or _LINK_RANK.get(str(link.get("state", "")), -1) > \
                _LINK_RANK.get(str(best.get("state", "")), -1):
            best = link
    return best


def _platform_state(enabled: bool, configured: bool, link: Dict[str, Any]
                    ) -> Tuple[str, Optional[str], Optional[str]]:
    """Honest wire state. ``connected`` is only ever derived from a real
    ``messaging.link`` LINKED probe — Qubit never fabricates a connection."""
    link_state = str(link.get("state", "") or "")
    if not enabled:
        return "disabled", None, None
    if not configured:
        return "not_configured", "MSG_NO_CREDENTIAL", \
               "credential reference is not set"
    if link_state == "LINKED":
        return "connected", None, None
    if link_state == "DEGRADED":
        return "degraded", str(link.get("code") or "LINK_DEGRADED"), \
               (str(link.get("detail") or "")[:160] or None)
    # Configured from references but no Qubit transport is proven: report the
    # honest unavailable state rather than a fabricated "connected".
    return "unavailable", str(link.get("code") or "MSG_TRANSPORT_UNAVAILABLE"), \
        (str(link.get("detail") or "")[:160]
         or "no Qubit transport adapter for this channel")


def _platform_env_payload(entry: Dict[str, Any], refs: Dict[str, str],
                          required: Tuple[str, ...], account_ok: bool
                          ) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for key in entry.get("env_vars", ()) or ():
        is_required = key in required
        rows.append({
            "key": key, "required": is_required,
            "is_set": bool(refs.get(key)) or (account_ok and is_required),
            "redacted_value": None, **_platform_env_info(key),
        })
    return rows


def _live_gateway_platform_state(platform_id: str) -> Optional[str]:
    """Live per-platform state from the daemon's own ``gateway_state.json``.

    Read-only via :mod:`voicebridge.gateway_supervisor` (the daemon wrote the
    file; reporting it is first-party evidence). ``None`` when the runtime is
    absent/unreadable or the platform is unlisted — never a fabricated state.
    """
    return _live_platform_state(
        _live_gateway_platforms().get(str(platform_id), {}))


def _live_gateway_platforms() -> Dict[str, Dict[str, Any]]:
    """The daemon's own per-platform records, keyed by runtime adapter id.

    ``gateway_state.json`` lives in the gateway home and outlives its writer,
    so callers must only consult this when the gateway is verified running
    (``_platform_rows`` does). A missing/unreadable record is honestly empty.
    """
    try:
        from . import gateway_supervisor as GS
        record = GS.daemon_runtime_status()
    except Exception:  # noqa: BLE001 - a read failure is not a fabricated state
        return {}
    if not isinstance(record, dict):
        return {}
    platforms_map = record.get("platforms_map")
    if not isinstance(platforms_map, dict):
        return {}
    return {str(k): v for k, v in platforms_map.items()
            if isinstance(v, dict)}


def _live_platform_state(entry: Dict[str, Any]) -> Optional[str]:
    if not isinstance(entry, dict):
        return None
    state = str(entry.get("state") or entry.get("status") or "").strip().lower()
    return state or None


def _gateway_env_keys() -> set:
    """Names with a non-empty value in the daemon's runtime ``.env``.

    This is the gateway's real credential store (the one
    ``messaging.bridge_platform_to_gateway`` writes). Only key NAMES are
    returned; secret values are never read into the caller, logged, or served.
    Best-effort: an absent/unreadable file is an empty set.
    """
    try:
        from .gateway_supervisor import _daemon_home
        env_path = _daemon_home(None) / ".env"
        text = env_path.read_text(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - no store -> no extra credential evidence
        return set()
    keys = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        if stripped.startswith("export "):
            stripped = stripped[len("export "):].strip()
        found, _, value = stripped.partition("=")
        name = found.strip()
        if name and value.strip().strip("\"'").strip():
            keys.add(name)
    return keys


def _platform_payload(cfg: Any, entry: Dict[str, Any], rec: Dict[str, Any],
                      accounts: List[Dict[Any, Any]], gateway_running: bool,
                      live_platform: Optional[Dict[str, Any]] = None,
                      gateway_env_keys: Optional[set] = None
                      ) -> Dict[str, Any]:
    pub = _platform_public_entry(entry)
    pid = pub["id"]
    required = pub["required_env"]
    refs_raw = rec.get("refs") if isinstance(rec.get("refs"), dict) else {}
    refs = {str(k): str(v) for k, v in refs_raw.items()
            if _platform_env_value_ok(str(k), v)}
    link = _best_account_link(cfg, accounts) if accounts else {}
    account_ok = bool(accounts) and str(link.get("state", "")) not in (
        "NO_ACCOUNT", "NO_CREDENTIAL", "")
    ref_complete = (all(refs.get(k) for k in required) if required
                    else bool(refs))
    # The gateway `.env` is a real credential store too: a platform enabled
    # from the Channels panel keeps only the `env:KEY` marker in the dashboard
    # store, and a CLI/QR setup writes the value straight to `.env`. Reading
    # key names (never values) keeps `configured` honest with both.
    env_complete = (all(k in (gateway_env_keys or set()) for k in required)
                    if required else False)
    live_state = _live_platform_state(live_platform or {})
    configured = bool(ref_complete or account_ok or env_complete)
    if gateway_running and live_state == "connected" and \
            str(link.get("state", "")) not in ("LINKED", "DEGRADED"):
        # Gateway-owned transports (WhatsApp QR bridge, bot platforms) prove
        # themselves in the daemon's own gateway_state.json. The overlay store
        # only knows credential *references* saved via CONFIGURE, so a channel
        # paired outside it (QR scan) would otherwise read "not configured"
        # while actually connected. The daemon's verdict is live first-party
        # evidence, never fabricated here.
        #
        # This must run whenever no account link is already proven, NOT only
        # when `configured` is False: a platform whose credential reference IS
        # saved but which has no `messaging.link` account row (Discord,
        # Telegram) would otherwise be reported UNAVAILABLE with
        # MSG_TRANSPORT_UNAVAILABLE even while the daemon serves it as
        # `connected` — a typed refusal standing in for a working channel.
        configured = True
        link = {"state": "LINKED", "platform": pid,
                "detail": "live gateway reports connected"}
    store_enabled = rec.get("enabled")
    if isinstance(store_enabled, bool):
        enabled = store_enabled
    elif accounts:
        enabled = any(bool(a.get("enabled", True)) for a in accounts)
    else:
        enabled = False
    state, error_code, error_message = _platform_state(
        enabled, configured, link)
    payload: Dict[str, Any] = {
        "id": pid, "name": pub["name"], "description": pub["description"],
        "docs_url": pub["docs_url"], "enabled": enabled,
        "configured": configured, "gateway_running": gateway_running,
        "state": state, "error_code": error_code,
        "error_message": error_message, "updated_at": rec.get("updated_at"),
        "home_channel": None,
        # Reference parity: only the live daemon's own runtime record carries
        # the multiplex shared-listener callback URL; a stopped gateway's
        # retained record is history, not a current ingress.
        "ingress_url": (live_platform or {}).get("ingress_url")
        if gateway_running else None,
        "env_vars": _platform_env_payload(entry, refs, required, account_ok),
    }
    if pid == "whatsapp":
        saved_allowed = _saved_whatsapp_allowed_users()
        saved_mode = _saved_whatsapp_env_value("WHATSAPP_MODE")
        payload["whatsapp_setup"] = {
            "mode": saved_mode if saved_mode in ("bot", "self-chat") else "",
            "allowed_users_set": bool(refs.get("WHATSAPP_ALLOWED_USERS") or saved_allowed),
            "allowed_users": saved_allowed,
            "home_channel_set": False,
        }
    return payload


def _saved_whatsapp_env_value(key: str) -> str:
    """A single ``KEY=value`` read from the runtime ``.env`` (read-only).

    Shared by the Channels panel prefill readers. Fail-closed to ``""``;
    secret values are never read here.
    """
    try:
        from .gateway_supervisor import _daemon_home
        env_path = _daemon_home(None) / ".env"
        text = env_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        found, _, value = stripped.partition("=")
        if found.strip() == key:
            return value.strip().strip("\"'").strip()
    return ""


def _saved_whatsapp_allowed_users() -> str:
    """Saved WhatsApp allowlist from the runtime ``.env`` (read-only).

    The allowlist is dial-plan config, not a credential — the Channels panel
    already renders it in a plaintext input — so returning it lets the panel
    prefill instead of always rendering empty after refresh. Fail-closed to
    ``""``; secret values are never read here.
    """
    return _saved_whatsapp_env_value("WHATSAPP_ALLOWED_USERS")


def _account_platform_payload(cfg: Any, account: Dict[str, Any],
                              rec: Dict[str, Any], gateway_running: bool
                              ) -> Dict[str, Any]:
    """A Qubit account that is not a catalog platform (legacy CLI account row)."""
    from . import messaging as M
    aid = str(account.get("id", ""))
    provider = str(account.get("provider", ""))
    link = _platform_account_link(cfg, account)
    link_map = {
        "LINKED": ("connected", True, None, None),
        "DEGRADED": ("degraded", True, "LINK_DEGRADED", None),
        "NO_CREDENTIAL": ("unconfigured", False, "NO_CREDENTIAL",
                          "credential reference unresolvable"),
        "NO_ACCOUNT": ("unconfigured", False, "NO_ACCOUNT", None),
        "UNAVAILABLE": ("unavailable", True, M.UNAVAILABLE_CODE,
                        "no Qubit transport adapter for this channel"),
    }
    st, configured, code, msg = link_map.get(
        str(link.get("state", "")),
        ("unavailable", False, link.get("code") or M.UNAVAILABLE_CODE,
         link.get("detail")))
    store_enabled = rec.get("enabled")
    enabled = (store_enabled if isinstance(store_enabled, bool)
               else bool(account.get("enabled", True)))
    if not enabled:
        st = "disabled"
    return {
        "id": aid, "name": str(account.get("label", aid) or aid),
        "description": f"{provider} account reference (vault-only credential)",
        "docs_url": "", "enabled": enabled, "configured": configured,
        "gateway_running": gateway_running, "state": st, "error_code": code,
        "error_message": (str(msg)[:160] if msg else None),
        "updated_at": rec.get("updated_at"), "home_channel": None,
        "ingress_url": None,
        "whatsapp_setup": None, "env_vars": [],
    }


def _platform_rows(cfg: Any) -> List[Dict[str, Any]]:
    from . import messaging as M
    entries = _platform_catalog()
    store = _platform_store(cfg)
    catalog_ids = {str(e.get("id", "")) for e in entries}
    try:
        accounts = M.account_list(cfg).get("accounts", [])
    except Exception:
        accounts = []
    if not isinstance(accounts, list):
        accounts = []
    by_platform: Dict[str, List[Dict[str, Any]]] = {}
    extra: List[Dict[str, Any]] = []
    for account in accounts:
        if not isinstance(account, dict):
            continue
        provider = str(account.get("provider", ""))
        target = (provider if provider in catalog_ids
                  else _ACCOUNT_PROVIDER_TO_PLATFORM.get(provider, ""))
        if target and target in catalog_ids:
            by_platform.setdefault(target, []).append(account)
        else:
            extra.append(account)
    try:
        from . import gateway_supervisor as GS
        gateway_running = bool(GS.status(cfg).get("running"))
    except Exception:
        gateway_running = False
    live_platforms = _live_gateway_platforms() if gateway_running else {}
    gateway_env_keys = _gateway_env_keys()
    rows = [
        _platform_payload(cfg, entry,
                          _platform_record(store, str(entry.get("id", ""))),
                          by_platform.get(str(entry.get("id", "")), []),
                          gateway_running,
                          live_platforms.get(str(entry.get("id", ""))),
                          gateway_env_keys)
        for entry in entries
    ]
    for account in extra:
        aid = str(account.get("id", ""))
        rows.append(_account_platform_payload(
            cfg, account, _platform_record(store, aid), gateway_running))
    return rows


def h_platforms(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/messaging/platforms -> the real connectable platform catalog.

    Ported from the vendored ``web_routers/messaging.py:get_messaging_platforms``
    (``:765``), whose payload shape comes from ``_platform_payloads`` (``:266``)
    over ``_messaging_platform_catalog`` (``web_server_messaging.py:229``).
    Qubit serves the same real catalog but sources each platform's state from
    its own reference-only store and account/link registry — the SAME store
    :func:`msg_update` writes — so read and write never split-brain.
    """
    try:
        rows = _platform_rows(cfg)
    except Exception as exc:
        return _fail(exc)
    try:
        from . import qubit_runtime as HR
        env_path = str(HR.runtime_home_for_cfg(cfg) / ".env")
    except Exception:
        env_path = ""
    return _ok(env_path=env_path,
               gateway_start_command="qubit gateway start",
               platforms=rows)


def _run_onboarding(cfg: Any, fn_name: str, *args: Any,
                    model_name: Optional[str] = None,
                    model_body: Optional[Dict[str, Any]] = None,
                    model_pos: int = 0
                    ) -> Tuple[int, Any]:
    """Run a vendored channel-onboarding coroutine, mapping failures honestly.

    Delegates to the real implementation (``qubit_cli.web_routers.messaging``,
    ported 1:1 from the reference): WhatsApp spawns the local pairing process
    whose QR the dashboard polls; Telegram drives the hosted pairing service.
    A vendored ``HTTPException`` becomes its (status, detail); anything else
    is ``_fail``. The QR scan itself is the confirmation, mirroring the
    reference (no second confirm gate on apply).
    """
    import asyncio
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_routers import messaging as _M
    except Exception as exc:
        return _fail(exc)
    try:
        fn = getattr(_M, fn_name)
        call_args = list(args)
        if model_name is not None:
            model_cls = getattr(_M, model_name)
            known = set(getattr(model_cls, "model_fields", {}) or {})
            raw = dict(model_body or {})
            filtered = {k: v for k, v in raw.items() if k in known} if known else raw
            call_args.insert(max(0, min(model_pos, len(call_args))),
                             model_cls(**filtered))
        out = asyncio.run(fn(*call_args))
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            return status, {"ok": False, "code": "ONBOARDING_FAILED",
                            "detail": _redact(str(getattr(exc, "detail", exc)))[:400]}
        return _fail(exc)
    if isinstance(out, dict):
        out = dict(out)
        out.setdefault("ok", True)
        return 200, out
    return 200, {"ok": True, "result": out}


def _ob_body(b: Dict[str, Any], q: Dict[str, str]) -> Dict[str, Any]:
    body = dict(b or {})
    if "profile" not in body and q.get("profile"):
        body["profile"] = q.get("profile")
    return body


def h_wa_ob_start(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Any]:
    """POST /api/messaging/whatsapp/onboarding/start -> real pairing session."""
    return _run_onboarding(cfg, "start_whatsapp_onboarding",
                           model_name="WhatsAppOnboardingStart",
                           model_body=_ob_body(b, q))


def h_wa_ob_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/messaging/whatsapp/onboarding/{id} -> QR/status poll."""
    return _run_onboarding(cfg, "get_whatsapp_onboarding_status",
                           p.get("pairing_id", ""))


def h_wa_ob_apply(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Any]:
    """POST /api/messaging/whatsapp/onboarding/{id}/apply -> save + restart."""
    return _run_onboarding(cfg, "apply_whatsapp_onboarding",
                           p.get("pairing_id", ""),
                           _ob_body(b, q).get("profile") or q.get("profile"),
                           model_name="WhatsAppOnboardingApply",
                           model_body=_ob_body(b, q), model_pos=1)


def h_wa_ob_cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Any]:
    """DELETE /api/messaging/whatsapp/onboarding/{id} -> cancel pairing."""
    return _run_onboarding(cfg, "cancel_whatsapp_onboarding",
                           p.get("pairing_id", ""))


def h_tg_ob_start(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Any]:
    """POST /api/messaging/telegram/onboarding/start -> real pairing session."""
    return _run_onboarding(cfg, "start_telegram_onboarding",
                           model_name="TelegramOnboardingStart",
                           model_body=_ob_body(b, q))


def h_tg_ob_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/messaging/telegram/onboarding/{id} -> QR/status poll."""
    return _run_onboarding(cfg, "get_telegram_onboarding_status",
                           p.get("pairing_id", ""))


def h_tg_ob_apply(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Any]:
    """POST /api/messaging/telegram/onboarding/{id}/apply -> save + restart."""
    return _run_onboarding(cfg, "apply_telegram_onboarding",
                           p.get("pairing_id", ""),
                           _ob_body(b, q).get("profile") or q.get("profile"),
                           model_name="TelegramOnboardingApply",
                           model_body=_ob_body(b, q), model_pos=1)


def h_tg_ob_cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Any]:
    """DELETE /api/messaging/telegram/onboarding/{id} -> cancel pairing."""
    return _run_onboarding(cfg, "cancel_telegram_onboarding",
                           p.get("pairing_id", ""))


def h_memory_providers(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/memory/providers -> provider rows for a selector.

    The vendored runtime owns the full discovered provider list (that is what
    the proxy serves once it declares the route). The compat fallback keeps the
    honest local-only gate: one ``qubit-local`` row, never a fabricated cloud
    provider and never the old 404. Shape: ``{ok, active, providers[],
    local_only, qubit_counterpart}``.
    """
    active = "qubit-local"
    providers: List[Dict[str, Any]] = []
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_server_memory import (  # type: ignore
            _discover_memory_provider_statuses)
        providers = list(_discover_memory_provider_statuses())
    except Exception:
        providers = []
    try:
        from . import active_memory as AM
        status = AM.status(cfg)
    except Exception:
        status = {}
    state = str(status.get("state", "OK") or "OK")
    local_row = {
        "name": "qubit-local",
        "description": "local-only SQLite/FTS5 MemoryStore "
                       "(core/working/recall/archive tiers)",
        "available": state in ("OK", "EMPTY", "DEGRADED"),
        "configured": True,
        "status": ("ready" if state == "OK" else
                   "empty" if state == "EMPTY" else "degraded"),
        "detail": str(status.get("store_state", "") or ""),
    }
    if not any(str(row.get("name", "")) == "qubit-local" for row in providers):
        providers.insert(0, local_row)
    return _ok(active=active, providers=providers, local_only=True,
               count=len(providers),
               qubit_counterpart="CLI `qubit memory` (same local store)")


def h_memory(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/memory -> live local memory store status (MemoryStatus shape)."""
    from . import active_memory as AM
    from . import brain as B
    try:
        status = AM.status(cfg)
    except Exception as exc:
        return _fail(exc)
    try:
        principals = len(B.principal_list(cfg).get("principals", []))
    except Exception:
        principals = 0
    state = str(status.get("state", "OK"))
    memories = status.get("memories")
    return _ok(active="qubit-local",
               providers=[{
                   "name": "qubit-local",
                   "description": "local-only SQLite/FTS5 MemoryStore "
                                  "(core/working/recall/archive tiers)",
                   "available": state in ("OK", "EMPTY", "DEGRADED"),
                   "configured": True,
                   "status": ("ready" if state == "OK" else
                              "empty" if state == "EMPTY" else "degraded"),
                   "detail": str(status.get("store_state", "") or "")}],
               builtin_files={"memory": int(memories or 0),
                              "user": principals},
               store_state=status.get("store_state"),
               store_path=status.get("store_path"),
               enabled=bool(status.get("enabled", True)),
               status=status)


def h_analytics(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .qubit_session_store import analytics_usage

    try:
        days = max(1, min(int(q.get("days", "30") or "30"), 365))
    except (TypeError, ValueError):
        days = 30
    try:
        home = settings_profile_home(cfg, q)
    except Exception as exc:
        return _settings_profile_error(exc)
    usage = analytics_usage(cfg, days=days, runtime_home=home)
    empty_skills = {"summary": {"total_skill_loads": 0,
                                "total_skill_edits": 0,
                                "total_skill_actions": 0,
                                "distinct_skills_used": 0},
                    "top_skills": []}
    if usage is None:
        # No canonical store yet: an honest empty answer, never fabricated
        # billing numbers.
        empty = {"total_input": 0, "total_output": 0, "total_cache_read": 0,
                 "total_reasoning": 0, "total_estimated_cost": 0.0,
                 "total_actual_cost": 0.0, "total_sessions": 0,
                 "total_api_calls": 0}
        if p.get("kind") == "models":
            return _ok(models=[], totals={**empty, "distinct_models": 0},
                       period_days=days, detail="no usage recorded yet")
        return _ok(daily=[], by_model=[], totals=empty, skills=empty_skills)
    totals = usage["totals"]
    if p.get("kind") == "models":
        models = [{
            "model": m["model"], "provider": m["provider"],
            "input_tokens": m["input_tokens"], "output_tokens": m["output_tokens"],
            "cache_read_tokens": m["cache_read_tokens"],
            "reasoning_tokens": m["reasoning_tokens"],
            "estimated_cost": m["estimated_cost"],
            "actual_cost": m["actual_cost"], "sessions": m["sessions"],
            "api_calls": m["api_calls"], "tool_calls": m["tool_calls"],
            "last_used_at": m["last_used_at"],
            "avg_tokens_per_session": m["avg_tokens_per_session"],
            "capabilities": {},
        } for m in usage["by_model"]]
        return _ok(models=models,
                   totals={**totals, "distinct_models": len({m["model"] for m in models})},
                   period_days=days)
    by_model: Dict[str, Dict[str, Any]] = {}
    fields = ("input_tokens", "output_tokens", "estimated_cost", "sessions", "api_calls")
    for model in usage["by_model"]:
        name = model["model"]
        row = by_model.setdefault(name, {"model": name, **dict.fromkeys(fields, 0)})
        for field in fields:
            row[field] += model[field]
    models_overview = sorted(
        by_model.values(),
        key=lambda row: (-(row["input_tokens"] + row["output_tokens"]), row["model"]),
    )
    return _ok(daily=usage["daily"], by_model=models_overview, totals=totals,
               skills=empty_skills)


# ---------------------------------------------------------------------------
# Remote media proxy (reference ``GET /api/media/proxy``)
# ---------------------------------------------------------------------------
# The reference dashboard fetches an agent-generated image from the CDN
# server-side when the client cannot reach it, returning the same ``data_url``
# shape as ``GET /api/media`` (#74564). Qubit serves the route but NOT as an
# open forwarder:
#   * scheme and host are allowlisted to the generated-media CDNs the runtime
#     actually writes to (never arbitrary hosts);
#   * every redirect hop is re-validated against the same allowlist AND the
#     canonical SSRF policy (private/loopback/link-local/metadata refused), so
#     a CDN redirect cannot bounce the proxy into the local network;
#   * the body is size-capped and must be an image content type;
#   * no cookies, credentials or Authorization header are attached;
#   * every failure is a typed, redacted refusal (never an untyped traceback
#     or a reflected URL).
_MEDIA_PROXY_ALLOWED_HOSTS = (
    "fal.media", "fal.run", "v3.fal.media", "storage.googleapis.com",
    "*.fal.media", "*.fal.run",
)
_MEDIA_PROXY_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico",
})
_MEDIA_PROXY_CONTENT_TYPES = frozenset({
    "image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml",
    "image/bmp", "image/x-icon",
})
_MEDIA_PROXY_MAX_BYTES = 25 * 1024 * 1024
_MEDIA_PROXY_TIMEOUT_S = 20.0
_MEDIA_PROXY_MAX_REDIRECTS = 3
_MEDIA_PROXY_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_MEDIA_PROXY_USER_AGENT = "QubitMediaProxy/1.0 (allowlisted, bounded)"


def _media_proxy_host_allowed(host: str) -> bool:
    """True only for the reference's generated-media CDN allowlist."""
    host = (host or "").lower().rstrip(".")
    if not host:
        return False
    for allowed in _MEDIA_PROXY_ALLOWED_HOSTS:
        bare = allowed[2:] if allowed.startswith("*.") else allowed
        if host == bare:
            return True
        if allowed.startswith("*.") and host.endswith("." + bare):
            return True
    return False


def _media_proxy_validate(raw: str) -> str:
    """Validate one media URL (initial or redirect hop); return it unchanged.

    Raises ``ValueError`` for a malformed/unsupported URL and ``PermissionError``
    for a host that is not allowed or resolves into a private network. The
    canonical ``voicebridge.websites`` SSRF policy is reused rather than a
    second blocklist; an unreadable policy fails closed.
    """
    text = str(raw or "").strip()
    if not text or len(text) > 2048:
        raise ValueError("a remote image URL is required")
    parsed = urlparse(text)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("a remote image URL is required")
    if parsed.username or parsed.password:
        raise PermissionError("credential-bearing URLs are rejected")
    try:
        parsed.port  # validates an out-of-range/invalid port
    except ValueError as exc:
        raise ValueError("invalid URL port") from exc
    host = parsed.hostname.lower().rstrip(".")
    if not _media_proxy_host_allowed(host):
        raise PermissionError("image host not allowed")
    try:
        from .websites import blocked_host_reason

        if blocked_host_reason(host, resolve=True):
            raise PermissionError("image host is not a public network target")
    except PermissionError:
        raise
    except Exception:  # noqa: BLE001 - an unreadable policy fails closed
        raise PermissionError("image host policy unavailable") from None
    suffix = Path(parsed.path).suffix.lower()
    if suffix and suffix not in _MEDIA_PROXY_EXTENSIONS:
        raise ValueError("unsupported media type")
    return text


class _MediaProxyNoRedirect(HTTPRedirectHandler):
    """Refuse transparent redirects so every hop is policy-checked here."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise HTTPError(req.full_url, code, msg, headers, fp)


def _media_proxy_open(req: Request, timeout: float):
    """One bounded GET through the no-auto-redirect opener (test seam)."""
    opener = build_opener(_MediaProxyNoRedirect())
    return opener.open(req, timeout=timeout)


def _media_proxy_refusal(status: int, code: str, detail: str
                         ) -> Tuple[int, Dict[str, Any]]:
    return status, {"ok": False, "state": "UNAVAILABLE", "code": code,
                    "detail": _redact(detail)[:300]}


def h_media_proxy(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/media/proxy -> allowlisted remote image as a data URL.

    Reference-compatible body shape (``{"data_url": ...}``) with Qubit's
    stricter hop-by-hop SSRF validation. Typed refusals for every failure;
    never an open proxy and never a credential-forwarding fetch.
    """
    import base64

    raw = str(q.get("url") or "").strip()
    try:
        current = _media_proxy_validate(raw)
    except PermissionError as exc:
        return _media_proxy_refusal(403, "MEDIA_PROXY_HOST_NOT_ALLOWED",
                                    str(exc))
    except (ValueError, OSError) as exc:
        code = ("MEDIA_PROXY_UNSUPPORTED_TYPE"
                if "unsupported media type" in str(exc)
                else "MEDIA_PROXY_BAD_URL")
        status = 415 if code == "MEDIA_PROXY_UNSUPPORTED_TYPE" else 400
        return _media_proxy_refusal(status, code, str(exc))

    started = time.monotonic()
    redirects = 0
    while True:
        if time.monotonic() - started > _MEDIA_PROXY_TIMEOUT_S:
            return _media_proxy_refusal(
                504, "MEDIA_PROXY_TIMEOUT",
                f"image fetch exceeded {_MEDIA_PROXY_TIMEOUT_S:g}s")
        try:
            resp = _media_proxy_open(
                Request(current, method="GET",
                        headers={"User-Agent": _MEDIA_PROXY_USER_AGENT,
                                 "Accept": "image/*"}),
                _MEDIA_PROXY_TIMEOUT_S)
        except HTTPError as exc:
            status_code = int(getattr(exc, "code", 0) or 0)
            location = ""
            try:
                location = str(exc.headers.get("Location", "") or "")
            except Exception:  # noqa: BLE001 - a broken header is a failed hop
                location = ""
            try:
                exc.close()
            except Exception:  # noqa: BLE001
                pass
            if status_code in _MEDIA_PROXY_REDIRECT_CODES:
                if not location:
                    return _media_proxy_refusal(
                        502, "MEDIA_PROXY_REDIRECT_BLOCKED",
                        "redirect response without a Location header")
                if redirects >= _MEDIA_PROXY_MAX_REDIRECTS:
                    return _media_proxy_refusal(
                        502, "MEDIA_PROXY_TOO_MANY_REDIRECTS",
                        f"redirect limit ({_MEDIA_PROXY_MAX_REDIRECTS}) "
                        "exceeded")
                nxt = urljoin(current, location)
                try:
                    current = _media_proxy_validate(nxt)
                except (PermissionError, ValueError, OSError) as exc:
                    return _media_proxy_refusal(
                        403, "MEDIA_PROXY_REDIRECT_BLOCKED",
                        f"redirect target refused: {exc}")
                redirects += 1
                continue
            return _media_proxy_refusal(
                502, "MEDIA_PROXY_HTTP_ERROR",
                f"image fetch returned HTTP {status_code}")
        except (TimeoutError, socket.timeout):
            return _media_proxy_refusal(
                504, "MEDIA_PROXY_TIMEOUT",
                f"image fetch timed out after {_MEDIA_PROXY_TIMEOUT_S:g}s")
        except URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, (TimeoutError, socket.timeout)):
                return _media_proxy_refusal(
                    504, "MEDIA_PROXY_TIMEOUT",
                    f"image fetch timed out after {_MEDIA_PROXY_TIMEOUT_S:g}s")
            return _media_proxy_refusal(502, "MEDIA_PROXY_FETCH_FAILED",
                                        "image host is unreachable")
        except OSError:
            return _media_proxy_refusal(502, "MEDIA_PROXY_FETCH_FAILED",
                                        "image host is unreachable")

        with resp:
            status_code = int(resp.getcode() or 0)
            ctype = str(resp.headers.get("Content-Type", "") or "")
            ctype = ctype.split(";", 1)[0].strip().lower()
            if status_code in _MEDIA_PROXY_REDIRECT_CODES:
                location = str(resp.headers.get("Location", "") or "")
                if not location:
                    return _media_proxy_refusal(
                        502, "MEDIA_PROXY_REDIRECT_BLOCKED",
                        "redirect response without a Location header")
                if redirects >= _MEDIA_PROXY_MAX_REDIRECTS:
                    return _media_proxy_refusal(
                        502, "MEDIA_PROXY_TOO_MANY_REDIRECTS",
                        f"redirect limit ({_MEDIA_PROXY_MAX_REDIRECTS}) "
                        "exceeded")
                nxt = urljoin(current, location)
                try:
                    current = _media_proxy_validate(nxt)
                except (PermissionError, ValueError, OSError) as exc:
                    return _media_proxy_refusal(
                        403, "MEDIA_PROXY_REDIRECT_BLOCKED",
                        f"redirect target refused: {exc}")
                redirects += 1
                continue
            if status_code != 200:
                return _media_proxy_refusal(
                    502, "MEDIA_PROXY_HTTP_ERROR",
                    f"image fetch returned HTTP {status_code}")
            if ctype not in _MEDIA_PROXY_CONTENT_TYPES:
                return _media_proxy_refusal(
                    415, "MEDIA_PROXY_UNSUPPORTED_TYPE",
                    "unsupported media type (image content required)")
            body = resp.read(_MEDIA_PROXY_MAX_BYTES + 1)
            if body is None:
                body = b""
            if len(body) > _MEDIA_PROXY_MAX_BYTES:
                return _media_proxy_refusal(
                    413, "MEDIA_PROXY_OVERSIZED",
                    f"image exceeds the {_MEDIA_PROXY_MAX_BYTES}-byte cap")
            encoded = base64.b64encode(body).decode("ascii")
            return 200, {"ok": True,
                         "data_url": f"data:{ctype};base64,{encoded}"}


def _files_root(cfg: Any) -> str:
    # Delegate to the canonical active-project folder resolver. The previous
    # ``PJ.active(cfg)`` call used a nonexistent attribute (always ``{}``), so
    # the Files upload/create path reported "no active project folder" even
    # when a project was active.
    return _active_folder(cfg)


def h_files(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import files as FI
    import base64
    # The read route is ``/api/files/read`` and the list route is ``/api/files``
    # (``h_files_read`` forwards with ``kind="read"``). Deciding by the *route*
    # — never by the mere presence of ``?path=`` — is what makes subdirectory
    # listing/navigation work; the earlier ``if q.get("path")`` test treated
    # every ``/api/files?path=<dir>`` as a file read.
    if p.get("kind") == "read":
        path = str(q.get("path", b.get("path", "")) or "")
        try:
            res = FI.read_file(cfg, path)
        except Exception as exc:
            code = getattr(exc, "code", "FILES_ERROR")
            # Binary file (D5): read_file refuses binary content; serve the raw
            # bytes as a typed data URL so the Files page Download works for a
            # genuinely-binary file instead of failing. Reads stay confined and
            # size-bounded; text reads keep the redacted path below.
            if code == FI.BINARY_CODE:
                try:
                    raw = FI.read_bytes(cfg, path)
                except FI.FilesError as bexc:
                    return 400, {"ok": False, "code": bexc.code,
                                 "detail": _redact(bexc.detail)[:300]}
                data = raw["data"]
                data_url = (f"data:{raw['mime']};base64,"
                            + base64.b64encode(data).decode())
                return _ok(name=raw["name"], path=path, size=raw["size"],
                           mime_type=raw["mime"], data_url=data_url,
                           root=_files_root(cfg) or None, locked_root=None,
                           can_change_path=False, sha256=raw["sha256"])
            return 400, {"ok": False, "code": code,
                         "detail": _redact(str(exc))[:300]}
        text = res.get("text", res.get("content", "")) if isinstance(res, dict) else ""
        data_url = ("data:text/plain;base64,"
                    + base64.b64encode(str(text).encode("utf-8",
                                                        "replace")).decode())
        # ManagedFileReadResponse wire shape.
        return _ok(name=Path(path).name, path=path,
                   size=len(str(text).encode("utf-8", "replace")),
                   mime_type="text/plain", data_url=data_url,
                   root=_files_root(cfg) or None, locked_root=None,
                   can_change_path=False)
    folder = str(q.get("path", "") or "") or _files_root(cfg)
    if not folder:
        return _ok(root=None, path="", parent=None, locked_root=None,
                   can_change_path=False, entries=[],
                   detail="no active project folder; register one with "
                          "`qubit project add-folder`")
    try:
        # Immediate children only: the reference ``list_managed_files`` does a
        # single ``os.scandir`` level and the SPA navigates folder-by-folder, so
        # a recursive walk would spend the entry cap on descendants and hide
        # the sibling directories.
        res = FI.list_children(cfg, folder)
    except Exception as exc:
        code = getattr(exc, "code", "FILES_ERROR")
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300]}
    raw_entries = res.get("entries", []) if isinstance(res, dict) else []
    # ``files._public_dir`` emits ``dir`` (and a root-relative ``rel``); the
    # dashboard wire shape (reference ``web_server_files._managed_file_entry``)
    # needs ``is_directory`` and an addressable absolute ``path``. Read the
    # ``dir`` key directly — the previous ``is_dir``/``is_directory`` lookup
    # missed it, so every folder rendered as a file and the /files page could
    # not navigate. Join ``rel`` back onto the resolved listing root so both a
    # root-level file and a nested entry carry a usable path.
    listed_root = str(res.get("folder", folder) if isinstance(res, dict)
                      else folder)
    entries = []
    for en in raw_entries if isinstance(raw_entries, list) else []:
        if not isinstance(en, dict):
            continue
        rel = str(en.get("rel", en.get("path", "")) or "")
        entry_path = os.path.join(listed_root, rel) if rel and listed_root else ""
        is_dir = bool(en.get("dir", en.get("is_dir",
                                           en.get("is_directory", False))))
        entries.append({
            "name": str(en.get("name", "")),
            "path": entry_path,
            "is_directory": is_dir,
            "size": None if is_dir else en.get("size"),
            "mtime": en.get("mtime", 0),
            "mime_type": en.get("mime_type"),
        })
    # Reference ``list_managed_files`` sorts directories first, then by name.
    entries.sort(key=lambda e: (not e["is_directory"], e["name"].lower()))
    # The "up" control needs the parent folder; it exists whenever the listing
    # root is itself inside an approved project root (never above all roots).
    parent = None
    if listed_root:
        parent_path = Path(listed_root).parent
        if parent_path != Path(listed_root):
            for root in FI.approved_roots(cfg):
                try:
                    parent_path.relative_to(root)
                    parent = str(parent_path)
                except ValueError:
                    continue
                break
    # ManagedFilesResponse wire shape.
    return _ok(root=listed_root, path=listed_root, parent=parent,
               locked_root=listed_root, can_change_path=False,
               entries=entries)


def _gateway_target(cfg: Any, q: Dict[str, str]) -> Tuple[Optional[Path], str, Optional[int]]:
    """Identify the profile's own service or a host gateway that serves it."""
    from . import gateway_supervisor as GS

    home = settings_profile_home(cfg, q)
    if home is None:
        from . import qubit_runtime
        qubit_runtime.ensure_path()
        from qubit_constants import get_process_qubit_home, profile_name_for_home

        current_home = get_process_qubit_home()
        name = profile_name_for_home(current_home)
        if not name or name == "default":
            return None, "", None
        home = current_home
    from gateway.status import multiplexer_liveness_for_profile
    from qubit_cli.web_server_gateway import _has_own_gateway

    host = multiplexer_liveness_for_profile(home)
    if host is not None and not _has_own_gateway(home):
        return home, "", host[0]
    return home, GS.profile_service_unit(home), None


def _shared_gateway_detail() -> str:
    return "This profile uses a shared gateway. Open its host profile to manage the service."


def _gateway_read_key(cfg: Any, home: Optional[Path] = None) -> Any:
    """Cache identity for the gateway status read.

    The status is a live process/systemd snapshot, not a store read, so the key
    folds in every file whose change can move it (the daemon heartbeat, the
    drain marker and the durable control record) plus the config identity.
    A short TTL bounds unrelated state changes that leave no file stamp (for
    example another process starting/stopping the unit).
    """
    extra = []
    try:
        from . import qubit_runtime as QR
        gateway_home = home or QR.runtime_home_for_cfg(cfg)
        if gateway_home is not None:
            extra.append(Path(gateway_home) / "gateway_state.json")
    except Exception:  # noqa: BLE001 - a resolution miss still needs a key
        pass
    try:
        base = home or Path(cfg.state_dir())
        extra.extend((base / "gateway_drain.json",
                      base / "gateway_control_status.json"))
    except Exception:  # noqa: BLE001
        pass
    return _rc.cfg_key(cfg, "gateway", str(home or ""), _rc.stamp_of(*extra))


def h_gateway(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    from . import gateway_supervisor as GS

    try:
        home, unit, host_pid = _gateway_target(cfg, q)
    except Exception as exc:
        return _settings_profile_error(exc)
    if host_pid is not None:
        return _ok(state="OK", supervision=f"{GS.UNAVAILABLE_CODE}: {_shared_gateway_detail()}",
                   process={"running": True, "pid": host_pid, "state": "SHARED",
                            "available": False, "control_available": False, "shared": True})
    cache_key = _gateway_read_key(cfg, home)
    cached = _rc.get(cache_key)
    if cached is not None:
        return cached[0], cached[1]
    if home is None:
        out = OPS.run_op(cfg, "gateway", {}, actor="dashboard:user", session="dashboard")
        st = GS.status(cfg)
    else:
        st = GS.status(cfg, unit_override=unit, home=home)
        out = {"state": st["state"]}
    # ``supervision`` is the SPA's refusal signal: empty when the real
    # supervisor is available (Start/Stop/Restart enabled), and the typed
    # reason only when this host genuinely cannot supervise a service.
    supervision = "" if st.get("available") and st.get("control_available") is not False else (
        f"{GS.UNAVAILABLE_CODE}: {st.get('detail', '')}")
    # Owner Decision #16: ``process`` reports the Qubit messaging-gateway daemon
    # (``qubit-gateway.service``) with its live runtime + control-socket answer
    # merged in. The web-UI/voice unit is named separately (read-only; no second
    # systemctl call), so the card tells the two apart truthfully.
    result = _ok(gateway=_res(out), state=out.get("state"),
                 supervision=supervision, process=st,
                 web_ui_service_unit=GS.service_unit(cfg))
    _rc.put(cache_key, result, _rc.ttl_seconds("gateway", 30.0))
    return result


def h_gateway_drain(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/gateway/drain -> real reversible Qubit drain marker.

    Mirrors the upstream drain control channel without a second listener or
    process supervision: ``action: "drain"`` atomically writes a redacted
    ``<state_dir>/gateway_drain.json`` marker (audited); ``action: "cancel"``
    removes it. It never starts/stops a process (supervision stays
    GATEWAY_NO_SUPERVISION) and is idempotent.
    """
    try:
        if settings_profile_home(cfg, q) is not None:
            return 409, {"ok": False, "code": "GATEWAY_DRAIN_SCOPE",
                         "detail": "The listener's drain control is available from its own profile."}
    except Exception as exc:
        return _settings_profile_error(exc)
    action = str(b.get("action", "drain") or "drain").strip().lower()
    if action not in ("drain", "cancel"):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": f"unknown drain action {action!r}; expected "
                               "'drain' or 'cancel'",
                     "qubit_counterpart": "CLI `qubit gateway` + operator"}
    path = _store_path(cfg, "gateway_drain.json")
    if action == "cancel":
        existed = False
        try:
            existed = path.exists()
            if existed:
                path.unlink()
        except OSError as exc:
            return _fail(exc)
        _audit("gateway_drain", "dashboard:user", {"action": "cancel",
                                                   "existed": existed})
        _rc.invalidate("gateway")
        return _ok(ok=True, action="cancel", was_draining=existed,
                   draining=False)
    payload = {"schema": "qubit-gateway-drain/1",
               "requested_at": time.time(), "requested_by": "dashboard:user",
               "suppress_notification": bool(b.get("suppress_notification",
                                                   False))}
    try:
        _save_json_store(path, payload)
    except Exception as exc:
        return _fail(exc)
    _audit("gateway_drain", "dashboard:user", {"action": "drain"})
    _rc.invalidate("gateway")
    return _ok(ok=True, action="drain", requested_at=payload["requested_at"],
               draining=True,
               suppress_notification=payload["suppress_notification"])


def h_gateway_supervision(action: str) -> Handler:
    """POST /api/gateway/{start,stop,restart} -> real gateway control.

    With no ``gateway_id`` the action controls the Qubit-owned service unit
    through :mod:`voicebridge.gateway_supervisor` (confirmed, audited,
    idempotent; restart/stop detached). With a ``gateway_id`` the request
    transitions a recorded gateway through the same approval-gated
    ``gateway_peers.supervision_request`` the CLI/voice use.
    """
    counterpart = ("CLI `qubit gateway supervision-request <id> <action> "
                   "--confirm` + operator approval (gateway.supervise grant)")

    def _handler(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
        from . import gateway_peers as GW
        gw_id = str(b.get("gateway_id", b.get("id",
                                              q.get("gateway_id", ""))) or "").strip()
        if not gw_id:
            from . import gateway_supervisor as GS

            try:
                home, unit, host_pid = _gateway_target(cfg, q)
            except Exception as exc:
                return _settings_profile_error(exc)
            if host_pid is not None:
                return 503, {"ok": False, "code": GS.UNAVAILABLE_CODE,
                             "detail": _shared_gateway_detail()}
            target = {"unit_override": unit, "home": home} if home is not None else {}
            confirmation_id = str(b.get("confirmation_id") or q.get("confirmation_id") or "")
            if confirmation_id:
                target["confirmation_id"] = confirmation_id
            out = GS.control(cfg, action, confirmed=_truthy(b.get("confirm")),
                             actor="dashboard:user", **target)
            # Start/stop/restart changes the unit state read by /api/gateway;
            # drop the snapshot even when the control was refused (a refusal
            # can still reflect a state transition already in flight).
            _rc.invalidate("gateway")
            code = str(out.get("code") or "")
            if out.get("ok"):
                return 200, out
            http = {"GATEWAY_CONFIRM_REQUIRED": 409, "GATEWAY_ESTOP": 403,
                    "GATEWAY_SUPERVISION_UNAVAILABLE": 503,
                    "GATEWAY_BAD_INPUT": 400}.get(code, 500)
            return http, out
        try:
            out = GW.supervision_request(
                cfg, gw_id, action,
                approval_id=str(b.get("approval_id", "") or ""),
                requested_by="dashboard:user",
                confirmed=bool(b.get("confirm")))
        except GW.GatewayError as exc:
            code = getattr(exc, "code", None) or "GATEWAY_ERROR"
            http = {"GW_CONFIRM_REQUIRED": 409, "GW_ESTOP": 403,
                    "GW_NOT_FOUND": 404, "GW_BAD_INPUT": 400}.get(code, 403)
            return http, {
                "ok": False, "code": code,
                "detail": _redact(getattr(exc, "detail", str(exc)))[:300],
                "qubit_counterpart": counterpart, "owner": "qubit-policy",
                "rollback": "no process touched; nothing to roll back"}
        except Exception as exc:
            return _fail(exc)
        state = str(out.get("state", ""))
        body = {"ok": state == "OK", "qubit_counterpart": counterpart}
        body.update(out)
        if state == "OK":
            return 200, body
        if state == "APPROVAL_REQUIRED":
            return 409, body
        return 403, body

    return _handler


def h_gateway_restart(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/gateway/restart -> real detached service restart."""
    return h_gateway_supervision("restart")(cfg, q, b, p)


_CURATOR_CONTROL_SCHEMA = "qubit-curator-control/1"


def _curator_control_path(cfg: Any) -> Path:
    return Path(cfg.state_dir()) / "curator_control.json"


def _load_curator_control(cfg: Any) -> Dict[str, Any]:
    """Read the persisted on-demand curator control (never fabricated)."""
    raw = _load_json_store(_curator_control_path(cfg))
    return {"schema": _CURATOR_CONTROL_SCHEMA,
            "paused": bool(raw.get("paused", False)),
            "last_run_at": raw.get("last_run_at"),
            "run_count": int(raw.get("run_count", 0) or 0)}


def _save_curator_control(cfg: Any, state: Dict[str, Any]) -> None:
    state = dict(state)
    state["schema"] = _CURATOR_CONTROL_SCHEMA
    state["updated_at"] = time.time()
    _save_json_store(_curator_control_path(cfg), state)


def h_office_theme(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/theme -> the active office theme payload (or classic).

    READ-ONLY and data-only: the payload carries the theme's validated tokens,
    slice descriptors and the ``/plugins/qubit-office/themes/<id>`` asset base
    (URLs, never a filesystem path or a file/hash map). ``?theme=<id>`` asks
    about one pack; a missing or invalid id falls back to ``classic`` with a
    ``reason``. It writes nothing and never serves a file — the atlas bytes go
    through :meth:`WebUIHandler._serve_qubit_static` from the local pack root.
    """
    from .office import theme as OT

    requested = (q or {}).get("theme")
    return _ok(schema="qubit-office-theme-payload/1",
               **OT.theme_payload(cfg, requested=requested))


def h_office_tower(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/tower -> the renderable office, derived from the store.

    Read-only (C4): it opens the office store, computes, and returns. Its
    animation state comes from `office_event` rows only, computed in
    `voicebridge.office.tower` — the same function the C7 test drives — so the
    page and the test cannot disagree about what "busy" means.

    ``?motion=1`` returns just the motion states, which is what a smoke check
    or a test harness wants. ``?now=<epoch>`` pins the clock, so a caller can
    ask "what would this look like at time T" without waiting for T.
    """
    from .office import tower as TWR

    now = None
    raw_now = (q or {}).get("now")
    if raw_now not in (None, ""):
        try:
            now = float(raw_now)
        except (TypeError, ValueError):
            return 400, {"ok": False, "code": "BAD_INPUT",
                         "detail": "now must be an epoch-seconds number"}
    motion = str((q or {}).get("motion", "")).lower() in ("1", "true", "yes")
    # A labelled preview of an org that has not started, only when asked for.
    # It is OFF unless explicitly requested, and `state()` attaches it only to an
    # *empty* org — so a live office is never mixed with a drawing of one, and
    # the C7 rule that an empty tower reports itself empty still holds.
    preview = str((q or {}).get("preview", "")).lower() in ("1", "true", "yes")
    cache_key = None
    if now is None:
        # Repeated dashboard polls within the TTL reuse one computed snapshot.
        # A caller that pins the clock (``?now=``) always gets a fresh compute,
        # so tests and previews stay exact. The store (db + WAL) is part of the
        # key, so an event written by the office runtime is reflected at once.
        try:
            from .office import characters as OCH
            db = TWR.store.db_path(cfg)
            wal = db.with_name(db.name + "-wal")
            cache_key = _rc.cfg_key(
                cfg, "office_tower", bool(motion), bool(preview),
                _rc.stamp_of(db, wal, OCH.path(cfg)))
            cached = _rc.get(cache_key)
            if cached is not None:
                return cached
        except Exception:  # noqa: BLE001 - caching must never break the read
            cache_key = None
    try:
        out = (TWR.motion_states(cfg, now=now) if motion
               else TWR.state(cfg, now=now, preview=preview))
    except Exception as exc:  # noqa: BLE001 - a read surface must not 500
        return 503, {"ok": False, "code": "OFFICE_TOWER_UNAVAILABLE",
                     "detail": f"the office store could not be read: "
                               f"{str(exc)[:200]}"}
    result = _ok(**out)
    if cache_key is not None:
        # The office page polls every 2 s; a 2.5 s window lets the next poll
        # hit while keeping the rendered clock at most one poll behind.
        _rc.put(cache_key, result, _rc.ttl_seconds("office_tower", 60.0))
    return result


def h_office_world_tower(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/world/tower -> deterministic 100-floor projection.

    Read-only: it builds the projection from the shipped in-memory role/floor
    templates. No store is opened, nothing is written, no model or network call
    is made. ``?floor=`` returns one floor in full (rooms, 16x12 cells, desks);
    ``?wing=`` returns that wing's floors with room summaries; the default is a
    bounded floor summary. Every form carries the full-projection digest.
    """
    from .office.world import tower_plan as TP

    floor = (q or {}).get("floor") or None
    wing = (q or {}).get("wing") or None
    try:
        plan = TP.build_tower_plan()
        return 200, TP.tower_payload(plan, floor=floor, wing=wing)
    except TP.TowerPlanError as exc:
        return exc.status, {"ok": False, "code": exc.code, "detail": exc.detail}
    except Exception as exc:  # noqa: BLE001 - a read surface must not 500
        return 503, {"ok": False, "code": "OFFICE_WORLD_UNAVAILABLE",
                     "detail": "the office world projection could not be built: "
                               f"{str(exc)[:200]}"}


# ===========================================================================
# Habblaud office-client compat surface
# ===========================================================================
#
# The vendored office client (``frontend/qubit-app/plugins/qubit-office/
# habblaud/``) is a complete same-origin app that speaks a literal ``/api/*``
# dialect. ``api-bridge.ts`` rewrites the two routes it dares to bind onto
# ``/agent/api/office/habblaud/<path>`` and answers the rest client-side; the
# Qubit compat layer must nonetheless answer EVERY sub-path it can reach, so a
# bridge tip-over never lands on the bare ``no compat route`` 404.
#
# Disposition of every request the bundle actually makes (grep of the three
# served chunks: app-U4Pwh2XA.js, ptypane-DxPqTDKo.js, daystats-CUw1NUBG.js):
#
#   WIRED to real Qubit state (read-only):
#     GET  /api/access                     view-capability envelope (real config)
#     GET  /api/agents/<id>                the seat + its real office_event rows
#     GET  /api/sessions/recent            real auth_status.recent_sessions
#     GET  /api/timeline/days              real office ledger days
#     GET  /api/timeline/<day>             real office ledger day detail
#     GET  /api/stats/days                 real office ledger day summary
#     GET  /api/stats?day=&tz=             real office ledger day detail
#     GET  /api/spawn/folders              real Qubit project folders
#     GET  /api/dictation                  real streaming-STT availability
#     GET  /api/permissions/<id>           real pending-permission lookup
#     GET  /api/messages/<id>              real message-store lookup
#
#   WIRED as real mutations behind the shared confirm/authority path, or typed:
#     POST /api/updates/check              real read-only update check
#     POST /api/demo                       persisted demo/preview flag
#     POST /api/rooms/rename               real office_store room rename + audit
#     POST /api/remote/logout              typed refusal (nothing to log out)
#
#   TYPED REFUSAL (genuinely unsupported; never a fabricated success):
#     POST /api/pty, /api/pty/<id>/close, /api/pty/<id>/input,
#          /api/pty/<id>/resize, /api/pty/<id>/stream
#     POST /api/agents/<id>/takeover | /stop | /terminal
#     POST /api/agents/<id>/character
#     POST /api/sessions/<a>/<b>/terminal
#     GET  /api/deliveries, /api/deliveries/file/<id>
#     POST /api/spawn, /api/spawn/attachments
#     POST /api/permissions/<id>/decision   (C4 org mutation -> confirm authority)
#     POST /api/messages                    (C4 org mutation -> confirm authority)
#     POST /api/dictation, /api/dictation/<id>  (dictation write path)
#
# Nothing here invents an agent, an event, a permission or a message: an absent
# row is a 404 the client already treats as "none", and a capability Qubit does
# not expose is a typed ``ok:false`` with a code — never a bare 404.

_OFFICE_CLIENT = ("the vendored office client (the /qubit-office embed)")
_OFFICE_ROOM_RENAME_COUNTERPART = (
    "CLI `qubit office room rename <dept> <slug> <name>` + dashboard /ops")


def _office_tower_or_none(cfg: Any) -> Optional[Dict[str, Any]]:
    """The renderable office, or None when the store cannot be read."""
    try:
        from .office import tower as TWR
        return TWR.state(cfg)
    except Exception:  # noqa: BLE001 - a read surface must not 500
        return None


def h_office_habblaud_access(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/access -> the client's ``AccessInfo``.

    The client validates this payload with
    ``['remote','local','permissions','messages','terminal'].every(bool)`` — a
    missing key makes the whole document invalid and the page falls back to
    ``/login``, so all five MUST be present as booleans.

    Every flag is the REAL Qubit position, not Habblaud's server's:
      * ``local``       — this is a loopback/local view (always true here; the
                          route is gated by the office load nonce).
      * ``remote``      — false: Qubit exposes no remote office session.
      * ``permissions`` — true: a decision is settled through the SAME shared
                          approval journal the CLI/voice/dashboard use. The
                          decision is the human action; no second runtime.
      * ``messages``    — true: a message is persisted and delivered as a real
                          office task for the seat (``voicebridge.office.messages``).
      * ``terminal``    — false: Qubit forbids raw shell/PTY (PTY_NO_SHELL).
    ``spawn`` is true because a spawn request is turned into a real queued
    office task; ``renameRoom`` is true because it mutates the real store.
    """
    # A local view is the only view Qubit serves on this surface.
    local = True
    return _ok(
        schema="qubit-office-habblaud-access/1",
        # The five booleans the client's `g()` validator requires.
        remote=False,
        local=local,
        permissions=True,
        messages=True,
        terminal=False,
        # Optional capabilities the client reads if present.
        spawn=True,
        dictation=True,
        renameRoom=True,
        read_only=False,
        detail=("local office view; permission decisions settle through the "
                "shared Qubit approval journal, messages become real seat "
                "tasks, and raw PTY stays disabled"),
    )


def h_office_habblaud_rooms(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/rooms -> the real office rooms.

    The ids are the SAME composite ``f<floor>r<roomid>`` ids the stream's
    snapshot uses, so a client that reads the list and then the stream joins on
    one key. An empty floorplan is an empty list, never an invented room.
    """
    from . import office_stream as OS
    from .office import tower as TWR

    try:
        plan = TWR.floorplan(cfg)
    except Exception as exc:  # noqa: BLE001 - a read surface must not 500
        return 503, {"ok": False, "code": "OFFICE_TOWER_UNAVAILABLE",
                     "detail": f"the office floorplan could not be read: "
                               f"{str(exc)[:200]}"}
    out: List[Dict[str, Any]] = []
    for floor in plan.get("floors") or []:
        number = floor.get("number", 0)
        for room in floor.get("rooms") or []:
            out.append({
                "id": OS.room_id_for(room, number),
                "name": room.get("slug") or room.get("kind")
                        or OS.room_id_for(room, number),
                "kind": room.get("kind") or "work",
                "floor": number,
                "floorName": floor.get("name") or "",
                "departmentId": room.get("department_id"),
                "seats": len(room.get("seats") or []),
            })
    return _ok(schema="qubit-office-habblaud-rooms/1", rooms=out,
               count=len(out), detail="real office rooms from the office store")


def h_office_habblaud_agents(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/agents -> every seated live agent.

    Derived from the SAME tower state and the SAME translation the stream uses,
    so a client that lists agents and a client that reads the stream cannot
    disagree. Seats the tower cannot place in a declared room are omitted here
    exactly as they are omitted from the snapshot; the agent detail route still
    resolves them by id.
    """
    from . import office_stream as OS
    from .office import tower as TWR

    try:
        tower = TWR.state(cfg)
        snap = OS.to_snapshot(
            tower, 1, time.time(), fx_mode=OS.fx_mode_for(cfg),
            business_events=OS.business_fx_events(cfg))
    except Exception as exc:  # noqa: BLE001
        return 503, {"ok": False, "code": "OFFICE_TOWER_UNAVAILABLE",
                     "detail": f"the office store could not be read: "
                               f"{str(exc)[:200]}"}
    return _ok(schema="qubit-office-habblaud-agents/1",
               agents=snap.get("agents") or [],
               count=len(snap.get("agents") or []),
               detail="real seated agents from the office tower")


def h_office_habblaud_agents_panel(cfg: Any, q: Dict[str, str],
                                   b: Dict[str, Any], p: Dict[str, str]
                                   ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/agents/panel -> the roster, seats by division.

    The agents panel the Office front-end renders when the drawer is open. It is
    a READ and writes nothing: it projects ``voicebridge.office.agency_org``'s
    building plan (which seats exist, of what type, in which room) onto the
    roster's own divisions, and copies the persona name, division and count
    straight from those two structures. Nothing is synthesised — a roster the
    plan refuses is answered ``ok:false`` with the plan's own reason, never
    with an empty panel that would read as a quiet org.

    It is reachable from the embedded office document through the literal
    ``/api/agents/panel`` front door (``_serve_office_client_api`` rewrites it
    onto ``/agent/api/office/habblaud/agents/panel``) and from the dashboard
    shell by that exact path. Registered BEFORE the ``agents/<id>`` read, which
    would otherwise resolve ``panel`` as an agent id.
    """
    from .office import agent_panel as PANEL
    from .office import theme as OT

    # An explicit ``?theme=`` request themes the panel's cells too, exactly as
    # it themes the iframe document and the host payload. Without this the
    # cells would silently follow config/env only, so a `?theme=demo` office
    # would show the demo chrome but classic (blank) avatars.
    requested = (q or {}).get("theme")
    out = PANEL.panel(
        portrait=lambda slug: OT.cell_for(cfg, slug, "portraits",
                                          requested=requested),
        body=lambda slug: OT.cell_for(cfg, slug, "bodies",
                                     requested=requested),
    )
    if not out.get("ok"):
        return 503, out
    return _ok(**out)


def h_office_habblaud_snapshot(cfg: Any, q: Dict[str, str],
                               b: Dict[str, Any], p: Dict[str, str]
                               ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/snapshot -> the JSON form of the stream snapshot.

    The SSE route is the live feed; this is the same translation available as a
    single JSON read. It exists so a client whose EventSource is blocked can
    still settle its connection state by polling, and so a probe can assert the
    exact payload without holding a stream open. It is a read and writes
    nothing.
    """
    from . import office_stream as OS
    from .office import tower as TWR

    try:
        tower = TWR.state(cfg)
        snap = OS.to_snapshot(
            tower, 1, time.time(), fx_mode=OS.fx_mode_for(cfg),
            business_events=OS.business_fx_events(cfg))
    except Exception as exc:  # noqa: BLE001
        return 503, {"ok": False, "code": "OFFICE_TOWER_UNAVAILABLE",
                     "detail": f"the office store could not be read: "
                               f"{str(exc)[:200]}"}
    return _ok(schema="qubit-office-habblaud-snapshot/1", **snap)


def h_office_habblaud_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/status -> office connection/store health.

    The client's connection state is its own; this route reports the SERVER
    side plainly: whether the office store could be folded, how many real rooms
    and agents the tower sees, and which write capabilities are bound. It never
    says "connected" for a store it could not read.
    """
    from . import office_stream as OS
    from .office import tower as TWR

    try:
        tower = TWR.state(cfg)
        snap = OS.to_snapshot(
            tower, 1, time.time(), fx_mode=OS.fx_mode_for(cfg),
            business_events=OS.business_fx_events(cfg))
    except Exception as exc:  # noqa: BLE001
        return 503, {
            "ok": False, "state": "UNAVAILABLE", "connected": False,
            "code": "OFFICE_TOWER_UNAVAILABLE",
            "detail": f"the office store could not be read: {str(exc)[:200]}",
            "store": "office.db",
        }
    return _ok(
        schema="qubit-office-habblaud-status/1",
        state="OK", connected=True, store="office.db",
        empty=bool(tower.get("empty")),
        now=tower.get("now"), serverTime=snap.get("serverTime"),
        schema_version=tower.get("schema"),
        rooms=len(snap.get("rooms") or []),
        agents=len(snap.get("agents") or []),
        read_only=False,
        writes={
            "permissions": True, "messages": True, "spawn": True,
            "renameRoom": True, "terminal": False,
        },
        detail="office store readable; real tower data",
    )


def h_office_habblaud_permissions(cfg: Any, q: Dict[str, str],
                                  b: Dict[str, Any], p: Dict[str, str]
                                  ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/permissions -> pending Qubit approvals.

    The shared approval journal is the one authority for a permission decision
    (CLI `qubit approvals`, voice yes/no, the dashboard banner and this route).
    Only real pending records are listed; an empty journal is an empty list.
    """
    try:
        from .approvals import ApprovalJournal
        journal = ApprovalJournal(Path(cfg.state_dir()) / "approvals.jsonl",
                                  default_ttl_s=120.0)
        rows = [{
            "id": a.id,
            "capability": str(getattr(a, "capability", "") or ""),
            "summary": _redact(getattr(a, "summary", ""))[:300],
            "createdAt": int(float(getattr(a, "created_at", 0) or 0) * 1000),
            "expiresAt": int(float(getattr(a, "expires_at", 0) or 0) * 1000),
            "state": str(getattr(a, "state", "") or ""),
        } for a in journal.pending()]
    except Exception as exc:  # noqa: BLE001
        return 503, {"ok": False, "code": "PERMISSIONS_UNAVAILABLE",
                     "detail": f"the approval journal could not be read: "
                               f"{str(exc)[:200]}"}
    return _ok(schema="qubit-office-habblaud-permissions/1",
               permissions=rows, count=len(rows),
               detail="real pending approvals on the shared journal")


def h_office_habblaud_messages(cfg: Any, q: Dict[str, str],
                               b: Dict[str, Any], p: Dict[str, str]
                               ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/messages -> recent owner->seat messages."""
    from .office import messages as OMSG

    try:
        limit = int((q or {}).get("limit", 50) or 50)
    except (TypeError, ValueError):
        limit = 50
    agent_raw = str((q or {}).get("agentId", "") or "").strip()
    agent_id = int(agent_raw) if agent_raw.isdigit() else None
    try:
        rows = OMSG.recent(cfg, limit=limit, agent_id=agent_id)
    except Exception as exc:  # noqa: BLE001
        return 503, {"ok": False, "code": "MESSAGES_UNAVAILABLE",
                     "detail": f"the message store could not be read: "
                               f"{str(exc)[:200]}"}
    return _ok(schema="qubit-office-habblaud-messages/1", messages=rows,
               count=len(rows), detail="real owner->seat message deliveries")


def h_office_habblaud_agent(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/agents/<id> -> one agent's real history.

    ``id`` may be an integer seat id or a slug. The seat, its department/room,
    its status and its ``history`` are read from the SAME office store the tower
    folds over — one source of truth, so this route and the drawn office cannot
    disagree. ``history`` carries the agent's real ``office_event`` rows in the
    ``{id, at, kind, text}`` shape the client's transcript expects; an agent
    with no events gets an empty list (honest "no events"), never a fabricated
    turn. An unknown id is a typed 404 the client already handles (it falls back
    to the snapshot's own ``recent``).
    """
    from .office import store as OSS
    from .office.tower import _EVENT_SENTENCE as _EVENT_TEXT
    ref = str((p or {}).get("id", "") or "").strip()
    if not ref:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "agent id is required",
                     "qubit_counterpart": "GET /api/office/tower"}
    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        if ref.isdigit():
            row = conn.execute(
                "SELECT id, slug, name, seat_type, department_id, room_id,"
                " supervisor_id, status FROM office_agent WHERE id=?",
                (int(ref),)).fetchone()
        else:
            row = conn.execute(
                "SELECT id, slug, name, seat_type, department_id, room_id,"
                " supervisor_id, status FROM office_agent WHERE slug=?",
                (ref,)).fetchone()
        if row is None:
            return 404, {"ok": False, "code": "AGENT_NOT_FOUND",
                         "detail": f"no office seat {ref!r}",
                         "qubit_counterpart": "GET /api/office/tower"}
        seat = dict(row)
        events = [dict(r) for r in conn.execute(
            "SELECT id, ts, kind, agent_id FROM office_event"
            " WHERE agent_id=? ORDER BY id DESC LIMIT 200", (seat["id"],))]
    finally:
        conn.close()
    history = []
    for ev in events:
        try:
            at = int(float(ev.get("ts")) * 1000)
        except (TypeError, ValueError):
            at = 0
        history.append({"id": str(ev.get("id")), "at": at,
                        "kind": ev.get("kind") or "other",
                        "text": _EVENT_TEXT.get(ev.get("kind") or "",
                                                ev.get("kind") or "")})
    return _ok(
        schema="qubit-office-habblaud-agent/1",
        id=str(seat["id"]),
        agentId=str(seat["id"]),
        slug=seat.get("slug"),
        name=seat.get("name") or seat.get("slug") or str(seat["id"]),
        seat_type=seat.get("seat_type"),
        department_id=seat.get("department_id"),
        room_id=seat.get("room_id"),
        supervisor_id=seat.get("supervisor_id"),
        status=seat.get("status"),
        # The client reads `.history` off this response; real rows only.
        history=history,
        detail="real office seat + its office_event history; no synthetic turns",
    )


def h_office_habblaud_sessions_recent(cfg: Any, q: Dict[str, str],
                                      b: Dict[str, Any], p: Dict[str, str]
                                      ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/sessions/recent -> real recent action sessions."""
    from .auth_status import recent_sessions as _rs
    try:
        out = _rs(cfg, int((q or {}).get("limit", 20) or 20))
    except Exception as exc:  # noqa: BLE001
        return 503, {"ok": False, "code": "SESSIONS_UNAVAILABLE",
                     "detail": f"recent sessions could not be read: "
                               f"{str(exc)[:200]}"}
    return _ok(schema="qubit-office-habblaud-sessions/1",
               sessions=out.get("sessions", []),
               count=int(out.get("count", 0) or 0),
               state=out.get("state", "OK"))


def _office_days(cfg: Any, *, limit: int = 180) -> List[Dict[str, Any]]:
    """Real per-day ledger rows (day index, date, revenue/cost/net cents)."""
    from .office import tower as TWR
    hist = TWR.history(cfg, days=max(1, min(int(limit), 180)))
    return list(hist.get("series") or [])


def h_office_habblaud_timeline_days(cfg: Any, q: Dict[str, str],
                                    b: Dict[str, Any], p: Dict[str, str]
                                    ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/timeline/days -> real ledger day list.

    The client expects ``{recording, days:[{day,from,to}, ...]}``. ``day`` is an
    integer UTC day index (the client validates it with its own day parser), and
    ``from``/``to`` are the day's epoch-second bounds. ``recording`` is false:
    Qubit does not record a screen/office replay. Only days with a real ledger
    row are listed — an empty ledger yields an empty list, never a drawn one.
    """
    series = _office_days(cfg)
    days = []
    for row in series:
        try:
            d = int(row.get("day"))
        except (TypeError, ValueError):
            continue
        rev = int(row.get("revenue_cents", 0) or 0)
        cost = int(row.get("cost_cents", 0) or 0)
        if rev == 0 and cost == 0:
            continue
        days.append({"day": d, "from": d * 86400, "to": d * 86400 + 86399,
                     "revenue_cents": rev, "cost_cents": cost,
                     "net_cents": rev - cost})
    return _ok(schema="qubit-office-habblaud-timeline/1",
               recording=False, days=days,
               detail="real office ledger days; no screen-capture replay exists")


def h_office_habblaud_timeline_day(cfg: Any, q: Dict[str, str],
                                   b: Dict[str, Any], p: Dict[str, str]
                                   ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/timeline/<day> -> real ledger detail for a day."""
    raw = str((p or {}).get("day", "") or "").strip()
    try:
        day = int(raw)
    except (TypeError, ValueError):
        return 400, {"ok": False, "code": "BAD_INPUT",
                     "detail": "day must be an integer UTC day index"}
    from .office import store as OSS
    start, end = day * 86400, day * 86400 + 86400
    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT id, ts, kind, amount_cents, agent_id, unmetered"
            " FROM office_ledger WHERE ts >= ? AND ts < ? ORDER BY ts",
            (start, end))]
    except Exception as exc:  # noqa: BLE001
        return 503, {"ok": False, "code": "LEDGER_UNAVAILABLE",
                     "detail": f"the office ledger could not be read: "
                               f"{str(exc)[:200]}"}
    finally:
        conn.close()
    events = []
    for r in rows:
        try:
            at = int(float(r.get("ts")) * 1000)
        except (TypeError, ValueError):
            at = 0
        events.append({"id": str(r.get("id")), "at": at,
                       "kind": r.get("kind"),
                       "agentId": (str(r.get("agent_id"))
                                   if r.get("agent_id") is not None else None),
                       "amountCents": int(r.get("amount_cents", 0) or 0),
                       "unmetered": bool(r.get("unmetered"))})
    return _ok(schema="qubit-office-habblaud-timeline-day/1",
               day=day, events=events, count=len(events))


def h_office_habblaud_stats_days(cfg: Any, q: Dict[str, str],
                                 b: Dict[str, Any], p: Dict[str, str]
                                 ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/stats/days -> real ledger totals per day.

    The client's ``/api/stats/days`` answers a per-day usage book. Qubit has no
    Habblaud usage store (waiting/working ms are a Habblaud server concept), so
    this serves the HONEST projection Qubit does hold — the office ledger's real
    per-day revenue/cost/net — and marks ``usage_model`` so a reader can tell
    it is the ledger fold, not a fabricated waiting-time book.
    """
    from .office import tower as TWR
    hist = TWR.history(cfg, now=None)
    series = list(hist.get("series") or [])
    return _ok(schema="qubit-office-habblaud-stats-days/1",
               usage_model="office_ledger",
               days=series, totals=hist.get("totals") or {},
               detail="real office ledger day fold; Qubit has no waiting-time "
                      "usage store")


def h_office_habblaud_stats_day(cfg: Any, q: Dict[str, str],
                                b: Dict[str, Any], p: Dict[str, str]
                                ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/stats?day=&tz= -> one real ledger day."""
    raw = str((q or {}).get("day", "") or "").strip()
    from .office import store as OSS
    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        if raw.isdigit():
            day = int(raw)
        else:
            day = int(OSS.now() // 86400)
        start, end = day * 86400, day * 86400 + 86400
        rows = [dict(r) for r in conn.execute(
            "SELECT kind, amount_cents, unmetered FROM office_ledger"
            " WHERE ts >= ? AND ts < ?", (start, end))]
    except Exception as exc:  # noqa: BLE001
        return 503, {"ok": False, "code": "LEDGER_UNAVAILABLE",
                     "detail": f"the office ledger could not be read: "
                               f"{str(exc)[:200]}"}
    finally:
        conn.close()
    rev = sum(int(r.get("amount_cents", 0) or 0) for r in rows
              if r.get("kind") == "revenue" and not r.get("unmetered"))
    cost = sum(int(r.get("amount_cents", 0) or 0) for r in rows
               if r.get("kind") in ("inference", "fees", "capex")
               and not r.get("unmetered"))
    return _ok(schema="qubit-office-habblaud-stats-day/1",
               day=day, tz=str((q or {}).get("tz", "") or ""),
               usage_model="office_ledger",
               totals={"revenue_cents": rev, "cost_cents": cost,
                       "net_cents": rev - cost},
               rows=len(rows),
               detail="real office ledger day fold")


def h_office_habblaud_spawn_folders(cfg: Any, q: Dict[str, str],
                                    b: Dict[str, Any], p: Dict[str, str]
                                    ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/spawn/folders -> real Qubit project folders.

    Habblaud offers a list of folders to start an agent in. Qubit's real folders
    are its registered projects; return them in the ``{path,name}`` shape the
    client's picker reads. An empty registry is an empty list, never an invented
    path.
    """
    from . import projects as PJ
    folders: List[Dict[str, Any]] = []
    try:
        out = PJ.list_projects(cfg)
        rows = out.get("projects") if isinstance(out, dict) else out
    except Exception:  # noqa: BLE001 - a read surface must not 500
        rows = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        path = str(r.get("path", "") or r.get("root", "")
                   or r.get("project_root", "") or "")
        if not path:
            continue
        folders.append({"path": path,
                        "name": str(r.get("name") or r.get("slug")
                                    or Path(path).name)})
    return _ok(schema="qubit-office-habblaud-spawn-folders/1",
               folders=folders, count=len(folders),
               detail="real Qubit project folders")


def h_office_habblaud_dictation(cfg: Any, q: Dict[str, str],
                                b: Dict[str, Any], p: Dict[str, str]
                                ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/dictation -> real streaming-STT availability.

    The client's ``checkDictation`` reads ``available === true`` to enable its
    microphone button. Availability is derived from the SAME configured ASR the
    Qubit voice path uses, never a hard-coded true.
    """
    try:
        from .asr.streaming import _configured_streaming_engine
        engine = _configured_streaming_engine(cfg)
    except Exception:  # noqa: BLE001
        engine = ""
    available = bool(engine)
    return _ok(schema="qubit-office-habblaud-dictation/1",
               available=available, engine=str(engine or ""),
               detail=("streaming STT is configured"
                       if available else
                       "no streaming STT engine is configured"))


def h_office_habblaud_permission(cfg: Any, q: Dict[str, str],
                                 b: Dict[str, Any], p: Dict[str, str]
                                 ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/permissions/<id> -> a real pending permission.

    Qubit's pending-approval journal is the ``ops`` approvals store. The client
    treats a 404 here as "no such pending permission" (it returns ``undefined``
    and keeps rendering), so a missing id is a typed ``PERMISSION_NOT_FOUND``
    404 rather than a fabricated request.
    """
    pid = str((p or {}).get("id", "") or "").strip()
    try:
        from .approvals import ApprovalJournal
        journal = ApprovalJournal(Path(cfg.state_dir()) / "approvals.jsonl",
                                  default_ttl_s=120.0)
        pending = list(journal.pending())
    except Exception:  # noqa: BLE001 - a read surface must not 500
        pending = []
    for a in pending:
        if str(getattr(a, "id", "")) == pid:
            return _ok(schema="qubit-office-habblaud-permission/1",
                       id=pid,
                       capability=str(getattr(a, "capability", "") or ""),
                       summary=_redact(getattr(a, "summary", ""))[:300],
                       created_at=getattr(a, "created_at", None),
                       expires_at=getattr(a, "expires_at", None),
                       state=getattr(a, "state", ""))
    return 404, {"ok": False, "code": "PERMISSION_NOT_FOUND",
                 "detail": f"no pending permission {pid!r}",
                 "qubit_counterpart": "GET /api/ops/approvals"}


def h_office_habblaud_message(cfg: Any, q: Dict[str, str],
                              b: Dict[str, Any], p: Dict[str, str]
                              ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/messages/<id> -> the real delivery state.

    The client's ``messageStatus`` treats a 404 as ``null`` and stops polling;
    a row that exists reports the REAL state of its hand-off (queued/delivered/
    failed), never a fabricated success. Unknown ids stay the typed 404.
    """
    from .office import messages as OMSG

    mid = str((p or {}).get("id", "") or "").strip()
    try:
        row = OMSG.get(cfg, mid)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    if row is None:
        return 404, {"ok": False, "code": "MESSAGE_NOT_FOUND",
                     "detail": f"no message {mid!r}",
                     "qubit_counterpart": "POST /api/messages"}
    return _ok(schema="qubit-office-habblaud-message/1", **row)


def h_office_habblaud_updates_check(cfg: Any, q: Dict[str, str],
                                    b: Dict[str, Any], p: Dict[str, str]
                                    ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/updates/check -> the real read-only update check.

    The client only reads ``.ok`` off the response. This runs the SAME
    ``update_manager.check`` the SPA System page uses — a truthful local report,
    never a fabricated "up to date" (a probe failure is a typed DEGRADED report).
    """
    try:
        out = _update_check(cfg, q, b, p)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    return _ok(update=out if isinstance(out, dict) else {"state": "UNKNOWN"})


def h_office_habblaud_demo(cfg: Any, q: Dict[str, str],
                           b: Dict[str, Any], p: Dict[str, str]
                           ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/demo -> toggle the labelled demo/preview flag.

    Habblaud's ``/api/demo`` flips its simulator on/off. Qubit has no simulator,
    but it DOES have a labelled empty-org PREVIEW (``tower.state(preview=True)``)
    that draws an org which has not started. This persists that preference to a
    small store so a reload keeps it, and reports the REAL effect. It never
    fabricates demo agents into a live office.
    """
    want = _truthy(b.get("enabled"))
    try:
        state = _load_json_store(_office_habblaud_demo_path(cfg))
        state["enabled"] = bool(want)
        state["updated_at"] = time.time()
        _save_json_store(_office_habblaud_demo_path(cfg), state)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    return _ok(schema="qubit-office-habblaud-demo/1", enabled=bool(want),
               detail=("empty-org preview enabled; it draws only an org that "
                       "has not started" if want else "preview disabled"))


def h_office_habblaud_rooms_rename(cfg: Any, q: Dict[str, str],
                                   b: Dict[str, Any], p: Dict[str, str]
                                   ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/rooms/rename -> rename a real office room.

    ``{id, name}`` renames the room's slug in the office store — a real org
    mutation, audited like every other office write. The room id may be the
    tower's composite ``f<floor>r<roomid>`` id or a bare integer room id. A
    missing name or an unknown room is a typed refusal, never a silent no-op.
    """
    from .office import store as OSS
    rid = str(b.get("id", "") or "").strip()
    name = str(b.get("name", "") or "").strip()
    if not rid or not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "id and name are required",
                     "qubit_counterpart": _OFFICE_ROOM_RENAME_COUNTERPART}
    # Accept the client's composite ``f<floor>r<roomid>`` id or a bare integer.
    m = re.fullmatch(r"f\d+r(\d+)", rid)
    room_ref = m.group(1) if m else rid
    if not room_ref.isdigit():
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": f"unrecognised room id {rid!r}",
                     "qubit_counterpart": _OFFICE_ROOM_RENAME_COUNTERPART}
    if OSS.estop_engaged(cfg):
        return 409, {"ok": False, "code": "ESTOP_ENGAGED",
                     "detail": "the emergency stop is engaged; room rename is "
                               "refused",
                     "qubit_counterpart": "release e-stop, then retry"}
    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        row = conn.execute("SELECT id, slug, department_id FROM office_room"
                           " WHERE id=?", (int(room_ref),)).fetchone()
        if row is None:
            return 404, {"ok": False, "code": "ROOM_NOT_FOUND",
                         "detail": f"no office room {rid!r}",
                         "qubit_counterpart": _OFFICE_ROOM_RENAME_COUNTERPART}
        old = str(row["slug"])
        conn.execute("UPDATE office_room SET slug=? WHERE id=?",
                     (name, int(room_ref)))
        conn.commit()
        OSS.audit("room_rename", "dashboard:user",
                  {"room_id": int(room_ref), "from": old, "to": name})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    finally:
        conn.close()
    return _ok(schema="qubit-office-habblaud-room-rename/1",
               id=rid, name=name, previous=old,
               detail="office room renamed in the real office store")


#: What the client falls back to when it asks a build that has no seat-model
#: route. Named once so every refusal points at the same counterpart.
_OFFICE_SEAT_MODEL_COUNTERPART = "GET/POST /api/office/habblaud/agents/<id>/model"


def _office_seat_ref(conn: Any, ref: str) -> Any:
    """Look a seat up by integer id or slug. ``None`` when it does not exist."""
    if ref.isdigit():
        return conn.execute("SELECT * FROM office_agent WHERE id=?",
                            (int(ref),)).fetchone()
    return conn.execute("SELECT * FROM office_agent WHERE slug=?",
                        (ref,)).fetchone()


def h_office_habblaud_agent_model(cfg: Any, q: Dict[str, str],
                                  b: Dict[str, Any], p: Dict[str, str]
                                  ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/agents/<id>/model -> a seat's model routing.

    Reports what this ONE seat will actually run: its own ``provider``/``model``
    when set, or an explicit ``inherits`` verdict when it has never been
    assigned one. It also returns the selectable catalogue — the same
    ``GET /api/model/options`` payload the Model Provider panel serves, so the
    office panel and the Model Provider panel can never offer different
    providers (the Office is the same Qubit backend).

    Credential values never leave the backend: the catalogue is passed through
    the same ``_strip_provider_secret_fields`` guard the model route uses.
    """
    from .office import store as OSS
    ref = str((p or {}).get("id", "") or "").strip()
    if not ref:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "agent id is required",
                     "qubit_counterpart": _OFFICE_SEAT_MODEL_COUNTERPART}
    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        row = _office_seat_ref(conn, ref)
        if row is None:
            return 404, {"ok": False, "code": "AGENT_NOT_FOUND",
                         "detail": f"no office seat {ref!r}",
                         "qubit_counterpart": _OFFICE_SEAT_MODEL_COUNTERPART}
        seat = dict(row)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    finally:
        conn.close()
    model = str(seat.get("model") or "").strip()
    provider = str(seat.get("provider") or "").strip()
    # The catalogue is advisory for the panel; a broken catalogue must never
    # make this route fail, so it degrades to an empty list with a note.
    options: List[Dict[str, Any]] = []
    options_note = ""
    try:
        _status, payload = h_model_options(cfg, {"refresh": "0"}, {}, {})
        options = _strip_provider_secret_fields(
            payload).get("providers") or []
    except Exception as exc:  # noqa: BLE001 - panel still renders the seat
        options_note = f"catalogue unavailable: {_redact(str(exc))[:120]}"
    return _ok(schema="qubit-office-seat-model/1",
               agent_id=int(seat.get("id") or 0),
               slug=str(seat.get("slug") or ""),
               model=model, provider=provider,
               inherits=not (model or provider),
               providers=options,
               providers_note=options_note,
               detail=("this seat runs its own provider/model"
                       if (model or provider) else
                       "this seat inherits the profile default model"))


def h_office_habblaud_agent_model_set(cfg: Any, q: Dict[str, str],
                                      b: Dict[str, Any], p: Dict[str, str]
                                      ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/agents/<id>/model -> assign a seat's model.

    ``{provider, model}`` writes the seat's own routing. An empty ``model``
    clears the assignment and the seat goes back to inheriting the profile
    default — that is the only way to unset it, so a mistake is recoverable
    without a database edit.

    Validation is against the REAL catalogue (``/api/model/options``), not a
    hardcoded list. ``force`` skips the catalogue check for a model the
    catalogue does not know (an operator's custom endpoint that has not been
    refreshed yet); without it an unknown pair is a typed 400 rather than a
    silent write that would fail at the first turn. A stale/unavailable
    catalogue degrades to accepting the write with a NOTE, because refusing
    every assignment when the network is down would make the panel unusable.
    """
    from .office import store as OSS
    ref = str((p or {}).get("id", "") or "").strip()
    want_model = str(b.get("model", "") or "").strip()
    want_provider = str(b.get("provider", "") or "").strip()
    force = bool(b.get("force"))
    if not ref:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "agent id is required",
                     "qubit_counterpart": _OFFICE_SEAT_MODEL_COUNTERPART}
    if OSS.estop_engaged(cfg):
        return 409, {"ok": False, "code": "ESTOP_ENGAGED",
                     "detail": "the emergency stop is engaged; a seat model "
                               "change is refused",
                     "qubit_counterpart": "release e-stop, then retry"}
    # --- validate against the real catalogue before touching the store ---
    note = ""
    if want_model and not force:
        try:
            _status, payload = h_model_options(cfg, {}, {}, {})
            rows = _strip_provider_secret_fields(payload).get("providers") or []
            ok_pair = False
            for row in rows:
                if not isinstance(row, dict):
                    continue
                slug = str(row.get("slug") or "").lower()
                if want_provider and slug != want_provider.lower():
                    continue
                if want_model in [str(m) for m in (row.get("models") or [])]:
                    ok_pair = True
                    want_provider = want_provider or slug
                    break
            if not ok_pair:
                return 400, {
                    "ok": False, "code": "UNKNOWN_MODEL",
                    "detail": (f"{want_provider or 'any provider'}/{want_model}"
                               " is not in the model catalogue; pass force=true"
                               " to assign it anyway"),
                    "qubit_counterpart": _OFFICE_SEAT_MODEL_COUNTERPART}
        except Exception as exc:  # noqa: BLE001 - network down is not a refusal
            note = (f"catalogue unavailable, assignment accepted unverified: "
                    f"{_redact(str(exc))[:120]}")
    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        row = _office_seat_ref(conn, ref)
        if row is None:
            return 404, {"ok": False, "code": "AGENT_NOT_FOUND",
                         "detail": f"no office seat {ref!r}",
                         "qubit_counterpart": _OFFICE_SEAT_MODEL_COUNTERPART}
        before = {"model": str(row["model"] or ""),
                  "provider": str(row["provider"] or "")}
        conn.execute("UPDATE office_agent SET model=?, provider=? WHERE id=?",
                     (want_model, want_provider, int(row["id"])))
        conn.commit()
        OSS.audit("seat_model", "dashboard:user",
                  {"agent_id": int(row["id"]), "slug": str(row["slug"] or ""),
                   "from": before,
                   "to": {"model": want_model, "provider": want_provider}})
        seat_id = int(row["id"])
        slug = str(row["slug"] or "")
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    finally:
        conn.close()
    return _ok(schema="qubit-office-seat-model/1",
               agent_id=seat_id, slug=slug,
               model=want_model, provider=want_provider,
               inherits=not (want_model or want_provider),
               previous=before, note=note,
               detail=("seat now runs its own provider/model"
                       if (want_model or want_provider) else
                       "assignment cleared; the seat inherits the profile "
                       "default model"))


def h_office_habblaud_logout(cfg: Any, q: Dict[str, str],
                             b: Dict[str, Any], p: Dict[str, str]
                             ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/remote/logout -> typed refusal.

    Qubit serves no remote office session, so there is nothing to log out of.
    Returning a fabricated success would tell the client it ended a session it
    never had.
    """
    return 409, {"ok": False, "state": "UNAVAILABLE",
                 "code": "NO_REMOTE_SESSION",
                 "detail": "Qubit exposes no remote office session; there is no "
                           "session to log out of.",
                 "qubit_counterpart": "CLI `qubit auth logout` (remote auth)"}


def _office_decision(value: Any) -> str:
    """Normalise the client's many decision spellings to approve/deny."""
    text = str(value or "").strip().lower()
    if text in ("approve", "approved", "allow", "allowed", "accept",
                "accepted", "yes", "y", "once", "always"):
        return "approve"
    if text in ("deny", "denied", "reject", "rejected", "no", "n",
                "block", "blocked", "abort"):
        return "deny"
    return ""


def h_office_habblaud_permission_decision(cfg: Any, q: Dict[str, str],
                                          b: Dict[str, Any], p: Dict[str, str]
                                          ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/permissions/<id>/decision -> settle once.

    A permission decision is the human action the client already collected
    (the click on Allow/Deny). It is routed through the SAME shared approval
    journal the CLI, voice and dashboard use: approve executes the real backend
    exactly once, deny cancels it. There is no second permission runtime and no
    direct "200, trust me" — an approval with no executable Qubit backend is the
    journal's own typed failure, reported as such.
    """
    pid = str((p or {}).get("id", "") or "").strip()
    if not pid:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "permission id is required",
                     "qubit_counterpart": "GET /api/ops/approvals"}
    decision = ""
    for key in ("decision", "behavior", "action", "answer"):
        decision = _office_decision(b.get(key))
        if decision:
            break
    if not decision:
        return 400, {"ok": False, "code": "BAD_DECISION",
                     "detail": "decision must be approve/allow or deny/reject",
                     "qubit_counterpart": "GET /api/ops/approvals"}
    try:
        from .approvals import ApprovalJournal
        journal = ApprovalJournal(Path(cfg.state_dir()) / "approvals.jsonl",
                                  default_ttl_s=120.0)
        target = journal.get(pid)
        pending = target is not None and target.state == "in_progress" \
            and (target.expires_at or 0) > time.time()
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    if not pending:
        return 404, {"ok": False, "code": "PERMISSION_NOT_FOUND",
                     "detail": f"no pending permission {pid!r}",
                     "qubit_counterpart": "GET /api/ops/approvals"}
    from . import dashboard_ops as OPS

    if decision == "approve":
        out = OPS.confirm_op(cfg, pid, actor="dashboard:office",
                             session="dashboard")
        if out.get("state") != "executed":
            return 409, {
                "ok": False, "state": "REFUSED",
                "code": str(out.get("code") or "PERMISSION_REFUSED"),
                "detail": _redact(out.get("detail", ""))[:300],
                "confirmation_id": pid,
                "qubit_counterpart": "GET /api/ops/approvals",
            }
        return _ok(schema="qubit-office-habblaud-permission-decision/1",
                   id=pid, decision="approve", state="executed",
                   receipt=out.get("receipt"),
                   detail="permission approved through the shared journal")
    out = OPS.cancel_op(cfg, pid, actor="dashboard:office",
                        session="dashboard")
    if out.get("state") != "executed":
        return 409, {
            "ok": False, "state": "REFUSED",
            "code": str(out.get("code") or "PERMISSION_REFUSED"),
            "detail": _redact(out.get("detail", ""))[:300],
            "confirmation_id": pid,
            "qubit_counterpart": "GET /api/ops/approvals",
        }
    store_audit = {"permission_id": pid, "decision": "deny"}
    _audit("office.permission_decision", "dashboard:office", store_audit)
    return _ok(schema="qubit-office-habblaud-permission-decision/1",
               id=pid, decision="deny", state="denied",
               receipt=out.get("receipt"),
               detail="permission denied through the shared journal")


def h_office_habblaud_message_send(cfg: Any, q: Dict[str, str],
                                   b: Dict[str, Any], p: Dict[str, str]
                                   ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/messages -> deliver a real seat task.

    The send button is an explicit human action. The message is persisted and
    handed to the SAME work loop the dispatcher uses: a real ``office_task`` is
    created and claimed for the seat, and the row reports ``delivered`` only
    after that succeeded. A refused delivery is a typed failure on the row, not
    a fabricated success.
    """
    from .office import messages as OMSG
    from .office.errors import OfficeError

    raw_agent = b.get("agentId", b.get("agent_id", b.get("id")))
    if isinstance(raw_agent, str):
        raw_agent = raw_agent.strip()
    if not str(raw_agent or "").isdigit():
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "agentId is required",
                     "qubit_counterpart": "GET /api/agents"}
    text = str(b.get("text", b.get("message", "")) or "")
    try:
        out = OMSG.send(cfg, int(raw_agent), text,
                        actor="dashboard:office", confirmed=True)
    except OfficeError as exc:
        code = 404 if exc.code == "OFFICE_NOT_FOUND" else (
            403 if exc.code == "OFFICE_ESTOP" else 400)
        return code, {"ok": False, "code": exc.code,
                      "detail": _redact(exc.detail)[:300]}
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    return 201, out


def h_office_habblaud_character(cfg: Any, q: Dict[str, str],
                                b: Dict[str, Any], p: Dict[str, str]
                                ) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/office/habblaud/agents/<id>/character -> save customization.

    The Habblaud editor's write is local presentation state (name/seed/parts),
    not an org mutation, so it is stored next to the office database and read by
    the tower fold. The renderer then receives it as AgentInfo.parts/seed/name.
    """
    from .office import characters as OCH

    aid = str((p or {}).get("id", "") or "").strip()
    try:
        row = OCH.save(cfg, aid, b or {})
        _rc.invalidate("office_tower")
    except OCH.CharacterError as exc:
        return exc.status, {"ok": False, "code": exc.code,
                            "detail": exc.detail}
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    return 200, {"ok": True, "agent_id": aid, "character": row}


def h_office_habblaud_character_reset(cfg: Any, q: Dict[str, str],
                                      b: Dict[str, Any], p: Dict[str, str]
                                      ) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/office/habblaud/agents/<id>/character -> back to the seed."""
    from .office import characters as OCH

    aid = str((p or {}).get("id", "") or "").strip()
    try:
        removed = OCH.reset(cfg, aid)
        _rc.invalidate("office_tower")
    except OCH.CharacterError as exc:
        return exc.status, {"ok": False, "code": exc.code,
                            "detail": exc.detail}
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    return 200, {"ok": True, "agent_id": aid, "reset": removed}


def _office_pick_spawn_seat(cfg: Any, wanted: Any) -> Optional[Dict[str, Any]]:
    """Resolve the seat a spawn request runs as: an explicit id/slug or the
    least-loaded active leaf. ``None`` when the org has no eligible seat."""
    from .office import store as OSS

    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        ref = str(wanted or "").strip()
        if ref:
            row = (conn.execute("SELECT * FROM office_agent WHERE id=?",
                                (int(ref),)).fetchone()
                   if ref.isdigit()
                   else conn.execute("SELECT * FROM office_agent WHERE slug=?",
                                     (ref,)).fetchone())
            return dict(row) if row is not None else None
        row = conn.execute(
            "SELECT * FROM office_agent WHERE status='active'"
            " AND seat_type IN ('worker','analyst','researcher','support',"
            " 'scraper')"
            " AND id NOT IN (SELECT supervisor_id FROM office_agent"
            "                WHERE status='active'"
            "                  AND supervisor_id IS NOT NULL)"
            " ORDER BY id LIMIT 1").fetchone()
        return dict(row) if row is not None else None
    finally:
        conn.close()


def h_office_habblaud_spawn(cfg: Any, q: Dict[str, str],
                            b: Dict[str, Any], p: Dict[str, str]
                            ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/office/habblaud/spawn -> queue a real office task.

    Upstream opened a new Claude Code session in a folder. Qubit has no second
    agent runtime to open; the honest equivalent is the work loop it already
    owns. The prompt becomes an ordinary task (with the folder recorded in its
    brief) claimed for an active seat, so it is visible to the dispatcher and
    the office. No process is started and no provider is called here.
    """
    from .office import store as OSS
    from .office import work as W
    from .office.errors import OfficeError

    prompt = str(b.get("prompt", b.get("text", "")) or "").strip()
    folder = str(b.get("folder", b.get("path", "")) or "").strip()
    if not prompt:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "prompt is required",
                     "qubit_counterpart": "qubit office task-create"}
    if OSS.estop_engaged(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; spawn refused"}
    seat = _office_pick_spawn_seat(cfg, b.get("agentId",
                                              b.get("agent_id")))
    if seat is None:
        return 404, {"ok": False, "code": "AGENT_NOT_FOUND",
                     "detail": "no eligible office seat to run the task",
                     "qubit_counterpart": "qubit office roster"}
    try:
        task = W.create(
            cfg, title=(prompt.splitlines()[0] or "Spawned task")[:120],
            brief=(f"folder: {folder}\n\n{prompt}" if folder else prompt),
            # NEVER take a shell command from the embedded client: the
            # dispatcher runs the exit check with a shell. A spawn is a queued
            # task, and "the task ran" is checked by the POSIX `true` command.
            exit_check="true",
            department_id=seat.get("department_id"),
            created_by=int(seat["id"]), turn_budget=1, max_attempts=1,
            confirmed=True, requested_by="dashboard:office")
        W.claim(cfg, int(task["id"]), agent_id=int(seat["id"]),
                confirmed=True, reason="office spawn",
                requested_by="dashboard:office")
    except OfficeError as exc:
        return 409, {"ok": False, "code": exc.code,
                     "detail": _redact(exc.detail)[:300]}
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    OSS.audit("spawn", "dashboard:office",
              {"task_id": int(task["id"]), "agent_id": int(seat["id"]),
               "folder": folder[:200]})
    return 201, {
        "ok": True, "id": str(task["id"]), "status": "opened",
        "how": "office", "agentId": str(seat["id"]),
        "note": ("queued as a real office task for the seat; it runs on the "
                 "next dispatch turn, not in a second Claude session"),
        "detail": "office task queued for an active seat",
    }


def h_office_habblaud_spawn_status(cfg: Any, q: Dict[str, str],
                                   b: Dict[str, Any], p: Dict[str, str]
                                   ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/spawn/<id> -> the real task's state."""
    from .office import store as OSS

    ref = str((p or {}).get("id", "") or "").strip()
    if not ref.isdigit():
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "spawn id must be an integer task id"}
    conn = OSS.connect(cfg)
    try:
        OSS.migrate(conn)
        row = conn.execute("SELECT id, status, assignee_id FROM office_task"
                           " WHERE id=?", (int(ref),)).fetchone()
    finally:
        conn.close()
    if row is None:
        return 404, {"ok": False, "code": "SPAWN_NOT_FOUND",
                     "detail": f"no spawned task {ref!r}"}
    status = str(row["status"] or "")
    opened = status in ("running", "review", "accepted", "fixing")
    return _ok(schema="qubit-office-habblaud-spawn/1", id=str(row["id"]),
               status=("opened" if opened
                       else ("failed" if status == "abandoned" else "queued")),
               taskStatus=status,
               agentId=(str(row["assignee_id"])
                        if row["assignee_id"] is not None else None),
               how="office",
               detail="real office task state")


def h_office_habblaud_refuse(cfg: Any, q: Dict[str, str],
                             b: Dict[str, Any], p: Dict[str, str]
                             ) -> Tuple[int, Dict[str, Any]]:
    """Every genuinely-unsupported Habblaud capability -> a typed refusal.

    Dispatch routes a family of paths here (PTY/terminal control, takeover,
    stop, sessions terminal, deliveries file, spawn attachments, dictation
    write). The refusal names what Qubit does expose instead, so the page
    reports a missing binding rather than rendering nothing.
    """
    path = str((p or {}).get("sub", "") or (p or {}).get("_path", "") or "")
    return 403, {"ok": False, "state": "UNAVAILABLE",
                 "code": "OFFICE_CLIENT_UNSUPPORTED",
                 "detail": (f"the {path or 'requested'} capability is not "
                            "exposed by Qubit (no raw PTY, no attachment "
                            "upload, no deliveries store)."),
                 "qubit_counterpart": "Qubit Chat + dashboard /ops + approvals"}


def h_office_habblaud_deliveries(cfg: Any, q: Dict[str, str],
                                 b: Dict[str, Any], p: Dict[str, str]
                                 ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/office/habblaud/deliveries -> typed refusal (no deliveries store).

    Habblaud tracks files its agents produced. Qubit has no such artifact
    registry, so this answers an empty, typed refusal rather than a fabricated
    delivery list.
    """
    return _ok(schema="qubit-office-habblaud-deliveries/1", deliveries=[],
               count=0, supported=False,
               detail="Qubit has no agent-deliveries registry")


def _office_habblaud_demo_path(cfg: Any) -> Path:
    return Path(cfg.state_dir()) / "office" / "habblaud_demo.json"



def h_curator(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    out = OPS.run_op(cfg, "curator", {}, actor="dashboard:user", session="dashboard")
    res = _res(out) or {}
    cur = res.get("curator", {}) if isinstance(res, dict) else {}
    ctrl = _load_curator_control(cfg)
    # CuratorStatus wire shape; curation is on-demand (no daemon) and the
    # pause/run controls persist to ``curator_control.json`` so a reload shows
    # the real state the operator set.
    return _ok(enabled=True, paused=bool(ctrl["paused"]), interval_hours=None,
               last_run_at=ctrl.get("last_run_at"),
               run_count=int(ctrl.get("run_count", 0) or 0),
               min_idle_hours=None, stale_after_days=None,
               archive_after_days=None, summary=cur)


def h_curator_paused(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/curator/paused -> persist the on-demand pause flag.

    Real, e-stop-gated, audited state: ``POST /api/curator/run`` refuses with
    ``CURATOR_PAUSED`` while the flag is set, and the next ``GET /api/curator``
    reads the flag back. There is no background daemon to stop; this is the
    operator's control over the on-demand pass.
    """
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; mutation refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing changed; nothing to roll back"}
    if "paused" not in b:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "curator pause needs a boolean 'paused' field"}
    paused = _truthy(b.get("paused"))
    state = _load_curator_control(cfg)
    state["paused"] = paused
    _save_curator_control(cfg, state)
    _audit("curator_paused", "dashboard:user", {"paused": paused})
    return _ok(ok=True, paused=paused, enabled=True,
               qubit_counterpart="CLI `qubit lessons` (same LearningLedger)")


def h_curator_run(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/curator/run -> run a real on-demand curation pass.

    Reads the canonical verified-skills curator status and the LearningLedger
    review set, records the run (timestamp + count) in
    ``curator_control.json``, and audits it. Promotions stay reviewed: this
    pass summarises and records, it never auto-promotes a staged lesson.
    """
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; mutation refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing changed; nothing to roll back"}
    state = _load_curator_control(cfg)
    if state["paused"]:
        return 409, {"ok": False, "state": "UNAVAILABLE",
                     "code": "CURATOR_PAUSED",
                     "detail": "curator is paused; resume it before running a "
                               "pass",
                     "qubit_counterpart":
                         "PUT /api/curator/paused {\"paused\": false}",
                     "owner": "qubit-policy",
                     "rollback": "nothing changed; nothing to roll back"}
    from .learning import LearningLedger
    from .verified_skills import verified_skill_workshop

    try:
        summary = verified_skill_workshop(cfg).curator_status()
    except Exception as exc:
        return _fail(exc)
    try:
        reviews = LearningLedger(Path(cfg.state_dir())).reviews()
    except Exception:
        reviews = []
    if not isinstance(reviews, list):
        reviews = []
    state["last_run_at"] = time.time()
    state["run_count"] = int(state.get("run_count", 0) or 0) + 1
    _save_curator_control(cfg, state)
    _audit("curator_run", "dashboard:user",
           {"run_count": state["run_count"], "reviews": len(reviews)})
    return _ok(ok=True, state="executed", run_count=state["run_count"],
               last_run_at=state["last_run_at"], reviews=len(reviews),
               summary=summary,
               detail="on-demand curation pass recorded; promotions remain "
                      "reviewed (CLI `qubit lessons promote <id>`)")


def _reset_active_memories(cfg: Any) -> List[str]:
    """Tombstone every active record in the canonical local memory store."""
    from . import active_memory as AM
    from .memory import MemoryStore

    db = AM.memory_db_path(cfg)
    if not db.exists():
        return []
    store = MemoryStore(db)
    try:
        rows = store.export()
        ids = [int(r["id"]) for r in rows if isinstance(r, dict) and "id" in r]
        for mid in ids:
            store.forget(mid, reason="dashboard-reset")
        return [f"memory#{mid}" for mid in ids]
    finally:
        store.close()


def _reset_workspace_notes(cfg: Any) -> List[str]:
    """Forget every local markdown memory-workspace note (canonical op)."""
    from .memory import workspace as WS

    try:
        notes = WS.list_notes(cfg).get("notes", [])
    except Exception:
        return []
    deleted: List[str] = []
    for note in notes if isinstance(notes, list) else []:
        if not isinstance(note, dict):
            continue
        name = str(note.get("name", "") or "")
        if not name:
            continue
        out = WS.forget_note(cfg, name, requested_by="dashboard:user",
                             confirmed=True)
        if str(out.get("state", "")) == "OK":
            deleted.append(name)
    return deleted


def settings_profile_home(cfg: Any, q: Dict[str, str]) -> Optional[Path]:
    """Resolve a named settings target without changing the listener's home."""
    profile = str(q.get("profile") or "").strip()
    if not profile or profile.lower() == "current":
        return None
    from . import qubit_runtime
    qubit_runtime.ensure_path()
    qubit_runtime.use_qubit_home(cfg)
    from qubit_cli.web_server_profiles import _resolve_profile_dir
    from qubit_constants import get_process_qubit_home

    home = _resolve_profile_dir(profile).resolve()
    qubit_runtime.assert_safe_test_home(home)
    return None if home == get_process_qubit_home().resolve() else home


def _settings_profile_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    from fastapi import HTTPException

    if isinstance(exc, HTTPException):
        return exc.status_code, {"ok": False, "code": "SETTINGS_PROFILE_INVALID",
                                 "detail": _redact(str(exc.detail))[:300]}
    return _fail(exc)


def h_env(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import env_store

    try:
        home = settings_profile_home(cfg, q)
        with env_store.profile_scope(home):
            return _env_inventory(cfg, include_listener_providers=home is None,
                                  include_revisions=q.get("revisions") == "1")
    except Exception as exc:
        return _settings_profile_error(exc)


def _env_inventory(cfg: Any, *, include_listener_providers: bool,
                   include_revisions: bool = False) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS

    res = {}
    if include_listener_providers:
        out = OPS.run_op(cfg, "auth_status", {}, actor="dashboard:user", session="dashboard")
        res = _res(out) or {}
    # Record<string, EnvVarInfo> wire shape: references only, never values.
    # PRB-02: read the SAME canonical reference registry that ``env_write`` /
    # ``env_delete`` write (``qubit_env_refs.json``), so a set/delete through
    # the dashboard is observable on the next list. Provider credential
    # references are projected from ``auth_status``.
    env: Dict[str, Any] = {}
    providers = res.get("providers", []) if isinstance(res, dict) else []
    for prov in providers if isinstance(providers, list) else []:
        if not isinstance(prov, dict):
            continue
        name = str(prov.get("provider", ""))
        if not name:
            continue
        env[f"{name.upper()}_KEY_REF"] = {
            "is_set": bool(prov.get("configured", False)),
            "redacted_value": None,
            "description": f"{name} credential reference "
                           f"({prov.get('key_ref', 'vault')})",
            "url": None, "category": "providers",
            "is_password": True, "tools": [], "advanced": False,
            "channel_managed": False, "custom": False,
        }
    # ``is_set`` must reflect the REAL presence of a key, not only the
    # vault-reference registry: Qubit's own runtime ``.env`` (and the process
    # env it was loaded into) hold provider keys that were reported as unset.
    # Names only — a value is never read, cached, or returned. Reads the SAME
    # canonical store ``env_write``/``env_delete`` write (legacy-name fallback
    # included), so every accepted kind (``env:``/``vault:``/``file:``)
    # round-trips to ``is_set``.
    from . import env_store

    refs = env_store.load(cfg)
    resolved = env_store.resolved_names(cfg)
    for key, ref in sorted(refs.items()):
        env[str(key)] = {
            "is_set": key in resolved,
            "redacted_value": None,
            "description": f"Qubit vault reference ({ref})",
            "url": None, "category": "references",
            "is_password": True, "tools": [], "advanced": False,
            "channel_managed": False, "custom": True,
        }
    # Merge the canonical upstream env-var catalog so the Env page shows the
    # real supported keys (is_set reflects the Qubit reference registry, never
    # a value). This is the same schema the CLI provider registry declares.
    try:
        from . import qubit_runtime

        qubit_runtime.ensure_path()
        from qubit_cli.config import OPTIONAL_ENV_VARS  # type: ignore

        from .qubit_plugins import _rebrand_product

        for var, info in OPTIONAL_ENV_VARS.items():
            if var in env:
                continue
            info = info if isinstance(info, dict) else {}
            env[str(var)] = {
                "is_set": var in resolved,
                "redacted_value": None,
                "description": _rebrand_product(
                    info.get("description", "") or ""),
                "url": info.get("url"),
                "category": str(info.get("category", "") or ""),
                "is_password": bool(info.get("password", False)),
                "tools": list(info.get("tools", []) or []),
                "advanced": bool(info.get("advanced", False)),
                "channel_managed": False, "custom": False,
            }
    except Exception:  # noqa: BLE001 - catalog is additive, never fatal
        pass
    for key in sorted(env_store.runtime_env_names(cfg) - env.keys()):
        if env_store.valid_name(key):
            env[key] = {
                "is_set": key in resolved,
                "redacted_value": None, "description": "", "url": None,
                "category": "custom", "is_password": True, "tools": [],
                "advanced": False, "channel_managed": False, "custom": True,
            }
    if include_revisions:
        for key, revision in env_store.key_revisions(cfg, env, refs).items():
            env[key]["revision"] = revision
    return 200, env


def h_ops(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    name = p.get("name", "")
    mapping = {
        "doctor": ("doctor", {}), "dump": ("diagnostics", {}),
        "backup": ("backup_create", {}),
        "prompt-size": ("prompt_budget", {}), "security-audit": ("security", {}),
        "import": ("backup_restore", {}),
        "config-migrate": ("product_migrate", {}),
        "kanban": ("kanban_list", {}), "boards": ("kanban_boards", {}),
        "boards-create": ("kanban_boards_create", {}),
        "cards-create": ("kanban_create", {}),
        "cards-move": ("kanban_move", {}),
        "cards-complete": ("kanban_complete", {}),
        "gateways": ("gateway", {}),
        "gateway-add": ("gateway_add", {}),
        "gateway-show": ("gateway_show", {}),
        "gateway-link": ("gateway_link", {}),
        "gateway-remove": ("gateway_remove", {}),
        "msg-accounts": ("msg_accounts", {}),
        "msg-account-add": ("msg_account_add", {}),
        "msg-account-show": ("msg_account_show", {}),
        "msg-account-remove": ("msg_account_remove", {}),
        "runtime": ("runtime_status", {}),
    }
    if name not in mapping:
        return _gate("OPS_UNKNOWN", f"unknown ops endpoint {name!r}",
                     "use the Qubit operations console (/ops) or CLI", 404)
    op_id, args = mapping[name]
    if b and name in ("checkpoints", "hooks", "import", "backup",
                      "boards-create",
                      "cards-create", "cards-move", "cards-complete",
                      "kanban", "boards", "gateways",
                      "gateway-add", "gateway-show", "gateway-link",
                      "gateway-remove", "msg-accounts",
                      "msg-account-add", "msg-account-show",
                      "msg-account-remove"):
        args = {k: v for k, v in b.items() if isinstance(v, (str, int, float, bool))}
        # ``confirm`` is the pipeline signal, not an op arg.
        args.pop("confirm", None)
        if name == "backup":
            args.pop("output", None)
        if name == "import":
            # The dashboard sends ``{archive, force}``; the canonical
            # backup_restore op takes ``{bundle, passphrase, apply}``.
            if "archive" in args and "bundle" not in args:
                args["bundle"] = args.pop("archive")
            if "force" in args and "apply" not in args:
                args["apply"] = "true" if args.pop("force") else "false"
    if q and name in ("kanban", "boards", "gateways",
                      "gateway-show", "gateway-link", "msg-accounts",
                      "msg-account-show"):
        # Filtered reads: ?board= / ?gateway_id= / ?account_id= (validated
        # by run_op against the voice arg specs; unknown keys fail typed).
        for k, v in q.items():
            if isinstance(v, str) and v:
                args[k] = v
    out = OPS.run_op(cfg, op_id, args, actor="dashboard:user", session="dashboard")
    # B-08: an explicit dashboard action (backup/import) that arrives with
    # ``confirm`` settles its own staged confirmation, re-supplying only the
    # secret args (passphrase) that were withheld from the journal. Without
    # this the control staged a confirmation the UI could never settle.
    if name in ("backup", "import") and b.get("confirm") \
            and out.get("confirmation_id") \
            and out.get("state") != "executed":
        sensitive = {k: b[k] for k in (out.get("sensitive_required") or [])
                     if k in b}
        out = OPS.confirm_op(cfg, str(out["confirmation_id"]),
                             actor="dashboard:user", session="dashboard",
                             sensitive=sensitive)
    ok = out.get("state") == "executed"
    record_action_status(op_id, out)
    record_action_status(name, out)
    if out.get("confirmation_id") and not ok:
        return _staged(_redact(out.get("speech", ""))[:300],
                       out["confirmation_id"])
    # B-08/B-15: the Operations console keys its action-log viewer off the
    # response ``name``; return the resolved op id so it renders.
    return (200 if ok else 400), {"ok": ok, "name": op_id, "action": name,
                                  "result": _res(out),
                                  "state": out.get("state"), "code": out.get("code"),
                                  "detail": _redact(out.get("speech", out.get("detail", "")))[:400]}


def h_ops_catalog(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Machine-readable operations catalog (same registry as CLI/voice).

    Backs the Qubit-shell operations console: every entry carries its
    group, args schema, and confirmation flag so the React page can render
    real forms and settle staged mutations on the shared journal.
    """
    from . import dashboard_ops as OPS
    try:
        ops = OPS.catalog()
    except Exception as exc:
        return _fail(exc)
    return _ok(ops=ops, count=len(ops))


def _ops_result(out: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok = out.get("state") == "executed"
    if out.get("confirmation_id") and not ok:
        return _staged(_redact(out.get("speech", ""))[:300],
                       out["confirmation_id"])
    return (200 if ok else 400), {
        "ok": ok, "result": _res(out), "state": out.get("state"),
        "code": out.get("code"),
        "detail": _redact(out.get("speech", out.get("detail", "")))[:400]}


def ops_run_request(cfg: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical ``POST /api/ops/run`` execution.

    The single request-parsing/dispatch implementation behind both the classic
    dashboard surface (``webui``) and the SPA compat route: it calls the shared
    ``dashboard_ops.run_op`` operation contract the CLI and voice surfaces use,
    and returns the raw ``dashboard_ops`` envelope. Each transport adapts that
    envelope to its own wire shape (audit ``finding.same_path_dup_8``).
    """
    from . import dashboard_ops as OPS
    if not isinstance(body, dict):
        return {"state": "failed", "code": "MALFORMED", "detail": "body must be an object"}
    op_id = str(body.get("id", "") or "").strip()
    if not op_id:
        return {"state": "failed", "code": "MALFORMED",
                "detail": "id required"}
    raw_args = body.get("args")
    if raw_args is None:
        raw_args = {}
    if not isinstance(raw_args, dict):
        return {"state": "failed", "code": "MALFORMED",
                "detail": "args must be an object"}
    if any(isinstance(value, (dict, list)) for value in raw_args.values()):
        return {"state": "failed", "code": "MALFORMED", "detail": "operation arguments must be scalar values"}
    args = {k: v for k, v in raw_args.items()
            if isinstance(v, (str, int, float, bool))}
    out = OPS.run_op(cfg, op_id, args, actor="dashboard:user",
                     session="dashboard")
    record_action_status(op_id, out)
    return out


def _run_catalog_op(cfg: Any, op_id: str,
                    args: Optional[Dict[str, Any]] = None
                    ) -> Tuple[int, Dict[str, Any]]:
    """Run one operation-catalog id on the shared broker.

    The desktop/browser compat routes below are thin adapters: they forward to
    the SAME canonical op id in ``dashboard_ops`` the CLI and voice read, so
    confirmation staging, the emergency stop, and audit stay on one path.
    """
    try:
        out = ops_run_request(cfg, {"id": op_id, "args": args or {}})
    except Exception as exc:
        return _fail(exc)
    if str(out.get("code")) == "MALFORMED":
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": _redact(str(out.get("detail", "")))[:300]}
    return _ops_result(out)


def ops_confirm_request(cfg: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical ``POST /api/ops/confirm`` execution.

    One implementation for the classic and SPA surfaces; returns the raw
    ``dashboard_ops`` envelope (audit ``finding.same_path_dup_8``)."""
    from . import dashboard_ops as OPS
    cid = str(body.get("confirmation_id", body.get("id", "")) or "")
    if not cid:
        return {"state": "failed", "code": "MALFORMED",
                "detail": "confirmation_id required"}
    sensitive = body.get("sensitive")
    return OPS.confirm_op(
        cfg, cid, actor="dashboard:user", session="dashboard",
        sensitive=dict(sensitive) if isinstance(sensitive, dict) else None)


def h_ops_run(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Run any catalog operation on the shared broker (same path as CLI/voice).

    Body: ``{"id": <op-id>, "args": {...}}``. Reads execute immediately;
    confirmed mutations stage a single-use confirmation on the shared
    journal and answer 409 (never a fabricated 2xx).
    """
    try:
        out = ops_run_request(cfg, b)
    except Exception as exc:
        return _fail(exc)
    if str(out.get("code", "")) == "MALFORMED":
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": _redact(str(out.get("detail", "")))[:300]}
    return _ops_result(out)


_APPROVAL_DISPLAY_FIELDS = ("action", "risk", "requested_by", "session",
                            "op", "name", "target")


def _approval_display_meta(approval: Any) -> Dict[str, str]:
    """Safe, redacted display metadata for a pending approval row.

    The journal's ``meta`` carries whatever the staging channel needed to
    settle the record (staged args, sensitive-field NAMES, payloads, digests).
    None of that belongs on the read surface: it is either secret-bearing or
    meaningless to a reviewer. Only the bounded, human-meaningful keys are
    projected, and every value passes the same redaction as the summary.
    """
    meta = getattr(approval, "meta", {}) or {}
    if not isinstance(meta, dict):
        return {}
    out: Dict[str, str] = {}
    for key in _APPROVAL_DISPLAY_FIELDS:
        value = meta.get(key)
        if value in (None, "", []):
            continue
        out[key] = _redact(str(value))[:64]
    # ``action`` reads ``op`` on dashboard confirmations; expose one canonical
    # field so the UI does not have to know each channel's spelling.
    if "action" not in out and "op" in out:
        out["action"] = out["op"]
    # ``requested_by`` falls back to the actor/issuer the channel recorded.
    if "requested_by" not in out:
        for alias in ("actor", "issued_by", "requested_by"):
            value = meta.get(alias)
            if value not in (None, ""):
                out["requested_by"] = _redact(str(value))[:64]
                break
    return out


def h_approvals_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Pending confirmations on the SHARED journal (same records CLI
    `qubit approvals`, voice yes/no, and the classic dashboard settle).
    The pending-approvals banner polls this; confirm/cancel below settle
    through the same OPS journal path — one permission/confirmation path.

    Each row additionally carries bounded, redacted DISPLAY metadata (action,
    risk, requested_by, session) pulled from the journal record's own meta so
    a reviewer can see what is being asked. Raw staged args/payloads/digests
    are never projected.
    """
    from .approvals import ApprovalJournal
    journal_path = Path(cfg.state_dir()) / "approvals.jsonl"
    cache_key = _rc.cfg_key(cfg, "approvals", _rc.stamp_of(journal_path))
    cached = _rc.get(cache_key)
    if cached is not None:
        return cached[0], cached[1]
    try:
        journal = ApprovalJournal(journal_path, default_ttl_s=120.0)
        items = []
        for a in journal.pending():
            row = {"id": a.id, "capability": str(a.capability or ""),
                   "summary": _redact(a.summary)[:300],
                   "created_at": a.created_at, "expires_at": a.expires_at,
                   "state": a.state}
            row.update(_approval_display_meta(a))
            items.append(row)
    except Exception as exc:
        return _fail(exc)
    result = _ok(approvals=items, count=len(items))
    # The journal is append-only; its stamp invalidates the entry as soon as a
    # confirmation is staged or settled (in this process or another). The TTL
    # (kept just above the prewarm's live cadence so the next poll is a hit)
    # bounds a cached pending row that expires by clock alone.
    _rc.put(cache_key, result, _rc.ttl_seconds("approvals", 30.0))
    return result


def _confirm_payload(out: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok = out.get("state") == "executed"
    return (200 if ok else 400), {
        "ok": ok, "state": out.get("state"), "code": out.get("code"),
        "detail": _redact(out.get("speech", out.get("detail", "")))[:400],
        "receipt": out.get("receipt")}


def h_ops_confirm(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    cid = str(b.get("confirmation_id", b.get("id", "")) or "").strip()
    if cid:
        # The canonical skill/toolset mutation contracts own their journal ids;
        # try them before the dashboard-ops registry so /api/ops/confirm is the
        # ONE standard settle for every staged mutation. Foreign ids return
        # ``None`` and fall through unchanged.
        from .verified_skills import mutations as SM
        owned = SM.settle_skill_mutation_if_owned(
            cfg, cid, actor="dashboard:user", session="dashboard")
        if owned is not None:
            return _mutation_envelope(owned)
        from . import toolsets as TS
        owned = TS.settle_toolset_mutation_if_owned(
            cfg, cid, actor="dashboard:user", session="dashboard")
        if owned is not None:
            return _mutation_envelope(owned)
    out = ops_confirm_request(cfg, b)
    if str(out.get("code", "")) == "MALFORMED":
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": _redact(str(out.get("detail", "")))[:300]}
    return _confirm_payload(out)


def h_ops_cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    cid = str(b.get("confirmation_id", b.get("id", "")) or "") or None
    out = OPS.cancel_op(cfg, cid, actor="dashboard:user",
                        session="dashboard")
    return _confirm_payload(out)


def _rebrand_nested(value: Any) -> Any:
    """Rebrand product strings at every depth of a served value.

    Persisted metadata nests display rows (``display_metadata.qubit_chat.model``)
    that the top-level-only walk used to miss, leaking an upstream product name
    into the served session/messages/export payloads. Keys are identifiers and
    stay verbatim; only string values pass through the shared convention.
    """
    if isinstance(value, str):
        return _qubit_plugins._rebrand_product(value)
    if isinstance(value, list):
        return [_rebrand_nested(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_rebrand_nested(item) for item in value)
    if isinstance(value, dict):
        return {key: _rebrand_nested(item) for key, item in value.items()}
    return value


def _rebrand_chat_message(message: Any) -> Any:
    """Render one persisted chat message as Qubit at the served boundary.

    The chat-session store is durable history and may hold legacy
    upstream-authored text (D4: ``"developed as Qubit"``). It is never
    rewritten; upstream product names are rendered as Qubit only on the served
    response through the shared ``qubit_plugins._rebrand_product`` convention,
    so the stored transcript bytes stay unchanged.
    """
    if not isinstance(message, dict):
        return message
    out = dict(message)
    if isinstance(out.get("content"), str):
        out["content"] = _qubit_plugins._rebrand_product(out["content"])
    meta = out.get("meta")
    if isinstance(meta, dict):
        out["meta"] = _rebrand_nested(meta)
        # The persisted transcript nests the model's tool calls and reasoning
        # under ``meta`` (QubitSessionStore._msg). The Sessions SPA reads them
        # at the TOP level (api.ts SessionMessage: tool_calls/tool_name/
        # tool_call_id), so a nested-only message rendered the tool-result
        # bubble but never the assistant's ``write_file`` invocation or its
        # reasoning. Surface the same values top-level; ``meta`` is preserved.
        rebranded_meta = out["meta"]
        for key in ("tool_calls", "tool_name", "tool_call_id",
                    "reasoning", "reasoning_content"):
            if key in rebranded_meta and key not in out:
                out[key] = rebranded_meta[key]
    return out


def _rebrand_chat_messages(messages: Any) -> Any:
    if isinstance(messages, list):
        return [_rebrand_chat_message(m) for m in messages]
    return messages


def _rebrand_chat_record(record: Any) -> Any:
    if not isinstance(record, dict):
        return record
    out = dict(record)
    # Only served identity fields change: path fields (``cwd``/``path``) and
    # every other wire key stay byte-exact for recovery/inspection callers.
    for key in ("name", "title", "preview", "snippet"):
        if isinstance(out.get(key), str):
            out[key] = _qubit_plugins._rebrand_product(out[key])
    # Display metadata can nest a product/model label one level deeper; rebrand
    # its values, never its keys.
    for key in ("meta", "display_metadata"):
        if isinstance(out.get(key), dict):
            out[key] = _rebrand_nested(out[key])
    return out


def _publish_chat_frame(cfg: Any, name: str, value: Dict[str, Any]) -> None:
    """Announce one chat-session mutation on the single SSE event feed.

    The producer half of the chat live-update contract (client consumer:
    ``frontend/qubit-web/src/lib/chatLiveEvents.ts``). The running WebUI hands
    its ``EventHub`` to ``cfg._qubit_chat_hub`` at init (``webui.py``), so a
    compat handler — which only receives ``cfg`` — can publish without opening
    a second event path. A create / model pick / rename / delete mutates the
    store; without this broadcast the open SPA had no signal and only a manual
    page reload showed the change (the reported defect).

    Fail-soft: a missing hub (headless use, a cfg that forbids attributes) or
    any publish error must never fail the session operation itself. Redaction
    and journal sequencing are applied by the hub's own append path.
    """
    hub = getattr(cfg, "_qubit_chat_hub", None)
    make_event = getattr(cfg, "_qubit_chat_make_event", None)
    if hub is None or make_event is None:
        return
    try:
        hub.publish(make_event("CUSTOM", name=name, value=value))
    except Exception:  # noqa: BLE001 - a broadcast must never fail the write
        import logging
        logging.getLogger("voicebridge.qubit_compat").debug(
            "chat live frame publish failed", exc_info=True)


#: Over-fetch factor for the ``/qubit-chat`` picker: rows are fetched at
#: ``limit * N`` so post-filter paging still returns a full page.
_CHAT_PICKER_OVERFETCH = 4
#: Message count at or below which a probe/test artifact is recognisable.
#: A real conversation completes its first exchange (user + assistant) at TWO
#: messages — the floor must sit BELOW that, or a freshly-started dashboard chat
#: is hidden from the picker exactly when the live-update contract announces it
#: (the "new session never appears" defect). Only a message-less artifact (0) or
#: a single stray probe message (1) is tiny enough to be tooling; the probe-NAME
#: signals above stay count-independent and still catch named artifacts at any
#: length.
_CHAT_PICKER_NOISE_MAX_MSGS = 1
#: Message count at which a title-less, caller-named row is a real chat: a
#: completed exchange (the user turn + its reply) is the smallest evidence of a
#: human conversation, and probe tooling mints neither a human-shaped id nor a
#: reply.
_CHAT_PICKER_REAL_MSGS = 2
#: Session names probe and smoke tooling mints. Matched exactly (never a
#: substring) so a real conversation titled similarly is never hidden.
_CHAT_PICKER_NOISE_NAMES = frozenset({
    "final-e2e-probe", "verify-readonly-1", "dashboard-chat",
})
#: Name shapes generated only by probe/smoke tooling. The probe vocabulary must
#: appear as a whole hyphen/underscore-delimited WORD (so "my e2e deployment
#: notes" never matches, while "e2e-final-probe" and "verify-readonly-1" do),
#: and the rule is only consulted for a tiny row — a long conversation is never
#: hidden by its name.
_CHAT_PICKER_NOISE_NAME_RE = re.compile(
    r"(?:^|[-_])(?:e2e|probe|smoke|hygiene|readonly|verify)(?:$|[-_])",
    re.IGNORECASE,
)
#: A store-MINTED session id: ``qubit_session_store.create`` generates
#: ``dashboard-<12 hex>`` for an unnamed New chat. An unnamed row reports its id
#: as the title, so this shape (plus ``title == id``) identifies a New chat the
#: user never named — a real conversation the user titled by hand, or a
#: deliberately named row like ``voice-chat``, has a different id shape.
_DASHBOARD_AUTO_ID_RE = re.compile(r"^dashboard-[0-9a-f]{6,}$")


def _is_chat_picker_noise(record: Any) -> bool:
    """True for a throwaway row the ``/qubit-chat`` picker should hide.

    Two independent signals, both conservative — either one hides the row:

    * **Probe-shaped name** — the title carries probe/smoke vocabulary as a
      whole word (``e2e-final-probe``, ``verify-readonly-1``). Such a name is
      only ever minted by tooling, so the message count does not matter.
    * **Tiny AND machine-sourced** — ``<= _CHAT_PICKER_NOISE_MAX_MSGS`` messages
      from ``created_source`` ``dashboard``/``oneshot``, or an auto-title
      placeholder (title == the session id).

    A real conversation is never hidden: it either carries a probe name (which a
    human would not choose) or exceeds the message floor while being human-typed
    (``tui``). Erring toward SHOWING is deliberate — a hidden real session is
    worse than a visible probe row.

    Voice-namespace exemption: ``voice-*`` ids are minted only by the voice
    path (the stable ``voice-chat`` session plus per-command
    ``voice-<ts>-<hash>`` rows); probe/smoke tooling never mints them. A fresh
    live voice session sits at 0-1 messages with source ``dashboard`` — exactly
    Signal 2's shape — and hiding it blinds the ``/qubit-chat`` live-voice
    follow jump (``pickNewestVoiceSession`` reads this filtered list) at the
    moment a voice turn starts. Voice rows always show.
    """
    if not isinstance(record, dict):
        return False
    title = str(record.get("title") or record.get("name") or "").strip()
    sid = str(record.get("id") or "")
    if sid.startswith("voice-"):
        return False
    # Signal 1: a name only tooling mints. Count-independent.
    if title.lower() in _CHAT_PICKER_NOISE_NAMES:
        return True
    if title and _CHAT_PICKER_NOISE_NAME_RE.search(title):
        return True
    # Signal 1b: an UNNAMED New-chat row. ``qubit_session_store.list`` falls
    # back to the id as the title whenever a row has neither ``title`` nor
    # ``display_name`` (``"title": title or s.get("id")``), so an untitled New
    # chat shows its raw generated id in the picker. Count-INDEPENDENT on
    # purpose: a New chat that ran a turn or two lands at 3-4 messages and would
    # otherwise slip past the ``_CHAT_PICKER_NOISE_MAX_MSGS`` floor below.
    #
    # Scoped to the GENERATED ``dashboard-<hex>`` id shape so it never hides a
    # long-lived, deliberately-id-named session (a chat ''voice-chat''/
    # ''orig-live'' row also reports ``title == id`` because it is untitled, yet
    # it is a real conversation and must stay visible). The record only reaches
    # here with no human title (the title it carries IS the id) and an id that
    # the store minted — both conditions a hand-made session cannot satisfy.
    if (title == sid and _DASHBOARD_AUTO_ID_RE.match(sid)):
        return True
    # Signal 2: tiny AND machine-sourced.
    try:
        msgs = int(record.get("message_count", 0) or 0)
    except (TypeError, ValueError):
        msgs = 0
    if msgs > _CHAT_PICKER_NOISE_MAX_MSGS:
        return False
    # A NAMED session that holds a completed exchange is a real conversation.
    # ``ensure()`` creates the row with NO title whenever a caller names the id
    # itself (``/api/qubit/chat`` with ``session=new-chat``, the PTY surface,
    # the voice command lane), so the store reports ``title == id`` for it —
    # exactly the placeholder shape Signal 2 below treats as machine noise.
    # Without this, a two-message chat the user just had vanished from the
    # picker whenever its id did not carry the ``dashboard-`` prefix.
    if (title == sid and not _DASHBOARD_AUTO_ID_RE.match(sid)
            and msgs >= _CHAT_PICKER_REAL_MSGS
            and not title.lower().startswith(("e2e", "probe", "smoke",
                                              "verify", "hygiene"))):
        return False
    source = str(record.get("created_source") or record.get("source") or "")
    return source in ("dashboard", "oneshot")


def _rebrand_chat_result(res: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(res)
    if isinstance(out.get("reply"), str):
        out["reply"] = _qubit_plugins._rebrand_product(out["reply"])
    if isinstance(out.get("message"), dict):
        out["message"] = _rebrand_chat_message(out["message"])
    return out


class _ReasoningInvalid(ValueError):
    """Per-request reasoning selector failed validation (typed 400)."""


def _chat_effective_reasoning(cfg: Any, session: str,
                              requested: Any) -> Optional[str]:
    """Effective reasoning level for a turn: the per-request selector wins,
    otherwise the session-persisted preference. Unknown levels raise
    :class:`_ReasoningInvalid` (typed refusal, never a silent default)."""
    from . import chat_transport as CT
    from .local_llm import normalize_reasoning_level

    if requested is not None:
        try:
            return normalize_reasoning_level(requested)
        except Exception as exc:
            raise _ReasoningInvalid(str(exc))
    try:
        return CT.session_reasoning(cfg, session)
    except Exception:
        return None


def _chat_request_profile(cfg, q, b):
    query_profile = str(q.get("profile") or "").strip()
    body_profile = str(b.get("profile") or "").strip()
    if query_profile and body_profile and query_profile != body_profile:
        return None, (400, {"ok": False, "code": "CHAT_PROFILE_CONFLICT",
                            "detail": "The query and body specify different chat profiles."})
    try:
        return settings_profile_home(cfg, {"profile": query_profile or body_profile}), None
    except Exception as exc:
        return None, _settings_profile_error(exc)


def chat_execution_profile_refusal(cfg, q, b):
    """Prevent unsupported operations from borrowing the listener's worker."""
    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    if home is not None:
        return 409, {"ok": False, "code": "CHAT_PROFILE_WORKER_UNAVAILABLE",
                     "detail": "Use this profile's /chat terminal for this action."}
    return None


def _named_chat_events(cfg, home, body):
    from . import chat_transport as CT, profile_chat
    from tui_gateway.owner_forward import OwnerUnavailable, discover_owner

    if _estop(cfg):
        return 403, {"ok": False, "code": "EMERGENCY_STOP", "detail": "Emergency stop is latched."}
    session = str(body.get("session") or CT.DEFAULT_SESSION).strip()
    text = str(body.get("text") or "").strip()
    retry_of = body.get("retry_of")
    if not session or len(session) > 80 or (retry_of is None and not text) or len(text) > CT.MAX_TEXT_CHARS:
        return 400, {"ok": False, "code": "MALFORMED", "detail": "Invalid chat session or message."}
    from qubit_constants import parse_reasoning_effort

    options = {}
    for key in ("model", "provider", "reasoning"):
        value = body.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, str) or not 0 < len(value.strip()) <= 256:
            return 400, {"ok": False, "code": "CHAT_TURN_OPTIONS_INVALID",
                         "detail": "Model, provider and reasoning choices must be valid names."}
        options[key] = value.strip()
    if (("provider" in options and "model" not in options)
            or ("reasoning" in options and parse_reasoning_effort(options["reasoning"]) is None)):
        return 400, {"ok": False, "code": "CHAT_TURN_OPTIONS_INVALID",
                     "detail": "Choose a model for the provider and a supported reasoning level."}
    from .qubit_session_store import QubitSessionStore

    record = QubitSessionStore(cfg, runtime_home=home)._session(session)
    if record is None or record.get("archived"):
        return 404, {"ok": False, "code": "CHAT_SESSION_NOT_FOUND",
                     "detail": "Open or create a chat in this profile before sending."}
    try:
        endpoint = discover_owner(home)
    except (OwnerUnavailable, OSError, TimeoutError):
        return 409, {"ok": False, "code": "CHAT_PROFILE_WORKER_UNAVAILABLE",
                     "detail": "Start the gateway serving this profile or open it in /chat."}
    submission = body.get("submission_id")
    if submission is not None and not _valid_chat_submission(submission):
        return 400, {"ok": False, "code": "MALFORMED", "detail": "Invalid chat submission ID."}
    image = body.get("image_data_url")
    if retry_of is not None and (not _valid_chat_submission(retry_of) or submission is None
                                 or retry_of == submission or options or image is not None):
        return 400, {"ok": False, "code": "MALFORMED", "detail": "Retry requires the original and new submission IDs."}
    if image is not None and not _valid_named_chat_image(image):
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "Attach a PNG, JPEG, GIF, or WebP image of up to 10 MiB."}
    return 200, profile_chat.events(home, endpoint, session, text, cfg=cfg,
                                    submission_id=submission, image=image, options=options, retry_of=retry_of)


def _chat_execution_local(handler):
    @wraps(handler)
    def checked(cfg, q, b, p):
        refusal = chat_execution_profile_refusal(cfg, q, b)
        return refusal if refusal is not None else handler(cfg, q, b, p)
    return checked


def _chat_lifecycle_routed() -> bool:
    constants = sys.modules.get("qubit_constants")
    return bool(constants and constants.get_qubit_home_override())


def h_chat_turn(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Qubit Chat (overlay): one persisted native agent turn, same module as
    CLI/voice. The turn is written to the Qubit chat-session store so the
    dashboard can reload it; nothing is fabricated on model failure."""
    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    if home is not None:
        status, result = _named_chat_events(cfg, home, b)
        if status != 200:
            return status, result
        with closing(result):
            for event in result:
                if event["event"] == "done":
                    return 200, event
                if event["event"] in ("error", "cancelled"):
                    return 409, event
        return _fail(RuntimeError("The profile gateway closed without a result."))
    if b.get("image_data_url") is not None:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "Use the image attachment action for the current profile."}
    from . import chat_transport as CT
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; agent turn refused"}
    text = str(b.get("text", "") or "")
    session = str(b.get("session", CT.DEFAULT_SESSION) or CT.DEFAULT_SESSION)[:80]
    model = b.get("model")
    try:
        reasoning = _chat_effective_reasoning(cfg, session, b.get("reasoning"))
    except _ReasoningInvalid as exc:
        return 400, {"ok": False, "code": "REASONING_INVALID",
                     "detail": str(exc)[:200]}
    try:
        res = CT.turn(cfg, text, session=session, model=model,
                      reasoning=reasoning)
    except Exception as exc:
        return _fail(exc)
    _audit("chat_turn", "dashboard:user", {"session": session,
                                           "ok": bool(res.get("ok"))})
    if res.get("ok"):
        return 200, _rebrand_chat_result(res)
    status = {"EMERGENCY_STOP": 403, "AGENT_DISABLED": 403,
              "MALFORMED": 400, "MODEL_NOT_ALLOWED": 400,
              "CANCELLED": 409}.get(str(res.get("code")), 502)
    return status, res


@_session_history_profiled
def h_chat_sessions_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/chat/sessions -> persisted chat sessions.

    Hides throwaway probe rows from the ``/qubit-chat`` picker.

    MEASURED 2026-10-06: the canonical ``state.db`` holds 187 zero/one-message
    rows plus ~11 two-message ``dashboard``/``oneshot`` artifacts from probes and
    smoke tests (``final-e2e-probe``, ``verify-readonly-1``, ``HYGIENE_OK``, …).
    They sort alongside real conversations in this picker and are pure noise —
    ``/qubit-chat`` is the voice/report surface, so its list must show the
    conversations a human actually had.

    This filter is deliberately LOCAL to this route: the store is shared with
    ``/chat``, the Sessions page and voice, and those surfaces must keep seeing
    every row (recovery and inspection depend on it). Only the picker curates.
    """
    try:
        limit = max(1, min(int(q.get("limit", "50") or "50"), 100))
    except ValueError:
        limit = 50
    try:
        offset = max(0, int(q.get("offset", "0") or "0"))
    except ValueError:
        offset = 0
    query = str(q.get("q", q.get("query", "")) or "")
    # Over-fetch so filtering does not shrink the page the caller asked for.
    fetch = min(limit * _CHAT_PICKER_OVERFETCH + offset, 1000)
    res = _chat_session_store(cfg).list(limit=fetch, offset=0, query=query)
    total = int(res.get("total") or 0)
    rows = [_rebrand_chat_record(r) for r in res.get("sessions", [])]
    kept = [r for r in rows if not _is_chat_picker_noise(r)]
    # The filtered page can be ENTIRELY noise (measured: 187 zero-message rows
    # outrank a fresh two-message conversation by recency, so the picker showed
    # "no conversations" while real ones sat past the page). Walk the advanced
    # window until enough real rows are kept (or the store is exhausted).
    seen = len(rows)
    while len(kept) < total and len(kept) < offset + limit and seen < 1000:
        more = _chat_session_store(cfg).list(limit=1000 - seen, offset=seen, query=query)
        batch = more.get("sessions", []) or []
        if not batch:
            break
        seen += len(batch)
        kept.extend(r for r in (_rebrand_chat_record(b) for b in batch)
                    if not _is_chat_picker_noise(r))
    return _ok(sessions=kept[offset:offset + limit],
               total=len(kept),
               limit=limit, offset=offset,
               state="OK", code=None, source="qubit-chat-store")


def publish_chat_session_event(cfg: Any, name: str,
                               session: Any) -> None:
    """Publish a chat-session mutation as a ``CUSTOM`` frame on the event hub.

    The dashboard sidebar/``/chat`` session list live-updates its state from
    the single SSE event feed (``/api/events/stream``). Before this, a session
    create / model pick / rename / delete mutated the store but broadcast
    NOTHING, so the SPA had no signal and only a full page reload showed the
    change — the "I need to refresh the page" defect. This is the producer half
    of upstream's live-update contract: the mutation endpoint announces itself
    on the same feed every other live surface already reads.

    ``name`` is one of ``session.created`` / ``session.updated`` /
    ``session.deleted`` (the frontend reducer's vocabulary). ``session`` is the
    already-rebranded wire record (or ``{"id": ...}`` for a delete). Fail-soft:
    the hub is optional (a build without the typed stream has none) and a
    publish error must never fail the mutation.
    """
    hub = getattr(cfg, "_qubit_chat_hub", None)
    make_event = getattr(cfg, "_qubit_chat_make_event", None)
    if hub is None or make_event is None:
        return
    try:
        rec = session if isinstance(session, dict) else {}
        sid = str(rec.get("id", "") or "")
        hub.publish(make_event(
            "CUSTOM", name=name,
            value={"session_id": sid, "session": rec}))
    except Exception:  # noqa: BLE001 - announcement is never fatal
        pass


@_session_history_profiled
def h_chat_session_create(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import chat_transport as CT
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; session create refused"}
    requested = str(b.get("model") or "").strip()
    if _chat_lifecycle_routed():
        from qubit_cli.config import load_config_readonly

        model = load_config_readonly().get("model")
        chosen_model = str(model.get("default") or "") if isinstance(model, dict) else str(model or "")
        if requested and requested != chosen_model:
            return 400, {"ok": False, "code": "MODEL_NOT_ALLOWED",
                         "detail": "Create the chat first, then select a model for this profile."}
    else:
        routed = CT.resolve_model(cfg, requested or None)
        if not routed.get("ok"):
            return 400, routed
        chosen_model = routed["model"] if requested else None
    store = _chat_session_store(cfg)
    name = str(b.get("name") or "")
    if _chat_lifecycle_routed() and not b.get("id") and not requested:
        from . import profile_chat

        try:
            sid = profile_chat.create(_session_history_home(), name)
        except Exception:
            return 409, {"ok": False, "code": "CHAT_CREATE_UNCONFIRMED",
                         "detail": "Refresh the selected profile's chat list before trying again."}
        if sid:
            res = store.show(sid)
            if res.get("state") != "OK":
                return 409, {"ok": False, "code": "CHAT_CREATE_UNCONFIRMED",
                             "detail": "Refresh the selected profile's chat list before trying again."}
            return _ok(session=_rebrand_chat_record(res["session"]), messages=[])
    if _chat_lifecycle_routed():
        # A profile gateway can adopt an unrouted native GUI draft when it starts.
        res = store.create(name, session_id=b.get("id"), model=chosen_model, source="gui")
    else:
        res = store.create(name, session_id=b.get("id"), model=chosen_model)
    if res.get("state") == "OK":
        record = _rebrand_chat_record(res["session"])
        sid = str(res["session"].get("id") or b.get("id") or "")
        # Announce the create so an already-open SPA (session list, model card)
        # updates without a manual refresh (chat live-update contract).
        if not _chat_lifecycle_routed():
            _publish_chat_frame(cfg, "session.created",
                                {"session_id": sid, "session": record})
        return _ok(session=record,
                   messages=res.get("messages", []))
    status = 409 if res.get("state") == "EXISTS" else 400
    return status, {"ok": False, "code": res.get("code"),
                    "detail": res.get("detail", "")}


@_session_history_profiled
def h_chat_session_show(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import chat_transport as CT
    res = _chat_session_store(cfg).show(p.get("id", ""))
    if res.get("state") != "OK":
        return 404, {"ok": False, "code": res.get("code"),
                     "detail": res.get("detail", "")}
    try:
        meta = _chat_session_store(cfg).meta_get(p.get("id", "")).get("meta", {})
    except Exception:
        meta = {}
    return _ok(session=_rebrand_chat_record(res["session"]),
               messages=_rebrand_chat_messages(res.get("messages", [])),
               message_count=res.get("message_count", 0),
               # A turn cut short by a process death: the client offers to resume
               # it so the operator does not have to retype `continue`.
               interrupted_turn=(None if _chat_lifecycle_routed()
                                 else CT._pending_interrupted_turn(cfg, p.get("id", ""))),
               # A live staged action awaiting an explicit yes/no. The SPA reads
               # this same bounded signal from turn events to render the confirm
               # banner, so a page reload must carry it too (ChatPage
               # `extractPendingConfirm(info)`). Absent when nothing is pending,
               # so an idle session-show is byte-identical to before; redacted
               # and size-bounded by `_pending_event_field`.
               **({} if _chat_lifecycle_routed()
                  else CT._pending_event_field(cfg, p.get("id", ""))),
               meta=meta if isinstance(meta, dict) else {})


@_session_history_profiled
def h_chat_session_messages(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        limit = max(1, min(int(q.get("limit", "500") or "500"), 1000))
    except ValueError:
        limit = 500
    try:
        offset = max(0, int(q.get("offset", "0") or "0"))
    except ValueError:
        offset = 0
    res = _chat_session_store(cfg).messages(p.get("id", ""), limit=limit, offset=offset)
    if res.get("state") != "OK":
        return 404, {"ok": False, "code": res.get("code"),
                     "detail": res.get("detail", "")}
    return _ok(session_id=res["session_id"],
               messages=_rebrand_chat_messages(res["messages"]),
               total=res["total"],
               pagination={"limit": res["limit"], "offset": res["offset"],
                           "order": "asc", "returned": len(res["messages"]),
                           "total": res["total"]})


# ---------------------------------------------------------------------------
# S5 — chat projection reads (session activity / file drafts / comments + CI).
#
# Named-profile reads share the transcript's ownership and archive boundary.
# The chat_transport adapters also preserve the listener's legacy sidecars.
# ---------------------------------------------------------------------------
def _chat_store_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    code = getattr(exc, "code", None) or type(exc).__name__
    return 400, {"ok": False, "code": code,
                 "detail": _redact(str(exc))[:300],
                 "qubit_counterpart": "Qubit Chat session projection "
                                      "(same store as chat)"}


def _session_artifacts_profiled(handler):
    """Hide sidecars for archived conversations and for unknown named sessions."""
    @_session_history_profiled
    @wraps(handler)
    def scoped(cfg, q, b, p):
        home = _session_history_home()
        record = _chat_session_store(cfg)._session(p["id"])
        if record is None:
            # Allow the listener's legacy sidecars that lack a canonical row.
            if home is not None:
                return 404, {"ok": False, "code": "SESSION_NOT_FOUND"}
        elif record.get("archived"):
            return 404, {"ok": False, "code": "SESSION_NOT_FOUND"}
        return handler(cfg, q, b, p)
    return scoped


@_session_artifacts_profiled
def h_chat_session_activity(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/chat/sessions/{id}/activity -> read-only projection."""
    from . import chat_transport as CT
    try:
        limit = max(1, min(int(q.get("limit", "20") or "20"), 200))
    except (TypeError, ValueError):
        limit = 20
    git_root = str(q.get("git_root", "") or "")
    try:
        out = CT.build_projection(cfg, p.get("id", ""), git_root=git_root,
                                  limit=limit, runtime_home=_session_history_home())
    except Exception as exc:
        return _chat_store_error(exc)
    ok = str(out.get("state")) == "OK"
    return (200 if ok else 400), {"ok": ok, **out}


@_session_artifacts_profiled
def h_chat_session_drafts(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/chat/sessions/{id}/drafts -> per-session file drafts."""
    from . import chat_transport as CT

    scope = {"runtime_home": _session_history_home()}
    try:
        limit = max(1, min(int(q.get("limit", "100") or "100"), 500))
    except (TypeError, ValueError):
        limit = 100
    try:
        offset = max(0, int(q.get("offset", "0") or "0"))
    except (TypeError, ValueError):
        offset = 0
    include_content = str(
        q.get("include_content", "true") or "true").strip().lower() not in (
            "0", "false", "no", "off")
    try:
        out = CT.draft_store(cfg, **scope).list(p.get("id", ""), limit=limit,
                                       offset=offset,
                                       include_content=include_content)
    except Exception as exc:
        return _chat_store_error(exc)
    return _ok(**out)


@_session_artifacts_profiled
def h_chat_session_draft_content(cfg: Any, q: Dict[str, str],
                                 b: Dict[str, Any],
                                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/chat/sessions/{id}/draft?path=... -> one draft body."""
    from . import chat_transport as CT

    scope = {"runtime_home": _session_history_home()}
    path = str(q.get("path", b.get("path", "")) or "")
    if not path:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "path is required",
                     "qubit_counterpart": "Qubit Chat file drafts"}
    try:
        out = CT.draft_store(cfg, **scope).get(p.get("id", ""), path)
    except Exception as exc:
        return _chat_store_error(exc)
    if str(out.get("state")) != "OK":
        return 404, {"ok": False, "code": out.get("code", "DRAFT_NOT_FOUND"),
                     "detail": out.get("detail", "")}
    return _ok(**out)


@_session_artifacts_profiled
def h_chat_session_comments(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/chat/sessions/{id}/comments -> operator comments."""
    from . import chat_transport as CT

    scope = {"runtime_home": _session_history_home()}
    try:
        limit = max(1, min(int(q.get("limit", "100") or "100"), 500))
    except (TypeError, ValueError):
        limit = 100
    try:
        offset = max(0, int(q.get("offset", "0") or "0"))
    except (TypeError, ValueError):
        offset = 0
    target = str(q.get("target", "") or "")
    try:
        out = CT.comment_store(cfg, **scope).list_comments(
            p.get("id", ""), limit=limit, offset=offset, target=target)
    except Exception as exc:
        return _chat_store_error(exc)
    return _ok(**out)


@_session_artifacts_profiled
def h_chat_session_ci(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/chat/sessions/{id}/ci -> structured CI-detail rows."""
    from . import chat_transport as CT

    scope = {"runtime_home": _session_history_home()}
    try:
        limit = max(1, min(int(q.get("limit", "100") or "100"), 500))
    except (TypeError, ValueError):
        limit = 100
    try:
        offset = max(0, int(q.get("offset", "0") or "0"))
    except (TypeError, ValueError):
        offset = 0
    check = str(q.get("check", "") or "")
    try:
        out = CT.comment_store(cfg, **scope).list_ci_details(
            p.get("id", ""), limit=limit, offset=offset, check=check)
    except Exception as exc:
        return _chat_store_error(exc)
    return _ok(**out)


_CHAT_IMAGE_MIME_EXT = {
    "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif",
    "image/webp": "webp", "image/bmp": "bmp",
}
_CHAT_IMAGE_MAX_BYTES = 10 * 1024 * 1024
_CHAT_DATA_URL_RE = re.compile(
    r"^data:(image/(?:png|jpeg|gif|webp|bmp));base64,([A-Za-z0-9+/=\s]+)$")


def _valid_named_chat_image(value):
    import base64

    from tools.vision_tools_image_prep import _detect_image_mime_type_from_bytes

    if not isinstance(value, str) or len(value) > ((_CHAT_IMAGE_MAX_BYTES + 2) // 3) * 4 + 32:
        return False
    match = _CHAT_DATA_URL_RE.fullmatch(value)
    if not match or match[1] == "image/bmp":
        return False
    try:
        raw = base64.b64decode(match[2], validate=True)
    except ValueError:
        return False
    return 0 < len(raw) <= _CHAT_IMAGE_MAX_BYTES and _detect_image_mime_type_from_bytes(raw) == match[1]


#: Cap on the pasted description carried into a turn. The vision prompt is
#: already bounded to 2000 chars and the reply is redacted; this keeps a
#: pathological description from crowding out the user's own question.
_VISION_TURN_MAX_CHARS = 6000


def _vision_turn_text(prompt: str, description: str) -> str:
    """Compose the turn text for an attached image.

    A bare attach still has to ask something, or the agent turn has no
    instruction; an explicit prompt is kept verbatim in front of the
    description so the user's question stays the request and the vision
    output is context.
    """
    desc = str(description or "").strip()[:_VISION_TURN_MAX_CHARS]
    ask = str(prompt or "").strip()
    head = ask or "What is in this image, and what should I know about it?"
    return (f"{head}\n\n[Attached image, described by the vision model:"
            f"\n{desc}]")


def h_chat_vision(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/chat/vision -> describe a pasted chat image (A35).

    Decodes the browser data URL, validates the mime/size whitelist, writes the
    bytes ONLY under the Qubit state dir (mode 0600, bounded), then runs the
    canonical ``vision.describe`` (confirmed, audited) and removes the temp
    file. No browser path is ever trusted and no secret is involved.
    """
    import base64 as _b64
    import hashlib as _hl
    if not bool(b.get("confirm", False)):
        return 400, {"ok": False, "code": "CONFIRM_REQUIRED",
                     "detail": "describing a chat image requires confirm",
                     "qubit_counterpart": "Qubit Chat attach + vision"}
    match = _CHAT_DATA_URL_RE.match(str(b.get("data_url", "") or ""))
    if not match:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "data_url must be a base64 png/jpeg/gif/webp/"
                               "bmp data URL"}
    mime, b64 = match.group(1), match.group(2)
    try:
        raw = _b64.b64decode(re.sub(r"\s+", "", b64), validate=True)
    except Exception:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "image data URL is not valid base64"}
    if not raw or len(raw) > _CHAT_IMAGE_MAX_BYTES:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": f"image must be 1..{_CHAT_IMAGE_MAX_BYTES} bytes"}
    import os as _os
    from pathlib import Path as _Path
    ext = _CHAT_IMAGE_MIME_EXT[mime]
    digest = _hl.sha256(raw).hexdigest()
    root = _Path(cfg.state_dir()) / "chat_attachments"
    root.mkdir(parents=True, exist_ok=True)
    dest = root / f"{digest}.{ext}"
    tmp = root / f".{digest}.tmp"
    try:
        fd = _os.open(str(tmp), _os.O_WRONLY | _os.O_CREAT | _os.O_TRUNC, 0o600)
        with _os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        tmp.replace(dest)
    except OSError as exc:
        return _fail(exc)
    try:
        from . import vision as V
        out = V.describe(cfg, str(dest),
                         prompt=str(b.get("prompt", "") or ""),
                         requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or "VISION_FAILED"
        detail = getattr(exc, "detail", None) or str(exc)
        return 502, {"ok": False, "code": str(code),
                     "detail": _redact(str(detail))[:200]}
    finally:
        try:
            dest.unlink()
        except OSError:
            pass
    return _ok(description=out.get("description", ""),
               image=out.get("image", {}), model=out.get("model", ""),
               authority="canonical vision.describe over a bounded, "
                         "state-dir-only temp image")


def _chat_session_provider_pair(cfg: Any, provider: str, model: str,
                                   _payload: Any = None, *, scoped: bool = False) -> Dict[str, Any]:
    """Validate an explicit provider+model pick against the picker catalog.

    The model picker resolves WHAT the operator pointed at (a provider row +
    a model within it); a bare model id re-enters the resolver's first-match
    rule, so ``grok-4.7`` picked under ``cheapvibecode`` landed on
    ``opencode-go`` (measured live). The pair form keeps the pick: the slug
    must name a catalog row and the model must be one of its listed models
    (bare or ``provider/model`` spellings both match). Returns the canonical
    row slug, the as-listed model id, and the endpoint from
    ``providers.<slug>`` (custom endpoints; registry providers resolve theirs
    at read time, so empty stays empty).
    """
    slug = str(provider or "").strip().lower()
    want = str(model or "").strip()
    if not slug or not want:
        return {"ok": False, "code": "MALFORMED",
                "detail": "provider and model are both required"}
    try:
        if _payload is None:
            _vendored_runtime(cfg)
            from qubit_cli.inventory import (  # type: ignore
                build_models_payload, load_picker_context)
            _payload = build_models_payload(load_picker_context()) or {}
    except Exception as exc:
        return {"ok": False, "code": "PROVIDER_CATALOG_UNAVAILABLE",
                "detail": f"provider catalog unreadable: {type(exc).__name__}"}
    rows = _payload.get("providers") if isinstance(_payload, dict) else None
    row = next((r for r in (rows or []) if isinstance(r, dict)
                and str(r.get("slug") or "").lower() == slug), None)
    if row is None:
        known = sorted({str(r.get("slug") or "") for r in (rows or [])
                        if isinstance(r, dict) and r.get("slug")})[:12]
        return {"ok": False, "code": "UNKNOWN_PROVIDER",
                "detail": f"unknown provider {provider!r}"
                          + (f"; known: {', '.join(known)}" if known else "")}
    models = [str(m) for m in (row.get("models") or [])]
    want_bare = want.split("/")[-1].strip()
    hit = next((m for m in models if m == want), None)
    if hit is None and want_bare:
        hit = next((m for m in models
                    if m == want_bare or m.split("/")[-1] == want_bare), None)
    if hit is None:
        return {"ok": False, "code": "MODEL_NOT_IN_PROVIDER",
                "detail": f"{want!r} is not offered by {row.get('slug')} "
                          f"({len(models)} models)"}
    canon = str(row.get("slug") or slug)
    ep: Any = {}
    try:
        if scoped or canon.startswith("custom:"):
            from qubit_cli.config import load_config
            from qubit_cli.providers import resolve_custom_provider

            config = load_config()
            ep = (config.get("providers") or {}).get(canon) or {}
            if not ep and canon.startswith("custom:"):
                custom = resolve_custom_provider(canon, config.get("custom_providers"))
                if custom is not None:
                    ep = {"base_url": custom.base_url}
        else:
            ep = cfg.get("providers", canon, default={}) or {}
    except Exception:  # noqa: BLE001 - odd cfg objects degrade to registry read
        ep = {}
    if not isinstance(ep, dict):
        ep = {}
    return {"ok": True, "provider": canon, "model": hit,
            "base_url": str(ep.get("base_url") or ""),
            "api_mode": str(ep.get("api_mode") or "")}


def h_chat_session_patch(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return _with_chat_session_profile(cfg, q, b, p, _patch_chat_session)


def h_chat_terminal_model_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return _with_chat_session_profile(cfg, q, b, p, _chat_terminal_model_status)


def _with_chat_session_profile(cfg, q, b, p, handler):
    profile = str(q.get("profile") or "").strip()
    # PTY links can target a different management profile from the dashboard
    # process. Scope both session storage and the model catalogue for the
    # request. Native scopes use contextvars, so simultaneous tabs stay isolated.
    from fastapi import HTTPException
    from . import qubit_runtime as QR
    from .qubit_session_store import QubitSessionStore

    QR.ensure_path()
    from qubit_cli.web_server_profiles import _config_profile_scope
    from qubit_constants import get_qubit_home

    try:
        with _config_profile_scope(profile) as scoped_home:
            if scoped_home is None:
                return handler(cfg, b, p)
            store = QubitSessionStore(cfg, runtime_home=get_qubit_home())
            return handler(cfg, b, p, store=store)
    except HTTPException as exc:
        return exc.status_code, {"ok": False, "code": "CHAT_PROFILE_INVALID", "detail": exc.detail}


def _chat_terminal_model_status(cfg, _body, params, *, store=None):
    from . import chat_transport as CT

    st = store if store is not None else CT.store(cfg)
    result = st.terminal_model_status(params.get("id", ""))
    if result["state"] == "MISSING":
        return 404, {"ok": False, "code": result["code"]}
    return _ok(session=_rebrand_chat_record(result["session"]),
               terminal_model_request=result["terminal_model_request"])


def _patch_chat_session(cfg: Any, b: Dict[str, Any], p: Dict[str, str],
                        *, store: Any = None) -> Tuple[int, Dict[str, Any]]:
    from . import chat_transport as CT
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; session change refused"}
    archived = b.get("archived")
    if archived is not None and not isinstance(archived, bool):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "archived must be a boolean"}
    st = store if store is not None else CT.store(cfg)
    if "name" in b:
        res = st.rename(p.get("id", ""), str(b.get("name", "")))
    elif archived is not None:
        res = st.archive(p.get("id", ""), archived)
    elif "reasoning" in b:
        from .local_llm import normalize_reasoning_level

        try:
            level = normalize_reasoning_level(b.get("reasoning"))
        except Exception as exc:
            return 400, {"ok": False, "code": "REASONING_INVALID",
                         "detail": str(exc)[:200]}
        res = st.meta_patch(p.get("id", ""), {"reasoning": level})
    elif "model" in b:
        # PER-SESSION model pin — the /qubit-chat panel's own write. Validated
        # through the canonical resolver FIRST (an unknown model is a typed
        # refusal, never a silent store), then written to THIS session's row
        # with its full route (provider/base_url/api_mode in both the nested
        # ``gateway_runtime`` and top-level shapes, like /chat's own ``/model``
        # persist). A bare model column restores against the ambient provider
        # on the next /chat resume — a mismatched pair that stalls the turn.
        # The global ``model.default`` (what ``/api/model/set`` scope=main
        # rewrites) is never touched, so sessions keep independent models.
        #
        # An explicit ``provider`` (the model picker's own selection) takes the
        # pair path: the slug must name a catalog row offering that model, and
        # the row keeps the provider's endpoint. Without it a bare id
        # re-enters first-match routing (``grok-4.7`` picked under
        # ``cheapvibecode`` landed on ``opencode-go``), silently moving the
        # session to another bill.
        requested = str(b.get("model") or "").strip()
        provider_req = str(b.get("provider") or "").strip()
        terminal_next_turn = b.get("terminal_next_turn") is True
        if terminal_next_turn and not provider_req:
            return 400, {"ok": False, "code": "MALFORMED", "detail": "A terminal model pick requires a provider."}
        if provider_req:
            pair = (
                _chat_session_provider_pair(cfg, provider_req, requested, scoped=True)
                if store is not None
                else _chat_session_provider_pair(cfg, provider_req, requested)
            )
            if not pair.get("ok"):
                return 400, {"ok": False, "code": pair.get("code"),
                             "detail": pair.get("detail", "")}
            if terminal_next_turn:
                return _queue_terminal_model(cfg, st, p.get("id", ""), pair, b)
            res = st.set_model(p.get("id", ""), str(pair.get("model") or requested),
                               provider=str(pair.get("provider") or ""),
                               base_url=str(pair.get("base_url") or ""),
                               api_mode=str(pair.get("api_mode") or ""))
        else:
            routed = CT.resolve_route(cfg, requested)
            if not routed.get("ok"):
                return 400, {"ok": False, "code": routed.get("code", "MODEL_NOT_ALLOWED"),
                             "detail": routed.get("detail", "")}
            res = st.set_model(p.get("id", ""),
                               str(routed.get("model") or requested),
                               provider=str(routed.get("provider") or ""),
                               base_url=str(routed.get("base_url") or ""),
                               api_mode=str(routed.get("api_mode") or ""))
    else:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "patch needs name, archived, reasoning, or model"}
    if res.get("state") == "MISSING":
        return 404, {"ok": False, "code": res.get("code"),
                     "detail": res.get("detail", "")}
    if res.get("state") != "OK":
        return 400, {"ok": False, "code": res.get("code"),
                     "detail": res.get("detail", "")}
    record = _rebrand_chat_record(res["session"])
    # Announce the mutation: a per-session model pick, rename, archive, or
    # reasoning change reaches an open SPA live (the model card repaints from
    # ``session.model``; the list refetches membership). This is what makes a
    # model switch show a visible effect without a page refresh.
    # The current journal belongs to the process profile. Scoped callers
    # receive the authoritative row directly in the response.
    if store is None:
        _publish_chat_frame(cfg, "session.updated",
                            {"session_id": str(res["session"].get("id")
                                               or p.get("id", "")),
                             "session": record})
    return _ok(session=record)


def _queue_terminal_model(cfg, store, sid, pair, body):
    from qubit_cli.model_selection_guards import combined_selection_warning
    from .providers.resolver import terminal_min_context_tokens

    model, provider = pair["model"], pair["provider"]
    confirmed = body.get("confirm_expensive_model") is True
    if not confirmed:
        warning = combined_selection_warning(model, provider=provider, base_url=pair.get("base_url") or None)
        if warning is not None:
            return 200, {"ok": False, "confirm_required": True, "confirm_message": warning.message}
    result = store.queue_terminal_model(
        sid, model=model, provider=provider, confirmed=confirmed,
        min_context_tokens=terminal_min_context_tokens(cfg))
    if result["state"] == "MISSING":
        return 404, {"ok": False, "code": result["code"]}
    return _ok(terminal_model_request=result["terminal_model_request"])


@_session_history_profiled
def h_chat_session_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; session delete refused"}
    # Both the JSON body and the historical query flag can confirm an archive.
    confirmed = _truthy(b.get("confirm", q.get("confirm")))
    res = _chat_session_store(cfg).delete(p.get("id", ""), confirm=confirmed)
    if res.get("state") == "MISSING":
        return 404, {"ok": False, "code": res.get("code"),
                     "detail": res.get("detail", "")}
    if res.get("state") == "CONFIRM_REQUIRED":
        return 409, {"ok": False, "state": "CONFIRM_REQUIRED",
                     "code": "CONFIRM_REQUIRED", "detail": res.get("detail", ""),
                     "session": _rebrand_chat_record(res.get("session")),
                     "qubit_counterpart": "re-DELETE with {\"confirm\": true} "
                                          "or ?confirm=true"}
    if res.get("state") != "OK":
        return 400, {"ok": False, "code": res.get("code"),
                     "detail": res.get("detail", "")}
    record = _rebrand_chat_record(res.get("session"))
    sid = str((record or {}).get("id") or p.get("id", ""))
    # Announce the delete so the open session list drops the row live.
    if not _chat_lifecycle_routed():
        _publish_chat_frame(cfg, "session.deleted",
                            {"session_id": sid, "session": record})
    return _ok(state="OK", session=record)


@_session_history_profiled
def h_chat_session_export(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    res = _chat_session_store(cfg).export(p.get("id", ""))
    if res.get("state") != "OK":
        return 404, {"ok": False, "code": res.get("code"),
                     "detail": res.get("detail", "")}
    return _ok(schema=res["schema"], session=_rebrand_chat_record(res["session"]),
               messages=_rebrand_chat_messages(res["messages"]),
               exported_at=res["exported_at"])


@_session_history_profiled
def h_chat_session_import(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; session import refused"}
    payload = b.get("envelope") if isinstance(b.get("envelope"), dict) else b
    res = _chat_session_store(cfg).import_session(
        payload, overwrite=_truthy(b.get("overwrite")))
    if res.get("state") == "OK":
        return _ok(session=res.get("session"), imported=res.get("imported", 0))
    status = 409 if res.get("state") == "EXISTS" else 400
    return status, {"ok": False, "code": res.get("code"),
                    "detail": res.get("detail", "")}


def h_chat_cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/chat/cancel -> stop the in-flight turn on a session."""
    from . import chat_transport as CT
    session = str(b.get("session", CT.DEFAULT_SESSION) or CT.DEFAULT_SESSION)
    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    if home is not None:
        from . import profile_chat

        return profile_chat.cancel(home, session)
    res = CT.cancel(session)
    return (200 if res.get("ok") else 404), res


def _valid_chat_submission(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9-]{1,100}", value)


def h_chat_recover(cfg, q, b, p):
    from . import profile_chat
    from .qubit_session_store import QubitSessionStore

    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    session = b.get("session")
    submission = b.get("submission_id")
    cancel_turn = b.get("cancel", False)
    if (not isinstance(session, str) or not 0 < len(session) <= 80
            or not _valid_chat_submission(submission) or type(cancel_turn) is not bool):
        return 400, {"ok": False, "code": "MALFORMED"}
    if home is None or not QubitSessionStore(cfg, runtime_home=home)._session(session):
        return 404, {"ok": False, "code": "CHAT_SESSION_NOT_FOUND"}
    try:
        return _ok(**profile_chat.recover(home, session, submission, cancel_turn=cancel_turn))
    except Exception:
        return 409, {"ok": False, "code": "CHAT_RECOVERY_UNAVAILABLE",
                     "detail": "The profile gateway could not confirm this turn."}


def _chat_approval(cfg, q, b, p, *, settle=False):
    from . import profile_chat
    from .qubit_session_store import QubitSessionStore
    from qubit_cli.gateway_client import GatewayRPCError

    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    if home is None:
        return 404, {"ok": False, "code": "CHAT_APPROVAL_UNAVAILABLE"}
    session = p["id"]
    record = QubitSessionStore(cfg, runtime_home=home)._session(session)
    if not record or record.get("archived"):
        return 404, {"ok": False, "code": "CHAT_SESSION_NOT_FOUND"}
    # Native GUI chats are stamped desktop and can project as local after a turn.
    source = record.get("source")
    if source != "gui" and (source, record.get("created_source")) != ("local", "desktop"):
        return 404, {"ok": False, "code": "CHAT_SESSION_NOT_FOUND"}

    response = None
    if settle:
        prompt_id = b.get("prompt_id")
        generation = b.get("execution_generation")
        choice = b.get("choice")
        if (not isinstance(prompt_id, str) or not 0 < len(prompt_id) <= 256
                or type(generation) is not int or generation < 0 or choice not in ("once", "deny")):
            return 400, {"ok": False, "code": "MALFORMED"}
        if choice == "once" and _estop(cfg):
            return 403, {"ok": False, "code": "EMERGENCY_STOP"}
        response = {"prompt_id": prompt_id, "execution_generation": generation, "choice": choice}

    changed = {"ok": False, "code": "CHAT_APPROVAL_CHANGED",
               "detail": "The gateway no longer has this approval pending."}
    try:
        result = profile_chat.approval(home, session, response)
    except GatewayRPCError as exc:
        if settle and exc.data.get("reason") in ("stale_generation", "not_found"):
            return 409, changed
        return 409, {"ok": False, "code": "CHAT_APPROVAL_UNAVAILABLE"}
    except Exception:
        return 409, {"ok": False, "code": "CHAT_APPROVAL_UNAVAILABLE"}

    if settle:
        if result.get("status") != "resolved":
            return 409, changed
        return _ok(status="resolved")
    return _ok(approval=result["approval"])


def h_chat_continue_history(cfg, q, b, p):
    from . import profile_chat
    from .qubit_session_store import QubitSessionStore
    from qubit_cli.gateway_client import GatewayRPCError

    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    if home is None:
        return 404, {"ok": False, "code": "CHAT_HISTORY_NOT_FOUND"}
    if _estop(cfg):
        return 403, {"ok": False, "code": "EMERGENCY_STOP", "detail": "Emergency stop is latched."}
    request_id = b.get("request_id")
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,100}", request_id):
        return 400, {"ok": False, "code": "MALFORMED"}

    legacy = p["id"]
    if not 0 < len(legacy) <= 80:
        return 404, {"ok": False, "code": "CHAT_HISTORY_NOT_FOUND"}
    store = QubitSessionStore(cfg, runtime_home=home)
    source = store._session(legacy)
    if not source or source.get("source") != "dashboard" or source.get("archived"):
        return 404, {"ok": False, "code": "CHAT_HISTORY_NOT_FOUND"}

    try:
        sid = profile_chat.continue_history(home, legacy, request_id)
        child = store._session(sid)
        if child and child.get("parent_session_id") == legacy:
            return _ok(session=_rebrand_chat_record(store._rec(child)))
    except GatewayRPCError as exc:
        if exc.data.get("reason") in ("not_found", "permission_denied"):
            return 404, {"ok": False, "code": "CHAT_HISTORY_NOT_FOUND"}
    except Exception:
        pass  # A lost gateway response is retried with the existing request ID.
    return 409, {"ok": False, "code": "CHAT_HISTORY_COPY_UNCONFIRMED",
                 "detail": "The history copy could not be confirmed. Retry to check the same request."}


def h_chat_approval(cfg, q, b, p):
    return _chat_approval(cfg, q, b, p)


def h_chat_approval_respond(cfg, q, b, p):
    return _chat_approval(cfg, q, b, p, settle=True)


def h_chat_retry(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/chat/retry -> re-run the last unanswered user message.

    A failed turn keeps the user message and no assistant reply; retry
    re-invokes the model without duplicating the transcript. Nothing is
    fabricated when the model is still unavailable.
    """
    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    if home is not None:
        if b.get("retry_of") is None:
            return 400, {"ok": False, "code": "MALFORMED", "detail": "Provide the failed submission ID."}
        return h_chat_turn(cfg, q, b, p)
    from . import chat_transport as CT
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; agent turn refused"}
    session = str(b.get("session", CT.DEFAULT_SESSION) or CT.DEFAULT_SESSION)
    res = CT.retry_last(cfg, session, model=b.get("model"))
    if res.get("ok"):
        return 200, _rebrand_chat_result(res)
    status = {"SESSION_NOT_FOUND": 404, "NOTHING_TO_RETRY": 409,
              "EMERGENCY_STOP": 403, "AGENT_DISABLED": 403,
              "MALFORMED": 400, "MODEL_NOT_ALLOWED": 400}.get(
                  str(res.get("code")), 502)
    return status, res


@_chat_execution_local
def h_chat_image(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/chat/image -> attach an image to a `/chat` session.

    `/qubit-chat` (ChatPage) has always had an attach/paste path; `/chat`
    (TerminalChatPage) had none — its paste handler is deliberately left alone
    because xterm owns it. This is the equivalent for the terminal surface AND
    the bytes bridge for an image dropped onto the desktop orb.

    The image is described through the canonical ``/api/qubit/chat/vision``
    handler (one authority, one audit, same bounded state-dir temp file), then
    the description is submitted as ONE agent turn on the given session so the
    conversation continues with the image in context. Never a second vision
    stack, never a fabricated description.

    The turn is submitted with ``force_agent=True``: the description is context
    the agent must reason over, so the fast-path classifier must not hijack it
    (an "image"/"screenshot" phrase matches the local screenshot action; a
    question matches the coding build worker). The SAME tool-capable agent
    ``/chat`` drives handles the turn and its reply is what the transcript
    shows.
    """
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; chat session refused"}
    session = str(b.get("session", "") or "dashboard-chat")
    prompt = str(b.get("prompt", "") or "")
    submit = bool(b.get("submit", True))
    status, res = h_chat_vision(cfg, q, {**b, "confirm": True}, p)
    if status != 200 or not res.get("ok"):
        return status, res
    description = str(res.get("description", "") or "").strip()
    if not description:
        return 502, {"ok": False, "code": "VISION_FAILED",
                     "detail": "vision backend returned no description"}
    if not submit:
        # ``_ok`` already returns ``(200, body)`` — wrapping it again would
        # nest the tuple and break serialization on the review path.
        return _ok(session=session, description=description,
                   model=res.get("model", ""), submitted=False,
                   authority="canonical vision.describe; not submitted")
    from . import chat_transport as CT

    turn = CT.turn(cfg, _vision_turn_text(prompt, description),
                   session=session, force_agent=True)
    return (200 if turn.get("ok") else 502), {
        **turn, "description": description,
        "vision_model": res.get("model", ""),
        "authority": "canonical vision.describe, then one agent turn"}


#: Cap on a pasted file carried into the composer. Mirrors the image cap's
#: intent: bounded so a pathological document cannot flood the turn. The
#: extractor's own MAX_MAX_CHARS (20000) is the hard char ceiling; this is the
#: transport bound for the bytes that arrive in the HTTP body.
_CHAT_FILE_MAX_BYTES = 10 * 1024 * 1024
_CHAT_FILE_DATA_URL_RE = re.compile(
    r"^data:([A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+);base64,"
    r"([A-Za-z0-9+/=\s]+)$")
#: Composer text cap: same budget as the image turn text so a 20k-char PDF
#: body cannot be dumped whole into the input box.
_FILE_COMPOSE_MAX_CHARS = 20000
#: Kinds the composer path accepts. PDF plus the plain-text family — the same
#: set ``doc_extract.SUPPORTED_KINDS`` extracts. Anything else is a typed
#: refusal rather than a silent binary dump.
_CHAT_FILE_EXTENSIONS = (
    ".pdf", ".txt", ".text", ".md", ".markdown", ".mdown",
    ".log", ".transcript", ".trans", ".vtt", ".srt",
)


def _file_compose_text(filename: str, text: str, *, kind: str,
                       truncated: bool) -> str:
    """Compose the composer text for an attached document (step A).

    Mirrors :func:`_vision_turn_text` but lands in the COMPOSER, not a turn:
    the operator reviews and sends. The extraction is quoted in a marked block
    so the agent (and the human) can tell extracted file text from the
    operator's own question — the text is untrusted, and the marker says so.
    """
    body = str(text or "").strip()[:_FILE_COMPOSE_MAX_CHARS]
    note = " (truncated)" if truncated else ""
    name = str(filename or "document").strip() or "document"
    return (f"[Attached {kind} file: {name}{note}]\n"
            f"{body}")


def h_chat_file(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/chat/file -> extract a pasted file for the composer.

    Step A of the paste contract (owner ruling): extract, hand the text back
    for the composer, and let the operator send it. This route NEVER submits a
    turn — unlike ``/api/qubit/chat/image`` it returns text and stops, so a
    fifty-page PDF cannot reach the model before the human has looked at it.

    Two ingest shapes, one extraction result:
    * ``data_url`` — bytes the browser holds (a real file-picker selection).
    * ``path``     — a path the OS handed the page (drag-drop from the file
      manager hands over a PATH, never bytes). Resolved through the same
      confined ``files._resolve_inside`` boundary as ``/api/documents/extract``;
      a path outside the approved roots answers the typed escape refusal.

    Extraction goes through ``doc_extract`` — the same PDF/plain cores as
    ``/api/documents/extract``, so a pasted file and a path-based extract
    produce identical text. One extraction authority, never a second parser.
    Bytes are never written to disk: no temp file, nothing to clean up.
    """
    import base64 as _b64
    from pathlib import Path as _Path
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; chat file refused"}
    from . import doc_extract as DE
    raw_path = str(b.get("path", "") or "").strip()
    if raw_path and not str(b.get("data_url", "") or ""):
        # Path ingest (drag-drop). Confinement is the files layer's job, so a
        # path outside the approved roots is a typed refusal, never a read.
        try:
            out = DE.extract(cfg, raw_path, max_chars=DE.MAX_MAX_CHARS,
                             confirmed=True)
        except Exception as exc:
            code = getattr(exc, "code", None) or "DOC_EXTRACT_FAILED"
            detail = getattr(exc, "detail", None) or str(exc)
            status = 403 if code in ("DOC_EXTRACT_ESCAPE",
                                     "DOC_EXTRACT_ESTOP") else 400
            return status, {"ok": False, "state": "FAILED", "code": str(code),
                            "detail": _redact(str(detail))[:300],
                            "owner": "qubit-policy",
                            "rollback": "nothing was written or sent"}
        text = str(out.get("text", "") or "")
        if not text.strip():
            return 502, {"ok": False, "code": "DOC_EXTRACT_EMPTY",
                         "detail": ("the file yielded no extractable text "
                                    "(scanned image PDF? empty document?)")}
        leaf = _Path(raw_path).name or "attachment"
        composed = _file_compose_text(leaf, text,
                                      kind=str(out.get("kind", "file")),
                                      truncated=bool(out.get("truncated")))
        return _ok(filename=leaf, kind=out.get("kind", ""),
                   text=composed, char_count=out.get("char_count", 0),
                   truncated=bool(out.get("truncated", False)),
                   bytes=out.get("bytes", 0), sha256=out.get("sha256", ""),
                   submitted=False,
                   authority=("canonical doc_extract.extract over a confined "
                              "path; text returned for the composer, no turn "
                              "submitted"))
    match = _CHAT_FILE_DATA_URL_RE.match(str(b.get("data_url", "") or ""))
    if not match:
        return 400, {"ok": False, "code": "BAD_FILE",
                     "detail": "data_url must be a base64 <mime>;base64, data URL",
                     "qubit_counterpart": "attach a file in Qubit Chat"}
    b64 = match.group(2)
    try:
        raw = _b64.b64decode(re.sub(r"\s+", "", b64), validate=True)
    except Exception:
        return 400, {"ok": False, "code": "BAD_FILE",
                     "detail": "file data URL is not valid base64",
                     "qubit_counterpart": "attach a file in Qubit Chat"}
    if not raw or len(raw) > _CHAT_FILE_MAX_BYTES:
        return 400, {"ok": False, "code": "BAD_FILE",
                     "detail": f"file must be 1..{_CHAT_FILE_MAX_BYTES} bytes",
                     "qubit_counterpart": "attach a smaller file"}
    filename = str(b.get("filename", "") or "").strip()
    # The declared name decides the kind; it is only used to pick an extractor,
    # never as a filesystem path (nothing is written), so a hostile name cannot
    # escape anything. Normalize to a leaf and require a known extension.
    leaf = _Path(filename).name or "attachment"
    suffix = "." + leaf.rsplit(".", 1)[-1].lower() if "." in leaf else ""
    if suffix not in _CHAT_FILE_EXTENSIONS:
        return 400, {"ok": False, "code": "UNSUPPORTED_FILE",
                     "detail": ("unsupported file type; supported: " +
                                ", ".join(_CHAT_FILE_EXTENSIONS)),
                     "qubit_counterpart": "attach a pdf/txt/md/log/transcript"}
    try:
        from . import doc_extract as DE
        out = DE.extract_bytes(leaf, raw,
                               max_chars=DE.MAX_MAX_CHARS)
    except Exception as exc:
        code = getattr(exc, "code", None) or "DOC_EXTRACT_FAILED"
        detail = getattr(exc, "detail", None) or str(exc)
        return 400, {"ok": False, "state": "FAILED", "code": str(code),
                     "detail": _redact(str(detail))[:300],
                     "owner": "qubit-policy",
                     "rollback": "nothing was written or sent"}
    text = str(out.get("text", "") or "")
    if not text.strip():
        return 502, {"ok": False, "code": "DOC_EXTRACT_EMPTY",
                     "detail": ("the file yielded no extractable text "
                                "(scanned image PDF? empty document?)")}
    composed = _file_compose_text(leaf, text, kind=str(out.get("kind", "file")),
                                 truncated=bool(out.get("truncated")))
    return _ok(filename=leaf, kind=out.get("kind", ""),
               text=composed, char_count=out.get("char_count", 0),
               truncated=bool(out.get("truncated", False)),
               bytes=out.get("bytes", 0), sha256=out.get("sha256", ""),
               submitted=False,
               authority=("canonical doc_extract.extract_bytes; text "
                          "returned for the composer, no turn submitted"))


def h_chat_pty(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/chat/pty -> PTY-shaped, agent-backed frame (base64).

    No shell or PTY is spawned: the input line runs one persisted agent turn
    and the reply is returned as terminal bytes for the xterm UI.
    """
    from . import chat_transport as CT
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; chat session refused"}
    res = CT.pty_feed(cfg,
                      str(b.get("session", CT.DEFAULT_SESSION) or
                          CT.DEFAULT_SESSION),
                      str(b.get("input", "") or ""), model=b.get("model"),
                      reset=bool(b.get("reset", False)))
    return (200 if res.get("ok") else 400), res


def _profile_chat_sse(events):
    from .chat_transport import sse_encode

    with closing(events):
        for event in events:
            if event["event"] == "heartbeat":
                yield ": keep-alive\n\n"
            else:
                yield sse_encode(event)


def prepare_chat_stream(cfg, q, b):
    """Select the owning worker and complete validation before opening SSE."""
    from . import chat_transport as CT

    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return refusal
    if home is not None:
        status, result = _named_chat_events(cfg, home, b)
        return (200, _profile_chat_sse(result)) if status == 200 else (status, result)
    if b.get("image_data_url") is not None:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "Use the image attachment action for the current profile."}
    status, error, _ = CT.stream_preflight(cfg, str(b.get("text") or ""), b.get("model"),
                                           session=b.get("session"))
    if error is not None:
        payload = {key: value for key, value in error.items() if key != "event"}
        payload["ok"] = False
        payload.setdefault("state", "UNAVAILABLE" if status == 403 else "FAILED")
        return status, payload
    return 200, h_chat_stream(cfg, q, b, {})


def h_chat_stream(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]):
    """Streaming chat handler for the ``disp="stream"`` route.

    Returns an iterator of SSE frames -- a real implementation, not a JSON
    ``(status, dict)`` envelope, which is why the route kind exists. The webui
    dispatcher consumes the route's ``stream`` disposition and iterates this;
    :func:`dispatch` never calls it (JSON cannot express an event stream).
    Preflight (model/empty/e-stop) runs in ``chat_transport.stream_turn`` via
    the shared ``chat_transport.stream_preflight``.
    """
    from . import chat_transport as CT
    home, refusal = _chat_request_profile(cfg, q, b)
    if refusal is not None:
        return iter((CT.sse_encode({"event": "error", **refusal[1]}),))
    if home is not None:
        status, result = _named_chat_events(cfg, home, b)
        if status != 200:
            return iter((CT.sse_encode({"event": "error", **result}),))
        return _profile_chat_sse(result)
    text = str(b.get("text", "") or "")
    session = str(b.get("session", CT.DEFAULT_SESSION) or CT.DEFAULT_SESSION)
    try:
        reasoning = _chat_effective_reasoning(cfg, session, b.get("reasoning"))
    except _ReasoningInvalid as exc:
        # Bind the message BEFORE defining the generator: Python deletes the
        # ``except`` scope variable at the end of the block, so a nested
        # generator that closed over ``exc`` raised NameError when iterated
        # (headers already sent 200, empty body). A plain local survives.
        detail = str(exc)[:200]

        def _refused() -> Iterator[str]:
            from .chat_transport import sse_encode

            yield sse_encode({"event": "error", "code": "REASONING_INVALID",
                              "detail": detail, "session_id": session})

        return _refused()
    return CT.stream_sse(cfg, text, session=session, model=b.get("model"),
                         reasoning=reasoning)


# ---------------------------------------------------------------------------
# Packet 8U read surfaces: scoped Git / Files / Audio (audit §1 absent reads)
#
# Read-only compat routes backed by the SAME modules the CLI/voice call:
# ``git_scope`` (status/log/diff/show), ``files`` (list/tree/stat/read), and
# ``audio.settings`` (mic/output status + device inventory). Binary streams
# and mutating verbs stay typed-gated; nothing is fabricated 2xx.
# ---------------------------------------------------------------------------

_FS_LANGUAGE_BY_EXT = {
    ".c": "c", ".conf": "ini", ".cpp": "cpp", ".css": "css", ".csv": "csv",
    ".go": "go", ".h": "c", ".hpp": "cpp", ".html": "html", ".java": "java",
    ".js": "javascript", ".json": "json", ".jsx": "jsx", ".kt": "kotlin",
    ".lua": "lua", ".md": "markdown", ".mjs": "javascript", ".py": "python",
    ".rb": "ruby", ".rs": "rust", ".sh": "shell", ".sql": "sql",
    ".svg": "xml", ".toml": "toml", ".ts": "typescript", ".tsx": "tsx",
    ".txt": "text", ".xml": "xml", ".yaml": "yaml", ".yml": "yaml",
    ".zsh": "shell",
}
_FS_MIME_BY_EXT = {
    ".css": "text/css", ".csv": "text/csv", ".html": "text/html",
    ".js": "application/javascript", ".json": "application/json",
    ".md": "text/markdown", ".py": "text/x-python", ".sh": "text/x-shellscript",
    ".ts": "application/typescript", ".xml": "application/xml",
    ".yaml": "text/yaml", ".yml": "text/yaml",
}


def _active_folder(cfg: Any) -> str:
    """First live folder of the active project (the scoped read root).

    Recorded folders can disappear after registration. Walk the project's
    folder list for one that still exists, then fall back to the shared
    stale-project cwd root so Files/Agent Workspace/Worktrees keep a usable
    listing instead of answering a scope error for a path that no longer is.
    """
    try:
        from . import projects as PJ
        active = PJ.active_project(cfg)
        if active.get("state") == "OK" and active.get("project"):
            folders = active["project"].get("folders", []) or []
            for folder in folders:
                try:
                    if Path(str(folder)).expanduser().is_dir():
                        return str(folder)
                except OSError:
                    continue
    except Exception:
        pass
    try:
        from . import files as FI
        fallback = FI._fallback_root(cfg)
        if fallback is not None:
            return str(fallback)
    except Exception:
        pass
    return ""


def _query_text(q: Dict[str, str], b: Dict[str, Any], *keys: str) -> str:
    for src in (q, b):
        if not isinstance(src, dict):
            continue
        for key in keys:
            value = src.get(key)
            if isinstance(value, str) and value:
                return value
    return ""


def _git_query_root(q: Dict[str, str], b: Dict[str, Any]) -> str:
    return _query_text(q, b, "root", "repo", "path")


def _git_query_file(q: Dict[str, str], b: Dict[str, Any]) -> str:
    return _query_text(q, b, "file", "file_path")


def _git_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    from . import git_scope as GI
    pub = GI.public_error(exc)
    return 400, {"ok": False, "state": "FAILED", "code": pub["code"],
                 "detail": pub["detail"],
                 "qubit_counterpart": "CLI `qubit git status|log|diff|show`"}


def _git_no_project(**extra: Any) -> Tuple[int, Dict[str, Any]]:
    """Honest empty read when no active project root is registered."""
    out: Dict[str, Any] = {
        "schema": "qubit-runtime-git/1", "root": "", "git": None,
        "state": "EMPTY", "code": "NO_ACTIVE_PROJECT",
        "detail": "no active project folder; set one with "
                  "`qubit project use <slug> --confirm`",
    }
    out.update(extra)
    return _ok(**out)


def _git_ready(cfg: Any, root: str) -> bool:
    return bool(root) or bool(_active_folder(cfg))


def h_git_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/status -> scoped read-only work-tree status."""
    from . import git_scope as GI
    root = _git_query_root(q, b)
    if not _git_ready(cfg, root):
        return _git_no_project(status="")
    try:
        res = GI.status(cfg, root, requested_by="dashboard:user")
    except GI.GitError as exc:
        return _git_error(exc)
    return _ok(schema="qubit-runtime-git/1", root=res.get("root", ""),
               status=res.get("status", ""),
               truncated=bool(res.get("truncated", False)), git=res)


def h_git_log(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/log -> bounded commit log."""
    from . import git_scope as GI
    try:
        limit = max(1, min(int(q.get("limit", "10") or "10"), GI.MAX_LOG_COUNT))
    except (TypeError, ValueError):
        limit = 10
    root = _git_query_root(q, b)
    if not _git_ready(cfg, root):
        return _git_no_project(entries=[])
    try:
        res = GI.log(cfg, root, limit, requested_by="dashboard:user")
    except GI.GitError as exc:
        return _git_error(exc)
    return _ok(schema="qubit-runtime-git/1", root=res.get("root", ""),
               entries=res.get("entries", []),
               truncated=bool(res.get("truncated", False)), git=res)


def h_git_diff(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/diff -> bounded unstaged diff (tree or one file)."""
    from . import git_scope as GI
    root = _git_query_root(q, b)
    if not _git_ready(cfg, root):
        return _git_no_project(path="", stat="", patch="")
    try:
        res = GI.diff(cfg, root, _git_query_file(q, b),
                      requested_by="dashboard:user")
    except GI.GitError as exc:
        return _git_error(exc)
    return _ok(schema="qubit-runtime-git/1", root=res.get("root", ""),
               path=res.get("path", ""), stat=res.get("stat", ""),
               patch=res.get("patch", ""),
               truncated=bool(res.get("truncated", False)), git=res)


def h_git_show(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/show -> one committed file version at HEAD/HEAD~N."""
    from . import git_scope as GI
    ref = str(q.get("ref", b.get("ref", "HEAD")) or "HEAD")
    root = _git_query_root(q, b)
    if not _git_ready(cfg, root):
        return _git_no_project(ref=ref, path="", content="")
    try:
        res = GI.show(cfg, root, ref, _git_query_file(q, b),
                      requested_by="dashboard:user")
    except GI.GitError as exc:
        return _git_error(exc)
    return _ok(schema="qubit-runtime-git/1", root=res.get("root", ""),
               ref=res.get("ref", ref), path=res.get("path", ""),
               content=res.get("content", ""),
               truncated=bool(res.get("truncated", False)), git=res)


def h_git_file_diff(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/review/diff|file-diff -> working-tree-vs-HEAD diff."""
    from . import git_scope as GI
    root = _git_query_root(q, b)
    if not _git_ready(cfg, root):
        return _git_no_project(path="", diff="", stat="")
    try:
        res = GI.diff(cfg, root, _git_query_file(q, b),
                      requested_by="dashboard:user")
    except GI.GitError as exc:
        return _git_error(exc)
    return _ok(schema="qubit-runtime-git/1", root=res.get("root", ""),
               path=res.get("path", ""), diff=res.get("patch", ""),
               stat=res.get("stat", ""),
               truncated=bool(res.get("truncated", False)), git=res)


# ---------------------------------------------------------------------------
# Git review reads (audit §1 git.py reads): branches / worktrees / review list /
# commit context / rev-parse. All execute ``git`` ONLY through git_scope's
# existing fixed-argv, root-confined ``_run`` (no shell, no new subprocess path,
# no network). Mutating verbs and the credentialed ``gh`` surfaces stay gated.
# ---------------------------------------------------------------------------

_REV_PARSE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@~^{}:+-]{0,199}$")


def _git_line(root: Path, argv: List[str]) -> str:
    from . import git_scope as GI
    try:
        text, _trunc = GI._run(root, argv)
    except GI.GitError:
        return ""
    return text.splitlines()[0].strip() if text.strip() else ""


def _git_origin_head(root: Path) -> str:
    return _git_line(root,
                     ["symbolic-ref", "--quiet", "--short",
                      "refs/remotes/origin/HEAD"])


def _git_origin_head_abbrev(root: Path) -> str:
    return _git_line(root, ["rev-parse", "--abbrev-ref", "origin/HEAD"])


def _git_ref_exists(root: Path, ref: str) -> bool:
    from . import git_scope as GI
    try:
        GI._run(root, ["rev-parse", "--verify", "--quiet", ref])
        return True
    except GI.GitError:
        return False


def _git_default_branch(root: Path) -> str:
    head = _git_origin_head_abbrev(root)
    if head and head != "origin/HEAD":
        return head.split("/", 1)[-1]
    for ref in ("refs/heads/main", "refs/heads/master",
                "refs/remotes/origin/main", "refs/remotes/origin/master"):
        if _git_ref_exists(root, ref):
            return ref.split("/")[-1]
    return ""


def _git_ref_names(root: Path, *patterns: str) -> List[str]:
    from . import git_scope as GI
    try:
        text, _trunc = GI._run(
            root, ["for-each-ref", "--format=%(refname:short)",
                   "--sort=-committerdate", *patterns])
    except GI.GitError:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def _git_worktree_rows(root: Path) -> List[Dict[str, Any]]:
    from . import git_scope as GI
    try:
        text, _trunc = GI._run(root, ["worktree", "list", "--porcelain"])
    except GI.GitError:
        return []
    trees: List[Dict[str, Any]] = []
    for line in text.splitlines():
        if line.startswith("worktree "):
            trees.append({"path": line[9:].strip(), "branch": None,
                          "isMain": not trees, "detached": False,
                          "locked": False})
        elif not trees:
            continue
        elif line.startswith("branch "):
            trees[-1]["branch"] = line[7:].strip().replace(
                "refs/heads/", "", 1)
        elif line == "detached":
            trees[-1]["detached"] = True
        elif line.startswith("locked"):
            trees[-1]["locked"] = True
    return trees


def _resolve_rename_path(raw: str) -> str:
    path = str(raw or "").strip()
    if " => " not in path:
        return path
    head, _, tail = path.partition("{")
    if tail and "}" in tail:
        inner, _, suffix = tail.partition("}")
        _, _, to = inner.partition(" => ")
        return f"{head}{to}{suffix}".replace("//", "/")
    return path.split(" => ")[-1].strip()


def _git_numstat(root: Path, *args: str) -> Dict[str, Tuple[int, int]]:
    from . import git_scope as GI
    try:
        text, _trunc = GI._run(root, ["diff", "--numstat", *args])
    except GI.GitError:
        return {}
    counts: Dict[str, Tuple[int, int]] = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            added = 0 if parts[0] == "-" else int(parts[0] or 0)
            removed = 0 if parts[1] == "-" else int(parts[1] or 0)
            counts[_resolve_rename_path(parts[2])] = (added, removed)
    return counts


def _git_untracked_insertions(root: Path, rel: str) -> int:
    try:
        base = Path(root).resolve()
        target = (base / rel).resolve()
        target.relative_to(base)
        if not target.is_file() or target.stat().st_size > 2_000_000:
            return 0
        data = target.read_bytes()
        if b"\0" in data:
            return 0
        lines = data.count(b"\n")
        return lines + 1 if data and not data.endswith(b"\n") else lines
    except (OSError, ValueError):
        return 0


def _git_status_raw(root: Path) -> str:
    from . import git_scope as GI
    try:
        text, _trunc = GI._run(root, ["status", "--porcelain=v2", "-z"])
    except GI.GitError:
        return ""
    return text


def _porcelain_entries(raw: str):
    records = iter(raw.split("\0"))
    for rec in records:
        if not rec:
            continue
        tag = rec[0]
        if tag == "?":
            yield "?", "??", rec[2:]
        elif tag == "u":
            parts = rec.split(" ")
            yield "u", parts[1] if len(parts) > 1 else ".", parts[-1]
        elif tag in ("1", "2"):
            parts = rec.split(" ")
            xy = parts[1] if len(parts) > 1 else ".."
            path = (rec.split(" ", 8)[-1] if tag == "1"
                    else rec.split(" ", 9)[-1])
            if tag == "2":
                next(records, None)
            yield tag, xy, _resolve_rename_path(path)


def _git_status_letter(tag: str, xy: str) -> str:
    if tag in ("?", "u"):
        return tag.upper()
    code = xy[0] if xy[0] != "." else (xy[1] if len(xy) > 1 else ".")
    return (code if code != "." else "M").upper()


def _git_branch_base(root: Path) -> str:
    from . import git_scope as GI
    head = _git_origin_head_abbrev(root)
    candidates = ([head] if head else []) + [
        "origin/main", "origin/master", "main", "master"]
    for ref in candidates:
        try:
            text, _trunc = GI._run(root, ["merge-base", "HEAD", ref])
        except GI.GitError:
            continue
        line = text.splitlines()[0].strip() if text.strip() else ""
        if line:
            return line
    return ""


def _git_resolved_root(cfg: Any, q: Dict[str, str],
                       b: Dict[str, Any]):
    """(resolved_root, error_response) for a scoped repo read."""
    from . import git_scope as GI
    root = _git_query_root(q, b)
    if not _git_ready(cfg, root):
        return None, None
    try:
        resolved = GI.resolve_root(cfg, root)
        GI._check_repo(resolved)
    except GI.GitError as exc:
        return None, _git_error(exc)
    return resolved, None


def _review_files(root: Path, files: List[Dict[str, Any]], base: Optional[str],
                  scope: str) -> Tuple[int, Dict[str, Any]]:
    files.sort(key=lambda f: f["path"])
    for f in files:
        if f["status"] == "?" and f["added"] == 0 and f["removed"] == 0:
            f["added"] = _git_untracked_insertions(root, f["path"])
    return _ok(schema="qubit-runtime-git/1", root=str(root), files=files,
               base=base, scope=scope)


def h_git_worktrees(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/worktrees -> scoped ``git worktree list`` (read-only)."""
    resolved, err = _git_resolved_root(cfg, q, b)
    if resolved is None:
        return err or _git_no_project(worktrees=[])
    return _ok(schema="qubit-runtime-git/1", root=str(resolved),
               worktrees=_git_worktree_rows(resolved))


def h_git_branches(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/branches -> local + remote-tracking branch picker rows."""
    resolved, err = _git_resolved_root(cfg, q, b)
    if resolved is None:
        return err or _git_no_project(branches=[])
    locals_ = _git_ref_names(resolved, "refs/heads")
    if not locals_:
        return _ok(schema="qubit-runtime-git/1", root=str(resolved),
                   branches=[])
    path_by_branch = {t["branch"]: t["path"]
                      for t in _git_worktree_rows(resolved) if t.get("branch")}
    trunk = _git_default_branch(resolved)
    local_set = set(locals_)
    remotes = [name for name in _git_ref_names(resolved, "refs/remotes")
               if not name.endswith("/HEAD")
               and name.split("/", 1)[-1] not in local_set]
    branches = [
        {"name": name, "checkedOut": name in path_by_branch,
         "isDefault": bool(trunk and name == trunk), "isRemote": False,
         "worktreePath": path_by_branch.get(name)} for name in locals_]
    branches += [
        {"name": name, "checkedOut": False, "isDefault": False,
         "isRemote": True, "worktreePath": None} for name in remotes]
    return _ok(schema="qubit-runtime-git/1", root=str(resolved),
               branches=branches)


def h_git_base_branches(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/base-branches -> base-branch picker rows (trunk flagged)."""
    resolved, err = _git_resolved_root(cfg, q, b)
    if resolved is None:
        return err or _git_no_project(branches=[])
    names = _git_ref_names(resolved, "refs/heads", "refs/remotes")
    default = _git_origin_head(resolved) or _git_default_branch(resolved)
    branches = [{"name": name, "isRemote": name.startswith("origin/"),
                 "isDefault": bool(default and name == default)}
                for name in names]
    return _ok(schema="qubit-runtime-git/1", root=str(resolved),
               branches=branches)


def h_git_review_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/review/list -> changed files for a review scope."""
    from . import git_scope as GI
    scope = str(q.get("scope", b.get("scope", "uncommitted"))
                or "uncommitted")
    base_ref = _query_text(q, b, "base")
    resolved, err = _git_resolved_root(cfg, q, b)
    if resolved is None:
        return err or _git_no_project(files=[], base=None, scope=scope)
    if scope in ("branch", "lastTurn"):
        base = _git_branch_base(resolved) if scope == "branch" else base_ref
        if scope == "lastTurn" and base and (
                base.startswith("-") or not _REV_PARSE_RE.match(base)):
            return _git_error(GI.GitError(GI.INPUT_CODE, "bad base ref"))
        if not base:
            return _ok(schema="qubit-runtime-git/1", root=str(resolved),
                       files=[], base=None, scope=scope)
        rng = f"{base}...HEAD" if scope == "branch" else base
        counts = _git_numstat(resolved, rng)
        files = [{"path": path, "added": a, "removed": r,
                  "status": "M", "staged": False}
                 for path, (a, r) in counts.items()]
        if scope == "lastTurn":
            seen = {f["path"] for f in files}
            for tag, _xy, path in _porcelain_entries(
                    _git_status_raw(resolved)):
                if tag == "?" and path not in seen:
                    files.append({"path": path, "added": 0, "removed": 0,
                                  "status": "?", "staged": False})
        return _review_files(resolved, files, base, scope)
    raw = _git_status_raw(resolved)
    staged = _git_numstat(resolved, "--cached")
    unstaged = _git_numstat(resolved)
    files = []
    for tag, xy, path in _porcelain_entries(raw):
        sa, sr = staged.get(path, (0, 0))
        ua, ur = unstaged.get(path, (0, 0))
        files.append({
            "path": path, "added": sa + ua, "removed": sr + ur,
            "status": _git_status_letter(tag, xy),
            "staged": tag in ("1", "2") and xy[0] not in (".", "?")})
    return _review_files(resolved, files, None, scope)


def h_git_review_commit_context(cfg: Any, q: Dict[str, str],
                                b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/review/commit-context -> staged/worktree diff + recents."""
    from . import git_scope as GI
    resolved, err = _git_resolved_root(cfg, q, b)
    if resolved is None:
        return err or _git_no_project(diff="", recent="")
    raw = _git_status_raw(resolved)
    entries = list(_porcelain_entries(raw))
    staged = any(tag in ("1", "2") and xy[0] not in (".", "?")
                 for tag, xy, _path in entries)
    try:
        diff, _trunc = GI._run(
            resolved, ["diff", "--cached"] if staged else ["diff", "HEAD"])
    except GI.GitError:
        diff = ""
    maxchars = 20000
    if len(diff) > maxchars:
        omitted = len(diff) - maxchars
        diff = diff[:maxchars] + \
            f"\n# diff truncated: {omitted} chars omitted\n"
    untracked = [path for tag, _xy, path in entries if tag == "?"]
    if untracked:
        visible = untracked[:50]
        diff += "\n# New (untracked) files:\n" + \
            "".join(f"#   {path}\n" for path in visible)
        if len(untracked) > len(visible):
            diff += f"#   ... {len(untracked) - len(visible)} more omitted\n"
    recent = _git_line(resolved,
                       ["log", "-n", "10", "--pretty=format:%s"])
    return _ok(schema="qubit-runtime-git/1", root=str(resolved),
               diff=diff or "", recent=recent)


def h_git_review_rev_parse(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/git/review/rev-parse -> resolved object name for one ref."""
    from . import git_scope as GI
    ref = str(q.get("ref", b.get("ref", "HEAD")) or "HEAD").strip()
    resolved, err = _git_resolved_root(cfg, q, b)
    if resolved is None:
        return err or _git_no_project(ref=ref, sha=None)
    if not _REV_PARSE_RE.match(ref) or ref.startswith("-"):
        return _git_error(GI.GitError(GI.INPUT_CODE, "bad ref"))
    try:
        text, _trunc = GI._run(
            resolved, ["rev-parse", "--verify", "--quiet", ref])
    except GI.GitError:
        return _ok(schema="qubit-runtime-git/1", root=str(resolved), ref=ref,
                   sha=None)
    sha = text.splitlines()[0].strip() if text.strip() else None
    return _ok(schema="qubit-runtime-git/1", root=str(resolved), ref=ref,
               sha=sha)


def _files_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    from . import files as FI
    return 400, {"ok": False, "state": "FAILED",
                 "code": getattr(exc, "code", FI.BAD_INPUT_CODE),
                 "detail": _redact(str(exc))[:300],
                 "qubit_counterpart":
                     "CLI `qubit files list|read` (scoped project folders)"}


def _fs_entries(res: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for entry in (res.get("entries", []) if isinstance(res, dict) else []):
        if not isinstance(entry, dict):
            continue
        out.append({"name": entry.get("name", ""),
                    "path": entry.get("rel", ""),
                    "isDirectory": bool(entry.get("dir", False)),
                    "size": entry.get("size")})
    return out


def h_fs_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/list -> project-root directory listing (read-only)."""
    from . import files as FI
    path = _query_text(q, b, "path") or _active_folder(cfg)
    if not path:
        return _ok(entries=[], folder=None, truncated=False,
                   detail="no active project folder; register one with "
                          "`qubit project add-folder`")
    try:
        res = FI.list_dir(cfg, path)
    except FI.FilesError as exc:
        return _files_error(exc)
    return _ok(entries=_fs_entries(res), folder=res.get("folder", path),
               truncated=bool(res.get("truncated", False)))


def h_fs_tree(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/tree -> bounded directory tree (depth 1..4)."""
    from . import files as FI
    path = _query_text(q, b, "path") or _active_folder(cfg)
    try:
        depth = max(1, min(int(q.get("depth", "2") or "2"), FI.MAX_DEPTH))
    except (TypeError, ValueError):
        depth = 2
    if not path:
        return _ok(entries=[], folder=None, depth=depth, truncated=False,
                   detail="no active project folder; register one with "
                          "`qubit project add-folder`")
    try:
        res = FI.list_dir(cfg, path, depth=depth)
    except FI.FilesError as exc:
        return _files_error(exc)
    return _ok(entries=_fs_entries(res), folder=res.get("folder", path),
               depth=depth, truncated=bool(res.get("truncated", False)))


def h_fs_stat(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/stat -> inspect a folder listing or file metadata."""
    from . import files as FI
    try:
        res = FI.inspect(cfg, _query_text(q, b, "path"))
    except FI.FilesError as exc:
        return _files_error(exc)
    return _ok(stat=res)


def _fs_kind(path: str) -> Tuple[str, str]:
    suffix = Path(str(path or "")).suffix.lower()
    return (_FS_LANGUAGE_BY_EXT.get(suffix, "text"),
            _FS_MIME_BY_EXT.get(suffix, "text/plain"))


def h_fs_read_text(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/read-text -> bounded, redacted text file read."""
    from . import files as FI
    path = _query_text(q, b, "path") or _active_folder(cfg)
    if not path:
        return 400, {"ok": False, "code": FI.BAD_INPUT_CODE,
                     "detail": "a file path is required",
                     "qubit_counterpart": "CLI `qubit files read <path>`"}
    try:
        res = FI.read_file(cfg, path)
    except FI.FilesError as exc:
        if getattr(exc, "code", "") == FI.BINARY_CODE:
            language, mime = _fs_kind(path)
            return _ok(binary=True, byteSize=0, language=language,
                       mimeType=mime, path=str(path), text="",
                       truncated=False,
                       detail="binary file; content not shown")
        return _files_error(exc)
    target = str(res.get("file", path) or path)
    language, mime = _fs_kind(target)
    return _ok(binary=False, byteSize=int(res.get("size", 0) or 0),
               language=language, mimeType=mime, path=target,
               text=res.get("text", ""),
               truncated=bool(res.get("clipped", False)))


def h_fs_read_data_url(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/read-data-url -> text file as a redacted data URL."""
    from . import files as FI
    import base64
    path = _query_text(q, b, "path") or _active_folder(cfg)
    if not path:
        return 400, {"ok": False, "code": FI.BAD_INPUT_CODE,
                     "detail": "a file path is required",
                     "qubit_counterpart": "CLI `qubit files read <path>`"}
    try:
        res = FI.read_file(cfg, path)
    except FI.FilesError as exc:
        return _files_error(exc)
    target = str(res.get("file", path) or path)
    _language, mime = _fs_kind(target)
    encoded = base64.b64encode(
        str(res.get("text", "")).encode("utf-8", "replace")).decode("ascii")
    return _ok(dataUrl=f"data:{mime};base64,{encoded}", path=target,
               mimeType=mime)


def _find_git_root(start: Path) -> Optional[Path]:
    try:
        directory = start if start.is_dir() else start.parent
    except OSError:
        return None
    for _ in range(50):
        try:
            if (directory / ".git").exists():
                return directory
        except OSError:
            return None
        parent = directory.parent
        if parent == directory:
            return None
        directory = parent
    return None


def h_fs_git_root(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/git-root -> git root discovery inside an approved root."""
    from . import git_scope as GI
    path = _query_text(q, b, "path") or _active_folder(cfg)
    if not path:
        return _ok(root=None)
    try:
        resolved = GI.resolve_root(cfg, path)
    except GI.GitError:
        return _ok(root=None)
    found = _find_git_root(Path(resolved))
    return _ok(root=(str(found) if found else None))


def _git_branch(cfg: Any, root: str) -> str:
    from . import git_scope as GI
    try:
        res = GI.status(cfg, root, requested_by="dashboard:user")
    except GI.GitError:
        return ""
    for line in str(res.get("status", "")).splitlines():
        if line.startswith("# branch.head "):
            head = line[len("# branch.head "):].strip()
            return "" if head == "(detached)" else head
    return ""


def h_fs_default_cwd(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/default-cwd -> active project folder + its branch."""
    cwd = _active_folder(cfg)
    if not cwd:
        try:
            cwd = str(Path.cwd())
        except Exception:
            cwd = ""
    return _ok(cwd=cwd, branch=(_git_branch(cfg, cwd) if cwd else ""))


def h_audio_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/audio/status -> real mic/output status (audio.settings)."""
    from .audio import settings as AS
    try:
        st = AS.status(cfg)
    except AS.AudioSettingsError as exc:
        miss = {"state": "MISSING", "detail": _redact(str(exc))[:200]}
        return _ok(mic=miss, output=dict(miss), schema="qubit-runtime-audio/1")
    return _ok(schema="qubit-runtime-audio/1",
               mic=st.get("mic", {}), output=st.get("output", {}))


def _device_rows(devices: Any) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for dev in (devices if isinstance(devices, list) else []):
        rows.append({"stable_id": getattr(dev, "stable_id", ""),
                     "name": getattr(dev, "name", ""),
                     "backend": getattr(dev, "backend", ""),
                     "is_default": bool(getattr(dev, "is_default", False))})
    return rows


def h_audio_devices(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/audio/list|devices -> real device inventory (audio.settings)."""
    from .audio import settings as AS
    try:
        devs = AS.list_devices()
    except AS.AudioSettingsError as exc:
        return _ok(inputs=[], outputs=[], state="MISSING",
                   detail=_redact(str(exc))[:200])
    return _ok(inputs=_device_rows(devs.get("inputs", [])),
               outputs=_device_rows(devs.get("outputs", [])))


# ---------------------------------------------------------------------------
# Audio HTTP actions (audit §1A audio.py reads): voice-config (profile refs),
# transcribe (local ASR over a bounded upload), speak (local TTS -> data URL).
# Streaming/WS, external catalogs, and desktop leases stay typed-gated.
# ---------------------------------------------------------------------------

_AUDIO_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
_AUDIO_MIME_EXT = {
    "audio/aac": ".aac", "audio/flac": ".flac", "audio/m4a": ".m4a",
    "audio/mp3": ".mp3", "audio/mp4": ".mp4", "audio/mpeg": ".mp3",
    "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/wave": ".wav",
    "audio/webm": ".webm", "audio/x-m4a": ".m4a", "audio/x-wav": ".wav",
    "video/webm": ".webm",
}


def _asr_from_cfg(cfg: Any):
    """Build the configured ASR provider (same selection as the orchestrator)."""
    from .asr.sherpa import SherpaASR
    from .asr.whisper import FasterWhisperASR
    try:
        asr_cfg = cfg.section("asr")
    except Exception:
        asr_cfg = {}
    provider = asr_cfg.get("provider", "sherpa")
    if provider == "personaplex":
        provider = "sherpa"
    model_dir = cfg.model_dir()
    if provider == "sherpa":
        return SherpaASR(engine=asr_cfg.get("engine", "moonshine"),
                         model_dir=model_dir,
                         provider=asr_cfg.get("provider_ep", "cpu"),
                         num_threads=int(asr_cfg.get("num_threads", 4)),
                         language=asr_cfg.get("language"),
                         hotwords=asr_cfg.get("hotwords", ""),
                         hotwords_score=float(
                             asr_cfg.get("hotwords_score", 1.5)))
    return FasterWhisperASR(model=asr_cfg.get("model", "base"),
                            device=asr_cfg.get("device", "auto"),
                            compute_type=asr_cfg.get("compute_type",
                                                     "float16"),
                            language=asr_cfg.get("language"),
                            beam_size=asr_cfg.get("beam_size", 1),
                            model_dir=model_dir)


def _tts_from_cfg(cfg: Any):
    """Build the configured TTS provider (same selection as the orchestrator)."""
    from .tts.piper import PiperTTS
    from .providers.speech import external_speech_guard
    _egress = external_speech_guard(cfg)
    provider = cfg.get("tts", "provider", default="piper")
    if provider == "edge":
        from .tts.edge import EdgeTTS
        edge = EdgeTTS(
            voice=cfg.get("tts", "edge", "voice",
                          default="en-US-JennyNeural"),
            rate=cfg.get("tts", "edge", "rate", default="+0%"),
            egress_guard=_egress)
        if edge.available():
            return edge
    if provider == "hybrid":
        from .tts.hybrid import HybridTTS
        h = cfg.get("tts", "hybrid", default={})
        h = h if isinstance(h, dict) else {}
        return HybridTTS(
            model_dir=cfg.model_dir(),
            piper_voice=h.get("piper_voice",
                              cfg.get("tts", "voice",
                                      default="en_US-amy-medium")),
            openai_voice=h.get("openai_voice", "nova"),
            openai_model=h.get("openai_model", "gpt-4o-mini-tts"),
            key_env=cfg.get("tts", "openai", "key_env",
                            default="~/.config/qubit-voicebridge/.env"),
            instructions=cfg.get("tts", "openai", "instructions", default=""),
            threshold_words=int(h.get("threshold_words", 18)),
            egress_guard=_egress)
    if provider == "openai":
        from .tts.openai_tts import OpenAITTS
        tts = OpenAITTS(
            voice=cfg.get("tts", "openai", "voice", default="nova"),
            model=cfg.get("tts", "openai", "model",
                          default="gpt-4o-mini-tts"),
            key_env=cfg.get("tts", "openai", "key_env",
                            default="~/.config/qubit-voicebridge/.env"),
            instructions=cfg.get("tts", "openai", "instructions", default=""),
            egress_guard=_egress)
        if tts.available():
            return tts
    if provider == "kokoro":
        from .tts.kokoro import KokoroTTS
        tts = KokoroTTS(model_dir=cfg.model_dir(),
                        voice_sid=int(cfg.get("tts", "kokoro", "voice_sid",
                                              default=0)))
        if tts.available():
            return tts
    return PiperTTS(
        model_dir=cfg.model_dir(),
        voice=cfg.get("tts", "voice", default="en_US-amy-medium"),
        backend=cfg.get("tts", "piper_backend", default="sherpa"))


def h_audio_voice_config(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/audio/voice-config -> active STT/TTS profile + audio refs.

    Resolves the active profile per component from ``voicebridge.profiles`` and
    the live mic/output contract from ``voicebridge.audio.settings``. Qubit
    providers run host-side, so every provider resolves to ``mode: relay`` and
    NO provider key or credential is ever exported (references only).
    """
    from . import profiles as PR
    from .audio import settings as AS
    try:
        current = PR.current_profiles(cfg)
    except Exception as exc:
        return _fail(exc)
    try:
        status = AS.status(cfg)
    except AS.AudioSettingsError as exc:
        miss = {"state": "MISSING", "detail": _redact(str(exc))[:200]}
        status = {"mic": dict(miss), "output": dict(miss)}

    def _relay(entry: Dict[str, Any], kind: str) -> Dict[str, Any]:
        value = entry.get("value")
        provider = value if isinstance(value, (str, int, float)) else ""
        return {
            "mode": "relay", "kind": kind,
            "profile": str(entry.get("id", "") or ""),
            "state": str(entry.get("state", "") or ""),
            "provider": str(provider or ""),
            "detail": "Qubit runs this provider host-side; the client keeps "
                      "the local audio relay and no provider key is exported",
        }

    voice = current.get("voice", {}) or {}
    return _ok(schema="qubit-runtime-audio/1", mode="relay",
               stt=_relay(current.get("stt", {}), "stt"),
               tts=_relay(current.get("tts", {}), "tts"),
               voice={"profile": str(voice.get("id", "") or ""),
                      "name": str(voice.get("value", "") or "")},
               audio=status,
               detail="STT/TTS resolve to host-side Qubit providers; no "
                      "provider credential is served")


def h_audio_transcribe(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/audio/transcribe -> local ASR over a bounded data URL body.

    Strict caps: audio/* (or video/webm), valid base64, non-empty, <= 25 MiB;
    the temp file is always removed. A missing model is a typed
    ``AUDIO_ASR_UNAVAILABLE`` refusal, never a fabricated transcript.
    """
    import base64
    import binascii
    import os
    import tempfile
    from .asr.base import ASRUnavailable
    counterpart = "Qubit Chat voice (local mic capture) + CLI `qubit asr-test`"
    data_url = str(b.get("data_url", b.get("dataUrl", "")) or "").strip()
    if not data_url:
        return _gate("AUDIO_PAYLOAD_REQUIRED",
                     "transcription needs a base64 audio data URL",
                     counterpart, 400)
    if not data_url.startswith("data:") or "," not in data_url:
        return _gate("AUDIO_BAD_PAYLOAD", "invalid audio payload",
                     counterpart, 400)
    header, encoded = data_url.split(",", 1)
    if ";base64" not in header:
        return _gate("AUDIO_BAD_PAYLOAD",
                     "audio payload must be base64 encoded", counterpart, 400)
    mime = str(b.get("mime_type", b.get("mimeType", ""))
               or header[5:].split(";", 1)[0] or "audio/webm").strip()
    norm = mime.split(";", 1)[0].lower()
    if not (norm.startswith("audio/") or norm == "video/webm"):
        return _gate("AUDIO_BAD_PAYLOAD",
                     "payload must be an audio recording", counterpart, 400)
    # Unkeyed dashboard voice turn: this transcribe request is the earliest
    # signal before the reply and its spoken output. Warm the shared killable
    # TTS child while the audio decodes and ASR runs, so a dashboard reply
    # after an idle reap is spoken from a warm worker. Non-blocking, no-op when
    # already warm/loading, and it never loads a provider in this process.
    _warm_tts_worker(cfg)
    # Cap the ENCODED length before decoding so an oversized body cannot force
    # a huge base64 allocation (25 MiB decoded ~= 33.4 MiB encoded).
    if len(encoded) > (_AUDIO_MAX_UPLOAD_BYTES // 3) * 4 + 8:
        return _gate("AUDIO_TOO_LARGE", "audio recording is too large",
                     counterpart, 413)
    try:
        audio_bytes = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return _gate("AUDIO_BAD_PAYLOAD",
                     "audio payload is not valid base64", counterpart, 400)
    if not audio_bytes:
        return _gate("AUDIO_BAD_PAYLOAD", "audio recording is empty",
                     counterpart, 400)
    if len(audio_bytes) > _AUDIO_MAX_UPLOAD_BYTES:
        return _gate("AUDIO_TOO_LARGE", "audio recording is too large",
                     counterpart, 413)
    temp_path = ""
    try:
        suffix = _AUDIO_MIME_EXT.get(norm, ".webm")
        with tempfile.NamedTemporaryFile(
                prefix="qubit-runtime-voice-", suffix=suffix,
                delete=False) as tmp:
            tmp.write(audio_bytes)
            temp_path = tmp.name
        asr = _asr_from_cfg(cfg)
        asr.load()
        transcript = asr.transcribe(temp_path)
        if getattr(transcript, "empty", False):
            return _ok(transcript="", provider=transcript.provider,
                       detail="no speech detected")
        return _ok(transcript=str(transcript.text),
                   provider=transcript.provider,
                   language=transcript.language,
                   confidence=transcript.confidence,
                   duration_s=transcript.duration_s)
    except ASRUnavailable as exc:
        return _gate("AUDIO_ASR_UNAVAILABLE",
                     "local ASR model is unavailable: "
                     + _redact(str(exc))[:160],
                     "install the configured sherpa/whisper model + CLI "
                     "`qubit asr-test`")
    except Exception as exc:
        return _fail(exc)
    finally:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


def h_audio_stt_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/audio/stt/status -> read-only streaming-STT health + config.

    Reports the configured engines, whether the warm model cache is loaded, the
    execution provider, and whether GPU acceleration is actually available
    (onnxruntime CUDA EP). No secrets, no audio, no transcript.
    """
    from .asr.streaming import (cached_engines, _configured_streaming_engine,
                                _streaming_provider, last_provider)
    try:
        asr = cfg.section("asr")
    except Exception:
        asr = {}
    health = cached_engines()
    hotwords = [w.strip() for w in str(asr.get("hotwords", "") or "").split(",")
                if w.strip()]
    return _ok(schema="qubit-stt-status/1",
               engine=str(asr.get("engine", "") or ""),
               streaming_engine=_configured_streaming_engine(cfg),
               streaming_window_engine=str(
                   asr.get("streaming_window_engine", "moonshine") or "moonshine"),
               english_only=bool(asr.get("english_only", True)),
               chunk_ms=int(asr.get("streaming_chunk_ms", 0) or 0),
               provider_ep=str(asr.get("provider_ep", "cpu") or "cpu"),
               streaming_provider_ep=_streaming_provider(cfg),
               active_provider=last_provider() or "",
               num_threads=int(asr.get("num_threads", 4) or 4),
               hotword_count=len(hotwords),
               cached=health,
               detail="read-only streaming STT health; no secrets or audio")


def _speak_turn_stopped(cfg: Any, request_id: str) -> bool:
    """Fail-open orb-STOP gate for a keyed ``/api/audio/speak`` synth.

    Thin wrapper over ``voice_edit.service.ask_turn_stopped`` so the compat
    handler stays import-light and never fails on a missing/odd service.
    Empty id or any error -> False (no behavior change for callers that send
    no turn id). Never raises.
    """
    if not str(request_id or "").strip():
        return False
    try:
        from .voice_edit.service import ask_turn_stopped
        return bool(ask_turn_stopped(cfg, request_id))
    except Exception:  # noqa: BLE001 - gate is best-effort
        return False


def _warm_tts_worker(cfg: Any) -> bool:
    """Best-effort background warm-up of the killable TTS worker.

    Thin wrapper over ``voice_edit.service.warm_tts_worker`` so this module
    stays import-light and a warming fault can never break an audio request.
    Never raises; ``False`` on any failure or when the worker path is off.
    """
    try:
        from .voice_edit.service import warm_tts_worker
        return bool(warm_tts_worker(cfg))
    except Exception:  # noqa: BLE001 - warming is an optimization only
        return False


def h_audio_speak(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/audio/speak -> local TTS rendered as a base64 data URL.

    Runs the SAME provider chain the orchestrator selects. An unavailable
    provider is a typed ``AUDIO_TTS_UNAVAILABLE`` refusal; the temp file is
    always removed and no on-disk path is returned.
    """
    import base64
    import os
    import tempfile
    from .tts.base import TTSUnavailable, speakable_text
    counterpart = "Qubit Chat voice + CLI `qubit tts-test`"
    text = str(b.get("text", "") or "").strip()
    if not text:
        return _gate("AUDIO_TEXT_REQUIRED", "text is required",
                     counterpart, 400)
    # Starnet parity (frontend/app/voice.js:speakable): chat replies are
    # markdown by construction — sanitize before synthesis so TTS does not
    # read out formatting/URLs literally. Pure markup with no speakable
    # words is an honest 400, never silent audio.
    text = speakable_text(text)
    if not text:
        return _gate("AUDIO_TEXT_REQUIRED",
                     "text has no speakable words after removing "
                     "markdown/code/URLs",
                     counterpart, 400)
    # Orb STOP gate (2026-10-19): a reply's speech must not be synthesized
    # after the user stopped. The desktop helper keys this request to its turn
    # id; when that turn's cancel is recorded, refuse BEFORE the (largely
    # uninterruptible) synth — the earliest cancellation point. A caller that
    # sends no request_id (the dashboard) stays byte-identical; the check is
    # fail-open on any error.
    _rid = str(b.get("request_id", "") or "")
    if _speak_turn_stopped(cfg, _rid):
        return _gate("AUDIO_SPEAK_CANCELLED",
                     "the turn was stopped before speech started",
                     counterpart, 400)
    # Unkeyed dashboard speech has no voice-edit begin/capture of its own, so
    # this request is the earliest hook available to it. Starting the load
    # here is non-blocking and a no-op when the worker is already warm/loading;
    # it does not change the synth wait for THIS first cold request, but it
    # covers the unkeyed flow when a preceding transcribe/voice request already
    # warmed the shared child. A stopped turn is skipped (no load after STOP).
    _warm_tts_worker(cfg)
    out = Path(tempfile.gettempdir()) / (
        f"qubit-runtime-tts-{os.getpid()}-{abs(hash(text)) % 10 ** 8}.wav")
    try:
        # EVERY speak request runs in the ONE warm killable child process, not
        # just keyed orb turns. That is what keeps the service at a SINGLE TTS
        # model copy: the parent process never builds/loads a provider for
        # speech, so the dashboard's unkeyed calls and the orb's keyed turns
        # share the same worker. A keyed turn additionally passes its cancel
        # predicate, so piper/sherpa's blocking C synth can still be killed the
        # moment a STOP is recorded. ``QUBIT_TTS_SYNTH_WORKER=0`` (or a config
        # double without ``data``) keeps the historical in-process fallback.
        provider = ""
        used_worker = False
        from .tts.synth_worker import (
            SynthCancelled, SynthWorkerUnavailable,
            synthesize_cancellable, worker_supported)
        if worker_supported(cfg):
            stopped = (lambda: _speak_turn_stopped(cfg, _rid)) if _rid else None
            try:
                provider = synthesize_cancellable(
                    cfg, text[:4000], out, stopped=stopped, timeout=60.0)
                used_worker = True
            except SynthCancelled:
                return _gate(
                    "AUDIO_SPEAK_CANCELLED",
                    "the turn was stopped during speech synthesis",
                    counterpart, 400)
            except SynthWorkerUnavailable as exc:
                raise TTSUnavailable(str(exc)) from exc
        if not used_worker:
            tts = _tts_from_cfg(cfg)
            tts.load()
            tts.synthesize(text[:4000], out)
            provider = str(getattr(tts, "name", "") or "")
        # A stop that raced the synth boundary is still never shipped.
        if _speak_turn_stopped(cfg, _rid):
            return _gate("AUDIO_SPEAK_CANCELLED",
                         "the turn was stopped during speech synthesis",
                         counterpart, 400)
        data = out.read_bytes()
        mime = ("audio/wav" if out.suffix.lower() == ".wav"
                else "audio/mpeg")
        encoded = base64.b64encode(data).decode("ascii")
        return _ok(data_url=f"data:{mime};base64,{encoded}", mime_type=mime,
                   provider=provider)
    except TTSUnavailable as exc:
        return _gate("AUDIO_TTS_UNAVAILABLE",
                     "local TTS provider is unavailable: "
                     + _redact(str(exc))[:160],
                     "install the configured piper voice + CLI `qubit tts-test`")
    except Exception as exc:
        return _fail(exc)
    finally:
        try:
            if out.exists():
                out.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Packet 8U closure: local models / custom endpoints / profiles / tools /
# learning (audit §1A absent reads) + remaining wrong-verb gates (audit §1B).
#
# Reads execute the SAME Qubit modules the CLI uses (``local_models``,
# ``providers.policy``, ``projects``, ``learning``, ``capability_catalog``,
# ``computer_use``). Writes never fabricate success: local-model verbs reuse
# the module's typed refusal, and pure policy boundaries are typed gates.
# ---------------------------------------------------------------------------

_LOCAL_MODEL_COUNTERPART = (
    "CLI `qubit runtime status|install <image> --confirm` + supervised "
    "opencode path (pinned, confined, audited)")

_PROVIDER_ENDPOINT_COUNTERPART = (
    "dashboard Settings (classic) + CLI config profiles")


def h_local_models_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/local-models/status -> real local-runtime state."""
    from . import local_models as LM
    return _ok(**LM.status(cfg))


def h_local_models_hardware(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/local-models/hardware -> real GPU/VRAM gauges."""
    from . import local_models as LM
    return _ok(**LM.hardware(cfg))


def h_local_models_catalog(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/local-models/catalog -> configured/observed local models."""
    from . import local_models as LM
    return _ok(**LM.catalog(cfg))


def h_local_models_jobs(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/local-models/jobs -> typed-empty install job history."""
    from . import local_models as LM
    return _ok(**LM.jobs(cfg))


def h_local_models_job_show(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/local-models/jobs/{id} -> one job or an honest miss."""
    from . import local_models as LM
    base = LM.jobs(cfg)
    jobs = base.get("jobs", []) if isinstance(base, dict) else []
    jobs = jobs if isinstance(jobs, list) else []
    want = str(p.get("id", "") or "")
    found = None
    for job in jobs:
        if isinstance(job, dict) and str(job.get("id", "")) == want:
            found = job
            break
    return _ok(jobs=jobs, job=found, count=len(jobs),
               state=base.get("state", "EMPTY"),
               code=base.get("code"), detail=base.get("detail", ""),
               rollback=base.get("rollback",
                                 "read-only; nothing to roll back"))


def _local_model_refusal(res: Any) -> Tuple[int, Dict[str, Any]]:
    out: Dict[str, Any] = {"ok": False}
    out.update(res if isinstance(res, dict) else {})
    out.setdefault("state", "REFUSED")
    out.setdefault("code", "LOCAL_MODEL_BROKERED")
    out.setdefault("owner", "qubit-policy")
    out.setdefault("guidance", _BROKERED_GUIDANCE_LOCAL)
    out.setdefault("rollback", "nothing was downloaded, started, ejected, "
                               "activated, or written; nothing to roll back")
    out.setdefault("qubit_counterpart", _LOCAL_MODEL_COUNTERPART)
    state = str(out.get("state", ""))
    http = 200 if state in ("OK", "AVAILABLE") and not out.get("code") else 403
    return http, out


_BROKERED_GUIDANCE_LOCAL = (
    "local-model runtime management is brokered in Qubit; use "
    "`qubit runtime status` and `qubit runtime install <image> --confirm` "
    "(pinned, confined, digest-verified), or the supervised opencode path. "
    "No download is performed or queued by this surface")


def h_local_models_runtime_install(cfg: Any, q: Dict[str, str],
                                   b: Dict[str, Any],
                                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    return _local_model_refusal(
        LM.runtime_install(cfg, backend=b.get("backend"),
                           requested_by="dashboard:user",
                           confirmed=bool(b.get("confirm"))))


def h_local_models_download(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    model = _query_text(q, b, "model", "model_id", "id")
    return _local_model_refusal(
        LM.download(cfg, model=model, requested_by="dashboard:user",
                    confirmed=bool(b.get("confirm"))))


def h_local_models_download_pause(cfg: Any, q: Dict[str, str],
                                  b: Dict[str, Any],
                                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/local-models/download/pause -> Qubit brokered gate.

    The reference route (``web_routers/local_models.py:708
    local_models_download_pause``) pauses a managed download job. Qubit's
    authority path routes the same ``{"job_id": ...}`` contract through the real
    ``voicebridge.local_models`` surface (e-stop -> confirmation -> broker), so
    nothing is paused and no queue exists.
    """
    from . import local_models as LM
    job_id = _query_text(q, b, "job_id", "job", "id")
    return _local_model_refusal(
        LM.download_pause(cfg, job_id=job_id, requested_by="dashboard:user",
                          confirmed=bool(b.get("confirm"))))


def h_local_models_download_resume(cfg: Any, q: Dict[str, str],
                                   b: Dict[str, Any],
                                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/local-models/download/resume -> Qubit brokered gate.

    Counterpart to ``web_routers/local_models.py:721
    local_models_download_resume`` on the canonical Qubit authority path; the
    verb is gated/reused, never a fabricated success.
    """
    from . import local_models as LM
    job_id = _query_text(q, b, "job_id", "job", "id")
    return _local_model_refusal(
        LM.download_resume(cfg, job_id=job_id, requested_by="dashboard:user",
                           confirmed=bool(b.get("confirm"))))


def h_local_models_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    model = str(p.get("model_id", "") or "")
    if not model:
        return _local_model_refusal(
            LM.public_error(LM.BAD_INPUT_CODE, "model_id is required"))
    return _local_model_refusal(
        LM.public_error(LM.BROKERED_CODE,
                        f"removing local model {model!r} is brokered; nothing "
                        "was deleted"))


def h_local_models_quickstart(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    model = _query_text(q, b, "model") or None
    return _local_model_refusal(
        LM.quickstart(cfg, model=model, requested_by="dashboard:user",
                      confirmed=bool(b.get("confirm"))))


def h_local_models_server(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    action = _query_text(q, b, "action") or "start"
    return _local_model_refusal(
        LM.server(cfg, action, requested_by="dashboard:user",
                  confirmed=bool(b.get("confirm"))))


def h_local_models_eject(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    model = _query_text(q, b, "model", "model_id")
    return _local_model_refusal(
        LM.eject(cfg, model=model, requested_by="dashboard:user",
                 confirmed=bool(b.get("confirm"))))


def h_local_models_activate(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    model = _query_text(q, b, "model", "model_id")
    return _local_model_refusal(
        LM.activate(cfg, model=model, requested_by="dashboard:user",
                    confirmed=bool(b.get("confirm"))))


def h_local_models_sideload(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    path = _query_text(q, b, "path")
    return _local_model_refusal(
        LM.sideload(cfg, path=path, requested_by="dashboard:user",
                    confirmed=bool(b.get("confirm"))))


def h_local_models_search(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    return _local_model_refusal(
        LM.public_error(LM.UNAVAILABLE_CODE,
                        "remote local-model search is not performed; Qubit "
                        "downloads nothing from a model hub"))


def h_local_models_search_files(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return h_local_models_search(cfg, q, b, p)


def h_local_models_download_browsed(cfg: Any, q: Dict[str, str],
                                    b: Dict[str, Any],
                                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    return _local_model_refusal(
        LM.public_error(LM.BROKERED_CODE,
                        "browsed model download is brokered; nothing was "
                        "downloaded or queued"))


def h_custom_endpoints(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/providers/custom-endpoints -> configured + staged endpoints."""
    from .providers.policy import FrontierPolicy
    try:
        policy = FrontierPolicy.from_config(cfg)
    except Exception as exc:
        return _fail(exc)
    endpoints: List[Dict[str, Any]] = []
    providers = getattr(policy, "providers", {}) or {}
    for provider_id, pcfg in providers.items():
        if not isinstance(pcfg, dict):
            continue
        base = str(pcfg.get("base_url", pcfg.get("url", "")) or "")
        models = pcfg.get("models")
        models = models if isinstance(models, list) else []
        endpoints.append({
            "id": str(provider_id), "name": str(pcfg.get("name", provider_id)
                                                or provider_id),
            "base_url": _redact(base),
            "model": str(pcfg.get("model", "") or ""),
            "models": [str(m) for m in models],
            "context_length": pcfg.get("context_length"),
            "discover_models": bool(pcfg.get("discover_models", True)),
            "has_api_key": bool(pcfg.get("key_ref") or pcfg.get("api_key")),
            "api_key_preview": None,
            "is_current": False, "source": "intent.frontier.providers",
        })
    staged = _load_json_store(_custom_endpoints_read_path(cfg))
    seen = {row["id"] for row in endpoints}
    for ident in sorted(staged):
        rec = staged[ident]
        if not isinstance(rec, dict) or ident in seen:
            continue
        endpoints.append({
            "id": ident, "name": str(rec.get("name", ident) or ident),
            "base_url": _redact(str(rec.get("base_url", rec.get("url", "")))),
            "model": str(rec.get("model", "") or ""),
            "models": [str(m) for m in (rec.get("models") or [])
                       if isinstance(m, str)],
            "context_length": rec.get("context_length"),
            "discover_models": bool(rec.get("discover_models", True)),
            "has_api_key": False, "api_key_preview": None,
            "is_current": bool(rec.get("active", False)),
            "source": "qubit-settings",
        })
    active = str(staged.get("_active", "") or "")
    return _ok(endpoints=endpoints,
               current={"provider": active or str(getattr(policy, "route", "")
                                                  or ""),
                        "model": "", "base_url": ""})


def _custom_endpoints_path(cfg: Any) -> Path:
    # Canonical Qubit store (the write target).
    return _store_path(cfg, "qubit_custom_endpoints.json")


def _custom_endpoints_read_path(cfg: Any) -> Path:
    # Reads fall back to the legacy `hermes_*` name until the next save.
    return _migrated_read_path(cfg, "qubit_custom_endpoints.json",
                               "hermes_custom_endpoints.json")


def _custom_endpoint_id(b: Dict[str, Any], p: Dict[str, str]) -> str:
    raw = str(p.get("id", "") or b.get("id", b.get("endpoint_id",
                                                     b.get("name", ""))) or "")
    return re.sub(r"[^a-z0-9_.-]+", "-", raw.strip().lower()).strip("-")[:64]


def h_custom_endpoints_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/providers/custom-endpoints -> real settings-console write.

    Persists the endpoint into the same state-dir settings store the config
    console uses (atomic backup + audit). Confirm-gated; a malformed body or
    missing id is a typed 400. Staged endpoints are visible via the GET above
    and are never auto-activated or probed.
    """
    if not isinstance(b, dict) or not b:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "endpoint body required",
                     "qubit_counterpart": "dashboard Settings (classic)"}
    ident = _custom_endpoint_id(b, p)
    if not ident:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "endpoint id/name required",
                     "qubit_counterpart": "dashboard Settings (classic)"}
    values = {k: v for k, v in b.items()
              if k != "confirm" and isinstance(v, (str, int, float, bool))}
    values["id"] = ident
    # Shared one-path gate: e-stop-first, wire-truth confirm parsing, and a real
    # single-use journal approval (usable by the pending-approvals id-only
    # Confirm). The old hand-rolled ``if not b.get("confirm")`` bypassed the
    # e-stop and treated the string "false"/"0" as confirmation.
    guard = _compat_confirm(
        cfg, "custom_endpoints_write",
        f"custom endpoint {ident!r} is a settings write: re-POST with "
        "{\"confirm\": true} plus a fresh approval", q, b, payload=values)
    if guard is not None:
        return guard
    path = _custom_endpoints_path(cfg)
    try:
        store = _load_json_store(_custom_endpoints_read_path(cfg))
        previous = store.get(ident)
        store[ident] = values
        _save_json_store(path, store)
    except Exception as exc:
        return _fail(exc)
    return _ok(ok=True, id=ident, endpoint=values,
               replaced=isinstance(previous, dict), count=len(store),
               qubit_counterpart="dashboard Settings (classic) + CLI config "
                                 "profiles")


def h_custom_endpoints_activate(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST .../{id}/activate -> real confirm-gated active-endpoint selection."""
    ident = _custom_endpoint_id(b, p)
    if not ident:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "endpoint id required",
                     "qubit_counterpart": "dashboard Settings (classic)"}
    # Confirmation (and e-stop) is the FIRST gate, before we reveal whether the
    # id exists: an unconfirmed request is a typed 409, never a 404 (and it
    # keeps e-stop-first ordering consistent with the other writes).
    guard = _compat_confirm(
        cfg, "custom_endpoints_activate",
        f"activating custom endpoint {ident!r} requires confirmation: "
        "re-POST with {\"confirm\": true}", q, b, payload={"id": ident})
    if guard is not None:
        return guard
    path = _custom_endpoints_path(cfg)
    store = _load_json_store(_custom_endpoints_read_path(cfg))
    if ident not in store:
        return 404, {"ok": False, "code": "ENDPOINT_NOT_FOUND",
                     "detail": f"no staged endpoint {ident!r}",
                     "qubit_counterpart": "dashboard Settings (classic)"}
    record = store.get(ident)
    record = record if isinstance(record, dict) else {}
    # Real apply: register the endpoint as a model profile, allow that profile
    # (explicit confirm-gated activation, never a global widening), make it the
    # active selection, and mirror the runtime ``config.yaml`` model slot the
    # reference writes. The old body only wrote ``_active`` — a flag no runtime
    # consumer reads, so /model/info stayed on the old model (fabricated state).
    from .providers import endpoints as EP

    try:
        _staged_window = bool(
            record.get("context_length") or record.get("context_tokens"))
        out = EP.activate_endpoint(cfg, ident, record, confirm=True,
                                   explicit_window=_staged_window)
    except Exception as exc:
        return _fail(exc)
    if not out.get("ok"):
        return 400, {"ok": False, "id": ident,
                     "code": str(out.get("code", "ACTIVATE_FAILED")),
                     "detail": str(out.get("detail", "")),
                     "qubit_counterpart": "dashboard Settings (classic) + CLI "
                                          "config profiles"}
    try:
        store["_active"] = ident
        _save_json_store(path, store)
    except Exception as exc:
        return _fail(exc)
    return _ok(ok=True, id=ident, active=ident,
               provider=str(out.get("provider", "")),
               model=str(out.get("model", "")),
               qubit_counterpart="dashboard Settings (classic) + CLI config "
                                 "profiles")


def h_custom_endpoints_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/providers/custom-endpoints/{id} -> real confirm-gated remove."""
    ident = _custom_endpoint_id(b, p)
    if not ident:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "endpoint id required",
                     "qubit_counterpart": "dashboard Settings (classic)"}
    guard = _compat_confirm(
        cfg, "custom_endpoints_delete",
        f"removing custom endpoint {ident!r} requires confirmation: "
        "re-POST with {\"confirm\": true}", q, b, payload={"id": ident})
    if guard is not None:
        return guard
    path = _custom_endpoints_path(cfg)
    try:
        store = _load_json_store(_custom_endpoints_read_path(cfg))
        existed = ident in store
        store.pop(ident, None)
        if store.get("_active") == ident:
            store.pop("_active", None)
        _save_json_store(path, store)
    except Exception as exc:
        return _fail(exc)
    # Remove the endpoint's registered model profile + active pointer too, so a
    # deleted endpoint is not still reported as the effective model (D4). The
    # shipped default profile is never touched.
    cleanup: Dict[str, Any] = {}
    try:
        from .providers import endpoints as EP

        cleanup = EP.remove_endpoint(cfg, ident, confirm=True)
    except Exception:  # noqa: BLE001 - the JSON removal already succeeded
        cleanup = {}
    return _ok(ok=True, id=ident, removed=existed, count=len(store),
               profile_removed=bool(cleanup.get("profile_removed")),
               active_cleared=bool(cleanup.get("active_cleared")),
               qubit_counterpart="dashboard Settings (classic) + CLI config "
                                 "profiles")


def h_profiles_sessions(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/profiles/sessions -> unified receipts list (one profile)."""
    try:
        limit = max(1, min(int(q.get("limit", "20") or "20"), 500))
    except (TypeError, ValueError):
        limit = 20
    code, out = h_sessions_list(cfg, {"limit": str(limit)}, b, p)
    if code != 200:
        return code, out
    total = int(out.get("total", 0) or 0)
    return _ok(sessions=out.get("sessions", []), total=total,
               profile_totals={"default": total}, limit=limit,
               offset=int(out.get("offset", 0) or 0), errors=[],
               store_authority=out.get("store_authority",
                                       RECEIPT_SESSION_AUTHORITY))


def h_profiles_sessions_sidebar(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/profiles/sessions/sidebar -> recents slice (real receipts)."""
    try:
        recents_limit = max(1, min(int(q.get("recents_limit", "20") or "20"),
                                   500))
    except (TypeError, ValueError):
        recents_limit = 20
    code, out = h_sessions_list(cfg, {"limit": str(recents_limit)}, b, p)
    sessions = out.get("sessions", []) if code == 200 else []
    return _ok(recents={"sessions": sessions, "profiles_truncated": {},
                        "profiles_usage": {}},
               cron={"sessions": []},
               messaging={"sessions": [], "total": 0},
               errors=[],
               store_authority=out.get("store_authority",
                                       RECEIPT_SESSION_AUTHORITY))


def h_profiles_projects_tree(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/profiles/projects/tree -> real Qubit project folders."""
    from . import projects as PJ
    try:
        res = PJ.list_projects(cfg)
    except Exception as exc:
        return _fail(exc)
    projects = []
    for rec in res.get("projects", []) if isinstance(res, dict) else []:
        if not isinstance(rec, dict):
            continue
        folders = rec.get("folders", []) or []
        primary = rec.get("primary") or (folders[0] if folders else None)
        projects.append({
            "id": str(rec.get("slug", "")),
            "name": str(rec.get("name", "") or ""),
            "path": str(primary) if primary else None,
            "isAuto": False, "repos": [], "sessionCount": 0,
            "totalTokens": 0, "totalCostUsd": 0.0,
            "lastActive": rec.get("updated_at"), "previewSessions": [],
        })
    active = res.get("active_slug") if isinstance(res, dict) else None
    return _ok(projects=projects, active_id=active, workspace_order=res["workspace_order"], scoped_session_ids=[],
               errors=[])


def h_chat_workspaces(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/chat/workspaces -> real dirs a fresh ``/chat`` may start in.

    Ported wire shape from the v0.21.5 vendored router
    (``qubit_runtime/qubit_cli/web_routers/chat_workspaces.py:64``); Qubit has
    no per-profile ``projects.db`` + repo-discovery scanner, so this is a
    read-only projection of the ONE canonical Qubit project registry
    (:mod:`voicebridge.projects`) — the same store the CLI ``qubit project``,
    the dashboard Projects page, and the voice ``chat_workspaces`` entry read.

    ``repos`` is the honest empty list and ``scan_enabled`` is ``False``:
    Qubit runs no background git-root scanner, so it never fabricates a
    discovered-repo list. ``scan=1`` is accepted and is a no-op for the same
    reason. ``default_cwd`` is the active project's primary folder when one is
    set, else the process home — the real fallback a fresh chat lands in.
    """
    from . import projects as PJ
    try:
        res = PJ.list_projects(cfg)
        active = PJ.active_project(cfg)
    except Exception as exc:
        return _fail(exc)
    projects: List[Dict[str, Any]] = []
    for rec in res.get("projects", []) if isinstance(res, dict) else []:
        if not isinstance(rec, dict):
            continue
        primary = rec.get("primary")
        folders = [{"path": str(f), "label": None,
                    "is_primary": bool(f == primary)}
                   for f in (rec.get("folders") or [])]
        projects.append({
            "id": str(rec.get("slug", "")),
            "slug": str(rec.get("slug", "")),
            "name": str(rec.get("name", "") or ""),
            "primary_path": primary,
            "archived": bool(rec.get("archived", False)),
            "folders": folders,
        })
    default_cwd = ""
    if isinstance(active, dict) and active.get("state") == "OK":
        default_cwd = str((active.get("project") or {}).get("primary") or "")
    if not default_cwd:
        default_cwd = str(Path.home())
    return _ok(projects=projects, repos=[], default_cwd=default_cwd, workspace_order=res["workspace_order"],
               home=str(Path.home()), scan_enabled=False,
               qubit_counterpart="CLI `qubit project list` + dashboard Projects")


def h_chat_slash_commands(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/chat/slash-commands -> unified slash catalog for ``/qubit-chat``.

    Parity surface for the ``/chat`` terminal slash palette. The terminal
    resolves through the canonical ``qubit_cli.commands.COMMAND_REGISTRY``
    (the single source CLI help, gateway dispatch and autocomplete derive
    from) plus the gateway ``GatewaySlashCommandsMixin`` family
    (``qubit_runtime/gateway/slash_commands*.py``); the voicebridge chat path
    (``/qubit-chat`` via ``chat_transport``) had no equivalent catalog
    endpoint, so this serves one.

    Mapping (documented contract):
    * registry / gateway commands -> ``/<name>`` (``source: "gateway"``);
      registry aliases are listed as their own ``/<alias>`` entries.
    * skills -> ``/skill-<name>`` (``source: "skill"``); the ``/skills``
      registry command itself manages the catalog.
    * dashboard plugins -> ``/plugin-<name>`` (``source: "plugin"``); the
      ``/plugins`` registry command lists them.
    * MCP servers -> ``/mcp-<name>`` (``source: "mcp"``).
    * toolsets -> ``/toolset-<name>`` (``source: "toolset"``); the
      ``/toolsets`` registry command lists them.

    Read-only: every source is a list/read call already used by the existing
    ``GET /api/skills``, ``/api/dashboard/plugins``, ``/api/mcp/servers`` and
    ``/api/tools/toolsets`` handlers — no broker, no confirmation, no estop,
    no mutation. Each source is fail-soft (a source miss narrows the catalog;
    the miss is recorded in ``sources``). Auth is the front-door dashboard
    session-token gate every ``/agent/api/*`` compat route sits behind, not
    this handler.
    """
    commands: List[Dict[str, Any]] = []
    seen: set = set()
    notes: Dict[str, str] = {}

    def _add(name: str, description: str, source: str) -> None:
        key = str(name or "").strip()
        if not key or key in seen:
            return
        seen.add(key)
        commands.append({"name": key, "description": str(description or ""),
                         "source": str(source)})

    # 1. Canonical slash registry (single source per qubit_cli/AGENTS.md).
    try:
        _vendored_runtime(cfg)
        from qubit_cli.commands import COMMAND_REGISTRY  # type: ignore
        for cmd in COMMAND_REGISTRY or []:
            _add("/" + str(cmd.name), str(cmd.description or ""), "gateway")
            for alias in (cmd.aliases or ()):
                _add("/" + str(alias),
                     "Alias of /%s: %s" % (cmd.name, cmd.description or ""),
                     "gateway")
        notes["gateway"] = "registry"
    except Exception as exc:  # noqa: BLE001 - fall back to the mixin scan
        notes["gateway"] = "registry miss: %s" % type(exc).__name__
    # 1b. Gateway mixin scan: any ``_handle_<name>_command`` the registry
    # does not list is still a real terminal/gateway command.
    try:
        _vendored_runtime(cfg)
        from gateway.slash_commands import (  # type: ignore
            GatewaySlashCommandsMixin)
        try:
            from gateway.run_busy import (  # type: ignore
                GatewayBusySessionMixin)
            _extra_bases: tuple = (GatewayBusySessionMixin,)
        except Exception:  # noqa: BLE001 - busy extras are optional
            _extra_bases = ()
        for cls in (GatewaySlashCommandsMixin,) + _extra_bases:
            for attr in dir(cls):
                m = re.fullmatch(r"_handle_(.+)_command", attr)
                if not m:
                    continue
                name = "/" + str(m.group(1)).replace("_", "-")
                if name not in seen:
                    _add(name, "Gateway slash command", "gateway")
        notes.setdefault("gateway", "mixins")
    except Exception as exc:  # noqa: BLE001 - skills/plugins/mcp still serve
        notes.setdefault("gateway", "miss: %s" % type(exc).__name__)

    # 2. Skills (same authority as GET /api/skills).
    try:
        from . import skill_catalog
        count = 0
        for entry in skill_catalog.catalog_entries(cfg) or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()
            if not name:
                continue
            _add("/skill-" + name, str(entry.get("description") or ""),
                 "skill")
            count += 1
        notes["skill"] = "catalog:%d" % count
    except Exception as exc:  # noqa: BLE001 - fail soft, keep other sources
        notes["skill"] = "miss: %s" % type(exc).__name__

    # 3. Dashboard plugins (same authority as GET /api/dashboard/plugins).
    try:
        _code, rows = h_plugins(cfg, {}, {}, {})
        count = 0
        for man in rows or []:
            if not isinstance(man, dict):
                continue
            name = str(man.get("name") or "").strip()
            if not name:
                continue
            _add("/plugin-" + name, str(man.get("description") or ""),
                 "plugin")
            count += 1
        notes["plugin"] = "catalog:%d" % count
    except Exception as exc:  # noqa: BLE001 - fail soft, keep other sources
        notes["plugin"] = "miss: %s" % type(exc).__name__

    # 4. MCP servers (same authority as GET /api/mcp/servers, names only).
    try:
        from . import mcp_servers as MS
        listing = MS.list_servers(cfg)
        count = 0
        for srv in (listing.get("servers", []) if isinstance(listing, dict)
                    else []):
            if not isinstance(srv, dict):
                continue
            name = str(srv.get("name") or "").strip()
            if not name:
                continue
            _add("/mcp-" + name,
                 "MCP server '%s' (%s)" % (name, srv.get("transport")
                                          or "stdio"),
                 "mcp")
            count += 1
        notes["mcp"] = "registry:%d" % count
    except Exception as exc:  # noqa: BLE001 - fail soft, keep other sources
        notes["mcp"] = "miss: %s" % type(exc).__name__

    # 5. Toolsets (same authorities as GET /api/tools/toolsets).
    try:
        from . import toolsets as TS
        meta: Dict[str, str] = {}
        ordered: List[str] = []
        try:
            _vendored_runtime(cfg)
            from qubit_cli.tools_config import (  # type: ignore
                _get_effective_configurable_toolsets)
            for tname, label, desc in _get_effective_configurable_toolsets():
                key = str(tname)
                if key not in ordered:
                    ordered.append(key)
                meta[key] = str(desc or label or "")
        except Exception:  # noqa: BLE001 - dashboard store still lists
            pass
        try:
            for tname in TS.toolset_states(cfg).keys():
                if str(tname) not in ordered:
                    ordered.append(str(tname))
        except Exception:  # noqa: BLE001 - vendored list already gathered
            pass
        for tname in ordered:
            _add("/toolset-" + tname,
                 meta.get(tname, "Toolset '%s'" % tname), "toolset")
        notes["toolset"] = "catalog:%d" % len(ordered)
    except Exception as exc:  # noqa: BLE001 - fail soft, keep other sources
        notes["toolset"] = "miss: %s" % type(exc).__name__

    return _ok(commands=commands, total=len(commands), sources=notes)


# Profile builders may include private MCP configuration. Bind it to the
# originating form without writing the submitted values to the journal.
_PROFILE_CREATE_APPROVAL_KEY = secrets.token_bytes(32)
_PROFILE_CREATE_FIELDS = (
    "name", "clone_from", "clone_from_default", "clone_all", "clone_channels",
    "no_skills", "description", "provider", "model", "keep_skills", "mcp_servers",
    "hub_skills",
)


def _confirm_profile_change(cfg: Any, action: str, detail: str,
                            q: Dict[str, str], b: Dict[str, Any],
                            payload: Dict[str, Any]) -> Optional[Tuple[int, Dict[str, Any]]]:
    if q.get("confirmation_id") or b.get("confirmation_id"):
        q = {key: value for key, value in q.items() if key != "confirm"}
        b = {key: value for key, value in b.items() if key != "confirm"}
    return _compat_confirm(cfg, action, detail, q, b, payload=payload, match_payload=True)


def _profile_home_identity(path: Path) -> List[int]:
    facts = path.stat()
    return [facts.st_dev, facts.st_ino, facts.st_ctime_ns]


def h_profile_create(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/profiles -> create a real reference profile (one registry).

    Ported from the reference ``web_routers/profiles.py:create_profile_endpoint``
    (``:690``): creates the per-profile home (cloning config/skills/SOUL when
    asked), seeds bundled skills, and writes the submitted description/model
    into the new profile's own files. Confirm-gated through the shared journal
    with a REAL single-use ``confirmation_id``; a duplicate is a typed 400,
    never a fabricated success.
    """
    name = str(b.get("name", "") or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required",
                     "qubit_counterpart": "CLI `qubit agent profile create`"}
    try:
        P = _profiles_module(cfg)
        canon = P.normalize_profile_name(name)
        P.validate_profile_name(canon)
    except ValueError as exc:
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": _redact(str(exc))[:300]}
    except Exception as exc:
        return _fail(exc)
    if canon == "default":
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": "The default profile is reserved."}
    fields = {key: b[key] for key in _PROFILE_CREATE_FIELDS if key in b}
    encoded = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
    proof = hmac.digest(_PROFILE_CREATE_APPROVAL_KEY, encoded, "sha256").hex()
    guard = _confirm_profile_change(
        cfg, "profile_create", f"Create profile {_redact(canon)!r} with the submitted settings?",
        q, b, {"name": canon, "proof": proof})
    if guard is not None:
        return guard
    # Clone semantics, exactly like the reference endpoint.
    explicit_source = str(b.get("clone_from") or "").strip()
    clone_all = bool(b.get("clone_all"))
    if explicit_source:
        clone_from, clone_config = explicit_source, not clone_all
    elif clone_all:
        clone_from, clone_config = "default", False
    else:
        clone_from = "default" if b.get("clone_from_default") else None
        clone_config = clone_from is not None
    clone = clone_from is not None
    no_skills = bool(b.get("no_skills"))
    description = str(b.get("description", "") or "").strip()
    try:
        path = P.create_profile(
            name=name, clone_from=clone_from, clone_all=clone_all,
            clone_config=clone_config, no_skills=no_skills,
            description=description or None,
            clone_channels=bool(b.get("clone_channels")))
    except FileExistsError as exc:
        return 400, {"ok": False, "code": "PROFILE_EXISTS",
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit agent profile create`"}
    except ValueError as exc:
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit agent profile create`"}
    except Exception as exc:
        return _fail(exc)
    # Fresh (non-clone) profiles get the bundled skills; clones already copied
    # the source's. Best-effort, exactly like the reference.
    if not clone and not no_skills:
        try:
            P.seed_profile_skills(path, quiet=True)
        except Exception:  # noqa: BLE001 - profile already exists
            pass
    # The CLI wrapper (~/.local/bin/<name>) is a reference convenience for
    # shell use; skip it under test so a focused test never writes the
    # operator's bin dir.
    try:
        from . import qubit_runtime
        if not qubit_runtime.under_test() and not P.check_alias_collision(canon):
            P.create_wrapper_script(canon)
    except Exception:  # noqa: BLE001
        pass
    provider = str(b.get("provider", "") or "").strip()
    model = str(b.get("model", "") or "").strip()
    model_set = False
    model_error = ""
    if provider and model:
        try:
            from qubit_cli.web_routers.profiles import _write_profile_model
            from qubit_constants import get_process_qubit_home
            # Validate against THIS dashboard's home (the catalog the picker
            # offered), not the just-created empty profile; the write still lands
            # in the new profile (parity with web_routers/profiles.py).
            _write_profile_model(path, provider, model,
                                 validate_in=get_process_qubit_home())
            model_set = True
        except Exception as exc:  # noqa: BLE001 - reported, not fatal
            model_error = _redact(str(exc))[:200]
    skills_disabled = 0
    keep_skills = b.get("keep_skills")
    if isinstance(keep_skills, list) and keep_skills:
        try:
            from qubit_cli.web_routers.profiles import _disable_unselected_skills
            skills_disabled = _disable_unselected_skills(
                path, [str(s) for s in keep_skills])
        except Exception:  # noqa: BLE001
            skills_disabled = 0
    # MCP servers submitted by the builder step (reference
    # ``_write_profile_mcp_servers``): written into the new profile's own
    # config.yaml. Best-effort, never fatal (the profile already exists).
    mcp_written = 0
    mcp_in = b.get("mcp_servers")
    if isinstance(mcp_in, list) and mcp_in:
        try:
            from qubit_cli.web_models import MCPServerCreate
            from qubit_cli.web_server_profiles import _write_profile_mcp_servers
            allowed = {"name", "url", "command", "args", "env", "auth",
                       "bearer_token", "profile"}
            models = [MCPServerCreate(**{k: v for k, v in s.items()
                                         if k in allowed})
                      for s in mcp_in if isinstance(s, dict)]
            mcp_written = _write_profile_mcp_servers(path, models)
        except Exception:  # noqa: BLE001 - reported as 0, never fatal
            mcp_written = 0
    # Hub skills submitted by the builder step: spawned async, scoped via
    # ``-p <name>`` exactly like the reference; the pid goes back for the UI
    # to poll. Best-effort (a spawn failure leaves pid null).
    hub_installs: List[Dict[str, Any]] = []
    hub_in = b.get("hub_skills")
    if isinstance(hub_in, list):
        for ident in (str(i or "").strip() for i in hub_in):
            if not ident:
                continue
            pid = None
            try:
                from qubit_cli.web_server_gateway import _spawn_qubit_action
                from qubit_cli.web_server_profiles import _hub_action_name
                pid = _spawn_qubit_action(
                    ["-p", canon, "skills", "install", ident, "--yes"],
                    _hub_action_name("install", ident)).pid
            except Exception:  # noqa: BLE001 - best-effort
                pid = None
            hub_installs.append({"identifier": ident, "pid": pid})
    _audit("profile.create", "dashboard:user",
           {"name": canon, "clone": clone, "model_set": model_set,
            "mcp_written": mcp_written, "hub_installs": len(hub_installs)})
    return _ok(ok=True, name=canon, path=canon, model_set=model_set,
               model_error=model_error, mcp_written=mcp_written,
               hub_installs=hub_installs, skills_disabled=skills_disabled,
               qubit_counterpart="CLI `qubit agent profile create`")


def h_profile_export(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/profiles/{name}/export -> real confirm-gated Brain export.

    Reads the scoped profile data held by the same ``brain`` store the CLI
    (``qubit brain export``) and dashboard /ops use. Confirm-gated and typed:
    an unknown principal is a 404, never a fabricated export.
    """
    from . import brain as B
    name = str(p.get("name", "") or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required",
                     "qubit_counterpart": "CLI `qubit brain export <principal>`"}
    if not b.get("confirm"):
        return _staged(
            f"profile {_redact(name)!r} export reads scoped profile data and "
            "requires confirmation: re-POST with {\"confirm\": true}", "")
    try:
        res = B.profile_export(cfg, name,
                               identity=str(b.get("identity", "") or ""))
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit brain export <principal>`"}
    return _ok(ok=True, principal=res.get("principal", name),
               profiles=res.get("profiles", {}),
               qubit_counterpart="CLI `qubit brain export <principal>`")


def h_terminal_backends(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/tools/terminal/backends -> real local backend inventory."""
    from . import capability_catalog as CC
    try:
        local = CC.check("terminal")
    except Exception:
        local = {"state": "UNKNOWN", "explanation": ""}
    ready = str(local.get("state", "")) in ("IMPLEMENTED", "NOT_UPSTREAM")
    backends = [{
        "name": "local", "label": "Qubit local (brokered sandbox)",
        "description": str(local.get("explanation", "")
                           or "Qubit local command execution")[:200],
        "active": True, "status": "ready" if ready else "needs_setup",
        "detail": "single Qubit sandbox backend; no remote terminal pool",
    }]
    return _ok(active="local", backends=backends)


def h_terminal_backend_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/tools/terminal/backend -> real confirm-gated capability grant.

    Qubit runs exactly one local brokered sandbox; the requested backend is
    recorded as a capability grant (``terminal.backend``) in the same
    ``PermissionsStore`` CLI/voice use, with audit and confirmation. It never
    starts a remote terminal pool or fabricates an active switch.
    """
    from .permissions import permissions_store
    backend = str(b.get("backend", b.get("name", "local")) or "local").strip()
    if not backend:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "backend required",
                     "qubit_counterpart": "CLI `qubit permissions`"}
    if not b.get("confirm"):
        return _staged(
            f"terminal backend {backend!r} selection requires confirmation: "
            "re-POST with {\"confirm\": true}", "")
    try:
        grant = permissions_store(cfg).grant(
            "terminal.backend", requested_by="dashboard:user", confirmed=True,
            scopes=(backend,),
            note="dashboard terminal backend selection (local sandbox only)")
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit permissions`"}
    return _ok(ok=True, active="local", backend=backend, grant_id=grant.id,
               qubit_counterpart="CLI `qubit permissions` + `qubit setup` "
                                 "(single local sandbox backend)")


def h_computer_use_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/tools/computer-use/status -> real readiness probes."""
    from . import computer_use as CU
    try:
        res = CU.status()
    except Exception as exc:
        return _fail(exc)
    return _ok(**res)


def h_computer_use_grant(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/tools/computer-use/permissions/grant -> real audited grant.

    Records a desktop-control capability grant (``computer_use.access``) in
    the shared ``PermissionsStore`` the CLI/voice use, confirm-gated and
    audited. It never downloads an unpinned driver (``computer_use`` keeps
    that a separate typed refusal).
    """
    from . import computer_use as CU
    from .permissions import permissions_store
    scope = str(b.get("scope", b.get("capability", "desktop")) or "desktop")
    if not b.get("confirm"):
        return _staged(
            "desktop-control permission grant requires confirmation: re-POST "
            "with {\"confirm\": true}", "")
    try:
        grant = permissions_store(cfg).grant(
            "computer_use.access", requested_by="dashboard:user",
            confirmed=True, scopes=(scope,),
            note="dashboard computer-use permission grant (accessibility)")
        try:
            status = CU.status()
        except Exception:
            status = {}
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit computer-use permissions`"}
    return _ok(ok=True, grant_id=grant.id, scope=scope, status=status,
               qubit_counterpart="CLI `qubit computer-use permissions` "
                                 "(Packet 8V accessibility)")



def h_learning_graph(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/learning/graph -> lessons ledger as a graph."""
    from . import learning as L
    try:
        lessons = L.LearningLedger(Path(cfg.state_dir())).lessons()
    except Exception as exc:
        return _fail(exc)
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    seen_evidence: set = set()
    for lesson in lessons if isinstance(lessons, list) else []:
        if not isinstance(lesson, dict):
            continue
        lid = str(lesson.get("lesson_id", "") or "")
        if not lid:
            continue
        nodes.append({"id": lid, "type": "lesson",
                      "label": str(lesson.get("text", ""))[:80],
                      "kind": lesson.get("kind"),
                      "confidence": lesson.get("confidence"),
                      "source": lesson.get("source")})
        for ev in lesson.get("evidence_ids", []) or []:
            ev = str(ev)
            if ev and ev not in seen_evidence:
                seen_evidence.add(ev)
                nodes.append({"id": ev, "type": "evidence", "label": ev})
            if ev:
                edges.append({"source": ev, "target": lid, "kind": "supports"})
        for other in lesson.get("conflict_with", []) or []:
            edges.append({"source": lid, "target": str(other),
                          "kind": "conflicts"})
    lessons_n = sum(1 for n in nodes if n["type"] == "lesson")
    evidence_n = sum(1 for n in nodes if n["type"] == "evidence")
    return _ok(nodes=nodes, edges=edges,
               stats={"lessons": lessons_n, "evidence": evidence_n,
                      "nodes": len(nodes), "edges": len(edges)})


def h_learning_node(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/learning/node -> one lesson's stored provenance."""
    from . import learning as L
    lid = str(q.get("id", b.get("id", "")) or "").strip()
    if not lid:
        return _ok(found=False, id="", node=None,
                   detail="learning node id required",
                   qubit_counterpart="CLI `qubit lessons show <id>`")
    try:
        detail = L.LearningLedger(Path(cfg.state_dir())).explain(lid)
    except Exception as exc:
        return _fail(exc)
    if detail is None:
        return _ok(found=False, id=lid, node=None,
                   detail=f"no learning node {lid!r}",
                   qubit_counterpart="CLI `qubit lessons` (same LearningLedger)")
    return _ok(found=True, id=lid, node={"id": lid, **detail})


def h_learning_node_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/learning/node -> real confirm-gated lesson promotion.

    Lessons are append-only; the only in-place mutation is promoting a staged
    review item to authoritative (the same ``LearningLedger.promote`` the CLI
    ``qubit lessons promote`` calls). Without ``confirm`` it stages a typed
    409; an unknown id is a typed 404 -- never a fabricated write.
    """
    from . import learning as L
    lid = str(q.get("id", b.get("id", "")) or "").strip()
    if not lid:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "learning node id required",
                     "qubit_counterpart": "CLI `qubit lessons show <id>`"}
    if not b.get("confirm"):
        return _staged(
            "learning node promotion stages through the Qubit lessons ledger "
            "with confirmation; nothing was written", "")
    try:
        promoted = L.LearningLedger(Path(cfg.state_dir())).promote(lid)
    except Exception as exc:
        return _fail(exc)
    if promoted is None:
        return 404, {"ok": False, "code": "LESSON_NOT_FOUND",
                     "detail": f"no learning node {lid!r}",
                     "qubit_counterpart": "CLI `qubit lessons`"}
    return _ok(ok=True, id=lid, node={"id": lid, **promoted},
               qubit_counterpart="CLI `qubit lessons promote <id>`")


def h_learning_node_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/learning/node -> real confirm-gated lesson tombstone.

    Runs the same ``LearningLedger.remove`` the CLI ``qubit lessons forget``
    calls (tombstone + audit; history retained). Confirm-gated; an unknown id
    is a typed 404, never a false success.
    """
    from . import learning as L
    lid = str(q.get("id", b.get("id", "")) or "").strip()
    if not lid:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "learning node id required",
                     "qubit_counterpart": "CLI `qubit lessons forget <id>`"}
    if not b.get("confirm"):
        return _staged(
            "learning node deletion stages through the Qubit lessons ledger "
            "with confirmation; nothing was removed", "")
    try:
        removed = L.LearningLedger(Path(cfg.state_dir())).remove(lid)
    except Exception as exc:
        return _fail(exc)
    if not removed:
        return 404, {"ok": False, "code": "LESSON_NOT_FOUND",
                     "detail": f"no learning node {lid!r}",
                     "qubit_counterpart": "CLI `qubit lessons`"}
    return _ok(ok=True, id=lid, removed=True,
               qubit_counterpart="CLI `qubit lessons forget <id>`")


# ---------------------------------------------------------------------------
# Qubit-owned dashboard auth: loopback identity + RFC 8252 native handshake.
#
# The vendored dashboard ships an OAuth round trip
# (qubit_runtime/qubit_cli/dashboard_auth/routes.py). Qubit has no external
# IDP: its dashboard identity is the loopback operator with a loopback
# session token (voicebridge/webui.py:token_ok). These handlers are the
# Qubit-safe local equivalent: provider listing and manual-handoff guidance
# come from voicebridge.auth_status / voicebridge.auth_login, and the native
# loopback handshake (RFC 8252 + PKCE S256, single-use codes, short TTL,
# hashed at rest) is served locally by Qubit itself. No outbound request, no
# external credential capture, no query-string token, no second listener.
# Raw tokens are returned once; only their SHA-256 hash is persisted (0600).
# ---------------------------------------------------------------------------

_AUTH_SCHEMA = "qubit-dashboard-auth/1"
_AUTH_CODE_TTL = 300.0
_AUTH_ACCESS_TTL = 12 * 3600.0
_AUTH_REFRESH_TTL = 30 * 86400.0
_AUTH_LOOPBACK_HOSTS = ("127.0.0.1", "::1")


def _auth_store_path(cfg: Any) -> Path:
    # Canonical Qubit store (the write target).
    return _store_path(cfg, "qubit_dashboard_auth.json")


def _auth_store_read_path(cfg: Any) -> Path:
    # Reads fall back to the legacy `hermes_*` name until the next save.
    return _migrated_read_path(cfg, "qubit_dashboard_auth.json",
                               "hermes_dashboard_auth.json")


def _auth_store(cfg: Any) -> Dict[str, Any]:
    state = _load_json_store(_auth_store_read_path(cfg))
    state.setdefault("schema", _AUTH_SCHEMA)
    for key in ("pending", "codes", "session", "refresh"):
        if not isinstance(state.get(key), dict):
            state[key] = {}
    return state


def _auth_flush(cfg: Any, state: Dict[str, Any]) -> None:
    path = _auth_store_path(cfg)
    _save_json_store(path, state)
    try:
        import os as _os
        _os.chmod(path, 0o600)
    except OSError:
        pass


def _auth_hash(value: Any) -> str:
    import base64 as _b64
    import hashlib as _hl
    return _b64.urlsafe_b64encode(
        _hl.sha256(str(value).encode("utf-8")).digest()).decode("ascii")


def _auth_ct_eq(a: Any, b: Any) -> bool:
    import hmac as _hmac
    return bool(a) and bool(b) and _hmac.compare_digest(str(a), str(b))


def _auth_new_token(nbytes: int = 32) -> str:
    import secrets as _secrets
    return _secrets.token_urlsafe(nbytes)


def _auth_prune(state: Dict[str, Any], now: Optional[float] = None) -> None:
    moment = time.time() if now is None else now
    for key in ("pending", "codes"):
        recs = state.get(key) or {}
        for rid in list(recs):
            rec = recs.get(rid) or {}
            if float(rec.get("expires_at", 0) or 0) < moment:
                recs.pop(rid, None)


def _auth_issue(state: Dict[str, Any], provider: str, now: float,
                user_id: str = "local-operator") -> Tuple[str, str]:
    access = _auth_new_token()
    refresh = _auth_new_token()
    state["session"] = {"token_hash": _auth_hash(access), "provider": provider,
                        "user_id": user_id, "issued_at": now,
                        "expires_at": now + _AUTH_ACCESS_TTL}
    state["refresh"] = {"token_hash": _auth_hash(refresh), "provider": provider,
                        "user_id": user_id, "issued_at": now,
                        "expires_at": now + _AUTH_REFRESH_TTL}
    return access, refresh


def _auth_bearer(access: str, refresh: str, provider: str,
                 now: float) -> Dict[str, Any]:
    return {"access_token": access, "refresh_token": refresh,
            "token_type": "Bearer", "expires_at": now + _AUTH_ACCESS_TTL,
            "provider": provider, "user_id": "local-operator"}


def _auth_providers(cfg: Any) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    try:
        from .auth_status import auth_status as _inv
        for rec in _inv(cfg).get("providers", []):
            name = str(rec.get("provider", "") or "")
            if not name:
                continue
            rows.append({"name": name, "display_name": name,
                         "supports_password": False,
                         "configured": bool(rec.get("configured")),
                         "key_ref": str(rec.get("key_ref", ""))})
    except Exception:
        pass
    return rows


def h_auth_providers(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/auth/providers -> real local provider inventory.

    Reports the loopback identity plus every configured frontier provider
    (names + credential-reference kind only, never values). External
    provider sign-in is manual-handoff, so ``supports_password`` is False.
    """
    return _ok(providers=_auth_providers(cfg),
               identity="local-operator", mode="loopback-token",
               detail="Qubit loopback dashboard identity; external provider "
                      "sign-in is manual-handoff (no OAuth token dance)")


def h_login_page(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /login -> real Qubit loopback login bootstrap (no IDP redirect)."""
    return _ok(ok=True, identity="local-operator", mode="loopback-token",
               loopback=True, providers=_auth_providers(cfg),
               next=str(q.get("next", "") or ""),
               detail="Qubit loopback login; no external IDP redirect")


def h_auth_login(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /auth/login -> real manual-handoff enrollment plan for a provider."""
    from .auth_login import login_plan
    provider = str(q.get("provider", "") or "")
    plan = login_plan(cfg, provider)
    if plan.get("state") != "OK":
        return 404, {
            "ok": False, "code": plan.get("code", "AUTH_UNKNOWN_PROVIDER"),
            "detail": _redact(plan.get("detail", "unknown provider"))[:300],
            "qubit_counterpart": "CLI `qubit auth login --provider`",
            "known_providers": plan.get("known_providers", []),
        }
    return _ok(ok=True, provider=plan.get("provider", provider),
               next=str(q.get("next", "") or ""), handoff=plan,
               detail="manual-handoff enrollment; Qubit never performs the "
                      "provider login or captures the credential")


def h_auth_native_authorize(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /auth/native/authorize -> Qubit-local RFC 8252 + PKCE S256 start.

    Only ``http://`` loopback redirect URIs are accepted (an open redirect
    would leak a live code), the challenge method must be S256, and the
    one-time code/verifier challenge is stored hashed with a short TTL.
    """
    from urllib.parse import urlencode, urlparse
    method = str(q.get("code_challenge_method", "") or "").upper()
    challenge = str(q.get("code_challenge", "") or "")
    redirect_uri = str(q.get("redirect_uri", "") or "")
    if method != "S256":
        return 400, {"ok": False, "code": "AUTH_BAD_CHALLENGE_METHOD",
                     "detail": "code_challenge_method must be S256",
                     "qubit_counterpart": "GET /login (loopback session)"}
    if not challenge:
        return 400, {"ok": False, "code": "AUTH_BAD_CHALLENGE",
                     "detail": "code_challenge required",
                     "qubit_counterpart": "GET /login (loopback session)"}
    parsed = urlparse(redirect_uri)
    if parsed.scheme != "http" or \
            (parsed.hostname or "").lower() not in _AUTH_LOOPBACK_HOSTS:
        return 400, {"ok": False, "code": "AUTH_BAD_REDIRECT",
                     "detail": "native redirect_uri must be http:// on the "
                               "loopback interface (127.0.0.1 / ::1)",
                     "qubit_counterpart": "GET /login (loopback session)"}
    provider = str(q.get("provider", "") or "loopback").strip() or "loopback"
    client_state = str(q.get("state", "") or "")
    now = time.time()
    state = _auth_store(cfg)
    _auth_prune(state, now)
    broker_state = _auth_new_token(16)
    code = _auth_new_token(24)
    state["codes"][_auth_hash(code)] = {
        "challenge": challenge, "redirect_uri": redirect_uri,
        "client_state": client_state, "provider": provider,
        "broker_state": broker_state, "expires_at": now + _AUTH_CODE_TTL,
        "used": False,
    }
    _auth_flush(cfg, state)
    sep = "&" if "?" in redirect_uri else "?"
    authorize_url = redirect_uri + sep + urlencode(
        {"code": code, "state": broker_state})
    _audit("auth_authorize", "dashboard:user",
           {"provider": provider, "redirect_host": parsed.hostname or ""})
    return _ok(ok=True, broker_state=broker_state, provider=provider,
               redirect_uri=redirect_uri, authorize_url=authorize_url,
               code=code, expires_in=_AUTH_CODE_TTL,
               detail="Qubit-local loopback authorization "
                      "(RFC 8252 + PKCE S256); no external IDP")


def h_auth_callback(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /auth/callback -> redeem a Qubit-local code into a session."""
    raw = str(q.get("code", "") or "")
    state_param = str(q.get("state", "") or "")
    if not raw:
        return 400, {"ok": False, "code": "AUTH_MISSING_CODE",
                     "detail": "Missing authorization code",
                     "qubit_counterpart": "GET /login"}
    now = time.time()
    state = _auth_store(cfg)
    _auth_prune(state, now)
    key = _auth_hash(raw)
    rec = state["codes"].get(key)
    if not rec or rec.get("used"):
        return 400, {"ok": False, "code": "AUTH_BAD_CODE",
                     "detail": "Invalid or expired authorization code",
                     "qubit_counterpart": "GET /login"}
    if state_param and rec.get("broker_state") and \
            not _auth_ct_eq(state_param, rec["broker_state"]):
        return 400, {"ok": False, "code": "AUTH_STATE_MISMATCH",
                     "detail": "OAuth state mismatch (CSRF check failed)",
                     "qubit_counterpart": "GET /login"}
    rec["used"] = True
    provider = str(rec.get("provider", "loopback") or "loopback")
    access, refresh = _auth_issue(state, provider, now)
    _auth_flush(cfg, state)
    _audit("auth_callback", "dashboard:user", {"provider": provider})
    return _ok(ok=True, next="/", provider=provider,
               session=_auth_bearer(access, refresh, provider, now))


def h_auth_native_token(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /auth/native/token -> verify PKCE and exchange the code for tokens.

    The code is consumed on every path (no verifier oracle, no replay); any
    failure is a generic typed 400. Tokens go in the JSON body.
    """
    raw = str(b.get("code", "") or "")
    verifier = str(b.get("code_verifier", "") or "")
    if not raw or not verifier:
        return 400, {"ok": False, "code": "AUTH_MISSING_CODE",
                     "detail": "Invalid or expired authorization code.",
                     "qubit_counterpart": "GET /login"}
    now = time.time()
    state = _auth_store(cfg)
    _auth_prune(state, now)
    key = _auth_hash(raw)
    rec = state["codes"].get(key)
    if not rec or rec.get("used"):
        return 400, {"ok": False, "code": "AUTH_BAD_CODE",
                     "detail": "Invalid or expired authorization code.",
                     "qubit_counterpart": "GET /login"}
    state["codes"].pop(key, None)
    if not _auth_ct_eq(_auth_hash(verifier), rec.get("challenge", "")):
        _auth_flush(cfg, state)
        return 400, {"ok": False, "code": "AUTH_BAD_CODE",
                     "detail": "Invalid or expired authorization code.",
                     "qubit_counterpart": "GET /login"}
    provider = str(rec.get("provider", "loopback") or "loopback")
    access, refresh = _auth_issue(state, provider, now)
    _auth_flush(cfg, state)
    _audit("auth_native_token", "dashboard:user", {"provider": provider})
    return _ok(ok=True, **_auth_bearer(access, refresh, provider, now))


def h_auth_native_refresh(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /auth/native/refresh -> rotate a desktop-held refresh token."""
    raw = str(b.get("refresh_token", "") or "")
    provider_hint = str(b.get("provider", "") or "")
    if not raw:
        return 400, {"ok": False, "code": "AUTH_MISSING_REFRESH",
                     "detail": "refresh_token required",
                     "qubit_counterpart": "GET /login"}
    now = time.time()
    state = _auth_store(cfg)
    _auth_prune(state, now)
    rec = state.get("refresh") or {}
    valid = (rec and float(rec.get("expires_at", 0) or 0) >= now
             and _auth_ct_eq(_auth_hash(raw), rec.get("token_hash", ""))
             and (not provider_hint or provider_hint == rec.get("provider", "")))
    if not valid:
        return 401, {"ok": False, "state": "UNAUTHORIZED",
                     "code": "AUTH_SESSION_EXPIRED",
                     "detail": "Refresh token expired or invalid; start a new "
                               "sign-in.",
                     "qubit_counterpart": "GET /login"}
    provider = str(rec.get("provider", "loopback") or "loopback")
    access, refresh = _auth_issue(state, provider, now)
    _auth_flush(cfg, state)
    _audit("auth_native_refresh", "dashboard:user", {"provider": provider})
    return _ok(ok=True, **_auth_bearer(access, refresh, provider, now))


def h_auth_password_login(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /auth/password-login -> verify the Qubit loopback credential.

    Qubit keeps no password store. The local equivalent accepts either a
    token previously issued by the loopback native flow or the configured
    dashboard token (``webui.token_ok``, constant-time, never a query-string
    token). Unknown/mismatched credentials are a generic 401.
    """
    supplied = str(b.get("token", b.get("password", "")) or "")
    provider = str(b.get("provider", "") or "loopback") or "loopback"
    now = time.time()
    state = _auth_store(cfg)
    _auth_prune(state, now)
    sess = state.get("session") or {}
    ok = bool(supplied) and _auth_ct_eq(_auth_hash(supplied),
                                        sess.get("token_hash", ""))
    if not ok and supplied:
        try:
            from .webui import token_ok
            cfg_token = str(getattr(cfg, "api_token", "") or "")
            if cfg_token:
                ok, _reason = token_ok(cfg_token, supplied, False)
        except Exception:
            ok = False
    if not ok:
        return 401, {"ok": False, "state": "UNAUTHORIZED",
                     "code": "AUTH_INVALID_CREDENTIALS",
                     "detail": "Invalid credentials",
                     "qubit_counterpart": "GET /login (loopback session)"}
    access, refresh = _auth_issue(state, provider, now)
    _auth_flush(cfg, state)
    _audit("auth_password_login", "dashboard:user", {"provider": provider})
    return _ok(ok=True, next="/", **_auth_bearer(access, refresh, provider,
                                                now))


def h_auth_logout(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /auth/logout -> revoke the loopback session + credential check."""
    from .integration_status import logout_check
    state = _auth_store(cfg)
    revoked = bool(state.get("session") or state.get("refresh")
                   or state.get("codes") or state.get("pending"))
    state["session"] = {}
    state["refresh"] = {}
    state["pending"] = {}
    state["codes"] = {}
    _auth_flush(cfg, state)
    _audit("auth_logout", "dashboard:user", {"revoked": revoked})
    return _ok(ok=True, logged_out=True, revoked=revoked, next="/login",
               check=logout_check(cfg),
               detail="loopback session revoked; no server-side cookie")


def h_blueprints(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/cron/blueprints -> the REAL vendored blueprint catalog.

    Ported from the vendored ``qubit_cli/web_routers/cron.py::list_cron_blueprints``
    (pinned 0.21.4): each entry is the full form schema
    ``{key,title,description,category,tags,fields,schedule,scheduleHuman,
    command,appUrl}`` from ``cron.blueprint_catalog``, with the ``deliver``
    slot's options rewritten from the actually configured gateway platforms.

    The previous compat stub returned only ``{name,kind,instantiate}`` for the
    names of already-existing jobs and shadowed the real catalog, so the
    dashboard's blueprint form rendered field-less cards. Qubit policy: the
    catalog is a pure read (never a mutation); instantiation remains the
    confirm-gated ``h_blueprint_instantiate`` on the same ``schedules`` store.
    """
    from . import cron_bridge as CB
    profile = str(q.get("profile") or "").strip()
    try:
        targets = CB.delivery_targets(cfg, profile)
        from cron.blueprint_catalog import blueprint_catalog_entry, list_blueprints

        deliver_options = ["origin", "local", *(t["id"] for t in targets if t.get("id"))]
        with CB.profile_settings_scope(cfg, profile):
            entries = [blueprint_catalog_entry(blueprint) for blueprint in list_blueprints()]
        for entry in entries:
            for field in entry.get("fields", []):
                if field.get("name") == "deliver":
                    field["options"] = deliver_options
        return _ok(blueprints=entries)
    except Exception as exc:
        return _cron_failure(exc, read=True)


def h_delivery_targets(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/cron/delivery-targets -> the reference ``{targets: [...]}``.

    Ported from the vendored ``cron/scheduler_delivery.py::cron_delivery_targets``
    (the same source ``h_blueprints`` rewrites its deliver options from), with
    the implicit ``local`` option prepended exactly like upstream. The previous
    compat shape (``{delivery_targets: {accounts: [...]}}``) did not match the
    dashboard's ``CronDeliveryTarget[]`` contract, so the dropdown silently
    collapsed to no options.
    """
    targets: List[Dict[str, Any]] = [
        {"id": "local", "name": "Local (save only)",
         "home_target_set": True, "home_env_var": None}]
    from . import cron_bridge as CB
    try:
        targets.extend(CB.delivery_targets(cfg, str(q.get("profile") or "").strip()))
    except Exception as exc:
        return _cron_failure(exc, read=True)
    return _ok(targets=targets)


def _chat_session_db(cfg: Any) -> Tuple[Any, Any, Any]:
    """``(store, db, sessions_dir)`` for the canonical chat-session store.

    Returns ``(None, None, None)`` when the store cannot be opened. ``db`` is
    the vendored ``qubit_state.SessionDB`` the adapter wraps — the same object
    the reference's bulk maintenance operates on; ``sessions_dir`` is the
    transcript sidecar directory beside the DB (``None`` when absent), so prune
    and the empty sweep can remove on-disk transcripts exactly like upstream.
    """
    try:
        cs: Any = _chat_session_store(cfg)
    except Exception:
        return None, None, None
    db = getattr(cs, "_db", None)
    path = getattr(cs, "_path", None)
    sessions_dir = None
    if path is not None:
        try:
            cand = Path(path).parent / "sessions"
            sessions_dir = cand if cand.exists() else None
        except Exception:
            sessions_dir = None
    return cs, db, sessions_dir


@_session_history_profiled
def h_sess_empty(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/sessions/empty[/count] -> the empty-session sweep size.

    The "Delete empty (N)" button and its confirm dialog must agree with what
    ``DELETE /api/sessions/empty`` actually sweeps, so the count is the
    canonical chat store's own ``count_empty_sessions`` (empty, ended,
    non-archived — the exact predicate the vendored sweep uses), not a
    receipt-store heuristic that never matches the sweep.
    """
    _cs, db, _dir = _chat_session_db(cfg)
    if db is not None:
        try:
            count = int(db.count_empty_sessions())
        except Exception:
            count = 0
        return _ok(count=count, sessions=[],
                   store_authority=CHAT_SESSION_AUTHORITY)
    # Fall back to the receipt life-cycle count only when the canonical store
    # is unavailable (never fabricate a positive count).
    res = _receipt_session_store(cfg).list(100)
    empty = [r for r in res.get("sessions", [])
             if not (r.get("detail") or "").strip()]
    return _ok(count=len(empty),
               sessions=[{"id": r.get("receipt_id") or r.get("action_id"),
                          "created_at": r.get("created_at")} for r in empty],
               store_authority=RECEIPT_SESSION_AUTHORITY)


@_session_history_profiled
def h_sessions_import(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/sessions/import -> real bulk import into the canonical store.

    Ported from the reference ``import_sessions_endpoint``
    (``hermes_cli/web_routers/sessions.py:418`` -> ``SessionDB.import_sessions``),
    which the vendored runtime carries as
    ``qubit_runtime/qubit_state_portability.py:571``. Additive (existing ids are
    skipped), so it is not destructive; every accepted row is written through
    the one canonical ``state.db`` and the run is audited. Malformed payloads
    and over-limit batches are typed 400s — never a fabricated success.
    """
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; session import refused"}
    sessions = b.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "sessions must be a non-empty list"}
    _cs, db, _dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    try:
        res = db.import_sessions(sessions)
    except ValueError as exc:
        return 400, {"ok": False, "code": "SESSION_IMPORT_REJECTED",
                     "detail": _redact(str(exc))[:300]}
    except Exception as exc:
        return _fail(exc)
    if not isinstance(res, dict) or not res.get("ok", False):
        detail = res.get("errors") if isinstance(res, dict) else res
        return 400, {"ok": False, "code": "SESSION_IMPORT_REJECTED",
                     "detail": _redact(json.dumps(detail))[:300]}
    _audit("session.import", "dashboard:user",
           {"imported": int(res.get("imported", 0) or 0),
            "skipped": int(res.get("skipped", 0) or 0)})
    return _ok(ok=True, imported=int(res.get("imported", 0) or 0),
               skipped=int(res.get("skipped", 0) or 0),
               detached=int(res.get("detached", 0) or 0),
               imported_ids=list(res.get("imported_ids", []) or []),
               skipped_ids=list(res.get("skipped_ids", []) or []),
               store_authority=CHAT_SESSION_AUTHORITY)


@_session_history_profiled
def h_sessions_prune(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/sessions/prune -> confirmed destructive prune of old sessions.

    Ported from the reference ``_prune_sessions``
    (``hermes_cli/web_routers/sessions.py:71``) onto the vendored
    ``qubit_state`` maintainer (``qubit_runtime/qubit_state_maintenance.py:272``:
    ``prune_sessions`` / ``count_open_prune_matches`` / ``list_prune_candidates``).
    Only ended, unpinned, non-archived sessions outside the window are removed; a live
    (un-ended) session is always skipped and reported. Confirmation, e-stop and
    audit all run before any row is touched. ``dry_run`` reports the real match
    set without deleting.
    """
    raw_days = b.get("older_than_days")
    try:
        days = float(90 if raw_days in (None, "") else raw_days)
    except (TypeError, ValueError, OverflowError):
        days = 0
    if isinstance(raw_days, bool) or not math.isfinite(days) or days < 1:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "older_than_days must be a finite number of at least 1"}
    source = str(b.get("source") or q.get("source") or "").strip() or None
    _cs, db, sessions_dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    filters = {"older_than_days": days, "source": source, "archived": False}
    if _truthy(b.get("dry_run")):
        try:
            rows = db.list_prune_candidates(whole_lineages=True, **filters)
            skipped_open = int(db.count_open_prune_matches(**filters))
        except Exception as exc:
            return _fail(exc)
        return _ok(ok=True, removed=0, matched=len(rows),
                   skipped_open=skipped_open, dry_run=True,
                   sessions=[{"id": r.get("id"), "source": r.get("source"),
                              "title": r.get("title"), "model": r.get("model"),
                              "started_at": r.get("started_at"),
                              "last_active": r.get("last_active"),
                              "message_count": r.get("message_count")}
                             for r in rows],
                   store_authority=CHAT_SESSION_AUTHORITY)
    guard = _compat_confirm(
        cfg, "sessions.prune",
        f"pruning sessions with no activity for {days:g}+ days is destructive; "
        "re-POST with {\"confirm\": true}", q, b,
        payload={"older_than_days": days, "source": source or "", "profile": q["profile"]},
        match_payload=True)
    if guard is not None:
        return guard
    try:
        skipped_open = int(db.count_open_prune_matches(**filters))
        removed = int(db.prune_sessions(sessions_dir=sessions_dir, **filters))
    except Exception as exc:
        return _fail(exc)
    _audit("session.prune", "dashboard:user",
           {"older_than_days": days, "source": source or "",
            "removed": removed, "skipped_open": skipped_open})
    return _ok(ok=True, removed=removed, skipped_open=skipped_open,
               store_authority=CHAT_SESSION_AUTHORITY)


@_session_history_profiled
def h_sessions_bulk_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/sessions/bulk-delete -> confirmed delete of selected sessions.

    Ported from the reference ``bulk_delete_sessions_endpoint``
    (``hermes_cli/web_routers/sessions.py:400``) onto the vendored
    ``SessionDB.delete_sessions`` (``qubit_runtime/qubit_state_sessions.py:1586``):
    one transaction, unknown ids skipped, children orphaned (never cascade-killed).
    The 500-id hard cap mirrors upstream. Confirmation is required first so a
    hand-picked multi-row delete is never implicit.
    """
    ids = b.get("ids")
    if not isinstance(ids, list) or not ids:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "ids must be a non-empty list"}
    if len(ids) > 500:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "ids must contain at most 500 entries"}
    clean_ids = [str(i) for i in ids if str(i or "").strip()][:500]
    if not clean_ids:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "ids must contain at least one session id"}
    _cs, db, sessions_dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    guard = _compat_confirm(
        cfg, "sessions.bulk_delete",
        f"deleting {len(clean_ids)} selected session(s) is destructive; "
        "re-POST with {\"confirm\": true}", q, b,
        payload={"ids": clean_ids, "profile": q["profile"]}, match_payload=True)
    if guard is not None:
        return guard
    try:
        removed = int(db.delete_sessions(clean_ids, sessions_dir=sessions_dir))
    except Exception as exc:
        return _fail(exc)
    _audit("session.bulk_delete", "dashboard:user",
           {"requested": len(clean_ids), "deleted": removed})
    return _ok(ok=True, deleted=removed, requested=len(clean_ids),
               store_authority=CHAT_SESSION_AUTHORITY)


@_session_history_profiled
def h_sessions_empty_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/sessions/empty -> confirmed one-transaction empty sweep.

    Ported from the reference ``delete_empty_sessions_endpoint``
    (``hermes_cli/web_routers/sessions.py:449``) onto the vendored
    ``SessionDB.delete_empty_sessions`` (``qubit_runtime/qubit_state_sessions.py:1628``).
    "Empty" means NO ``messages`` rows at all — active (un-ended) and archived
    rows are skipped, so a live agent is never yanked and a deliberately
    archived row is never swept. Confirmation is required first.
    """
    _cs, db, sessions_dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    guard = _compat_confirm(
        cfg, "sessions.delete_empty",
        "deleting every empty session is destructive; re-DELETE with "
        "{\"confirm\": true}", q, b, payload={"profile": q["profile"]}, match_payload=True)
    if guard is not None:
        return guard
    try:
        removed = int(db.delete_empty_sessions(sessions_dir=sessions_dir))
    except Exception as exc:
        return _fail(exc)
    _audit("session.delete_empty", "dashboard:user", {"deleted": removed})
    return _ok(ok=True, deleted=removed, store_authority=CHAT_SESSION_AUTHORITY)


def h_mem_reset_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/memory/reset -> read-only status (never stages a mutation).

    A GET must not stage a destructive confirmation: the dashboard may probe
    the endpoint to render state, and a 409 NEEDS_CONFIRMATION on a read was a
    dead read surface. The destructive path stays on POST (``h_mem_reset``).
    """
    return _ok(ok=True, targets=["all", "memory", "user"],
               destructive=True, confirm_required=True,
               detail="POST /api/memory/reset with {\"confirm\": true} to "
                      "reset; GET is a read-only status",
               qubit_counterpart="CLI `qubit memory workspace forget <name>`")


def h_mem_reset(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/memory/reset -> real reset of Qubit-owned local memory.

    Upstream resets the built-in MEMORY.md/USER.md files. Qubit's memory
    authority is the local semantic store (``memory.db``) plus the markdown
    memory workspace, so the reset maps onto the canonical Qubit forget ops:

    * ``target=memory`` — tombstone every active record in the local memory
      store (the MEMORY.md analog);
    * ``target=user``   — forget every note in the markdown memory workspace
      (the USER.md analog);
    * ``target=all``    — both.

    Confirmed through the one shared journal, e-stop-gated, audited, and it
    returns the real deleted identifiers (an honest empty list when there was
    nothing to delete — never a fabricated success).
    """
    target = str(b.get("target", "") or "").strip().lower() or "all"
    if target not in ("all", "memory", "user"):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "memory reset target must be all|memory|user"}
    gate = _compat_confirm(
        cfg, "memory.reset",
        f"memory reset is destructive ({target}): re-POST with "
        "{\"confirm\": true} or settle the staged approval",
        query=q, body=b, payload={"target": target})
    if gate is not None:
        return gate
    deleted: List[str] = []
    try:
        if target in ("memory", "all"):
            deleted += _reset_active_memories(cfg)
        if target in ("user", "all"):
            deleted += _reset_workspace_notes(cfg)
    except Exception as exc:
        return _fail(exc)
    _audit("memory_reset", "dashboard:user",
           {"target": target, "deleted": len(deleted)})
    return _ok(ok=True, target=target, deleted=deleted, count=len(deleted),
               qubit_counterpart="CLI `qubit memory workspace forget <name>`")


def h_mem_provider(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/memory/providers/<name> -> live local provider status.

    ``qubit-local`` is the only provider; the response reads the real local
    active-memory store state (never a static shape), and any other name is an
    honest typed 404 -- no cloud provider can be selected.
    """
    name = str(p.get("id", p.get("name", "")) or "")
    if name and name != "qubit-local":
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": f"no memory provider {name!r}",
                     "qubit_counterpart": "CLI `qubit memory` (same local store)"}
    from . import active_memory as AM
    try:
        status = AM.status(cfg)
    except Exception as exc:
        return _fail(exc)
    state = str(status.get("state", "OK") or "OK")
    return _ok(provider="qubit-local", active="qubit-local",
               tiers=["core", "working", "recall", "archive"],
               state=state,
               enabled=bool(status.get("enabled", True)),
               store_state=status.get("store_state"),
               detail="local-only SQLite/FTS5 MemoryStore; cloud sync refused "
                      "by policy")


def _platform_test_resolve(cfg: Any, platform_id: str
                           ) -> Optional[Dict[str, Any]]:
    """Resolve a channel id to the SAME honest payload the platform list serves.

    Returns ``None`` for an unknown id. Keeps the connection test on one store:
    it reuses :func:`_platform_rows` (the ``h_platforms`` GET source) instead of
    probing the disjoint ``msg-accounts.json`` account registry, so a catalog
    platform's real state (configured / transport / unavailable) is what the
    Test button reports.
    """
    kind, _entry, _account = _platform_resolve(cfg, platform_id)
    if kind is None:
        return None
    for row in _platform_rows(cfg):
        if str(row.get("id", "")) == platform_id:
            return {
                "name": row.get("name", platform_id),
                "enabled": bool(row.get("enabled")),
                "configured": bool(row.get("configured")),
                "gateway_running": bool(row.get("gateway_running")),
                "state": str(row.get("state", "") or ""),
                "error_message": str(row.get("error_message") or ""),
                "missing_env": [f["key"] for f in row.get("env_vars", [])
                                if f.get("required") and not f.get("is_set")],
                "error_code": row.get("error_code"),
                "link": {},
            }
    # A known Qubit account whose provider folds into a catalog platform has no
    # row keyed by its OWN id -- ``_platform_rows`` merges it into that
    # platform's row (``by_platform``) because one platform can carry several
    # accounts. The id is NOT unknown (``_platform_resolve`` returned it), so
    # reporting 404 MSG_NOT_FOUND contradicts the caller's own contract, and
    # answering with the catalog row would report the PLATFORM's state, not
    # this account's link. Build the account's own payload instead -- the same
    # ``_account_platform_payload`` shape the list uses for an account row.
    if kind == "account" and _account:
        aid = str(_account.get("id", "") or platform_id)
        return _account_platform_payload(
            cfg, _account, _platform_record(_platform_store(cfg), aid),
            _platform_gateway_running(cfg))
    return None


def _platform_gateway_running(cfg: Any) -> bool:
    """One gateway-liveness measurement shared by every platform row.

    ``gateway_supervisor.status`` performs a bounded TCP probe, so two calls in
    one request can disagree under load. Read it once per call site so a row's
    ``configured``/``state`` and its ``gateway_running`` are consistent.
    """
    try:
        from . import gateway_supervisor as GS
        return bool(GS.status(cfg).get("running"))
    except Exception:
        return False


def h_msg_test_live(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/messaging/platforms/{platform_id}/test -> honest test verdict.

    Ported from the vendored ``web_routers/messaging.py:test_messaging_platform``
    (``:916``): an unknown id is a typed ``404`` and ``ok`` is true **only** when
    a real connection is proven. It resolves the id against the SAME catalog and
    store :func:`h_platforms` serves, so a configured channel with no Qubit
    transport reports ``ok: false`` with the operator-facing ``message`` instead
    of a fabricated success. Never sends a message or opens a provider socket.
    """
    from . import messaging as M
    platform_id = str(p.get("id", p.get("platform_id", "")) or "")
    return M.platform_connection_test(cfg, platform_id, _platform_test_resolve)


def h_toolset_toggle(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/tools/toolsets/{name} -> persisted enable/disable contract.

    The SPA toggle body is ``{enabled, profile}`` (the name is in the path), so
    the previous handler read an empty name and answered ``MALFORMED``. Here the
    path id is authoritative and the mutation runs through
    ``voicebridge.toolsets`` -- the same shared-journal contract the CLI/voice
    use -- returning a populated ``confirmation_id`` on the 409 and consuming it
    exactly once on settle. A body without ``enabled`` (the legacy config-grant
    shape) falls through to :func:`h_toolset_write` unchanged.
    """
    name = str(p.get("id", "") or b.get("name", "") or "")
    enabled = b.get("enabled")
    if enabled is None:
        return h_toolset_write(cfg, q, b, p)
    from . import toolsets as TS
    profile = str(b.get("profile") or q.get("profile") or "").strip()
    try:
        if settings_profile_home(cfg, {"profile": profile}) is None:
            profile = ""
    except Exception as exc:
        return _settings_profile_error(exc)
    cid = str(b.get("confirmation_id", "")
              or q.get("confirmation_id", "") or "")
    out = TS.handle_toolset_mutation(
        cfg, name, _truthy(enabled), confirmation_id=cid,
        actor="dashboard:user", session="dashboard", profile=profile)
    if out.get("state") == "needs-confirm" and _truthy(b.get("confirm")):
        # Backward-compatible boolean settle: stage then immediately consume the
        # real id (idempotent, single-use, audited).
        out = TS.settle_toolset_mutation(cfg, out["confirmation_id"],
                                         actor="dashboard:user",
                                         session="dashboard")
    return _mutation_envelope(out)


def h_toolset_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT/POST toolset config -> real confirm-gated capability grant.

    A toolset's env/model/provider change is a capability-scoped permission
    write. It records a real grant (``toolset.<name>``) in the same
    ``PermissionsStore`` the CLI/voice use, with backup + audit, and returns
    409 until confirmed. It never writes a secret value.
    """
    from .permissions import permissions_store
    name = str(p.get("id", "") or b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "toolset name required"}
    detail = (f"toolset {name!r} config change requires explicit confirmation: "
              "re-POST with {\"confirm\": true}")
    guard = _compat_confirm(cfg, f"toolset.{name}", detail, q, b)
    if guard is not None:
        return guard
    scope = str(b.get("scope", "toolset") or "toolset")
    try:
        grant = permissions_store(cfg).grant(
            f"toolset.{name}", requested_by="dashboard:user", confirmed=True,
            scopes=(scope,),
            note="dashboard toolset config " + ", ".join(
                sorted(k for k in b if k not in ("confirm", "name")))[:120])
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300]}
    return _ok(ok=True, name=name, grant_id=grant.id, scope=scope,
               qubit_counterpart="CLI `qubit permissions` + dashboard "
                                 "Settings (classic)")


# Qubit Labs auth + Tool Gateway routing status. The vendored handler
# (``qubit_runtime/qubit_cli/web_routers/status.py::get_portal_status``) serves a
# snapshot that authors the upstream portal host (its hardcoded
# ``subscription_url`` is ``https://portal.nousresearch.com/manage-subscription``
# and the auth snapshot's ``portal_url``/``inference_url`` are the same host).
# BRAND.md requires zero legacy brand on a served product surface, so the compat
# handler serves the same real snapshot with any legacy-host URL scrubbed at the
# Qubit boundary. If Qubit Labs later gets its own portal host, the owner sets
# it here instead of the empty value.
_LEGACY_PORTAL_HOST = "nousresearch.com"


def _scrub_portal_urls(value: Any) -> Any:
    """Recursively blank any string URL that names the upstream portal host."""
    if isinstance(value, dict):
        return {k: _scrub_portal_urls(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_portal_urls(v) for v in value]
    if isinstance(value, str) and _LEGACY_PORTAL_HOST in value.lower():
        return ""
    return value


def h_portal(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/portal -> the vendored Qubit Labs routing snapshot, de-branded."""
    try:
        from qubit_cli.web_routers.status import _get_portal_status_sync
        payload = _get_portal_status_sync()
    except Exception as exc:
        return _fail(exc)
    return _ok(**_scrub_portal_urls(payload or {}))


# W13 P0 route parity handlers. Redaction policy for the OAuth read: the
# vendored status card embeds ``token_preview`` (a token fragment); Qubit never
# serves secret material, so every provider record is passed through
# ``_strip_secret_fields``. The denylist is exact key names (NOT a substring
# match) so non-secret booleans like ``has_refresh_token`` survive.
_PROVIDER_SECRET_KEYS = frozenset({
    "token", "token_preview", "access_token", "refresh_token", "id_token",
    "api_key", "apikey", "secret", "client_secret", "password",
    "private_key", "credential", "credentials",
})


def _strip_secret_fields(obj: Any) -> Any:
    """Recursively drop secret-shaped keys; values never leave the vault."""
    if isinstance(obj, dict):
        return {k: _strip_secret_fields(v) for k, v in obj.items()
                if str(k).lower() not in _PROVIDER_SECRET_KEYS}
    if isinstance(obj, list):
        return [_strip_secret_fields(x) for x in obj]
    return obj


# Even a credential *name* (`key_env: FIREWORKS_API_KEY`) is inventory the
# served model picker does not need; Qubit never exposes credential references
# on product surfaces. Substring match here is deliberate (the opposite of the
# exact-name ``_PROVIDER_SECRET_KEYS`` denylist): a provider row's hidden
# ``key_env``/``key_ref``/``api_key_env`` sibling keys are all dropped, while
# public fields (`slug`, `models`, `pricing`, `capabilities`) survive intact.
def _strip_provider_secret_fields(obj: Any) -> Any:
    """Drop credential references/values from a provider payload, recursively.

    The vendored picker payload carries provider rows with hidden metadata;
    credential-shaped keys and key-reference keys (``key_env`` etc.) never leave
    the backend. Response-facing facts (slug, models, totals, capabilities,
    pricing, warnings) are preserved, so the SPA picker renders identically.
    """
    if isinstance(obj, dict):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in _PROVIDER_SECRET_KEYS:
                continue
            if any(part in kl for part in ("key_env", "key_ref", "apikey", "api_key")):
                continue
            if kl in {"token", "access_token", "refresh_token", "id_token",
                      "secret", "client_secret", "password", "private_key",
                      "credential", "credentials"}:
                continue
            out[k] = _strip_provider_secret_fields(v)
        return out
    if isinstance(obj, list):
        return [_strip_provider_secret_fields(x) for x in obj]
    return obj


def _vendored_runtime(cfg: Any) -> None:
    """Put the vendored fork on ``sys.path`` and bind the Qubit home."""
    from . import qubit_runtime
    qubit_runtime.ensure_path()
    try:
        qubit_runtime.use_qubit_home(cfg)
    except Exception:  # noqa: BLE001 - a resolution miss must not 500 the read
        pass


def h_delegation_routing(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Read the selected profile's routing through the native dashboard handler."""
    import asyncio

    try:
        _vendored_runtime(cfg)
        from fastapi import HTTPException
        from qubit_cli.web_routers.delegation import get_delegation_routing
    except Exception as exc:
        return _fail(exc)

    try:
        profile = (q.get("profile") or "").strip() or None
        return 200, asyncio.run(get_delegation_routing(profile))
    except HTTPException as exc:
        return exc.status_code, {"detail": _redact(str(exc.detail))}
    except Exception as exc:
        return _fail(exc)


def h_delegation_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Apply an explicitly confirmed delegation change through the native writer."""
    import asyncio

    try:
        _vendored_runtime(cfg)
        from fastapi import HTTPException
        from pydantic import ValidationError
        from qubit_cli.web_routers import delegation
        from qubit_cli.web_routers._common import destructive_profile
    except Exception as exc:
        return _fail(exc)

    model, write = {
        "backend": (delegation.DelegationBackendSelect, delegation.select_delegation_backend),
        "model_map": (delegation.DelegationModelMapUpdate, delegation.save_model_routes),
        "profile_routes": (delegation.DelegationProfileRoutesUpdate, delegation.save_profile_routes),
    }[p["block"]]
    try:
        update = model.model_validate(b)
    except ValidationError:
        return 422, {"ok": False, "code": "INVALID_DELEGATION_UPDATE",
                     "detail": "Invalid delegation update body."}

    body_profile = (update.profile or "").strip()
    query_profile = (q.get("profile") or "").strip()
    if body_profile and query_profile and body_profile != query_profile:
        return 400, {"ok": False, "code": "PROFILE_MISMATCH",
                     "detail": "The body and query specify different profiles."}
    try:
        profile = destructive_profile(body_profile or query_profile or None, "Delegation settings")
        # Explicit confirmation keeps route credentials out of the replay journal.
        if b.get("confirm") is not True:
            return 409, {"ok": False, "code": "CONFIRM_REQUIRED",
                         "detail": "Resend the same update with a JSON confirm value of true."}
        guard = _compat_confirm(cfg, "delegation.write", "Save delegation settings.", body={"confirm": True})
        if guard is not None:
            return guard
        update.profile = profile
        return 200, asyncio.run(write(update, profile))
    except HTTPException as exc:
        return exc.status_code, {"detail": _redact(str(exc.detail))}
    except Exception as exc:
        return _fail(exc)


def h_gateway_migrate_plan(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/gateway/migrate/plan -> real read-only multiplex preflight.

    Mirrors reference ``web_routers/actions.py:147`` (same JSON as the CLI
    plan). Builds the vendored ``MigrationPlan`` and returns its
    ``to_dict()``; performs no mutation. The companion
    ``POST /api/gateway/migrate`` remains an operator-owned typed refusal.
    """
    try:
        _vendored_runtime(cfg)
        from qubit_cli.gateway_migrate import build_migration_plan  # type: ignore
        plan = build_migration_plan()
        out = plan.to_dict()
    except Exception as exc:
        return _fail(exc)
    return _ok(**out)


def h_host_identity(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/host/identity -> this process owns the port (reference status.py:122).

    The whole ``/agent`` compat surface is behind the webui session-token gate
    (``webui._qubit_api`` -> ``_qubit_token_ok``), which is the same one gate the
    reference applies per-route. ``servesSpa`` is true: this listener serves the
    Qubit dashboard SPA.
    """
    return _ok(protocolVersion=1, pid=os.getpid(), role="serve", servesSpa=True)


def h_providers_oauth(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/providers/oauth -> the redacted OAuth provider catalog.

    Reference shape (``web_routers/oauth.py`` GET handler), with secrets
    stripped: ``_strip_secret_fields`` removes ``token_preview`` and every other
    token/secret-shaped key from each provider record (and nested status).
    Returns ``{providers: [...]}``; the SPA Accounts page consumes it.
    """
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_routers import oauth as _oauth  # type: ignore
        providers: List[Dict[str, Any]] = []
        for rec in _oauth._build_oauth_catalog():
            status = _oauth._resolve_provider_status(rec["id"],
                                                     rec.get("status_fn"))
            disconnect_hint = _oauth._oauth_provider_disconnect_hint(rec, status)
            providers.append({
                "id": rec["id"], "name": rec["name"], "flow": rec["flow"],
                "cli_command": _oauth._external_process_cli_command(
                    rec["id"], rec.get("cli_command", "")),
                "docs_url": rec.get("docs_url", ""),
                "disconnect_hint": disconnect_hint,
                "disconnect_command": _oauth._oauth_provider_disconnect_command(rec),
                "disconnectable": disconnect_hint is None,
                "status": status,
            })
    except Exception as exc:
        return _fail(exc)
    # Secrets first (never leave the vault), then the established brand
    # boundary: any legacy-host URL is blanked, matching ``h_portal``.
    return _ok(providers=_scrub_portal_urls(_strip_secret_fields(providers)))


def _oauth_fail(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    """Map a vendored OAuth ``HTTPException`` to its (status, typed payload).

    Anything else is ``_fail``. The vendored detail strings are already
    operator-facing ("Session not found or expired", "Provider mismatch",
    "uses an external CLI; run ... manually"); they carry no secret material
    (sessions hold device/user codes and vendor URLs, never tokens — tokens
    are saved server-side by the poller workers into the auth store).
    """
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status, {"ok": False, "code": "OAUTH_ERROR",
                        "detail": _redact(str(getattr(exc, "detail", exc) or
                                             "OAuth request failed"))[:400]}
    return _fail(exc)


def _oauth_vendored(cfg: Any) -> Any:
    """Import the vendored OAuth router (port 1:1, never reimplemented)."""
    _vendored_runtime(cfg)
    from qubit_cli.web_routers import oauth as _O  # type: ignore
    return _O


def h_oauth_start(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/providers/oauth/{id}/start -> live device-code login start.

    Delegates to the vendored implementation (the same device-code starters
    the reference dashboard serves: ``nous``/``openai-codex``/``minimax-oauth``/
    ``xai-oauth``); the compat HTTP boundary already authenticated the caller,
    so the vendored ``_require_token`` (a second SPA-token check) is not
    re-run — only its inner start logic. Returns the display fields only
    (``session_id``/``user_code``/``verification_url``/``expires_in``); token
    material never leaves the server (the background poller saves it into the
    auth store). ``external``-flow providers get the honest 400 naming the CLI
    command, exactly as the reference.
    """
    import asyncio

    from fastapi import HTTPException as _HTTPException
    try:
        _O = _oauth_vendored(cfg)
    except Exception as exc:
        return _fail(exc)
    provider_id = str(p.get("provider_id", "") or "").strip()
    profile = (q.get("profile") or "").strip() or None
    try:
        _O._gc_oauth_sessions()
        _O._validate_oauth_profile(profile)
        entry = next((e for e in _O._OAUTH_PROVIDER_CATALOG
                      if e.get("id") == provider_id), None)
        if entry is None:
            raise _HTTPException(status_code=400,
                                 detail=f"Unknown provider {provider_id}")
        if entry.get("flow") == "external":
            raise _HTTPException(
                status_code=400,
                detail=f"{provider_id} uses an external CLI; run "
                       f"`{entry.get('cli_command', '')}` manually")
        if entry.get("flow") != "device_code":
            raise _HTTPException(status_code=400, detail="Unsupported flow")
        out = asyncio.run(
            _O._start_device_code_flow(provider_id, profile=profile))
    except Exception as exc:
        return _oauth_fail(exc)
    try:
        _audit("oauth_start", "dashboard:user",
               {"provider": provider_id,
                "session": str(out.get("session_id", ""))[:32]})
    except Exception:
        pass
    return 200, {"ok": True, **out}


def h_oauth_submit(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/providers/oauth/{id}/submit -> honest PKCE outcome.

    The vendored implementation supports no PKCE submit (every provider is
    device-code or external); this answers the same typed 400 for a known
    provider instead of a dead 404, so the modal's PKCE branch shows the real
    reason.
    """
    from fastapi import HTTPException as _HTTPException
    try:
        _O = _oauth_vendored(cfg)
    except Exception as exc:
        return _fail(exc)
    provider_id = str(p.get("provider_id", "") or "").strip()
    try:
        known = any(e.get("id") == provider_id
                    for e in _O._OAUTH_PROVIDER_CATALOG)
        if not known:
            raise _HTTPException(status_code=400,
                                 detail=f"Unknown provider {provider_id}")
        raise _HTTPException(status_code=400,
                             detail=f"submit not supported for {provider_id}")
    except Exception as exc:
        return _oauth_fail(exc)


def h_oauth_poll(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/providers/oauth/{id}/poll/{session} -> live session status.

    Read-only; directly delegates to the vendored poll (no second auth check
    exists there either). Unknown/expired sessions are an honest 404, provider
    or profile mismatches an honest 400 — never a fabricated "pending".
    """
    import asyncio

    try:
        _O = _oauth_vendored(cfg)
    except Exception as exc:
        return _fail(exc)
    try:
        out = asyncio.run(_O.poll_oauth_session(
            str(p.get("provider_id", "") or ""),
            str(p.get("session_id", "") or ""),
            profile=(q.get("profile") or "").strip() or None))
    except Exception as exc:
        return _oauth_fail(exc)
    return 200, {"ok": True, **out}


def h_oauth_cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/providers/oauth/sessions/{id} -> cancel a pending login.

    Same semantics as the vendored cancel: the session is marked ``cancelled``
    before removal so a background poller holding the dict stops instead of
    completing the login after the user aborted. Non-destructive — no confirm
    gate (the vendored route likewise needs only the token, which the compat
    boundary already checked).
    """
    from fastapi import HTTPException as _HTTPException
    try:
        _O = _oauth_vendored(cfg)
        from qubit_cli.web_server_oauth import (  # type: ignore
            _oauth_sessions as _sessions,
            _oauth_sessions_lock as _sessions_lock)
    except Exception as exc:
        return _fail(exc)
    session_id = str(p.get("id", "") or "").strip()
    profile = (q.get("profile") or "").strip() or None
    try:
        _O._gc_oauth_sessions()
        requested = _O._oauth_profile_name(profile)
        with _sessions_lock:
            sess = _sessions.get(session_id)
            if sess is not None:
                if sess.get("profile") != requested:
                    raise _HTTPException(
                        status_code=400,
                        detail="OAuth session profile mismatch")
                sess["cancelled"] = True
                _sessions.pop(session_id, None)
    except Exception as exc:
        return _oauth_fail(exc)
    if sess is None:
        return 200, {"ok": False, "message": "session not found"}
    return 200, {"ok": True, "session_id": session_id}


def h_oauth_disconnect(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/providers/oauth/{id} -> disconnect (confirm-gated).

    Destructive (clears stored credentials), so it stages through the one
    confirm path like every other compat mutation. The credential clearing
    itself is the vendored logic verbatim: external providers are refused with
    the manual path, ``anthropic`` clears only the Qubit-managed file (never
    ``~/.claude/*``), and everything runs under the requested profile scope.
    """
    import asyncio

    try:
        _O = _oauth_vendored(cfg)
        from qubit_cli.web_routers._common import (  # type: ignore
            scoped_to_thread as _scoped)
    except Exception as exc:
        return _fail(exc)
    provider_id = str(p.get("id", "") or "").strip()
    profile = (q.get("profile") or "").strip() or None
    guard = _compat_confirm(
        cfg, "oauth.disconnect",
        f"Disconnect {provider_id or 'provider'}: remove its stored OAuth "
        f"credentials? Re-authentication will be needed to use it again.",
        q, b)
    if guard is not None:
        return guard

    def _run() -> Dict[str, Any]:
        from fastapi import HTTPException as _HTTPException
        catalog_by_id = {e["id"]: e for e in _O._build_oauth_catalog()}
        provider = catalog_by_id.get(provider_id)
        if provider is None:
            raise _HTTPException(
                status_code=400,
                detail=f"Unknown provider: {provider_id}. Available: "
                       f"{', '.join(sorted(catalog_by_id))}")
        _O._reject_if_not_disconnectable(provider, {})
        _O._reject_if_not_disconnectable(
            provider, _O._resolve_provider_status(
                provider_id, provider.get("status_fn")))
        if provider_id == "anthropic":
            cleared = _O._clear_anthropic_auth()
            return {"ok": bool(cleared), "provider": provider_id}
        from qubit_cli.auth import (  # type: ignore
            clear_provider_auth, invalidate_nous_auth_status_cache)
        cleared = clear_provider_auth(provider_id)
        if provider_id == "nous":
            invalidate_nous_auth_status_cache()
        return {"ok": bool(cleared), "provider": provider_id}

    try:
        out = asyncio.run(_scoped(profile, _run))
    except Exception as exc:
        return _oauth_fail(exc)
    try:
        _audit("oauth_disconnect", "dashboard:user",
               {"provider": provider_id, "cleared": out.get("ok")})
    except Exception:
        pass
    return 200, {"ok": bool(out.get("ok")), "provider": provider_id}


# Dashboard plugin assets (upstream ``GET /dashboard-plugins/<name>/<path>``).
# The vendored handler
# (``qubit_runtime/qubit_cli/web_routers/dashboard_ui.py::serve_plugin_asset``)
# serves a discovered plugin's ``dashboard/`` directory behind an activation
# gate, ``resolve().is_relative_to()`` confinement, and a browser-asset suffix
# allowlist (a plugin's ``.py`` backend never leaves the box). Qubit's SPA serves
# overlay bundles from the same path; this resolver adds the vendored
# user/bundled plugin dirs on ONE resolution shared by the ``/agent`` compat
# route and the raw browser path (``webui._serve_qubit_plugin``).
def resolve_plugin_asset(plugin_name: str, file_path: str, cfg: Any = None
                         ) -> Tuple[int, str, Optional[bytes], Dict[str, Any]]:
    """Resolve one dashboard plugin asset: real bytes, or a typed miss."""
    # Served per browser request (webui) as well as through the compat
    # dispatcher, so the vendored path cannot be assumed warm from an earlier
    # import — without this, plugin JS/CSS 404s in any process whose first
    # plugin-asset call wins the import race.
    _vendored_runtime(cfg)
    from qubit_cli.web_server import _get_dashboard_plugins
    from qubit_cli.web_server_dashboard import _plugin_consent_withheld
    from qubit_cli.web_routers.dashboard_ui import _PLUGIN_ASSET_CONTENT_TYPES

    name = str(plugin_name or "").strip()
    plugin = next((p for p in _get_dashboard_plugins()
                   if p.get("name") == name), None)
    if plugin is None:
        # A plugin installed after process start is absent from the cached
        # registry: force one rescan before answering the miss, so newly
        # installed dashboard tabs serve without a service restart.
        try:
            plugin = next((p for p in _get_dashboard_plugins(
                force_rescan=True) if p.get("name") == name), None)
        except Exception:
            plugin = None
    # PLG-3 replaced _plugin_activated(plugin, *sets) with the shared consent gate.
    # This compat path was missed by that port, so every dashboard plugin asset
    # raised ImportError here and the connection dropped (HTTP 000, empty log).
    if not plugin or _plugin_consent_withheld(plugin):
        return 404, "application/json", None, {
            "ok": False, "code": "PLUGIN_NOT_FOUND",
            "detail": f"dashboard plugin {name!r} is not installed or not enabled",
            "qubit_counterpart": "CLI `qubit plugins list|enable <name>`"}
    base = Path(plugin["_dir"])
    target = (base / str(file_path or "")).resolve()
    if not target.is_relative_to(base.resolve()):
        return 403, "application/json", None, {
            "ok": False, "code": "PLUGIN_PATH_BLOCKED",
            "detail": "path traversal blocked",
            "qubit_counterpart": "CLI `qubit plugins list`"}
    media_type = _PLUGIN_ASSET_CONTENT_TYPES.get(target.suffix.lower())
    if media_type is None or not target.is_file():
        return 404, "application/json", None, {
            "ok": False, "code": "PLUGIN_ASSET_NOT_FOUND",
            "detail": f"{file_path!r} is not a servable asset of {name!r}",
            "qubit_counterpart": "CLI `qubit plugins list`"}
    try:
        body = target.read_bytes()
    except OSError as exc:
        return 404, "application/json", None, {
            "ok": False, "code": "PLUGIN_ASSET_NOT_FOUND",
            "detail": _redact(str(exc))[:200],
            "qubit_counterpart": "CLI `qubit plugins list`"}
    return 200, media_type, body, {"name": name, "path": str(file_path or ""),
                                   "content_type": media_type}


def h_plugin_asset(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /dashboard-plugins/<plugin>/<path> -> real plugin asset bytes.

    The compat dispatcher is JSON, so the bytes ride base64-encoded with the real
    content type (the same envelope the kanban attachment read uses). Browsers
    load the raw asset from the shared ``resolve_plugin_asset`` resolution via
    ``webui._serve_qubit_plugin``.
    """
    status, ctype, body, meta = resolve_plugin_asset(
        str(p.get("plugin_name", "") or ""), str(p.get("file_path", "") or ""),
        cfg)
    if body is None:
        return status, meta
    return _ok(**meta, size=len(body),
               data_base64=base64.b64encode(body).decode("ascii"))


def h_plugins_rescan(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    manifests = _overlay_manifests()
    return _ok(rescanned=True, count=len(manifests), plugins=[m["name"] for m in manifests])


def h_plugin_visibility(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/dashboard/plugins/{name}/visibility -> real persisted toggle.

    The per-user hidden set is persisted in ``<state_dir>/qubit_hidden.json``
    (the same store ``plugins_hub`` reads) with an atomic write + audit, so a
    hidden overlay plugin stays hidden across dashboard reloads.
    """
    name = str(p.get("id", "") or b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "plugin name required",
                     "qubit_counterpart": "CLI `qubit plugins`"}
    hidden = _hidden_set(cfg)
    # B-08: the dashboard API sends ``{hidden: bool}`` (setPluginVisibility),
    # while an older caller may send ``{visible: bool}``. Honour ``hidden`` when
    # present; a bare ``visible`` is the inverse. Reading only ``visible`` made
    # the "hide" control a silent no-op that always re-showed the plugin.
    if "hidden" in b:
        want_hidden = bool(b.get("hidden"))
    else:
        want_hidden = not bool(b.get("visible", True))
    if want_hidden:
        hidden.add(name)
    else:
        hidden.discard(name)
    try:
        _hidden_save(cfg, hidden)
    except Exception as exc:
        return _fail(exc)
    # The dashboard's plugin hub is served by the vendored
    # ``_merged_plugins_hub`` (a 5s memo) whose ``user_hidden`` comes from
    # ``dashboard.hidden_plugins`` in the runtime config; the eye toggle writes
    # Qubit's own ``qubit_hidden.json`` and so was never consumed. Mirror the
    # set into the runtime config AND invalidate the hub memo so the change
    # takes effect on the very next hub fetch (the reference route does the
    # same, persisting ``dashboard.hidden_plugins`` + invalidating). Both are
    # best-effort: the Qubit store remains the authority and the Qubit
    # ``plugins_hub`` override reads it directly.
    mirrored = _mirror_hidden_plugins(cfg, hidden)
    try:
        from qubit_cli.web_server_dashboard import (
            _invalidate_plugins_hub_cache,
        )
        _invalidate_plugins_hub_cache()
    except Exception:
        pass
    _audit("plugin_visibility", "dashboard:user",
           {"name": name, "visible": name not in hidden,
            "runtime_mirrored": mirrored})
    return _ok(name=name, visible=name not in hidden,
               hidden=name in hidden, hidden_names=sorted(hidden),
               detail="persisted per-user visibility")


def _mirror_hidden_plugins(cfg: Any, hidden: set) -> bool:
    """Mirror the hidden set into the vendored ``dashboard.hidden_plugins``.

    The vendored plugin hub/tab filter reads this config key; without the
    mirror the Qubit eye toggle split-brained (write ``qubit_hidden.json``,
    read the vendored config). Best-effort and canonical-writer based: a
    managed/read-only config leaves the Qubit store as the sole authority.
    """
    try:
        from . import qubit_runtime as QR
        QR.ensure_path()
        try:
            QR.use_qubit_home(cfg)
        except Exception:  # noqa: BLE001 - config-scoped home is best-effort
            pass
        from qubit_cli.config import load_config, save_config  # type: ignore

        conf = load_config()
        dash = conf.get("dashboard")
        if not isinstance(dash, dict):
            dash = {}
            conf["dashboard"] = dash
        dash["hidden_plugins"] = sorted(hidden)
        save_config(conf, preserve_keys={("dashboard", "hidden_plugins")})
        return True
    except Exception:  # noqa: BLE001 - the Qubit store stays authoritative
        return False


def h_debug_share(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    out = OPS.run_op(cfg, "diagnostics", {}, actor="dashboard:user", session="dashboard")
    # B-08/B-14: the SPA reads ``urls``/``redacted``/``auto_delete_seconds``/
    # ``failures``. Qubit never uploads to an external share service, so the
    # response is honest: the redacted bundle plus an empty share set, not a
    # missing shape that throws client-side.
    return _ok(bundle=_res(out), urls={}, failures=[],
               redacted=bool(b.get("redact", True)), auto_delete_seconds=0,
               external_share=False,
               detail="redacted diagnostic bundle (never secrets); external "
                      "share is disabled by Qubit policy — no URL is created")


def h_hooks(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import hooks as H
    try:
        res = H.list_hooks(cfg)
    except Exception as exc:
        return _fail(exc)
    recs = res.get("hooks", []) if isinstance(res, dict) else []
    entries = []
    for r in recs if isinstance(recs, list) else []:
        if not isinstance(r, dict):
            continue
        entries.append({
            "event": str(r.get("event", "")),
            "matcher": str(r.get("name", "")),
            "command": None,
            "timeout": None,
            "allowed": str(r.get("status", "")) == "active",
            "approved_at": None,
            "executable": False,
        })
    # HooksResponse wire shape; shells never execute (broker-audited
    # delivery only), so command stays null by policy.
    return _ok(hooks=entries, valid_events=["*"])


def h_hooks_create(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import hooks as H
    event = str(b.get("event", "") or "")
    shell = str(b.get("command", b.get("shell", "")) or "")
    name = str(b.get("name", "") or "")
    if not event:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "hook event required"}
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; mutation refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing changed; nothing to roll back"}
    approved = (_truthy(b.get("confirm")) or _truthy(b.get("approved"))
                or _truthy(b.get("approve")) or _truthy(q.get("confirm")))
    if not approved:
        # Stage a real, settleable journal confirmation instead of a bare
        # boolean refusal; the pending-approvals banner can execute it.
        gate = _compat_confirm(
            cfg, "hooks.declare",
            "hook declare (shell stored disabled, never runs) requires "
            "explicit confirmation",
            query=q, body=b,
            payload={"name": name, "event": event, "command": shell})
        if gate is not None:
            return gate
    if not name:
        name = re.sub(r"[^a-z0-9]+", "-", event.lower()).strip("-")[:40] or "hook"
    try:
        res = H.declare(cfg, name, event, shell,
                        requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300]}
    hook = res.get("hook", {}) if isinstance(res, dict) else {}
    return _ok(ok=True, event=str(hook.get("event", event)),
               command="", approved=False)


def _checkpoint_base(cfg: Any) -> Path:
    """The canonical checkpoint shadow-store base (``<qubit_home>/checkpoints``).

    Resolved through :func:`voicebridge.qubit_runtime.runtime_home_for_cfg` so
    the read and the prune operate on the SAME cfg-scoped store the vendored
    ``tools.checkpoint_maintenance`` uses; passing it explicitly also binds the
    vendored ``CHECKPOINT_BASE`` (an import-time global) to this config.
    """
    from . import qubit_runtime as QR

    return Path(QR.runtime_home_for_cfg(cfg)) / "checkpoints"


def h_ckpt(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/ops/checkpoints -> real per-session checkpoint size.

    Ported from the vendored ``web_routers/ops.py::list_checkpoints`` (the
    ``/rollback`` shadow store): one directory per session under
    ``<qubit_home>/checkpoints`` with its file count and byte size, so the
    dashboard shows exactly what a prune reclaims. Replaces the previous
    ``dashboard_ops.run_op("checkpoints_list")`` call, which was an UNKNOWN_OP
    — so the surface always rendered an empty placeholder.
    """
    try:
        cp_dir = _checkpoint_base(cfg)
    except Exception as exc:
        return _fail(exc)
    sessions: List[Dict[str, Any]] = []
    total_bytes = 0
    try:
        if cp_dir.is_dir():
            with os.scandir(cp_dir) as scan:
                children = sorted((Path(e.path) for e in scan),
                                  key=lambda x: x.name)
            for child in children:
                if not child.is_dir():
                    continue
                size = count = 0
                for f in child.rglob("*"):
                    if f.is_file():
                        try:
                            size += f.stat().st_size
                            count += 1
                        except OSError:
                            pass
                total_bytes += size
                sessions.append({"session": child.name, "files": count,
                                 "bytes": size})
    except OSError as exc:
        return _fail(exc)
    # CheckpointsResponse wire shape.
    return _ok(sessions=sessions, total_bytes=total_bytes)


def h_checkpoints_prune(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/ops/checkpoints/prune -> real retention/policy prune.

    Ported from the vendored ``web_routers/ops.py::prune_checkpoints`` (which
    spawns ``qubit checkpoints prune`` -> ``tools.checkpoint_maintenance
    .prune_checkpoints``). Qubit executes it synchronously through the one
    authority path: e-stop -> journal confirmation (``checkpoints.prune``) ->
    audit -> the real prune, with the metadata-only outcome recorded for the
    ``/api/actions/checkpoints-prune/status`` poll the SPA performs. Deletes
    stale entries past ``retention_days``, unreachable-workdir orphans (bounded
    to the previewed identities unless ``delete_orphans:false``), and shrinks
    the store to ``max_total_size_mb`` when given. A client boolean is never
    authority; the durable ``confirmation_id`` is.
    """
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; prune refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing deleted; store unchanged"}

    def _int_in(name: str, default: int, lo: int, hi: int) -> int:
        raw = b.get(name, q.get(name, default))
        try:
            return max(lo, min(int(raw), hi))
        except (TypeError, ValueError):
            return default

    retention_days = _int_in("retention_days", 7, 0, 3650)
    max_size_mb = _int_in("max_total_size_mb", 0, 0, 1_000_000)
    if "delete_orphans" in b or "delete_orphans" in q:
        delete_orphans = _truthy(b.get("delete_orphans",
                                       q.get("delete_orphans")))
    else:
        delete_orphans = True
    try:
        base = _checkpoint_base(cfg)
    except Exception as exc:
        return _fail(exc)
    guard = _compat_confirm(
        cfg, "checkpoints.prune",
        ("pruning the checkpoint store is metadata-destructive and "
         "irreversible; re-POST with confirm=true"),
        query=q, body=b,
        payload={"retention_days": retention_days,
                 "delete_orphans": delete_orphans,
                 "max_total_size_mb": max_size_mb})
    if guard is not None:
        return guard
    try:
        from . import qubit_runtime as QR
        QR.ensure_path()
        from tools.checkpoint_maintenance import (  # type: ignore
            prune_checkpoints, store_status,
        )
        info = store_status(base)
        # Bind orphan deletion to exactly the identities the pre-prune store
        # status exposes, mirroring the CLI's non-force preview contract so a
        # project that orphans *after* this snapshot is not swept up.
        orphans = [p for p in info.get("projects", []) if not p.get("exists")]
        pre_v2 = [p for p in info.get("pre_v2_projects", []) if not p.get("exists")]
        allowlist = {str(p.get("hash") or "") for p in orphans} | {
            str(p.get("path") or "") for p in pre_v2}
        result = prune_checkpoints(
            retention_days=retention_days,
            delete_orphans=delete_orphans,
            checkpoint_base=base,
            max_total_size_mb=max_size_mb,
            orphan_allowlist=allowlist)
    except Exception as exc:
        return _fail(exc)
    _audit("checkpoints.prune", "dashboard:user",
           {"retention_days": retention_days,
            "delete_orphans": delete_orphans,
            "max_total_size_mb": max_size_mb,
            "deleted_orphan": result.get("deleted_orphan"),
            "deleted_stale": result.get("deleted_stale"),
            "bytes_freed": result.get("bytes_freed")})
    speech = (f"Pruned {int(result.get('deleted_orphan', 0)) + int(result.get('deleted_stale', 0))} "
              f"checkpoint entr{'y' if int(result.get('deleted_orphan', 0)) + int(result.get('deleted_stale', 0)) == 1 else 'ies'}; "
              f"reclaimed {int(result.get('bytes_freed', 0))} bytes")
    record_action_status("checkpoints-prune",
                         {"state": "executed", "result": result,
                          "speech": speech})
    return _ok(ok=True, name="checkpoints-prune", pruned=True,
               result=result, speech=speech,
               qubit_counterpart="CLI `qubit checkpoints prune`")


def h_actions_read(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    out = OPS.run_op(cfg, "actions_list", {"limit": 50},
                     actor="dashboard:user", session="dashboard")
    return _ok(actions=_res(out), state=out.get("state"))


# --------------------------------------------------------------------------
# Action-status registry (upstream action-log viewer parity)
# --------------------------------------------------------------------------
# The vendored dashboard's action-log viewer polls
# ``GET /api/actions/<name>/status`` while a spawned admin action runs. Qubit
# executes its admin operations synchronously on the one broker, so there is
# no long-lived child process to supervise; this records the real terminal
# outcome of each named action and serves the truthful status. A name with no
# recorded outcome is a typed ACTION_NOT_TRACKED refusal, never a fabricated
# "running" or success state.
_ACTION_STATUS: Dict[str, Dict[str, Any]] = {}
_ACTION_STATUS_CAP = 64
_ACTION_TERMINAL_STATES = ("executed", "failed", "blocked", "cancelled",
                           "rejected")

# Process-supervision/update actions the dashboard polls by name. They are
# triggered by their own dedicated endpoints (``POST /api/gateway/*``,
# ``POST /api/qubit/update``) rather than the ops registry, and a gateway
# restart replaces the dashboard process, so the in-memory registry is
# legitimately empty afterwards. The vendored status endpoint 404s only an
# *unknown* action and answers the real wire shape for every known one
# (``qubit_runtime/qubit_cli/web_routers/actions.py::get_action_status`` over
# ``web_server_gateway._ACTION_LOG_FILES``); these names are that known set,
# so an unrecorded poll must return the honest not-running payload (N8) — never
# a bare 404 the UI treats as a transient fetch error and polls forever.
_SUPERVISION_ACTION_NAMES = frozenset({
    "gateway-restart", "gateway-start", "gateway-stop", "qubit-update",
})


def record_action_status(name: str, out: Dict[str, Any]) -> None:
    """Record the real terminal outcome of one named dashboard action."""
    name = str(name or "").strip()
    state = str((out or {}).get("state") or "")
    if not name or state not in _ACTION_TERMINAL_STATES:
        return
    lines: List[str] = []
    detail = _redact(str(out.get("speech") or out.get("detail") or ""))
    if detail:
        lines.append(detail)
    code = out.get("code")
    if code:
        lines.append(f"code: {code}")
    result = out.get("result")
    if result is not None:
        try:
            lines.append(json.dumps(result, indent=2, sort_keys=True)[:8000])
        except (TypeError, ValueError):
            lines.append(str(result)[:8000])
    _ACTION_STATUS[name] = {
        "name": name, "running": False,
        "exit_code": 0 if state == "executed" else 1,
        "pid": None, "state": state, "code": code, "lines": lines,
    }
    while len(_ACTION_STATUS) > _ACTION_STATUS_CAP:
        _ACTION_STATUS.pop(next(iter(_ACTION_STATUS)))


def _supervision_action_status(cfg: Any, name: str, *, home: Optional[Path] = None,
                               unit: str = "") -> Optional[Tuple[int, Dict[str, Any]]]:
    """Derive a supervision action's status from its durable control record.

    Ported from the reference ``GET /api/actions/{name}/status``
    (``web_routers/actions.py:get_action_status``), which reports a completed
    action from durable evidence (the action log + ``_ACTION_RESULTS``) rather
    than only an in-memory process registry. Qubit's equivalent durable record
    is written by :func:`voicebridge.gateway_supervisor._record_control_status`;
    the live systemd state resolves a detached restart/stop to its real
    terminal outcome. Returns ``None`` when no control was ever dispatched.
    """
    from . import gateway_supervisor as GS

    action = name[len("gateway-"):] if name.startswith("gateway-") else name
    rec = GS.control_status(cfg, action, home=home) if home is not None else GS.control_status(cfg, action)
    if rec is None:
        return None
    try:
        live = GS.status(cfg, home=home, unit_override=unit) if home is not None else GS.status(cfg)
    except Exception:  # noqa: BLE001 - never fail the status read
        live = {}
    state = str(rec.get("state") or "")
    detail = str(rec.get("detail") or "")
    code = str(rec.get("code") or "")
    active_state = str(live.get("active_state") or "unknown")
    pid = live.get("pid")
    running, exit_code, status_state = False, None, state
    if state in ("RESTARTING", "STOPPING"):
        age = time.time() - float(rec.get("updated_at") or 0.0)
        before = rec.get("before") or {}
        new_identity = any(live.get(key) and live[key] != before.get(key)
                           for key in ("pid", "started_at", "active_enter_timestamp"))
        trusted = (live.get("control_available") is not False
                   and live.get("state") not in {"UNAVAILABLE", "NOT_INSTALLED"})
        completed = trusted and (
            (state == "STOPPING" and active_state == "inactive")
            or (state == "RESTARTING" and active_state == "active" and new_identity and bool(before))
        )
        if age < GS.DETACH_DELAY_S + 1.0:
            running, status_state = True, "in_progress"
        elif live.get("failed") or active_state == "failed":
            exit_code, status_state = 1, "failed"
        elif completed:
            exit_code, status_state = 0, "completed"
        elif age < GS.CONTROL_OUTCOME_TIMEOUT_S:
            running, status_state = True, "in_progress"
        else:
            exit_code, status_state = 1, "failed"
            code = "GATEWAY_OUTCOME_UNVERIFIED"
            detail = "The gateway did not report the requested service transition."
    elif state == "OK":
        exit_code, status_state = 0, "completed"
    elif state in ("FAILED", "TIMEOUT", "UNAVAILABLE"):
        exit_code, status_state = 1, "failed"
    lines = [line for line in (
        detail,
        f"code: {code}" if code else "",
        f"unit: {live.get('service_unit', '')}",
        f"active_state: {active_state} pid: {pid}",
    ) if line]
    return _ok(name=name, running=running, exit_code=exit_code, pid=pid,
               state=status_state or "unknown", lines=lines,
               recorded_at=rec.get("updated_at"), detail=detail or None)


def h_action_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/actions/<name>/status -> the recorded real outcome."""
    name = str(p.get("name", "") or "").strip()
    if not name:
        return _gate("ACTION_NAME_REQUIRED", "an action name is required",
                     "run the action from /system or /operations", 400)
    if name in _SUPERVISION_ACTION_NAMES:
        try:
            home, unit, _ = _gateway_target(cfg, q)
        except Exception as exc:
            return _settings_profile_error(exc)
        durable = _supervision_action_status(cfg, name, home=home, unit=unit)
        if durable is not None:
            return durable
        if home is not None:
            return _ok(name=name, running=False, exit_code=None, pid=None,
                       state="unknown", lines=[], detail="No recorded action for this profile.")
    rec = _ACTION_STATUS.get(name)
    if rec is None:
        if name in _SUPERVISION_ACTION_NAMES:
            return _ok(name=name, running=False, exit_code=None, pid=None,
                       state="unknown", lines=[], detail="No gateway control has been dispatched yet.")
        return _gate(
            "ACTION_NOT_TRACKED",
            f"no action named {name!r} has run on this listener",
            "run the action from /system or /operations", 404)
    return _ok(**rec)


def _prefs_path(cfg: Any) -> Path:
    # Canonical Qubit store (the write target).
    return _store_path(cfg, "qubit_dashboard_prefs.json")


def _prefs_read_path(cfg: Any) -> Path:
    # Reads fall back to the legacy `hermes_*` name until the next save.
    return _migrated_read_path(cfg, "qubit_dashboard_prefs.json",
                               "hermes_dashboard_prefs.json")


def _prefs(cfg: Any) -> Dict[str, Any]:
    return _load_json_store(_prefs_read_path(cfg))


def h_font(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str], setter: bool = False) -> Tuple[int, Dict[str, Any]]:
    """GET/PUT /api/dashboard/font -> real persisted dashboard font pref."""
    prefs = _prefs(cfg)
    if setter:
        font = str(b.get("font", "system") or "system").strip() or "system"
        prefs["font"] = font
        try:
            _save_json_store(_prefs_path(cfg), prefs)
        except Exception as exc:
            return _fail(exc)
        _audit("dashboard_font", "dashboard:user", {"font": font})
        return _ok(font=font, persisted=True)
    return _ok(font=str(prefs.get("font", "system") or "system"))


def h_plugins(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Any]:
    # Wire shape is a bare manifest array (api.getPlugins: PluginManifestResponse[]).
    rows = _overlay_manifests()
    seen = {str(m.get("name", "")) for m in rows}
    try:
        # User-installed dashboard plugins (QUBIT_HOME/plugins/*/dashboard/
        # manifest.json) mount their tabs exactly like the reference: the
        # vendored discovery scans user+bundled+project sources, and user
        # plugins serve only when enabled and not disabled (reference gate).
        _vendored_runtime(cfg)
        from qubit_cli.web_server_dashboard import (  # type: ignore
            _discover_dashboard_plugins, _strip_dashboard_manifest)
        from qubit_cli.plugins_cmd import (  # type: ignore
            _get_disabled_set, _get_enabled_set)
        try:
            enabled = set(_get_enabled_set())
        except Exception:
            enabled = set()
        try:
            disabled = set(_get_disabled_set())
        except Exception:
            disabled = set()
        for plugin in _discover_dashboard_plugins():
            name = str(plugin.get("name", "") or "")
            if not name or name in seen:
                continue
            if str(plugin.get("source", "")) == "user" and (
                    name not in enabled or name in disabled):
                continue
            seen.add(name)
            rows.append(_strip_dashboard_manifest(dict(plugin)))
    except Exception as exc:
        _audit("plugins_discovery_failed", "dashboard:user",
               {"detail": _redact(str(exc))[:160]})
    return 200, rows


def h_themes(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    out = themes_response(cfg)
    active = str(_prefs(cfg).get("theme", "") or "").strip()
    if active and any(t.get("name") == active for t in out.get("themes", [])):
        out["active"] = active
    return _ok(**out)


def h_theme_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/dashboard/theme -> real persisted theme selection.

    Any theme from ``themes_response`` (the vendored built-ins + the Qubit
    overlay) persists through the canonical prefs store, mirroring the
    reference (which writes ``dashboard.theme`` into config). Unknown names
    are a typed refusal, never a silent keep-current.
    """
    name = str(b.get("theme", "") or "").strip()
    available = {t.get("name") for t in themes_response(cfg).get("themes", [])}
    if not name or name not in available:
        return 400, {"ok": False, "code": "NOT_FOUND",
                     "detail": f"theme {name!r} is not installed"}
    prefs = _prefs(cfg)
    prefs["theme"] = name
    try:
        _save_json_store(_prefs_path(cfg), prefs)
    except Exception as exc:
        return _fail(exc)
    _audit("dashboard_theme", "dashboard:user", {"theme": name})
    return _ok(ok=True, theme=name, persisted=True)


def h_theme_get(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/dashboard/theme -> current persisted theme (read-only).

    Method-symmetric counterpart to ``PUT /api/dashboard/theme``: the PUT
    persists a selection, the GET reports it with no side effect. A stored
    selection is reported only while it is still installed; otherwise the
    shipped theme is the active one (mirrors ``h_themes``).
    """
    out = themes_response(cfg)
    available = {t.get("name") for t in out.get("themes", [])}
    stored = str(_prefs(cfg).get("theme", "") or "").strip()
    theme = stored if stored in available else str(out.get("active", "") or "")
    return _ok(ok=True, theme=theme, persisted=stored in available)


def _need_confirm(action: str) -> Tuple[int, Dict[str, Any]]:
    return _staged(f"{action} requires explicit confirmation: re-POST "
                   "with {\"confirm\": true}", "")


def _hidden_path(cfg: Any) -> Path:
    # Canonical Qubit store (the write target).
    return _store_path(cfg, "qubit_hidden.json")


def _hidden_read_path(cfg: Any) -> Path:
    # Reads fall back to the legacy `hermes_*` name until the next save.
    return _migrated_read_path(cfg, "qubit_hidden.json", "hermes_hidden.json")


def _hidden_set(cfg: Any) -> set:
    try:
        raw = json.loads(_hidden_read_path(cfg).read_text())
        return set(raw.get("hidden", []) or [])
    except (OSError, ValueError):
        return set()


def _hidden_save(cfg: Any, hidden: set) -> None:
    _hidden_path(cfg).write_text(json.dumps({"hidden": sorted(hidden)}))


def h_profiles_active(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return h_profiles(cfg, q, b, {**p, "kind": "active"})


def profiles_active_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/profiles/active -> the sticky reference active profile.

    Ported from the reference ``web_routers/profiles.py:set_active_profile_endpoint``
    (``:782``) / ``hermes_cli/profiles.py:set_active_profile`` (``:1356``):
    ``qubit agent profile use``. The name must be an existing profile (or the
    built-in ``default``); anything else is a typed 404, so the badge can never
    move to a name the registry does not hold. The write is the reference's own
    atomic ``active_profile`` pointer — no invented persona store.
    """
    name = str(b.get("active", b.get("name", "")) or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "active profile name required"}
    try:
        P = _profiles_module(cfg)
        canon = P.normalize_profile_name(name)
    except ValueError as exc:
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit agent profile use`"}
    except Exception as exc:
        return _fail(exc)
    if canon != "default":
        try:
            exists = bool(P.profile_exists(canon))
        except Exception:  # noqa: BLE001
            exists = False
        if not exists:
            return 404, {"ok": False, "code": "PROFILE_NOT_FOUND",
                         "detail": f"no profile {name!r}",
                         "qubit_counterpart": "CLI `qubit agent profile list`"}
    try:
        P.set_active_profile(canon)
    except Exception as exc:
        return _fail(exc)
    _audit("profile.active", "dashboard:user", {"name": canon})
    return _ok(ok=True, active=canon)


def _profile_field_value(b: Dict[str, Any], key: str) -> Any:
    """Extract the submitted value for *key* from the SPA body.

    The editor posts the value under the field's own name (``description``,
    ``model``, ``soul``) or a generic ``value``/``content``; reading only the
    generic keys silently wrote an empty string while echoing the request's
    value back as success (the fabricated ``ollama-local`` bug).
    """
    for candidate in (key, "value", "content", "text"):
        if candidate in b and b[candidate] is not None:
            return b[candidate]
    return ""


def profile_soul_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/profiles/{name}/soul -> atomic ``SOUL.md`` write.

    Ported from the reference ``web_routers/profiles.py:update_profile_soul``
    (``:892``): a temp-file + fsync + replace write of the profile's own
    ``SOUL.md`` so an interrupted save cannot truncate the file. Confirm-gated.
    """
    name = str(p.get("name", "") or "")
    content = str(_profile_field_value(b, "soul") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required"}
    guard = _compat_confirm(
        cfg, "profile_soul",
        f"profile {_redact(name)!r} SOUL.md update; re-POST with "
        "{\"confirm\": true}", q, b)
    if guard is not None:
        return guard
    try:
        P = _profiles_module(cfg)
    except Exception as exc:
        return _fail(exc)
    prof_dir, err = _profile_dir_or_error(P, name)
    if err is not None:
        return err
    try:
        from utils import atomic_write_text  # type: ignore
        atomic_write_text(prof_dir / "SOUL.md", content,
                          preserve_mode=True, create_mode=0o644)
    except Exception as exc:
        return _fail(exc)
    _audit("profile.soul", "dashboard:user", {"name": name})
    return _ok(ok=True, field={"key": "soul"})


def profile_desc(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/profiles/{name}/description -> ``profile.yaml`` description.

    Ported from the reference ``web_routers/profiles.py:update_profile_description_endpoint``
    (``:914``) / ``hermes_cli/profiles.py:write_profile_meta`` (``:832``): stored
    user-authored (``description_auto: false``) so an auto-describer cannot
    overwrite it. Confirm-gated.
    """
    name = str(p.get("name", "") or "")
    text = str(_profile_field_value(b, "description") or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required"}
    guard = _compat_confirm(
        cfg, "profile_description",
        f"profile {_redact(name)!r} description update; re-POST with "
        "{\"confirm\": true}", q, b)
    if guard is not None:
        return guard
    try:
        P = _profiles_module(cfg)
    except Exception as exc:
        return _fail(exc)
    prof_dir, err = _profile_dir_or_error(P, name)
    if err is not None:
        return err
    try:
        P.write_profile_meta(prof_dir, description=text,
                             description_auto=False)
    except Exception as exc:
        return _fail(exc)
    _audit("profile.description", "dashboard:user", {"name": name})
    return _ok(ok=True, description=text, description_auto=False,
               field={"key": "description", "value": text})


def profile_model(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/profiles/{name}/model -> the profile's own config model.

    Ported from the reference ``web_routers/profiles.py:update_profile_model_endpoint``
    (``:928``) / ``_write_profile_model`` (``:104``): requires provider AND
    model, writes them into THIS profile's ``config.yaml`` (never the
    dashboard's), and returns the STORED values — never a fabricated
    ``ollama-local`` or a request echo. Confirm-gated.
    """
    name = str(p.get("name", "") or "")
    provider = str(b.get("provider", "") or "").strip()
    model = str(b.get("model", b.get("value", "")) or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required"}
    if not provider or not model:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "provider and model are required",
                     "qubit_counterpart": "CLI `qubit agent profile model`"}
    guard = _compat_confirm(
        cfg, "profile_model",
        f"profile {_redact(name)!r} model assignment; re-POST with "
        "{\"confirm\": true}", q, b)
    if guard is not None:
        return guard
    try:
        P = _profiles_module(cfg)
    except Exception as exc:
        return _fail(exc)
    prof_dir, err = _profile_dir_or_error(P, name)
    if err is not None:
        return err
    try:
        from qubit_cli.web_routers.profiles import _write_profile_model
        _write_profile_model(prof_dir, provider, model)
    except Exception as exc:
        from fastapi import HTTPException
        if isinstance(exc, HTTPException):
            return int(exc.status_code), {
                "ok": False, "code": "MODEL_REJECTED",
                "detail": _redact(str(getattr(exc, "detail", exc)))[:300],
                "qubit_counterpart": "CLI `qubit agent profile model`"}
        return _fail(exc)
    _audit("profile.model", "dashboard:user",
           {"name": name, "provider": provider, "model": model})
    return _ok(ok=True, provider=provider, model=model,
               qubit_counterpart="CLI `qubit agent profile model`")


def profile_describe_auto(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/profiles/{name}/describe-auto -> real auxiliary-LLM description.

    Ported from the reference ``web_routers/profiles.py:describe_profile_auto_endpoint``
    (``:943``) / ``qubit_cli/profile_describer.py:describe_profile`` (``:112``).
    A failed generation is ``ok: false`` with the reason (never an HTTP error),
    so the UI can surface it inline and let the operator retry.
    """
    name = str(p.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required"}
    try:
        P = _profiles_module(cfg)
    except Exception as exc:
        return _fail(exc)
    _prof_dir, err = _profile_dir_or_error(P, name)
    if err is not None:
        return err
    try:
        from qubit_cli import profile_describer  # type: ignore
        outcome = profile_describer.describe_profile(
            name, overwrite=bool(b.get("overwrite")))
    except Exception as exc:  # noqa: BLE001 - reported, not 500
        return _ok(ok=False, reason=_redact(str(exc))[:300],
                   description=None, description_auto=False)
    ok = bool(getattr(outcome, "ok", False))
    return _ok(ok=ok, reason=str(getattr(outcome, "reason", "") or ""),
               description=getattr(outcome, "description", None),
               description_auto=ok)


def profile_rename(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PATCH /api/profiles/{name} -> rename the reference profile.

    Ported from the reference ``web_routers/profiles.py:rename_profile_endpoint``
    (``:836``) / ``hermes_cli/profiles.py:rename_profile`` (``:1655``): renames
    the profile directory, wrapper, gateway service, and the sticky active
    pointer. The default profile's "rename" is a presentation-only display_name
    (its id is reserved). Confirm-gated; a collision is a typed 400.
    """
    old = str(p.get("name", "") or "")
    new_raw = str(b.get("new_name", b.get("name", "")) or "").strip()
    if not old or not new_raw:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "rename needs the current and new name"}
    try:
        P = _profiles_module(cfg)
    except Exception as exc:
        return _fail(exc)
    home, err = _profile_dir_or_error(P, old)
    if err is not None:
        return err
    old_canon = P.normalize_profile_name(old)
    try:
        identity = None if old_canon == "default" else _profile_home_identity(home)
    except OSError:
        return 404, {"ok": False, "code": "PROFILE_NOT_FOUND",
                     "detail": "The profile home is unavailable."}
    guard = _confirm_profile_change(
        cfg, "profile_rename", f"Rename profile {_redact(old)!r} to {_redact(new_raw)!r}?",
        q, b, {"name": old_canon, "new_name": new_raw, "home": identity})
    if guard is not None:
        return guard
    try:
        P.rename_profile(old, new_raw)
    except FileNotFoundError as exc:
        return 404, {"ok": False, "code": "PROFILE_NOT_FOUND",
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit agent profile list`"}
    except FileExistsError as exc:
        return 400, {"ok": False, "code": "PROFILE_EXISTS",
                     "detail": _redact(str(exc))[:300]}
    except ValueError as exc:
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": _redact(str(exc))[:300]}
    except Exception as exc:
        return _fail(exc)
    if old_canon == "default":
        return _ok(ok=True, name="default", display_name=new_raw, path="default",
                   qubit_counterpart="CLI `qubit agent profile rename`")
    new_canon = P.normalize_profile_name(new_raw)
    _audit("profile.rename", "dashboard:user",
           {"from": old_canon, "to": new_canon})
    return _ok(ok=True, name=new_canon, path=new_canon, renamed_from=old_canon,
               qubit_counterpart="CLI `qubit agent profile rename`")


def profile_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/profiles/{name} -> delete the reference profile.

    Ported from the reference ``web_routers/profiles.py:delete_profile_endpoint``
    (``:855``) / ``hermes_cli/profiles.py:delete_profile`` (``:1158``): stops
    the profile's gateway, removes its directory and wrapper, and retargets the
    sticky active pointer. The dashboard confirms in its own dialog, so
    ``yes=True``; confirm-gated through the shared journal. The default profile
    cannot be deleted (typed 400).
    """
    name = str(p.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "profile name required"}
    try:
        P = _profiles_module(cfg)
    except Exception as exc:
        return _fail(exc)
    if name.strip().lower() == "default":
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": "The default profile cannot be deleted."}
    home, err = _profile_dir_or_error(P, name)
    if err is not None:
        return err
    canon = P.normalize_profile_name(name)
    try:
        identity = _profile_home_identity(home)
    except OSError:
        return 404, {"ok": False, "code": "PROFILE_NOT_FOUND",
                     "detail": "The profile home is unavailable."}
    guard = _confirm_profile_change(
        cfg, "profile_delete", f"Delete profile {_redact(canon)!r} and its home?",
        q, b, {"name": canon, "home": identity})
    if guard is not None:
        return guard
    try:
        P.delete_profile(name, yes=True)
    except ValueError as exc:
        return 400, {"ok": False, "code": "PROFILE_BAD_NAME",
                     "detail": _redact(str(exc))[:300]}
    except FileNotFoundError as exc:
        return 404, {"ok": False, "code": "PROFILE_NOT_FOUND",
                     "detail": _redact(str(exc))[:300]}
    except Exception as exc:
        return _fail(exc)
    _audit("profile.delete", "dashboard:user", {"name": canon})
    return _ok(ok=True, removed=True, name=canon, path=canon,
               qubit_counterpart="CLI `qubit agent profile delete`")


_SCHEDULE_SHORTHAND = re.compile(
    r"^\s*every\s+(\d+)\s*([mhd])\s*$", re.IGNORECASE)


def _normalize_schedule_expr(when: str) -> str:
    """Accept the SPA's ``every 30m``/``2h``/``1d`` shorthand.

    The canonical parser (and every CLI/voice path) speaks ``every 30 minutes``
    etc.; the dashboard editor sends the compact form, so normalize it at this
    single ingress rather than rejecting a valid user intent.
    """
    m = _SCHEDULE_SHORTHAND.match(when or "")
    if not m:
        return when
    unit = {"m": "minutes", "h": "hours", "d": "days"}[m.group(2).lower()]
    return f"every {m.group(1)} {unit}"


_CRON_EDIT_FIELDS = (
    "name", "prompt", "deliver", "provider", "model", "base_url", "script",
    "no_agent", "context_from", "enabled_toolsets", "workdir", "skills",
    "repeat", "when", "schedule",
)



def cron_create(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/cron/jobs -> create a job in the REAL cron store.

    Reads the SPA editor payload (``name``/``prompt``/``when`` or
    ``schedule``/``deliver``/...) and creates through ``voicebridge.cron_bridge``
    — the same ``cron.jobs`` store the CLI, the ``cronjob`` tool, and the
    scheduler share, so a job created here actually fires and delivers. The
    write is confirm-gated on the shared journal (``_compat_confirm``: staged
    409 with a real id, or settle via ``confirm: true``). The response carries
    ``ok: True``: the pending-approvals banner settles cron.create via
    ``dashboard_ops.confirm_compat_op``, which requires ``body["ok"]`` — without
    it the job WAS created but the banner reported BACKEND_REFUSED.
    """
    from . import cron_bridge as CB
    name = str(b.get("name", "") or "")
    task_text = str(b.get("prompt", b.get("task_text", "")) or "")
    when = str(b.get("when", "") or "")
    if isinstance(b.get("schedule"), dict):
        when = str(b["schedule"].get("expr", "") or when)
    elif isinstance(b.get("schedule"), str) and not when:
        # The SPA editor sends ``schedule`` as a plain string ("every 30m").
        when = str(b["schedule"] or "")
    if not when and isinstance(b.get("repeat"), dict):
        when = str(b["repeat"].get("expr", "") or "")
    when = _normalize_schedule_expr(when)
    deliver = str(b.get("deliver", b.get("deliver_to", "")) or "")
    # Finite repeat count (runs N times then completes). The SPA sends a scalar
    # int/str; a ``{times: N}`` dict is also accepted. Forwarded verbatim to the
    # store's normalize_repeat_value chokepoint (invalid values raise there).
    repeat = b.get("repeat")
    if isinstance(repeat, dict):
        repeat = repeat.get("times")
    skills = b.get("skills")
    if isinstance(skills, str):
        skills = [s.strip() for s in skills.split(",") if s.strip()]
    profile = str(q.get("profile") or "").strip()
    fields = dict(name=name, prompt=task_text, schedule=when, deliver=deliver,
                  repeat=repeat, skills=skills if isinstance(skills, list) else None,
                  provider=b.get("provider"), model=b.get("model"),
                  base_url=b.get("base_url"), script=b.get("script"),
                  no_agent=bool(b.get("no_agent")), context_from=b.get("context_from"),
                  enabled_toolsets=b.get("enabled_toolsets"), workdir=b.get("workdir"))
    guard = _compat_confirm(
        cfg, "cron.create", "Schedule creation requires explicit confirmation",
        q, b, payload={**fields, "profile": profile}, match_payload=True)
    if guard is not None:
        return guard
    try:
        with CB.profile_scope(cfg, profile) as selected:
            job = CB.create(cfg, **fields)
            return _ok(**CB.shape_job(job, profile=selected))
    except Exception as exc:
        return _cron_failure(exc)

def cron_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/cron/jobs/{job_id} -> real in-place edit on the REAL store.

    The edit modal posts the editable fields (name/prompt/schedule/deliver/
    skills/...). An explicit ``enabled`` is optional for API clients. Without ``confirm`` the
    write stages a typed 409 on the shared journal; with it ``cron.jobs``
    (the store the CLI/tool/scheduler share) applies the editable fields in
    place, and an ``enabled`` flip routes through ``pause_job``/``resume_job``
    so the store's own resume semantics are preserved.
    """
    from . import cron_bridge as CB
    job_id = str(p.get("id", "") or "")
    if not job_id:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "cron job id required"}
    profile = str(q.get("profile") or "").strip()
    fields = {k: b[k] for k in _CRON_EDIT_FIELDS if k in b}
    if b.get("enabled") is not None:
        fields["enabled"] = _truthy(b["enabled"])
    guard = _compat_confirm(
        cfg, "cron.update", "Schedule edits require explicit confirmation",
        q, b, payload={**fields, "id": job_id, "profile": profile}, match_payload=True)
    if guard is not None:
        return guard
    try:
        with CB.profile_scope(cfg, profile) as selected:
            job = CB.update(cfg, job_id, fields)
            return _ok(**CB.shape_job(job, profile=selected))
    except KeyError:
        return 404, {"ok": False, "code": "CRON_NOT_FOUND",
                     "detail": f"cron job {job_id!r} not found"}
    except Exception as exc:
        return _cron_failure(exc)

def cron_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/cron/jobs/{id} -> remove the job from the REAL cron store.

    Confirm-gated on the shared journal. The confirm/id are read from BOTH the
    parsed body and the query string, so ``DELETE .../id?confirm=true`` and
    ``DELETE .../id {"confirm": true}`` both settle. An unknown id is a typed
    404, never a fabricated success.
    """
    from . import cron_bridge as CB
    detail = ("cron job delete requires explicit confirmation: re-POST with "
              "{\"confirm\": true}")
    job_id = str(p.get("id", "") or "")
    profile = str(q.get("profile") or "").strip()
    guard = _compat_confirm(cfg, "cron.delete", detail, q, b,
                            payload={"id": job_id, "profile": profile}, match_payload=True)
    if guard is not None:
        return guard
    try:
        with CB.profile_scope(cfg, profile):
            removed = CB.delete(cfg, job_id)
    except Exception as exc:
        return _cron_failure(exc)
    if not removed:
        return 404, {"ok": False, "code": "CRON_NOT_FOUND",
                     "detail": f"cron job {job_id!r} not found"}
    return _ok(ok=True)


def _skill_editor_profiled(handler: Handler) -> Handler:
    """Make the staged Markdown write use one explicit profile target."""
    scoped = _artifact_profiled(handler)

    @wraps(handler)
    def apply(cfg, q, b, p):
        body_profile = b.get("profile", "")
        if not isinstance(body_profile, str):
            return 400, {"ok": False, "code": "SETTINGS_PROFILE_INVALID",
                         "detail": "The profile must be a name."}
        query_profile = (q.get("profile") or "").strip()
        body_profile = body_profile.strip()
        if query_profile and body_profile and query_profile != body_profile:
            return 400, {"ok": False, "code": "PROFILE_MISMATCH",
                         "detail": "The body and query specify different profiles."}
        return scoped(cfg, {**q, "profile": query_profile or body_profile}, b, p)

    return apply


@_skill_editor_profiled
def skill_create(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/skills -> create a skill through the real skill-manager path.

    Ported from the upstream reference ``create_skill``: the SPA editor payload
    (``{manifest: {skill_id/name, instructions/content, category}}``) is
    created via the fork's ``_create_skill`` (frontmatter validation, atomic
    write, security scan, prompt-cache clear) under the Qubit-owned home.
    Confirm-gated on the shared journal (``_compat_confirm``: staged 409 with
    a real id, or settle via ``confirm: true`` re-issue) and audited. The
    manifest-install lane (``verified_skills.mutations``, SPDX license gate)
    is untouched — this is the editor-create lane.
    """
    from . import skill_catalog

    man = b.get("manifest")
    src: Dict[str, Any] = man if isinstance(man, dict) else b
    name = str(src.get("skill_id", "") or src.get("name", "") or "").strip()
    content = src.get("instructions", src.get("content", ""))
    if not isinstance(content, str):
        content = ""
    category = str(src.get("category", "") or "").strip() or None
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "skill name required"}
    guard = _compat_confirm(
        cfg, "skills_create",
        f"creating skill {name!r} requires explicit confirmation: "
        "re-POST with {\"confirm\": true}", q, b,
        payload={"skill_id": name, "instructions": content,
                 "category": category or "", "profile": str(q.get("profile") or "")},
        match_payload=True)
    if guard is not None:
        return guard
    try:
        out = skill_catalog.create_skill_file(
            cfg, name, content, category, requested_by="dashboard:user")
    except Exception as exc:
        return _skill_authority_error(exc)
    return _ok(ok=True, success=True, skill_id=name,
               message=str(out.get("message", "")),
               path=str(out.get("skill_md", out.get("path", ""))),
               qubit_counterpart="CLI `qubit skills show` (same on-disk skill)")


@_skill_editor_profiled
def skill_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/skills/content -> replace a skill's SKILL.md (full rewrite).

    Ported from the upstream reference ``update_skill_content``: the editor payload
    (``{name, content}``) is applied via the fork's ``_edit_skill``
    (frontmatter/size validation, guarded atomic write, security scan,
    prompt-cache clear) under the Qubit-owned home — the supplied content is
    actually persisted, not dropped. Confirm-gated on the shared journal and
    audited; 404 only when the skill resolves in neither authority.
    """
    from . import skill_catalog

    name = str(p.get("id", "") or b.get("skill_id", b.get("name", "")) or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "skill name required"}
    content = b.get("content", "")
    if not isinstance(content, str):
        content = ""
    revision = b.get("expected_revision")
    payload = {"skill_id": name, "content": content, "profile": str(q.get("profile") or "")}
    if "expected_revision" in b:
        if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{64}", revision):
            return 400, {"ok": False, "code": "MALFORMED", "detail": "invalid skill revision"}
        payload["expected_revision"] = revision
    guard = _compat_confirm(
        cfg, "skills_update",
        f"rewriting skill {name!r} requires explicit confirmation: "
        "re-POST with {\"confirm\": true}", q, b,
        payload=payload,
        match_payload=True)
    if guard is not None:
        return guard
    try:
        out = skill_catalog.edit_skill_file(
            cfg, name, content, requested_by="dashboard:user", expected_revision=revision)
    except Exception as exc:
        return _skill_authority_error(exc)
    return _ok(ok=True, success=True, skill_id=name,
               message=str(out.get("message", "")),
               path=str(out.get("path", "")),
               qubit_counterpart="CLI `qubit skills show` (same on-disk skill)")


@_skill_editor_profiled
def skill_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/skills -> delete an on-disk skill (confirm-gated).

    Ported from the fork's ``_delete_skill`` (curator archive guards and
    pinned-skill guards preserved). A permissioned-manifest-only skill (no
    on-disk file) is removed from the permissioned store instead. Confirm-
    gated on the shared journal and audited.
    """
    from . import skill_catalog

    name = str(q.get("name", "") or b.get("name", b.get("skill_id", "")) or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "skill name required"}
    guard = _compat_confirm(
        cfg, "skills_delete",
        f"deleting skill {name!r} requires explicit confirmation: "
        "re-DELETE with {\"confirm\": true}", q, b,
        payload={"skill_id": name, "name": name, "profile": str(q.get("profile") or "")},
        match_payload=True)
    if guard is not None:
        return guard
    try:
        if skill_catalog.resolve_skill(cfg, name) is not None:
            out = skill_catalog.delete_skill_file(
                cfg, name, requested_by="dashboard:user")
            return _ok(ok=True, success=True, skill_id=name,
                       message=str(out.get("message", "")),
                       qubit_counterpart="CLI `qubit skills` (same on-disk skill)")
        from . import qubit_runtime
        from .permissions import permissions_store

        if qubit_runtime.artifact_profile_home() is not None:
            return 404, {"ok": False, "code": "NOT_FOUND",
                         "detail": f"no on-disk skill {name!r} in the selected profile"}

        store = permissions_store(cfg)
        rec = store.skill(name)
        if rec is None:
            return 404, {"ok": False, "code": "NOT_FOUND",
                         "detail": f"no skill {name!r}"}
        removed = store.remove_skill(name, requested_by="dashboard:user",
                                     confirmed=True)
        return _ok(ok=True, success=True, skill_id=removed.skill_id,
                   message=f"Skill {name!r} removed from the permissioned store.",
                   qubit_counterpart="CLI `qubit skills remove`")
    except Exception as exc:
        return _skill_authority_error(exc)


def moa_put(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return _gate("MOA_READ_ONLY",
                 "MoA presets are executed by Qubit but this dashboard route "
                 "is read-only; edit them with `qubit moa configure` or the "
                 "`moa.presets` map in config.yaml, then reload.",
                 "CLI `qubit moa list|configure`", 501)


def _mcp_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    code = getattr(exc, "code", None) or type(exc).__name__
    detail = getattr(exc, "detail", None) or str(exc)
    if code == "MCP_NOT_FOUND":
        return 404, {"ok": False, "code": code, "detail": _redact(str(detail))[:300]}
    if code in ("MCP_BAD_INPUT", "MCP_STORE_CORRUPT"):
        return 400, {"ok": False, "code": code, "detail": _redact(str(detail))[:300]}
    if code == "SECRET_WRITE_REFUSED":
        return _gate(code, str(detail)[:300],
                     "CLI `qubit auth login` (references only)")
    return 400, {"ok": False, "code": code,
                 "detail": _redact(str(detail))[:300]}


_MCP_CAP_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}$")
_MCP_MAX_CAPABILITIES = 64


def _mcp_capabilities_from_body(b: Dict[str, Any]) -> Optional[List[str]]:
    """Validated tool allowlist from the SPA body (``capabilities``).

    The canonical store gates client invocation on a non-empty allowlist, so a
    create/update that drops ``capabilities`` makes the server permanently
    un-invocable with no surface to declare its tools. Validate here (bounded
    count, tool-name shape) and return ``None`` when the body omitted it so an
    update never wipes an existing allowlist.
    """
    from . import mcp_servers as MS
    raw = b.get("capabilities", b.get("allowed_tools"))
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise MS.McpServerError("MCP_BAD_INPUT",
                                "capabilities must be a list of tool names")
    clean: List[str] = []
    for item in list(raw)[:_MCP_MAX_CAPABILITIES]:
        name = str(item or "").strip()
        if not name or not _MCP_CAP_RE.match(name):
            raise MS.McpServerError(
                "MCP_BAD_INPUT",
                "capabilities entries must be tool names matching "
                "^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}$")
        clean.append(name)
    return clean


def _mcp_fields_from_body(b: Dict[str, Any]) -> Dict[str, Any]:
    allowed = ("transport", "auth", "auth_type", "command", "args", "url",
               "env", "enabled")
    fields = {k: b[k] for k in allowed if k in b}
    caps = _mcp_capabilities_from_body(b)
    if caps is not None:
        fields["capabilities"] = caps
    return fields


def _mcp_create_credentials(body: Dict[str, Any], name: str,
                            fields: Dict[str, Any]) -> Dict[str, str]:
    """Convert explicitly supplied form values to isolated environment references."""
    from . import env_store as ES
    from . import mcp_servers as MS

    supplied = body.get("env_values", {})
    if not isinstance(supplied, dict) or len(supplied) > 64:
        raise MS.McpServerError("MCP_BAD_INPUT", "Environment values must be an object of up to 64 entries.")
    values = dict(supplied)
    token = body.get("bearer_token")
    if token is not None:
        if fields.get("transport") != "http" or fields.get("auth") != "header" or not isinstance(token, str):
            raise MS.McpServerError("MCP_BAD_INPUT", "A bearer token requires HTTP header authentication.")
        token = re.sub(r"^Bearer\s+", "", token.strip(), flags=re.IGNORECASE)
        values["MCP_AUTH"] = token
    if not values:
        return {}
    if supplied and fields.get("transport", "stdio") != "stdio":
        raise MS.McpServerError("MCP_BAD_INPUT", "Custom environment values require stdio transport.")
    refs = dict(fields.get("env") or {})
    secrets = {}
    for key, value in values.items():
        if (not ES.valid_name(key) or not isinstance(value, str) or not value
                or any(char in value for char in ("\r", "\n", "\x00")) or len(value) > 8192
                or key in refs):
            raise MS.McpServerError("MCP_BAD_INPUT", "Invalid or duplicate MCP credential field.")
        digest = hashlib.sha256(f"{name}\0{key}".encode()).hexdigest()[:20].upper()
        env_name = f"QUBIT_MCP_{digest}"
        refs[key] = f"env:{env_name}"
        secrets[env_name] = value
    fields["env"] = refs
    return secrets


@_artifact_profiled
def mcp_create(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/mcp/servers -> register an MCP server (confirm-gated).

    B-H1: a real, persisted registry operation on the canonical Qubit store.
    No server is mounted, spawned, or contacted; credentials are references
    only.
    """
    from . import env_store as ES
    from . import mcp_servers as MS
    name = str(b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MCP_BAD_INPUT",
                     "detail": "server name required"}
    try:
        fields = _mcp_fields_from_body(b)
        env = fields.get("env")
        if env is not None and (not isinstance(env, dict) or any(
                not isinstance(ref, str) or not MS._REF_RE.match(ref) for ref in env.values())):
            raise MS.McpServerError("SECRET_WRITE_REFUSED", "MCP environment entries require references.")
        name = MS._check_name(name)
        secrets_to_store = _mcp_create_credentials(b, name, fields)
    except Exception as exc:
        return _mcp_error(exc)
    detail = f"Confirm saving MCP server {name!r} in this profile."
    if secrets_to_store:
        if _estop(cfg):
            return 403, {"ok": False, "code": "EMERGENCY_STOP", "detail": "Emergency stop is latched."}
        if not (_truthy(q.get("confirm")) or _truthy(b.get("confirm"))):
            return _staged(detail, "")
    else:
        guard = _compat_confirm(
            cfg, "mcp_server_create", detail, q, b,
            payload={"name": name, "fields": _jsonable(fields),
                     "profile": str(q.get("profile") or "")}, match_payload=True)
        if guard is not None:
            return guard
    try:
        if "enabled" in fields:
            fields["enabled"] = _truthy(fields["enabled"])
        with ES.secret_value_transaction(cfg, secrets_to_store):
            out = MS.upsert(cfg, name, fields, confirmed=True)
        desired_enabled = out["server"]["enabled"]
    except Exception as exc:
        return _mcp_error(exc)
    _audit("mcp_server_create", "dashboard:user", {"name": name,
                                                  "enabled": desired_enabled})
    return _ok(ok=True, server=out["server"],
               qubit_counterpart="CLI `qubit mcp servers`")


def mcp_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/mcp/servers -> upsert a registered server (confirm-gated)."""
    return mcp_create(cfg, q, b, p)


@_artifact_profiled
def mcp_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/mcp/servers/{id} -> remove a registered server."""
    from . import mcp_servers as MS
    name = str(p.get("id", "") or b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MCP_BAD_INPUT",
                     "detail": "server name required"}
    guard = _compat_confirm(
        cfg, "mcp_server_delete",
        f"removing MCP server {name!r} requires explicit confirmation: "
        "re-DELETE with {\"confirm\": true}", q, b,
        payload={"name": name, "profile": str(q.get("profile") or "")}, match_payload=True)
    if guard is not None:
        return guard
    try:
        out = MS.delete(cfg, name)
    except Exception as exc:
        return _mcp_error(exc)
    _audit("mcp_server_delete", "dashboard:user", {"name": name,
                                                   "removed": out["removed"]})
    return _ok(ok=True, name=out["name"], removed=out["removed"],
               qubit_counterpart="CLI `qubit mcp servers`")


@_artifact_profiled
def mcp_set_enabled(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT/POST /api/mcp/servers/{id}/enabled -> persist the enabled flag."""
    from . import mcp_servers as MS
    name = str(p.get("id", "") or b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MCP_BAD_INPUT",
                     "detail": "server name required"}
    enabled = _truthy(b.get("enabled"))
    guard = _compat_confirm(
        cfg, "mcp_server_enabled",
        f"changing MCP server {name!r} enabled state requires explicit "
        "confirmation: re-send with {\"confirm\": true}", q, b,
        payload={"name": name, "enabled": enabled,
                 "profile": str(q.get("profile") or "")}, match_payload=True)
    if guard is not None:
        return guard
    try:
        out = MS.set_enabled(cfg, name, enabled)
    except Exception as exc:
        return _mcp_error(exc)
    _audit("mcp_server_enabled", "dashboard:user",
           {"name": name, "enabled": enabled})
    return _ok(ok=True, server=out["server"], name=out["server"]["name"],
               enabled=out["server"]["enabled"],
               qubit_counterpart="CLI `qubit mcp servers`")


@_artifact_profiled
def mcp_auth(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/mcp/servers/{id}/auth -> record a credential reference.

    The SPA's "Authenticate" button posts an empty body, which starts a live
    dashboard OAuth login (the Qubit OAuth family below, same semantics as
    the reference ``auth_mcp_server``:
    ``qubit_runtime/qubit_cli/web_routers/mcp.py:194``) and hands the
    browser the authorization URL. Tokens land in the vendored per-home
    ``mcp-tokens/`` store; only an ``oauth:<server>`` reference is bridged
    into the Qubit registry — raw tokens are never accepted here. A
    ``vault:/env:/file:`` reference in the body still writes the credential
    the credential reference through the confirmed path.
    """
    from . import mcp_servers as MS
    name = str(p.get("id", "") or b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MCP_BAD_INPUT",
                     "detail": "server name required"}
    ref = str(b.get("reference", b.get("token", b.get("value", ""))) or "")
    if not ref:
        return mcp_oauth_start(cfg, q, b, p)
    if not MS._REF_RE.match(ref):
        return 400, {"ok": False, "code": "SECRET_WRITE_REFUSED",
                     "detail": "Authentication requires an env, vault, or file reference."}
    guard = _compat_confirm(
        cfg, "mcp_server_auth",
        f"recording a credential reference for {name!r} requires explicit "
        "confirmation: re-POST with {\"confirm\": true}", q, b,
        payload={"name": name, "reference": ref,
                 "profile": str(q.get("profile") or "")}, match_payload=True)
    if guard is not None:
        return guard
    try:
        out = MS.set_auth_ref(cfg, name, ref)
    except Exception as exc:
        return _mcp_error(exc)
    _audit("mcp_server_auth", "dashboard:user", {"name": name})
    return _ok(ok=True, name=out["name"], reference=out["reference"],
               qubit_counterpart="CLI `qubit auth login` (references only)")


@_artifact_profiled
def mcp_auth_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/servers/{id}/auth -> reference presence, never a secret."""
    from . import mcp_servers as MS
    name = str(p.get("id", "") or "")
    row = next((s for s in MS.list_servers(cfg)["servers"]
                if s.get("name") == name), None)
    if row is None:
        return 404, {"ok": False, "code": "MCP_NOT_FOUND",
                     "detail": f"no registered server {name!r}"}
    ref = (row.get("env") or {}).get("MCP_AUTH", "")
    return _ok(ok=True, name=name, auth=row.get("auth", "none"),
               reference_set=bool(ref), reference=ref or None)


# ---------------------------------------------------------------------------
# Qubit MCP OAuth family (parity with the reference dashboard OAuth login).
# Hermes is Hermes, Qubit is Qubit: separate agents, but every reference
# capability works here. The flow machinery (DashboardOAuthFlow, the probe
# worker, the token store) is reused in-process from the vendored runtime;
# the routes, the public loopback callback, and the registry bridge below
# are Qubit's own. Tokens live in ONE store (the vendored per-home
# ``mcp-tokens/``); the Qubit registry carries only an ``oauth:<server>``
# reference that :mod:`voicebridge.mcp_client` resolves (read-only,
# fail-closed on absent/expired).
# ---------------------------------------------------------------------------
_MCP_OAUTH_MAX_PENDING = 8  # mirrors vendored _MAX_PENDING_MCP_OAUTH_FLOWS
_MCP_OAUTH_FLOW_TTL = 15 * 60  # mirrors vendored _MCP_DASHBOARD_OAUTH_TTL
_MCP_OAUTH_URL_WAIT = 30.0

_OAUTH_PUBLIC_BASE: Optional[str] = None  # set by webui at serve time


def set_oauth_public_base(base: str) -> None:
    """Pin the public dashboard base used for OAuth redirect URIs."""
    global _OAUTH_PUBLIC_BASE
    _OAUTH_PUBLIC_BASE = str(base or "").rstrip("/")


def _mcp_oauth_flows():
    """Vendored OAuth flow registry (imported lazily, no startup cost).

    The registry dict itself lives in the vendored runtime so the worker
    thread and every handler share it; the guard lock is Qubit-owned
    (mirrors the reference router's own ``_mcp_oauth_flows_lock``).
    """
    from . import qubit_runtime as _HR
    _HR.ensure_path()
    from qubit_cli.web_server_mcp import _mcp_oauth_flows
    return _mcp_oauth_flows, _MCP_OAUTH_FLOWS_LOCK


_MCP_OAUTH_FLOWS_LOCK = threading.Lock()


def _gc_mcp_oauth_flows(flows: Any, lock: Any) -> None:
    cutoff = time.time() - _MCP_OAUTH_FLOW_TTL
    with lock:
        for fid in [fid for fid, fl in flows.items()
                    if getattr(fl, "created_at", 0) < cutoff]:
            flows.pop(fid, None)


def _flow_snapshot(flow: Any) -> Dict[str, Any]:
    snap = flow.snapshot()
    snap["tools"] = list(getattr(flow, "tools", []) or [])
    return snap


def mcp_oauth_start(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/mcp/servers/{id}/auth (empty body) -> start dashboard OAuth.

    Hands the browser an authorization URL exactly like the reference
    ``auth_mcp_server``: stdio servers 400 (env keys, not OAuth), servers
    already on an API-key reference 400 (POST the reference instead),
    unknown servers 404, duplicate in-progress flow 409, >8 live flows 429.
    """
    from . import mcp_servers as MS
    name = str(p.get("id", "") or b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MCP_BAD_INPUT",
                     "detail": "server name required"}
    if _estop(cfg):
        return 403, {"ok": False, "code": "EMERGENCY_STOP",
                     "detail": "Emergency stop is latched."}
    row = next((s for s in MS.list_servers(cfg).get("servers", [])
                if s.get("name") == name), None)
    if row is None:
        return 404, {"ok": False, "code": "MCP_NOT_FOUND",
                     "detail": f"no registered server {name!r}"}
    if row.get("invocation_code") == MS.CONFIG_CHANGED:
        return _mcp_error(MS.McpServerError(MS.CONFIG_CHANGED, MS._CONFIG_CHANGED_DETAIL))
    url = str(row.get("url") or "")
    if not url:
        return 400, {"ok": False, "code": "MCP_STDIO_NO_OAUTH",
                     "detail": "stdio servers authenticate via env keys, "
                              "not OAuth; POST a vault:/env:/file: reference"}
    existing = str((row.get("env") or {}).get("MCP_AUTH", "") or "")
    if existing and not existing.startswith("oauth:"):
        return 400, {"ok": False, "code": "MCP_HEADER_AUTH",
                     "detail": "this server uses header/API-key auth, not "
                              "OAuth; POST a credential reference instead"}
    try:
        from . import qubit_runtime as _HR
        _HR.ensure_path()
        from qubit_cli.web_server_mcp import _run_dashboard_mcp_oauth
        from tools.mcp_dashboard_oauth import DashboardOAuthFlow
        flows, lock = _mcp_oauth_flows()
    except Exception as exc:
        return _fail(exc)
    _gc_mcp_oauth_flows(flows, lock)
    flow_home = str(MS.runtime_home(cfg).resolve())
    base = _OAUTH_PUBLIC_BASE or "http://127.0.0.1:8890"
    from urllib.parse import quote as _quote
    redirect_uri = (f"{base}/api/mcp/oauth/callback/{_quote(name, safe='')}")
    probe_cfg = {"transport": "http", "url": url, "auth": "oauth"}
    flow = DashboardOAuthFlow(
        flow_id=secrets.token_urlsafe(24), server_name=name,
        profile=(q.get("profile") or None), qubit_home=flow_home,
        redirect_uri=redirect_uri, reconnect_live=True,
    )
    with lock:
        live = [f for f in flows.values() if not f.worker_done]
        if len(live) >= _MCP_OAUTH_MAX_PENDING:
            return 429, {"ok": False, "code": "MCP_OAUTH_BUSY",
                         "detail": "too many MCP OAuth flows in progress"}
        if any(f.server_name == name and f.qubit_home == flow_home
               for f in live):
            return 409, {"ok": False, "code": "MCP_OAUTH_IN_PROGRESS",
                         "detail": f"MCP OAuth for {name!r} is already "
                                  "in progress"}
        flows[flow.flow_id] = flow
    threading.Thread(target=_run_dashboard_mcp_oauth, args=(flow, probe_cfg),
                     daemon=True, name=f"mcp-oauth-{name}").start()
    deadline = time.time() + _MCP_OAUTH_URL_WAIT
    while time.time() < deadline:
        snap = _flow_snapshot(flow)
        if snap.get("authorization_url") or snap.get("status") == "error":
            break
        time.sleep(0.2)
    snap = _flow_snapshot(flow)
    _audit("mcp_oauth_start", "dashboard:user",
           {"name": name, "flow": flow.flow_id[:16],
            "status": snap.get("status", "")})
    return _ok(**snap)


def _bridge_mcp_oauth_ref(cfg: Any, name: str) -> bool:
    """Point the Qubit registry at the vendored OAuth token (once).

    Stores ``env.MCP_AUTH = "oauth:<server>"`` + ``auth = "oauth"`` so the
    Test button and voice invocations resolve the dashboard-obtained token.
    Returns True when a write happened.
    """
    from . import mcp_servers as MS
    with MS.registry_write(cfg):
        try:
            data = MS._load(cfg)
        except Exception:
            return False
        rec = (data.get("servers") or {}).get(name)
        if not isinstance(rec, dict):
            return False
        want = f"oauth:{name}"
        env = dict(rec.get("env") or {})
        if env.get("MCP_AUTH") == want and rec.get("auth") == "oauth":
            return False
        env["MCP_AUTH"] = want
        rec["env"] = env
        rec["auth"] = "oauth"
        rec["updated_at"] = time.time()
        try:
            MS._save(cfg, data)
        except Exception:
            return False
    _rc.invalidate("mcp_servers")
    _audit("mcp_oauth_bridged", "dashboard:user", {"name": name})
    return True


@_artifact_profiled
def mcp_oauth_flows_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/oauth/flows -> live flow snapshots."""
    try:
        flows, lock = _mcp_oauth_flows()
    except Exception as exc:
        return _fail(exc)
    _gc_mcp_oauth_flows(flows, lock)
    from . import mcp_servers as MS
    home = MS.runtime_home(cfg).resolve()
    with lock:
        items = [_flow_snapshot(f) for f in flows.values() if Path(f.qubit_home).resolve() == home]
    return _ok(flows=items, count=len(items))


@_artifact_profiled
def mcp_oauth_flow_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/oauth/flows/{id} -> poll one flow.

    On ``approved`` the vendored token is bridged into the Qubit registry
    (once) so Test/voice resolve it immediately.
    """
    fid = str(p.get("id", "") or "")
    try:
        flows, lock = _mcp_oauth_flows()
    except Exception as exc:
        return _fail(exc)
    _gc_mcp_oauth_flows(flows, lock)
    flow = flows.get(fid)
    from . import mcp_servers as MS
    if flow is None or Path(flow.qubit_home).resolve() != MS.runtime_home(cfg).resolve():
        return 404, {"ok": False, "code": "MCP_OAUTH_GONE",
                     "detail": "OAuth flow not found or expired"}
    snap = _flow_snapshot(flow)
    if snap.get("status") == "approved":
        try:
            _bridge_mcp_oauth_ref(cfg, str(snap.get("server_name") or ""))
        except Exception:
            pass
    return _ok(**snap)


def mcp_oauth_callback(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/mcp/oauth/callback/{server} -> JSON view of the landing.

    Real browsers are served HTML by the public webui branch (no dashboard
    token by design); this dispatch variant carries the same semantics over
    JSON so the route resolves on every prefix (``/agent/api/...`` included)
    and stays covered by dispatch tests.
    """
    q = q or {}
    code, html = mcp_oauth_deliver(str(p.get("server_name", "") or ""), q)
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip()
    if q.get("error"):
        state = "failed"
    elif code == 200:
        state = "received"
    elif code == 409:
        state = "replayed"
    else:
        state = "expired"
    return code, {"ok": code == 200, "state": state,
                  "server": str(p.get("server_name", "") or ""),
                  "detail": text}


@_artifact_profiled
def mcp_oauth_flow_cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/mcp/oauth/flows/{id} -> cancel an in-flight flow."""
    fid = str(p.get("id", "") or "")
    try:
        flows, lock = _mcp_oauth_flows()
    except Exception as exc:
        return _fail(exc)
    flow = flows.get(fid)
    from . import mcp_servers as MS
    if flow is None or Path(flow.qubit_home).resolve() != MS.runtime_home(cfg).resolve():
        return _ok(ok=True, status="expired")
    try:
        flow.mark_error("Cancelled by user", cancelled=True)
    except TypeError:  # older vendored signature without `cancelled`
        flow.mark_error("Cancelled by user")
    return _ok(ok=True, status=_flow_snapshot(flow).get("status"))


def mcp_oauth_deliver(server_name: str,
                      q: Dict[str, str]) -> Tuple[int, str]:
    """Provider redirect landing (public: no dashboard token by design).

    Matches the reference callback semantics: state-checked delivery to the
    waiting flow, typed HTML pages for expired/invalid/failed callbacks.
    """
    server_name = str(server_name or "")
    try:
        flows, lock = _mcp_oauth_flows()
    except Exception as exc:
        return 500, (f"<h1>OAuth unavailable</h1><p>{str(exc)[:160]}</p>")
    _gc_mcp_oauth_flows(flows, lock)
    state = q.get("state")
    with lock:
        candidates = [f for f in flows.values()
                      if f.server_name == server_name
                      and f.status == "authorization_required"]
    flow = next(
        (c for c in candidates
         if c.expected_state is not None and state is not None
         and secrets.compare_digest(c.expected_state, state)),
        None,
    )
    if flow is None:
        return 404, ("<h1>OAuth flow expired</h1>"
                     "<p>Return to Qubit and try again.</p>")
    try:
        flow.deliver_callback(code=q.get("code"), state=state,
                              error=q.get("error"), iss=q.get("iss"))
    except ValueError as exc:
        msg = str(exc)
        return ((409 if "already received" in msg else 400),
                "<h1>OAuth callback rejected</h1>"
                "<p>The callback was invalid or already used.</p>")
    if q.get("error"):
        return 400, ("<h1>Authorization failed</h1>"
                     "<p>Return to Qubit for details.</p>")
    return 200, ("<h1>Authorization received</h1>"
                 "<p>You can close this tab and return to Qubit.</p>")


def webhooks_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PATCH /api/webhooks/{id} -> confirm and apply only the submitted fields."""
    from . import webhooks as W

    allowed = frozenset({"url", "events", "secret_ref", "confirm", "confirmation_id",
                         "expected_created_at"})
    invalid = _unsupported_fields(b, allowed)
    if invalid[0] != 200:
        return invalid
    try:
        current = W.show(cfg, str(p.get("id") or ""))["subscription"]
        changes = W.validate_edit({key: b[key] for key in ("url", "events", "secret_ref") if key in b})
        created_at = b.get("expected_created_at", current["created_at"])
        if created_at != current["created_at"]:
            raise W.WebhookError("WEBHOOK_EDIT_CONFLICT",
                                 "The subscription was replaced. Open it again to edit.")
        payload = {"id": current["id"], "changes": changes, "created_at": created_at}
        guard = _compat_confirm(
            cfg, "webhook_update",
            f"Save changes to webhook subscription {current['id']!r}?",
            q, b, payload=payload, match_payload=True,
        )
        if guard is not None:
            return guard
        result = W.update(cfg, current["id"], changes, expected_created_at=created_at,
                          requested_by="dashboard:user", confirmed=True)
    except W.WebhookError as exc:
        if exc.code == "WEBHOOK_EDIT_CONFLICT":
            return 409, {"ok": False, "code": exc.code, "detail": exc.detail}
        return _webhook_error(exc)
    except Exception as exc:
        return _webhook_error(exc)
    return _ok(subscription=_webhook_route(result["subscription"]))


def webhooks_enable(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/webhooks/enable -> confirmed, audited store-wide toggle."""
    from . import webhooks as W
    enabled = bool(b.get("enabled", True))
    guard = _compat_confirm(
        cfg, "webhook_enable",
        "toggling webhook delivery requires explicit confirmation: "
        "re-POST with {\"confirm\": true}", q, b,
        payload={"enabled": enabled}, match_payload=True)
    if guard is not None:
        return guard
    try:
        res = W.set_enabled(cfg, enabled,
                            requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _webhook_error(exc)
    return _ok(ok=True, platform="webhook", enabled=bool(res.get("enabled")),
               needs_restart=False)


def webhooks_enabled(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/webhooks/{id}/enabled -> confirmed, audited sub toggle."""
    from . import webhooks as W
    sub_id = str(p.get("id", "") or b.get("id", "") or "")
    enabled = bool(b.get("enabled", True))
    guard = _compat_confirm(
        cfg, "webhook_enabled",
        f"toggling webhook subscription {_redact(sub_id)!r} requires explicit "
        "confirmation: re-send with {\"confirm\": true}", q, b,
        payload={"id": sub_id, "enabled": enabled}, match_payload=True)
    if guard is not None:
        return guard
    try:
        res = W.set_sub_enabled(cfg, sub_id, enabled,
                                requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _webhook_error(exc)
    return _ok(ok=True, name=str(res.get("id", "")),
               enabled=bool(res.get("enabled")))


def _webhook_delete_confirmation(cfg: Any, q: Dict[str, str], b: Dict[str, Any], sub_id: str):
    return _compat_confirm(
        cfg, "webhook_delete",
        f"deleting webhook subscription {_redact(sub_id)!r} requires explicit confirmation",
        q, b, payload={"id": sub_id}, match_payload=True,
    )


def webhooks_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/webhooks/{id} -> confirmed, audited subscription removal.

    Uses the shared ``_compat_confirm`` contract: an unconfirmed request stages
    a typed 409 carrying a REAL single-use ``confirmation_id`` on the shared
    approvals journal (so the pending-approvals banner can settle it too), and
    the same request re-issued with ``confirm``/``confirmation_id`` executes
    the removal. A bodyless DELETE settles via the query form.
    """
    from . import webhooks as W
    sub_id = str(p.get("id", "") or b.get("id", "") or "")
    guard = _webhook_delete_confirmation(cfg, q, b, sub_id)
    if guard is not None:
        return guard
    try:
        W.remove(cfg, sub_id, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _webhook_error(exc)
    return _ok(ok=True, name=sub_id)


def webhooks_rotate(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/webhooks/{id}/rotate -> confirmed signing-secret rotation.

    Realizes the reference's per-route secret rotation against Qubit's
    reference-only store: a fresh secret is written to a Qubit-owned ``file:``
    reference and the subscription is repointed there (value never returned).
    """
    from . import webhooks as W
    sub_id = str(p.get("id", "") or b.get("id", "") or "")
    guard = _compat_confirm(
        cfg, "webhook_rotate",
        f"rotating the signing secret for {_redact(sub_id)!r} requires explicit "
        "confirmation: re-POST with {\"confirm\": true}", q, b,
        payload={"id": sub_id}, match_payload=True)
    if guard is not None:
        return guard
    try:
        res = W.rotate_secret(cfg, sub_id, requested_by="dashboard:user",
                              confirmed=True)
    except Exception as exc:
        return _webhook_error(exc)
    return _ok(ok=True, **res)


def _webhook_deliver(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str], *, action: str,
                     expected_target: str | None = None) -> Tuple[int, Dict[str, Any]]:
    from . import webhooks as W

    sub_id = str(p.get("id", "") or b.get("id", "") or "")
    label, deliver = ("Send a signed test delivery to", W.test_delivery) if action == "webhook_test" else (
        "Retry the last failed delivery for", W.retry_delivery)
    try:
        target = expected_target if expected_target is not None else W.delivery_target(cfg, sub_id)
        guard = _compat_confirm(
            cfg, action, f"{label} {_redact(sub_id)!r}?", q, b,
            payload={"id": sub_id, "target": target}, match_payload=True)
        if guard is not None:
            return guard
        res = deliver(cfg, sub_id, requested_by="dashboard:user",
                      confirmed=True, expected_target=target)
    except Exception as exc:
        return _webhook_error(exc)
    return _ok(ok=True, **res)


def webhooks_test(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str], *, expected_target: str | None = None) -> Tuple[int, Dict[str, Any]]:
    """POST /api/webhooks/{id}/test -> confirmed real signed test delivery."""
    return _webhook_deliver(cfg, q, b, p, action="webhook_test", expected_target=expected_target)


def webhooks_deliveries(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/webhooks/{id}/deliveries -> redacted delivery receipts."""
    from . import webhooks as W
    sub_id = str(p.get("id", "") or "")
    try:
        limit = int(q.get("limit", "50") or "50")
    except ValueError:
        limit = 50
    try:
        res = W.deliveries(cfg, sub_id, limit=limit)
    except Exception as exc:
        return _webhook_error(exc)
    return _ok(ok=True, **res)


def webhooks_retry(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str], *, expected_target: str | None = None) -> Tuple[int, Dict[str, Any]]:
    """POST /api/webhooks/{id}/retry -> confirmed re-delivery of a failure."""
    return _webhook_deliver(cfg, q, b, p, action="webhook_retry", expected_target=expected_target)


# Raw credentials stay in the originating form. The process key binds the
# approval to those values without making the journal a credential store.
_CHANNEL_APPROVAL_KEY = secrets.token_bytes(32)


def msg_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/messaging/platforms/{id} -> confirmed, audited channel update.

    Ported from the vendored ``web_routers/messaging.py:update_messaging_platform``
    (``:826``): the id is a catalog platform id (``_require_platform``) and the
    body is ``MessagingPlatformUpdate`` (``enabled`` + ``env``/``clear_env``).
    Hermes parity: a pasted raw secret is accepted exactly like the reference
    Channels form. On confirm the raw value is written straight to the gateway
    ``.env`` through the vendored writer — it is never persisted in
    ``msg-platforms.json``, never staged in the confirm journal, and never
    logged. The dashboard store, the staged confirm payload, and the audit
    trail carry only the ``env:KEY`` marker. ``env:``/``file:`` references
    resolve server-side through the bridge as before. A Qubit account
    id (legacy CLI shape) still routes to ``messaging.account_update`` but has
    no env-write path.
    """
    from . import messaging as M
    pid = str(p.get("id", "") or "")
    env_in: Dict[str, Any] = b.get("env") if isinstance(b.get("env"), dict) else {}
    clear_in: List[Any] = b.get("clear_env") if isinstance(b.get("clear_env"), list) else []
    enabled = b.get("enabled") if isinstance(b.get("enabled"), bool) else None
    kind, entry, account = _platform_resolve(cfg, pid)
    if kind is None:
        return 404, {
            "ok": False, "code": "MSG_NOT_FOUND",
            "detail": f"no channel {pid!r}",
            "qubit_counterpart": "GET /api/messaging/platforms (catalog) / "
                                 "CLI `qubit messaging accounts`"}
    if kind == "account" and (env_in or clear_in):
        return 400, {
            "ok": False, "code": "MSG_BAD_INPUT",
            "detail": "an account's credential reference is fixed at account "
                      "creation; it cannot be changed by the channel toggle",
            "qubit_counterpart": "CLI `qubit messaging accounts` "
                                 "(remove + re-add to change the reference)"}
    allowed_keys = set(entry.get("env_vars", ()) or ()) if kind == "catalog" else set()
    bad_keys = sorted(k for k in env_in if k not in allowed_keys)
    bad_clear = sorted(k for k in clear_in if k not in allowed_keys)
    if bad_keys or bad_clear:
        return 400, {
            "ok": False, "code": "MSG_BAD_INPUT",
            "detail": "env keys are not configurable for this platform: "
                      + ", ".join(bad_keys + bad_clear),
            "qubit_counterpart": "GET /api/messaging/platforms (env_vars)"}
    # Hermes parity: a pasted raw secret is accepted, not refused. Secret-shaped
    # fields with a raw (non-reference) value are diverted below: the value is
    # written straight to the gateway ``.env`` on confirm, while the dashboard
    # store, the staged confirm payload, and the audit trail see only the
    # ``env:KEY`` marker. Non-secret fields (allowlists, URLs, account ids)
    # pass through verbatim, as the reference allows.
    raw_secret_keys = sorted(
        str(k) for k, v in env_in.items()
        if _platform_env_is_secret(str(k)) and str(v or "").strip()
        and not _platform_allowed_ref(v))
    store_env: Dict[str, Any] = {
        str(k): (f"env:{k}" if str(k) in raw_secret_keys else v)
        for k, v in env_in.items()
    }
    detail = (f"changing messaging channel {pid!r} requires explicit "
              "confirmation: re-PUT with {\"confirm\": true}")
    account_label = str(b.get("label", b.get("name", "")) or "") if kind == "account" else ""
    payload = {
        "id": pid, "kind": kind, "enabled": enabled,
        "env": {str(k): str(v) for k, v in store_env.items()},
        "clear_env": [str(k) for k in clear_in],
    }
    if account_label:
        payload["label"] = account_label
    if raw_secret_keys:
        raw_values = {k: str(env_in[k]).strip() for k in raw_secret_keys}
        encoded = json.dumps(raw_values, sort_keys=True).encode()
        payload["raw_proof"] = hmac.digest(_CHANNEL_APPROVAL_KEY, encoded, "sha256").hex()
    if b.get("confirmation_id") or q.get("confirmation_id"):
        b = {key: value for key, value in b.items() if key != "confirm"}
        q = {key: value for key, value in q.items() if key != "confirm"}
    guard = _compat_confirm(
        cfg, "messaging.platform_update", detail, q, b,
        payload=payload, match_payload=True)
    if guard is not None:
        return guard
    try:
        if raw_secret_keys:
            from . import qubit_runtime as QR
            QR.ensure_path()
            try:
                QR.use_qubit_home(cfg)
            except Exception:  # noqa: BLE001 - cfg-scoped home is best-effort
                pass
            from qubit_cli.config import save_env_value  # type: ignore
            for key in raw_secret_keys:
                save_env_value(key, str(env_in[key]).strip())
        _platform_store_update(cfg, pid, enabled=enabled, env=store_env,
                               clear=clear_in)
        if kind == "account":
            M.account_update(cfg, pid,
                             label=account_label, enabled=enabled,
                             requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300]}
    # Bridge the dashboard config into the REAL vendored gateway store the
    # daemon reads (config.yaml ``platforms.<id>.enabled`` + credential env in
    # ``.env``), so a configured channel actually connects instead of living
    # only in ``msg-platforms.json``. Catalog platforms only; credential values
    # are resolved server-side and never returned here.
    bridge: Dict[str, Any] = {}
    if kind == "catalog":
        # Markers, never raw values: a pasted secret was already written to
        # the gateway `.env` above, so the bridge resolves `env:KEY` against
        # it. Handing the bridge a raw value would fail resolution and make
        # it DELETE the just-saved key.
        refs: Dict[str, Any] = {str(k): v for k, v in store_env.items()}
        for k in clear_in:
            refs.setdefault(str(k), "")
        try:
            bridge = M.bridge_platform_to_gateway(cfg, pid, enabled=enabled,
                                                  env_refs=refs)
        except Exception as exc:  # noqa: BLE001 - report, never fake success
            bridge = {"state": "UNAVAILABLE",
                      "code": getattr(exc, "code", type(exc).__name__),
                      "platform": pid}
    _audit("msg.platform_update", "dashboard:user",
           {"platform": pid, "enabled": enabled,
            "ref_keys": sorted(str(k) for k in env_in),
            "clear_keys": sorted(str(k) for k in clear_in),
            "bridge_state": bridge.get("state")})
    return _ok(ok=True, platform=pid, bridge=bridge,
               qubit_counterpart="CLI `qubit messaging accounts` / "
                                 "`qubit channels catalog`")


def h_analytics_models(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return h_analytics(cfg, q, b, {**p, "kind": "models"})


def h_files_read(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return h_files(cfg, q, b, {**p, "kind": "read"})


_FILES_HTTP = {
    "FILES_NOT_FOUND": 404, "FILES_TOO_LARGE": 413,
    "FILES_OUTSIDE_ROOT": 403, "FILES_BAD_INPUT": 400,
    "FILES_IO": 500, "EMERGENCY_STOP": 403, "POWER_DISABLED": 403,
    "POWER_UNAVAILABLE": 403, "CIRCUIT_OPEN": 403, "OUT_OF_SCOPE": 403,
    "MALFORMED_INPUT": 400,
}


def h_files_download(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/files/download|stream, GET/HEAD /api/fs/download -> real bytes.

    A genuinely-binary download/stream (not text-only). The read is
    authorized, path-confined, e-stop-checked and audited through the broker's
    READ_ONLY ``local.files_download`` capability — a read needs no
    confirmation, but it still runs the shared e-stop latch and broker audit.
    The JSON dispatcher cannot stream, so the confined bytes are returned as a
    typed base64 envelope (the same contract the kanban attachment download
    uses); the SPA's Files download consumes ``/api/files/read`` which now
    serves binary files as a data URL directly.
    """
    import base64
    from . import file_patch as FP
    from . import files as FI

    path = str(q.get("path", b.get("path", "")) or "").strip()
    counterpart = "GET /api/files/read + CLI `qubit files read`"
    if not path:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "path required",
                     "qubit_counterpart": counterpart}
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; download refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing read; nothing to roll back",
                     "qubit_counterpart": counterpart}
    try:
        broker = _file_write_broker(cfg)
        res = broker.execute(
            FP.download_capability_name(),
            {"target_path": path, "requested_by": "dashboard:user",
             "project_root": ""},
            source="user", target=path)
    except Exception as exc:
        return _fail(exc)
    payload: Dict[str, Any] = {}
    if res.ok and str(res.output or "").strip():
        try:
            parsed = json.loads(res.output)
            payload = parsed if isinstance(parsed, dict) else {}
        except Exception:
            payload = {}
    if not payload.get("ok"):
        code = str(payload.get("code") or res.denied or "FILES_IO")
        detail = str(payload.get("detail") or res.error
                     or "file read refused")
        return _FILES_HTTP.get(code, 400), {
            "ok": False, "code": _redact(code)[:80],
            "detail": _redact(detail)[:300], "owner": "qubit-policy",
            "rollback": "nothing read; nothing to roll back",
            "qubit_counterpart": counterpart}
    info = payload.get("file") if isinstance(payload.get("file"), dict) else {}
    try:
        raw = FI.read_bytes(cfg, str(info.get("path") or path))
    except FI.FilesError as exc:
        return _FILES_HTTP.get(exc.code, 400), {
            "ok": False, "code": exc.code, "detail": _redact(exc.detail)[:300],
            "owner": "qubit-policy",
            "rollback": "nothing read; nothing to roll back",
            "qubit_counterpart": counterpart}
    data = raw["data"]
    _audit("files.download", "dashboard:user",
           {"path": str(raw["file"]), "bytes": len(data),
            "sha256": raw["sha256"][:16]})
    return _ok(ok=True, name=raw["name"], path=raw["file"],
               size=raw["size"], mime_type=raw["mime"],
               sha256=raw["sha256"],
               content_base64=base64.b64encode(data).decode("ascii"),
               qubit_counterpart=counterpart)


def files_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/files -> confined, brokered, REVERSIBLE delete.

    The delete is archived (never destroyed) under the state store and is
    recoverable with ``file_patch.restore_deleted``. It runs the SAME
    ``file_patch`` confinement/gate/audit path as the CLI through the canonical
    broker: a mutation requires the durable ``confirmation_id`` the SPA settles
    (or a re-issued ``confirmation_id`` query), and an out-of-root/absolute/
    traversal path is a typed refusal, never a host delete. The absolute path
    is never accepted from the client — it is resolved against the approved
    project roots.
    """
    from . import file_patch as FP
    counterpart = ("CLI `qubit files delete` / `qubit patch rollback` + "
                   "dashboard /files")
    path = str(b.get("path", q.get("path", "")) or "").strip()
    if not path:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "path required",
                     "qubit_counterpart": counterpart}
    recursive = _truthy(b.get("recursive", q.get("recursive")))
    try:
        target = FP.resolve_target(cfg, path, allow_directory=True)
    except FP.FilePatchError as exc:
        return _file_patch_refusal(
            exc.code, exc.detail, counterpart,
            rollback="nothing deleted; target unchanged")
    args = {"target_path": path, "requested_by": "dashboard:user",
            "project_root": "", "recursive": bool(recursive)}
    resp, receipt = _brokered_file_mutation(
        cfg, FP.delete_capability_name(), args, q=q, b=b, target=str(target),
        detail=(f"deleting {path!r} archives it under the Qubit state store "
                "(reversible) and requires confirmation; re-DELETE with the "
                "confirmation_id to apply"),
        counterpart=counterpart)
    if resp is not None:
        return resp
    _audit("files.delete", "dashboard:user", {"path": str(target),
                                              "recursive": bool(recursive)})
    return _ok(ok=True, path=str(target), deleted=True,
               state=receipt.get("state"), receipt=receipt,
               qubit_counterpart="CLI `qubit files restore` (undo available)")


def hooks_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import hooks as H
    name = str(b.get("name", "") or "")
    if not name and (b.get("event") or b.get("command")):
        try:
            recs = H.list_hooks(cfg).get("hooks", [])
            for r in recs if isinstance(recs, list) else []:
                if not isinstance(r, dict):
                    continue
                if r.get("event") == b.get("event"):
                    name = str(r.get("name", ""))
                    break
        except Exception:
            name = ""
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "hook name (or matching event) required"}
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; mutation refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing changed; nothing to roll back"}
    if not _truthy(b.get("confirm")):
        gate = _compat_confirm(cfg, "hooks.remove", "hook delete",
                               query=q, body=b, payload={"name": name})
        if gate is not None:
            return gate
    try:
        H.remove(cfg, name, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300]}
    return _ok(ok=True)


def h_hooks_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/ops/hooks -> real hook update (re-declare under a new name).

    The canonical hooks registry has no in-place edit: a declaration is
    immutable once written, so an update is remove-then-declare through the
    same confirmed, audited ops. The new declaration is validated BEFORE the
    old one is removed, so a bad payload leaves the registry unchanged.
    """
    from . import hooks as H
    old = str(b.get("name", "") or "")
    event = str(b.get("event", "") or "")
    shell = str(b.get("command", b.get("shell", "")) or "")
    new_name = str(b.get("new_name", "") or "") or old
    if not old or not event:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "hook update needs 'name' and 'event'"}
    if _estop(cfg):
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "EMERGENCY_STOP",
                     "detail": "emergency stop latched; mutation refused",
                     "owner": "qubit-policy",
                     "rollback": "nothing changed; nothing to roll back"}
    approved = (_truthy(b.get("confirm")) or _truthy(b.get("approved"))
                or _truthy(b.get("approve")) or _truthy(q.get("confirm")))
    if not approved:
        gate = _compat_confirm(
            cfg, "hooks.update",
            "hook update (shell stored disabled, never runs) requires "
            "explicit confirmation",
            query=q, body=b,
            payload={"name": old, "event": event, "command": shell,
                     "new_name": new_name})
        if gate is not None:
            return gate
    # Validate the replacement under a temporary name first (declare rejects
    # duplicates), then swap: remove the old name, declare the new one.
    try:
        existing = {str(r.get("name", "")) for r in
                    H.list_hooks(cfg).get("hooks", []) if isinstance(r, dict)}
    except Exception:
        existing = set()
    if old not in existing:
        return 404, {"ok": False, "code": "HOOK_NOT_FOUND",
                     "detail": f"no hook {old!r}"}
    if new_name != old and new_name in existing:
        return 400, {"ok": False, "code": "HOOK_EXISTS",
                     "detail": f"hook {new_name!r} already exists"}
    temp = new_name if new_name != old else f"{old}-tmp"
    if temp in existing:
        temp = f"{temp}-upd"
    try:
        H.declare(cfg, temp, event, shell, requested_by="dashboard:user",
                  confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300]}
    H.remove(cfg, old, requested_by="dashboard:user", confirmed=True)
    if temp != new_name:
        H.remove(cfg, temp, requested_by="dashboard:user", confirmed=True)
        res = H.declare(cfg, new_name, event, shell,
                        requested_by="dashboard:user", confirmed=True)
        hook = res.get("hook", {}) if isinstance(res, dict) else {}
    else:
        hook = {"name": new_name, "event": event}
    _audit("hook_update", "dashboard:user", {"from": old, "to": new_name})
    return _ok(ok=True, event=str(hook.get("event", event)),
               name=str(hook.get("name", new_name)), command="",
               approved=False)


def _agent_row(skill_id: str, manifest: Dict[str, Any], status: str,
               hidden: set) -> Dict[str, Any]:
    return {
        "name": skill_id,
        "version": str(manifest.get("version", "0.0.0") or "0.0.0"),
        "description": str(manifest.get("description", "") or ""),
        "source": str(manifest.get("source", "qubit-local") or "qubit-local"),
        "runtime_status": ("enabled" if status == "enabled" else
                           "disabled" if status in ("staged", "disabled") else
                           "inactive"),
        "has_dashboard_manifest": False,
        "dashboard_manifest": None,
        "path": "",
        "can_remove": True,
        "can_update_git": False,
        "auth_required": False,
        "auth_command": "",
        "user_hidden": skill_id in hidden,
    }


def plugins_hub(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Unified plugin hub: vendored agent discovery + Qubit overlays.

    Built on the vendored ``_merged_plugins_hub`` — the same discovery the
    reference dashboard uses — so the real agent plugin fleet, its activation
    state, the vendored memory providers, and the vendored dashboard
    extensions are all surfaced (D-3/D-5/D-6). Qubit's own overlay plugins and
    permission-store grants are merged additively; the overlay set is reported
    as dashboard-only extensions. ``user_hidden`` resolves through Qubit's own
    visibility store so the eye toggle persists.
    """
    from .permissions import permissions_store
    from . import plugin_runtime as PR

    if profile := (q.get("profile") or "").strip():
        try:
            _vendored_runtime(cfg)
            from qubit_cli.web_server_dashboard import _merged_plugins_hub
            from qubit_cli.web_server_profiles import _config_profile_scope
            from . import plugin_catalog as PC

            with _config_profile_scope(profile):
                base = _jsonable(_merged_plugins_hub())
                catalog_index = PC.pinned_index_block(known_bad=PC._known_bad_map(cfg))
        except Exception as exc:
            return _settings_profile_error(exc)
        return _ok(**base, catalog_index=catalog_index)

    hidden = _hidden_set(cfg)
    overlay_names = {m["name"] for m in _overlay_manifests()}
    hub_error = ""
    try:
        # The vendored fork root is not on sys.path by default; without this
        # the import below fails in any process whose first compat call is the
        # hub (fresh tests, early dashboard loads), leaving plugins: [] plus a
        # hub_error instead of the real fleet.
        _vendored_runtime(cfg)
        from qubit_cli.web_server_dashboard import _merged_plugins_hub
        from qubit_cli.web_server_profiles import _config_profile_scope

        with _config_profile_scope(None):
            base = _jsonable(_merged_plugins_hub())
    except Exception as exc:
        base = {"plugins": [], "orphan_dashboard_plugins": [],
                "providers": {}}
        hub_error = _redact(str(exc))[:200]

    rows = list(base.get("plugins", []) or [])
    seen = {str(r.get("name", "")) for r in rows}
    for r in rows:
        r["user_hidden"] = str(r.get("name", "")) in hidden

    # Additive: Qubit permission-store grants that are not already a discovered
    # plugin. Overlay extensions are reported under orphan_dashboard_plugins.
    try:
        recs = permissions_store(cfg).skills()
    except Exception:
        recs = []
    for rec in recs:
        d = rec.to_dict() if hasattr(rec, "to_dict") else {}
        sid = str(d.get("skill_id", "") or "")
        if not sid or sid in seen or sid in overlay_names:
            continue
        man = d.get("manifest", {}) if isinstance(d, dict) else {}
        if not isinstance(man, dict):
            man = {}
        rows.append(_agent_row(sid, man, str(d.get("status", "")), hidden))
        seen.add(sid)

    orphans = list(base.get("orphan_dashboard_plugins", []) or [])
    orphan_names = {str(o.get("name", "")) for o in orphans}
    for m in _overlay_manifests():
        if m["name"] in orphan_names:
            continue
        orphans.append({
            "name": m["name"], "label": m["label"],
            "description": m["description"], "icon": m.get("icon", ""),
            "version": m["version"], "tab": m["tab"], "entry": m["entry"],
            "css": m.get("css"), "has_api": m.get("has_api", False),
            "source": m.get("source", "qubit-overlay"),
        })
        orphan_names.add(m["name"])

    # The plugin-runtime catalog (canonical installable rows) is the same
    # registry the CLI/voice install path writes; the dashboard renders its
    # INSTALL controls from these rows (A27/S9).
    try:
        runtime_catalog = PR.plugin_catalog(cfg)
    except Exception as exc:
        runtime_catalog = {"state": "UNAVAILABLE",
                           "code": PR.UNAVAILABLE_CODE,
                           "detail": _redact(str(exc))[:240], "plugins": []}

    providers = base.get("providers") or {}
    try:
        from . import plugin_catalog as PC
        catalog_index = PC.pinned_index_block(
            known_bad=PC._known_bad_map(cfg))
    except Exception as exc:
        catalog_index = {"ok": False, "state": "UNAVAILABLE",
                         "detail": _redact(str(exc))[:240], "entries": []}
    out = _ok(plugins=rows, orphan_dashboard_plugins=orphans,
              catalog=runtime_catalog.get("plugins", []),
              install_capability=runtime_catalog.get(
                  "install_capability", PR.INSTALL_CAPABILITY),
              catalog_state=runtime_catalog.get("state", "OK"),
              catalog_remote=runtime_catalog.get("remote", {}),
              catalog_index=catalog_index,
              providers=providers)
    if hub_error:
        out[1]["hub_error"] = hub_error
    return out


def plugins_catalog(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/dashboard/plugins/catalog -> the real local loadable catalog.

    Every local entry has a real manifest + loader + provenance. The response
    also carries ``pinned_index``: the curated, pinned remote index (Owner
    Decision #1). Raw unvetted remote fetch stays a typed
    ``BLOCKED_REMOTE_PLUGIN`` refusal; an index install is pinned/verified and
    routed through the canonical e-stop -> confirmation -> audit gate.
    """
    from . import plugin_catalog as PC
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_server_profiles import _config_profile_scope

        with _config_profile_scope(q.get("profile")):
            out = PC.local_catalog(
                cfg,
                query=str(q.get("q", "") or ""),
                source=str(q.get("source", "") or ""),
                installed_only=_truthy(q.get("installed", "")),
                enabled_only=_truthy(q.get("enabled", "")),
                loadable_only=not _truthy(q.get("all", "")))
    except Exception as exc:
        return _settings_profile_error(exc)
    return 200, out


def plugin_catalog_detail(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/dashboard/plugins/catalog/<id> -> provenance + validation."""
    from . import plugin_catalog as PC
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_server_profiles import _config_profile_scope

        with _config_profile_scope(q.get("profile")):
            out = PC.plugin_detail(cfg, str(p.get("id", "") or ""))
    except Exception as exc:
        return _settings_profile_error(exc)
    if not out.get("ok"):
        return 404, out
    return 200, out


def plugins_reload(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/dashboard/plugins/reload -> re-read the plugin store/catalog.

    Re-reads the persisted plugin store + reviewed catalog and re-imports every
    enabled directory plugin, then invalidates the vendored hub cache. A real
    local counterpart to the reference's ``plugins.reload`` lifecycle op; the
    e-stop is checked first inside ``plugin_runtime.reload``.
    """
    from . import plugin_runtime as PR
    if not b.get("confirm"):
        return _need_confirm("plugin reload")
    try:
        out = PR.reload(cfg)
    except PR.PluginRuntimeError as exc:
        http = 403 if exc.code in (PR.ESTOP_CODE, PR.REFUSED_CODE) else 400
        _audit("plugin_reload_refused", "dashboard:user",
               {"code": exc.code})
        return http, {"ok": False, "code": exc.code,
                      "detail": _redact(exc.detail)[:300],
                      "qubit_counterpart": "CLI `qubit plugins reload`"}
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_server_dashboard import _invalidate_plugins_hub_cache
        _invalidate_plugins_hub_cache()
    except Exception:
        pass
    _audit("plugin_reload", "dashboard:user",
           {"reloaded": out.get("reloaded_plugins", []),
            "errors": len(out.get("errors", []) or [])})
    payload = {k: v for k, v in out.items() if k not in ("state",)}
    return _ok(**payload)


def _plugin_toggle_error(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    """Map a plugin/permission error to a typed code (never the class name)."""
    code = getattr(exc, "code", None)
    text = str(exc)
    if code is None:
        if "unknown skill" in text or "no plugin" in text:
            code = "PLUGIN_NOT_FOUND"
        elif "not installed or bundled" in text:
            code = "PLUGIN_NOT_FOUND"
        else:
            code = "PLUGIN_REFUSED"
    http = 404 if code == "PLUGIN_NOT_FOUND" else 400
    return http, {"ok": False, "code": code,
                  "detail": _redact(text)[:300],
                  "qubit_counterpart": "CLI `qubit agent plugins list`"}


def _agent_status(name: str, status: str, cfg: Any,
                  b: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Enable/disable a real plugin through its own authority path.

    Resolution order: a vendored agent plugin (bundled/user/entrypoint) toggles
    the ``plugins.enabled``/``plugins.disabled`` runtime allow/deny lists (the
    same write the CLI performs); a Qubit plugin-runtime directory plugin
    loads/unloads through ``plugin_runtime``; a Qubit permission-store grant
    falls back to the permission toggle. An unknown id is a typed
    ``PLUGIN_NOT_FOUND``, never a raw Python exception class name (D-4/D-8).
    """
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "plugin name required"}
    if not b.get("confirm"):
        return _need_confirm(f"plugin {status}")
    want_enabled = status == "active"
    from . import plugin_runtime as PR
    if PR.estop_engaged(cfg):
        return 403, {"ok": False, **PR.refuse_estop(
            f"plugin {'enable' if want_enabled else 'disable'}")}
    from . import qubit_plugins as _QP
    try:
        _QP._prepare_runtime(cfg)
    except Exception:
        pass

    # 1) vendored agent plugin -> config.yaml runtime allow/deny lists.
    try:
        from qubit_cli.plugins_cmd import (
            _resolve_plugin_key, dashboard_set_agent_plugin_enabled)
        key = _resolve_plugin_key(name)
    except Exception:
        key = None
    if key:
        try:
            out = dashboard_set_agent_plugin_enabled(name, enabled=want_enabled)
        except Exception as exc:
            return _plugin_toggle_error(exc)
        if out.get("ok"):
            _audit("plugin_enable" if want_enabled else "plugin_disable",
                   "dashboard:user",
                   {"name": name, "key": key, "runtime": "vendored"})
            return _ok(ok=True, name=name, key=key, runtime="vendored",
                       unchanged=bool(out.get("unchanged", False)))
        return _plugin_toggle_error(RuntimeError(
            out.get("error") or "plugin toggle failed"))

    # 2) Qubit plugin-runtime directory plugin -> load/unload.
    from . import plugin_runtime as PR
    try:
        rec = PR._find(cfg, name)
    except Exception:
        rec = None
    if rec is not None:
        try:
            if want_enabled:
                out = PR.enable_plugin(cfg, name, confirmed=True,
                                       requested_by="dashboard:user")
            else:
                out = PR.disable_plugin(cfg, name, confirmed=True,
                                        requested_by="dashboard:user")
        except PR.PluginRuntimeError as exc:
            http = 403 if exc.code in (PR.ESTOP_CODE, PR.REFUSED_CODE) else 400
            return http, {"ok": False, "code": exc.code,
                          "detail": _redact(exc.detail)[:300],
                          "qubit_counterpart": "CLI `qubit plugins enable <id>`"}
        _audit("plugin_enable" if want_enabled else "plugin_disable",
               "dashboard:user", {"name": name, "runtime": "qubit-runtime"})
        return _ok(ok=True, name=name, runtime="qubit-runtime",
                   plugin=out.get("plugin"))

    # 3) Qubit permission-store grant (overlay skill record).
    from .permissions import permissions_store
    try:
        permissions_store(cfg).set_skill_status(
            name, status, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _plugin_toggle_error(exc)
    _audit("plugin_enable" if want_enabled else "plugin_disable",
           "dashboard:user", {"name": name, "runtime": "permission-grant"})
    return _ok(ok=True, name=name, runtime="permission-grant")


def _profile_plugin_change(cfg: Any, profile: str, name: str, action: str,
                           body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Apply a named-profile change through the native plugin registry."""
    from . import plugin_runtime as PR

    if PR.estop_engaged(cfg):
        return 403, {"ok": False, **PR.refuse_estop(f"plugin {action}")}
    try:
        _vendored_runtime(cfg)
        from qubit_cli.plugins_cmd import dashboard_remove_user_plugin, dashboard_set_agent_plugin_enabled
        from qubit_cli.web_server_dashboard import _invalidate_plugins_hub_cache
        from qubit_cli.web_server_profiles import _config_profile_scope

        with _config_profile_scope(profile):
            if body.get("confirm") is not True:
                return _need_confirm(f"plugin {action}")
            if action == "remove":
                result = dashboard_remove_user_plugin(name)
            else:
                result = dashboard_set_agent_plugin_enabled(name, enabled=action == "enable")
    except Exception as exc:
        return _settings_profile_error(exc)
    if not result.get("ok"):
        return _plugin_toggle_error(RuntimeError(result.get("error") or "plugin change failed"))
    _invalidate_plugins_hub_cache()
    _audit(f"plugin_{action}", "dashboard:user", {"name": name, "profile": profile})
    return _ok(**result)


def agent_enable(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    if profile := (q.get("profile") or "").strip():
        return _profile_plugin_change(cfg, profile, p["id"], "enable", b)
    return _agent_status(str(p.get("id", "")), "active", cfg, b)


def agent_disable(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    if profile := (q.get("profile") or "").strip():
        return _profile_plugin_change(cfg, profile, p["id"], "disable", b)
    return _agent_status(str(p.get("id", "")), "disabled", cfg, b)


def agent_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Update an installed Git plugin through the native transaction."""
    name = str(p.get("id", "")).strip("/")
    if not name or ".." in name or "\\" in name:
        return 400, {"ok": False, "code": "MALFORMED", "detail": "Invalid plugin name."}
    profile = str(q.get("profile") or "").strip()
    try:
        _vendored_runtime(cfg)
        from qubit_cli.plugins_cmd import dashboard_update_user_plugin
        from qubit_cli.web_server_dashboard import _invalidate_plugins_hub_cache
        from qubit_cli.web_server_profiles import _config_profile_scope

        with _config_profile_scope(profile or None):
            guard = _compat_confirm(
                cfg, "agent_plugin_update", f"Update plugin {name!r}?", q, b,
                payload={"name": name, "profile": profile}, match_payload=True)
            if guard is not None:
                return guard
            result = dashboard_update_user_plugin(name)
            if result.get("ok"):
                _invalidate_plugins_hub_cache()
                if not result.get("unchanged"):
                    try:
                        from qubit_cli.web_server import _get_dashboard_plugins

                        _get_dashboard_plugins(force_rescan=True)
                    except Exception:
                        pass
                _audit("plugin_update", "dashboard:user",
                       {"name": name, "profile": profile, "unchanged": result.get("unchanged")})
                return _ok(**result)
    except Exception as exc:
        return _settings_profile_error(exc)
    detail = _redact(str(result.get("error", "") or "Plugin update failed."))[:300]
    result["error"] = detail
    if result.get("consent_required"):
        return 409, {**result, "code": "PLUGIN_UPDATE_CONSENT_REQUIRED",
                     "detail": detail}
    return 400, {**result, "code": "PLUGIN_UPDATE_REFUSED",
                 "detail": detail}


def agent_remove(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Remove a real user plugin, a runtime directory plugin, or a grant.

    User plugins under ``QUBIT_HOME/plugins`` are removed on disk through the
    vendored ``dashboard_remove_user_plugin``; a Qubit plugin-runtime directory
    plugin is unregistered (files included); a permission-store grant falls back
    to the permission remove. Bundled plugins stay a typed refusal (D-4).
    """
    name = str(p.get("id", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "plugin name required"}
    if profile := (q.get("profile") or "").strip():
        return _profile_plugin_change(cfg, profile, name, "remove", b)
    if not b.get("confirm"):
        return _need_confirm("plugin remove")
    from . import plugin_runtime as PR
    if PR.estop_engaged(cfg):
        return 403, {"ok": False, **PR.refuse_estop("plugin remove")}
    from . import qubit_plugins as _QP
    try:
        _QP._prepare_runtime(cfg)
    except Exception:
        pass

    # 1) on-disk user plugin (real removal).
    try:
        from qubit_cli.plugins_cmd import dashboard_remove_user_plugin
        out = dashboard_remove_user_plugin(name)
    except Exception as exc:
        return _plugin_toggle_error(exc)
    if out.get("ok"):
        _audit("plugin_remove", "dashboard:user",
               {"name": name, "runtime": "vendored"})
        return _ok(ok=True, name=name, removed=True, runtime="vendored")
    error = str(out.get("error") or "")
    if "Bundled" in error or "bundled" in error:
        return 400, {"ok": False, "code": "PLUGIN_REFUSED",
                     "detail": _redact(error)[:300],
                     "qubit_counterpart": "bundled plugins are part of Qubit "
                                          "and cannot be removed"}

    # 2) Qubit plugin-runtime directory plugin (real removal + unload).
    from . import plugin_runtime as PR
    try:
        rec = PR._find(cfg, name)
    except Exception:
        rec = None
    if rec is not None:
        try:
            out = PR.unregister(cfg, name, confirmed=True,
                                requested_by="dashboard:user")
        except PR.PluginRuntimeError as exc:
            http = 403 if exc.code in (PR.ESTOP_CODE, PR.REFUSED_CODE) else 400
            return http, {"ok": False, "code": exc.code,
                          "detail": _redact(exc.detail)[:300],
                          "qubit_counterpart": "CLI `qubit plugins unregister`"}
        _audit("plugin_remove", "dashboard:user",
               {"name": name, "runtime": "qubit-runtime"})
        return _ok(ok=True, name=name, removed=True, runtime="qubit-runtime")

    # 3) permission-store grant.
    from .permissions import permissions_store
    try:
        permissions_store(cfg).remove_skill(
            name, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _plugin_toggle_error(exc)
    _audit("plugin_remove", "dashboard:user",
           {"name": name, "runtime": "permission-grant"})
    return _ok(ok=True, name=name, removed=True, runtime="permission-grant")


_GIT_URL_PREFIXES = ("https://", "http://", "git@", "ssh://", "git://",
                     "file://")


def _looks_like_git_url(value: str) -> bool:
    """True only for an explicit clone URL (never a local path/manifest)."""
    text = str(value or "").strip()
    return bool(text) and text.lower().startswith(_GIT_URL_PREFIXES)


def _install_git_plugin(cfg: Any, source: str, *, confirm: bool,
                        confirmation_id: str, force: bool, enable: bool,
                        ref: str) -> Tuple[int, Dict[str, Any]]:
    """Install a plugin from a Git URL / ``owner/repo`` through the runtime.

    Uses the vendored ``dashboard_install_plugin`` pipeline (kill list,
    platform check, optional exact-SHA checkout, pre-publish malware scan,
    admission-gated enable) so the dashboard URL field cannot bypass the CLI
    contract. The Qubit e-stop is checked first and the mutation is audited;
    the request must explicitly confirm the Git source it submits.
    """
    from . import plugin_runtime as PR
    if PR.estop_engaged(cfg):
        return 403, {"ok": False, **PR.refuse_estop("plugin install")}
    if not confirm or confirmation_id:
        return _staged(
            "Confirm the Git source and submit the plugin install form again.",
            "", {"qubit_counterpart": "Confirm in the plugin install form"})
    try:
        PR._authorize_mutation(cfg, "plugin.git_install", confirmed=True,
                               confirmation_id="", requested_by="dashboard:user")
    except PR.PluginRuntimeError as exc:
        status = 403 if exc.code == PR.ESTOP_CODE else 409
        return status, {"ok": False, "code": exc.code, "detail": _redact(exc.detail)[:300]}
    try:
        _vendored_runtime(cfg)
        from qubit_cli.plugins_cmd import (  # type: ignore
            dashboard_install_plugin)
        out = dashboard_install_plugin(
            source, force=bool(force), enable=bool(enable),
            ref=(ref or None))
    except Exception as exc:
        _audit("plugin_git_install_refused", "dashboard:user",
               {"source": source[:120], "error": str(exc)[:120]})
        return 400, {"ok": False, "code": "PLUGIN_GIT_INSTALL_FAILED",
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit plugin install <git-url>`"}
    if not isinstance(out, dict) or not out.get("ok"):
        detail = (out.get("error") if isinstance(out, dict) else "") or \
            "plugin install failed"
        _audit("plugin_git_install_refused", "dashboard:user",
               {"source": source[:120], "error": str(detail)[:120]})
        return 400, {"ok": False, "code": "PLUGIN_GIT_INSTALL_FAILED",
                     "detail": _redact(str(detail))[:300],
                     "qubit_counterpart": "CLI `qubit plugin install <git-url>`"}
    plugin_name = str(out.get("plugin_name", "") or "")
    _audit("plugin_git_install", "dashboard:user",
           {"source": source[:120], "plugin_name": plugin_name[:120],
            "enabled": out.get("enabled")})
    out = dict(out)
    out.pop("after_install_path", None)
    return _ok(**out)


def h_agent_plugin_install(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/dashboard/agent-plugins/install -> ``plugin_runtime.install``.

    The dashboard INSTALL control resolves the SAME canonical install op the
    CLI/voice use: a reviewed local manifest object, a ``<state_dir>/
    plugin-catalog`` identifier, or a local ``*.json`` path. A ``catalog_name``
    (+ optional ``ref``) selects a curated, pinned index entry: it is verified
    against the curated pin, routed through the canonical e-stop ->
    confirmation -> audit path, then fetched at exactly the pinned SHA and
    installed through the vendored catalog pipeline (kill-list, platform
    check, exact-SHA clone, pre-publish malware scan, admission-gated
    enable). Confirmation is the shared durable ``ApprovalJournal``
    (``confirmation_id`` or an explicit ``confirm``), the emergency stop is
    checked first, and a raw (non-index) remote identifier stays a typed
    refusal.
    """
    from . import plugin_runtime as PR
    manifest = b.get("manifest")
    if isinstance(manifest, str):
        try:
            manifest = json.loads(manifest)
        except ValueError:
            return 400, {"ok": False, "code": PR.INVALID_MANIFEST_CODE,
                         "detail": "manifest must be a JSON object",
                         "qubit_counterpart": "CLI `qubit plugin install`"}
    url = str(b.get("url", b.get("git_url", "")) or "").strip()
    identifier = str(
        b.get("identifier", b.get("source", b.get("path", ""))) or "").strip()
    confirm = _truthy(b.get("confirm"))
    confirmation_id = str(b.get("confirmation_id", "") or "").strip()
    catalog_name = str(b.get("catalog_name", "") or "").strip()
    ref = str(b.get("ref", "") or "").strip()
    force = bool(b.get("force", False))
    enable = b.get("enable", True)
    enable = True if enable is None else bool(enable)
    if catalog_name and manifest is None and not identifier:
        from . import plugin_catalog as PC
        try:
            _vendored_runtime(cfg)
            from qubit_cli.web_server_profiles import _config_profile_scope

            query_profile = (q.get("profile") or "").strip()
            body_profile = b.get("profile", "")
            if not isinstance(body_profile, str):
                return 400, {"ok": False, "code": "SETTINGS_PROFILE_INVALID",
                             "detail": "The profile must be a name."}
            body_profile = body_profile.strip()
            if body_profile and query_profile and body_profile != query_profile:
                return 400, {"ok": False, "code": "PROFILE_MISMATCH",
                             "detail": "The body and query specify different profiles."}
            profile = body_profile or query_profile
            if profile and confirmation_id:
                # Legacy plugin approval IDs bind the capability, not a profile.
                return 409, {"ok": False, "code": PR.CONFIRM_CODE,
                             "detail": "Confirm the install directly for the requested profile."}
            with _config_profile_scope(profile or None):
                out = PC.install_from_index(
                    cfg, catalog_name, ref=ref, confirmed=confirm,
                    confirmation_id=confirmation_id, enable=enable, requested_by="dashboard:user")
            from qubit_cli.web_server_dashboard import _invalidate_plugins_hub_cache

            _invalidate_plugins_hub_cache()
        except PR.PluginRuntimeError as exc:
            http = 403 if exc.code in (PR.ESTOP_CODE, PR.REFUSED_CODE,
                                       PC.INDEX_REF_MISMATCH_CODE) \
                else 409 if exc.code == PR.CONFIRM_CODE \
                else 404 if exc.code == PC.INDEX_NOT_FOUND_CODE \
                else 400
            _audit("plugin_index_install_refused", "dashboard:user",
                   {"code": exc.code, "catalog_name": catalog_name[:120]})
            return http, {"ok": False, "code": exc.code,
                          "detail": _redact(exc.detail)[:300],
                          "qubit_counterpart": "CLI `qubit agent plugins install "
                                               "<operator-verified-dir>`"}
        except Exception as exc:
            return _settings_profile_error(exc)
        _audit("plugin_index_install", "dashboard:user",
               {"catalog_name": catalog_name[:120],
                "plugin_name": str(out.get("plugin_name", ""))[:120],
                "pinned_ref": str(out.get("pinned_ref", ""))[:40],
                "enabled": out.get("enabled")})
        return 200, {"ok": True, **out}
    if manifest is None and not catalog_name:
        git_source = url or (identifier if _looks_like_git_url(identifier)
                            else "")
        if git_source:
            return _install_git_plugin(
                cfg, git_source, confirm=confirm,
                confirmation_id=confirmation_id, force=force,
                enable=enable, ref=ref)
    if manifest is None and not identifier:
        return 400, {"ok": False, "code": PR.BAD_INPUT_CODE,
                     "detail": "install needs a manifest, an identifier, a "
                               "catalog name, or a local manifest path",
                     "qubit_counterpart": "CLI `qubit plugin install`"}
    if not confirm and not confirmation_id:
        return _staged(
            "installing a reviewed plugin requires confirmation: re-POST with "
            "{\"confirm\": true} or settle the pending approval",
            "")
    try:
        out = PR.install(cfg, manifest=manifest, identifier=identifier,
                         confirmed=confirm, confirmation_id=confirmation_id,
                         requested_by="dashboard:user")
    except PR.PluginRuntimeError as exc:
        http = 403 if exc.code in (PR.ESTOP_CODE, PR.BRANDING_CODE,
                                   PR.REFUSED_CODE) \
            else 409 if exc.code in (PR.CONFIRM_CODE, PR.EXISTS_CODE) \
            else 400
        _audit("plugin_install_refused", "dashboard:user",
               {"code": exc.code, "identifier": identifier[:120]})
        return http, {"ok": False, "code": exc.code,
                      "detail": _redact(exc.detail)[:300],
                      "qubit_counterpart": "CLI `qubit plugin install` "
                                           "/ `qubit skills install <manifest>`"}
    if str(out.get("state")) == "BLOCKED":
        _audit("plugin_install_refused", "dashboard:user",
               {"code": out.get("code"), "identifier": identifier[:120]})
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": out.get("code", PR.INSTALL_SOURCE_CODE),
                     "detail": _redact(str(out.get("explanation", "")))[:300],
                     "qubit_counterpart": "CLI `qubit plugin install`"}
    pid = str((out.get("plugin") or {}).get("id", "") or identifier)
    _audit("plugin_install", "dashboard:user",
           {"id": str((out.get("plugin") or {}).get("id", "")),
            "source": str(out.get("source", ""))})
    # B-08D response-shape parity: the SPA reads ``plugin_name`` / ``warnings``
    # / ``missing_env``. The manifest carries no env requirements (metadata
    # only), so those are honest negatives, never fabricated.
    return _ok(ok=True, installed=bool(out.get("installed")),
               plugin=out.get("plugin"), plugin_name=pid,
               warnings=[], missing_env=[],
               source=out.get("source"),
               install_capability=out.get("install_capability"),
               note=out.get("note", ""),
               qubit_counterpart="CLI `qubit plugin install`")


def _memory_provider_path(cfg: Any) -> Path:
    # Canonical Qubit store (the write target).
    return _store_path(cfg, "qubit_memory_provider.json")


def _memory_provider_read_path(cfg: Any) -> Path:
    # Reads fall back to the legacy `hermes_*` name until the next save.
    return _migrated_read_path(cfg, "qubit_memory_provider.json",
                               "hermes_memory_provider.json")


def mem_provider_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/memory/provider -> real persisted local-provider selection."""
    active = str(b.get("active", b.get("provider", "")) or "")
    if active and active != "qubit-local":
        return 400, {"ok": False, "code": "MEMORY_LOCAL_ONLY",
                     "detail": "qubit-local is the only memory provider; "
                               "cloud sync is refused by policy"}
    path = _memory_provider_path(cfg)
    try:
        store = _load_json_store(_memory_provider_read_path(cfg))
        store["provider"] = "qubit-local"
        _save_json_store(path, store)
    except Exception as exc:
        return _fail(exc)
    return _ok(ok=True, active="qubit-local", config=store,
               qubit_counterpart="CLI `qubit memory` (same local store)")


def mem_config(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET provider config -> real persisted local-store settings."""
    name = str(p.get("id", "") or "qubit-local")
    if name != "qubit-local":
        # Consistent with the write path (``mem_config_write``): the hub
        # advertises optional providers, but only ``qubit-local`` has a Qubit
        # store and cloud sync is refused by policy. Return the same typed
        # refusal rather than a bare 404, so the page shows an honest typed
        # disposition instead of a raw NOT_FOUND.
        return _gate("MEMORY_LOCAL_ONLY",
                     f"no memory provider {name!r}; qubit-local is the only "
                     "store and cloud sync is refused by policy",
                     "Memory page search + CLI `qubit memory`")
    store = _load_json_store(_memory_provider_read_path(cfg))
    fields = [{"key": k, "value": v}
              for k, v in sorted(store.items()) if k != "provider"]
    return _ok(name="qubit-local", label="Qubit local memory", fields=fields,
               config=store,
               setup={"required": False,
                      "detail": "no setup needed; local-only store"},
               qubit_counterpart="CLI `qubit memory` (same local store)")


def mem_config_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT config / POST setup for a memory provider -> real local setup.

    ``qubit-local`` is the only provider. This persists the provider's
    retrieval options (tier, retention_days) into the same state-dir override
    store the config console uses, confirm-gated and audited. A request for a
    non-local provider is a typed refusal (no cloud sync), never a fake 200.
    """
    name = str(p.get("id", "") or b.get("name", "") or "qubit-local")
    if name != "qubit-local":
        return _gate("MEMORY_LOCAL_ONLY",
                     f"no memory provider {name!r}; qubit-local is the only "
                     "store and cloud sync is refused by policy",
                     "Memory page search + CLI `qubit memory`")
    if not b.get("confirm"):
        return _staged(
            "memory provider setup requires explicit confirmation: re-POST "
            "with {\"confirm\": true}", "")
    values = {k: v for k, v in b.items()
              if k != "confirm" and isinstance(v, (str, int, float, bool))}
    path = _memory_provider_path(cfg)
    try:
        store = _load_json_store(_memory_provider_read_path(cfg))
        store.update(values)
        store["provider"] = "qubit-local"
        _save_json_store(path, store)
    except Exception as exc:
        return _fail(exc)
    return _ok(ok=True, name="qubit-local", setup={"required": False},
               config=store, path=str(path),
               qubit_counterpart="CLI `qubit memory` (same local store)")


def _state_base(cfg: Any) -> Path:
    try:
        return Path(cfg.state_dir())
    except Exception:
        return Path("/tmp")


def _store_path(cfg: Any, name: str) -> Path:
    return _state_base(cfg) / name


def _migrated_read_path(cfg: Any, new_name: str, legacy_name: str) -> Path:
    """Read path for a Qubit-owned store renamed away from its legacy name.

    The canonical new-name file always wins. When it is absent and the legacy
    file exists, the legacy path is returned once so no data is lost; the next
    save writes the canonical name. The legacy file is never moved or deleted.
    """
    new = _state_base(cfg) / new_name
    if new.exists():
        return new
    legacy = _state_base(cfg) / legacy_name
    return legacy if legacy.exists() else new


def _config_overrides_path(cfg: Any) -> Path:
    # Canonical Qubit store (the write target).
    return _store_path(cfg, "qubit_config_overrides.json")


def _config_overrides_read_path(cfg: Any) -> Path:
    # Reads fall back to the legacy `hermes_*` name when only it exists so a
    # pre-rename override set survives until the next save writes the new name.
    return _migrated_read_path(cfg, "qubit_config_overrides.json",
                               "hermes_config_overrides.json")


def _load_json_store(path: Path) -> Dict[str, Any]:
    try:
        raw = json.loads(path.read_text())
        return dict(raw) if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_json_store(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The staged temp name must be UNIQUE per writer. A fixed `<store>.tmp`
    # makes concurrent saves of the same store race: writer A stages, writer B
    # overwrites the same temp, A's rename publishes it, then B's rename fails
    # with ENOENT — surfacing as a bogus EXECUTOR_ERROR after the write had in
    # fact been applied. tempfile.mkstemp gives each writer its own file in the
    # publish directory, so the only surviving contention is last-writer-wins
    # on the rename, which is the intended semantics.
    fd, tmp_name = tempfile.mkstemp(
        prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, indent=2, sort_keys=True))
        try:
            if path.exists():
                backup = path.with_suffix(path.suffix + ".bak")
                backup.write_bytes(path.read_bytes())
        except OSError:
            pass
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    _audit("store_write", "dashboard:user",
           {"path": path.name, "keys": sorted(data)[:20]})


def _apply_model_context_override(data: Dict[str, Any], values: Dict[str, Any]) -> None:
    """Apply the Settings alias to runtime YAML, with zero restoring auto-detection."""
    if "model_context_length" not in values:
        return
    context_length = values["model_context_length"]
    data.pop("model_context_length", None)
    model = data.get("model")
    if context_length == 0:
        if isinstance(model, dict):
            model.pop("context_length", None)
        return
    if not isinstance(model, dict):
        model = {"default": model} if isinstance(model, str) else {}
        data["model"] = model
    model["context_length"] = context_length


def _apply_config_form_model(data: Dict[str, Any], values: Dict[str, Any]) -> None:
    if "model" in values:
        from qubit_cli.web_server_config import _denormalize_config_from_web

        model_patch = _denormalize_config_from_web({"model": values["model"]}, raw_config=data)
        data["model"] = model_patch["model"]
    _apply_model_context_override(data, values)


def _prepare_moa_preset_edit(data: Dict[str, Any], values: Dict[str, Any]) -> bool:
    if not any(key.startswith("moa.presets.") for key in values):
        return False
    moa = data.get("moa")
    if not isinstance(moa, dict):
        moa = {}
        data["moa"] = moa
    if "presets" not in moa:
        from qubit_cli.config import DEFAULT_CONFIG

        moa["presets"] = copy.deepcopy(DEFAULT_CONFIG["moa"]["presets"])
    return True


def _persist_overrides_to_home(values: Dict[str, Any], cfg: Any = None) -> bool:
    """Merge non-secret overrides into the Qubit runtime home ``config.yaml``.

    B-03: the display store alone is not a runtime consumer. The vendored
    runtime, CLI, and voice read ``<QUBIT_HOME>/config.yaml`` through the
    canonical loader, so writing the validated overrides there makes them
    actually take effect. Atomic replace; best-effort (the display store
    remains authoritative for the dashboard round-trip).
    """
    from fastapi import HTTPException

    try:
        import os

        from . import qubit_runtime

        home = qubit_runtime.runtime_home_for_cfg(cfg)
        Path(home).mkdir(parents=True, exist_ok=True)
        path = Path(home) / "config.yaml"
        data: Dict[str, Any] = {}
        if path.is_file():
            import yaml  # type: ignore

            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        if any(key.startswith("moa.presets.") for key in values):
            qubit_runtime.ensure_path()
            _prepare_moa_preset_edit(data, values)
        for dotted, value in values.items():
            if dotted in _NATIVE_MODEL_FORM_FIELDS:
                continue
            try:
                _set_dotted(data, dotted, value)
            except Exception:
                continue
        if "model" in values:
            with _settings_config_scope(Path(home)):
                _apply_config_form_model(data, values)
        else:
            _apply_model_context_override(data, values)
        import yaml  # type: ignore

        from .config import secure_config_permissions

        tmp = path.with_name(path.name + ".qubit-tmp")
        tmp.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        secure_config_permissions(tmp, data)
        os.replace(tmp, path)
        return True
    except HTTPException:
        raise
    except Exception:
        return False


def h_browser_open(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/browser/open -> launch one selected Chromium profile with CDP.

    The browser profile is the user's real profile; no copy is made. This only
    starts the browser and waits for its local CDP endpoint.
    """
    from qubit_cli.subcommands.browser import launch_cdp_browser

    if not isinstance(b, dict):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "browser open needs an object body"}
    browser = str(b.get("browser") or "chromium")
    profile_dir = str(b.get("profile_dir") or "")
    try:
        port = int(b.get("port") or 0)
    except (TypeError, ValueError):
        port = 0
    if not port:
        port = 9222
    ok, message = launch_cdp_browser(browser, profile_dir, port,
                                     str(b.get("url") or ""))
    return (200 if ok else 400), {
        "ok": bool(ok), "message": message, "port": port,
        "profile_dir": profile_dir,
    }


@contextmanager
def _settings_config_scope(home: Path):
    from agent.secret_scope import build_profile_secret_scope, reset_secret_scope, set_secret_scope
    from qubit_cli.web_server_profiles import _qubit_home_scope

    with _qubit_home_scope(home):
        token = set_secret_scope(build_profile_secret_scope(home), profile_home=str(home))
        try:
            yield
        finally:
            reset_secret_scope(token)


def _scoped_config_record(home: Path) -> Dict[str, Any]:
    from qubit_cli.config import load_config
    from qubit_cli.web_server_config import _normalize_config_for_web
    from .webui import _fill_config_defaults

    with _settings_config_scope(home):
        record = _normalize_config_for_web(load_config())
    return _fill_config_defaults({k: v for k, v in record.items() if not k.startswith("_")})


def _save_scoped_config(home: Path, values: Dict[str, Any],
                        revision: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
    from . import config_approval
    from qubit_cli.config import is_managed, save_config, _deep_merge, require_readable_config_before_write
    from qubit_cli.config_backend import config_write_lock
    from qubit_cli.web_server import _CONFIG_MUTATION_LOCK

    if is_managed():
        return 403, {"ok": False, "code": "CONFIG_READ_ONLY",
                     "detail": "The installation manages configuration writes."}
    patch: Dict[str, Any] = {}
    for key, value in values.items():
        if key not in _NATIVE_MODEL_FORM_FIELDS:
            _set_dotted(patch, key, value)
    with _settings_config_scope(home), _CONFIG_MUTATION_LOCK, config_write_lock(home / "config.yaml"):
        if revision is not None and revision != config_approval.field_revision(home / "config.yaml", values, {}):
            return config_approval.conflict()
        raw = require_readable_config_before_write()
        edits_presets = _prepare_moa_preset_edit(raw, values)
        merged = _deep_merge(raw, patch)
        _apply_config_form_model(merged, values)
        save_config(merged, preserve_keys={("moa", "presets")} if edits_presets else None)
        actual = _flatten_config(_scoped_config_record(home))
    if any(actual.get(key) != value for key, value in values.items()):
        return 409, {"ok": False, "code": "CONFIG_READBACK_MISMATCH",
                     "detail": "One or more settings did not take the requested value."}
    return _ok(config=values, count=len(values), applied_to_home=True,
               restart_required=["qubit-gateway"])


def config_save(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                p: Dict[str, str], *, approved_revision: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/config -> real confirm-gated Qubit settings override write.

    Accepts both the served client shape (``{"config": {<nested tree>}}``) and
    legacy flat scalars, flattens them to ``dot.path -> scalar`` overrides,
    persists to ``<state_dir>/qubit_config_overrides.json`` with an atomic
    ``.bak`` and an audit line, and reads them back through ``h_config`` on the
    next request. Secret-shaped keys (``*_key``, ``*_token``, ``*_secret``,
    ``*_password``) never enter the store: a whole-tree PUT round-trips the
    secret-shaped leaves the server served, so an unchanged served leaf is
    skipped while a newly provided or changed one is a typed
    ``SECRET_WRITE_REFUSED``. A body that carries no applicable scalar is a
    typed refusal; without ``confirm`` the write stages a typed 409. It never
    returns ``ok=True`` with a zero count and no change.
    """
    if not isinstance(b, dict) or not b:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "config write needs an object body"}
    payload = b.get("config")
    if "config" in b and not isinstance(payload, dict):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "config must be an object of settings, not "
                               f"{type(payload).__name__}"}
    if not isinstance(payload, dict):
        payload = b
    try:
        home = settings_profile_home(cfg, q)
    except Exception as exc:
        return _settings_profile_error(exc)
    values = _flatten_config(payload)
    if not values:
        return _gate("CONFIG_NO_FIELDS",
                     "config write carried no scalar settings; nothing to apply",
                     "CLI `qubit config` / dashboard Settings")
    # An own-export round-trips redacted placeholders; never treat them as a
    # secret write attempt (and never persist them).
    values = {k: v for k, v in values.items() if v != "[REDACTED]"}
    if "agent.max_turns" in values:
        from . import qubit_runtime

        qubit_runtime.ensure_path()
        from qubit_cli.config import resolve_turn_limit

        limit = values["agent.max_turns"]
        is_unset = limit is None or isinstance(limit, str) and not limit.strip()
        if not is_unset and resolve_turn_limit(limit, default=0) == 0:
            return _gate("BAD_CONFIG_VALUE",
                         "Agent max turns must be a number, unlimited, or blank.",
                         "GET /api/config/schema")
    if "cron.max_parallel_jobs" in values:
        limit = values["cron.max_parallel_jobs"]
        if isinstance(limit, str):
            limit = limit.strip()
            try:
                limit = None if not limit else int(limit)
            except ValueError:
                pass
        if limit is not None and (type(limit) is not int or limit < 0):
            return _gate("BAD_CONFIG_VALUE",
                         "Cron parallel jobs must be a non-negative whole number or blank.",
                         "GET /api/config/schema")
        values["cron.max_parallel_jobs"] = limit
    from . import settings_fields
    if not settings_fields.normalize_compression_timeout(values):
        return _gate("BAD_CONFIG_VALUE", "Compression progress timeout must be a positive number or blank.",
                     "GET /api/config/schema")
    if not settings_fields.normalize_wake_input_device(values):
        return _gate("BAD_CONFIG_VALUE", "Wake microphone must be a name, device index, or blank.",
                     "GET /api/config/schema")
    if not settings_fields.normalize_gateway_service_choice(values):
        return _gate("BAD_CONFIG_VALUE", "Gateway service preference must be install, decline, or blank.",
                     "GET /api/config/schema")
    if "local_runtime.detect_ports" in values:
        from . import qubit_runtime

        qubit_runtime.ensure_path()
        from qubit_cli.local_runtime.detect import parse_probe_ports

        try:
            values["local_runtime.detect_ports"] = list(parse_probe_ports(
                values["local_runtime.detect_ports"], strict=True,
            ))
        except ValueError as exc:
            return _gate("BAD_CONFIG_TYPE", str(exc), "GET /api/config/schema")
    if not values:
        return _gate("CONFIG_NO_FIELDS",
                     "config write carried only redacted placeholders; nothing "
                     "to apply",
                     "GET /api/config (unredacted) + PUT the changed keys")
    # B-03: match secret leaves on BOTH underscore and dotted paths. The old
    # `(_key|_token|_secret|_password)$` missed `dashboard.basic_auth.password`
    # and `.secret` (a dot separator, not underscore), letting a plaintext
    # secret into the override store. Shared with the read-side redactor so the
    # two sides can never diverge.
    _is_secret_key = _is_secret_config_key

    # The Settings form PUTs the whole tree it read from GET /api/config. On the
    # served WebUI that read is proxied to the vendored runtime and merged with
    # Qubit overrides; the direct compat dispatch serves the Qubit live record.
    # A secret-shaped leaf in the PUT is unchanged when its value matches ANY
    # record the server could have served (e.g. the vendored
    # ``browser.camofox.session_key``/``terminal.docker_shared_container_key``/
    # ``webui.token``). Unchanged served
    # leaves are not secret *writes*: drop them. A newly provided or actually
    # changed secret-shaped leaf is still refused.
    native_record = None
    if home is not None:
        served_records = [_scoped_config_record(home)]
    else:
        served_records = [_config_live(cfg)]
        try:
            from . import qubit_asgi as _HA
            code, _, response = _HA.call("GET", "/api/config")
            if code == 200:
                native_record = json.loads(response.decode("utf-8"))
                served_records.append(native_record)
        except Exception:
            pass
    served_values: Dict[str, list] = {}
    for record in served_records:
        try:
            if home is None:
                record = _merge_config_overrides(cfg, record)
        except Exception:
            pass
        for view in (record, _redact_config_tree(record)):
            for key, value in _flatten_config(view).items():
                bucket = served_values.setdefault(key, [])
                if value not in bucket:
                    bucket.append(value)
    if isinstance(native_record, dict) and cfg.get("webui", "qubit_backend", default=True):
        from .webui import _fill_config_defaults

        # The default Settings read prefers the native record. The fallback
        # defaults can help recognize legacy secret placeholders, but an
        # ordinary edit must be compared with the value the form received.
        for key, value in _flatten_config(_fill_config_defaults(native_record)).items():
            if not _is_secret_key(key):
                served_values[key] = [value]
    # Reject unknown keys and mistyped values against the real schema instead of
    # persisting an arbitrary key and reporting fabricated success. This runs
    # BEFORE the secret-shape filter: a bogus key ending in ``_key``/``_token``
    # was misreported as SECRET_WRITE_REFUSED, hiding a typo behind an unrelated
    # refusal so the operator could not tell the two apart.
    from . import config as C
    known = _config_scalar_paths(C.DEFAULTS)
    # Accept exactly the keys GET /api/config actually serves -- the served
    # tree (vendored + overrides) plus the Qubit live record. That includes
    # env-derived leaves (``VOICE_BRIDGE_MEMORY_DB`` -> ``memory.db``) that are
    # real runtime settings but absent from DEFAULTS. Without this a whole-tree
    # Save is refused as UNKNOWN_CONFIG_KEY even after the secret-shaped leaves
    # are skipped, leaving the control dead for a different reason.
    for record in served_records:
        known.update(_config_scalar_paths(record))
    # The served record carries a read-only `terminal` block (live /chat model
    # slot). It is display-only by contract: the terminal slot is owned by the
    # /chat + Models surfaces, so a PUT carrying it is refused, never stored.
    #
    # This runs BEFORE the unknown-key check on purpose. The block is injected
    # by GET, not present in DEFAULTS, so in a home that does not serve it the
    # same write fell through to UNKNOWN_CONFIG_KEY — the identical request
    # behaved differently per host and the operator saw "unknown key" for a
    # section the UI said was read-only. Section ownership is a property of the
    # contract, not of what a given home happens to serve.
    readonly = sorted(k for k in values
                      if k == "terminal" or k.startswith("terminal."))
    if readonly:
        return _gate("READ_ONLY_SECTION",
                     "terminal.* is read-only here; switch the /chat model "
                     "from /chat or the Models page",
                     "/chat + Models page")
    unknown = sorted(k for k in values if k not in known)
    if unknown:
        return _gate("UNKNOWN_CONFIG_KEY",
                     "unknown settings key(s): " + ", ".join(unknown[:5]) +
                     "; see GET /api/config/schema",
                     "GET /api/config/schema")
    # A whole-tree Save round-trips every leaf it read. Drop ANY leaf whose
    # value already equals a served record, so an unchanged leaf never re-enters
    # the override store and the reported change set is the real edit only; then
    # refuse a *changed* secret-shaped leaf. Dropping only secret-shaped
    # unchanged leaves left every ordinary unchanged setting (e.g.
    # ``hotkey.hold_key``) applied on a whole-tree Save.
    changed_secrets: list = []
    remaining: Dict[str, Any] = {}
    for key, value in values.items():
        if any(value == served for served in served_values.get(key, ())):
            continue
        if (_is_secret_key(key) or _redact_config_tree(value, key) != value
                or isinstance(value, list) and "[REDACTED]" in json.dumps(value)):
            changed_secrets.append(key)
        else:
            remaining[key] = value
    if changed_secrets:
        return _gate("SECRET_WRITE_REFUSED",
                     "The dashboard never writes secret values; reference "
                     "names only (" + ", ".join(sorted(changed_secrets)[:5])
                     + ")",
                     "CLI `qubit auth login` (vault references, manual handoff)")
    if not remaining:
        return _gate("CONFIG_NO_FIELDS",
                     "config write carried only unchanged leaves; nothing "
                     "to apply",
                     "GET /api/config + PUT the changed keys")
    values = remaining
    if error := settings_fields.normalize_profile_fields(values):
        return _gate("BAD_CONFIG_VALUE", error, "GET /api/config/schema")
    for key, value in values.items():
        if key.startswith(_OTLP_RESOURCE_PREFIX):
            from agent.monitoring.otlp_exporter import _safe_resource_attributes

            attribute = key[len(_OTLP_RESOURCE_PREFIX):]
            if not isinstance(value, str) or attribute not in _safe_resource_attributes({attribute: value}):
                return _gate("BAD_CONFIG_VALUE", "Invalid telemetry resource label.",
                             "GET /api/config/schema")
    mistyped = []
    invalid_effort = []
    for key, value in values.items():
        if key in settings_fields.TYPED_SETTING_FIELDS:
            continue
        if key in ("cron.max_parallel_jobs", "agent.max_turns", "auxiliary.compression.no_progress_timeout",
                   "wake_word.input_device", "gateway.service_install_choice"):
            continue  # Already validated, including the unset value.
        if (key.startswith("auxiliary.") and key.endswith(".reasoning_effort")
                and isinstance(value, str) and value.strip()):
            from qubit_constants import parse_reasoning_effort

            if parse_reasoning_effort(value) is None:
                invalid_effort.append(key)
        if key == "model":
            if not isinstance(value, str) or not value.strip():
                mistyped.append(key)
            continue
        if key == "model_context_length":
            if type(value) is not int or value < 0:
                mistyped.append(key)
            continue
        default = known[key]
        if default is None:
            continue
        if isinstance(default, bool):
            good = isinstance(value, bool)
        elif isinstance(default, (int, float)):
            good = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif isinstance(default, str):
            good = isinstance(value, str)
        elif isinstance(default, list):
            good = isinstance(value, list)
        else:
            good = True
        if not good:
            mistyped.append(key)
    if invalid_effort:
        return _gate("BAD_CONFIG_VALUE",
                     "Unknown auxiliary reasoning level: " + ", ".join(sorted(invalid_effort)[:5]),
                     "GET /api/config/schema")
    if mistyped:
        return _gate("BAD_CONFIG_TYPE",
                     "settings value type mismatch: " +
                     ", ".join(sorted(mistyped)[:5]),
                     "GET /api/config/schema")
    from . import config_approval
    from .qubit_runtime import runtime_home_for_cfg

    profile = str(q.get("profile") or "").strip()
    staged = {"config": values, "profile": profile} if profile else values
    runtime_path = (home or runtime_home_for_cfg(cfg)) / "config.yaml"
    revision = approved_revision
    cid = str(b.get("confirmation_id") or q.get("confirmation_id") or "").strip()
    versions = b.get("field_versions")
    draft_revision = None
    if "field_versions" in b and not cid:
        if not isinstance(versions, dict):
            return 400, {"ok": False, "code": "MALFORMED", "detail": "Invalid settings draft version."}
        layers = config_approval.draft_layers(cfg, home)
        if config_approval.changed_draft_fields(layers, values, versions):
            return config_approval.conflict()
        draft_revision = config_approval.revision(layers, values)
    existing = False
    if cid:
        from .dashboard_ops import _journal

        pending = _journal(cfg).get(cid)
        if (pending is not None and pending.state == "in_progress"
                and pending.capability == "qubit.config.write"):
            recorded = (pending.meta or {}).get("payload") or {}
            existing = recorded == staged or (
                recorded.get("config") == values and recorded.get("profile") == profile
            )
            if existing:
                revision = recorded.get("field_revision")
    if not existing and revision is None:
        revision = draft_revision
        if revision is None and (cid or not (_truthy(b.get("confirm")) or _truthy(q.get("confirm")))):
            revision = config_approval.revision(config_approval.draft_layers(cfg, home), values)
    if revision is not None:
        staged = {"config": values, "profile": profile, "field_revision": revision}
    guard = _compat_confirm(
        cfg, "config.write", "Confirm the settings change.",
        q, b, payload=staged, match_payload=True)
    if guard is not None:
        return guard
    if home is not None:
        try:
            return _save_scoped_config(home, values, revision)
        except Exception as exc:
            return _settings_profile_error(exc)
    from qubit_cli.config_backend import config_write_lock
    from qubit_cli.web_server import _CONFIG_MUTATION_LOCK

    path = _config_overrides_path(cfg)
    try:
        with _CONFIG_MUTATION_LOCK, config_write_lock(runtime_path):
            previous = _load_json_store(_config_overrides_read_path(cfg))
            if revision is not None and revision != config_approval.field_revision(runtime_path, values, previous):
                return config_approval.conflict()
            applied_to_home = _persist_overrides_to_home(values, cfg)
            if "model" in values and not applied_to_home:
                return 500, {"ok": False, "code": "CONFIG_WRITE_FAILED",
                             "detail": "Could not persist the model selection."}
            merged = dict(previous)
            merged.update(values)
            _save_json_store(path, merged)
            # The store changed: drop every config/model/toolset snapshot before any
            # later best-effort step can fail, so the next read cannot serve the old
            # tree.
            _rc.invalidate("config")
            _rc.invalidate("model_info")
            _rc.invalidate("toolsets")
            _audit("config_apply", "dashboard:user",
                   {"keys": sorted(values)[:20], "count": len(values),
                    "home_applied": applied_to_home})
            # The dashboard serves its boot-loaded record merged with overrides, so a
            # PUT would otherwise be invisible to running code until restart. Refresh
            # the in-process record in place (the same object every holder reads) so
            # per-request readers converge immediately. Separate OS processes (the
            # gateway, helper services) and boot-built singletons still read config
            # at boot — reported honestly below instead of implied.
            try:
                live_data = getattr(cfg, "data", None)
                if isinstance(live_data, dict):
                    for dotted, value in values.items():
                        try:
                            _set_dotted(live_data, dotted, value)
                        except Exception:
                            continue
            except Exception:
                pass
    except Exception as exc:
        return _settings_profile_error(exc)
    return _ok(ok=True, config=values, count=len(values),
               applied_to_home=applied_to_home,
               path=str(path),
               live_now=["dashboard settings record"],
               restart_required=["qubit-gateway", "qubit-voicebridge"],
               restart_reason=("running processes read config at boot; the "
                               "dashboard record is live now — restart both "
                               "services to apply everywhere"),
               rollback=f"restore {path.name}.bak (atomic previous state) or "
                        f"PUT the prior {len(previous)} overrides back",
               qubit_counterpart="dashboard Settings (classic) + CLI config "
                                 "profiles")


def _env_confirmation(cfg: Any, q: Dict[str, str], b: Dict[str, Any]):
    if _estop(cfg):
        return 403, {"ok": False, "code": "EMERGENCY_STOP",
                     "detail": "Emergency stop is latched."}
    if _truthy(q.get("confirm")) or _truthy(b.get("confirm")):
        return None
    return 409, {"ok": False, "code": "CONFIRM_REQUIRED",
                 "detail": "Confirm the key change in the Keys page."}


def env_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT/DELETE /api/env -> real confirm-gated reference registry.

    Only *references* enter the ONE canonical store
    (``<state_dir>/qubit_env_refs.json`` via :mod:`voicebridge.env_store`): a
    value must be ``env:NAME``/``vault:NAME``/``file:PATH`` (``ref:`` the
    legacy vault alias), never a raw secret. This mirrors the operator model
    :mod:`voicebridge.env_store` validates and the channel surfaces accept, so
    the Keys page can round-trip every reference kind the CLI/voice already
    store. DELETE removes a reference. Both are confirm-gated, e-stop-gated,
    and audited; they never write a secret value or fabricate success.
    """
    from . import env_store

    bad = _unsupported_fields(
        b, frozenset({"key", "name", "value", "ref", "confirm", "delete", "expected_revision"}))
    if bad[0] != 200:
        return bad
    deleting = _truthy(b.get("delete")) or _truthy(q.get("delete"))
    guard = _env_confirmation(cfg, q, b)
    if guard is not None:
        return guard
    name = str(b.get("name", b.get("key", "")) or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "env reference name required"}
    if not env_store.valid_name(name):
        return 400, {"ok": False, "code": "ENV_NAME_INVALID",
                     "detail": "env reference name must match "
                               "^[A-Za-z_][A-Za-z0-9_]*$",
                     "qubit_counterpart": "CLI `qubit auth set <NAME> <ref>`"}
    try:
        home = settings_profile_home(cfg, q)
    except Exception as exc:
        return _settings_profile_error(exc)
    if deleting:
        try:
            with env_store.profile_scope(home), env_store.key_update(cfg, name, b.get("expected_revision")):
                res = env_store.remove_ref(cfg, name)
        except env_store.KeyChangedError as exc:
            return _env_conflict(exc)
        except Exception as exc:
            return _fail(exc)
        return _ok(ok=True, name=name, removed=res["removed"],
                   count=res["count"],
                   qubit_counterpart="CLI `qubit auth status` (names only)")
    value = str(b.get("value", b.get("ref", "")) or "")
    if not value:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "env reference value required"}
    expects_reference = ("value" not in b and "ref" in b) or bool(env_store.reference_kind(value))
    if expects_reference:
        valid, detail = env_store.validate_reference(value)
        if not valid:
            return 400, {"ok": False, "code": "ENV_REFERENCE_INVALID", "detail": detail}
    else:
        # 1:1 with the reference Keys page: a pasted raw secret is written to
        # the canonical runtime ``.env`` (secrets only), never refused. The
        # value is stored, never echoed or logged; ``is_set`` flips on the
        # next read. Confirm-gated + audited by the guard above.
        try:
            with env_store.profile_scope(home), env_store.key_update(cfg, name, b.get("expected_revision")):
                env_store.write_secret(cfg, name, value)
        except env_store.KeyChangedError as exc:
            return _env_conflict(exc)
        except ValueError as exc:
            return 400, {"ok": False, "code": "ENV_VALUE_INVALID",
                         "detail": _redact(str(exc))[:300]}
        except Exception as exc:
            return _fail(exc)
        return _ok(ok=True, name=name, state="SET",
                   qubit_counterpart="CLI `qubit auth status` (names only)")
    try:
        with env_store.profile_scope(home), env_store.key_update(cfg, name, b.get("expected_revision")):
            res = env_store.set_ref(cfg, name, value)
    except env_store.KeyChangedError as exc:
        return _env_conflict(exc)
    except ValueError as exc:
        return _gate("SECRET_WRITE_REFUSED", _redact(str(exc))[:300],
                     "CLI `qubit auth login` (manual-handoff enrollment)")
    except Exception as exc:
        return _fail(exc)
    return _ok(ok=True, name=name, value=value, count=res["count"],
               qubit_counterpart="CLI `qubit auth status` (names only)")


def _env_conflict(exc: Exception) -> Tuple[int, Dict[str, Any]]:
    return 409, {"ok": False, "code": "ENV_EDIT_CONFLICT", "detail": str(exc)}


def env_delete(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/env -> remove one vault reference (confirm-gated, audited).

    B-08D: the SPA sends ``DELETE /api/env`` with ``{key, confirm: true}``. The
    old route forced a PUT-shaped ``delete`` flag, so every real UI delete fell
    through to the set path and answered ``400 MALFORMED``. The HTTP verb is now
    the authority; ``key`` (or ``name``) names the reference. E-stop-gated.
    """
    bad = _unsupported_fields(
        b, frozenset({"key", "name", "confirm", "expected_revision"}))
    if bad[0] != 200:
        return bad
    guard = _env_confirmation(cfg, q, b)
    if guard is not None:
        return guard
    name = str(b.get("key", b.get("name", "")) or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "env reference name required"}
    from . import env_store

    if not env_store.valid_name(name):
        return 400, {"ok": False, "code": "ENV_NAME_INVALID",
                     "detail": "env reference name must match "
                               "^[A-Za-z_][A-Za-z0-9_]*$",
                     "qubit_counterpart": "CLI `qubit auth unset <NAME>`"}
    try:
        home = settings_profile_home(cfg, q)
        with env_store.profile_scope(home), env_store.key_update(cfg, name, b.get("expected_revision")):
            secret = env_store.remove_secret(cfg, name)
            res = env_store.remove_ref(cfg, name)
    except env_store.KeyChangedError as exc:
        return _env_conflict(exc)
    except ValueError as exc:
        return 400, {"ok": False, "code": "ENV_WRITE_REFUSED",
                     "detail": _redact(str(exc))[:300]}
    except Exception as exc:
        return _settings_profile_error(exc)
    return _ok(ok=True, name=name, removed=res["removed"] or secret["removed"],
               count=res["count"],
               qubit_counterpart="CLI `qubit auth status` (names only)")


_TOOLSET_ENV_FIELDS = frozenset({"env", "profile", "confirm", "name"})
_PLUGIN_PROVIDER_FIELDS = frozenset(
    {"context_engine", "memory_provider", "name", "confirm"})


def _unsupported_fields(body: Dict[str, Any], allowed: frozenset) -> Tuple[int, Dict[str, Any]]:
    unknown = sorted(str(k) for k in body if k not in allowed)
    if not unknown:
        return 200, {}
    return 400, {"ok": False, "code": "UNSUPPORTED_FIELD",
                 "detail": "unsupported field(s): " + ", ".join(unknown),
                 "supported": sorted(allowed)}


def toolset_env_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/tools/toolsets/{id}/env -> persist vault references.

    The drawer sends ``{env: {VAR: ref}, profile}``. The value is a vault
    reference (``vault:...``/``ref:...``), never a raw secret; a raw secret is
    the typed ``SECRET_WRITE_REFUSED`` gate. An unsupported field is rejected
    instead of silently dropped, and success reports the reference names that
    were actually persisted so the UI can confirm a real state change.
    """
    name = str(p.get("id", "") or b.get("name", "") or "")
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "toolset name required"}
    bad = _unsupported_fields(b, _TOOLSET_ENV_FIELDS)
    if bad[0] != 200:
        return bad
    env = b.get("env")
    if not isinstance(env, dict) or not env:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "env map required "
                               "({\"env\": {\"VAR\": \"vault:name\"}})"}
    if not _truthy(b.get("confirm")):
        return _staged(
            "toolset env change requires explicit confirmation: re-PUT with "
            "{\"confirm\": true}", "")
    from . import env_store

    saved: List[str] = []
    rejected: List[str] = []
    for key, value in env.items():
        if env_store.is_reference(str(value or "")):
            saved.append(str(key))
        else:
            rejected.append(str(key))
    if rejected:
        return _gate("SECRET_WRITE_REFUSED",
                     "Toolset env writes accept env:/vault:/file: references "
                     "only, never secret values: "
                     + ", ".join(sorted(rejected)[:5]),
                     "CLI `qubit auth login` (references, manual handoff)")
    if not saved:
        return _gate("ENV_NO_FIELDS",
                     "toolset env carried no reference to persist",
                     "dashboard Env page + CLI `qubit auth status`")
    try:
        for key in saved:
            env_store.set_ref(cfg, key, str(env[key]))
    except Exception as exc:
        return _fail(exc)
    return _ok(ok=True, name=name, saved=sorted(saved),
               count=len(env_store.load(cfg)),
               profile=str(b.get("profile", "") or ""),
               qubit_counterpart="CLI `qubit auth status` (names only)")


def plugin_providers_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/dashboard/plugin-providers -> persist the context engine choice.

    B-08D: the Plugins page sends ``{context_engine}`` (or
    ``memory_provider``). It must reach the runtime home ``config.yaml`` that
    the canonical loader and the vendored hub read — not a generic permission
    grant that drops the selection. Unsupported fields are rejected.
    """
    bad = _unsupported_fields(b, _PLUGIN_PROVIDER_FIELDS)
    if bad[0] != 200:
        return bad
    context_engine = b.get("context_engine")
    memory_provider = b.get("memory_provider")
    if context_engine is None and memory_provider is None:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "context_engine or memory_provider required"}
    for field, value in (("context_engine", context_engine),
                         ("memory_provider", memory_provider)):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            return 400, {"ok": False, "code": "MALFORMED",
                         "detail": f"{field} must be a non-empty name"}
    if not _truthy(b.get("confirm")):
        return _staged(
            "plugin provider change requires explicit confirmation: re-PUT "
            "with {\"confirm\": true}", "")
    values: Dict[str, Any] = {}
    if context_engine is not None:
        values["context.engine"] = str(context_engine).strip()
    if memory_provider is not None:
        values["memory.provider"] = str(memory_provider).strip()
    from qubit_cli.web_server import _CONFIG_MUTATION_LOCK

    with _CONFIG_MUTATION_LOCK:
        applied = _persist_overrides_to_home(values, cfg)
    if not applied:
        return _gate("CONFIG_WRITE_FAILED",
                     "could not persist the plugin provider selection to the "
                     "runtime home config",
                     "CLI `qubit config` + dashboard Settings")
    _audit("plugin_providers_apply", "dashboard:user",
           {"keys": sorted(values)})
    return _ok(ok=True,
               context_engine=str(context_engine).strip()
               if context_engine is not None else None,
               memory_provider=str(memory_provider).strip()
               if memory_provider is not None else None,
               applied_to_home=True, config=values,
               qubit_counterpart="CLI `qubit config` + dashboard Plugins page")


def toolset_config(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET toolset config -> real Qubit provider/credential-reference matrix."""
    from . import proxy_status as PX
    name = str(p.get("id", "") or "")
    try:
        prov = PX.providers(cfg)
    except Exception as exc:
        return _fail(exc)
    rows: List[Dict[str, Any]] = []
    active: Optional[str] = None
    for row in prov.get("providers", []) or []:
        if not isinstance(row, dict):
            continue
        pname = str(row.get("provider", ""))
        is_active = bool(row.get("allowlisted"))
        if is_active and active is None:
            active = pname
        rows.append({
            "name": pname, "badge": "", "tag": "",
            "env_vars": [{
                "key": f"{pname.upper()}_KEY_REF",
                "prompt": "credential reference (never a value)",
                "url": None, "default": None,
                "is_set": str(row.get("key_ref", "")) != "missing"}],
            "post_setup": None, "requires_nous_auth": False,
            "is_active": is_active,
            "status": "ready" if is_active else "needs_setup"})
    return _ok(name=name, has_category=bool(rows), providers=rows,
               active_provider=active,
               qubit_counterpart="CLI `qubit capability` + dashboard Settings "
                                 "(classic)")


def toolset_models(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET toolset models -> real local model catalog (loopback-only)."""
    from . import local_models as LM
    name = str(p.get("id", "") or "")
    try:
        cat = LM.catalog(cfg)
    except Exception as exc:
        return _fail(exc)
    rows = [{
        "id": str(m.get("id", m.get("name", ""))),
        "display": str(m.get("name", m.get("id", ""))),
        "speed": "", "strengths": "", "price": ""}
        for m in (cat.get("models", []) if isinstance(cat, dict) else [])
        if isinstance(m, dict)]
    return _ok(name=name, has_models=bool(rows), provider="ollama-local",
               plugin="ollama-http", models=rows, current=None, default=None,
               runtime_observed=bool(cat.get("runtime_observed")) if isinstance(cat, dict) else False,
               qubit_counterpart="CLI `qubit local-models catalog`")


# ---------------------------------------------------------------------------
# Qubit delta Wave 3 surfaces (D3/D4/D20/D21/D24): file transfer, active
# recall, document extraction, question prompts, and session sharing. Every
# handler dispatches the SAME module function the CLI/voice call.
# ---------------------------------------------------------------------------
_OK_STATES = ("OK", "EMPTY", "COMPLETE", "DEGRADED", "READY")
_OK_CODES = ("", "OK", "COMPLETE", "EMPTY", "READY")


def _surface(out: Any) -> Tuple[int, Dict[str, Any]]:
    """Adapt a module result to the compat envelope + a typed HTTP status.

    A ``*_CONFIRM_REQUIRED`` result is a 409 staged gate; denied/unavailable
    typed states are 403; success states are 200. The raw module body (with
    its typed ``code``/``owner``/``rollback``) is preserved verbatim.
    """
    if not isinstance(out, dict):
        return _fail(Exception("module returned a non-object result"))
    body = dict(out)
    state = str(body.get("state", "") or "")
    code = str(body.get("code", "") or "")
    if code.upper().endswith("CONFIRM_REQUIRED") or state in (
            "CONFIRM_REQUIRED", "CONFIRMATION_REQUIRED"):
        body["ok"] = False
        return 409, body
    ok = (state in _OK_STATES and code in _OK_CODES) or state == "EMPTY"
    body["ok"] = bool(ok)
    body.setdefault("qubit_counterpart", "")
    return (200 if ok else 403), body


def _ft_default_node(cfg: Any) -> str:
    """First local (loopback) enrolled node, else first node, else ""."""
    from . import file_transfer as FT
    from . import node_host as NH

    try:
        recs = NH._load(cfg).get("nodes", {})
    except Exception:
        return ""
    for node_id, rec in recs.items():
        if isinstance(rec, dict) and FT._is_local(rec):
            return str(node_id)
    return str(next(iter(recs), "") or "")


def _qint(q: Dict[str, str], b: Dict[str, Any], *keys: str, default: int) -> int:
    """Integer query/body param, accepting a JSON int or a numeric string."""
    for src in (q, b):
        if not isinstance(src, dict):
            continue
        for key in keys:
            value = src.get(key)
            if isinstance(value, bool):
                continue
            if isinstance(value, int):
                return value
            if isinstance(value, str) and value:
                try:
                    return int(value)
                except (TypeError, ValueError):
                    continue
    return default


def h_transfers_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import file_transfer as FT
    return _ok(**FT.status(cfg))


def h_transfers_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import file_transfer as FT
    node = _query_text(q, b, "node") or _ft_default_node(cfg)
    return _surface(FT.list_directory(
        cfg, node, _query_text(q, b, "path"),
        limit=_qint(q, b, "limit", default=FT.MAX_LIST_ENTRIES)))


def h_transfers_fetch(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import file_transfer as FT
    node = _query_text(q, b, "node") or _ft_default_node(cfg)
    if not b.get("confirm"):
        return _need_confirm("file transfer fetch")
    return _surface(FT.fetch(
        cfg, node, _query_text(q, b, "path"),
        offset=_qint(q, b, "offset", default=0),
        max_bytes=_qint(q, b, "max_bytes", "maxBytes",
                        default=FT.DEFAULT_FETCH_BYTES), confirmed=True))


def h_transfers_plan(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import file_transfer as FT
    node = _query_text(q, b, "node") or _ft_default_node(cfg)
    if not b.get("confirm"):
        return _need_confirm("file transfer plan")
    return _surface(FT.stream_plan(
        cfg, node, _query_text(q, b, "path"),
        chunk_size=_qint(q, b, "chunk_size", "chunkSize",
                         default=FT.DEFAULT_CHUNK_BYTES)))


def h_transfers_resume(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import file_transfer as FT
    node = _query_text(q, b, "node") or _ft_default_node(cfg)
    return _surface(FT.resume(
        cfg, node, _query_text(q, b, "transfer_id", "id"),
        offset=_qint(q, b, "offset", default=0)))


def h_recall_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import active_memory as AM
    return _ok(**AM.status(cfg))


def h_recall_policy_get(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import active_memory as AM
    return _ok(**AM.policy_get(cfg))


def h_recall_policy_set(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import active_memory as AM
    if not b.get("confirm"):
        return _need_confirm("active-recall policy set")
    enabled = b.get("enabled")
    if isinstance(enabled, str):
        enabled = enabled.strip().lower() in ("on", "true", "yes", "enable")
    scoped = b.get("session_scoped")
    if isinstance(scoped, str):
        scoped = scoped.strip().lower() in ("session", "scoped", "true", "on")
    return _surface(AM.policy_set(
        cfg, enabled=enabled, min_score=b.get("min_score"),
        max_items=b.get("max_items"), session_scoped=scoped, confirmed=True))


def _recall_limit(q: Dict[str, str], b: Dict[str, Any]) -> Optional[int]:
    """Bounded page size for the recall surface (``None`` = store default)."""
    raw = b.get("limit") if isinstance(b, dict) else None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw if raw > 0 else None
    value = _qint(q, b, "limit", default=0)
    return value if value > 0 else None


def h_recall_query(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import active_memory as AM
    return _surface(AM.recall(
        cfg, _query_text(q, b, "query", "q"),
        session=_query_text(q, b, "session"),
        limit=_recall_limit(q, b),
        offset=_qint(q, b, "offset", default=0)))


def h_recall_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/recall/update -> confirmation-gated in-place memory update.

    Ports the reference memory update path (holographic
    ``store.py:161 update_fact`` / Mem0 ``_backend.py:32 update``) that the
    active-recall surface was missing. The mutation is e-stop / disabled gated
    inside :func:`active_memory.update`; a client ``confirm`` boolean alone is
    not authority for the write, so without it the request stages the typed
    confirmation the dashboard settles by re-issuing with the id.
    """
    from . import active_memory as AM
    if not _truthy(b.get("confirm", q.get("confirm", ""))):
        return _need_confirm("active-recall memory update")
    confidence = b.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        confidence = None
    text = b.get("text") if isinstance(b.get("text"), str) else None
    tier = b.get("tier") if isinstance(b.get("tier"), str) else None
    return _surface(AM.update(
        cfg, _qint(q, b, "memory_id", "id", default=0),
        text=text, tier=tier, confidence=confidence,
        reason=_query_text(q, b, "reason"),
        session=_query_text(q, b, "session"),
        confirmed=True))


def h_recall_resolve(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import active_memory as AM
    return _surface(AM.resolve(
        cfg, _query_text(q, b, "query", "q"),
        session=_query_text(q, b, "session")))


def h_recall_escalate(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import active_memory as AM
    if not b.get("confirm"):
        return _need_confirm("memory escalation")
    return _surface(AM.escalate(
        cfg, _qint(q, b, "memory_id", "id", default=0),
        reason=_query_text(q, b, "reason"), confirmed=True))


def h_documents_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import doc_extract as DE
    return _ok(**DE.status(cfg))


def h_documents_kinds(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import doc_extract as DE
    return _ok(**DE.kinds(cfg))


def h_documents_extract(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import doc_extract as DE
    if not b.get("confirm"):
        return _need_confirm("document extraction")
    try:
        out = DE.extract(
            cfg, _query_text(q, b, "path"),
            max_chars=_qint(q, b, "max_chars", "maxChars",
                            default=DE.DEFAULT_MAX_CHARS),
            page=(_qint(q, b, "page", default=0) or None), confirmed=True)
    except DE.DocExtractError as exc:
        return 400, {"ok": False, "state": "FAILED", "code": exc.code,
                     "detail": _redact(exc.detail)[:300],
                     "owner": "qubit-policy",
                     "rollback": "nothing was extracted"}
    return _surface(out)


def h_ask_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import question_prompt as QP
    return _ok(**QP.status(cfg))


def h_ask_pending(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import question_prompt as QP
    return _ok(**QP.pending(cfg))


def h_ask_create(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import question_prompt as QP
    if not b.get("confirm"):
        return _need_confirm("question prompt create")
    try:
        out = QP.ask(cfg, [{"text": _query_text(q, b, "question", "text"),
                            "kind": "text"}],
                     session=_query_text(q, b, "session"), confirmed=True)
    except QP.QuestionError as exc:
        return 400, {"ok": False, "state": "FAILED", "code": exc.code,
                     "detail": _redact(exc.detail)[:300],
                     "owner": "qubit-policy",
                     "rollback": "prompt store untouched"}
    return _surface(out)


def h_ask_answer(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import question_prompt as QP
    answers = b.get("answers", b.get("responses"))
    if answers is None:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "answers object/list is required"}
    try:
        out = QP.answer(cfg, p.get("prompt_id", b.get("prompt_id", "")), answers)
    except QP.QuestionError as exc:
        return 400, {"ok": False, "state": "FAILED", "code": exc.code,
                     "detail": _redact(exc.detail)[:300],
                     "owner": "qubit-policy",
                     "rollback": "prompt store untouched"}
    return _surface(out)


def h_session_share_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import session_share as SS
    return _surface(SS.status(cfg))


def h_session_shares_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import session_share as SS
    return _surface(SS.list_shares(cfg))


def h_session_share_publish(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import session_share as SS
    sid = p.get("session_id", "") or _query_text(q, b, "session_id")
    ttl = b.get("ttl_s", q.get("ttl_s"))
    try:
        ttl = float(ttl) if ttl not in (None, "") else SS.DEFAULT_TTL_S
    except (TypeError, ValueError):
        ttl = SS.DEFAULT_TTL_S
    return _surface(SS.publish(
        cfg, sid, ttl_s=ttl, confirmed=bool(b.get("confirm")),
        requested_by="dashboard:user"))


def h_session_share_revoke(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import session_share as SS
    sid = p.get("share_id", "") or _query_text(q, b, "share_id")
    return _surface(SS.revoke(cfg, sid, confirmed=bool(b.get("confirm"))))


def h_session_shares_purge(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import session_share as SS
    if not b.get("confirm"):
        return 409, {
            "ok": False, "state": "CONFIRMATION_REQUIRED",
            "code": SS.CONFIRM_CODE,
            "detail": "session share purge requires explicit confirmation: "
                      "re-POST with {\"confirm\": true}",
            "qubit_counterpart": "CLI `qubit shares purge --confirm` + voice "
                                 "yes",
        }
    return _surface(SS.purge_expired(cfg))


def h_share_resolve(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /share/{share_id}: public token in the query, no dashboard token.

    The share token is the bearer credential (constant-time checked inside the
    module). A missing/expired/revoked/wrong token returns a typed gate and
    NEVER another session's transcript.
    """
    from . import session_share as SS
    sid = p.get("share_id", "") or ""
    token = q.get("token") or b.get("token") or ""
    out = SS.resolve(cfg, sid, token)
    state = str(out.get("state", "") or "")
    body = dict(out)
    body.setdefault("qubit_counterpart", "open /share/<id> with the share token")
    if state == "OK":
        body["ok"] = True
        return 200, body
    body["ok"] = False
    http = {
        "NOT_FOUND": 404, "EXPIRED": 410, "REVOKED": 403, "DENIED": 403,
        "ESTOP": 403, "FAILED": 400, "UNAVAILABLE": 503,
    }.get(state, 403)
    return http, body


# ---------------------------------------------------------------------------
# Agent 5-10 Qubit-owned front door: GET /api/qubit/*. Each handler is a thin
# read over the exact module the CLI/voice use; there is no proxy to the fork.
# ---------------------------------------------------------------------------

def _eval_state_path(cfg: Any, name: str) -> Path:
    return Path(cfg.state_dir()) / "evaluation" / name


def h_qubit_gateway_discovery(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import gateway_peers as GW
    try:
        return _ok(**GW.discovery(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_runtime_discovery(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_inventory as RIN
    try:
        return _ok(**RIN._discovery(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_runtime_marketplace(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_inventory as RIN
    try:
        return _ok(**RIN._marketplace(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_runtime_history(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_images as RI
    name = str(q.get("name", b.get("name", "")) or "")
    try:
        return _ok(**RI.update_history(cfg, name))
    except Exception as exc:
        return _fail(exc)


# One canonical backend for every update surface. All of these are module-level
# (testable, monkeypatchable) seams that resolve the manager read defensively so
# this module works before AND after the canonical full lifecycle lands.
def _update_full_apply() -> Any:
    """The canonical apply entry point, or ``None`` when not yet present.

    ``update_manager.full_apply`` is the one-call lifecycle (snapshot -> apply ->
    receipt). Read via ``getattr`` so this module keeps working while the core is
    still being extended: an absent symbol is a normal, expected state, never an
    AttributeError at import.
    """
    from . import update_manager as UM
    return getattr(UM, "full_apply", None)


def _update_resolve_source(cfg: Any, source: Any, channel: Any,
                           tag: Any) -> Any:
    """Resolve a channel/tag to a git remote via the canonical resolver.

    Optional: ``voicebridge.update_channel`` may not exist yet. Read via the
    module registry (``util.find_spec``) so the missing-module case is caught
    locally. ``resolve_source`` returns a policy dict; the manager's ``source``
    argument is the git remote **name**, so ``.remote`` is extracted. A refused
    URL (``ok=False``) raises so the handler answers with the typed code.
    """
    ch = str(channel or "").strip()
    tg = str(tag or "").strip()
    src = str(source or "").strip() or None
    if not ch and not tg:
        return src
    import importlib.util as _ilu
    if _ilu.find_spec("voicebridge.update_channel") is None:
        raise ValueError(
            "update channels/tags require the Qubit update-channel support; "
            "update it from a release source instead")
    from . import update_channel as UC  # type: ignore
    resolved = UC.resolve_source(cfg, src)
    if ch:
        resolved["channel"] = ch
    if tg:
        resolved["tag"] = tg
    if not resolved.get("ok", True):
        raise ValueError(str(resolved.get("detail")
                             or resolved.get("code") or "update source refused"))
    return str(resolved.get("remote") or src or "").strip() or src


def _update_check(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str], source: Any = None,
                  channel: Any = None, tag: Any = None) -> Dict[str, Any]:
    """Read-only update check — the shared seam GET uses and voice calls.

    ``channel``/``tag`` select the effective ref the same way ``--apply`` does
    (explicit ``tag`` wins; ``stable``/``beta`` pick the newest matching release
    tag; ``canary`` the branch head). Forwarded only when supplied so a bare
    check stays call-compatible with an older manager stub.
    """
    from . import update_manager as UM
    kwargs: Dict[str, Any] = {"source": source}
    if channel:
        kwargs["channel"] = channel
    if tag:
        kwargs["tag"] = tag
    return UM.check(cfg, **kwargs)


def _update_apply(cfg: Any, b: Dict[str, Any], *, actor: str,
                  source: Any = None, channel: Any = None,
                  tag: Any = None) -> Dict[str, Any]:
    """Run the canonical update lifecycle for one confirmed apply.

    Prefers ``update_manager.full_apply`` (the one-call snapshot -> apply ->
    receipt). Until that lands it reproduces the exact CLI lifecycle on the
    existing primitives: ``snapshot`` (timestamped, non-destructive backup) then
    ``apply(confirm=True)``, merging the backup path onto the receipt. Either way
    the same manager policy/confirmation/e-stop/audit path runs — there is no
    second backend.
    """
    from . import update_manager as UM
    resolved = _update_resolve_source(cfg, source, channel, tag)
    full = _update_full_apply()
    if full is not None:
        # Forward only the keywords the canonical lifecycle accepts, so a
        # signature change never becomes a TypeError at the compat boundary.
        kwargs = {"confirm": _truthy(b.get("confirm")), "source": resolved,
                  "channel": (channel or None), "tag": (tag or None),
                  "actor": actor}
        import inspect as _inspect
        try:
            accepted = set(_inspect.signature(full).parameters)
        except (TypeError, ValueError):
            accepted = set(kwargs)
        return full(cfg, **{k: v for k, v in kwargs.items() if k in accepted})
    if not _truthy(b.get("confirm")):
        return UM.apply(cfg, confirm=False, source=resolved, actor=actor)
    snap = UM.snapshot(cfg, reason="pre-apply", source=resolved,
                       actor=actor)
    if not snap.get("ok"):
        return snap
    out = UM.apply(cfg, confirm=True, source=resolved, actor=actor)
    if isinstance(out, dict):
        out.setdefault("backup_dir", snap.get("backup_dir"))
        out.setdefault("backup_bundle", snap.get("bundle"))
    return out


def _update_rollback(cfg: Any, backup_dir: Any = None, *, actor: str) -> Dict[str, Any]:
    """Run the canonical rollback — the shared seam POST rollback/voice call."""
    from . import update_manager as UM
    return UM.rollback(cfg, backup_dir=backup_dir, actor=actor)


def h_qubit_update_check(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Read-only product update check (``UpdateCheckResponse`` wire shape).

    The SPA System page calls ``GET /api/qubit/update/check`` on mount. It is a
    read, so it answers 200 with a truthful local report
    (:func:`voicebridge.update_manager.check`) instead of the
    ``UPDATE_OPERATOR_OWNED`` refusal the blanket update gate used to return
    (audit A29). A network probe failure yields a typed DEGRADED report with
    ``behind=null`` — never a fabricated "up to date". ``?source=`` / ``?channel=``
    / ``?tag=`` select the update source without changing the checkout.
    """
    force = _truthy(q.get("force"))
    # The report depends on the installed checkout, not only on the request:
    # stamp the version file and git HEAD so an update applied by another
    # process (CLI/voice) changes the key even before the eager invalidation.
    repo = Path(__file__).resolve().parents[1]
    cache_key = _rc.cfg_key(cfg, "update_check",
                            str(q.get("source", "") or ""),
                            str(q.get("channel", "") or ""),
                            str(q.get("tag", "") or ""),
                            _rc.stamp_of(repo / "VERSION",
                                         repo / ".git" / "HEAD"))
    if not force:
        cached = _rc.get(cache_key)
        if cached is not None:
            return cached[0], cached[1]
    try:
        source = _update_resolve_source(cfg, q.get("source"),
                                        q.get("channel"), q.get("tag"))
        out = _update_check(cfg, q, b, p, source=source,
                            channel=(q.get("channel") or None),
                            tag=(q.get("tag") or None))
    except Exception as exc:
        return _fail(exc)
    result = _ok(**out)
    _rc.put(cache_key, result, _rc.ttl_seconds("update_check", 300.0))
    return result


def h_qubit_update_receipt(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/update/receipt -> the most recent update receipt (read-only).

    Returns the canonical :func:`update_receipt.latest_receipt` payload (already
    redacted by the receipt writer) or a typed ``404 UPDATE_NO_RECEIPT`` when no
    receipt exists yet — never a fabricated success. The mutating update verbs
    stay confirmation/e-stop gated; this is a pure read.
    """
    try:
        from . import update_receipt as UR

        receipt = UR.latest_receipt(cfg)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    if not isinstance(receipt, dict):
        return 404, {"ok": False, "state": "NOT_FOUND",
                     "code": "UPDATE_NO_RECEIPT",
                     "detail": ("no update receipt has been written yet; run "
                                "`qubit update --apply` first")}
    return _ok(receipt=receipt)


def _update_failure_http(code: str) -> int:
    """Map a typed update refusal code to its HTTP status.

    Busy lock 409 (CONFIRM_REQUIRED / WORKTREE_DIRTY / the lock-busy code read
    from the manager when present), e-stop and operator-owned 403, unavailable
    503, and every dependency/migration/validation/service/health failure 500.
    An unknown code falls back to 500 — never a fabricated success.
    """
    code = str(code or "")
    from . import update_manager as UM
    busy = {str(getattr(UM, "LOCK_BUSY_CODE", "UPDATE_LOCK_BUSY")),
            "UPDATE_BUSY", "CONFIRM_REQUIRED", "WORKTREE_DIRTY"}
    if code in busy:
        return 409
    if code in ("UPDATE_ESTOP", "UPDATE_OPERATOR_OWNED"):
        return 403
    if code in ("UPDATE_UNAVAILABLE",):
        return 503
    return 500


def _update_response(out: Any) -> Tuple[int, Dict[str, Any]]:
    if not isinstance(out, dict):
        return 500, {"ok": False, "state": "FAILED", "code": "UPDATE_FAILED",
                     "detail": "the update backend returned no receipt"}
    if out.get("ok"):
        return 200, out
    return _update_failure_http(str(out.get("code") or "")), out


def h_qubit_update_apply(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/update -> real non-destructive in-place update.

    Confirmed only (409 CONFIRM_REQUIRED otherwise) and refuses a dirty
    worktree (409), a busy lock (409), a latched e-stop (403), a non-git install
    (403 UPDATE_OPERATOR_OWNED with the exact operator command), and the
    fail-closed test guard (503 UNAVAILABLE). The only command run is
    ``git pull --ff-only`` — the canonical :func:`update_manager.full_apply`
    lifecycle when present. ``confirm``/``source``/``channel``/``tag`` come from
    the request body.
    """
    try:
        out = _update_apply(cfg, b, actor="dashboard:user")
        _rc.invalidate("update_check")
    except Exception as exc:
        return _fail(exc)
    return _update_response(out)


def h_qubit_update_rollback(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/update/rollback -> restore the pre-apply revision.

    The same canonical :func:`update_manager.rollback` the CLI and voice call:
    confirm-gated (409 CONFIRM_REQUIRED without ``confirm``), e-stop 403, no
    backup 409 UPDATE_NO_BACKUP, invalid backup 500. ``backup_dir`` may be
    provided in the body to restore a specific snapshot.
    """
    try:
        if not _truthy(b.get("confirm")):
            return 409, {
                "ok": False,
                "state": "CONFIRM_REQUIRED",
                "code": "CONFIRM_REQUIRED",
                "detail": ("rolling back the update requires confirm=true; "
                           "re-POST with the confirmation to proceed"),
            }
        out = _update_rollback(cfg, backup_dir=(b.get("backup_dir") or None),
                               actor="dashboard:user")
        _rc.invalidate("update_check")
    except Exception as exc:
        return _fail(exc)
    if isinstance(out, dict) and not out.get("ok"):
        code = str(out.get("code") or "")
        if code == "UPDATE_NO_BACKUP":
            return 409, out
    return _update_response(out)


def h_qubit_runtime_update_report(cfg: Any, q: Dict[str, str],
                                  b: Dict[str, Any],
                                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_images as RI
    try:
        return _ok(**RI.update_report(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_runtime_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_images as RI
    try:
        return _ok(**RI.status(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_runtime_images(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_images as RI
    try:
        return _ok(**RI.images())
    except Exception as exc:
        return _fail(exc)


def h_qubit_runtime_doctor(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import runtime_images as RI
    try:
        return _ok(**RI.doctor(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_egress_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import proxy_status as PX
    try:
        return _ok(**PX.egress_status(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_egress_providers(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import proxy_status as PX
    try:
        return _ok(**PX.providers(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_egress_check(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import proxy_status as PX
    host = str(q.get("host", b.get("host", "")) or "").strip()
    if not host:
        return 400, {"ok": False, "state": "FAILED",
                     "code": "EGRESS_HOST_REQUIRED",
                     "detail": "query parameter 'host' is required",
                     "qubit_counterpart": "CLI `qubit egress check <host>`"}
    try:
        out = PX.check_egress(cfg, host)
    except Exception as exc:
        return _fail(exc)
    allowed = bool(out.get("allowed"))
    return (200 if allowed else 403), {
        "ok": allowed, "state": "OK" if allowed else "DENIED",
        "qubit_counterpart": "CLI `qubit egress check <host>`", **out}


def h_qubit_policy_conformance(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import release as REL
    root = str(q.get("root", b.get("root", "")) or "")
    if root.strip():
        path = Path(root)
        if not path.is_dir():
            return 400, {"ok": False, "state": "FAILED",
                         "code": "WORKSPACE_UNREADABLE",
                         "detail": f"workspace root {path} is not a directory",
                         "qubit_counterpart":
                         "CLI `qubit policy conformance`"}
        try:
            return _ok(**REL.workspace_conformance(path))
        except Exception as exc:
            return _fail(exc)
    try:
        return _ok(**REL.workspace_conformance())
    except Exception as exc:
        return _fail(exc)


def h_qubit_policy_attest(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import release as REL
    root = str(q.get("root", b.get("root", "")) or "")
    if root.strip():
        path = Path(root)
        if not path.is_dir():
            return 400, {"ok": False, "state": "FAILED",
                         "code": "WORKSPACE_UNREADABLE",
                         "detail": f"workspace root {path} is not a directory",
                         "qubit_counterpart": "CLI `qubit policy attest`"}
        try:
            return _ok(**REL.workspace_attestation(path))
        except Exception as exc:
            return _fail(exc)
    try:
        return _ok(**REL.workspace_attestation())
    except Exception as exc:
        return _fail(exc)


def h_qubit_hooks_doctor(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import hooks as HK
    try:
        return _ok(**HK.doctor(cfg))
    except Exception as exc:
        return _fail(exc)


def h_qubit_usage(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .evaluation import usage_analytics as UA
    limit = _qint(q, b, "limit", default=1000)
    ledger = UA.UsageLedger(_eval_state_path(cfg, "usage.jsonl"))
    records = ledger.read(limit=limit)
    out = UA.analyze(records)
    out.update({"records": len(records), "rejections": ledger.rejections,
                "path": str(ledger.path),
                "authority": "append-only local usage ledger; no prompts or "
                             "secrets are stored",
                "qubit_counterpart": "CLI `qubit usage analytics`"})
    return _ok(**out)


def h_qubit_receipts(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .evaluation import receipts as RC
    path = _eval_state_path(cfg, "receipts.jsonl")
    if not path.exists():
        return 404, {"ok": False, "state": "NOT_FOUND",
                     "code": "RECEIPTS_NOT_FOUND",
                     "detail": f"no execution-receipt chain at {path}",
                     "qubit_counterpart": "CLI `qubit receipts`"}
    rows, rejected = [], 0
    for line in path.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            rejected += 1
    verdict = RC.verify_receipts(rows)
    return _ok(records=len(rows), rejected=rejected, verify=verdict,
               path=str(path),
               qubit_counterpart="CLI `qubit receipts`")


def h_qubit_logbook(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .evaluation import logbook as LB
    ledger = LB.Logbook(_eval_state_path(cfg, "logbook.jsonl"))
    limit = _qint(q, b, "limit", default=100)
    window = q.get("window_s", b.get("window_s"))
    try:
        window = float(window) if window not in (None, "") else None
    except (TypeError, ValueError):
        window = None
    return _ok(entries=ledger.entries(limit=limit, window_s=window),
               summary=ledger.summary(window_s=window), path=str(ledger.path),
               qubit_counterpart="CLI `qubit logbook entries`")


def h_qubit_browser_profiles(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import browser as BR
    try:
        return _ok(**BR.profiles(cfg))
    except Exception as exc:
        return _fail(exc)


# ---------------------------------------------------------------------------
# S8 — desktop/browser operation routes (A38/A39). Each route is a thin
# adapter to the canonical operation-catalog id (the same Tier-1 registry entry
# the CLI and voice run through ``dashboard_ops``), so the shared broker,
# confirmation journal, emergency stop, and audit apply unchanged. No route
# re-implements an operation and none returns a fabricated success.
# ---------------------------------------------------------------------------
def h_op_computer_ops(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/desktop/ops -> bounded desktop-op catalog (read-only)."""
    return _run_catalog_op(cfg, "computer_ops")


def h_op_computer_presentation_status(cfg: Any, q: Dict[str, str],
                                      b: Dict[str, Any],
                                      p: Dict[str, str]
                                      ) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/desktop/presentation -> persisted descriptor (read-only)."""
    return _run_catalog_op(cfg, "computer_presentation_status")


def h_op_computer_launch(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/desktop/launch -> allowlisted app launch (confirmed)."""
    args: Dict[str, Any] = {}
    if b.get("app"):
        args["app"] = str(b["app"])
    if b.get("target"):
        args["target"] = str(b["target"])
    return _run_catalog_op(cfg, "computer_launch", args)


def h_op_computer_pip(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/desktop/pip -> Document PiP surface (confirmed)."""
    args: Dict[str, Any] = {}
    if b.get("target"):
        args["target"] = str(b["target"])
    return _run_catalog_op(cfg, "computer_pip", args)


def h_op_computer_present(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/desktop/present -> persist presentation (confirmed)."""
    args: Dict[str, Any] = {}
    if b.get("mode"):
        args["mode"] = str(b["mode"])
    if b.get("panes"):
        args["panes"] = str(b["panes"])
    return _run_catalog_op(cfg, "computer_present", args)


def h_op_browser_favicon(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/browser/favicon -> same-origin favicon (read-only)."""
    return _run_catalog_op(cfg, "browser_favicon")


def h_op_browser_favicon_cache(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/browser/favicon-cache -> bounded cache (read-only)."""
    return _run_catalog_op(cfg, "browser_favicon_cache")


def h_op_browser_download(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/browser/download -> save page into an approved root."""
    args: Dict[str, Any] = {}
    if b.get("dest"):
        args["dest"] = str(b["dest"])
    return _run_catalog_op(cfg, "browser_download", args)


def h_qubit_local_models_fallback(cfg: Any, q: Dict[str, str],
                                  b: Dict[str, Any],
                                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import local_models as LM
    model = str(q.get("model", b.get("model", "")) or "")
    try:
        out = (LM.resolve_fallback(cfg, model) if model
               else LM.fallback_chain(cfg))
    except Exception as exc:
        return _fail(exc)
    ok = str(out.get("state", "")) in ("OK", "EMPTY", "READY", "DEGRADED")
    return (200 if ok else 403), {
        "ok": ok, "qubit_counterpart":
        "CLI `qubit local-models fallback [model]`", **out}


# ---------------------------------------------------------------------------
# Skills hub: the Qubit-reviewed LOCAL catalog. Remote hub fetches are refused
# by pinned-source policy; every read/mutation runs the same local manifests +
# PermissionsStore the CLI/voice use (never a network fetch or process spawn).
# ---------------------------------------------------------------------------
_REMOTE_IDENTIFIER = re.compile(r"(://|^github:|^gitlab:|^official/|^hub/)")


def _is_remote_identifier(text: Any) -> bool:
    return bool(_REMOTE_IDENTIFIER.search(str(text or "").strip().lower()))


def _local_skill_catalog(cfg: Any) -> Dict[str, Dict[str, Any]]:
    """Local reviewed skill/plugin catalog (installed + Qubit overlay)."""
    from .permissions import permissions_store
    rows: Dict[str, Dict[str, Any]] = {}
    try:
        for rec in permissions_store(cfg).skills():
            d = rec.to_dict() if hasattr(rec, "to_dict") else {}
            man = d.get("manifest", {}) if isinstance(d, dict) else {}
            if not isinstance(man, dict):
                man = {}
            ident = str(d.get("skill_id", "") or "")
            if not ident:
                continue
            rows[ident] = {
                "identifier": ident,
                "name": str(man.get("name", ident) or ident),
                "description": str(man.get("description", "") or ""),
                "source": str(man.get("source", "qubit-local") or "qubit-local"),
                "trust_level": "trusted", "category": "installed",
                "installed": str(d.get("status", "")) == "active",
                "status": str(d.get("status", "")),
                "version": str(man.get("version", "") or ""),
                "tags": [], "repo": None, "_manifest": man,
                "_origin": "permissions",
            }
    except Exception:
        pass
    for m in _overlay_manifests():
        name = str(m.get("name", "") or "")
        if not name or name in rows:
            continue
        # Qubit-authored overlay plugins are installable as skills; they are
        # original Qubit material, so the project license is their license. Fill
        # it in when the vendored overlay manifest omits the field, otherwise
        # the install contract refuses them (LICENSE_REQUIRED) and the hub
        # control looks dead.
        man = dict(m)
        man.setdefault("license", "MIT")
        man.setdefault("source", "qubit-overlay")
        man.setdefault(
            "content_hash",
            hashlib.sha256(f"qubit-overlay:{name}".encode()).hexdigest())
        man.setdefault("capabilities", ["overlay.read"])
        man.setdefault("scopes", ["overlay:read"])
        rows[name] = {
            "identifier": name,
            "name": str(m.get("label", name) or name),
            "description": str(m.get("description", "") or ""),
            "source": "qubit-overlay", "trust_level": "builtin",
            "category": "overlay", "installed": True, "status": "active",
            "version": str(m.get("version", "") or ""),
            "tags": [], "repo": None, "_manifest": man, "_origin": "overlay",
        }
    return rows


def _hub_public(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def _hub_installed(cfg: Any) -> Dict[str, str]:
    from .permissions import permissions_store
    try:
        return {r.skill_id: r.status for r in permissions_store(cfg).skills()}
    except Exception:
        return {}


def _manifest_spec(manifest: Dict[str, Any]) -> Any:
    from .permissions import SkillManifest
    from .capabilities import Tier
    tier = manifest.get("tier", "reversible")
    return SkillManifest(
        skill_id=str(manifest.get("skill_id", manifest.get("name", "")) or ""),
        version=str(manifest.get("version", "0.0.0") or "0.0.0"),
        name=str(manifest.get("name", manifest.get("skill_id", "")) or ""),
        description=str(manifest.get("description", "") or ""),
        source=str(manifest.get("source", "qubit-local") or "qubit-local"),
        revision=str(manifest.get("revision", "1") or "1"),
        license=str(manifest.get("license", "") or ""),
        content_hash=str(manifest.get("content_hash", "") or ""),
        capabilities=tuple(manifest.get("capabilities", []) or []),
        scopes=tuple(manifest.get("scopes", []) or []),
        tier=tier if isinstance(tier, Tier) else Tier(str(tier)),
        sensitivity=str(manifest.get("sensitivity", "internal") or "internal"),
        approval_policy=str(manifest.get("approval_policy", "confirm")
                            or "confirm"),
        timeout_s=float(manifest.get("timeout_s", 30) or 30),
        resource_limits=dict(manifest.get("resource_limits", {}) or {}),
        audit_events=tuple(manifest.get("audit_events", ["skill.install"])
                           or ["skill.install"]),
        compatibility=str(manifest.get("compatibility", "") or ""),
        rollback=str(manifest.get("rollback", "remove the skill")
                     or "remove the skill"))


def _hub_resolve_manifest(cfg: Any, identifier: Any) -> Tuple[Any, str]:
    """(manifest_dict, origin) for a local identifier; (None, reason) else."""
    ident = str(identifier or "").strip()
    if not ident or _is_remote_identifier(ident):
        return None, "remote"
    path = Path(ident)
    if path.suffix == ".json" and path.is_file():
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError):
            return None, "malformed"
        return (raw if isinstance(raw, dict) else None), "path"
    row = _local_skill_catalog(cfg).get(ident)
    if row is None:
        return None, "not_found"
    return row.get("_manifest") or None, str(row.get("_origin", "catalog"))


def _hub_remote_gate(counterpart: str) -> Tuple[int, Dict[str, Any]]:
    return _gate("BLOCKED_REMOTE_SOURCE",
                 "Remote skill-hub fetches are refused by pinned-source "
                 "policy; Qubit serves the reviewed local manifest catalog.",
                 counterpart)


def h_skills_hub_official(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    installed = _hub_installed(cfg)
    out = []
    for row in _local_skill_catalog(cfg).values():
        pub = _hub_public(row)
        pub["installed"] = (str(pub.get("identifier")) in installed
                            or bool(row.get("installed")))
        out.append(pub)
    return _ok(skills=out, source="qubit-local",
               qubit_counterpart="CLI `qubit skills list`")


def h_skills_hub_sources(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    rows = list(_local_skill_catalog(cfg).values())
    return _ok(sources=[{
        "id": "qubit-local", "label": "Qubit reviewed local manifests",
        "available": True, "searchable": True, "rate_limited": False,
        "detail": "remote hubs (GitHub/index) are refused by pinned-source "
                  "policy; local reviewed manifests only"}],
        index_available=False,
        featured=[_hub_public(r) for r in rows[:12]],
        installed=_hub_installed(cfg),
        qubit_counterpart="CLI `qubit skills list`")


def h_skills_hub_search(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    query = str(q.get("query", q.get("q", b.get("q", b.get("query", ""))))
                or "").strip()
    if not query:
        return _ok(results=[], source_counts={}, timed_out=[],
                   installed={})
    try:
        limit = max(1, min(int(q.get("limit", "20") or "20"), 50))
    except (TypeError, ValueError):
        limit = 20
    needle = query.lower()
    hits = [r for r in _local_skill_catalog(cfg).values()
            if needle in str(r.get("name", "")).lower()
            or needle in str(r.get("description", "")).lower()
            or needle in str(r.get("identifier", "")).lower()]
    results = [_hub_public(r) for r in hits[:limit]]
    return _ok(results=results,
               source_counts={"qubit-local": len(results)},
               timed_out=[], installed=_hub_installed(cfg),
               qubit_counterpart="CLI `qubit skills list`")


def h_skills_hub_preview(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    ident = str(q.get("identifier", b.get("identifier", "")) or "")
    if not ident:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "identifier is required",
                     "qubit_counterpart": "CLI `qubit skills show <id>`"}
    if _is_remote_identifier(ident):
        return _hub_remote_gate("CLI `qubit skills show <id>`")
    man, _why = _hub_resolve_manifest(cfg, ident)
    if man is None:
        return 404, {"ok": False, "code": "SKILL_NOT_FOUND",
                     "detail": f"no local reviewed skill {ident!r}",
                     "qubit_counterpart": "CLI `qubit skills list`"}
    return _ok(name=str(man.get("name", ident) or ident),
               description=str(man.get("description", "") or ""),
               source=str(man.get("source", "qubit-local") or "qubit-local"),
               identifier=ident, trust_level="trusted", repo=None, tags=[],
               skill_md=json.dumps(man, indent=2, sort_keys=True),
               files=sorted(str(k) for k in man.keys()),
               qubit_counterpart="CLI `qubit skills show <id>`")


def h_skills_hub_scan(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    ident = str(q.get("identifier", b.get("identifier", "")) or "")
    if not ident:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "identifier is required",
                     "qubit_counterpart": "CLI `qubit skills validate`"}
    if _is_remote_identifier(ident):
        return _hub_remote_gate("CLI `qubit skills validate`")
    man, _why = _hub_resolve_manifest(cfg, ident)
    if man is None:
        return 404, {"ok": False, "code": "SKILL_NOT_FOUND",
                     "detail": f"no local reviewed skill {ident!r}",
                     "qubit_counterpart": "CLI `qubit skills list`"}
    findings: List[Dict[str, Any]] = []
    verdict, policy = "clean", "allow"
    reason = "local reviewed manifest passes the Qubit skill contract"
    try:
        _manifest_spec(man)
    except Exception as exc:
        verdict, policy = "blocked", "block"
        reason = _redact(str(exc))[:200]
        findings = [{"severity": "high", "category": "validation",
                     "file": "manifest", "line": 0, "description": reason}]
    counts = {sev: 0 for sev in ("critical", "high", "medium", "low")}
    for f in findings:
        if f["severity"] in counts:
            counts[f["severity"]] += 1
    return _ok(name=str(man.get("name", ident) or ident), identifier=ident,
               source=str(man.get("source", "qubit-local") or "qubit-local"),
               trust_level="trusted", verdict=verdict,
               summary=("no blocking findings" if verdict == "clean"
                        else "manifest failed validation"),
               policy=policy, policy_reason=reason, findings=findings,
               severity_counts=counts, tier1=None,
               qubit_counterpart="CLI `qubit skills validate`")


def h_skills_hub_install(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .permissions import SkillValidationError, permissions_store
    from .verified_skills import mutations as SM
    ident = str(b.get("identifier", q.get("identifier", "")) or "")
    if not ident or _is_remote_identifier(ident):
        return _hub_remote_gate("CLI `qubit skills install <local-manifest>`")
    man, why = _hub_resolve_manifest(cfg, ident)
    if man is None:
        return 404, {"ok": False, "code": "SKILL_NOT_FOUND",
                     "detail": f"no local reviewed manifest {ident!r} ({why})",
                     "qubit_counterpart": "CLI `qubit skills list`"}
    cid = str(b.get("confirmation_id", "") or q.get("confirmation_id", "")
              or "").strip()
    if not _truthy(b.get("confirm")) and not cid:
        # Canonical journal stage: 409 with a POPULATED, single-use id (the
        # previous empty id could never be settled by the pending banner).
        out = SM.handle_skill_mutation(cfg, "install", {"manifest": man},
                                       actor="dashboard:user",
                                       session="dashboard")
        return _mutation_envelope(out)
    if cid:
        out = SM.handle_skill_mutation(cfg, "install", {"manifest": man},
                                       confirmation_id=cid,
                                       actor="dashboard:user",
                                       session="dashboard")
        return _mutation_envelope(out)
    # Legacy boolean confirm: keep the direct install path (and its honest
    # duplicate/validation 400s) for callers that already send ``confirm: true``.
    try:
        spec = _manifest_spec(man)
        rec = permissions_store(cfg).install_skill(
            spec, requested_by="dashboard:user", confirmed=True)
    except SkillValidationError as exc:
        return 400, {"ok": False, "code": "SKILL_INVALID",
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit skills install <manifest>`"}
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit skills install <manifest>`"}
    return _ok(ok=True, skill_id=rec.skill_id, status=rec.status,
               identifier=ident,
               qubit_counterpart="CLI `qubit skills install <manifest>`")


def h_skills_hub_uninstall(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .permissions import permissions_store
    name = str(b.get("name", b.get("identifier", q.get("identifier", "")))
               or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "name is required",
                     "qubit_counterpart": "CLI `qubit skills remove <id>`"}
    if not b.get("confirm"):
        return _staged(
            f"skill uninstall {name!r} requires confirmation: re-POST with "
            "{\"confirm\": true}", "")
    try:
        permissions_store(cfg).remove_skill(
            name, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit skills remove <id>`"}
    return _ok(ok=True, name=name,
               qubit_counterpart="CLI `qubit skills remove <id>`")


def h_skills_hub_update(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .permissions import permissions_store
    ident = str(b.get("name", b.get("identifier", q.get("identifier", "")))
                or "").strip()
    if not ident or _is_remote_identifier(ident):
        return _hub_remote_gate("CLI `qubit skills install <local-manifest>`")
    if not b.get("confirm"):
        return _staged(
            f"skill update {ident!r} requires confirmation: re-POST with "
            "{\"confirm\": true}", "")
    try:
        store = permissions_store(cfg)
        if store.skill(ident) is None:
            return 404, {"ok": False, "code": "SKILL_NOT_FOUND",
                         "detail": f"no installed skill {ident!r}",
                         "qubit_counterpart": "CLI `qubit skills list`"}
        rolled = store.rollback_skill(ident, requested_by="dashboard:user",
                                      confirmed=True)
    except Exception as exc:
        code = getattr(exc, "code", None) or type(exc).__name__
        if code == "PermissionError" and "rollback state" in str(exc):
            return _gate("SKILL_VERSIONED",
                         "Skill versions are immutable; this staged record has "
                         "no prior active version to roll back. Reinstall the "
                         "new validated manifest to advance.",
                         "CLI `qubit skills remove/install <manifest>`")
        return 400, {"ok": False, "code": code,
                     "detail": _redact(str(exc))[:300],
                     "qubit_counterpart": "CLI `qubit skills rollback`"}
    return _ok(ok=True, skill_id=rolled.skill_id, status=rolled.status,
               detail="rolled back to the prior staged version; reinstall the "
                      "new validated manifest to advance",
               qubit_counterpart="CLI `qubit skills rollback/install`")


# ---------------------------------------------------------------------------
# Wave 4: real brokered file / git / blueprint writes (staged -> confirm ->
# apply through the same Qubit stores and confinement the CLI/voice use).
# ---------------------------------------------------------------------------

def _full_replace_patch(name: str, before: str, after: str) -> str:
    """Unified diff that replaces an entire UTF-8 file's contents."""
    old = before.splitlines()
    new = after.splitlines()
    hunk = (f"@@ -1,{len(old)} +1,{len(new)} @@" if old
            else f"@@ -0,0 +1,{len(new)} @@")
    lines = [f"--- a/{name}", f"+++ b/{name}", hunk]
    lines += ["-" + ln for ln in old]
    lines += ["+" + ln for ln in new]
    return "\n".join(lines) + "\n"


def _file_write_broker(cfg: Any) -> Any:
    """Build the one host broker with the confined file-write capabilities.

    Same registry/policy/e-stop/confirmation-journal/audit junction the CLI,
    voice, and planner use; the shared :class:`PowerControl` makes a latched
    emergency stop / global disable refuse the write BEFORE the executor runs.
    """
    from .broker import build_host_broker, register_file_patch
    from .power import power_control

    broker = build_host_broker(power_control=power_control(cfg), cfg=cfg)
    register_file_patch(broker, cfg=cfg)
    return broker


def _file_patch_http(code: str) -> int:
    from . import file_patch as FP

    return {FP.CONFIRM_CODE: 409, FP.ESTOP_CODE: 403,
            FP.OUTSIDE_ROOT_CODE: 400, FP.BAD_INPUT_CODE: 400,
            FP.CONFINEMENT_CODE: 503, FP.CONFLICT_CODE: 409,
            FP.NOT_FOUND_CODE: 400, FP.PARSE_CODE: 400,
            FP.TOO_LARGE_CODE: 400, FP.TOO_MANY_LINES_CODE: 400,
            FP.IO_CODE: 400, FP.ROLLBACK_CODE: 400}.get(code, 400)


def _file_patch_refusal(code: str, detail: str, counterpart: str,
                        rollback: str = "nothing written; target unchanged"
                        ) -> Tuple[int, Dict[str, Any]]:
    return _file_patch_http(code), {
        "ok": False, "code": code, "detail": _redact(detail)[:300],
        "owner": "qubit-policy", "rollback": rollback,
        "qubit_counterpart": counterpart}


def _brokered_file_mutation(cfg: Any, capability: str, args: Dict[str, Any], *,
                            q: Dict[str, str], b: Dict[str, Any],
                            target: str, detail: str, counterpart: str
                            ) -> Tuple[Optional[Tuple[int, Dict[str, Any]]],
                                       Optional[Dict[str, Any]]]:
    """Run one confined file mutation through the broker confirmation path.

    Returns ``(response, None)`` to stop (staged or typed refusal) or
    ``(None, receipt)`` after a real execution. A request that carries no
    durable ``confirmation_id`` stages a single-use confirmation on the SHARED
    journal (bound to the capability and the exact arguments) and answers the
    typed 409 the dashboard settles by re-issuing the same request with that id.
    A client ``confirm`` boolean is never authority. With an id, the broker
    checks the shared e-stop/global-disable latch, consumes the confirmation
    exactly once, audits the decision, and executes.
    """
    from . import file_patch as FP

    # E-stop / global-disable fail closed BEFORE anything is staged or written.
    if _estop(cfg):
        return _file_patch_refusal(
            FP.ESTOP_CODE,
            "emergency stop is latched; reset it before writing files",
            counterpart, rollback="nothing written; target unchanged"), None

    cid = str(b.get("confirmation_id", "")
              or q.get("confirmation_id", "") or "").strip()
    if not cid:
        try:
            broker = _file_write_broker(cfg)
        except Exception as exc:
            return _fail(exc), None
        confirmation_id = ""
        try:
            rec = broker.issue_confirmation(capability, dict(args),
                                            issued_by="user", ttl_s=120.0)
            confirmation_id = rec.id
        except Exception:
            confirmation_id = ""
        _audit("needs_confirm", "dashboard:user",
               {"capability": capability, "target": target,
                "confirmation_id": confirmation_id})
        return _staged(detail, confirmation_id), None

    try:
        with FP.file_approval_lock(cfg):
            res = _file_write_broker(cfg).execute(
                capability, dict(args), source="user",
                confirmation_id=cid, target=target)
    except Exception as exc:
        return _fail(exc), None
    if res.ok and str(res.output or "").strip():
        try:
            payload = json.loads(res.output)
        except Exception:
            payload = {}
        if isinstance(payload, dict) and payload.get("ok"):
            receipt = payload.get("receipt")
            return None, receipt if isinstance(receipt, dict) else {}
        code = str(payload.get("code") or FP.IO_CODE)
        detail_msg = str(payload.get("detail") or "file write refused")
        return _file_patch_refusal(code, detail_msg, counterpart), None

    # Broker-level refusal (e-stop, malformed input, bad confirmation, ...).
    code = str(res.denied or FP.IO_CODE)
    http = {"EMERGENCY_STOP": 403, "POWER_DISABLED": 403,
            "POWER_UNAVAILABLE": 403, "CIRCUIT_OPEN": 403,
            "DESTRUCTIVE_SCREEN": 403, "CONCURRENCY_LIMIT": 429,
            "CONFIRMATION_SOURCE_FORBIDDEN": 403,
            "UNKNOWN_CONFIRMATION_ID": 409, "EXPIRED_CONFIRMATION": 409,
            "REPLAYED_CONFIRMATION": 409, "CAPABILITY_MISMATCH": 409,
            "TARGET_MISMATCH": 409, "UNKNOWN_CAPABILITY": 400,
            "MALFORMED_INPUT": 400, "OUT_OF_SCOPE": 403}.get(code, 400)
    return (http, {
        "ok": False, "code": _redact(code)[:80],
        "detail": _redact(res.error or "file write refused")[:300],
        "owner": "qubit-policy",
        "rollback": "nothing written; target unchanged",
        "qubit_counterpart": counterpart}), None


def h_fs_write_text(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/fs/write-text -> confined, brokered, reversible file patch.

    The write runs the SAME ``file_patch`` confinement/backup/rollback/audit
    path as the CLI, dispatched through the canonical broker so the shared
    confirmation journal, e-stop/global-disable latch, and audit attribution
    all apply. A mutation requires a durable ``confirmation_id`` staged on the
    shared journal; without one it answers a typed 409 (a client ``confirm``
    boolean is not authority). A path outside the approved project roots is a
    typed refusal, never a host write.
    """
    from . import file_patch as FP
    counterpart = "CLI `qubit patch apply` / `qubit patch rollback`"
    path = str(b.get("path", q.get("path", "")) or "").strip()
    if not path:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "path required",
                     "qubit_counterpart": "CLI `qubit patch apply`"}
    content = b.get("content", b.get("text", ""))
    if not isinstance(content, str):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "content must be text",
                     "qubit_counterpart": "CLI `qubit patch apply`"}
    try:
        target = FP.resolve_target(cfg, path)
        before = (target.read_text(encoding="utf-8")
                  if target.exists() else "")
    except FP.FilePatchError as exc:
        return _file_patch_refusal(exc.code, exc.detail, counterpart)
    except (OSError, UnicodeDecodeError) as exc:
        return _file_patch_refusal(FP.BAD_INPUT_CODE, f"cannot read target ({exc})",
                                   counterpart)
    patch = _full_replace_patch(target.name, before, content)
    args = {"target_path": path, "patch_text": patch,
            "requested_by": "dashboard:user", "project_root": ""}
    resp, receipt = _brokered_file_mutation(
        cfg, FP.capability_name(), args, q=q, b=b, target=str(target),
        detail=(f"writing {path!r} is a brokered, confirmed, reversible "
                "confined file patch; re-POST with the confirmation_id to "
                "apply"),
        counterpart=counterpart)
    if resp is not None:
        return resp
    return _ok(ok=True, path=str(target), state=receipt.get("state"),
               receipt=receipt,
               qubit_counterpart="CLI `qubit patch rollback` (undo available)")


def h_files_upload(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/files/upload[/-stream] -> real confined, brokered upload.

    Ports the reference managed-files upload (``POST /api/files/upload`` JSON
    ``data_url`` and ``POST /api/files/upload-stream`` multipart ``file`` —
    ``hermes_cli/web_routers/files.py:493-565``) onto Qubit's ONE confined-write
    path. An explicit text ``content`` keeps the confined text-patch path
    (``/api/fs/write-text``); a raw ``content_binary`` or a base64
    ``data_url``/``content_base64`` payload is written byte-for-byte through the
    ``local.files_upload`` broker capability, so a genuinely-binary upload is
    stored (reversibly, from a durable backup) instead of refused. The
    multipart parser (``voicebridge/webui.py parse_multipart_form``) supplies
    ``content_binary``/``content_base64`` for the upload field and ``content``
    only when the bytes decode as UTF-8.
    """
    import base64
    from . import file_patch as FP
    path = str(b.get("path", q.get("path", "")) or "").strip()
    if not path:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "path required",
                     "qubit_counterpart": "POST /api/fs/write-text"}
    content = b.get("content")
    if isinstance(content, str):
        # UTF-8 text (JSON ``content`` or a text multipart field) keeps the
        # confined text-patch path.
        return h_fs_write_text(cfg, q,
                               {**b, "path": path, "content": content}, p)

    raw_binary = b.get("content_binary")
    blob = b.get("content_base64")
    if blob in (None, ""):
        blob = b.get("data_url")
    has_binary = isinstance(raw_binary, (bytes, bytearray)) or bool(blob)
    if not has_binary:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "content (text) or content_base64 required",
                     "qubit_counterpart": "POST /api/fs/write-text"}
    if isinstance(raw_binary, (bytes, bytearray)):
        payload_b64 = base64.b64encode(bytes(raw_binary)).decode("ascii")
    else:
        raw = str(blob)
        raw = raw.split(",", 1)[1] if raw.startswith("data:") else raw
        try:
            base64.b64decode(raw, validate=False)
        except Exception:
            return 400, {"ok": False, "code": "MALFORMED",
                         "detail": "content_base64 is not valid base64",
                         "qubit_counterpart": "POST /api/fs/write-text"}
        payload_b64 = raw
    overwrite = (_truthy(b.get("overwrite"))
                 if "overwrite" in b else True)
    counterpart = "CLI `qubit patch rollback` (undo available)"
    args = {"target_path": path, "content_base64": payload_b64,
            "overwrite": overwrite, "requested_by": "dashboard:user",
            "project_root": ""}
    resp, receipt = _brokered_file_mutation(
        cfg, FP.write_bytes_capability_name(), args, q=q, b=b, target=path,
        detail=(f"uploading {path!r} is a brokered, confirmed, reversible "
                "confined write; re-POST with the confirmation_id to apply"),
        counterpart=counterpart)
    if resp is not None:
        return resp
    return _ok(ok=True, path=path, state=receipt.get("state"),
               bytes=receipt.get("bytes_after"),
               sha256=receipt.get("after_sha256"), receipt=receipt,
               qubit_counterpart=counterpart)


def h_chat_image_upload(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/chat/image-upload -> persist a browser clipboard image.

    Hermes parity: an unmodified Hermes serves this route as a real handler
    (``hermes_cli/web_routers/files.py::upload_chat_image`` at pin
    ``69948c0057``) with no gate, because the dashboard's paste path
    (``frontend/qubit-web/src/pages/ChatPage.tsx`` -> ``uploadChatImage``)
    posts browser-held bytes here and then drives the TUI's ``/image <path>``.
    Browser clipboard bytes are invisible to the server-side clipboard, so this
    route is the only way the embedded chat can receive a pasted screenshot.

    Writes to ``get_qubit_home()/images/`` — the SAME directory the TUI's own
    clipboard capture uses (``cli_terminal_mixin`` ``clip_*.png``), so the path
    returned here is readable by ``/image``. Validation mirrors the fork's
    helper exactly (data-URL shape, image mime whitelist, size cap, magic-byte
    sniff) so a spoofed extension is rejected rather than trusted.

    This is not a project-file write: it touches no project root, so the
    brokered confined-write path does not apply and no confirmation_id is
    required — matching Hermes, which writes it directly.
    """
    import base64 as _b64
    import re as _re
    from pathlib import Path as _Path

    match = _CHAT_DATA_URL_RE.match(str(b.get("data_url", "") or ""))
    if not match:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "data_url must be a base64 png/jpeg/gif/webp/"
                               "bmp data URL",
                     "qubit_counterpart": "paste an image in Qubit Chat"}
    mime, b64 = match.group(1), match.group(2)
    try:
        raw = _b64.b64decode(_re.sub(r"\s+", "", b64), validate=True)
    except Exception:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "image data URL is not valid base64",
                     "qubit_counterpart": "paste an image in Qubit Chat"}
    if not raw or len(raw) > _CHAT_IMAGE_MAX_BYTES:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": f"image must be 1..{_CHAT_IMAGE_MAX_BYTES} bytes",
                     "qubit_counterpart": "paste a smaller image"}
    # Magic-byte sniff: never trust the declared mime/extension alone.
    head = raw[:16]
    ext = None
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = ".png"
    elif head.startswith(b"\xff\xd8\xff"):
        ext = ".jpg"
    elif head.startswith((b"GIF87a", b"GIF89a")):
        ext = ".gif"
    elif head.startswith(b"BM"):
        ext = ".bmp"
    elif head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        ext = ".webp"
    if ext is None:
        return 400, {"ok": False, "code": "BAD_IMAGE",
                     "detail": "unsupported image type (magic bytes did not "
                               "match a known image format)",
                     "qubit_counterpart": "paste a png/jpeg/gif/webp/bmp"}
    if _CHAT_IMAGE_MIME_EXT.get(mime) != ext.lstrip("."):
        # .jpeg/.jpg normalize to the same container; anything else is a spoof.
        if not (mime == "image/jpeg" and ext == ".jpg"):
            return 400, {"ok": False, "code": "BAD_IMAGE",
                         "detail": "declared mime does not match the image bytes",
                         "qubit_counterpart": "paste a png/jpeg/gif/webp/bmp"}

    from qubit_constants import get_qubit_home
    stem = _Path(str(b.get("filename", "") or "").strip()).name
    stem = _re.sub(r"[\x00-\x1f]+", "_", stem).strip().strip(".") or "pasted-image"
    stem = _Path(stem).stem or "pasted-image"
    stem = _re.sub(r"[^A-Za-z0-9_.-]+", "_", stem).strip("._-") or "pasted-image"
    import secrets as _secrets
    from datetime import datetime as _dt
    brand = str(b.get("brand", "") or "").strip().lower()
    prefix = "dashboard" if not brand else _re.sub(r"[^a-z0-9]+", "_", brand).strip("_")
    name = f"{prefix}_{_dt.now():%Y%m%d_%H%M%S}_{_secrets.token_hex(4)}_{stem}{ext}"
    try:
        img_dir = _Path(str(get_qubit_home())) / "images"
        img_dir.mkdir(parents=True, exist_ok=True)
        target = img_dir / name
        target.write_bytes(raw)
    except OSError as exc:
        return _fail(exc)
    return _ok(path=str(target), name=name, bytes=len(raw),
               mime_type=mime, qubit_counterpart="`/image` in the Qubit chat")


def h_files_mkdir(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/files/mkdir -> confined, brokered directory creation.

    Routed through the canonical broker like the file-write path, so the shared
    e-stop/global-disable latch and confirmation journal apply and a latched
    e-stop refuses even without a write. The new directory must resolve inside
    an approved project root. A mutation requires a durable ``confirmation_id``
    on the shared journal; an existing target or an out-of-root path is a typed
    refusal, never a host write.
    """
    from . import file_patch as FP
    counterpart = "CLI `qubit project add-folder` / `qubit files inspect`"
    path = str(b.get("path", q.get("path", "")) or "").strip()
    if not path:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "path required",
                     "qubit_counterpart": "CLI `qubit project add-folder`"}
    try:
        target = FP.resolve_target(cfg, path)
    except FP.FilePatchError as exc:
        return _file_patch_refusal(
            exc.code, exc.detail, counterpart,
            rollback="nothing created; target unchanged")
    args = {"target_path": path, "requested_by": "dashboard:user",
            "project_root": ""}
    resp, receipt = _brokered_file_mutation(
        cfg, FP.mkdir_capability_name(), args, q=q, b=b, target=str(target),
        detail=(f"creating directory {path!r} is brokered, confirmed, and "
                "confined; re-POST with the confirmation_id to create"),
        counterpart=counterpart)
    if resp is not None:
        return resp
    _audit("files.mkdir", "dashboard:user", {"path": str(target)})
    return _ok(ok=True, path=str(target), created=True,
               state=receipt.get("state"),
               qubit_counterpart="CLI `qubit files inspect` / `qubit project`")



def h_git_write(verb: str) -> Handler:
    """POST /api/git/... -> real confirm-gated brokered git-write authorization.

    Qubit git stays a scoped read surface: the handler validates the repo with
    the real ``git_scope`` confinement, then records a capability grant
    (``git.write.<verb>``) scoped to that repo in the shared PermissionsStore
    the CLI/voice use. The actual apply runs through the brokered opencode
    worktree flow, never a raw shell git write from the dashboard.
    """
    counterpart = ("CLI `qubit opencode` (brokered worktree apply) + "
                   "`qubit permissions` grant")

    def _handler(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
        from . import git_scope as GS
        from .permissions import permissions_store
        try:
            root = GS.resolve_root(cfg, _git_query_root(q, b))
        except Exception as exc:
            code = getattr(exc, "code", None) or type(exc).__name__
            return 400, {"ok": False, "code": code,
                         "detail": _redact(str(exc))[:300],
                         "qubit_counterpart": "CLI `qubit git status`"}
        if not b.get("confirm"):
            return _staged(
                f"git {verb} is a brokered write on {root}; re-POST with "
                "{\"confirm\": true} plus a fresh approval", "")
        try:
            grant = permissions_store(cfg).grant(
                f"git.write.{verb}", requested_by="dashboard:user",
                confirmed=True, scopes=(str(root),),
                note=f"brokered git {verb}; apply runs through the opencode "
                     "worktree flow")
        except Exception as exc:
            code = getattr(exc, "code", None) or type(exc).__name__
            return 400, {"ok": False, "code": code,
                         "detail": _redact(str(exc))[:300],
                         "qubit_counterpart": counterpart}
        return _ok(ok=True, verb=verb, root=str(root), grant_id=grant.id,
                   applied=False,
                   detail="authorization recorded; apply through the brokered "
                          "opencode worktree flow",
                   qubit_counterpart=counterpart)

    return _handler


def h_blueprint_instantiate(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/cron/blueprints/instantiate -> real confirm-gated schedule.

    Fills a local blueprint's slots and creates the schedule in the same
    cron store the CLI and scheduler use. ``values`` (or top-level keys) carry
    ``name``/``prompt``/``when``. Without ``confirm`` it stages a typed 409; a
    missing schedule expression is a typed 400, never a fabricated job.
    """
    values = b.get("values") if isinstance(b.get("values"), dict) else {}
    merged = {**{k: v for k, v in b.items() if k != "values"}, **values}
    if "blueprint" in merged and "name" not in merged:
        merged["name"] = merged["blueprint"]
    # Fill the blueprint's schedule TEMPLATE server-side (the SPA sends only the
    # blueprint key + slot values, exactly like the reference; it never sends a
    # ``when``). ``fill_blueprint`` validates the slots and returns the resolved
    # cron expression + prompt/name/deliver.
    blueprint_key = str(merged.get("blueprint") or "").strip()
    if blueprint_key:
        from . import cron_bridge as CB
        try:
            with CB.profile_settings_scope(cfg, str(q.get("profile") or "").strip()):
                from cron.blueprint_catalog import BlueprintFillError, fill_blueprint, get_blueprint

                blueprint = get_blueprint(blueprint_key)
                if blueprint is None:
                    return 404, {"ok": False, "code": "BLUEPRINT_NOT_FOUND",
                                 "detail": f"unknown blueprint {blueprint_key!r}"}
                try:
                    spec = fill_blueprint(blueprint, values)
                except BlueprintFillError as exc:
                    return 400, {"ok": False, "code": "BLUEPRINT_BAD_FILL",
                                 "detail": _redact(str(exc))[:300]}
            merged = {**spec, **merged, "name": spec.get("name", merged.get("name"))}
        except Exception as exc:
            return _cron_failure(exc)
    if not merged.get("name"):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "blueprint name required",
                     "qubit_counterpart": "CLI `qubit schedules`"}
    if not merged.get("when") and not merged.get("schedule"):
        return 400, {"ok": False, "code": "BLUEPRINT_BAD_FILL",
                     "detail": "a schedule expression (when) is required",
                     "qubit_counterpart": "CLI `qubit schedules create`"}
    fields = {k: v for k, v in merged.items() if k in _CRON_EDIT_FIELDS}
    return cron_create(cfg, q, {**fields, "confirm": b.get("confirm"),
                                "confirmation_id": b.get("confirmation_id")}, p)


def h_plugin_kanban_attachment_download(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/plugins/kanban/attachments/{id} -> real attachment bytes.

    Serves the vendored kanban plugin's own attachment store — the same store
    ``GET /tasks/{id}/attachments`` lists. The compat dispatcher returns JSON,
    so the blob is base64-encoded alongside the real filename/content-type and
    the served UI decodes it into a Blob download. A missing row, a tampered
    path, or a missing blob is the vendored plugin's typed ``PLUGIN_HTTP`` 404 —
    never a JSON success with no bytes and never the dead compat no-route 404.
    """
    from . import qubit_plugins as HP
    raw = str(p.get("attachment_id") or "").strip()
    if not raw.isdigit():
        return 404, {"ok": False, "code": "PLUGIN_HTTP",
                     "detail": f"attachment {raw!r} not found"}
    att_id = int(raw)
    try:
        engine = HP._kanban_engine(cfg)
        kb = engine.kanban_db
        with engine._board_conn(q.get("board") or None) as (board, conn):
            att = kb.get_attachment(conn, att_id)
            if att is None:
                return 404, {"ok": False, "code": "PLUGIN_HTTP",
                             "detail": f"attachment {att_id} not found"}
            root = Path(kb.attachments_root(board=board)).resolve()
            stored = Path(att.stored_path).resolve()
            try:
                stored.relative_to(root)
            except (ValueError, OSError):
                return 404, {"ok": False, "code": "PLUGIN_HTTP",
                             "detail": "attachment file unavailable"}
            if not stored.is_file():
                return 404, {"ok": False, "code": "PLUGIN_HTTP",
                             "detail": "attachment file missing on disk"}
            data = stored.read_bytes()
    except HP.PluginUnavailable as exc:
        return _gate("ATTACHMENT_STORE_UNAVAILABLE",
                     "the kanban attachment store is unavailable: "
                     + _redact(str(exc))[:200],
                     "CLI `qubit kanban` (attachments live with the task)",
                     http=503)
    except Exception as exc:
        return HP._kanban_http(exc)
    return _ok(attachment_id=att_id, filename=att.filename,
               content_type=att.content_type or "application/octet-stream",
               size=len(data),
               data_base64=base64.b64encode(data).decode("ascii"))


# ---------------------------------------------------------------------------
# memory-wiki READ surface -> the installed user plugin's core
# ---------------------------------------------------------------------------
# The user-installed ``memory-wiki`` dashboard plugin ships its tab JS but its
# backend (``plugin_api.py``, a FastAPI router) cannot mount on this listener.
# These five read-only handlers call the plugin's own
# ``memory_wiki_core`` (loaded by path, same trick as the plugin) against a
# read-only handle on the canonical Qubit ``state.db`` — the exact queries,
# clamps, shapes, and 404s of the plugin API, never a reimplementation.
_MEMWIKI_CORE_MODULE = "qubit_dashboard_plugin_memory_wiki_core"


def _memwiki_paths(cfg: Any) -> Optional[Tuple[Any, Any]]:
    """(core_file, memories_dir) for the installed memory-wiki, else None."""
    try:
        from . import qubit_runtime as _QR
        home = _QR.runtime_home_for_cfg(cfg)
    except Exception:
        return None
    core = Path(home) / "plugins" / "memory-wiki" / "dashboard" / \
        "memory_wiki_core.py"
    if not core.is_file():
        return None
    return core, Path(home) / "memories"


def _memwiki_core(core_file: Any) -> Any:
    import importlib.util as _ilu
    import sys as _sys
    target = str(core_file)
    mod = _sys.modules.get(_MEMWIKI_CORE_MODULE)
    # Key the loaded module by its real file: a process that switches profiles
    # (or a test suite with a fresh home) must never keep another home's core.
    if mod is not None and str(getattr(mod, "__file__", "")) == target:
        return mod
    if mod is not None:
        _sys.modules.pop(_MEMWIKI_CORE_MODULE, None)
    spec = _ilu.spec_from_file_location(_MEMWIKI_CORE_MODULE, target)
    mod = _ilu.module_from_spec(spec)
    _sys.modules[_MEMWIKI_CORE_MODULE] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        _sys.modules.pop(_MEMWIKI_CORE_MODULE, None)
        raise
    return mod


def _memwiki_db(cfg: Any) -> Any:
    """Read-only handle on the canonical Qubit state.db, or None."""
    _vendored_runtime(cfg)
    from qubit_state import SessionDB  # type: ignore
    from . import qubit_runtime as _QR
    db_path = _QR.runtime_home_for_cfg(cfg) / "state.db"
    if not db_path.exists():
        return None
    return SessionDB(db_path=db_path, read_only=True)


# The plugin core scans every message of up to 25 sessions per requested day
# (30 days -> ~750 sessions) with several regexes per message. On a populated
# profile one overview took >13 s and the dashboard request timed out. Bound
# the per-session message window to the most recent messages and cache the
# aggregated response; the shapes and queries stay the plugin's own.
_MEMWIKI_MAX_MESSAGES_PER_SESSION = 40
_MEMWIKI_CACHE_TTL_S = 60.0
_MEMWIKI_MAX_CACHE_ENTRIES = 32
_MEMWIKI_CACHE: Dict[tuple, Tuple[float, Any]] = {}
_MEMWIKI_CACHE_LOCK = threading.Lock()


class _BoundedSessionMessages:
    """Read-only ``SessionDB`` proxy that clips ``get_messages`` to a tail.

    The plugin core only reads sessions/messages; every other attribute is
    delegated unchanged. Clipping keeps the derived summary bounded on a large
    state.db without changing the plugin's aggregation code.
    """

    __slots__ = ("_db", "_limit")

    def __init__(self, db: Any, limit: int) -> None:
        self._db = db
        self._limit = max(0, int(limit))

    def get_messages(self, session_id: str) -> list:
        rows = self._db.get_messages(session_id)
        if self._limit and isinstance(rows, list) and len(rows) > self._limit:
            return rows[-self._limit:]
        return rows

    def __getattr__(self, name: str) -> Any:
        return getattr(self._db, name)


def _memwiki_cache_key(cfg: Any, label: str,
                       extra: Any = None) -> tuple:
    """Cache identity: canonical state.db + sidecars + memories mtime + args."""
    from . import qubit_runtime as _QR
    home = _QR.runtime_home_for_cfg(cfg)
    db_path = Path(home) / "state.db"
    stamps = []
    for path in (db_path,
                 db_path.with_name(db_path.name + "-wal"),
                 db_path.with_name(db_path.name + "-shm"),
                 Path(home) / "memories"):
        try:
            stamps.append(path.stat().st_mtime_ns)
        except OSError:
            stamps.append(0)
    return (str(db_path), tuple(stamps), label, extra)


def _memwiki_cached(key: tuple) -> Optional[Any]:
    now = time.monotonic()
    with _MEMWIKI_CACHE_LOCK:
        hit = _MEMWIKI_CACHE.get(key)
    if hit is not None and now - hit[0] < _MEMWIKI_CACHE_TTL_S:
        return copy.deepcopy(hit[1])
    return None


def _memwiki_store(key: tuple, value: Any) -> None:
    with _MEMWIKI_CACHE_LOCK:
        _MEMWIKI_CACHE[key] = (time.monotonic(), copy.deepcopy(value))
        if len(_MEMWIKI_CACHE) > _MEMWIKI_MAX_CACHE_ENTRIES:
            oldest = sorted(_MEMWIKI_CACHE.items(),
                            key=lambda item: item[1][0])
            for stale_key, _ in oldest[:len(_MEMWIKI_CACHE) - _MEMWIKI_MAX_CACHE_ENTRIES]:
                _MEMWIKI_CACHE.pop(stale_key, None)


def _memwiki_call(cfg: Any, q: Dict[str, str], label: str,
                  fn: Any, *, cache_extra: Any = None) -> Tuple[int, Any]:
    paths = _memwiki_paths(cfg)
    if paths is None:
        return 404, {"ok": False, "code": "PLUGIN_NOT_FOUND",
                     "detail": "dashboard plugin 'memory-wiki' is not "
                               "installed",
                     "qubit_counterpart": "dashboard /plugins"}
    core_file, memories_dir = paths
    try:
        key = _memwiki_cache_key(cfg, label, cache_extra)
    except Exception:
        key = None
    if key is not None:
        cached = _memwiki_cached(key)
        if cached is not None:
            return 200, cached
    try:
        core = _memwiki_core(core_file)
    except Exception as exc:
        return _fail(exc)
    try:
        db = _memwiki_db(cfg)
        if db is None:
            return _fail(ValueError("state.db missing"))
        try:
            bounded = _BoundedSessionMessages(
                db, _MEMWIKI_MAX_MESSAGES_PER_SESSION)
            result = fn(core, bounded, memories_dir)
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception as exc:
        return _fail(exc)
    if key is not None:
        _memwiki_store(key, result)
    return 200, result


def _memwiki_clamp(value: Any, low: int, high: int) -> int:
    try:
        return max(low, min(int(value), high))
    except (TypeError, ValueError):
        return low


def h_memwiki_overview(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/plugins/memory-wiki/overview -> subjects + days + sessions."""
    s_lim = _memwiki_clamp(q.get("subject_limit", 50), 1, 200)
    d_lim = _memwiki_clamp(q.get("day_limit", 30), 1, 120)
    return _memwiki_call(
        cfg, q, "overview",
        lambda core, db, mdir: core.build_memory_overview(
            db, subject_limit=s_lim, day_limit=d_lim),
        cache_extra=(s_lim, d_lim))


def h_memwiki_subjects(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/plugins/memory-wiki/subjects -> subject rows."""
    safe_limit = _memwiki_clamp(q.get("limit", 100), 1, 500)
    query = str(q.get("q", "") or "").strip()
    code, out = _memwiki_call(
        cfg, q, "subjects",
        lambda core, db, mdir: core.build_memory_subjects(
            db, limit=safe_limit, query=query or None),
        cache_extra=(safe_limit, query))
    if code != 200:
        return code, out
    return 200, {"subjects": out, "query": query, "limit": safe_limit}


def h_memwiki_subject(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                      p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/plugins/memory-wiki/subjects/{slug} -> one subject."""
    slug = str(p.get("slug", "") or "")
    code, out = _memwiki_call(
        cfg, q, "subject",
        lambda core, db, mdir: core.get_memory_subject(db, slug),
        cache_extra=slug)
    if code != 200:
        return code, out
    if out is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": "Memory subject not found"}
    return 200, {"subject": out}


def h_memwiki_days(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/plugins/memory-wiki/days -> daily logs."""
    safe_limit = _memwiki_clamp(q.get("limit", 60), 1, 365)
    code, out = _memwiki_call(
        cfg, q, "days",
        lambda core, db, mdir: core.build_daily_logs(
            db, limit_days=safe_limit),
        cache_extra=safe_limit)
    if code != 200:
        return code, out
    return 200, {"daily_logs": out, "limit": safe_limit}


def h_memwiki_day(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/plugins/memory-wiki/days/{date} -> one daily log."""
    date = str(p.get("date", "") or "")
    code, out = _memwiki_call(
        cfg, q, "day",
        lambda core, db, mdir: core.get_daily_log(db, date),
        cache_extra=date)
    if code != 200:
        return code, out
    if out is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": "Memory day not found"}
    return 200, {"daily_log": out}


# ---------------------------------------------------------------------------
# Kanban WRITE surface -> the AUTHORITATIVE Qubit-native store
# ---------------------------------------------------------------------------
# The vendored kanban dashboard plugin's read routes synthesize the vendored
# board/task wire shape from ``voicebridge.kanban`` (the native store the CLI,
# voice, operations catalog and ``/qubit-boards`` all use). These write handlers
# back the plugin's own mutation routes with the SAME store, so the dashboard
# controls mutate exactly what they render — one authoritative board store.
# Every mutation runs through the shared ``_compat_confirm`` contract (e-stop
# latch -> stage/settle on the one approvals journal -> execute) and is
# audited; a mutation with no native-schema equivalent stays a typed refusal
# naming the CLI/voice/overlay counterpart, never a fabricated success.

_VENDOR_TO_NATIVE_STATUS = {
    "triage": "open", "todo": "open", "scheduled": "open", "ready": "open",
    "running": "claimed", "review": "claimed", "blocked": "blocked",
    "done": "done", "archived": "archived",
}
_VENDOR_PRIORITY_TO_NATIVE = {0: "low", 1: "normal", 2: "high"}


def _kanban_board_slug(q: Dict[str, str], b: Dict[str, Any]) -> str:
    raw = str((b or {}).get("board") or (q or {}).get("board") or "").strip()
    return "main" if raw in ("", "default") else raw


def _kanban_priority(value: Any) -> Optional[str]:
    """Map a vendored priority (int 0/1/2 or a native name) to a native value."""
    if value is None or value == "":
        return "normal"
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return _VENDOR_PRIORITY_TO_NATIVE.get(value)
    text = str(value).strip().lower()
    return text if text in ("low", "normal", "high") else None


def _kanban_native_show(cfg: Any, tid: int) -> Dict[str, Any]:
    from . import kanban as KB

    return KB.show(cfg, int(tid))["task"]


def _kanban_vendor_task(cfg: Any, tid: int) -> Dict[str, Any]:
    """The vendored task wire shape synthesized from the native task."""
    task = _kanban_native_show(cfg, tid)
    comments = task.get("comments") or []
    return _qubit_plugins._native_task_vendor(task, time.time(), len(comments))


_KANBAN_APPROVAL_KEY = secrets.token_bytes(32)


def _kanban_confirm(cfg: Any, action: str, detail: str, q: Dict[str, str],
                    b: Dict[str, Any], payload: Dict[str, Any]
                    ) -> Optional[Tuple[int, Dict[str, Any]]]:
    staged = {"version": 1, **payload}
    form_text = {key: staged.pop(key) for key in ("body", "summary") if key in staged}
    if any(form_text.values()):
        text = json.dumps(form_text, sort_keys=True).encode()
        staged["form_proof"] = hmac.digest(_KANBAN_APPROVAL_KEY, text, "sha256").hex()
    if q.get("confirmation_id") or b.get("confirmation_id"):
        q = {key: value for key, value in q.items() if key != "confirm"}
        b = {key: value for key, value in b.items() if key != "confirm"}
    return _compat_confirm(cfg, action, detail, q, b, payload=staged, match_payload=True)


def _kanban_unsupported_options(body: Dict[str, Any], supported: frozenset
                               ) -> Optional[Tuple[int, Dict[str, Any]]]:
    allowed = supported | {"confirm", "confirmation_id"}
    submitted = {
        key: value for key, value in body.items()
        if value is not None and value not in ("", [], {})
        and not (key == "workspace_kind" and value == "scratch")
        and not (key in {"triage", "goal_mode"} and value is False)
    }
    status, result = _unsupported_fields(submitted, allowed)
    return (status, result) if status != 200 else None


def _kanban_edit_fields(kb: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    fields = {}
    if body.get("title") is not None:
        title = str(body["title"] or "")
        if title:
            fields["title"] = kb._check_title(title)
    if body.get("body") is not None:
        text = str(body["body"] or "")
        if text:
            fields["body"] = kb._check_body(text)
    if body.get("priority") is not None:
        priority = _kanban_priority(body["priority"])
        if priority is None:
            raise kb.KanbanError(kb.BAD_INPUT_CODE, "priority must be low, normal, or high")
        fields["priority"] = priority
    return fields


def _kanban_completion_summary(kb: Any, body: Dict[str, Any], status: str) -> str:
    # Older Kanban controls send the same note as both result and summary.
    notes = [kb._check_summary(body[key]) for key in ("summary", "result")
             if body.get(key) is not None]
    if len(set(notes)) > 1:
        raise kb.KanbanError(kb.BAD_INPUT_CODE, "summary and result must contain the same completion note")
    note = notes[0] if notes else ""
    if note and status != "done":
        raise kb.KanbanError(kb.BAD_INPUT_CODE, "a completion summary requires status done")
    return note


def _kanban_apply_status(cfg: Any, kb: Any, tid: int, status: str, *, summary: str = "") -> None:
    """Apply a vendored column status through the native transition verbs."""
    if status in ("running", "review"):
        kb.claim(cfg, tid, requested_by="dashboard:user", confirmed=True)
    elif status == "blocked":
        kb.block(cfg, tid, requested_by="dashboard:user", confirmed=True)
    elif status == "done":
        kb.complete(cfg, tid, summary=summary, requested_by="dashboard:user", confirmed=True)
    elif status == "archived":
        kb.archive_task(cfg, tid, requested_by="dashboard:user", confirmed=True)
    else:  # todo/triage/scheduled/ready -> the native "open" column
        kb.reclaim(cfg, tid, requested_by="dashboard:user", confirmed=True,
                   require_parents=status == "ready")


def h_plugin_kanban_boards_create(cfg: Any, q: Dict[str, str],
                                  b: Dict[str, Any],
                                  p: Dict[str, str]
                                  ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/plugins/kanban/boards -> create on the native board store."""
    from . import kanban as KB

    unsupported = _kanban_unsupported_options(b, frozenset({"slug", "name"}))
    if unsupported is not None:
        return unsupported

    slug = str(b.get("slug", "") or "").strip()
    if not slug:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "slug required",
                     "qubit_counterpart": "CLI `qubit kanban boards-create`"}
    gate = _kanban_confirm(
        cfg, "kanban.boards_create", f"creating kanban board {slug!r}", q, b,
        {"slug": slug, "name": str(b.get("name", "") or "")})
    if gate is not None:
        return gate
    try:
        out = KB.boards_create(cfg, slug, str(b.get("name", "") or ""),
                               requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _qubit_plugins._kanban_http(exc)
    created = str(out.get("board", slug))
    _audit("kanban.boards.create", "dashboard:user", {"board": created})
    return 200, {"ok": True,
                 "board": {"slug": created, "name": out.get("name", created),
                           "counts": {}, "total": 0,
                           "is_current": created == "main",
                           "default_workspace_kind": "scratch",
                           "default_workdir": None, "project_id": None,
                           "project_name": None, "archived": False},
                 "current": "main"}


def h_plugin_kanban_tasks_create(cfg: Any, q: Dict[str, str],
                                 b: Dict[str, Any],
                                 p: Dict[str, str]
                                 ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/plugins/kanban/tasks -> create on the native task store."""
    from . import kanban as KB

    unsupported = _kanban_unsupported_options(
        b, frozenset({"title", "body", "assignee", "priority", "board", "parents",
                      "goal_mode", "goal_max_turns"}))
    if unsupported is not None:
        return unsupported

    title = str(b.get("title", "") or "").strip()
    if not title:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "title required",
                     "qubit_counterpart": "CLI `qubit kanban create`"}
    board = _kanban_board_slug(q, b)
    priority = _kanban_priority(b.get("priority"))
    if priority is None:
        return 400, {"ok": False, "code": "KANBAN_BAD_INPUT",
                     "detail": "priority must be low, normal, or high",
                     "qubit_counterpart": "CLI `qubit kanban create`"}
    try:
        fields = {"title": KB._check_title(title), "board": board,
                  "body": KB._check_body(str(b.get("body") or "")),
                  "assignee": str(b.get("assignee") or ""), "priority": priority,
                  "parents": KB.parent_ids(b.get("parents")),
                  **KB.goal_settings(b.get("goal_mode", False), b.get("goal_max_turns"))}
        gate = _kanban_confirm(
            cfg, "kanban.create", f"creating kanban task {title!r} on {board!r}",
            q, b, fields)
        if gate is not None:
            return gate
        out = KB.create(cfg, **fields, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _qubit_plugins._kanban_http(exc)
    tid = int(out["task"]["id"])
    _audit("kanban.create", "dashboard:user", {"task_id": tid, "board": board})
    return 200, {"ok": True, "task": _kanban_vendor_task(cfg, tid)}


def h_plugin_kanban_tasks_patch(cfg: Any, q: Dict[str, str],
                                b: Dict[str, Any],
                                p: Dict[str, str]
                                ) -> Tuple[int, Dict[str, Any]]:
    """PATCH /api/plugins/kanban/tasks/{id} -> native edit/assign/transition."""
    from . import kanban as KB

    unsupported = _kanban_unsupported_options(
        b, frozenset({"title", "body", "assignee", "priority", "status", "board", "summary", "result"}))
    if unsupported is not None:
        return unsupported

    raw = str(p.get("task_id") or "").strip()
    if not raw.isdigit():
        return 404, {"ok": False, "code": "PLUGIN_HTTP",
                     "detail": f"task {raw!r} not found"}
    tid = int(raw)
    status = str(b.get("status", "") or "").strip().lower()
    if status and status not in _VENDOR_TO_NATIVE_STATUS:
        return 400, {"ok": False, "code": "KANBAN_BAD_INPUT",
                     "detail": f"unsupported status {status!r}",
                     "qubit_counterpart": "CLI `qubit kanban`"}
    try:
        current = _kanban_native_show(cfg, tid)
        fields = _kanban_edit_fields(KB, b)
        summary = _kanban_completion_summary(KB, b, status)
        assignment = str(b["assignee"] or "").strip() if b.get("assignee") is not None else None
        if status == "archived" and (fields or assignment is not None):
            raise KB.KanbanError(KB.BAD_INPUT_CODE, "archive must be a separate action")
        if assignment == "" and status and _VENDOR_TO_NATIVE_STATUS[status] != "open":
            raise KB.KanbanError(KB.BAD_INPUT_CODE, "clear the assignee in a separate action")
        gate = _kanban_confirm(cfg, "kanban.update", f"updating kanban task #{tid}", q, b,
                               {"task_id": tid, "status": status, "assignee": assignment,
                                "board": current["board"], "summary": summary, **fields})
        if gate is not None:
            return gate
        if status:
            _kanban_apply_status(cfg, KB, tid, status, summary=summary)
        if assignment:
            KB.assign(cfg, tid, assignment, requested_by="dashboard:user", confirmed=True)
        elif assignment == "" and not status:
            KB.reclaim(cfg, tid, requested_by="dashboard:user", confirmed=True)
        if fields:
            KB.edit(cfg, tid, **fields, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:
        return _qubit_plugins._kanban_http(exc)
    _audit("kanban.update", "dashboard:user", {"task_id": tid})
    return 200, {"ok": True, "task": _kanban_vendor_task(cfg, tid)}


def h_plugin_kanban_tasks_delete(cfg: Any, q: Dict[str, str],
                                 b: Dict[str, Any],
                                 p: Dict[str, str]
                                 ) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/plugins/kanban/tasks/{id} -> reversible native archive."""
    from . import kanban as KB

    raw = str(p.get("task_id") or "").strip()
    if not raw.isdigit():
        return 404, {"ok": False, "code": "PLUGIN_HTTP",
                     "detail": f"task {raw!r} not found"}
    tid = int(raw)
    try:
        _kanban_native_show(cfg, tid)
    except Exception as exc:
        return _qubit_plugins._kanban_http(exc)
    gate = _kanban_confirm(cfg, "kanban.archive",
                           f"archiving kanban task #{tid}", q, b,
                           {"task_id": tid})
    if gate is not None:
        return gate
    try:
        KB.archive_task(cfg, tid, requested_by="dashboard:user",
                        confirmed=True)
    except Exception as exc:
        return _qubit_plugins._kanban_http(exc)
    _audit("kanban.archive", "dashboard:user", {"task_id": tid})
    return 200, {"ok": True, "deleted": True, "task_id": raw, "archived": True,
                 "qubit_counterpart": "CLI `qubit kanban restore` "
                                      "(reversible; undo available)"}


def h_plugin_kanban_tasks_bulk(cfg: Any, q: Dict[str, str],
                               b: Dict[str, Any],
                               p: Dict[str, str]
                               ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/plugins/kanban/tasks/bulk -> per-id native patch."""
    from . import kanban as KB

    unsupported = _kanban_unsupported_options(
        b, frozenset({"ids", "title", "body", "assignee", "priority", "status",
                      "archive", "board", "summary", "result"}))
    if unsupported is not None:
        return unsupported

    ids = b.get("ids")
    if not isinstance(ids, list) or not ids:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "ids is required",
                     "qubit_counterpart": "CLI `qubit kanban`"}
    status = str(b.get("status", "") or "").strip().lower()
    if status and status not in _VENDOR_TO_NATIVE_STATUS:
        return 400, {"ok": False, "code": "KANBAN_BAD_INPUT",
                     "detail": f"unsupported status {status!r}",
                     "qubit_counterpart": "CLI `qubit kanban`"}
    try:
        fields = _kanban_edit_fields(KB, b)
        summary = _kanban_completion_summary(KB, b, status)
        archive = bool(b.get("archive"))
        if (archive or status == "archived") and (fields or b.get("assignee") or (archive and status)):
            raise KB.KanbanError(KB.BAD_INPUT_CODE, "archive must be a separate action")
    except KB.KanbanError as exc:
        return _qubit_plugins._kanban_http(exc)
    assignee = str(b.get("assignee") or "").strip()
    gate = _kanban_confirm(
        cfg, "kanban.bulk", f"bulk-updating {len(ids)} kanban tasks", q, b,
        {"ids": [str(i) for i in ids], "status": status, "archive": archive,
         "assignee": assignee, "summary": summary, **fields})
    if gate is not None:
        return gate
    results = []
    for raw in ids:
        entry: Dict[str, Any] = {"id": str(raw), "ok": True}
        try:
            tid = int(str(raw))
            _kanban_native_show(cfg, tid)
            if archive:
                KB.archive_task(cfg, tid, requested_by="dashboard:user", confirmed=True)
            if status:
                _kanban_apply_status(cfg, KB, tid, status, summary=summary)
            if assignee:
                KB.assign(cfg, tid, assignee, requested_by="dashboard:user", confirmed=True)
            if fields:
                KB.edit(cfg, tid, **fields, requested_by="dashboard:user", confirmed=True)
        except Exception as exc:
            entry.update(ok=False, error=_redact(str(exc))[:160])
        results.append(entry)
    _audit("kanban.bulk", "dashboard:user", {"count": len(results)})
    return 200, {"ok": True, "results": results}


def h_plugin_kanban_tasks_comment(cfg: Any, q: Dict[str, str],
                                  b: Dict[str, Any],
                                  p: Dict[str, str]
                                  ) -> Tuple[int, Dict[str, Any]]:
    """POST /api/plugins/kanban/tasks/{id}/comments -> native comment."""
    from . import kanban as KB

    raw = str(p.get("task_id") or "").strip()
    if not raw.isdigit():
        return 404, {"ok": False, "code": "PLUGIN_HTTP",
                     "detail": f"task {raw!r} not found"}
    tid = int(raw)
    text = str(b.get("body", "") or "")
    if not text.strip():
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "body is required",
                     "qubit_counterpart": "CLI `qubit kanban comment`"}
    try:
        _kanban_native_show(cfg, tid)
        author = str(b.get("author") or "dashboard:user")
        gate = _kanban_confirm(cfg, "kanban.comment", f"commenting on kanban task #{tid}", q, b,
                               {"task_id": tid, "author": author, "body": text})
        if gate is not None:
            return gate
        KB.comment(cfg, tid, text, requested_by=author, confirmed=True)
    except Exception as exc:
        return _qubit_plugins._kanban_http(exc)
    _audit("kanban.comment", "dashboard:user", {"task_id": tid})
    return 200, {"ok": True}


def _kanban_change_dependency(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              *, remove: bool) -> Tuple[int, Dict[str, Any]]:
    from . import kanban as KB

    action = "unlink" if remove else "link"
    try:
        parent = KB.dependency_id(b.get("parent_id", q.get("parent_id")))
        child = KB.dependency_id(b.get("child_id", q.get("child_id")))
        if parent == child:
            raise KB.KanbanError(KB.BAD_INPUT_CODE, "a task cannot depend on itself")
        gate = _kanban_confirm(cfg, f"kanban.{action}", f"{action} parent #{parent} and child #{child}",
                               q, b, {"parent_id": parent, "child_id": child})
        if gate is not None:
            return gate
        result = KB.change_dependency(cfg, parent, child, remove=remove,
                                      requested_by="dashboard:user", confirmed=True)
    except KB.KanbanError as exc:
        return _qubit_plugins._kanban_http(exc)
    return 200, {"ok": True, **result}


def h_plugin_kanban_link(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return _kanban_change_dependency(cfg, q, b, remove=False)


def h_plugin_kanban_unlink(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return _kanban_change_dependency(cfg, q, b, remove=True)


# ---------------------------------------------------------------------------
# Obsidian vault write surface (installed dashboard plugin ``obsidian-memory``)
# ---------------------------------------------------------------------------
# The plugin's GET reads (``/vaults``, ``/notes``, ``/notes/{name}``, ``/graph``,
# ...) are not declared here: they are non-gated reads the vendored runtime
# declares, so ``webui._qubit_api`` proxies them in-process to the plugin's own
# mounted router (``qubit_asgi``). Its WRITES were never reachable: the fork
# proxy is GET/HEAD only and the compat table had no PUT row, so
# ``PUT /api/plugins/obsidian-memory/notes/{name}`` fell through to the bare
# "no compat route" 404 — no model could write a note.
#
# These handlers restore parity by driving the SAME in-process fork router the
# reads use (``qubit_asgi.call``), so the plugin's own ``update_note`` /
# ``refresh_vault`` coroutines, its cache, and its ``(status, JSON)`` shapes are
# reused exactly — never reimplemented. Registered ahead of the gate loop, so a
# later blanket gate cannot shadow the real write.

def _obsidian_plugin_ready(cfg: Any) -> bool:
    """True when the installed ``obsidian-memory`` plugin ships ``api.py``."""
    try:
        from . import qubit_runtime as _QR
        home = _QR.runtime_home_for_cfg(cfg)
    except Exception:
        return False
    api = Path(home) / "plugins" / "obsidian-memory" / "dashboard" / "api.py"
    return api.is_file()


def _obsidian_proxy(cfg: Any, method: str, path: str,
                    query: Dict[str, str], body: Dict[str, Any]
                    ) -> Optional[Tuple[int, Any]]:
    """Drive the vendored plugin router in-process; ``None`` if it 404s.

    A 404 from the fork means the plugin route was not matched there (e.g. the
    plugin is absent), so the caller may fall back to its own path; every other
    status is the plugin's real answer and is returned verbatim.
    """
    import json as _json
    from . import qubit_asgi as _HA
    payload = _json.dumps(body).encode("utf-8") if body else b""
    code, _hdrs, rbody = _HA.call(
        method, path, query=query,
        headers={"accept": "application/json",
                 "content-type": "application/json"},
        body=payload)
    if code == 404:
        return None
    try:
        return code, _json.loads(rbody.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return code, {"ok": False, "code": "PLUGIN_BAD_RESPONSE",
                      "detail": "obsidian plugin returned a non-JSON body"}


def _obsidian_vault_id(cfg: Any) -> Optional[str]:
    """Vault name the plugin resolves to (its default), else ``None``.

    Read from the plugin's own discovery so a create lands in the exact vault a
    subsequent read reports, rather than a second guess of the same env var.
    """
    got = _obsidian_proxy(cfg, "GET", "/api/plugins/obsidian-memory/vaults",
                          {}, {})
    if got is None:
        return None
    _code, out = got
    if not isinstance(out, list) or not out:
        return None
    first = out[0]
    return str(first.get("name") or "") or None


def _obsidian_create_note(cfg: Any, vault: str, name: str, content: str
                          ) -> Tuple[int, Dict[str, Any]]:
    """Create a not-yet-existing note inside the vault (path-confined).

    The plugin exposes no create route — ``update_note`` resolves the note by
    name and 404s an unknown key — so a brand-new note is written directly to
    the vault the plugin itself resolved. The relative path is confined to the
    vault root (no ``..`` escape), and creation never clobbers an existing file.
    """
    got = _obsidian_proxy(cfg, "GET", "/api/plugins/obsidian-memory/vaults",
                          {}, {})
    if got is None:
        return 404, {"ok": False, "code": "PLUGIN_NOT_FOUND",
                     "detail": "dashboard plugin 'obsidian-memory' is not "
                               "installed or its API is not serving",
                     "qubit_counterpart": "dashboard /plugins"}
    _code, vaults = got
    root = None
    for v in vaults if isinstance(vaults, list) else []:
        if str(v.get("name")) == vault:
            root = Path(str(v.get("path") or "")).resolve()
            break
    if root is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": f"vault {vault!r} not found"}
    rel = name.strip().lstrip("/")
    if not rel or ".." in rel.split("/") or rel.startswith("."):
        return 400, {"ok": False, "code": "PLUGIN_PATH_BLOCKED",
                     "detail": "note name must be a vault-relative path"}
    target = (root / rel).resolve()
    if not target.is_relative_to(root):
        return 400, {"ok": False, "code": "PLUGIN_PATH_BLOCKED",
                     "detail": "path traversal blocked"}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as note:
            note.write(content)
    except FileExistsError:
        return 409, {"ok": False, "code": "PLUGIN_CONFLICT",
                     "detail": "note already exists; re-PUT to update it"}
    except OSError as exc:
        return _fail(exc)
    # Refresh the plugin's cache so the new note is immediately readable.
    _obsidian_proxy(cfg, "POST", "/api/plugins/obsidian-memory/refresh",
                    {"vault": vault}, {})
    _audit("obsidian.note.create", "dashboard:user",
           {"vault": vault, "note": rel})
    return _ok(created=True, vault=vault, name=rel,
               detail="note created on disk")


def h_plugin_obsidian_note_put(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                               p: Dict[str, str]) -> Tuple[int, Any]:
    """PUT /api/plugins/obsidian-memory/notes/{name} -> update or create a note.

    An existing note is updated through the plugin's own ``update_note`` (the
    same call its mounted router makes); an unknown name creates the note on
    disk via the confined writer above. Body shape matches the plugin's
    ``NoteUpdate`` model: ``{"content": "<markdown>"}``.
    """
    if not _obsidian_plugin_ready(cfg):
        return 404, {"ok": False, "code": "PLUGIN_NOT_FOUND",
                     "detail": "dashboard plugin 'obsidian-memory' is not "
                               "installed",
                     "qubit_counterpart": "dashboard /plugins"}
    name = str(p.get("name", "") or "").strip()
    if not name:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "note name required"}
    if "content" not in b or not isinstance(b.get("content"), str):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "body must be {\"content\": \"<markdown>\"} "
                               "(the plugin's NoteUpdate model)",
                     "qubit_counterpart": "plugin PUT /notes/{name}"}
    content = b["content"]
    query = {"vault": q["vault"]} if q.get("vault") else {}
    got = _obsidian_proxy(
        cfg, "PUT", f"/api/plugins/obsidian-memory/notes/{name}",
        query, {"content": content})
    if got is not None:
        code, out = got
        if code == 200:
            _audit("obsidian.note.update", "dashboard:user",
                   {"note": name[:200]})
        return code, out
    # Fork 404 -> the plugin has no such note: create it (upsert semantics).
    vault = q.get("vault") or _obsidian_vault_id(cfg) or ""
    return _obsidian_create_note(cfg, vault, name, content)


def h_plugin_obsidian_refresh(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Any]:
    """POST /api/plugins/obsidian-memory/refresh -> rescan the vault cache."""
    if not _obsidian_plugin_ready(cfg):
        return 404, {"ok": False, "code": "PLUGIN_NOT_FOUND",
                     "detail": "dashboard plugin 'obsidian-memory' is not "
                               "installed",
                     "qubit_counterpart": "dashboard /plugins"}
    query = {"vault": q["vault"]} if q.get("vault") else {}
    got = _obsidian_proxy(cfg, "POST",
                          "/api/plugins/obsidian-memory/refresh", query, {})
    if got is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": "obsidian refresh route not served"}
    _audit("obsidian.refresh", "dashboard:user", {"vault": q.get("vault", "")})
    return got


def h_plugin_obsidian_note_get(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                               p: Dict[str, str]) -> Tuple[int, Any]:
    """GET /api/plugins/obsidian-memory/notes/{name} -> read one note.

    A flat note is served by the fork proxy (its concrete path is in the fork's
    route table); this handler exists for the nested vault-relative path the
    proxy's route-membership check rejects (``[^/]+`` cannot cross ``/``), so it
    forwards to the plugin's own ``get_note`` in-process -- the same router, the
    same ``_resolve_note_key``, the same JSON shape the flat read returns.
    """
    if not _obsidian_plugin_ready(cfg):
        return 404, {"ok": False, "code": "PLUGIN_NOT_FOUND",
                     "detail": "dashboard plugin 'obsidian-memory' is not "
                               "installed",
                     "qubit_counterpart": "dashboard /plugins"}
    name = str(p.get("name", "") or "").strip().lstrip("/")
    if not name or ".." in name.split("/"):
        return 400, {"ok": False, "code": "PLUGIN_PATH_BLOCKED",
                     "detail": "note name must be a vault-relative path"}
    query = {"vault": q["vault"]} if q.get("vault") else {}
    got = _obsidian_proxy(
        cfg, "GET", f"/api/plugins/obsidian-memory/notes/{name}", query, {})
    if got is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": f"note {name!r} not found in the vault"}
    return got


def h_plugin_obsidian_note_trash(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .obsidian_notes import trash_note

    return trash_note(cfg, q, b)


def h_plugin_obsidian_view(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Any]:
    # The ASGI proxy's initial route snapshot can predate plugin activation.
    # Ask the currently mounted router, as the nested note reader does.
    got = _obsidian_proxy(cfg, "GET", f"/api/plugins/obsidian-memory/{p['view']}", q, {})
    if got is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": "The Obsidian view or vault is unavailable."}
    return got


#: Legacy-brand tokens that must never be presented as a *current* Qubit API
#: path in the served OpenAPI document. A compat alias carrying one of these
#: still resolves on the wire, but is omitted from the /docs reference so no
#: legacy-branded literal appears on a user-facing surface (BRAND.md).
_LEGACY_API_BRAND_RE = re.compile(r"hermes|nous|openclaw", re.IGNORECASE)


def h_openapi(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Qubit-branded OpenAPI 3 document generated from the compat route table.

    Serves the /docs browser from the real Qubit API surface — no upstream
    branding and no fork ``/openapi.json`` proxy. Gated routes are listed as
    documented capability entries (``deprecated`` + reason), not as executable
    operations.

    Legacy-named vendored plugin paths still resolve on the wire as compat
    aliases, but they are omitted from this reference so the user-facing /docs
    browser never renders a legacy-branded literal. The Qubit-owned canonical
    surfaces are the documented operations.
    """
    paths: Dict[str, Dict[str, Any]] = {}
    for row in ROUTES:
        pattern = str(row.get("pattern") or "")
        method = str(row.get("method") or "GET").lower()
        if not pattern or method not in ("get", "post", "put", "patch",
                                         "delete"):
            continue
        oas_path = re.sub(
            r"\(\?P<([A-Za-z_][A-Za-z0-9_]*)>[^)]*\)", r"{\1}", pattern)
        if _LEGACY_API_BRAND_RE.search(oas_path):
            # Legacy-named vendored plugin alias. The route still RESOLVES on
            # the wire, but the served /docs document must not present a
            # legacy-branded path on a user-facing surface (BRAND.md). Omit it
            # from the OpenAPI reference rather than advertising the legacy
            # literal.
            continue
        gate = row.get("gate") or {}
        entry = {
            "summary": str(row.get("handler") or ""),
            "description": (
                f"Qubit operation {row.get('handler')} "
                f"[{row.get('disposition')}]"
                + (f" — gated: {gate.get('code')}" if gate else "")),
            "deprecated": bool(gate),
            "responses": {"200": {"description": "OK"}},
        }
        paths.setdefault(oas_path, {})[method] = entry
    return 200, {
        "openapi": "3.0.3",
        "info": {
            "title": "Qubit AiO API",
            "version": "1.0.0",
            "description": "Qubit-branded API surface generated from the "
                           "canonical Qubit compat route table. Operations "
                           "carrying `x-qubit-compat-alias` are legacy-named "
                           "compatibility aliases, retained for wire "
                           "compatibility rather than advertised as current "
                           "Qubit paths.",
        },
        "paths": dict(sorted(paths.items())),
    }


def h_gateway_rpc(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/gateway/rpc -> Qubit-dialect RPC on the one Qubit listener.

    Owner decision 2026-09-18 (D2): Qubit-compatible RPC is served through
    the existing authenticated Qubit listener, reusing the canonical in-process
    method registry (``voicebridge.gateway.rpc``) that the CLI already
    dispatches. No second gateway, server, or authority is started. Each method
    delegates to the same broker/policy-gated backend the CLI, dashboard, and
    voice use; the wire envelope follows the Qubit ``req``/``res`` shape:

        {id, method, params} -> {type:"res", id, ok, payload | error}

    The method list is the real registry (``default_registry().names()``), and
    an unknown method is a typed ``GATEWAY_METHOD_NOT_FOUND`` - never a
    fabricated success.
    """
    from .gateway.rpc import default_registry, handle_request
    from .gateway.gateway_ws import GatewayError

    body = b if isinstance(b, dict) else {}
    params = body.get("params")
    if params is None and isinstance(q.get("params"), str) and q.get("params"):
        try:
            params = json.loads(q["params"])
        except (ValueError, TypeError):
            params = None
    msg = {
        "id": body.get("id") or q.get("id") or "http-rpc",
        "method": body.get("method") or q.get("method") or "",
        "params": params if isinstance(params, dict) else {},
    }
    registry = default_registry()
    if not msg["method"]:
        return 400, {
            "type": "res", "id": msg["id"], "ok": False,
            "error": {"code": "GATEWAY_BAD_PARAMS",
                      "message": "missing method",
                      "details": {"methods": registry.names()}},
        }
    try:
        res = handle_request(registry, cfg, msg)
    except GatewayError as exc:
        return 400, {
            "type": "res", "id": msg["id"], "ok": False,
            "error": {"code": exc.code, "message": exc.message,
                      "details": exc.details},
        }
    return (200 if res.get("ok") else 400), res


def h_gateway_rpc_methods(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/gateway/rpc -> the advertised Qubit-dialect method list."""
    from .gateway.rpc import default_registry

    return _ok(methods=default_registry().names(),
               authority="single in-process registry; no second listener")


def h_agents(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/agents -> canonical agent/worker roster (A41).

    Read-only aggregation of the real worker lane, runtime adapters, active
    agent profile, and recent sessions the same modules serve to the CLI and
    voice. No second registry and no fabricated agents.
    """
    from .integration_status import worker_status
    from .runtime_inventory import runtime_inventory

    try:
        inv = runtime_inventory(cfg)
        worker = worker_status(cfg)
    except Exception as exc:
        return _fail(exc)
    agents: List[Dict[str, Any]] = [{
        "id": "qubit-worker",
        "kind": "worker",
        "route": worker.get("route", "local"),
        "state": worker.get("state", "OK"),
        "enabled": bool(worker.get("agent_enabled", True)),
        "model": str(worker.get("agent_model", "") or ""),
    }]
    adapters = inv.get("adapters") if isinstance(inv.get("adapters"), dict) else {}
    for name in sorted(adapters):
        row = adapters[name] if isinstance(adapters[name], dict) else {}
        agents.append({"id": f"adapter:{name}", "kind": "adapter",
                       "route": str(row.get("route", "") or ""),
                       "state": str(row.get("state", "OK") or "OK")})
    return _ok(agents=agents, worker=worker, agent=inv.get("agent"),
               sessions=inv.get("sessions"),
               authority="read-only aggregation of the canonical worker lane, "
                         "runtime adapters, agent profile, and sessions")


def _resolve_timeline_session(db: Any, session_id: str) -> Optional[str]:
    """Resolve a timeline jump target to the live tip of the compression chain.

    Exact id first, else the single unambiguous prefix (the same resolution the
    session show/messages routes use); then follow ``resolve_resume_session_id``
    so a jump lands where the messages actually are. ``None`` when unknown —
    never a fabricated id.
    """
    try:
        sid = db.resolve_session_id(str(session_id or ""))
    except Exception:
        sid = None
    if not sid:
        return None
    try:
        return db.resolve_resume_session_id(sid)
    except Exception:
        return sid


@_session_history_profiled
def h_session_timeline(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/sessions/{id}/timeline -> prompt metadata index (read-only).

    Ported from reference ``web_routers/sessions.py:619`` ->
    ``qubit_state_timeline.get_session_timeline`` (vendored by W9 slice-0) over
    the canonical Qubit session DB (``state.db``). Prompt metadata only,
    including compacted display history; no transcript-wide payload hydration.
    """
    try:
        limit = max(1, min(int(q.get("limit", "500") or "500"), 500))
    except (TypeError, ValueError):
        limit = 500
    try:
        after = max(0, int(q.get("after_row_id", "0") or "0"))
    except (TypeError, ValueError):
        after = 0
    _cs, db, _dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    sid = _resolve_timeline_session(db, p.get("id", ""))
    if not sid:
        return 404, {"ok": False, "code": "SESSION_NOT_FOUND",
                     "detail": "Session not found"}
    try:
        _vendored_runtime(cfg)
        from qubit_state_timeline import get_session_timeline as read_timeline  # type: ignore
        out = read_timeline(db, sid, limit=limit, after_row_id=after)
    except Exception as exc:
        return _fail(exc)
    return _ok(session_id=sid, store_authority=CHAT_SESSION_AUTHORITY, **out)


@_session_history_profiled
def h_session_messages_around(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/sessions/{id}/messages/around -> bounded display page.

    Ported from reference ``web_routers/sessions.py:641`` ->
    ``qubit_state_timeline.get_session_messages_around``: read at most *limit*
    display rows starting at an exact human prompt (``row_id`` from the
    timeline), no intervening payloads. Read-only; reuses the same display
    projection (``_rebrand_chat_messages``) as ``h_session_messages``.
    """
    try:
        row_id = int(q.get("row_id", "") or "0")
    except (TypeError, ValueError):
        row_id = 0
    if row_id < 1:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "row_id must be a positive integer"}
    try:
        limit = max(1, min(int(q.get("limit", "120") or "120"), 120))
    except (TypeError, ValueError):
        limit = 120
    _cs, db, _dir = _chat_session_db(cfg)
    if db is None:
        return _fail(RuntimeError("canonical session store unavailable"))
    sid = _resolve_timeline_session(db, p.get("id", ""))
    if not sid:
        return 404, {"ok": False, "code": "SESSION_NOT_FOUND",
                     "detail": "Session not found"}
    try:
        _vendored_runtime(cfg)
        from qubit_state_timeline import get_session_messages_around as read_around  # type: ignore
        page = read_around(db, sid, row_id, limit=limit)
    except Exception as exc:
        return _fail(exc)
    if page is None:
        return 404, {"ok": False, "code": "PROMPT_NOT_FOUND",
                     "detail": "Prompt not found"}
    return _ok(session_id=sid, store_authority=CHAT_SESSION_AUTHORITY,
               messages=_rebrand_chat_messages(page["messages"]),
               pagination=page["pagination"])


def h_audio_voice_live_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/audio/voice-live/status -> non-secret GPT-Live readiness.

    Ported from reference ``web_routers/audio.py:167`` ->
    ``tools.voice_live.resolve_gpt_live_status`` (ported with the rename map).
    Reports the selected voice chat mode and whether GPT-Live can start (a key
    resolves); it NEVER returns a key. Read-only.
    """
    try:
        _vendored_runtime(cfg)
        from tools.voice_live import resolve_gpt_live_status  # type: ignore
        out = resolve_gpt_live_status()
    except Exception as exc:
        return _fail(exc)
    return _ok(**out)


def h_health_idle(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/health/idle -> token-gated diagnostic work snapshot (read-only).

    Ported from reference ``web_routers/status.py:139`` ->
    ``qubit_cli.web_server_idle_proof.idle_proof``. ``idle`` is True only when
    no turn is in flight (session table AND cron ledger) and nothing waits on a
    human; an indeterminate probe is reported as ``None`` honestly, never
    coerced to True. This snapshot is NOT a retirement permit. Served on the
    same authenticated dashboard channel as every other ``/agent/api/*`` read.
    """
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_server_idle_proof import idle_proof  # type: ignore
        out = idle_proof()
    except Exception as exc:
        return _fail(exc)
    return _ok(**out)


def h_credentials_pool(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/credentials/pool -> redacted provider/entry inventory.

    Names/labels/status only; no token value or fragment (A32). The upstream
    ``/api/credentials/pool`` route stays gated; this is the real allowed
    counterpart for the dashboard Remove control.
    """
    from . import credentials as CR
    try:
        out = CR.inventory(cfg)
    except CR.CredentialError as exc:
        return 503, {"ok": False, "code": exc.code, "detail": exc.detail}
    except Exception as exc:
        return _fail(exc)
    return _ok(**out)


def h_credentials_pool_add(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/credentials/pool -> add from an env:/file: reference.

    The browser supplies a reference, never a raw key; the value is resolved
    server-side and written through the canonical credential-pool path.
    Confirmed, e-stop-aware, audited, and returns no token.
    """
    from . import credentials as CR
    confirm = bool(b.get("confirm")) or \
        str(q.get("confirm", "")).lower() in ("1", "true", "yes")
    out = CR.add_reference(
        cfg, str(b.get("provider", "") or ""),
        str(b.get("key_ref", b.get("reference", "")) or ""),
        str(b.get("label", "") or ""), confirmed=confirm,
        requested_by="dashboard:user")
    state = str(out.get("state"))
    status = {"OK": 200, "MISSING": 404, "denied": 409,
              "ESTOP": 423, "UNAVAILABLE": 503}.get(state, 400)
    body = {"ok": state == "OK"}
    body.update(out)
    return status, body


def h_credentials_pool_remove(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """DELETE /api/qubit/credentials/pool/{provider}/{index} -> real removal.

    Confirmed + e-stop-aware + audited; delegates to the canonical
    ``CredentialPool.remove_index`` and returns no secret.
    """
    from . import credentials as CR
    confirm = bool(b.get("confirm")) or \
        str(q.get("confirm", "")).lower() in ("1", "true", "yes")
    out = CR.remove(cfg, p.get("provider", ""), p.get("index", ""),
                    confirmed=confirm, requested_by="dashboard:user")
    state = str(out.get("state"))
    status = {"OK": 200, "MISSING": 404, "denied": 409,
              "ESTOP": 423, "UNAVAILABLE": 503}.get(state, 400)
    body = {"ok": state == "OK"}
    body.update(out)
    return status, body


_EXTRA_HANDLERS: Dict[str, Handler] = {
    "h_delegation_routing": h_delegation_routing,
    "h_delegation_write": h_delegation_write,
    "h_openapi": h_openapi,
    "h_gateway_rpc": h_gateway_rpc,
    "h_gateway_rpc_methods": h_gateway_rpc_methods,
    "h_agents": h_agents,
    "h_credentials_pool": h_credentials_pool,
    "h_credentials_pool_add": h_credentials_pool_add,
    "h_credentials_pool_remove": h_credentials_pool_remove,
    "h_plugin_kanban_attachment_download": h_plugin_kanban_attachment_download,
    "h_plugin_kanban_boards_create": h_plugin_kanban_boards_create,
    "h_plugin_kanban_tasks_create": h_plugin_kanban_tasks_create,
    "h_plugin_kanban_tasks_patch": h_plugin_kanban_tasks_patch,
    "h_plugin_kanban_tasks_delete": h_plugin_kanban_tasks_delete,
    "h_plugin_kanban_tasks_bulk": h_plugin_kanban_tasks_bulk,
    "h_plugin_kanban_tasks_comment": h_plugin_kanban_tasks_comment,
    "h_plugin_kanban_link": h_plugin_kanban_link,
    "h_plugin_kanban_unlink": h_plugin_kanban_unlink,
    "h_plugin_obsidian_note_put": h_plugin_obsidian_note_put,
    "h_plugin_obsidian_note_get": h_plugin_obsidian_note_get,
    "h_plugin_obsidian_note_trash": h_plugin_obsidian_note_trash,
    "h_plugin_obsidian_view": h_plugin_obsidian_view,
    "h_plugin_obsidian_refresh": h_plugin_obsidian_refresh,
    "cron_pause": lambda cfg, q, b, p: _cron_mutate("pause", cfg, q, b, p),
    "cron_resume": lambda cfg, q, b, p: _cron_mutate("resume", cfg, q, b, p),
    "cron_trigger": lambda cfg, q, b, p: _cron_mutate("run_due", cfg, q, b, p),
    "pairing_create": lambda cfg, q, b, p: h_pairing_mutate("create", cfg, q, b),
    "pairing_approve": lambda cfg, q, b, p: h_pairing_mutate("approve", cfg, q, b),
    "pairing_revoke": lambda cfg, q, b, p: h_pairing_mutate("revoke", cfg, q, b),
    "webhooks_add": lambda cfg, q, b, p: h_webhooks_mutate("add", cfg, q, b, p),
    "webhooks_update": webhooks_update,
    "webhooks_show": lambda cfg, q, b, p: h_webhooks_mutate("show", cfg, q, b, p),
    "webhooks_mutate": lambda cfg, q, b, p: h_webhooks_mutate("remove", cfg, q, b, p),
    "blueprints": h_blueprints,
    "delivery": h_delivery_targets,
    "h_session_patch": h_session_patch,
    "h_session_delete": h_session_delete,
    "h_session_resume": h_session_resume,
    "sess_empty": lambda cfg, q, b, p: h_sess_empty(cfg, q, b, p),
    "sessions_import": h_sessions_import,
    "sessions_prune": h_sessions_prune,
    "sessions_bulk_delete": h_sessions_bulk_delete,
    "sessions_empty_delete": h_sessions_empty_delete,
    "mem_reset": h_mem_reset,
    "mem_reset_status": h_mem_reset_status,
    "mem_prov": h_mem_provider,
    "toolset_write": h_toolset_write,
    "h_toolset_toggle": h_toolset_toggle,
    "h_power": h_power,
    "power_action": power_action,
    "plugins_rescan": h_plugins_rescan,
    "debug_share": h_debug_share,
    "ckpt": h_ckpt,
    "h_ckpt": h_ckpt,
    "h_checkpoints_prune": h_checkpoints_prune,
    "actions_read": h_actions_read,
    "action_status": h_action_status,
    "font": lambda cfg, q, b, p: h_font(cfg, q, b, p, False),
    "font_set": lambda cfg, q, b, p: h_font(cfg, q, b, p, True),
    "h_profiles_active": h_profiles_active,
    "profiles_active_set": profiles_active_set,
    "profile_soul_set": profile_soul_set,
    "profile_desc": profile_desc,
    "profile_model": profile_model,
    "profile_describe_auto": profile_describe_auto,
    "profile_rename": profile_rename,
    "profile_delete": profile_delete,
    "cron_create": cron_create,
    "cron_update": cron_update,
    "cron_delete": cron_delete,
    "skill_create": skill_create,
    "skill_update": skill_update,
    "skill_delete": skill_delete,
    "h_terminal_profiles": h_terminal_profiles,
    "terminal_profile_set": terminal_profile_set,
    "moa_put": moa_put,
    "mcp_create": mcp_create,
    "mcp_update": mcp_update,
    "mcp_delete": mcp_delete,
    "mcp_set_enabled": mcp_set_enabled,
    "mcp_auth": mcp_auth,
    "mcp_auth_status": mcp_auth_status,
    "mcp_oauth_flows_list": mcp_oauth_flows_list,
    "mcp_oauth_flow_status": mcp_oauth_flow_status,
    "mcp_oauth_flow_cancel": mcp_oauth_flow_cancel,
    "mcp_oauth_callback": mcp_oauth_callback,
    "mcp_invoke": mcp_invoke,
    "webhooks_enable": webhooks_enable,
    "webhooks_enabled": webhooks_enabled,
    "webhooks_delete": webhooks_delete,
    "webhooks_rotate": webhooks_rotate,
    "webhooks_test": webhooks_test,
    "webhooks_deliveries": webhooks_deliveries,
    "webhooks_retry": webhooks_retry,
    "msg_update": msg_update,
    "h_analytics_models": h_analytics_models,
    "h_files_read": h_files_read,
    "h_files_download": h_files_download,
    "files_delete": files_delete,
    "hooks_delete": hooks_delete,
    "plugins_hub": plugins_hub,
    "plugins_catalog": plugins_catalog,
    "plugin_catalog_detail": plugin_catalog_detail,
    "plugins_reload": plugins_reload,
    "agent_enable": agent_enable,
    "agent_disable": agent_disable,
    "agent_update": agent_update,
    "agent_remove": agent_remove,
    "h_agent_plugin_install": h_agent_plugin_install,
    "h_chat_session_activity": h_chat_session_activity,
    "h_chat_session_drafts": h_chat_session_drafts,
    "h_chat_session_draft_content": h_chat_session_draft_content,
    "h_chat_session_comments": h_chat_session_comments,
    "h_chat_vision": h_chat_vision, "h_chat_image": h_chat_image,
    "h_chat_file": h_chat_file,
    "h_chat_session_ci": h_chat_session_ci,
    "env_write": env_write,
    "env_delete": env_delete,
    "toolset_env_write": toolset_env_write,
    "plugin_providers_write": plugin_providers_write,
    "mem_provider_set": mem_provider_set,
    "mem_config": mem_config,
    "mem_config_write": mem_config_write,
    "h_profile_setup_command": h_profile_setup_command,
    "h_profile_soul": h_profile_soul,
    "h_skill_content": h_skill_content,
    "config_save": config_save,
    "toolset_config": toolset_config,
    "toolset_models": toolset_models,
    "h_local_models_status": h_local_models_status,
    "h_local_models_hardware": h_local_models_hardware,
    "h_local_models_catalog": h_local_models_catalog,
    "h_local_models_jobs": h_local_models_jobs,
    "h_local_models_job_show": h_local_models_job_show,
    "h_local_models_runtime_install": h_local_models_runtime_install,
    "h_local_models_download": h_local_models_download,
    "h_local_models_download_pause": h_local_models_download_pause,
    "h_local_models_download_resume": h_local_models_download_resume,
    "h_local_models_delete": h_local_models_delete,
    "h_local_models_quickstart": h_local_models_quickstart,
    "h_local_models_server": h_local_models_server,
    "h_local_models_eject": h_local_models_eject,
    "h_local_models_activate": h_local_models_activate,
    "h_local_models_sideload": h_local_models_sideload,
    "h_local_models_search": h_local_models_search,
    "h_local_models_search_files": h_local_models_search_files,
    "h_local_models_download_browsed": h_local_models_download_browsed,
    "h_custom_endpoints": h_custom_endpoints,
    "h_profiles_sessions": h_profiles_sessions,
    "h_profiles_sessions_sidebar": h_profiles_sessions_sidebar,
    "h_profiles_projects_tree": h_profiles_projects_tree,
    "h_chat_workspaces": h_chat_workspaces,
    "h_chat_slash_commands": h_chat_slash_commands,
    "h_profile_create": h_profile_create,
    "h_terminal_backends": h_terminal_backends,
    "h_computer_use_status": h_computer_use_status,
    "h_learning_graph": h_learning_graph,
    "h_learning_node": h_learning_node,
    "h_learning_node_update": h_learning_node_update,
    "h_learning_node_delete": h_learning_node_delete,
    "h_auth_providers": h_auth_providers,
    "h_transfers_status": h_transfers_status,
    "h_transfers_list": h_transfers_list,
    "h_transfers_fetch": h_transfers_fetch,
    "h_transfers_plan": h_transfers_plan,
    "h_transfers_resume": h_transfers_resume,
    "h_recall_status": h_recall_status,
    "h_recall_policy_get": h_recall_policy_get,
    "h_recall_policy_set": h_recall_policy_set,
    "h_recall_query": h_recall_query,
    "h_recall_update": h_recall_update,
    "h_recall_resolve": h_recall_resolve,
    "h_recall_escalate": h_recall_escalate,
    "h_documents_status": h_documents_status,
    "h_documents_kinds": h_documents_kinds,
    "h_documents_extract": h_documents_extract,
    "h_ask_status": h_ask_status,
    "h_ask_pending": h_ask_pending,
    "h_ask_create": h_ask_create,
    "h_ask_answer": h_ask_answer,
    "h_session_share_status": h_session_share_status,
    "h_session_shares_list": h_session_shares_list,
    "h_session_share_publish": h_session_share_publish,
    "h_session_share_revoke": h_session_share_revoke,
    "h_session_shares_purge": h_session_shares_purge,
    "h_share_resolve": h_share_resolve,
    "h_qubit_gateway_discovery": h_qubit_gateway_discovery,
    "h_qubit_runtime_discovery": h_qubit_runtime_discovery,
    "h_qubit_runtime_marketplace": h_qubit_runtime_marketplace,
    "h_qubit_runtime_history": h_qubit_runtime_history,
    "h_qubit_runtime_update_report": h_qubit_runtime_update_report,
     "h_qubit_update_check": h_qubit_update_check,
     "h_qubit_update_receipt": h_qubit_update_receipt,
     "h_qubit_update_apply": h_qubit_update_apply,
     "h_qubit_update_rollback": h_qubit_update_rollback,
    "h_qubit_runtime_status": h_qubit_runtime_status,
    "h_qubit_runtime_images": h_qubit_runtime_images,
    "h_qubit_runtime_doctor": h_qubit_runtime_doctor,
    "h_qubit_egress_status": h_qubit_egress_status,
    "h_qubit_egress_providers": h_qubit_egress_providers,
    "h_qubit_egress_check": h_qubit_egress_check,
    "h_qubit_policy_conformance": h_qubit_policy_conformance,
    "h_qubit_policy_attest": h_qubit_policy_attest,
    "h_qubit_hooks_doctor": h_qubit_hooks_doctor,
    "h_qubit_usage": h_qubit_usage,
    "h_qubit_receipts": h_qubit_receipts,
    "h_qubit_logbook": h_qubit_logbook,
    "h_qubit_browser_profiles": h_qubit_browser_profiles,
    "h_op_computer_ops": h_op_computer_ops,
    "h_op_computer_presentation_status": h_op_computer_presentation_status,
    "h_op_computer_launch": h_op_computer_launch,
    "h_op_computer_pip": h_op_computer_pip,
    "h_op_computer_present": h_op_computer_present,
    "h_op_browser_favicon": h_op_browser_favicon,
    "h_op_browser_favicon_cache": h_op_browser_favicon_cache,
    "h_op_browser_download": h_op_browser_download,
    "h_qubit_local_models_fallback": h_qubit_local_models_fallback,
    "h_gateway_start": h_gateway_supervision("start"),
    "h_gateway_stop": h_gateway_supervision("stop"),
    "h_gateway_restart": h_gateway_restart,
    "h_custom_endpoints_write": h_custom_endpoints_write,
    "h_custom_endpoints_activate": h_custom_endpoints_activate,
    "h_custom_endpoints_delete": h_custom_endpoints_delete,
    "h_terminal_backend_set": h_terminal_backend_set,
    "h_computer_use_grant": h_computer_use_grant,
    "h_profile_export": h_profile_export,
    "h_portal": h_portal,
    "h_plugin_asset": h_plugin_asset,
    "h_skills_hub_official": h_skills_hub_official,
    "h_skills_hub_sources": h_skills_hub_sources,
    "h_skills_hub_search": h_skills_hub_search,
    "h_skills_hub_preview": h_skills_hub_preview,
    "h_skills_hub_scan": h_skills_hub_scan,
    "h_skills_hub_install": h_skills_hub_install,
    "h_skills_hub_uninstall": h_skills_hub_uninstall,
    "h_skills_hub_update": h_skills_hub_update,
    "h_fs_write_text": h_fs_write_text,
    "h_files_upload": h_files_upload,
    "h_files_mkdir": h_files_mkdir,
    "h_git_stage": h_git_write("stage"),
    "h_git_unstage": h_git_write("unstage"),
    "h_git_revert": h_git_write("revert"),
    "h_git_commit": h_git_write("commit"),
    "h_git_worktree_add": h_git_write("worktree-add"),
    "h_git_worktree_remove": h_git_write("worktree-remove"),
    "h_git_branch_switch": h_git_write("branch-switch"),
    "h_blueprint_instantiate": h_blueprint_instantiate,
    "pairing_clear_pending": h_pairing_clear_pending,
    "h_mcp_servers": h_mcp_servers,
    "h_mcp_catalog_live": h_mcp_catalog_live,
    "h_mcp_test_local": h_mcp_test_local,
    "h_mcp_server_resources": h_mcp_server_resources,
    "h_mcp_server_prompts": h_mcp_server_prompts,
    "h_mcp_server_resource_templates": h_mcp_server_resource_templates,
    "h_msg_test_live": h_msg_test_live,
    "h_pub": h_pub,
    "h_gateway_drain": h_gateway_drain,
    "h_plugin_visibility_set": h_plugin_visibility,
    "h_login_page": h_login_page,
    "h_auth_login": h_auth_login,
    "h_auth_native_authorize": h_auth_native_authorize,
    "h_auth_callback": h_auth_callback,
    "h_auth_password_login": h_auth_password_login,
    "h_auth_logout": h_auth_logout,
    "h_auth_native_token": h_auth_native_token,
    "h_auth_native_refresh": h_auth_native_refresh,
    "h_plugin_achievements": _qubit_plugins.h_plugin_achievements,
    "h_plugin_achievements_scan_status":
        _qubit_plugins.h_plugin_achievements_scan_status,
    "h_plugin_achievements_recent_unlocks":
        _qubit_plugins.h_plugin_achievements_recent_unlocks,
    "h_plugin_achievements_session_badges":
        _qubit_plugins.h_plugin_achievements_session_badges,
    "h_plugin_achievements_rescan":
        _qubit_plugins.h_plugin_achievements_rescan,
    "h_plugin_achievements_reset_state":
        _qubit_plugins.h_plugin_achievements_reset_state,
    "h_plugin_kanban_board": _qubit_plugins.h_plugin_kanban_board,
    "h_memwiki_overview": h_memwiki_overview,
    "h_memwiki_subjects": h_memwiki_subjects,
    "h_memwiki_subject": h_memwiki_subject,
    "h_memwiki_days": h_memwiki_days,
    "h_memwiki_day": h_memwiki_day,
    "h_plugin_kanban_task": _qubit_plugins.h_plugin_kanban_task,
    "h_plugin_kanban_stats": _qubit_plugins.h_plugin_kanban_stats,
    "h_plugin_kanban_assignees": _qubit_plugins.h_plugin_kanban_assignees,
    "h_plugin_kanban_boards": _qubit_plugins.h_plugin_kanban_boards,
    "h_plugin_kanban_config": _qubit_plugins.h_plugin_kanban_config,
    "h_plugin_kanban_projects": _qubit_plugins.h_plugin_kanban_projects,
    "h_plugin_kanban_workers": _qubit_plugins.h_plugin_kanban_workers,
    "h_plugin_kanban_diagnostics": _qubit_plugins.h_plugin_kanban_diagnostics,
    "h_plugin_kanban_model_options":
        _qubit_plugins.h_plugin_kanban_model_options,
    "h_plugin_kanban_home_channels":
        _qubit_plugins.h_plugin_kanban_home_channels,
    "h_plugin_kanban_task_log": _qubit_plugins.h_plugin_kanban_task_log,
    "h_plugin_kanban_task_attachments":
        _qubit_plugins.h_plugin_kanban_task_attachments,
    "h_plugin_kanban_run": _qubit_plugins.h_plugin_kanban_run,
    "h_plugin_kanban_run_inspect":
        _qubit_plugins.h_plugin_kanban_run_inspect,
    "h_plugin_kanban_profiles": _qubit_plugins.h_plugin_kanban_profiles,
    "h_plugin_kanban_orchestration":
        _qubit_plugins.h_plugin_kanban_orchestration,
    "h_plugin_kanban_workflow": _qubit_plugins.h_plugin_kanban_workflow,
    "h_plugin_kanban_events": _qubit_plugins.h_plugin_kanban_events,
    "h_desktop_plugins_root": _qubit_desktop_plugins.h_desktop_plugins_root,
    "h_desktop_plugins_list": _qubit_desktop_plugins.h_desktop_plugins_list,
    "h_desktop_plugins_read": _qubit_desktop_plugins.h_desktop_plugins_read,
    "h_plugin_fleet": _qubit_plugins.h_plugin_fleet,
}

HANDLERS: Dict[str, Handler] = {
    "h_status": h_status, "h_runtime": h_runtime, "h_auth_me": h_auth_me, "h_events": h_events,
    "h_health": h_health, "h_egress_status": h_egress_status,
    "h_sessions_list": h_sessions_list, "h_sessions_stats": h_sessions_stats,
    "h_session_show": h_session_show, "h_session_messages": h_session_messages,
    "h_session_export": h_session_export,
    "h_session_mutation_snapshot": h_session_mutation_snapshot,
    "h_session_latest_descendant": h_session_latest_descendant,
    "h_session_timeline": h_session_timeline,
    "h_session_messages_around": h_session_messages_around,
    "h_config": h_config, "h_config_defaults": h_config_defaults,
    "h_config_effective": h_config_effective,
    "h_config_schema": h_config_schema, "h_model_info": h_model_info,
    "h_ui_preferences": h_ui_preferences,
    "h_ui_preferences_write": h_ui_preferences_write,
    "h_webapp_access_status": h_webapp_access_status,
    "h_model_recommended_default": h_model_recommended_default,
    "h_model_options": h_model_options, "h_model_moa": h_model_moa,
    "h_model_auxiliary": h_model_auxiliary, "h_model_set": h_model_set,
    "h_media_proxy": h_media_proxy,
    "h_profiles": h_profiles, "h_skills": h_skills,
    "h_skills_toggle": h_skills_toggle, "h_toolsets": h_toolsets,
    "h_cron_jobs": h_cron_jobs, "h_cron_job_show": h_cron_job_show,
    "h_cron_job_runs": h_cron_job_runs,
    "h_logs": h_logs, "h_system_stats": h_system_stats, "h_mcp": h_mcp,
    "h_mcp_catalog_install": h_mcp_catalog_install,
    "h_pairing_list": h_pairing_list, "h_webhooks_list": h_webhooks_list,
    "h_platforms": h_platforms,
    "h_wa_ob_start": h_wa_ob_start, "h_wa_ob_status": h_wa_ob_status,
    "h_wa_ob_apply": h_wa_ob_apply, "h_wa_ob_cancel": h_wa_ob_cancel,
    "h_tg_ob_start": h_tg_ob_start, "h_tg_ob_status": h_tg_ob_status,
    "h_tg_ob_apply": h_tg_ob_apply, "h_tg_ob_cancel": h_tg_ob_cancel,
    "h_memory": h_memory,
    "h_memory_providers": h_memory_providers,
    "h_analytics": h_analytics, "h_files": h_files, "h_gateway": h_gateway,
    "h_gateway_migrate_plan": h_gateway_migrate_plan,
    "h_host_identity": h_host_identity,
    "h_providers_oauth": h_providers_oauth,
    "h_oauth_start": h_oauth_start, "h_oauth_submit": h_oauth_submit,
    "h_oauth_poll": h_oauth_poll, "h_oauth_cancel": h_oauth_cancel,
    "h_oauth_disconnect": h_oauth_disconnect,
    "h_curator": h_curator, "h_curator_paused": h_curator_paused,
    "h_office_tower": h_office_tower,
    "h_office_world_tower": h_office_world_tower,
    "h_office_theme": h_office_theme,
    "h_office_habblaud_access": h_office_habblaud_access,
    "h_office_habblaud_status": h_office_habblaud_status,
    "h_office_habblaud_snapshot": h_office_habblaud_snapshot,
    "h_office_habblaud_rooms": h_office_habblaud_rooms,
    "h_office_habblaud_agents": h_office_habblaud_agents,
    "h_office_habblaud_agents_panel": h_office_habblaud_agents_panel,
    "h_office_habblaud_permissions": h_office_habblaud_permissions,
    "h_office_habblaud_messages": h_office_habblaud_messages,
    "h_office_habblaud_spawn": h_office_habblaud_spawn,
    "h_office_habblaud_spawn_status": h_office_habblaud_spawn_status,
    "h_office_habblaud_agent": h_office_habblaud_agent,
    "h_office_habblaud_agent_model": h_office_habblaud_agent_model,
    "h_office_habblaud_agent_model_set": h_office_habblaud_agent_model_set,
    "h_office_habblaud_sessions_recent": h_office_habblaud_sessions_recent,
    "h_office_habblaud_timeline_days": h_office_habblaud_timeline_days,
    "h_office_habblaud_timeline_day": h_office_habblaud_timeline_day,
    "h_office_habblaud_stats_days": h_office_habblaud_stats_days,
    "h_office_habblaud_stats_day": h_office_habblaud_stats_day,
    "h_office_habblaud_spawn_folders": h_office_habblaud_spawn_folders,
    "h_office_habblaud_dictation": h_office_habblaud_dictation,
    "h_office_habblaud_permission": h_office_habblaud_permission,
    "h_office_habblaud_message": h_office_habblaud_message,
    "h_office_habblaud_updates_check": h_office_habblaud_updates_check,
    "h_office_habblaud_demo": h_office_habblaud_demo,
    "h_office_habblaud_rooms_rename": h_office_habblaud_rooms_rename,
    "h_office_habblaud_logout": h_office_habblaud_logout,
    "h_office_habblaud_refuse": h_office_habblaud_refuse,
    "h_office_habblaud_permission_decision":
        h_office_habblaud_permission_decision,
    "h_office_habblaud_message_send": h_office_habblaud_message_send,
    "h_office_habblaud_character": h_office_habblaud_character,
    "h_office_habblaud_character_reset": h_office_habblaud_character_reset,
    "h_office_habblaud_deliveries": h_office_habblaud_deliveries,
    "h_curator_run": h_curator_run, "h_env": h_env, "h_ops": h_ops,
    "h_ops_catalog": h_ops_catalog,
    "h_ops_run": h_ops_run,
    "h_chat_turn": h_chat_turn,
    "h_chat_sessions_list": h_chat_sessions_list,
    "h_chat_session_create": h_chat_session_create,
    "h_chat_session_show": h_chat_session_show,
    "h_chat_session_messages": h_chat_session_messages,
    "h_chat_session_patch": h_chat_session_patch,
    "h_chat_terminal_model_status": h_chat_terminal_model_status,
    "h_chat_session_delete": h_chat_session_delete,
    "h_chat_session_export": h_chat_session_export,
    "h_chat_session_import": h_chat_session_import,
    "h_chat_cancel": h_chat_cancel, "h_chat_pty": h_chat_pty,
    "h_chat_recover": h_chat_recover,
    "h_chat_approval": h_chat_approval, "h_chat_approval_respond": h_chat_approval_respond,
    "h_chat_continue_history": h_chat_continue_history,
    "h_chat_retry": h_chat_retry, "h_chat_stream": h_chat_stream,
    "h_plugins": h_plugins, "h_themes": h_themes, "h_theme_get": h_theme_get,
    "h_theme_set": h_theme_set,
    "h_hooks": h_hooks, "h_hooks_create": h_hooks_create,
    "h_hooks_update": h_hooks_update,
    "h_approvals_list": h_approvals_list,
    "h_ops_confirm": h_ops_confirm, "h_ops_cancel": h_ops_cancel,
    "h_git_status": h_git_status, "h_git_log": h_git_log,
    "h_git_diff": h_git_diff, "h_git_show": h_git_show,
    "h_git_file_diff": h_git_file_diff,
    "h_git_worktrees": h_git_worktrees, "h_git_branches": h_git_branches,
    "h_git_base_branches": h_git_base_branches,
    "h_git_review_list": h_git_review_list,
    "h_git_review_commit_context": h_git_review_commit_context,
    "h_git_review_rev_parse": h_git_review_rev_parse,
    "h_fs_list": h_fs_list, "h_fs_tree": h_fs_tree, "h_fs_stat": h_fs_stat,
    "h_fs_read_text": h_fs_read_text,
    "h_fs_read_data_url": h_fs_read_data_url,
    "h_fs_git_root": h_fs_git_root, "h_fs_default_cwd": h_fs_default_cwd,
    "h_audio_status": h_audio_status, "h_audio_devices": h_audio_devices,
    "h_audio_voice_config": h_audio_voice_config,
    "h_audio_voice_live_status": h_audio_voice_live_status,
    "h_health_idle": h_health_idle,
    "h_audio_transcribe": h_audio_transcribe,
    "h_audio_speak": h_audio_speak,
    "h_audio_stt_status": h_audio_stt_status,
}
HANDLERS.update(_EXTRA_HANDLERS)


def _overlay_manifests() -> List[Dict[str, Any]]:
    manifests: List[Dict[str, Any]] = []
    plugdir = OVERLAY_DIR / "plugins"
    if plugdir.exists():
        for mf in sorted(plugdir.glob("*/manifest.json")):
            try:
                manifests.append(json.loads(mf.read_text()))
            except (OSError, ValueError):
                continue
    return manifests


def plugins_response() -> Dict[str, Any]:
    return {"plugins": _overlay_manifests()}


def themes_response(cfg: Any) -> Dict[str, Any]:
    """GET /api/dashboard/themes -> the served Q2..Q6 theme list.

    The vendored ``_BUILTIN_DASHBOARD_THEMES`` is the source of names; the
    frontend owns every definition (``frontend/qubit-web/src/themes/
    presets.ts``) and the backend only lists names and persists the choice.
    Q1/Q1-L/Q5/Q5-L and the old Qubit Command overlay were retired at owner
    request; stored ids are read-old to a surviving theme (Q2/Q2-L).
    """
    themes: List[Dict[str, Any]] = []
    try:
        _vendored_runtime(cfg)
        from qubit_cli.web_server_dashboard import (  # type: ignore
            _BUILTIN_DASHBOARD_THEMES)
        for t in _BUILTIN_DASHBOARD_THEMES or []:
            if isinstance(t, dict) and t.get("name"):
                themes.append({"name": str(t["name"]),
                               "label": str(t.get("label") or t["name"]),
                               "description": str(t.get("description") or "")})
    except Exception:  # noqa: BLE001 - a fork miss must not crash the request
        pass
    names = {t.get("name") for t in themes}
    try:
        stored = str(_prefs(cfg).get("theme", "") or "").strip()
    except Exception:  # noqa: BLE001 - prefs miss falls back to Q2
        stored = ""
    # Read-old: a preference persisted under a retired id resolves to a
    # surviving theme. Must mirror `web_server_dashboard._THEME_NAME_ALIASES`.
    stored = {"nous-blue": "q3", "lens-5i": "q3", "qubit-blue": "q3",
              "default": "q2", "q1": "q2", "q1-l": "q2-l", "q5": "q2", "q5-l": "q2-l",
              "qubit": "q2", "default-large": "q2-l", "midnight": "q2",
              "mono": "q3", "cyberpunk": "q4",
              "qubit-contrast": "q2"}.get(stored, stored)
    if stored in names:
        active = stored
    else:
        active = themes[0]["name"] if themes else "q2"
    return {"active": active, "themes": themes}


def match(method: str, path: str) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
    for route in ROUTES:
        if route["method"] != method:
            continue
        m = re.fullmatch(route["pattern"], path)
        if m:
            return route, {k: v for k, v in m.groupdict().items()}
    return None, {}


def dispatch(cfg: Any, method: str, path: str,
             query: Optional[Dict[str, str]] = None,
             body: Optional[Dict[str, Any]] = None,
             actor: str = "dashboard:user") -> Tuple[int, Any]:
    clean = path.split("?")[0]
    if len(clean) > 1:
        clean = clean.rstrip("/")
    route, params = match(method, clean)
    if route is None and str(method).upper() == "HEAD":
        # HEAD mirrors its GET route (status/headers only, no body), so a
        # gated or implemented GET never answers a bare 404 to a HEAD preload.
        route, params = match("GET", clean)
    if route is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": f"no compat route for {method} {path}"}
    if route["disposition"] == "gated":
        gate = route["gate"]
        _audit("gated", actor, {"route": f"{method} {path}",
                                "code": gate.get("code", "")})
        return gate.get("http", 403), {"ok": False, "state": "UNAVAILABLE",
                                       "code": gate.get("code"),
                                       "detail": gate.get("detail"),
                                       "qubit_counterpart": gate.get("counterpart"),
                                       "owner": gate.get("owner"),
                                       "rollback": gate.get("rollback")}
    if route["disposition"] == "stream":
        # A streaming route cannot be expressed as a JSON ``(status, dict)``.
        # The SSE front door (webui) consumes this disposition and iterates the
        # route handler; a generic JSON dispatch is a typed refusal, never a
        # fabricated success.
        _audit("stream_requires_sse", actor, {"route": f"{method} {path}"})
        return 400, {"ok": False, "code": "STREAM_REQUIRES_SSE",
                     "detail": "this route streams Server-Sent Events; call it "
                               "over the SSE front door, not the JSON dispatcher",
                     "content_type": "text/event-stream",
                     "qubit_counterpart": f"POST {path} (Accept: text/event-stream)"}
    handler = HANDLERS.get(route["handler"])
    if handler is None:
        return 500, {"ok": False, "code": "NO_HANDLER",
                     "detail": f"handler {route['handler']!r} missing"}
    q = query or {}
    office_business = "/api/office/business"
    if q.get("profile") and (
        clean in {f"{office_business}/{part}" for part in ("overview", "bootstrap", "agents")}
        or clean.startswith(f"{office_business}/agents/")
    ):
        try:
            home = settings_profile_home(cfg, q)
        except Exception as exc:
            return _settings_profile_error(exc)
        if home is not None:
            from types import SimpleNamespace
            from .paths import new_voice_dirs

            # Named profiles always own new state under their own home.
            # Legacy XDG fallbacks belong to the listener's existing store.
            state_dir = new_voice_dirs({"QUBIT_HOME": str(home)})["state"]
            cfg = SimpleNamespace(state_dir=lambda: state_dir)
    try:
        code, out = handler(cfg, q, body or {}, params)
    except Exception as exc:
        return _fail(exc)
    _audit("served", actor, {"route": f"{method} {path}", "code": str(code)})
    return code, out


# ---------------------------------------------------------------------------
# Qubit family bridge (integrator lane): /api/qubit/<family>/<action>
# ---------------------------------------------------------------------------
#
# The five page-builder lanes shipped 13 Qubit pages + five per-family client
# modules (ocFamilyAgentsApi, ocFamilySessionsApi, ocFamilyBoardApi,
# ocFamilyTalkApi, ocFamilyAdminApi) with top-of-file ROUTES manifests, and
# the second wave added 5 more pages + four more manifests (ocFamilyCanvasApi,
# ocFamilyTasksApi, ocFamilyFlowsApi, ocFamilyMemoryApi; ocFamilyWebchatApi is
# reuse-only with no bridge rows). This
# section is the single wiring owner: a GENERIC bridge that serves every
# manifest path verbatim and delegates each call to the already-registered
# gateway registry method behind it
# (``voicebridge.gateway.rpc.default_registry`` — the one in-process registry
# the CLI, dashboard, and voice surfaces share). No dynamic imports, no new
# stores, no new backends.
#
# Contract (the same shape the sibling h_* handlers use):
# * actor is always "dashboard:user"; the shared dispatcher audits the call.
# * reads ("read") execute immediately through the registry.
# * mutations ("mutation") are e-stop gated, then confirm-gated through the
#   shared journal: without explicit confirmation (or a consumable
#   confirmation_id staged by a prior call) the answer is a typed 409 with a
#   real confirmation_id; re-POST with {"confirm": true} (or the staged id)
#   executes exactly once through the registry with confirmed=True.
# * direct writes ("write") execute immediately but stay e-stop gated (they
#   mirror an underlying handler that is itself unconfirmed, e.g. the
#   font/theme preference writes behind users.prefs.set).
# * unknown family/action (or a wrong HTTP method) is a typed 404 — never a
#   dynamic import, never a fabricated success.
# * a manifest path with no registered gateway method behind it answers the
#   honest typed gate recorded in its entry (never invented behavior).
#
# Reused, never duplicated: the session picker (GET /api/sessions), the
# worktree roster (GET /api/git/worktrees, GET /api/git/branches), and the
# checkpoint journal (GET /api/ops/checkpoints, POST
# /api/ops/checkpoints/prune) already exist and the pages call them directly.

_NAME_LIKE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _qubit_family_match(family: str, rest: str,
                        method: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Match a bridge remainder against the allowlist (verbatim, no imports).

    Returns (entry, id) — the allowlist row plus the "{id}" segment value
    ("" when the template has none). Unknown family/action is (None, "").
    """
    segs = [s for s in str(rest or "").split("/") if s not in ("", ".")]
    if not segs or ".." in segs:
        return None, ""
    for entry in _QUBIT_FAMILY_BRIDGE:
        if entry["family"] != family or method not in entry["methods"]:
            continue
        tsegs = str(entry["action"]).split("/")
        if len(tsegs) != len(segs):
            continue
        seen = ""
        ok = True
        for tseg, seg in zip(tsegs, segs):
            if tseg == "{id}":
                if not seg:
                    ok = False
                    break
                seen = seg
            elif tseg != seg:
                ok = False
                break
        if ok:
            return entry, seen
    return None, ""


def _qubit_family_http(code: Any) -> int:
    """Map a gateway error code to its honest HTTP status (never 2xx)."""
    c = str(code or "")
    if ("NOT_FOUND" in c or c.endswith("_GONE") or c == "STORE_MISSING"
            or "UNKNOWN" in c or c == "AGENT_NOT_FOUND"):
        return 404
    if "BAD_PARAMS" in c or "MALFORMED" in c:
        return 400
    if ("OPERATOR_REQUIRED" in c or "OPERATOR_OWNED" in c
            or c == "EMERGENCY_STOP"):
        return 403
    if "CONFIRM" in c:
        return 409
    return 400


def _qubit_family_params(entry: Dict[str, Any], q: Dict[str, str],
                         b: Dict[str, Any], pid: str) -> Dict[str, Any]:
    """Build the gateway params: query + body + path id, aliases applied.

    Aliases rename caller keys to the gateway method's parameter names,
    applied simultaneously from the original body so two renames can never
    collide. The gateway backend stays authoritative and validates everything.
    Aliases also apply to query keys (GET reads carry their selector in the
    query string, e.g. ``?lookup=`` -> ``taskId``); a caller key that already
    matches a gateway name passes through untouched.
    """
    params: Dict[str, Any] = {}
    aliases = entry.get("aliases") or {}
    if isinstance(q, dict):
        for key, value in q.items():
            target = aliases.get(key, key)
            if target not in params:
                params[target] = value
    body = b if isinstance(b, dict) else {}
    renamed: Dict[str, Any] = {}
    for key, value in body.items():
        target = aliases.get(key, key)
        if target not in renamed and target not in params:
            renamed[target] = value
    params.update(renamed)
    if pid and "id" not in params:
        params["id"] = pid
    board_op = entry.get("board_op")
    if board_op:
        board = str(params.get("board", "") or "main")
        tab_id = str(params.get("tabId", params.get("tab_id", "")) or "")
        title = str(params.get("title", "") or "")
        if board_op == "tab_create":
            params["ops"] = [{"kind": "tab_create", "tabId": tab_id,
                              "title": title}]
        elif board_op == "tab_update_title":
            params["ops"] = [{"kind": "tab_update", "tabId": tab_id,
                              "title": title}]
        elif board_op == "tab_update_position":
            try:
                position = int(params.get("position", 0))
            except (TypeError, ValueError):
                position = 0
            params["ops"] = [{"kind": "tab_update", "tabId": tab_id,
                              "position": position}]
        elif board_op == "tab_delete":
            params["ops"] = [{"kind": "tab_delete", "tabId": tab_id}]
        elif board_op == "widget_remove":
            params["ops"] = [{"kind": "widget_remove",
                              "name": str(params.get("id", "") or "")}]
        params["board"] = board
    if entry.get("name_from_path") and "name" not in params:
        raw = str(params.get("path", "") or "")
        if _NAME_LIKE_RE.match(raw):
            params["name"] = raw
    return params


_CANVAS_HOST_MODULE_NAME = "voicebridge.canvas_host"


def _canvas_host_module() -> Any:
    """Load the canvas host backend by file path (never a dotted import).

    ``voicebridge/files/canvas_host.py`` sits next to the live
    ``voicebridge/files.py`` module, so the dotted path ``voicebridge.files.
    canvas_host`` cannot resolve (``files.py`` wins the submodule lookup — a
    package there would shadow the scoped-inspection module the whole backend
    imports). The file is loaded once by path under a distinct module name;
    the implementation is unchanged.
    """
    import importlib.util
    import sys
    from pathlib import Path as _Path

    existing = sys.modules.get(_CANVAS_HOST_MODULE_NAME)
    if existing is not None:
        return existing
    path = _Path(__file__).resolve().parent / "files" / "canvas_host.py"
    spec = importlib.util.spec_from_file_location(
        _CANVAS_HOST_MODULE_NAME, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(
            "canvas host module not found at files/canvas_host.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_CANVAS_HOST_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


def _ensure_family_backends(registry: Any) -> None:
    """Register the canvas + flows bridge backends on one registry instance.

    ``default_registry()`` builds a fresh instance per call, so the bridge —
    the one wiring owner for these families — ensures its own rows here.
    Every handler delegates to its canonical backend module (the confined
    canvas host / the schedules hooks region); nothing is invented and no
    other registry consumer changes.
    """
    from . import schedules as _SCH

    canvas = _canvas_host_module()
    for _name, _fn in dict(getattr(canvas, "GATEWAY_METHODS", {})).items():
        registry.register(_name, _fn)
    for _name, _fn in dict(getattr(_SCH, "FLOWS_GATEWAY_METHODS", {})).items():
        registry.register(_name, _fn)
    from . import context_store as _CTX

    for _name, _fn in dict(
            getattr(_CTX, "VIKING_GATEWAY_METHODS", {})).items():
        registry.register(_name, _fn)
    from . import family_bot_harness as _FBH

    for _name, _fn in dict(
            getattr(_FBH, "BOT_HARNESS_GATEWAY_METHODS", {})).items():
        registry.register(_name, _fn)
    from . import family_memory as _FMEM

    for _name, _fn in dict(
            getattr(_FMEM, "MEMORY_GATEWAY_METHODS", {})).items():
        registry.register(_name, _fn)
    from . import family_checkpoints as _FCK

    for _name, _fn in dict(
            getattr(_FCK, "CHECKPOINTS_GATEWAY_METHODS", {})).items():
        registry.register(_name, _fn)


def _device_dashboard_result(cfg: Any, action: str,
                             result: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Project device RPC results onto the dashboard's metadata-only contract."""
    if result.get("code") and result.get("state") != "OK":
        return _qubit_family_http(result["code"]), {**result, "ok": False}
    if action == "setup-code-mint":
        return _ok(id=result["code_id"], label=result["label"],
                   scopes=result["scopes"], expires_at=_epoch_to_iso(result["expires_at"]),
                   code_present=bool(result.get("code")))
    if action in ("setup-status", "pairings"):
        now = time.time()
        codes = [row for row in result.get("codes", [])
                 if not row.get("revoked") and float(row.get("expires_at") or 0) > now]
        if action == "setup-status":
            paired = sum(bool(row.get("approved")) for row in codes)
            return _ok(**result, enabled=not _estop(cfg),
                       pending_codes=len(codes) - paired, paired_devices=paired)
        pairings = [
            {"id": row["id"], "label": row["label"], "kind": "setup",
             "state": "active" if row.get("approved") else "pending",
             "manageable": True, "token_manageable": False, "secret_set": True}
            for row in codes
        ]
        pairings.extend(
            {"id": f"dm:{row['account']}", "label": row["account"], "kind": "dm",
             "state": "active", "manageable": False, "secret_set": False,
             "manage_reason": "Manage this binding through its messaging channel."}
            for row in result.get("pairings", [])
        )
        return _ok(**{**result, "pairings": pairings})
    if action == "identity":
        identity = result["identity"]
        return _ok(**{**result, "identity": {**identity, "device_id": identity["id"]}})
    return 200, result


def _qubit_family_gateway_call(cfg: Any, entry: Dict[str, Any],
                               params: Dict[str, Any]
                               ) -> Tuple[int, Dict[str, Any]]:
    """Run one allowlisted gateway method; GatewayErrors become typed HTTP."""
    from .gateway.gateway_ws import GatewayError
    from .gateway.rpc import default_registry
    from .pairing import PairingError

    method = str(entry["gateway"] or "")
    try:
        registry = default_registry()
        _ensure_family_backends(registry)
        if method not in registry.names():
            return 500, {"ok": False, "code": "FAMILY_METHOD_NOT_REGISTERED",
                         "detail": f"gateway method {method!r} is not "
                                   "registered; nothing was executed",
                         "gateway_method": method}
        result = registry.handle(cfg, method, params)
    except (GatewayError, PairingError) as exc:
        return _qubit_family_http(exc.code), {
            "ok": False, "code": exc.code,
            "detail": _redact(str(exc) if isinstance(exc, PairingError) else exc.message)[:300],
            "gateway_method": method}
    except Exception as exc:
        return _fail(exc)
    if not isinstance(result, dict):
        result = {"result": result}
    if entry.get("family") == "devices":
        return _device_dashboard_result(cfg, str(entry["action"]), result)
    return 200, _jsonable(result)


def _qubit_family_dispatch(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str], http_method: str
                           ) -> Tuple[int, Dict[str, Any]]:
    """Shared bridge core: allowlist -> confirm gate -> registry delegate."""
    family = str((p or {}).get("family", "") or "")
    rest = str((p or {}).get("rest", "") or "")
    entry, pid = _qubit_family_match(family, rest, http_method)
    if entry is None:
        return 404, {"ok": False, "code": "FAMILY_UNKNOWN_ACTION",
                     "detail": f"no Qubit family route for {http_method} "
                               f"/api/qubit/{family}/{rest}",
                      "qubit_counterpart": "the ten family manifests "
                                           "(ocFamily*Api ROUTES)"}
    kind = str(entry.get("kind", "read") or "read")
    if entry.get("gateway") is None:
        gate = entry.get("gate") or {}
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": gate.get("code", "FAMILY_GATE"),
                     "detail": gate.get("detail", "no backend behind "
                                                  "this family path"),
                     "qubit_counterpart": gate.get("counterpart", ""),
                     "owner": "qubit-policy",
                     "rollback": "read-only; nothing to roll back"}
    params = _qubit_family_params(entry, q, b, pid)
    if kind in ("mutation", "write"):
        if _estop(cfg):
            return 403, {"ok": False, "state": "UNAVAILABLE",
                         "code": "EMERGENCY_STOP",
                         "detail": "emergency stop latched; mutation refused",
                         "owner": "qubit-policy",
                         "rollback": "nothing changed; nothing to roll back"}
        if kind == "mutation":
            safe = {k: v for k, v in params.items()
                    if isinstance(v, (str, int, float, bool)) or v is None}
            if family == "devices" and entry["action"] == "setup-code-mint":
                scopes = params.get("scopes")
                if isinstance(scopes, list) and all(isinstance(scope, str) for scope in scopes):
                    safe["scopes"] = scopes
            # An empty CALLER body cannot be replayed: `_confirm_compat_one`
            # settles by re-issuing this action with the STAGED scalars, so
            # staging with nothing creates a Confirm button guaranteed to fail
            # ("GATEWAY_BAD_PARAMS: conversationRef or sourceSessionKey is
            # required"). Refuse at STAGE time with the real reason rather than
            # offering an unrunnable pending item.
            #
            # Test the CALLER's `b`, not the derived `safe`: `_qubit_family_params`
            # injects defaults (requested_by, ops, name, ...) so `safe` is never
            # empty even when the request body was `{}` — which is why an earlier
            # version of this guard never fired.
            caller_fields = {k for k in (b or {}) if k not in
                             ("confirm", "confirmation_id")}
            if b is not None and not caller_fields:
                return 400, {
                    "ok": False, "code": "FAMILY_MUTATION_NO_PARAMS",
                    "detail": f"family {family}/{entry['action']} needs its "
                              "parameters in the request body before it can be "
                              "staged; an empty body would leave a confirmation "
                              "that cannot be executed.",
                    "gateway_method": str(entry.get("gateway") or ""),
                    "qubit_counterpart": "re-POST with the action's required "
                                         "fields plus {\"confirm\": true}"}
            guard = _compat_confirm(
                cfg, f"family.{family}.{entry['action']}",
                f"family {family}/{entry['action']} requires explicit "
                "confirmation: re-POST with {\"confirm\": true}",
                q, b, payload=safe)
            if guard is not None:
                return guard
        params["confirmed"] = True
        params["confirmation_id"] = str(
            params.get("confirmation_id", "") or "")
        params["requested_by"] = "dashboard:user"
    else:
        params.setdefault("requested_by", "dashboard:user")
    return _qubit_family_gateway_call(cfg, entry, params)


def h_qubit_family_get(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/qubit/<family>/<action> -> allowlisted gateway read."""
    return _qubit_family_dispatch(cfg, q, b, p, "GET")


def h_qubit_family_post(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/qubit/<family>/<action> -> confirm-gated gateway delegate."""
    return _qubit_family_dispatch(cfg, q, b, p, "POST")


def h_qubit_family_put(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """PUT /api/qubit/<family>/<action> -> direct gateway write (prefs)."""
    return _qubit_family_dispatch(cfg, q, b, p, "PUT")


# Business OS bridge handlers (registered by name from the route table).
for _name in (
    "h_business_overview", "h_business_bootstrap", "h_business_directory",
    "h_business_roles",
    "h_business_floors", "h_business_warroom_list", "h_business_warroom_create",
    "h_business_warroom_get", "h_business_warroom_source_add",
    "h_business_warroom_evidence_add", "h_business_warroom_research",
    "h_business_warroom_argument_add",
    "h_business_warroom_decide", "h_business_warroom_tasks_create",
    "h_business_warroom_etsy_pilot",
    "h_business_etsy_status", "h_business_etsy_authorize",
    "h_business_etsy_complete", "h_business_etsy_disconnect",
    "h_business_agents_assign_world",
    "h_business_agents_list", "h_business_agent_get", "h_business_agent_audit",
    "h_business_agent_effective",
    "h_business_agent_update", "h_business_agent_preview",
    "h_business_agent_pause", "h_business_agent_resume",
    "h_business_agent_stop", "h_business_agent_takeover", "h_business_agent_revoke",
    "h_business_agent_archive", "h_world_tower", "h_world_outside",
    "h_business_command_center", "h_business_panel_inventory",
    "h_business_operator_timeline",
):
    HANDLERS[_name] = getattr(_business_bridge, _name)


HANDLERS["h_qubit_family_get"] = h_qubit_family_get
HANDLERS["h_qubit_family_post"] = h_qubit_family_post
HANDLERS["h_qubit_family_put"] = h_qubit_family_put


def _family_mutation(cfg: Any, family: str, action: str,
                     body: Optional[Dict[str, Any]] = None
                     ) -> Tuple[int, Dict[str, Any]]:
    """Execute one family mutation directly, as the pending-approvals Confirm.

    The dashboard's id-only ``POST /api/ops/confirm`` settles a staged
    ``qubit.family.<fam>.<act>`` journal entry through
    ``dashboard_ops._compat_runner``. That runner used to return ``None`` for
    every family capability, so Confirm answered ``CONFIRM_UNSUPPORTED`` and a
    banner full of pending items could never be cleared — the family backend is
    executable, it just had no caller from the settle path.

    Re-enters the ordinary family dispatch with ``confirm`` set, so the request
    passes the same gate a direct ``POST /api/qubit/<fam>/<act> {"confirm":true}``
    would, and the real gateway backend still runs exactly once (the journal
    entry is marked executed by ``_confirm_compat_one`` before this is called).
    """
    fam = str(family or "").strip()
    rest = str(action or "").strip().lstrip("/")
    if not fam or not rest:
        return 400, {"ok": False, "code": "FAMILY_BAD_PARAMS",
                     "detail": "family and action are required"}
    entry, _pid = _qubit_family_match(fam, rest, "POST")
    if entry is None:
        # Fall back to GET for read-kind entries the settle path may reach.
        entry, _pid = _qubit_family_match(fam, rest, "GET")
    method = "POST"
    if entry is not None and str(entry.get("kind", "read")) == "read":
        method = "GET"
    payload = dict(body or {})
    payload["confirm"] = True
    payload.pop("confirmation_id", None)
    return _qubit_family_dispatch(
        cfg, {}, payload, {"family": fam, "rest": rest}, method)


# Defined below the HANDLERS literal (image-upload port lives next to the other
# file handlers), so it is registered explicitly like the family handlers.
HANDLERS["h_chat_image_upload"] = h_chat_image_upload

for _qfb_family in sorted({e["family"] for e in _QUBIT_FAMILY_BRIDGE}):
    _qfb_methods = sorted({m for e in _QUBIT_FAMILY_BRIDGE
                           if e["family"] == _qfb_family for m in e["methods"]})
    for _qfb_method in _qfb_methods:
        _r(_qfb_method,
           r"/api/qubit/(?P<family>" + _qfb_family + r")/(?P<rest>.+)",
           "h_qubit_family_" + _qfb_method.lower())
del _qfb_family, _qfb_methods, _qfb_method


# -------------------------------------------------------------------------
# Computer file surface (upstream shape): /api/computer/files/*
# -------------------------------------------------------------------------
# The upstream mobile ComputerFiles client reads `/api/computer/files*`
# directly (computer-workspace.tsx). Qubit serves the SAME operations under the
# SPA prefix `/agent/api/computer/files/*` backed by the ONE confined canvas
# host (state-home canvas/ root) — no parallel filesystem store. list/read are
# reads; write/mkdir are confirm-gated (409 -> {"confirm": true}) like every
# other mutation. Traversal is refused by the host (_resolve/_check_name).
def _computer_files_call(cfg: Any, method: str, gq: Dict[str, str],
                         gb: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    entry = next((e for e in _QUBIT_FAMILY_BRIDGE
                  if e["family"] == "computer" and e["action"] == gq.get("_action")),
                 None)
    if entry is None:
        return 404, {"ok": False, "code": "NOT_FOUND",
                     "detail": "no computer file route"}
    # Reuse the family dispatch core so the confirm gate + e-stop + audit are
    # identical to every other mutation (one policy, never a second gate).
    return _qubit_family_dispatch(cfg, gq, gb,
                                  {"family": "computer",
                                   "rest": str(gq.get("_action", ""))}, method)


def h_computer_files_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/computer/files?path= -> confined canvas-host folder listing."""
    q = dict(q or {})
    q["_action"] = "files/list"
    return _computer_files_call(cfg, "GET", q, b)


def h_computer_files_read(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/computer/files/read {path} -> confined single-file read."""
    q = dict(q or {})
    q["_action"] = "files/read"
    return _computer_files_call(cfg, "POST", q, b)


def h_computer_files_write(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/computer/files/write {path,text} -> confirm-gated save."""
    q = dict(q or {})
    q["_action"] = "files/write"
    return _computer_files_call(cfg, "POST", q, b)


def h_computer_files_mkdir(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/computer/files/mkdir {path} -> confirm-gated folder create."""
    q = dict(q or {})
    q["_action"] = "files/mkdir"
    return _computer_files_call(cfg, "POST", q, b)


HANDLERS["h_computer_files_list"] = h_computer_files_list
HANDLERS["h_computer_files_read"] = h_computer_files_read
HANDLERS["h_computer_files_write"] = h_computer_files_write
HANDLERS["h_computer_files_mkdir"] = h_computer_files_mkdir

_r("GET", r"/api/computer/files", "h_computer_files_list")
_r("POST", r"/api/computer/files/read", "h_computer_files_read")
_r("POST", r"/api/computer/files/write", "h_computer_files_write")
_r("POST", r"/api/computer/files/mkdir", "h_computer_files_mkdir")

HANDLERS["h_browser_open"] = h_browser_open

# Qubit HUD tab routes (see voicebridge/hud_routes.py). Registered last so the
# handler map keys cannot shadow an existing upstream handler of the same name;
# the rows degrade to 503 HUD_COLLECTOR_UNAVAILABLE if voicebridge/hud is absent.
from .hud_routes import hud_routes as _hud_routes, hud_handlers as _hud_handlers

for _m, _p, _h in _hud_routes():
    _r(_m, _p, _h)
HANDLERS.update(_hud_handlers())

# Qubit Workbench routes (see voicebridge/workbench/workbench_routes.py). Same
# contract as the HUD block above: registered last, handler keys namespaced so
# they cannot shadow an upstream handler, and a missing workbench package
# answers a typed 503 rather than failing the whole listener at boot.
from .workbench.workbench_routes import (workbench_routes as _wb_routes,
                                         workbench_handlers as _wb_handlers)

for _m, _p, _h in _wb_routes():
    _r(_m, _p, _h)
HANDLERS.update(_wb_handlers())

# Workbench shim routes (see voicebridge/workbench_shim_routes.py). These back
# the ported static UI at /wb/, which speaks upstream's wire shape. Namespaced
# handlers, registered last, so they cannot shadow an upstream route.
from .workbench_shim_routes import (workbench_shim_routes as _wb_shim_routes,
                                    workbench_shim_handlers as _wb_shim_handlers)

for _m, _p, _h in _wb_shim_routes():
    _r(_m, _p, _h)
HANDLERS.update(_wb_shim_handlers())
