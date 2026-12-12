"""Private API for the standalone Qubit Office connection."""

import ipaddress
import os
import re
import secrets
import time
from typing import Any
from urllib.parse import parse_qs

PREFIX = "/api/office/v1/"
TOKEN_HEADER = "X-Qubit-Office-Token"
_AGENT_READ = re.compile(r"agents/(?P<id>[0-9]+)(?P<model>/model)?")


def listener_profile(cfg: Any) -> str | None:
    from . import qubit_runtime

    qubit_runtime.ensure_path()
    from qubit_constants import profile_name_for_home

    return profile_name_for_home(qubit_runtime.runtime_home_for_cfg(cfg))


def dispatch(cfg: Any, *, peer: str, origin: str, token: str,
         path: str, query: str, method: str = "GET",
         body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    def failure(status: int, code: str) -> tuple[int, dict[str, Any]]:
        return status, {"ok": False, "code": code}

    try:
        local = ipaddress.ip_address(peer).is_loopback
    except ValueError:
        local = False
    if not local or origin:
        return failure(403, "OFFICE_BRIDGE_LOCAL_ONLY")
    secret = os.environ.get("QUBIT_OFFICE_BRIDGE_TOKEN", "")
    if len(secret) < 32:
        return failure(503, "OFFICE_BRIDGE_UNCONFIGURED")
    if not secrets.compare_digest(secret.encode(), token.encode()):
        return failure(401, "OFFICE_BRIDGE_UNAUTHORIZED")

    profile = listener_profile(cfg)
    if profile is None:
        return failure(503, "OFFICE_BRIDGE_PROFILE_UNAVAILABLE")
    requested = parse_qs(query, keep_blank_values=True)
    if requested.get("profile", [profile]) != [profile]:
        return failure(403, "OFFICE_BRIDGE_WRONG_PROFILE")

    route = path.removeprefix(PREFIX).rstrip("/")
    agent = _AGENT_READ.fullmatch(route)
    if method == "POST":
        if agent and agent["model"]:
            return _set_model(cfg, profile, agent["id"], body or {})
        return failure(405, "OFFICE_BRIDGE_METHOD_NOT_ALLOWED")
    if method != "GET":
        return failure(405, "OFFICE_BRIDGE_METHOD_NOT_ALLOWED")
    if route in ("health", "status"):
        return 200, {"ok": True, "schema": "qubit-office/1", "profile": profile}

    from . import office_stream, qubit_compat

    if route == "tower":
        return qubit_compat.h_office_tower(cfg, {}, {}, {})
    if route == "snapshot":
        status, tower = qubit_compat.h_office_tower(cfg, {}, {}, {})
        if status != 200:
            return failure(status, "OFFICE_BRIDGE_TOWER_UNAVAILABLE")
        snap = office_stream.to_snapshot(tower, 0, time.time(), include_unassigned=True)
        return 200, {
            "ok": True, "profile": profile, "rooms": snap["rooms"], "agents": snap["agents"],
        }
    if agent:
        handler = (qubit_compat.h_office_habblaud_agent_model if agent["model"]
                   else qubit_compat.h_office_habblaud_agent)
        return handler(cfg, {}, {}, {"id": agent["id"]})
    return failure(404, "OFFICE_BRIDGE_NOT_FOUND")


def _set_model(cfg: Any, profile: str, agent_id: str,
               body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    from . import dashboard_ops, qubit_compat

    provider, model = body.get("provider"), body.get("model")
    if not isinstance(provider, str) or not isinstance(model, str):
        return 400, {"ok": False, "code": "OFFICE_MODEL_INVALID"}
    provider, model = provider.strip(), model.strip()
    if bool(provider) != bool(model) or len(provider) > 128 or len(model) > 256:
        return 400, {"ok": False, "code": "OFFICE_MODEL_INVALID"}

    approval_id = body.get("confirmation_id", "")
    if not isinstance(approval_id, str) or len(approval_id) > 128:
        return 400, {"ok": False, "code": "OFFICE_MODEL_INVALID"}
    approval_id = approval_id.strip()
    payload = {"id": agent_id, "profile": profile, "provider": provider, "model": model}
    if approval_id:
        approval = dashboard_ops._journal(cfg).get(approval_id)
        if (approval is None or approval.state != "in_progress"
                or approval.capability != "qubit.office.bridge.model"
                or (approval.meta or {}).get("payload") != payload):
            return 409, {"ok": False, "code": "OFFICE_MODEL_APPROVAL_MISMATCH"}
    guard = qubit_compat._compat_confirm(
        cfg, "office.bridge.model", "Change this Qubit agent's model",
        body={"confirmation_id": approval_id}, payload=payload, match_payload=True,
    )
    if guard is not None:
        return guard

    applied = False
    try:
        status, response = apply_model(cfg, payload)
        applied = status == 200 and response.get("ok") is True
        return status, response
    finally:
        dashboard_ops.finish_local_approval(cfg, approval_id, applied=applied)


def apply_model(cfg: Any, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    from .qubit_compat import h_office_habblaud_agent_model_set

    if payload.get("profile") != listener_profile(cfg):
        return 403, {"ok": False, "code": "OFFICE_BRIDGE_WRONG_PROFILE"}
    return h_office_habblaud_agent_model_set(
        cfg, {}, {"provider": payload["provider"], "model": payload["model"]},
        {"id": payload["id"]},
    )
