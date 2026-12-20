"""Honest Qubit contract for ``/api/gateway/migrate/backends/*``.

Upstream's backend migration moves a home from a legacy ``dashboard`` / ``serve`` process to
the gateway's Webapp listener on the same address. Qubit does not ship those legacy backends or
that migration engine: the Qubit dashboard/voice bridge (``qubit webui``) is the product's own
listener, and the supported per-profile convergence path is the existing
``qubit gateway migrate --multiplex`` (also operator-owned). There is therefore no real local
backend source to move.

* ``plan`` / ``status`` are read-only 2xx answers that state this honestly and return the
  upstream-compatible shape with nothing found / no run recorded.
* ``apply`` / ``restore`` are typed ``GATEWAY_MIGRATE_OPERATOR_OWNED`` refusals: they never stop
  Qubit services, rewrite system units, spawn a migration, or accept a confirm flag as authority.
  The emergency-stop latch is checked first.

No argv, environment or log contents are returned; any values of ``*_DASHBOARD_*`` env markers
and URL userinfo are scrubbed from every outgoing string.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

NOT_APPLICABLE_CODE = "QUBIT_NATIVE_BACKEND"
DETAIL = (
    "Qubit serves its own dashboard/listener and has no legacy dashboard or serve "
    "backend to migrate. Backend migration is not applicable here; use "
    "`qubit gateway migrate --multiplex` (operator-run) to converge per-profile gateways."
)
REFUSAL_CODE = "GATEWAY_MIGRATE_OPERATOR_OWNED"
REFUSAL_DETAIL = (
    "Gateway backend migration moves a legacy dashboard or serve backend and is not available "
    "in Qubit; it would stop Qubit's own listener/services and rewrite system units. Nothing "
    "was changed. Use `qubit gateway migrate --multiplex` (operator-run) for gateway convergence."
)
REFUSAL_COUNTERPART = "CLI `qubit gateway migrate --multiplex` (operator-run) + operator"
REFUSAL_ROLLBACK = "nothing changed; nothing to roll back"

_SECRET_PREFIXES = ("QUBIT_DASHBOARD_", "HERMES_DASHBOARD_")
_URL_USERINFO = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.-]*://)[^/?#\s]*@")


def _secret_values() -> List[str]:
    values = {v for k, v in os.environ.items()
              if k.startswith(_SECRET_PREFIXES) and v and len(v) >= 4}
    return sorted(values, key=len, reverse=True)


def _scrub(value: Any, secrets: Optional[List[str]] = None) -> Any:
    if isinstance(value, str):
        for secret in secrets if secrets is not None else _secret_values():
            value = value.replace(secret, "***")
        return _URL_USERINFO.sub(r"\1***@", value)
    if isinstance(value, dict):
        return {k: _scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(v, secrets) for v in value]
    return value


def _commands(profile: Optional[str]) -> Dict[str, str]:
    prefix = f"qubit -p {profile}" if profile and profile != "default" else "qubit"
    return {
        "status": f"{prefix} gateway status",
        "restore": f"{prefix} gateway migrate --multiplex",
        "webapp": f"{prefix} webui",
    }


def _run_state(profile: Optional[str], *, with_view: bool) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "state": "none", "step": "", "steps": [], "message": "",
        "old_address": "", "new_address": "", "started_at": 0.0,
        "finished_at": None, "manual_steps": [],
        "supported": False, "reason_code": NOT_APPLICABLE_CODE,
        "detail": DETAIL, "profile": profile, "commands": _commands(profile),
    }
    if with_view:
        payload.update({"reason": None, "log_tail": [], "launcher": None,
                        "served_by": "dashboard", "now": time.time()})
    return _scrub(payload)


def plan_payload(home: Path, profile: Optional[str]) -> Dict[str, Any]:
    """The read-only plan/report/last-run answer for a home with nothing to migrate."""
    plan = {
        "home": str(home),
        "old_backend": None,
        "old_address": None,
        "new_address": None,
        "keep_webapp_address": False,
        "copy_env_keys": [],
        "generate_secret": False,
        "public_url": None,
        "auth_before": None,
        "gateway": {},
        "linger": None,
        "webapp_bundle_missing": None,
        "running_turns": None,
        "blockers": [],
        "forceable_blockers": [],
        "takes_over": [],
        "unsupported": [],
        "notices": [DETAIL],
        "nothing_to_do": True,
        "steps": [],
        "found": False,
        "supported": False,
        "applicability": "not_applicable",
        "reason_code": NOT_APPLICABLE_CODE,
        "detail": DETAIL,
        "expect_token": None,
        "text": [
            "Backend migration plan (read-only — nothing changed)",
            "  Qubit serves its own dashboard/listener; no legacy Hermes backend was found.",
            "  Use `qubit gateway migrate --multiplex` (operator-run) for gateway convergence.",
        ],
    }
    return _scrub({
        "applied": False,
        "dry_run": True,
        "exit_code": 0,
        "supported": False,
        "reason_code": NOT_APPLICABLE_CODE,
        "detail": DETAIL,
        "plan": plan,
        "report": [],
        "run": _run_state(profile, with_view=True),
        "profile": profile,
        "commands": _commands(profile),
    })


def status_payload(home: Path, profile: Optional[str]) -> Dict[str, Any]:
    """``--status`` shape for a home with no recorded backend migration."""
    payload = _run_state(profile, with_view=True)
    payload["home"] = str(home)
    return _scrub(payload)


def refusal_payload(action: str) -> Dict[str, Any]:
    """Typed operator-owned refusal shared by apply and restore."""
    return {
        "ok": False, "state": "UNAVAILABLE", "code": REFUSAL_CODE,
        "detail": REFUSAL_DETAIL,
        "action": action,
        "qubit_counterpart": REFUSAL_COUNTERPART,
        "owner": "qubit-policy",
        "rollback": REFUSAL_ROLLBACK,
    }
