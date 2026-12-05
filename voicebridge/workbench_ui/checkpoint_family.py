"""Workbench views and confirmed restores for native filesystem checkpoints."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Tuple

from ..workbench_shim import confirm_gate
from .workspace_scope import ScopeRefusal, confine, refusal_payload, status_for

ROUTES = frozenset({"rollback/list", "rollback/diff", "rollback/restore"})


def handle(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from .. import qubit_compat as HC, qubit_runtime as QR
    from ..redaction import redact_text

    action = p["action"]
    endpoint = f"rollback/{action}"
    method = "POST" if action == "restore" else "GET"
    if p.get("method") != method:
        return 405, {"ok": False, "code": "METHOD_NOT_ALLOWED", "detail": f"Use {method}."}
    request = b if action == "restore" else q
    try:
        home = HC.settings_profile_home(cfg, q)
    except Exception as exc:
        return HC._settings_profile_error(exc)
    scope = HC._named_state_config(cfg, home) if home is not None else cfg
    try:
        workspace = confine(scope, request.get("workspace") or "")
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
            checkpoint = str(request.get("checkpoint") or "")
            if not any(row["hash"] == checkpoint for row in rows):
                return 404, {"ok": False, "code": "CHECKPOINT_NOT_FOUND",
                             "detail": "No matching checkpoint is listed for this workspace."}
            if action == "restore":
                profile = str(q.get("profile") or "").strip().lower() if scope is not cfg else ""
                return _restore(cfg, q, b, workspace, checkpoint, manager, profile=profile)
            result = manager.diff(str(workspace), checkpoint)
    except Exception as exc:
        return 503, {"ok": False, "code": "CHECKPOINT_UNAVAILABLE",
                     "detail": redact_text(str(exc))[:300]}
    if not result.get("success"):
        return 503, {"ok": False, "code": "CHECKPOINT_DIFF_UNAVAILABLE",
                     "detail": redact_text(str(result.get("error") or "Checkpoint diff unavailable."))[:300]}
    raw_diff = str(result.get("diff") or "")
    changes = int(raw_diff.startswith("diff --git ")) + raw_diff.count("\ndiff --git ")
    return 200, {"ok": True, "diff": redact_text(raw_diff), "total_changes": changes}


def _restore(cfg: Any, q: Dict[str, str], b: Dict[str, Any], workspace: Path,
             checkpoint: str, manager: Any, *, profile: str) -> Tuple[int, Dict[str, Any]]:
    from ..redaction import redact_text

    path = str(workspace)
    plan = manager.preview_recorded_restore(path, checkpoint)
    if not plan.get("success"):
        return _restore_problem(plan)
    count = len(plan["restore"])
    skipped = len(plan["skipped"])
    if not count:
        return 409, {"ok": False, "code": "CHECKPOINT_NOTHING_TO_RESTORE",
                     "detail": "No files match the recorded Qubit writes eligible for this checkpoint."}
    target = {"workspace": path, "checkpoint": checkpoint,
              "profile": profile, "plan": plan["fingerprint"]}
    gate = confirm_gate(
        cfg, "rollback.restore",
        redact_text(f"Restore {count} file(s) in {workspace.name} from checkpoint {checkpoint[:12]}? "
                    f"Keep {skipped} other changed file(s)."),
        {key: value for key, value in q.items() if key != "confirm"},
        {key: value for key, value in b.items() if key != "confirm"},
        target, match_payload=True)
    if gate is not None:
        return gate
    result = manager.restore(path, checkpoint, recorded_plan=target["plan"])
    if not result.get("success"):
        return _restore_problem(result)
    restored = len(result["restored_files"])
    return 200, {"ok": True, "restored_to": result["restored_to"],
                 "files_restored_count": restored,
                 "files_preserved_count": count + skipped - restored,
                 "detail": redact_text(f"Restored {restored} file(s) in {workspace.name}.")}


def _restore_problem(result: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    from ..redaction import redact_text

    code = str(result.get("code") or "CHECKPOINT_RESTORE_UNAVAILABLE")
    status = 409 if code in {"CHECKPOINT_NO_AGENT_HISTORY", "CHECKPOINT_PLAN_CHANGED"} else 503
    return status, {"ok": False, "code": code,
                    "detail": redact_text(str(result.get("error") or "Checkpoint restore unavailable."))[:300]}
