"""Compat handlers for ``/api/fs/export-report`` (preflight + export).

Ports the latest dashboard report-export contract onto Qubit's confined
project-folder file surface. The bundled microsoft-office helper runs on this
host: preflight never builds the ``documents`` environment and reports why a
format is unavailable; export writes the approved Markdown snapshot into a
fresh ``<stem>-export`` folder beside the report and returns the helper's
reopen check. Remote/SSH workspaces, unapproved paths, symlinks and sensitive
files are refused before any helper write.
"""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from . import compat_profile_scope as CPS

FORMATS = ("md", "docx", "pdf")
_HELPER = Path(__file__).resolve().parent / "office_report_export" / "report_export.py"
_TIMEOUT_SECONDS = 300
_FS_TEXT_WRITE_MAX_BYTES = 8 * 1024 * 1024
_DOCUMENTS_MISSING = "documents_env_missing"
_REMOTE_WORKSPACE = "remote_workspace"

_SENSITIVE_BASENAMES = frozenset({
    ".env", ".envrc", "auth.json", "credentials.json",
})
_SENSITIVE_DIRS = frozenset({
    ".ssh", ".aws", ".gnupg", ".kube", "mcp-tokens",
})


class ReportExportError(Exception):
    """Typed refusal for a report-export handler."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def _error_response(exc: ReportExportError) -> Tuple[int, Dict[str, Any]]:
    return exc.status, {
        "ok": False, "code": exc.code,
        "detail": str(exc.detail)[:400],
    }


def _helper_script() -> Path:
    return _HELPER


def _documents_python() -> Optional[Path]:
    """The profile's documents interpreter if already built; never builds it."""
    try:
        from pm import environment_python

        return environment_python("documents")
    except Exception:
        return None


def _formats(requested: Any) -> List[str]:
    if not isinstance(requested, list) or not requested:
        raise ReportExportError(
            400, "BAD_FORMATS",
            f"formats must be chosen from {list(FORMATS)}",
        )
    bad = [f for f in requested if not isinstance(f, str) or f not in FORMATS]
    if bad:
        raise ReportExportError(
            400, "BAD_FORMATS",
            f"formats must be chosen from {list(FORMATS)}",
        )
    return list(dict.fromkeys(requested))


def _helper_env() -> Dict[str, str]:
    try:
        from tools.environments.local import build_subprocess_env

        return build_subprocess_env(
            strip_launch_profile=True,
            extra={"PYTHONIOENCODING": "utf-8"},
        )
    except Exception:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        return env


def _run_helper(python: Path, args: List[str]) -> Dict[str, Any]:
    try:
        from qubit_cli._subprocess_compat import windows_hide_flags

        flags = windows_hide_flags()
    except Exception:
        flags = 0
    try:
        proc = subprocess.run(
            [str(python), str(_helper_script()), *args],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=_TIMEOUT_SECONDS, env=_helper_env(),
            stdin=subprocess.DEVNULL, check=False, creationflags=flags,
        )
    except subprocess.TimeoutExpired as exc:
        raise ReportExportError(
            504, "REPORT_EXPORT_TIMEOUT",
            "report export helper timed out",
        ) from exc
    except OSError as exc:
        raise ReportExportError(
            500, "REPORT_EXPORT_HELPER_FAILED",
            f"report export helper failed: {exc}",
        ) from exc
    try:
        parsed = json.loads(proc.stdout)
    except (TypeError, ValueError):
        lines = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = lines[-1] if lines else "no output"
        raise ReportExportError(
            500, "REPORT_EXPORT_HELPER_FAILED",
            f"report export helper failed: {detail}",
        ) from None
    if not isinstance(parsed, dict):
        raise ReportExportError(
            500, "REPORT_EXPORT_HELPER_FAILED",
            "report export helper returned a non-object result",
        )
    return parsed


