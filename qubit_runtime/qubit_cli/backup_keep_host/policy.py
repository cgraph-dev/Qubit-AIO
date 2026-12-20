"""Keep-host backup and import policy helpers.

Ported from the pinned upstream module; the transfer-receive and backup pause helpers live here.
"""

from __future__ import annotations

import copy
import json
import secrets
import shutil
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Mapping, Optional

import qubit_yaml as yaml

from cron import jobs as cron_jobs
from qubit_cli.backup import _write_zip_file
from qubit_cli.backup_keep_host.messaging import _env_name, host_env_key
from qubit_cli.home_data_layout import HOME_ENV_FILES
from qubit_yaml import YAMLError as _YAMLError  # noqa: F401 - retained for callers catching it

# Top-level config.yaml sections the hosting platform provisions. Qubit Cloud seeds the model and
# provider (Nous), the Nous tool gateway routing (web/image_gen/video_gen/tts/stt), the dashboard's
# portal OAuth client (``dashboard.oauth``) and Web Access listener, and the container's scheduler and
# session caps. Keep this ONE list: the import, its docs and the Desktop confirmation name this set.
HOST_CONFIG_KEYS = (
    "model", "providers", "fallback_providers", "fallback", "auxiliary", "nous", "auth",
    "web", "image_gen", "video_gen", "tts", "stt", "dashboard", "webapp", "cron",
    "max_concurrent_sessions", "max_live_sessions",
)

_SHARED_NOUS_STORE = ("shared", "nous_auth.json")
# The machine's identity: a copy would make two installs report as one.
_HOST_ROOT_FILES = frozenset({"install_id"})
_NOUS = "nous"

# The line the dashboard's action status reads the undo point from.
UNDO_POINT_LINE = "Undo point: "
# The line it reads the messaging platforms ``--messaging-off`` switched off from (card names, ", ").
MESSAGING_OFF_LINE = "Messaging switched off: "
# The line it reads how many scheduled jobs ``--routines-paused`` paused from (a count).
ROUTINES_PAUSED_LINE = "Routines paused: "
# The line it reads a gateway that did not start again after the restore from: the files arrived,
# but the agent's bots and scheduled jobs are not running until it does.
GATEWAY_DOWN_LINE = "Gateway did not start again: "


def merge_config(archive_cfg: dict[str, Any], host_cfg: dict[str, Any]) -> dict[str, Any]:
    merged = dict(archive_cfg)
    for key in HOST_CONFIG_KEYS:
        if key in host_cfg:
            merged[key] = copy.deepcopy(host_cfg[key])
        else:
            merged.pop(key, None)
    return merged


def merge_auth(archive_store: dict[str, Any], host_store: dict[str, Any]) -> dict[str, Any]:
    """The archive's auth store with the destination's Nous Portal sign-in in place of its own."""
    merged = copy.deepcopy(archive_store)
    for section in ("providers", "credential_pool"):
        raw_ours = host_store.get(section)
        ours: dict[str, Any] = raw_ours if isinstance(raw_ours, dict) else {}
        theirs = merged.get(section)
        if not isinstance(theirs, dict):
            if _NOUS not in ours:
                continue
            theirs = merged[section] = {}
        theirs.pop(_NOUS, None)
        if _NOUS in ours:
            theirs[_NOUS] = copy.deepcopy(ours[_NOUS])
    if _NOUS in (merged.get("active_provider"), host_store.get("active_provider")):
        merged["active_provider"] = host_store.get("active_provider")
    return merged


def _yaml_map(raw: bytes, what: str) -> dict[str, Any]:
    text = raw.decode("utf-8-sig")
    data = yaml.safe_load(text) if text.strip() else None  # config-reader: ok — raw keep-host merge of one file
    if data is not None and not isinstance(data, dict):
        raise ValueError(f"{what} is not a mapping")
    return dict(data or {})


def _auth_store(raw: bytes) -> dict[str, Any]:
    data = json.loads(raw.decode("utf-8-sig") or "{}")
    if not isinstance(data, dict):
        raise ValueError("the backup's auth.json is not an auth store")
    return data


