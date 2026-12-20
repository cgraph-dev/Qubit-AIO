"""Who hosts this install, as the hosting platform stamps it on the machine."""

from __future__ import annotations

import os
from typing import Optional

#: What the cloud Portal stamps on every agent it runs (``QUBIT_HOSTING``; the pre-rebrand
#: ``HERMES_HOSTING`` spelling is read-old).
NOUS_CLOUD = "nous_cloud"
_QUBIT_CLOUD = "qubit_cloud"
_AGENT_PREFIX = "agent:"


def _hosting_value() -> str:
    return (os.environ.get("QUBIT_HOSTING")
            or os.environ.get("HERMES_HOSTING")
            or "")


def hosted_by_nous_cloud() -> bool:
    """Is this an agent a cloud Portal runs? The Portal talks to the agent's own ``qubit dashboard``
    process, so nothing moves that dashboard to the gateway or changes where its sessions live by default.
    Read trimmed and case-insensitive, without extra module imports."""
    value = _hosting_value()
    return str(value or "").strip().lower() in {NOUS_CLOUD, _QUBIT_CLOUD}


def _machine_id(client_id: str) -> Optional[str]:
    client_id = client_id.strip()
    if not client_id.startswith(_AGENT_PREFIX):
        return None
    return client_id[len(_AGENT_PREFIX):] or None


def _oauth_client_id_env() -> str:
    return (os.environ.get("QUBIT_DASHBOARD_OAUTH_CLIENT_ID")
            or os.environ.get("HERMES_DASHBOARD_OAUTH_CLIENT_ID")
            or "")


def _stamped_machine_id() -> Optional[str]:
    # Machine env the Portal sets on the agent it provisions, like ``HERMES_HOSTING``.
    return _machine_id(_oauth_client_id_env())


def own_cloud_machine_id() -> Optional[str]:
    """The cloud machine id this install was provisioned as, from
    ``DASHBOARD_OAUTH_CLIENT_ID`` (or ``dashboard.oauth.client_id``) = ``agent:<id>``; env wins
    over config and a blank env value is unset, as the bundled dashboard-auth plugin reads it."""
    from qubit_cli.config import cfg_get, load_config

    stamped = _stamped_machine_id()
    if stamped or _oauth_client_id_env().strip():
        return stamped
    return _machine_id(str(cfg_get(load_config(), "dashboard", "oauth", "client_id", default="") or ""))


def on_hermes_cloud_machine() -> bool:
    """Is this install running ON a cloud machine (stamped ``HERMES_HOSTING=nous_cloud``, or
    provisioned with its own machine id)? Machine env only, never config, so it is safe to ask while
    Remote Config is still loading this profile's config. A self-hosted ``qubit dashboard register``
    also writes an ``agent:`` client id, so the login scope asks :func:`hosted_by_nous_cloud` instead."""
    return hosted_by_nous_cloud() or _stamped_machine_id() is not None


# Qubit-spelled alias (the upstream spelling stays for imported callers).
on_qubit_cloud_machine = on_hermes_cloud_machine
