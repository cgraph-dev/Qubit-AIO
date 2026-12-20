"""Ops backup/transfer routes adapted to Qubit's portable/profile stores.

Ports ``web_routers/transfer.py`` behavior onto Qubit's real backend:
- base64 slices of a confined backup archive and bounded chunk uploads;
- profile pack/receive/status/undo over ``qubit_cli.profiles``
  ``export_profile``/``import_profile``/``delete_profile``;
- restore through the existing passphrase-sealed ``dashboard_ops``
  ``backup_restore`` contract (e-stop, confirmation, enrollment gate).

Secrets (passphrases, credential values) are never logged or returned.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .qubit_compat_responses import _redact, _staged

CHUNK_MAX = 8 * 1024 * 1024
TRANSFER_MAX_BYTES = 32 * 1024 ** 3
_BODY_MAX = CHUNK_MAX * 4 // 3 + 4096
_UPLOAD_PREFIX = "transfer-upload-"
_UPLOAD_ID_LEN = 24
_UPLOAD_STALE_SECONDS = 3600
_PACK_PREFIX = "transfer-profiles-"
_PROFILES_KIND = "profiles"
_PACK_MANIFEST = "manifest.json"
_PACK_FORMAT = 1
_MANIFEST_MAX_BYTES = 1024 * 1024
_PACK_INNER_MAX_BYTES = 1024 ** 3
_PACK_MAX_PROFILES = 64
_TRANSFER_MARKER = ".transferred-by"
_RUNS_FILE = ".qubit-transfer-runs.json"

_UPLOAD_LOCKS: Dict[str, threading.Lock] = {}
_UPLOAD_LOCKS_GUARD = threading.Lock()
_RUNS_CACHE: Dict[str, Dict[str, Any]] = {}
_RUNS_LOCK = threading.RLock()


class TransferFailure(Exception):
    def __init__(self, status: int, code: str, detail: str,
                 **extra: Any) -> None:
        super().__init__(detail)
        self.status = int(status)
        self.code = str(code)
        self.detail = str(detail)
        self.extra = extra

    def body(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "ok": False, "state": "FAILED",
            "code": self.code,
            "detail": _redact(self.detail)[:400],
        }
        out.update(self.extra)
        return out


def _error(exc: TransferFailure) -> Tuple[int, Dict[str, Any]]:
    return exc.status, exc.body()


def _audit(op: str, detail: Dict[str, Any]) -> None:
    try:
        from .logging_setup import log_event
        fields = {k: _redact(v)[:160] for k, v in detail.items()}
        log_event(f"qubit_transfer.{op}", **fields)
    except Exception:
        pass


def _estop(cfg: Any) -> bool:
    try:
        from .broker import estop_engaged
        return bool(estop_engaged(cfg))
    except Exception:
        try:
            from . import power as PW
            return bool(PW.estop_engaged(cfg))
        except Exception:
            return True


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _refuse_estop(cfg: Any, what: str) -> None:
    if _estop(cfg):
        raise TransferFailure(
            403, "EMERGENCY_STOP",
            f"emergency stop latched; {what} refused",
            owner="qubit-policy",
            rollback="nothing changed; nothing to roll back")


def _profiles_module(cfg: Any) -> Any:
    from . import qubit_runtime
    qubit_runtime.ensure_path()
    try:
        qubit_runtime.use_qubit_home(cfg)
    except Exception:
        pass
    from qubit_cli import profiles as P  # type: ignore
    return P


def _profile_cfg(cfg: Any, profile: Any, route: str, *,
                 destructive: bool = False) -> Any:
    raw = str(profile or "").strip()
    if not raw or raw.lower() == "current":
        if destructive:
            try:
                from . import qubit_runtime
                qubit_runtime.ensure_path()
                from qubit_cli.web_routers._common import destructive_profile
                destructive_profile(None, route)
            except TransferFailure:
                raise
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                if status:
                    raise TransferFailure(
                        int(status), "PROFILE_REQUIRED",
                        _redact(str(getattr(exc, "detail", exc)))[:300])
        return cfg
    try:
        P = _profiles_module(cfg)
        canon = P.normalize_profile_name(raw)
        P.validate_profile_name(canon)
        home = P.get_profile_dir(canon)
    except ValueError as exc:
        raise TransferFailure(400, "PROFILE_BAD_NAME",
                              _redact(str(exc))[:300]) from None
    except Exception as exc:
        raise TransferFailure(400, "PROFILE_INVALID",
                              _redact(str(exc))[:300]) from None
    if canon == "default":
        if not home.is_dir():
            return cfg
        try:
            from .qubit_compat import settings_profile_home, _named_state_config
            scoped = settings_profile_home(cfg, {"profile": raw})
            if scoped is None:
                return cfg
            return _named_state_config(cfg, scoped)
        except Exception:
            return cfg
    if not home.is_dir():
        raise TransferFailure(404, "PROFILE_NOT_FOUND",
                              f"no profile {raw!r}")
    try:
        from .qubit_compat import settings_profile_home, _named_state_config
        scoped = settings_profile_home(cfg, {"profile": raw})
        if scoped is None:
            return cfg
        return _named_state_config(cfg, scoped)
    except Exception as exc:
        status = getattr(exc, "status_code", 400)
        raise TransferFailure(
            int(status or 400), "PROFILE_INVALID",
            _redact(str(getattr(exc, "detail", exc)))[:300]) from None


def _backups_dir(cfg: Any) -> Path:
    return Path(cfg.state_dir()) / "backups"


def _ensure_backups_dir(cfg: Any) -> Path:
    target = _backups_dir(cfg)
    target.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target, 0o700)
    except OSError:
        pass
    return target


def _is_under(root: Path, target: Path) -> bool:
    try:
        root = Path(root).resolve(strict=False)
        target = Path(target).resolve(strict=False)
    except OSError:
        return False
    return target == root or root in target.parents


def _resolve_archive(cfg: Any, archive: Any, *,
                     require_exists: bool = True) -> Path:
    text = str(archive or "").strip()
    if not text or "\x00" in text or len(text) > 4096:
        raise TransferFailure(400, "MALFORMED", "archive path required")
    try:
        raw = Path(text).expanduser()
        if not raw.is_absolute():
            raw = _backups_dir(cfg) / raw
        target = raw.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        raise TransferFailure(400, "BACKUP_INVALID_PATH",
                              "Invalid backup path") from None
    state = Path(cfg.state_dir()).resolve(strict=False)
    backups = _backups_dir(cfg).resolve(strict=False)
    allowed_under_backups = _is_under(backups, target)
    allowed_portable = (
        _is_under(state, target)
        and target.name.startswith("portable-")
        and target.name.endswith(".vbp"))
    if not (allowed_under_backups or allowed_portable):
        raise TransferFailure(
            403, "BACKUP_OUTSIDE_DIR",
            "Backup is outside the dashboard backup directory",
            owner="qubit-policy",
            rollback="nothing read or changed")
    if require_exists and not target.is_file():
        raise TransferFailure(404, "BACKUP_NOT_FOUND", "Backup not found")
    return target


def _upload_path(cfg: Any, upload_id: Any) -> Tuple[str, Path]:
    uid = str(upload_id or "")
    if (len(uid) != _UPLOAD_ID_LEN
            or any(c not in "0123456789abcdef" for c in uid)):
        raise TransferFailure(404, "UPLOAD_NOT_FOUND", "Unknown upload")
    return uid, _backups_dir(cfg) / f"{_UPLOAD_PREFIX}{uid}.vbp"


def _upload_lock(path: Path) -> threading.Lock:
    with _UPLOAD_LOCKS_GUARD:
        return _UPLOAD_LOCKS.setdefault(path.name, threading.Lock())


def _append_chunk(path: Path, offset: int, data: bytes,
                  create: bool) -> int:
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        except FileExistsError:
            raise TransferFailure(409, "UPLOAD_EXISTS",
                                  "That upload already exists") from None
    try:
        with _upload_lock(path), path.open("r+b") as handle:
            received = handle.seek(0, os.SEEK_END)
            if offset > received:
                raise TransferFailure(
                    409, "offset_gap",
                    f"offset_gap: received {received}",
                    received=received)
            if offset + len(data) > TRANSFER_MAX_BYTES:
                raise TransferFailure(413, "TRANSFER_TOO_LARGE",
                                      "The backup is too large to transfer")
            handle.seek(offset)
            held = handle.read(len(data))
            if held != data[:len(held)]:
                raise TransferFailure(
                    409, "CHUNK_MISMATCH",
                    "The chunk differs from the bytes already received")
            suffix = data[len(held):]
            if suffix:
                try:
                    handle.write(suffix)
                    handle.flush()
                except Exception:
                    with contextlib.suppress(OSError):
                        handle.truncate(received)
                    raise
            return max(received, offset + len(data))
    except TransferFailure:
        if create and path.exists() and path.stat().st_size == 0:
            with contextlib.suppress(OSError):
                path.unlink()
        raise
    except Exception as exc:
        if create and path.exists() and path.stat().st_size == 0:
            with contextlib.suppress(OSError):
                path.unlink()
        raise TransferFailure(500, "TRANSFER_WRITE_FAILED",
                              _redact(str(exc))[:300]) from None


def _prune_uploads(current: Path) -> None:
    for pattern in (f"{_UPLOAD_PREFIX}*.vbp", f"{_UPLOAD_PREFIX}*.zip"):
        for path in current.parent.glob(pattern):
            with contextlib.suppress(OSError):
                if (path != current and path.is_file()
                        and time.time() - path.stat().st_mtime
                        > _UPLOAD_STALE_SECONDS):
                    path.unlink()


def _prune_packs(current: Path) -> None:
    for path in current.parent.glob(f"{_PACK_PREFIX}*.tar"):
        with contextlib.suppress(OSError):
            if (path != current and path.is_file()
                    and time.time() - path.stat().st_mtime > _UPLOAD_STALE_SECONDS):
                path.unlink()


def _read_chunk(target: Path, offset: int, length: int) -> Dict[str, Any]:
    size = target.stat().st_size
    with target.open("rb") as handle:
        handle.seek(offset)
        data = handle.read(length)
    return {"data": base64.b64encode(data).decode("ascii"),
            "offset": offset, "size": size,
            "done": offset + len(data) >= size}


def _guard_confirm(cfg: Any, action: str, detail: str,
                   q: Dict[str, str], b: Dict[str, Any],
                   payload: Dict[str, Any]
                   ) -> Optional[Tuple[int, Dict[str, Any]]]:
    _install_compat_runner_hook()
    from .qubit_compat import _compat_confirm
    if q.get("confirmation_id") or b.get("confirmation_id"):
        q = {k: v for k, v in q.items() if k != "confirm"}
        b = {k: v for k, v in b.items() if k != "confirm"}
    return _compat_confirm(cfg, action, detail, q, b,
                           payload=payload, match_payload=True)


def _install_compat_runner_hook() -> None:
    try:
        from . import dashboard_ops as OPS
        if getattr(OPS, "_qubit_transfer_runner_hook", False):
            return
        original = OPS._compat_runner

        def runner(action: str):
            if action in ("transfer.pack", "transfer.pack_upload"):
                def _run(cfg: Any, payload: Dict[str, Any]) -> Any:
                    from . import qubit_compat as HC
                    return HC.h_transfer_pack(
                        cfg, {}, {**dict(payload or {}), "confirm": True}, {})
                return _run
            if action == "transfer.profiles_undo":
                def _run(cfg: Any, payload: Dict[str, Any]) -> Any:
                    from . import qubit_compat as HC
                    return HC.h_transfer_profiles_undo(
                        cfg, {}, {**dict(payload or {}), "confirm": True}, {})
                return _run
            return original(action)

        OPS._compat_runner = runner
        OPS._qubit_transfer_runner_hook = True
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

def h_backup_chunk(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(cfg, q.get("profile"),
                              "GET /api/ops/backup/chunk")
        archive = str(q.get("archive") or "")
        if not archive.strip():
            raise TransferFailure(400, "MALFORMED", "archive required")
        try:
            offset = int(q.get("offset", "0") or "0")
        except (TypeError, ValueError):
            raise TransferFailure(400, "BACKUP_RANGE",
                                  "offset/length out of range") from None
        try:
            length = int(q.get("length", str(CHUNK_MAX)) or CHUNK_MAX)
        except (TypeError, ValueError):
            raise TransferFailure(400, "BACKUP_RANGE",
                                  "offset/length out of range") from None
        if offset < 0 or not 0 < length <= CHUNK_MAX:
            raise TransferFailure(400, "BACKUP_RANGE",
                                  "offset/length out of range")
        target = _resolve_archive(scoped, archive)
        chunk = _read_chunk(target, offset, length)
        return 200, {"ok": True, **chunk}
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_READ_FAILED",
                     "detail": _redact(str(exc))[:300]}


def h_transfer_chunk(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(
            cfg, q.get("profile") or b.get("profile"),
            "POST /api/ops/transfer/chunk", destructive=True)
        _refuse_estop(scoped, "transfer chunk")
        encoded = b.get("data", "")
        if encoded is None:
            encoded = ""
        if not isinstance(encoded, str):
            raise TransferFailure(400, "MALFORMED", "data must be base64 text")
        if len(encoded) > _BODY_MAX:
            raise TransferFailure(413, "TRANSFER_CHUNK_TOO_LARGE",
                                  "Chunk is too large")
        try:
            data = base64.b64decode(encoded, validate=True) if encoded else b""
        except (binascii.Error, ValueError):
            raise TransferFailure(400, "TRANSFER_BAD_BASE64",
                                  "data is not base64") from None
        if len(data) > CHUNK_MAX:
            raise TransferFailure(413, "TRANSFER_CHUNK_TOO_LARGE",
                                  "Chunk is too large")
        offset = b.get("offset")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise TransferFailure(
                400, "MALFORMED",
                "offset must be a non-negative integer")
        upload_id = str(b.get("upload_id") or "")
        create = not upload_id
        if create:
            if offset:
                raise TransferFailure(400, "MALFORMED",
                                      "A new upload starts at offset 0")
            upload_id = secrets.token_hex(_UPLOAD_ID_LEN // 2)
        _uid, path = _upload_path(scoped, upload_id)
        if not create and not path.is_file():
            raise TransferFailure(404, "UPLOAD_NOT_FOUND", "Unknown upload")
        expected = b.get("expected_size")
        if expected is None:
            expected = b.get("size")
        if expected is not None:
            if (isinstance(expected, bool) or not isinstance(expected, int)
                    or expected < 0 or expected > TRANSFER_MAX_BYTES):
                raise TransferFailure(
                    400, "MALFORMED",
                    "expected size must be a non-negative integer")
            existing = path.stat().st_size if path.is_file() else 0
            if max(existing, offset + len(data)) > expected:
                raise TransferFailure(
                    409, "SIZE_EXCEEDED",
                    f"The upload would hold {max(existing, offset + len(data))} "
                    f"bytes, more than the declared {expected}")
        received = _append_chunk(path, offset, data, create)
        if create:
            _prune_uploads(path)
        out: Dict[str, Any] = {
            "ok": True, "upload_id": upload_id, "received": received}
        if expected is not None:
            out["size"] = expected
            out["done"] = received == expected
        return 200, out
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_WRITE_FAILED",
                     "detail": _redact(str(exc))[:300]}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", text.strip().lower()).strip("-_")[:64]


def _host_slug() -> str:
    try:
        return _slug(socket.gethostname().split(".")[0]) or "computer"
    except Exception:
        return "computer"


def _valid_new_name(P: Any, name: Any) -> Optional[str]:
    if not isinstance(name, str):
        return None
    try:
        canon = P.normalize_profile_name(name)
        P.validate_profile_name(canon)
    except ValueError:
        return None
    return None if canon == "default" else canon


def _machine_profile_names(P: Any) -> List[str]:
    try:
        root = P._get_profiles_root()
        names = sorted(entry.name for entry in root.iterdir()
                       if not entry.name.startswith("."))
    except FileNotFoundError:
        names = []
    except OSError:
        names = []
    return ["default", *names]


def _sign_ins(profile_dir: Path) -> List[str]:
    try:
        data = json.loads((profile_dir / "auth.json").read_text(
            encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    names = set()
    for key in ("providers", "credential_pool"):
        section = data.get(key)
        if isinstance(section, dict):
            names.update(str(name) for name, value in section.items() if value)
    names.discard("nous")
    return sorted(names)


def _profile_display_name(P: Any, name: str, profile_dir: Path) -> str:
    try:
        meta = P.read_profile_meta(profile_dir)
        value = str(meta.get("display_name") or "").strip()
        if value:
            return value
    except Exception:
        pass
    return ""


def h_transfer_profiles(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        P = _profiles_module(cfg)
        infos = P.list_profiles(lazy_skill_count=True)
        rows = []
        for info in infos:
            profile_dir = Path(getattr(info, "path", "") or "")
            rows.append({
                "name": str(info.name),
                "display_name": str(info.display_name or ""),
                "is_default": bool(info.is_default),
                "model": info.model,
                "provider": info.provider,
                "description": str(info.description or ""),
                "sign_ins": _sign_ins(profile_dir) if profile_dir else [],
                "transferable": True,
            })
        return 200, {
            "ok": True,
            "names": _machine_profile_names(P),
            "host": _host_slug(),
            "profiles": rows,
        }
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_PROFILES_FAILED",
                     "detail": _redact(str(exc))[:300]}


def _pack_profiles(scoped: Any, names: Any) -> Dict[str, Any]:
    if not isinstance(names, list) or not names \
            or not all(isinstance(n, str) for n in names):
        raise TransferFailure(
            400, "MALFORMED",
            "profiles must be a non-empty list of agent names")
    P = _profiles_module(scoped)
    chosen: List[str] = []
    for raw in names:
        try:
            canon = P.normalize_profile_name(raw)
            P.validate_profile_name(canon)
        except ValueError as exc:
            raise TransferFailure(400, "PROFILE_BAD_NAME",
                                  _redact(str(exc))[:300]) from None
        directory = P.get_profile_dir(canon)
        if not directory.is_dir():
            raise TransferFailure(
                400, "TRANSFER_UNKNOWN_PROFILE",
                f"No such agent on this computer: {canon}")
        if canon not in chosen:
            chosen.append(canon)
    if not chosen:
        raise TransferFailure(400, "MALFORMED",
                              "Choose at least one agent to copy.")
    if len(chosen) > _PACK_MAX_PROFILES:
        raise TransferFailure(400, "MALFORMED",
                              f"At most {_PACK_MAX_PROFILES} agents per pack")
    backups = _ensure_backups_dir(scoped)
    out = backups / (
        f"{_PACK_PREFIX}{time.strftime('%Y%m%d-%H%M%S')}-"
        f"{secrets.token_hex(4)}.tar")
    tmp_name = ""
    try:
        with tempfile.TemporaryDirectory(prefix=".transfer-pack-",
                                         dir=str(backups.parent)) as work:
            root = Path(work)
            inner_dir = root / "inner"
            inner_dir.mkdir()
            manifest: Dict[str, Any] = {"format": _PACK_FORMAT, "profiles": []}
            packed_rows: List[Dict[str, Any]] = []
            inner: List[Tuple[str, Path]] = []
            for canon in chosen:
                profile_dir = P.get_profile_dir(canon)
                target = inner_dir / canon
                exported = Path(P.export_profile(canon, str(target)))
                if not exported.is_file():
                    raise TransferFailure(
                        400, "TRANSFER_PACK_FAILED",
                        f"Could not export profile {canon!r}")
                display = _profile_display_name(P, canon, profile_dir)
                sign_ins = _sign_ins(profile_dir)
                manifest["profiles"].append({
                    "root": canon,
                    "display_name": display,
                    "sign_ins": sign_ins,
                    "homes": [],
                })
                inner.append((f"{canon}.tar.gz", exported))
                packed_rows.append({
                    "name": canon,
                    "display_name": display,
                    "sign_ins": sign_ins,
                })
            manifest_path = root / _PACK_MANIFEST
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            fd, tmp_name = tempfile.mkstemp(
                dir=str(backups), prefix=f".{out.name}.", suffix=".tmp")
            with os.fdopen(fd, "wb") as handle:
                try:
                    os.fchmod(handle.fileno(), 0o600)
                except OSError:
                    pass
                with tarfile.open(fileobj=handle, mode="w",
                                  format=tarfile.GNU_FORMAT) as tf:
                    tf.add(str(manifest_path), arcname=_PACK_MANIFEST)
                    for arcname, path in inner:
                        tf.add(str(path), arcname=arcname)
                handle.flush()
                try:
                    os.fsync(handle.fileno())
                except OSError:
                    pass
            os.replace(tmp_name, out)
            tmp_name = ""
            with contextlib.suppress(OSError):
                os.chmod(out, 0o600)
            _prune_packs(out)
            return {"archive": str(out), "size": out.stat().st_size,
                    "profiles": packed_rows}
    except TransferFailure:
        raise
    except Exception as exc:
        raise TransferFailure(400, "TRANSFER_PACK_FAILED",
                              _redact(str(exc))[:300]) from None
    finally:
        if tmp_name:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)


def _classify_archive(path: Path) -> Dict[str, Any]:
    try:
        with path.open("rb") as handle:
            head = handle.read(min(path.stat().st_size, 1024 * 1024))
    except OSError as exc:
        raise TransferFailure(400, "TRANSFER_ARCHIVE_UNREADABLE",
                              _redact(str(exc))[:300]) from None
    if head.startswith(b"VBPORT1\n"):
        from . import portable as PT
        try:
            info = PT.bundle_info(head)
        except Exception as exc:
            raise TransferFailure(400, "TRANSFER_BACKUP_INVALID",
                                  _redact(str(exc))[:300]) from None
        return {"kind": "portable-state", "encrypted": True,
                "schema_version": info.schema_version,
                "openssl_version": info.openssl_version,
                "ready_for_restore": True}
    try:
        with tarfile.open(path, "r:") as outer:
            manifest = _read_pack_manifest(outer)
        rows = []
        for entry in manifest.get("profiles", []):
            if isinstance(entry, dict) and entry.get("root"):
                rows.append({"name": str(entry.get("root")),
                             "display_name": str(entry.get("display_name") or ""),
                             "sign_ins": list(entry.get("sign_ins") or [])})
        return {"kind": "profiles", "ready_for_restore": True,
                "profiles": rows}
    except Exception:
        raise TransferFailure(
            400, "TRANSFER_UNSUPPORTED_ARCHIVE",
            "The archive is not a Qubit portable-state backup or profile pack") \
            from None


def h_transfer_pack(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                    p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(
            cfg, q.get("profile") or b.get("profile"),
            "POST /api/ops/transfer/pack", destructive=False)
        _refuse_estop(scoped, "transfer pack")
        if "profiles" in b:
            names = b.get("profiles")
            if not isinstance(names, list) or not names \
                    or not all(isinstance(n, str) for n in names):
                raise TransferFailure(
                    400, "MALFORMED",
                    "profiles must be a non-empty list of agent names")
            P = _profiles_module(scoped)
            atoms = []
            for raw in names:
                try:
                    canon = P.normalize_profile_name(raw)
                    P.validate_profile_name(canon)
                except ValueError as exc:
                    raise TransferFailure(400, "PROFILE_BAD_NAME",
                                          _redact(str(exc))[:300]) from None
                if canon not in atoms:
                    directory = P.get_profile_dir(canon)
                    if not directory.is_dir():
                        raise TransferFailure(
                            400, "TRANSFER_UNKNOWN_PROFILE",
                            f"No such agent on this computer: {canon}")
                    atoms.append(canon)
            guard = _guard_confirm(
                scoped, "transfer.pack",
                f"Packing {len(atoms)} profile(s) requires confirmation: "
                "re-POST with {\"confirm\": true}", q, b,
                payload={"profiles": atoms,
                         "profile": str(q.get("profile") or b.get("profile") or "")})
            if guard is not None:
                return guard
            result = _pack_profiles(scoped, names)
            _audit("pack", {"profiles": len(atoms),
                            "bytes": result.get("size", 0)})
            return 200, {"ok": True, **result}
        if "upload_id" in b or "archive" in b:
            if b.get("upload_id"):
                _uid, target = _upload_path(scoped, b.get("upload_id"))
                if not target.is_file():
                    raise TransferFailure(404, "UPLOAD_NOT_FOUND",
                                          "Unknown upload")
                size = b.get("size")
                if size is not None:
                    if (isinstance(size, bool) or not isinstance(size, int)
                            or target.stat().st_size != size):
                        raise TransferFailure(
                            409, "TRANSFER_SIZE_MISMATCH",
                            f"The upload holds {target.stat().st_size} bytes, "
                            f"not {size}")
            else:
                target = _resolve_archive(scoped, b.get("archive"))
            guard = _guard_confirm(
                scoped, "transfer.pack_upload",
                f"Finalizing staged backup {target.name!r} requires "
                "confirmation: re-POST with {\"confirm\": true}", q, b,
                payload={"archive": str(target),
                         "size": target.stat().st_size,
                         "profile": str(q.get("profile") or b.get("profile") or "")})
            if guard is not None:
                return guard
            info = _classify_archive(target)
            out = {"ok": True, "archive": str(target),
                   "size": target.stat().st_size, **info}
            _audit("pack_archive", {"bytes": out["size"],
                                    "kind": info.get("kind", "")})
            return 200, out
        raise TransferFailure(
            400, "MALFORMED",
            "profiles must be a non-empty list of agent names")
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_PACK_FAILED",
                     "detail": _redact(str(exc))[:300]}


def h_transfer_pack_discard(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(
            cfg, q.get("profile") or b.get("profile"),
            "POST /api/ops/transfer/pack/discard", destructive=False)
        _refuse_estop(scoped, "transfer pack discard")
        if b.get("archive"):
            target = _resolve_archive(scoped, b.get("archive"))
            if not target.name.startswith(_PACK_PREFIX):
                raise TransferFailure(403, "NOT_TRANSFER_PACK",
                                      "Not a transfer pack")
            target.unlink(missing_ok=True)
            return 200, {"ok": True, "discarded": True,
                         "archive": str(target)}
        if b.get("upload_id"):
            _uid, target = _upload_path(scoped, b.get("upload_id"))
            existed = target.is_file()
            if not existed:
                raise TransferFailure(404, "UPLOAD_NOT_FOUND",
                                      "Unknown upload")
            target.unlink(missing_ok=True)
            return 200, {"ok": True, "discarded": True,
                         "upload_id": _uid}
        raise TransferFailure(400, "MALFORMED", "archive required")
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_DISCARD_FAILED",
                     "detail": _redact(str(exc))[:300]}


# --- profile receive / status / undo ---------------------------------------

def _runs_path(P: Any) -> Path:
    return Path(P._get_default_qubit_home()) / _RUNS_FILE


def _load_runs(P: Any) -> Dict[str, Any]:
    path = _runs_path(P)
    key = str(path)
    with _RUNS_LOCK:
        cached = _RUNS_CACHE.get(key)
        if cached is not None:
            return cached
        runs: Dict[str, Any] = {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("runs"), dict):
                runs = {str(k): v for k, v in raw["runs"].items()
                        if isinstance(v, dict)}
        except (OSError, ValueError):
            pass
        _RUNS_CACHE[key] = runs
        return runs


def _save_runs(P: Any, runs: Dict[str, Any]) -> None:
    path = _runs_path(P)
    key = str(path)
    with _RUNS_LOCK:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Keep recent runs bounded.
            if len(runs) > 100:
                ordered = sorted(
                    runs.items(),
                    key=lambda item: float(item[1].get("created_at") or 0))
                runs = dict(ordered[-100:])
                _RUNS_CACHE[key] = runs
            fd, tmp = tempfile.mkstemp(
                dir=str(path.parent), prefix=".transfer-runs.", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                try:
                    os.fchmod(handle.fileno(), 0o600)
                except OSError:
                    pass
                json.dump({"schema": 1, "runs": runs}, handle)
                handle.flush()
                try:
                    os.fsync(handle.fileno())
                except OSError:
                    pass
            os.replace(tmp, path)
            _RUNS_CACHE[key] = runs
        except OSError:
            _RUNS_CACHE[key] = runs


def _action_id(request_key: Optional[str]) -> str:
    if not request_key:
        return secrets.token_hex(16)
    return hashlib.sha256(
        f"default\0{request_key}".encode("utf-8")).hexdigest()[:32]


def _wanted(raw: Any, P: Any) -> List[Tuple[str, str]]:
    if not isinstance(raw, list) or not raw:
        raise TransferFailure(400, "MALFORMED",
                              "profiles must be a non-empty list")
    wanted: List[Tuple[str, str]] = []
    for item in raw:
        root, name = (item.get("archive_root"), item.get("name")) \
            if isinstance(item, dict) else (None, None)
        canon = _valid_new_name(P, name) if isinstance(name, str) else None
        if not isinstance(root, str) or not root or canon is None:
            raise TransferFailure(
                400, "MALFORMED",
                f"{name!r} cannot name a new agent here")
        if canon in {c for _, c in wanted}:
            raise TransferFailure(400, "MALFORMED",
                                  f"{canon} is chosen for two agents")
        wanted.append((root, canon))
    return wanted


def _read_pack_manifest(outer: tarfile.TarFile) -> Dict[str, Any]:
    try:
        member = outer.getmember(_PACK_MANIFEST)
    except KeyError:
        raise ValueError("The transfer has no readable list of agents.") from None
    if not member.isfile() or member.size > _MANIFEST_MAX_BYTES:
        raise ValueError("The transfer's list of agents is too large.")
    source = outer.extractfile(member)
    if source is None:
        raise ValueError("The transfer has no readable list of agents.")
    data = source.read(_MANIFEST_MAX_BYTES + 1)
    manifest = json.loads(data.decode("utf-8"))
    if not isinstance(manifest, dict) or not isinstance(
            manifest.get("profiles"), list):
        raise ValueError("The transfer has no readable list of agents.")
    return manifest


def _safe_archive_root(root: str) -> bool:
    return (bool(root) and len(root) <= 64 and "/" not in root
            and "\\" not in root and ".." not in root
            and not root.startswith("."))


def _run_receive(cfg: Any, P: Any, action_id: str, path: Path,
                 wanted: List[Tuple[str, str]]) -> None:
    runs = _load_runs(P)
    record = runs.get(action_id)
    if not isinstance(record, dict):
        return
    lines: List[str] = []
    result: Dict[str, Any] = {"created": [], "failed": [],
                              "messaging_off": {}, "routines_paused": {}}
    code = 1
    try:
        with tarfile.open(path, "r:") as outer:
            manifest = _read_pack_manifest(outer)
            entries = [entry for entry in manifest.get("profiles", [])
                       if isinstance(entry, dict)]
            by_root = {str(entry.get("root")): entry for entry in entries}
            for archive_root, canon in wanted:
                try:
                    if not _safe_archive_root(archive_root):
                        raise ValueError("The transfer's agent name is invalid.")
                    if archive_root not in by_root:
                        raise ValueError(
                            f"The transfer holds no agent {archive_root}.")
                    member_name = f"{archive_root}.tar.gz"
                    try:
                        member = outer.getmember(member_name)
                    except KeyError:
                        raise ValueError(
                            f"The transfer holds no agent {archive_root}.") \
                            from None
                    if not member.isfile() \
                            or member.size > _PACK_INNER_MAX_BYTES:
                        raise ValueError(
                            f"The transfer's archive for {archive_root} is "
                            "missing or larger than one transfer may unpack.")
                    profile_dir = P.get_profile_dir(canon)
                    if os.path.lexists(profile_dir):
                        raise ValueError(
                            f"This machine already has an agent called "
                            f"{canon}; nothing was written for it.")
                    with tempfile.TemporaryDirectory(
                            prefix="qubit-transfer-receive-") as tmp:
                        inner_path = Path(tmp) / f"{canon}.tar.gz"
                        source = outer.extractfile(member)
                        if source is None:
                            raise ValueError(
                                f"The transfer holds no agent {archive_root}.")
                        with source, inner_path.open("wb") as out:
                            shutil.copyfileobj(source, out)
                        P.import_profile(str(inner_path), name=canon)
                    profile_dir = P.get_profile_dir(canon)
                    token = secrets.token_hex(16)
                    try:
                        marker = profile_dir / _TRANSFER_MARKER
                        marker.write_text(f"{action_id}:{token}",
                                          encoding="utf-8")
                        with contextlib.suppress(OSError):
                            os.chmod(marker, 0o600)
                        facts = profile_dir.stat()
                        identity = [facts.st_dev, facts.st_ino]
                    except Exception:
                        with contextlib.suppress(Exception):
                            P.delete_profile(canon, yes=True)
                        raise
                    result["created"].append({
                        "root": archive_root, "name": canon,
                        "token": token, "identity": identity})
                    lines.append(f"Added {canon}")
                except Exception as exc:
                    error = str(exc) or type(exc).__name__
                    result["failed"].append({
                        "root": archive_root, "name": canon, "error": error})
                    lines.append(f"Could not add {canon}: {error}")
        code = 0
    except Exception as exc:
        lines.append(f"The transfer could not be read: {exc}")
    finally:
        record.update({
            "running": False,
            "exit_code": code,
            "result": result,
            "lines": lines,
        })
        runs[action_id] = record
        _save_runs(P, runs)
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)


def h_transfer_profiles_receive(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(
            cfg, q.get("profile") or b.get("profile"),
            "POST /api/ops/transfer/profiles", destructive=True)
        _refuse_estop(scoped, "profile transfer")
        P = _profiles_module(scoped)
        upload_id = str(b.get("upload_id") or "")
        if not upload_id:
            raise TransferFailure(404, "UPLOAD_NOT_FOUND", "Unknown upload")
        _uid, path = _upload_path(scoped, upload_id)
        raw_profiles = b.get("profiles")
        wanted = _wanted(raw_profiles, P)
        request_key = b.get("request_key")
        if not isinstance(request_key, str) or not request_key.strip():
            request_key = None
        if request_key is not None and len(request_key) > 128:
            raise TransferFailure(400, "MALFORMED",
                                  "request_key must be 1 to 128 characters")
        action_id = _action_id(request_key)
        runs = _load_runs(P)
        if request_key and action_id in runs:
            record = runs.get(action_id) or {}
            if record.get("upload") != path.name:
                with contextlib.suppress(OSError):
                    path.unlink(missing_ok=True)
            return 200, {"ok": True, "name": _PROFILES_KIND,
                         "action_id": action_id, "replayed": True}
        if not path.is_file():
            raise TransferFailure(404, "UPLOAD_NOT_FOUND", "Unknown upload")
        size = b.get("size")
        if (isinstance(size, bool) or not isinstance(size, int)
                or path.stat().st_size != size):
            raise TransferFailure(
                409, "TRANSFER_SIZE_MISMATCH",
                f"The upload holds {path.stat().st_size} bytes, not {size}")
        record = {
            "kind": _PROFILES_KIND,
            "action_id": action_id,
            "upload": path.name,
            "running": True,
            "exit_code": None,
            "pid": None,
            "interrupted": False,
            "result": {},
            "lines": [],
            "created_at": time.time(),
        }
        runs[action_id] = record
        _save_runs(P, runs)
        _run_receive(scoped, P, action_id, path, wanted)
        _audit("profiles_receive", {"action_id": action_id,
                                    "profiles": len(wanted)})
        return 200, {"ok": True, "name": _PROFILES_KIND,
                     "action_id": action_id}
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_PROFILES_FAILED",
                     "detail": _redact(str(exc))[:300]}


def h_transfer_profiles_status(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                               p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(cfg, q.get("profile"),
                              "GET /api/ops/transfer/profiles/status")
        P = _profiles_module(scoped)
        action_id = str(q.get("action_id") or b.get("action_id") or "").strip()
        if not action_id:
            raise TransferFailure(400, "MALFORMED", "action_id required")
        runs = _load_runs(P)
        entry = runs.get(action_id)
        if not isinstance(entry, dict) or entry.get("kind") != _PROFILES_KIND:
            raise TransferFailure(
                404, "unknown_action",
                "This agent has no record of that transfer.")
        lines = [str(line) for line in entry.get("lines") or []]
        result = entry.get("result") if isinstance(entry.get("result"), dict) \
            else {}
        return 200, {
            "ok": True,
            "name": _PROFILES_KIND,
            "action_id": action_id,
            "running": bool(entry.get("running")),
            "exit_code": entry.get("exit_code"),
            "pid": entry.get("pid"),
            "interrupted": bool(entry.get("interrupted")),
            "result": result,
            "lines": lines[-40:],
            "line_count": len(lines),
        }
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_STATUS_FAILED",
                     "detail": _redact(str(exc))[:300]}


def _created_identity_matches(profile_dir: Path, action_id: str,
                              entry: Dict[str, Any]) -> bool:
    try:
        marker = (profile_dir / _TRANSFER_MARKER).read_text(
            encoding="utf-8-sig").strip()
        facts = profile_dir.stat()
    except OSError:
        return False
    token = str(entry.get("token") or "")
    if not token or marker != f"{action_id}:{token}":
        return False
    recorded = entry.get("identity")
    if recorded is None:
        return True
    return list(recorded) == [facts.st_dev, facts.st_ino]


def h_transfer_profiles_undo(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(
            cfg, q.get("profile") or b.get("profile"),
            "POST /api/ops/transfer/profiles/undo", destructive=True)
        _refuse_estop(scoped, "profile transfer undo")
        P = _profiles_module(scoped)
        action_id = str(b.get("action_id") or "").strip()
        if not action_id:
            raise TransferFailure(400, "MALFORMED", "action_id required")
        runs = _load_runs(P)
        entry = runs.get(action_id)
        if not isinstance(entry, dict) or entry.get("kind") != _PROFILES_KIND:
            raise TransferFailure(
                404, "unknown_action",
                "This agent has no record of that transfer.")
        result = dict(entry.get("result") or {})
        done = [str(name) for name in result.get("undone") or []]
        created = [item for item in result.get("created") or []
                   if isinstance(item, dict)
                   and str(item.get("name")) not in done]
        if not created:
            return 200, {"ok": True, "removed": done, "failed": [],
                         "lines": [], "replayed": True}
        guard = _guard_confirm(
            scoped, "transfer.profiles_undo",
            f"Undoing transfer {action_id} removes the agent(s) it created "
            "and requires confirmation: re-POST with {\"confirm\": true}",
            q, b,
            payload={"action_id": action_id,
                     "profile": str(q.get("profile") or b.get("profile") or "")})
        if guard is not None:
            return guard
        removed = list(done)
        failed: List[Dict[str, str]] = []
        lines: List[str] = []
        for item in created:
            name = str(item.get("name") or "")
            try:
                canon = P.normalize_profile_name(name)
                P.validate_profile_name(canon)
                profile_dir = P.get_profile_dir(canon)
            except Exception as exc:
                failed.append({"name": name, "error": str(exc)})
                lines.append(f"Could not remove {name}: {exc}")
                continue
            if not profile_dir.exists():
                removed.append(canon)
                lines.append(f"Removed {canon}")
                continue
            if not _created_identity_matches(profile_dir, action_id, item):
                failed.append({
                    "name": canon,
                    "error": ("This agent is no longer the one the transfer "
                              "added; it was kept.")})
                lines.append(f"Kept {canon}: not the agent this transfer added")
                continue
            try:
                P.delete_profile(canon, yes=True)
                removed.append(canon)
                lines.append(f"Removed {canon}")
            except Exception as exc:
                if not profile_dir.exists():
                    removed.append(canon)
                    lines.append(f"Removed {canon}")
                else:
                    failed.append({"name": canon, "error": str(exc)})
                    lines.append(f"Could not remove {canon}: {exc}")
        result["undone"] = removed
        entry["result"] = result
        runs[action_id] = entry
        _save_runs(P, runs)
        _audit("profiles_undo", {"action_id": action_id,
                                 "removed": len(removed),
                                 "failed": len(failed)})
        return 200, {"ok": not failed, "removed": removed,
                     "failed": failed, "lines": lines}
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_UNDO_FAILED",
                     "detail": _redact(str(exc))[:300]}


def _restore_result(out: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    state = str(out.get("state") or "")
    if state == "executed":
        rec = out.get("receipt") or {}
        result = rec.get("result") if isinstance(rec, dict) \
            and isinstance(rec.get("result"), dict) else {}
        _audit("restore", {"dry_run": bool(result.get("dry_run")),
                           "restored": bool(result.get("restored"))})
        return 200, {"ok": True, "name": "import", "state": "executed",
                     "dry_run": bool(result.get("dry_run", False)),
                     "result": result, **result}
    code = str(out.get("code") or "TRANSFER_RESTORE_FAILED")
    detail = _redact(str(out.get("speech") or out.get("detail") or code))[:300]
    status = 403 if code in ("ESTOP_LATCHED", "EMERGENCY_STOP") else 400
    if "passphrase" in detail.lower() and code == "BAD_ARGS":
        code = "PASSPHRASE_REQUIRED"
    return status, {"ok": False, "code": code, "detail": detail,
                    "sensitive_required": ["passphrase"]
                    if code == "PASSPHRASE_REQUIRED" else []}


def h_transfer_restore(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                       p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        scoped = _profile_cfg(
            cfg, q.get("profile") or b.get("profile"),
            "POST /api/ops/transfer/restore", destructive=True)
        _refuse_estop(scoped, "transfer restore")
        sensitive_in = b.get("sensitive") if isinstance(b.get("sensitive"), dict) \
            else {}
        passphrase = b.get("passphrase")
        if not passphrase:
            passphrase = sensitive_in.get("passphrase")
        sensitive: Dict[str, Any] = {}
        if passphrase is not None and str(passphrase) != "":
            sensitive["passphrase"] = str(passphrase)
        from . import dashboard_ops as OPS
        supplied_cid = str(b.get("confirmation_id")
                           or q.get("confirmation_id") or "").strip()
        if supplied_cid:
            out = OPS.confirm_op(scoped, supplied_cid,
                                 actor="dashboard:user", session="dashboard",
                                 sensitive=sensitive)
            return _restore_result(out)
        if b.get("upload_id"):
            _uid, target = _upload_path(scoped, b.get("upload_id"))
            if not target.is_file():
                raise TransferFailure(404, "UPLOAD_NOT_FOUND", "Unknown upload")
            size = b.get("size")
            if (isinstance(size, bool) or not isinstance(size, int)
                    or target.stat().st_size != size):
                raise TransferFailure(
                    409, "TRANSFER_SIZE_MISMATCH",
                    f"The upload holds {target.stat().st_size} bytes, "
                    f"not {size}")
        elif b.get("archive"):
            target = _resolve_archive(scoped, b.get("archive"))
            size = b.get("size")
            if size is not None:
                if (isinstance(size, bool) or not isinstance(size, int)
                        or target.stat().st_size != size):
                    raise TransferFailure(
                        409, "TRANSFER_SIZE_MISMATCH",
                        f"The archive holds {target.stat().st_size} bytes, "
                        f"not {size}")
        else:
            raise TransferFailure(400, "MALFORMED",
                                  "upload_id or archive required")
        info = _classify_archive(target)
        if info.get("kind") != "portable-state":
            raise TransferFailure(
                400, "TRANSFER_NOT_QUBIT_BACKUP",
                "Qubit restores passphrase-sealed portable-state backups "
                "(.vbp). Profile packs use POST /api/ops/transfer/profiles.",
                qubit_counterpart="CLI `qubit backup create` / `qubit import-state`")
        apply_flag = b.get("apply", True)
        if b.get("dry_run") is True:
            apply_flag = False
        args: Dict[str, Any] = {
            "bundle": str(target),
            "apply": "true" if _truthy(apply_flag) else "false",
        }
        if passphrase is not None and str(passphrase) != "":
            args["passphrase"] = str(passphrase)
        out = OPS.run_op(scoped, "backup_restore", args,
                         actor="dashboard:user", session="dashboard")
        if out.get("state") == "needs-confirm":
            if _truthy(b.get("confirm")) or _truthy(q.get("confirm")):
                confirm_cid = str(out.get("confirmation_id") or "")
                needed = list(out.get("sensitive_required") or [])
                confirm_sensitive: Dict[str, Any] = {}
                if ("passphrase" in needed or passphrase is not None) \
                        and passphrase is not None \
                        and str(passphrase) != "":
                    confirm_sensitive["passphrase"] = str(passphrase)
                out = OPS.confirm_op(scoped, confirm_cid,
                                     actor="dashboard:user",
                                     session="dashboard",
                                     sensitive=confirm_sensitive)
            else:
                extra: Dict[str, Any] = {
                    "state": "needs-confirm",
                    "sensitive_required": list(
                        out.get("sensitive_required") or ["passphrase"]),
                }
                return _staged(
                    _redact(out.get("speech")
                            or "Restoring a backup requires confirmation.")[:300],
                    str(out.get("confirmation_id") or ""), extra)
        return _restore_result(out)
    except TransferFailure as exc:
        return _error(exc)
    except Exception as exc:
        return 500, {"ok": False, "code": "TRANSFER_RESTORE_FAILED",
                     "detail": _redact(str(exc))[:300]}

__all__ = [
    "CHUNK_MAX", "TRANSFER_MAX_BYTES",
    "h_backup_chunk", "h_transfer_chunk", "h_transfer_pack",
    "h_transfer_pack_discard", "h_transfer_profiles",
    "h_transfer_profiles_receive", "h_transfer_profiles_status",
    "h_transfer_profiles_undo", "h_transfer_restore",
]
