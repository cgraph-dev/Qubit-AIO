"""Compat bridge for ``/api/messaging/relay*`` -> gateway ``relay-link`` control verb.

The per-gateway relay bearer lives only inside the running gateway process, so the dashboard
never talks to the Team Gateway connector itself: it asks the local control socket's
``relay-link`` verb (``gateway.relay.link.relay_link_verb``). A missing/stopped/stale gateway (or
one too old for the verb) answers as a typed 503 ``gateway_not_answering``; a connector refusal
is 503 for "not ready yet" and 409 otherwise, matching upstream ``messaging_relay.py``.
"""

from __future__ import annotations

from typing import Any, Dict, Tuple

from .qubit_compat_responses import _redact

# Connector answers that mean "the instance is not ready yet" rather than "this cannot work".
NOT_READY = frozenset({"relay_not_provisioned", "connector_unreachable", "connector_unavailable"})

GATEWAY_NOT_ANSWERING = {
    "code": "gateway_not_answering",
    "detail": ("The gateway did not answer. Make sure it is running and up to date: it holds the "
               "Team Gateway connection."),
}


def call_gateway_relay(home: Any, params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Ask the control socket serving *home* to run one ``relay-link`` action.

    Never raises and never fabricates an external connector answer.
    """
    from . import qubit_runtime as QR

    QR.ensure_path()
    try:
        from gateway.control_socket import query_gateway_control
        from gateway.relay.link import CONTROL_TIMEOUT_S

        answer = query_gateway_control(home, "relay-link", params=params,
                                       timeout=CONTROL_TIMEOUT_S)
    except Exception:
        answer = None
    if answer is None:
        message = GATEWAY_NOT_ANSWERING["detail"]
        return 503, {"ok": False, "code": GATEWAY_NOT_ANSWERING["code"],
                     "detail": message, "message": message}
    if not answer.get("ok"):
        code = str(answer.get("error") or "connector_refused")
        message = _redact(answer.get("message") or code)[:400]
        status = 503 if code in NOT_READY else 409
        return status, {"ok": False, "code": code, "detail": message, "message": message}
    result = {k: v for k, v in answer.items() if k != "ok"}
    return 200, {"ok": True, **result}
