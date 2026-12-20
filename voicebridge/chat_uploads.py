"""Chat file and media upload staging for the Qubit compat surface.

``POST /api/chat/file-upload`` stages one browser-selected multipart ``file``
under ``<profile home>/uploads`` with the vendored staged-upload helper
(never a client-chosen server path, 0600, unique name, size-capped).

``POST /api/chat/media-upload`` persists a JSON base64 data-URL audio/video
clip beside pasted images under ``<profile home>/images`` with a sanitized
name and the same size/type validation as the reference dashboard route.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
import io
import os
from pathlib import Path
import re
import secrets
from typing import Any, Dict, Optional, Tuple

# Keep the default in step with qubit_constants.WEBAPP_ATTACHMENT_MAX_BYTES
# without importing the vendored runtime at voicebridge import time; the compat
# handler reads the live runtime constant per request when it is available.
WEBAPP_ATTACHMENT_MAX_BYTES = 16 * 1024 * 1024

CHAT_FILE_BODY_MAX_BYTES = WEBAPP_ATTACHMENT_MAX_BYTES + 64 * 1024
CHAT_IMAGE_MAX_BYTES = 25 * 1024 * 1024
CHAT_IMAGE_BODY_MAX_BYTES = 4 * -(-CHAT_IMAGE_MAX_BYTES // 3) + 64 * 1024
CHAT_MEDIA_MAX_BYTES = 64 * 1024 * 1024
CHAT_MEDIA_BODY_MAX_BYTES = 4 * -(-CHAT_MEDIA_MAX_BYTES // 3) + 64 * 1024

AUDIO_EXTENSIONS = frozenset({
    ".wav", ".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac",
    ".weba", ".aiff", ".aif", ".amr",
})
VIDEO_EXTENSIONS = frozenset({
    ".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mpeg", ".mpg", ".3gp",
    ".wmv", ".flv", ".webm",
})
CHAT_MEDIA_MIMES = {
    ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
    ".aac": "audio/aac", ".ogg": "audio/ogg", ".oga": "audio/ogg",
    ".opus": "audio/ogg", ".flac": "audio/flac", ".weba": "audio/webm",
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
    ".webm": "video/webm", ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo", ".mpeg": "video/mpeg",
    ".mpg": "video/mpeg",
}

_CONTROL_RE = re.compile(r"[\x00-\x1f]+")
_UNSAFE_STEM_RE = re.compile(r"[^A-Za-z0-9_.-]+")


class ChatUploadError(Exception):
    """Typed refusal for an upload route."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def _qubit_home_for_profile(profile: str) -> Path:
    """Resolve the active/named profile home through the vendored upload helper."""
    try:
        from qubit_cli import staged_uploads as SU

        return Path(SU.resolve_upload_home(profile or None))
    except Exception as exc:
        status = int(getattr(exc, "status_code", 0) or 0)
        detail = str(getattr(exc, "detail", "") or exc)
        if status in (400, 404):
            code = "PROFILE_NOT_FOUND" if status == 404 else "PROFILE_INVALID"
            raise ChatUploadError(status, code, detail) from exc
        raise ChatUploadError(500, "UPLOAD_HOME_UNAVAILABLE", detail) from exc


def _sanitize_filename(filename: Any) -> str:
    candidate = Path(str(filename or "").strip()).name
    candidate = _CONTROL_RE.sub("_", candidate)
    return candidate.strip().strip(".") or "pasted-image"


def _extract_file_part(body: Any) -> Tuple[bytes, str]:
    if not isinstance(body, dict):
        raise ChatUploadError(400, "MALFORMED", "multipart upload body required")
    files = body.get("_files")
    if isinstance(files, dict) and files:
        meta = files.get("file")
        if not isinstance(meta, dict):
            raise ChatUploadError(
                400, "MALFORMED",
                "multipart upload must include a 'file' field",
            )
        blob = body.get("file")
        if not isinstance(blob, (bytes, bytearray)):
            raise ChatUploadError(400, "MALFORMED", "file bytes required")
        filename = meta.get("filename") or body.get("filename") or "attachment"
        return bytes(blob), str(filename)
    blob = body.get("file")
    filename = body.get("filename")
    if not isinstance(blob, (bytes, bytearray)):
        blob = body.get("content_binary")
    if not isinstance(blob, (bytes, bytearray)):
        raise ChatUploadError(400, "MALFORMED", "file field required")
    if not filename:
        upload = body.get("_upload")
        if isinstance(upload, dict) and upload.get("field") == "file":
            filename = upload.get("filename")
    return bytes(blob), str(filename or "attachment")


