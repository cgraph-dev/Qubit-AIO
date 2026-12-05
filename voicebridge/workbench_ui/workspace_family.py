"""The workspace/project mutating family: ``/api/workspaces/*`` and upload.

WHAT THE PORTED CLIENT CALLS (quoted from ``static/panels.js``)
---------------------------------------------------------------------------
``panels.js:6350``  ``GET  /api/workspaces``            → ``data.workspaces`` rows
``panels.js:6903``  ``POST /api/workspaces/add``        ``{path}``
``panels.js:6893``  ``POST /api/workspaces/rename``     ``{path, name}``
``panels.js:6807``  ``POST /api/workspaces/remove``     ``{path}``
``panels.js:6684``  ``POST /api/workspaces/reorder``    ``{paths: [...]}``
``onboarding.js:514`` ``POST /api/workspaces/add``      ``{path: workspace}``
``loadWorkspaceList`` also reads ``data.terminal_remote_backend``
(``terminal.js:501`` ``syncTerminalBackendState``).

WHERE THE DATA LIVES
---------------------------------------------------------------------------
:mod:`voicebridge.projects` — the one canonical registry (``projects.json`` under
the Qubit state dir) that ``qubit project``, the dashboard Projects page and the
voice surfaces all read and write. Nothing here opens a store of its own.

A workspace row on the wire is one project FOLDER, because that is what the
client's rows address (``w.path`` is fed straight into ``/api/terminal/start``
and into the file picker). A project with two folders therefore yields two rows,
both carrying the project's slug/name so the panel can group them.

WRITES
---------------------------------------------------------------------------
Adding/renaming/removing/reordering workspaces changes which paths the git and
terminal endpoints will accept, which is a security-relevant edit, so every one
of them goes through the SHARED confirmation journal
(:func:`voicebridge.workbench_shim.confirm_gate`) exactly like the cron and
profile writes: the first POST stages a 409 with a real ``confirmation_id``, the
re-issue applies it. The registry's own ``--confirm`` gate is satisfied by that
same settled confirmation — there is no second gate to fake.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..workbench_shim import confirm_gate

ENDPOINT = "workspaces"
PROFILE_ROUTES = frozenset({
    "workspaces", "workspaces/add", "workspaces/rename", "workspaces/remove",
    "workspaces/cancel", "workspaces/reorder",
})


def profile_config(cfg: Any, profile: str) -> Any:
    """Resolve the registry to edit while keeping the listener's approvals."""
    from .. import qubit_compat as HC

    profile = profile.strip().lower()
    home = HC.settings_profile_home(cfg, {"profile": profile})
    if home is None:
        return cfg
    scope = HC._named_state_config(cfg, home)
    scope.workspace_profile = profile
    scope.workspace_approval_cfg = cfg
    return scope


def _refuse(code: str, detail: str, *, status: int = 400,
            counterpart: str = "") -> Tuple[int, Dict[str, Any]]:
    return status, {
        "ok": False,
        "state": "REFUSED",
        "code": code,
        "endpoint": ENDPOINT,
        "detail": detail,
        "owner": "qubit-policy",
        "rollback": "nothing changed; nothing to roll back",
        "qubit_counterpart": counterpart or "CLI `qubit project list`",
    }


def _projects() -> Any:
    from .. import projects as PJ

    return PJ


def row_for(path: str, project: Dict[str, Any]) -> Dict[str, Any]:
    """One folder of a project as the client's workspace row."""
    return {
        "path": path,
        "name": str(project.get("name") or project.get("slug") or path),
        "slug": str(project.get("slug") or ""),
        "project": str(project.get("name") or project.get("slug") or ""),
        "is_primary": path == project.get("primary"),
        "active": bool(project.get("active")),
        "exists": Path(path).is_dir(),
    }


def list_payload(cfg: Any, q: Any = None, b: Any = None,
                 p: Any = None) -> Tuple[int, Dict[str, Any]]:
    """``GET /api/workspaces`` — rows, ``last``, and the terminal backend flag."""
    try:
        listed = _projects().list_projects(cfg)
        by_slug = {project["slug"]: project for project in listed["projects"]}
        items = [row_for(path, by_slug[slug]) for slug, path in listed["workspace_order"]]
        # Some Workbench views use "last" as a fallback CWD. Keep the legacy
        # registry selection independent of the user's display order.
        last = ""
        for project in reversed(listed["projects"]):
            folders = project["folders"]
            if folders:
                last = next((path for path in reversed(folders)
                             if path != project["primary"]), folders[-1])
                break
    except Exception as exc:  # noqa: BLE001 - typed, never a bare 500
        code = getattr(exc, "code", "") or "WORKSPACE_STORE_UNAVAILABLE"
        return _refuse(
            str(code),
            f"the project registry could not be read "
            f"({type(exc).__name__}); no workspace is reported",
            status=503, counterpart="CLI `qubit project list`")
    return 200, {
        "ok": True,
        "workspaces": items,
        "count": len(items),
        "last": last,
        # The pane keeps its "embedded terminal is only for local backends"
        # path. Qubit's terminal is agent-backed, not a local shell, so False is
        # the truthful value: the emulator IS mounted, and what it runs says so.
        "terminal_remote_backend": False,
        "qubit_counterpart": "CLI `qubit project list` + dashboard Projects",
    }