def _preflight(formats: List[str]) -> Dict[str, Any]:
    python = _documents_python()
    if python is None:
        missing = {f: _DOCUMENTS_MISSING for f in formats if f != "md"}
        return {
            "ready": [f for f in formats if f not in missing],
            "unavailable_codes": missing,
        }
    return _run_helper(
        python, ["--preflight", "--formats", ",".join(formats)],
    )


def _availability(formats: List[str], preflight: Dict[str, Any]) -> Dict[str, Any]:
    codes = preflight.get("unavailable_codes") or {}
    out: Dict[str, Any] = {}
    for fmt in formats:
        if fmt in codes:
            out[fmt] = {"available": False, "reason": codes[fmt]}
        else:
            out[fmt] = {"available": True}
    return out


def _remote_fs_backend(path: str, profile: str) -> Any:
    """The SSH workspace reader for *path*, or None when this host owns it."""
    try:
        from qubit_cli.web_routers.files import _remote_fs_backend as remote
    except Exception:
        return None
    try:
        return remote(path, profile or None)
    except Exception as exc:
        status = int(getattr(exc, "status_code", 0) or 0)
        detail = str(getattr(exc, "detail", "") or exc)
        if status:
            raise ReportExportError(status, "REMOTE_WORKSPACE", detail) from exc
        if type(exc).__name__ == "SshWorkspaceFsError":
            raise ReportExportError(
                503, "REMOTE_WORKSPACE",
                detail or "SSH workspace is unavailable",
            ) from exc
        # A probe-side import/probe failure is not evidence the path is remote;
        # the local confinement checks below still guard the export.
        return None


def _owned_session(cfg: Any, session_id: Any, profile: str) -> Any:
    """Validate ``session_id`` ownership in the requested profile's sessions."""
    if session_id is None:
        return None
    if not isinstance(session_id, str) or not session_id.strip():
        raise ReportExportError(404, "SESSION_NOT_FOUND", "Session not found")
    try:
        from qubit_cli.web_routers import sessions as S

        db = S._open_session_db_for_profile(profile or None, read_only=True)
        try:
            sid = S._resolve_session_id(db, session_id)
            row = db.get_session(sid) if sid else None
        finally:
            db.close()
    except Exception as exc:
        status = int(getattr(exc, "status_code", 0) or 0)
        detail = str(getattr(exc, "detail", "") or exc)
        if status in (400, 404):
            raise ReportExportError(status, "SESSION_NOT_FOUND", detail) from exc
        lowered = detail.lower()
        if isinstance(exc, FileNotFoundError) or "not initialized" in lowered \
                or "does not exist" in lowered or "no such" in lowered:
            raise ReportExportError(
                404, "SESSION_NOT_FOUND", "Session not found",
            ) from exc
        raise ReportExportError(
            500, "SESSION_LOOKUP_FAILED", detail,
        ) from exc
    if not row:
        raise ReportExportError(404, "SESSION_NOT_FOUND", "Session not found")
    return row


def _is_sensitive_path(path: Any) -> bool:
    p = Path(str(path))
    name = p.name.lower()
    if name == ".env" or name.startswith(".env.") or name in _SENSITIVE_BASENAMES:
        return True
    if any(part.lower() in _SENSITIVE_DIRS for part in p.parts):
        return True
    return False


def _resolve_host_source(cfg: Any, path: Any) -> Path:
    from . import file_patch as FP

    raw = str(path or "").strip()
    if not raw:
        raise ReportExportError(400, "MALFORMED", "path required")
    if "\x00" in raw or raw.lower().startswith(("file:", "ssh:", "http:", "https:")):
        raise ReportExportError(400, "INVALID_PATH", "Invalid path")
    if _is_sensitive_path(raw):
        raise ReportExportError(
            403, "SENSITIVE_PATH", "Access to sensitive files is not allowed",
        )
    try:
        target = FP.resolve_target(cfg, raw, allow_directory=True)
    except FP.FilePatchError as exc:
        status = 403 if exc.code in {
            FP.OUTSIDE_ROOT_CODE, FP.CONFINEMENT_CODE,
        } else 400
        raise ReportExportError(
            status, "PATH_REFUSED", exc.detail,
        ) from exc
    if _is_sensitive_path(target):
        raise ReportExportError(
            403, "SENSITIVE_PATH", "Access to sensitive files is not allowed",
        )
    if target.is_symlink():
        raise ReportExportError(
            403, "SENSITIVE_PATH", "Access to sensitive files is not allowed",
        )
    if target.is_dir():
        raise ReportExportError(400, "NOT_A_FILE", "Path points to a directory")
    if target.exists() and not target.is_file():
        raise ReportExportError(
            400, "NOT_A_FILE", "Only regular files can be read",
        )
    if not target.parent.is_dir():
        raise ReportExportError(
            400, "NO_PARENT", "Parent directory does not exist",
        )
    return target