def _live(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def _home_parts(parts: tuple[str, ...]) -> tuple[str, ...]:
    """``parts`` relative to the profile home they sit in (the root or ``profiles/<name>``)."""
    return parts[2:] if len(parts) >= 3 and parts[0] == "profiles" else parts


def _is_auth_store(parts: tuple[str, ...]) -> bool:
    return parts == ("auth.json",) or (len(parts) == 3 and parts[0] == "profiles" and parts[2] == "auth.json")


def kept_summary(root: Path) -> list[str]:
    """Human lines for what a keep-host restore leaves as the destination has it."""
    try:
        cfg = _yaml_map(_live(root / "config.yaml"), "config.yaml")
        store = _auth_store(_live(root / "auth.json"))
    except (OSError, ValueError) as exc:
        return [f"  (this agent's settings could not be read: {exc})"]
    env = _live(root / ".env").decode("utf-8-sig", "replace")
    names = sorted({n for n in map(_env_name, env.splitlines()) if n and host_env_key(n)})
    signed_in = _NOUS in (store.get("providers") or {})
    return [f"  config.yaml: {', '.join(k for k in HOST_CONFIG_KEYS if k in cfg) or '(none set here)'}",
            f"  .env: {', '.join(names) or '(none set here)'}",
            f"  auth.json: {'its Nous Portal sign-in' if signed_in else '(not signed in to Nous Portal)'}"]


def _pausable(cron_jobs: Any, job: dict[str, Any]) -> bool:
    """A job that could fire: runnable and not finished (a recurring job in error still fires)."""
    return cron_jobs.is_job_runnable(job) and not (
        cron_jobs.is_terminal_job(job) and not cron_jobs._is_recoverable_error_job(job))


def _pause_store(stage: Path) -> list[str]:
    """Pause every job that could fire in the cron store under *stage* (a home with
    ``cron/jobs.json``) the way ``qubit cron pause`` writes it; the names it paused."""
    names = []
    with cron_jobs.use_cron_store(stage):
        # The repairs the receiver's due scan would make (an ``id`` older writers left out):
        # pause_job resolves the store by ``id``.
        rows = cron_jobs.load_jobs()
        if cron_jobs._normalize_due_scan_records(rows):
            cron_jobs.save_jobs(rows, replace=True)
        for job in cron_jobs.list_jobs(include_disabled=True):
            if _pausable(cron_jobs, job):
                cron_jobs.pause_job(job["id"], reason="Paused by the transfer: resume it to run it here",
                                    skip_missed=True)
                names.append(str(job.get("name") or job["id"]))
    return names


@contextmanager
def paused_jobs_copy(jobs_file: Path, stage_parent: Path):
    """``(path, names)``: a copy of *jobs_file* with every job that could fire paused, for an
    archive that must never carry a runnable copy (``qubit backup --routines-paused``: a receiver
    older than ``--routines-paused`` restores the jobs as they are). The live store is untouched;
    the copy is removed on exit."""
    stage = stage_parent / f".routines-paused-{secrets.token_hex(4)}"
    staged = stage / "cron" / "jobs.json"
    try:
        staged.parent.mkdir(parents=True)
        shutil.copyfile(jobs_file, staged)
        yield staged, _pause_store(stage)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def routine_stores(files: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    """The ``cron/jobs.json`` of the root and of each profile among a backup's ``(path, rel)``."""
    return [entry for entry in files if _home_parts(entry[1].parts) == ("cron", "jobs.json")]


def write_paused_routines(zf: zipfile.ZipFile, jobs_files: list[tuple[Path, Path]], qubit_root: Path,
                          errors: list[str]) -> int:
    """``qubit backup --routines-paused``: archive each job store with every job that could fire
    paused; how many it paused. The live stores keep running: only the archive's copies are paused."""
    paused = 0
    for abs_path, rel_path in jobs_files:
        try:
            with paused_jobs_copy(abs_path, qubit_root / "backups") as (staged, names):
                _write_zip_file(zf, staged, str(rel_path))
                paused += len(names)
        except (OSError, ValueError) as exc:
            errors.append(f"{rel_path}: {exc}")
    return paused
