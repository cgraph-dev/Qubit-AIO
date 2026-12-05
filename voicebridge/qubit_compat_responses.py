"""Shared response envelopes for the dashboard compatibility routes."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple


def _redact(text: Any) -> str:
    try:
        from .redaction import redact_text
        return redact_text(str(text))
    except Exception:
        return str(text)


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


def _mutation_envelope(out: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Adapt a canonical mutation-contract dict to the compat wire envelope.

    The ``verified_skills.mutations`` / ``toolsets`` contracts return the exact
    HTTP status under ``http`` (409 needs-confirm, 400/403/409 typed refusal,
    200 executed); the compat layer only re-emits it so the SPA sees the same
    typed code + populated ``confirmation_id`` the CLI/voice/banner share.
    """
    http = int(out.get("http", 200) or 200)
    return http, out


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
