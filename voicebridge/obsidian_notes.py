"""Reversible note removal for the installed Obsidian dashboard plugin."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Any


_PLUGIN = "/api/plugins/obsidian-memory"
_ACTION = "obsidian.note.trash"


def _failure(status: int, code: str, detail: str) -> tuple[int, dict[str, Any]]:
    return status, {"ok": False, "code": code, "detail": detail}


def trash_note(cfg: Any, query: dict[str, str], body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Move one note into its vault's trash and refresh the plugin's own cache."""
    from . import qubit_compat as compat
    from .file_patch import file_approval_lock

    if query.get("profile") not in (None, "", "current"):
        return _failure(400, "OBSIDIAN_PROFILE_SCOPE",
                        "This action uses the vaults on the serving dashboard.")
    vault, raw_path = body.get("vault"), body.get("path")
    if not isinstance(vault, str) or not vault or not isinstance(raw_path, str) or not raw_path:
        return _failure(400, "MALFORMED", "Choose a vault and a Markdown note.")
    relative = Path(raw_path)
    if (relative.anchor or relative.suffix != ".md" or ".." in relative.parts
            or "\0" in raw_path):
        return _failure(400, "MALFORMED", "Use the note's vault-relative Markdown path.")

    try:
        with file_approval_lock(cfg):
            found = compat._obsidian_proxy(cfg, "GET", f"{_PLUGIN}/vaults", {}, {})
            if found is None:
                return _failure(404, "PLUGIN_NOT_FOUND", "The Obsidian plugin is unavailable.")
            status, records = found
            if status != 200 or not isinstance(records, list):
                return _failure(502, "OBSIDIAN_VAULTS_UNAVAILABLE", "Could not read the vault list.")
            selected = next((row for row in records if row.get("name") == vault), None)
            if selected is None or not selected.get("path"):
                return _failure(404, "NOT_FOUND", "The selected vault is unavailable.")
            root = Path(selected["path"]).resolve(strict=True)
            target = root / relative
            if target.resolve() != target or not target.is_file():
                return _failure(404, "NOT_FOUND", "The selected Markdown note is unavailable.")

            with target.open("rb") as note:
                content_hash = hashlib.file_digest(note, "sha256").hexdigest()
            rev = hashlib.sha256(f"{root}\0{content_hash}".encode("utf-8")).hexdigest()
            expected = body.get("revision")
            if expected is not None and expected != rev:
                return _failure(409, "OBSIDIAN_NOTE_CHANGED",
                                "The note changed after approval was requested. Review it and try again.")
            payload = {"vault": vault, "path": str(relative), "revision": rev}
            guard = compat._compat_confirm(
                cfg, _ACTION, f"Move {relative} in {vault} to the vault trash?",
                query, body, payload=payload, match_payload=True)
            if guard is not None:
                return guard

            trash = root / ".trash"
            trash.mkdir(exist_ok=True)
            if trash.resolve() != trash:
                return _failure(400, "OBSIDIAN_TRASH_UNAVAILABLE",
                                "The vault trash must be a directory inside the vault.")
            slot = Path(tempfile.mkdtemp(prefix="qubit-", dir=trash))
            # The pinned plugin indexes every *.md in the vault, including .trash.
            archived = slot / relative.with_suffix(".md.deleted")
            archived.parent.mkdir(parents=True, exist_ok=True)
            target.rename(archived)
    except TimeoutError:
        return _failure(409, "OBSIDIAN_BUSY", "The dashboard is busy. Try again.")
    except OSError:
        return _failure(409, "OBSIDIAN_TRASH_FAILED",
                        "Could not move the note. Check that the vault and note are writable.")

    try:
        refresh = compat._obsidian_proxy(cfg, "POST", f"{_PLUGIN}/refresh", {"vault": vault}, {})
        refreshed = refresh is not None and refresh[0] == 200
    except Exception:
        refreshed = False
    compat._audit(_ACTION, "dashboard:user", {"vault": vault, "note": str(relative)})
    return 200, {"ok": True, **payload, "trash_path": str(archived.relative_to(root)),
                 "refreshed": refreshed}