# ------------------------------------------------------------------ mutations
def _gate(cfg: Any, action: str, detail: str, q: Dict[str, str], b: Dict[str, Any],
          target: Dict[str, Any]) -> Optional[Tuple[int, Dict[str, Any]]]:
    """Stage or settle exactly the workspace change shown to the operator."""
    if q.get("confirmation_id") or b.get("confirmation_id"):
        q = {key: value for key, value in q.items() if key != "confirm"}
        b = {key: value for key, value in b.items() if key != "confirm"}
    profile = getattr(cfg, "workspace_profile", "")
    if profile:
        target = {**target, "profile": profile}
    listener = getattr(cfg, "workspace_approval_cfg", cfg)
    return confirm_gate(listener, action, detail, q, b, target, match_payload=True)


def _body_path(b: Dict[str, Any]) -> str:
    return str((b or {}).get("path") or (b or {}).get("workspace") or "").strip()


def add(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """``POST /api/workspaces/add {path}`` — register an existing folder."""
    PJ = _projects()
    path = _body_path(b or {})
    if not path:
        return _refuse("MALFORMED", "path is required",
                       counterpart="CLI `qubit project add-folder <path> --confirm`")
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        return _refuse("MALFORMED",
                       f"path must be absolute; got {path!r}",
                       counterpart="CLI `qubit project add-folder`")
    try:
        resolved = candidate.resolve()
    except (OSError, RuntimeError) as exc:
        return _refuse("MALFORMED", f"cannot resolve {path!r} ({exc})")
    if not resolved.is_dir():
        return _refuse(
            "WORKSPACE_NOT_A_DIRECTORY",
            f"{str(resolved)!r} is not an existing directory; a workspace is a "
            f"real folder Qubit can read and run in",
            counterpart="CLI `qubit project add-folder <path> --confirm`")
    name = str((b or {}).get("name") or resolved.name or str(resolved))
    try:
        project = PJ.active_project(cfg).get("project") or {}
        slug = str(project.get("slug") or "")
        destination = f"project {slug!r}" if slug else f"new project {name!r}"
        staged = _gate(cfg, "workspaces.add",
                       f"Register {str(resolved)!r} in {destination}?",
                       q, b, {"path": str(resolved), "project": slug,
                              "project_created_at": project.get("created_at"),
                              "name": name if not slug else ""})
        if staged is not None:
            return staged
        if slug:
            PJ.add_folder(cfg, slug, str(resolved), requested_by="dashboard:user",
                          confirmed=True)
        else:
            PJ.create(cfg, name, [str(resolved)], requested_by="dashboard:user",
                      confirmed=True, use=True)
    except Exception as exc:  # noqa: BLE001 - registry errors are typed codes
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        return _refuse(code, str(getattr(exc, "detail", "") or exc),
                       counterpart="CLI `qubit project add-folder`")
    code, payload = list_payload(cfg)
    payload["added"] = str(resolved)
    return code, payload


def rename(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """``POST /api/workspaces/rename {path, name}`` — rename the PROJECT."""
    PJ = _projects()
    path = _body_path(b or {})
    name = str((b or {}).get("name") or "").strip()
    if not path or not name:
        return _refuse("MALFORMED", "path and name are required",
                       counterpart="CLI `qubit project rename <slug> <name> --confirm`")
    try:
        resolved = Path(path).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        return _refuse("MALFORMED", f"cannot resolve {path!r} ({exc})")
    project = _project_for_path(cfg, resolved)
    if not project:
        return _refuse(
            "WORKSPACE_NOT_FOUND",
            f"no registered workspace contains {str(resolved)!r}; nothing was "
            f"renamed", status=404,
            counterpart="CLI `qubit project list`")
    slug = project["slug"]
    staged = _gate(cfg, "workspaces.rename", f"Rename project {slug!r} to {name!r}?",
                   q, b, {"path": str(resolved), "project": slug,
                          "project_created_at": project.get("created_at"), "name": name})
    if staged is not None:
        return staged
    try:
        PJ.rename(cfg, slug, name, requested_by="dashboard:user", confirmed=True)
    except Exception as exc:  # noqa: BLE001
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        return _refuse(code, str(getattr(exc, "detail", "") or exc),
                       counterpart="CLI `qubit project rename`")
    code, payload = list_payload(cfg)
    payload["renamed"] = {"path": str(resolved), "name": name}
    return code, payload


def remove(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """``POST /api/workspaces/remove {path}`` — unregister a FOLDER.

    Unregistering removes the path from the set the git/terminal endpoints are
    confined to. The folder and its files stay on disk. The project registry
    preserves the project even if it has no folders.
    """
    PJ = _projects()
    path = _body_path(b or {})
    if not path:
        return _refuse("MALFORMED", "path is required",
                       counterpart="CLI `qubit project remove-folder`")
    try:
        resolved = Path(path).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        return _refuse("MALFORMED", f"cannot resolve {path!r} ({exc})")
    project = _project_for_path(cfg, resolved)
    if not project:
        return _refuse(
            "WORKSPACE_NOT_FOUND",
            f"{str(resolved)!r} is not a registered workspace root; nothing was "
            f"removed", status=404, counterpart="CLI `qubit project list`")
    slug = project["slug"]
    staged = _gate(cfg, "workspaces.remove", f"Unregister {str(resolved)!r} from project {slug!r}? The folder stays on disk.",
                   q, b, {"path": str(resolved), "project": slug,
                          "project_created_at": project.get("created_at")})
    if staged is not None:
        return staged
    try:
        PJ.remove_folder(cfg, slug, str(resolved), requested_by="dashboard:user",
                         confirmed=True)
    except Exception as exc:  # noqa: BLE001
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        return _refuse(code, str(getattr(exc, "detail", "") or exc),
                       counterpart="CLI `qubit project remove-folder`")
    code, payload = list_payload(cfg)
    payload["removed"] = str(resolved)
    return code, payload


def cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Cancel the exact approval owned by a workspace control."""
    from .. import dashboard_ops as OPS

    cid = str(b.get("confirmation_id") or "").strip()
    if not cid:
        return _refuse("MALFORMED", "confirmation_id is required")
    try:
        listener = getattr(cfg, "workspace_approval_cfg", cfg)
        approval = OPS._journal(listener).get(cid)
        allowed = {"qubit.workspaces.add", "qubit.workspaces.rename", "qubit.workspaces.remove",
                   "qubit.workspaces.reorder", "qubit.rollback.restore"}
        if approval is None or approval.capability not in allowed:
            return _refuse("NO_CONFIRMATION", "Workspace confirmation is unavailable.", status=404)
        payload = (approval.meta or {}).get("payload") or {}
        if (payload.get("profile") or "") != getattr(cfg, "workspace_profile", ""):
            return _refuse("NO_CONFIRMATION", "Workspace confirmation is unavailable.", status=404)
        result = OPS.cancel_compat_op(listener, cid, actor="dashboard:user", session="dashboard")
    except Exception:
        return _refuse("CONFIRM_UNAVAILABLE", "Could not cancel the workspace approval.", status=503)
    ok = result.get("state") == "executed"
    return (200 if ok else 409), {"ok": ok, **result}


def reorder(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Reorder the existing registrations without changing project membership."""
    PJ = _projects()
    b = b or {}
    try:
        current = PJ.list_projects(cfg)["workspace_order"]
        if "previous" in b and b["previous"] != current:
            raise PJ.ProjectError(PJ.ORDER_CONFLICT_CODE,
                                  "Workspaces changed. Refresh the list and reorder again.")
        requested = PJ.validate_workspace_order(b.get("order", b.get("paths")), current)
        if requested == current:
            return list_payload(cfg)
        staged = _gate(cfg, "workspaces.reorder", "Save this workspace order?",
                       q, b, {"previous": current, "order": requested})
        if staged is not None:
            return staged
        PJ.reorder_workspaces(cfg, requested, expected=current,
                              requested_by="dashboard:user", confirmed=True)
    except PJ.ProjectError as exc:
        status = {PJ.ORDER_CONFLICT_CODE: 409, PJ.CORRUPT_CODE: 503}.get(exc.code, 400)
        return _refuse(exc.code, exc.detail, status=status)
    return list_payload(cfg)


def _project_for_path(cfg: Any, path: Path) -> Dict[str, Any]:
    """The project that records ``path`` as one of its folders."""
    try:
        listed = _projects().list_projects(cfg)
    except Exception:  # noqa: BLE001
        return {}
    target = str(path)
    for rec in (listed.get("projects") if isinstance(listed, dict) else []) or []:
        if not isinstance(rec, dict):
            continue
        folders = {str(Path(str(f)).expanduser().resolve())
                   for f in (rec.get("folders") or []) if str(f or "").strip()}
        if target in folders and rec.get("slug"):
            return rec
    return {}


# --------------------------------------------------------------------- upload
def upload(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
           p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """``POST /api/workspace/upload`` — REFUSED: no direct workspace write.

    Upstream drops a file into the session workspace. Qubit's file mutations are
    brokered, confirmed, reversible actions with a receipt
    (``voicebridge.file_patch`` through ``voicebridge.broker``); a viewer write
    lane would bypass the journal, so this answers a typed refusal naming the
    real path. It is NOT an empty success: the pane must say the file is not
    there.
    """
    return 403, {
        "ok": False,
        "state": "REFUSED",
        "code": "WB_BROKERED_WRITE",
        "endpoint": "workspace/upload",
        "detail": (
            "uploading into a workspace is a file write: Qubit file mutations "
            "are brokered, confirmed, reversible actions with an audit receipt, "
            "never a viewer upload. Nothing was written."),
        "owner": "qubit-policy",
        "rollback": "nothing written; nothing to roll back",
        "qubit_counterpart": "POST /api/fs/write-text (broker confirmation_id) "
                             "or the Qubit file patch workflow",
    }
