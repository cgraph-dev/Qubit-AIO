"""Workbench reads from the native filesystem checkpoint store."""
from __future__ import annotations

from typing import Any, Dict, Tuple

from .workspace_scope import ScopeRefusal, confine, refusal_payload, status_for

ROUTES = frozenset({"rollback/list", "rollback/diff"})


def read(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
         p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .. import qubit_compat as HC, qubit_runtime as QR
    from ..redaction import redact_text

    action = p["action"]
    endpoint = f"rollback/{action}"
    if p.get("method") != "GET":
        return 405, {"ok": False, "code": "METHOD_NOT_ALLOWED", "detail": "Use GET."}
    try:
        home = HC.settings_profile_home(cfg, q)
    except Exception as exc:
        return HC._settings_profile_error(exc)
    scope = HC._named_state_config(cfg, home) if home is not None else cfg
    try:
        workspace = confine(scope, q.get("workspace") or "")
    except ScopeRefusal as exc:
        return status_for(exc), refusal_payload(exc, endpoint=endpoint)
    if not workspace.is_dir():
        return 400, {"ok": False, "code": "CHECKPOINT_WORKSPACE_INVALID",
                     "detail": "The checkpoint workspace must be a directory."}

    try:
        home = home or QR.use_qubit_home(cfg)
        QR.ensure_path()
        from qubit_cli.web_server_profiles import _qubit_home_scope
        from tools.checkpoint_manager import CheckpointManager

        with _qubit_home_scope(home):
            manager = CheckpointManager()
            rows = manager.list_checkpoints(str(workspace))
            if action == "list":
                return 200, {"ok": True, "checkpoints": [
                    {"id": row["hash"], "message": redact_text(row["reason"]),
                     "date": row["timestamp"], "files": row["files_changed"]}
                    for row in rows
                ]}
            checkpoint = str(q.get("checkpoint") or "")
            if not any(row["hash"] == checkpoint for row in rows):
                return 404, {"ok": False, "code": "CHECKPOINT_NOT_FOUND",
                             "detail": "No matching checkpoint is listed for this workspace."}
            result = manager.diff(str(workspace), checkpoint)
    except Exception as exc:
        return 503, {"ok": False, "code": "CHECKPOINT_READ_UNAVAILABLE",
                     "detail": redact_text(str(exc))[:300]}
    if not result.get("success"):
        return 503, {"ok": False, "code": "CHECKPOINT_DIFF_UNAVAILABLE",
                     "detail": redact_text(str(result.get("error") or "Checkpoint diff unavailable."))[:300]}
    raw_diff = str(result.get("diff") or "")
    changes = int(raw_diff.startswith("diff --git ")) + raw_diff.count("\ndiff --git ")
    return 200, {"ok": True, "diff": redact_text(raw_diff), "total_changes": changes}