def _validate_image_read(cfg: Any, source_parent: Path, name: Any) -> Path:
    from . import file_patch as FP

    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        raise ReportExportError(
            422, "REPORT_IMAGE_REFUSED", "image path is not a safe relative path",
        )
    pure = PurePosixPath(name)
    if pure.is_absolute() or ".." in pure.parts or ":" in name:
        raise ReportExportError(
            422, "REPORT_IMAGE_REFUSED", "image path is not a safe relative path",
        )
    expected = source_parent / pure
    if _is_sensitive_path(expected):
        raise ReportExportError(
            403, "SENSITIVE_PATH", "Access to sensitive files is not allowed",
        )
    try:
        target = FP.resolve_target(cfg, str(expected))
    except FP.FilePatchError as exc:
        if exc.code in {FP.OUTSIDE_ROOT_CODE, FP.CONFINEMENT_CODE}:
            raise ReportExportError(
                403, "SENSITIVE_PATH", exc.detail,
            ) from exc
        raise ReportExportError(
            422, "REPORT_IMAGE_REFUSED", exc.detail,
        ) from exc
    if _is_sensitive_path(target):
        raise ReportExportError(
            403, "SENSITIVE_PATH", "Access to sensitive files is not allowed",
        )
    if not target.is_file() or target.is_symlink():
        raise ReportExportError(404, "FILE_NOT_FOUND", "File not found")
    return target


def _validate_delivery_name(name: Any) -> PurePosixPath:
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        raise ReportExportError(
            422, "REPORT_EXPORT_REFUSED", "export produced an unsafe output name",
        )
    pure = PurePosixPath(name)
    if pure.is_absolute() or ".." in pure.parts or ":" in name:
        raise ReportExportError(
            422, "REPORT_EXPORT_REFUSED", "export produced an unsafe output name",
        )
    return pure


def _guard_delivery_target(folder: Path, name: Any) -> Path:
    pure = _validate_delivery_name(name)
    target = folder / pure
    if _is_sensitive_path(target):
        raise ReportExportError(
            403, "SENSITIVE_PATH", "Access to sensitive files is not allowed",
        )
    # Reject a planted symlink anywhere below the export folder (including the
    # manifest path, which is not a requested format). A plain existing file is
    # left for the fresh-folder retry rule to avoid replacing a prior export.
    current = folder
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise ReportExportError(
                403, "SENSITIVE_PATH", "Access to sensitive files is not allowed",
            )
    return target


def _delivery_folder(cfg: Any, source: Path, names: List[Any]) -> Path:
    folder = source.parent / f"{source.stem}-export"
    for name in names:
        _guard_delivery_target(folder, name)
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ReportExportError(
            403, "DESTINATION_NOT_FOLDER",
            "Export destination is not a plain folder",
        )
    if folder.exists():
        folder = source.parent / f"{source.stem}-export-{uuid4().hex[:10]}"
        for name in names:
            _guard_delivery_target(folder, name)
    return folder