def stage_chat_file(body: Any, profile: str, *, max_bytes: int) -> Dict[str, Any]:
    """Stage one multipart file upload under the profile's ``uploads`` folder."""
    blob, filename = _extract_file_part(body)
    if len(blob) > max_bytes:
        cap_mib = max(1, max_bytes // (1024 * 1024))
        raise ChatUploadError(
            413, "FILE_TOO_LARGE",
            f"File is too large; cap is {cap_mib} MiB",
        )
    home = _qubit_home_for_profile(profile)
    try:
        from qubit_cli import staged_uploads as SU

        target = SU.publish_staged_upload(io.BytesIO(blob), home, filename)
        result: Dict[str, Any] = {
            "ok": True, "path": str(target), "size": len(blob),
        }
        descriptor = SU.staged_upload_descriptor(target, home)
        if descriptor:
            result["staged_upload"] = descriptor
        return result
    except Exception as exc:
        status = int(getattr(exc, "status_code", 0) or 0)
        detail = str(getattr(exc, "detail", "") or exc)
        if status in (400, 403, 404):
            code = {
                400: "UPLOADS_BAD_REQUEST",
                403: "UPLOADS_FORBIDDEN",
                404: "PROFILE_NOT_FOUND",
            }[status]
            raise ChatUploadError(status, code, detail) from exc
        raise ChatUploadError(500, "UPLOAD_FAILED", detail) from exc


def _decode_data_url(data_url: Any, *, max_bytes: int, too_large_detail: str) -> bytes:
    text = str(data_url or "").strip()
    if not text.startswith("data:") or "," not in text:
        raise ChatUploadError(
            400, "BAD_MEDIA", "Upload payload must be a data URL",
        )
    header, encoded = text.split(",", 1)
    if ";base64" not in header:
        raise ChatUploadError(
            400, "BAD_MEDIA", "Upload payload must be base64 encoded",
        )
    if len(encoded) > 4 * ((max_bytes + 2) // 3) + 64:
        raise ChatUploadError(413, "MEDIA_TOO_LARGE", too_large_detail)
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ChatUploadError(
            400, "BAD_MEDIA", "Upload payload is not valid base64",
        ) from None
    if len(data) > max_bytes:
        raise ChatUploadError(413, "MEDIA_TOO_LARGE", too_large_detail)
    return data


def _media_kind(ext: str) -> str:
    return "audio" if ext in AUDIO_EXTENSIONS else "video"


def _media_mime_type(ext: str, kind: str) -> str:
    mapped = CHAT_MEDIA_MIMES.get(ext, f"/{ext.lstrip('.')}")
    subtype = mapped.split("/", 1)[1] if "/" in mapped else ext.lstrip(".")
    return f"{kind}/{subtype}"


def store_chat_media(body: Any, profile: str, *, max_bytes: int) -> Dict[str, Any]:
    """Persist one base64 audio/video clip under the profile's ``images`` dir."""
    if not isinstance(body, dict):
        raise ChatUploadError(400, "MALFORMED", "JSON upload body required")
    data_url = body.get("data_url")
    if not isinstance(data_url, str) or not data_url.strip():
        raise ChatUploadError(400, "MALFORMED", "data_url required")
    cap_mb = max(1, max_bytes // (1024 * 1024))
    data = _decode_data_url(
        data_url, max_bytes=max_bytes,
        too_large_detail=f"Clip is too large; cap is {cap_mb} MB",
    )
    name = _sanitize_filename(body.get("filename"))
    ext = Path(name).suffix.lower()
    if ext not in AUDIO_EXTENSIONS | VIDEO_EXTENSIONS:
        raise ChatUploadError(
            400, "BAD_MEDIA", "Unsupported audio or video type",
        )
    home = _qubit_home_for_profile(profile)
    try:
        from qubit_cli import staged_uploads as SU

        media_dir = SU.ensure_profile_subdir(
            home, "images",
            denied="Image directory is not writable",
            failed="Could not create image directory",
            mode=0o700,
        )
        if media_dir.is_symlink():
            raise ChatUploadError(
                403, "UPLOADS_FORBIDDEN", "Image directory is not writable",
            )
        try:
            from qubit_constants import apply_secure_dir_policy

            apply_secure_dir_policy(media_dir, home=home)
        except Exception:
            pass
        stem = _UNSAFE_STEM_RE.sub("_", Path(name).stem).strip("._-") or "clip"
        stem = stem[:120]
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = media_dir / f"dashboard_{ts}_{secrets.token_hex(4)}_{stem}{ext}"
        try:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            from qubit_constants import assert_named_profile_home_live

            assert_named_profile_home_live(home)
        except FileNotFoundError as exc:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise ChatUploadError(
                404, "PROFILE_NOT_FOUND", "Profile was deleted during upload",
            ) from exc
        except ChatUploadError:
            raise
        except OSError as exc:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise ChatUploadError(
                500, "UPLOAD_FAILED", f"Could not write clip: {exc}",
            ) from exc
    except ChatUploadError:
        raise
    except Exception as exc:
        status = int(getattr(exc, "status_code", 0) or 0)
        detail = str(getattr(exc, "detail", "") or exc)
        if status in (400, 403, 404):
            code = {
                400: "UPLOADS_BAD_REQUEST",
                403: "UPLOADS_FORBIDDEN",
                404: "PROFILE_NOT_FOUND",
            }[status]
            raise ChatUploadError(status, code, detail) from exc
        raise ChatUploadError(500, "UPLOAD_FAILED", detail) from exc
    kind = _media_kind(ext)
    return {
        "ok": True,
        "path": str(target),
        "name": target.name,
        "bytes": len(data),
        "mime_type": _media_mime_type(ext, kind),
    }
