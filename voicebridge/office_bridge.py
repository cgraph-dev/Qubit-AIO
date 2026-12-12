"""Private, read-only API for the standalone Qubit Office connection."""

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


def read(cfg: Any, *, peer: str, origin: str, token: str,
         path: str, query: str) -> tuple[int, dict[str, Any]]:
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

    from . import qubit_runtime

    qubit_runtime.ensure_path()
    from qubit_constants import profile_name_for_home

    profile = profile_name_for_home(qubit_runtime.runtime_home_for_cfg(cfg))
    if profile is None:
        return failure(503, "OFFICE_BRIDGE_PROFILE_UNAVAILABLE")
    requested = parse_qs(query, keep_blank_values=True)
    if requested.get("profile", [profile]) != [profile]:
        return failure(403, "OFFICE_BRIDGE_WRONG_PROFILE")

    route = path.removeprefix(PREFIX).rstrip("/")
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
    agent = _AGENT_READ.fullmatch(route)
    if agent:
        handler = (qubit_compat.h_office_habblaud_agent_model if agent["model"]
                   else qubit_compat.h_office_habblaud_agent)
        return handler(cfg, {}, {}, {"id": agent["id"]})
    return failure(404, "OFFICE_BRIDGE_NOT_FOUND")