def h_export_report_preflight(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """GET /api/fs/export-report/preflight -> per-format availability/reason."""
    path = str(q.get("path") or b.get("path") or "").strip()
    if not path:
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "path required"}
    profile = CPS.profile_name(q, b)
    session_id = q.get("session_id")
    err, home = CPS.scope_for(cfg, profile)
    if err is not None:
        return err.status, {"ok": False, "code": err.code,
                            "detail": err.detail}
    try:
        _owned_session(cfg, session_id, profile)
        if _remote_fs_backend(path, profile) is not None:
            return 200, {"formats": {
                f: {"available": False, "reason": _REMOTE_WORKSPACE}
                for f in FORMATS
            }}
        with CPS.profile_scope(home):
            preflight = _preflight(list(FORMATS))
        return 200, {"formats": _availability(list(FORMATS), preflight)}
    except ReportExportError as exc:
        return _error_response(exc)
    except Exception as exc:  # noqa: BLE001 - typed compat failure
        return 500, {"ok": False, "code": "REPORT_EXPORT_FAILED",
                     "detail": str(exc)[:300]}


def h_export_report(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """POST /api/fs/export-report -> write approved snapshot beside the report."""
    if not isinstance(b, dict):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "JSON body required"}
    try:
        formats = _formats(b.get("formats", list(FORMATS)))
    except ReportExportError as exc:
        return _error_response(exc)
    content = b.get("content")
    if not isinstance(content, str):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "content must be text"}
    if len(content.encode("utf-8")) > _FS_TEXT_WRITE_MAX_BYTES:
        return 413, {"ok": False, "code": "CONTENT_TOO_LARGE",
                     "detail": "Content too large"}
    path = b.get("path")
    if not isinstance(path, str) or not path.strip():
        return 400, {"ok": False, "code": "MALFORMED", "detail": "path required"}
    session_id = b.get("session_id")
    if session_id is not None and not isinstance(session_id, str):
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": "session_id must be a string"}
    profile = CPS.profile_name(q, b)
    err, home = CPS.scope_for(cfg, profile)
    if err is not None:
        return err.status, {"ok": False, "code": err.code,
                            "detail": err.detail}
    try:
        _owned_session(cfg, session_id, profile)
        if _remote_fs_backend(path, profile) is not None:
            raise ReportExportError(409, "REMOTE_WORKSPACE", _REMOTE_WORKSPACE)
        with CPS.profile_scope(home):
            source = _resolve_host_source(cfg, path)
            if not source.parent.is_dir():
                raise ReportExportError(
                    400, "NO_PARENT", "Parent directory does not exist",
                )
            documents = _documents_python()
            python = documents or Path(sys.executable)
            with tempfile.TemporaryDirectory(prefix=".qubit-export-") as staging:
                snapshot = Path(staging) / f"{source.stem}.md"
                snapshot.write_bytes(content.encode("utf-8"))
                args = [
                    str(snapshot), "--base-dir", str(source.parent),
                    "--formats", ",".join(formats), "--fresh",
                ]
                if documents is None:
                    args.append("--without-documents")
                plan = _run_helper(python, [*args, "--plan"])
                if not plan.get("ok"):
                    raise ReportExportError(
                        422, "REPORT_EXPORT_REFUSED",
                        str(plan.get("error") or "report cannot be exported"),
                    )
                for name in plan.get("reads") or []:
                    _validate_image_read(cfg, source.parent, name)
                out_dir = _delivery_folder(
                    cfg, source, list(plan.get("writes") or []),
                )
                result = _run_helper(
                    python, [*args, "--out-dir", str(out_dir)],
                )
                if not result.get("ok"):
                    raise ReportExportError(
                        422, "REPORT_EXPORT_REFUSED",
                        str(result.get("error") or "report cannot be exported"),
                    )
        result = dict(result)
        result.pop("source", None)
        return 200, {**result, "formats": _availability(formats, result)}
    except ReportExportError as exc:
        return _error_response(exc)
    except Exception as exc:  # noqa: BLE001 - typed compat failure
        return 500, {"ok": False, "code": "REPORT_EXPORT_FAILED",
                     "detail": str(exc)[:300]}
