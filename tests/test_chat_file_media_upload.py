"""Latest-Hermes chat upload parity: file staging and media uploads.

Covers:
* ``POST /api/chat/file-upload`` — multipart field ``file`` parsed by the
  listener's own ``parse_multipart_form``, staged as a unique 0600 file under
  the active profile's ``uploads`` folder (never a client path), size-capped,
  and returning the install-bound ``staged_upload`` descriptor.
* ``POST /api/chat/media-upload`` — JSON base64 data-URL audio/video clips
  validated for shape/base64/type/size, written under the profile's ``images``
  folder with a sanitized name.
* canonical route-table + OpenAPI registration.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from voicebridge import qubit_compat as HC
from voicebridge.webui import parse_multipart_form


def _home(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "qhome"
    home.mkdir()
    monkeypatch.setenv("QUBIT_HOME", str(home))
    return home


def _multipart(field: str = "file", filename: str = "note.txt",
               payload: bytes = b"hello upload",
               content_type: str = "text/plain") -> dict:
    boundary = "----qubit-boundary"
    raw = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; '
        f'filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    parsed = parse_multipart_form(
        raw, f"multipart/form-data; boundary={boundary}")
    assert parsed is not None
    return parsed


def _data_url(raw: bytes, mime: str = "audio/wav") -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


# ------------------------------------------------------------------ routes

def test_upload_routes_registered_and_in_openapi():
    expected = {
        ("POST", "/api/chat/file-upload"): "h_chat_file_upload",
        ("POST", "/api/chat/media-upload"): "h_chat_media_upload",
    }
    for (method, path), handler in expected.items():
        route, _ = HC.match(method, path)
        assert route is not None, (method, path)
        assert route["disposition"] == "implemented", route
        assert route["handler"] == handler, route
        assert handler in HC.HANDLERS, handler
    code, doc = HC.dispatch(None, "GET", "/openapi.json", {}, {})
    assert code == 200, (code, doc)
    for _method, path in expected:
        assert path in doc["paths"], path


# ------------------------------------------------------------- file upload

def test_file_upload_stages_real_multipart_file(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    blob = b"line one\n\x00binary\xff\n"
    body = _multipart(filename="../../notes.txt", payload=blob)
    code, out = HC.dispatch(None, "POST", "/api/chat/file-upload", {}, body)
    assert code == 200 and out["ok"] is True, (code, out)
    target = Path(out["path"])
    assert target.parent == (home / "uploads").resolve()
    assert target.name.startswith("web-") and target.name.endswith("-notes.txt")
    assert target.read_bytes() == blob
    assert out["size"] == len(blob)
    assert (target.stat().st_mode & 0o777) == 0o600
    assert "staged_upload" in out
    assert out["staged_upload"]["path"] == str(target)
    assert out["staged_upload"]["profile_home"] == str(home)


def test_file_upload_unique_names_never_overwrite(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    body = _multipart(filename="same.txt", payload=b"first")
    first = HC.dispatch(None, "POST", "/api/chat/file-upload", {}, body)
    body2 = _multipart(filename="same.txt", payload=b"second")
    second = HC.dispatch(None, "POST", "/api/chat/file-upload", {}, body2)
    assert first[0] == second[0] == 200
    assert first[1]["path"] != second[1]["path"]
    assert Path(first[1]["path"]).read_bytes() == b"first"
    assert Path(second[1]["path"]).read_bytes() == b"second"


def test_file_upload_requires_a_file_field(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    code, out = HC.dispatch(None, "POST", "/api/chat/file-upload", {}, {})
    assert code == 400 and out["ok"] is False, (code, out)
    body = _multipart(field="other", filename="note.txt", payload=b"x")
    code, out = HC.dispatch(None, "POST", "/api/chat/file-upload", {}, body)
    assert code == 400 and out["ok"] is False, (code, out)


def test_file_upload_oversized_is_refused_before_write(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    monkeypatch.setattr(HC, "CHAT_FILE_UPLOAD_MAX_BYTES", 4)
    body = _multipart(filename="big.bin", payload=b"12345")
    code, out = HC.dispatch(None, "POST", "/api/chat/file-upload", {}, body)
    assert code == 413 and out["ok"] is False, (code, out)
    assert "too large" in out["detail"].lower()
    assert not (home / "uploads").exists()


def test_file_upload_missing_named_profile_is_typed_404(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    body = _multipart(payload=b"x")
    code, out = HC.dispatch(
        None, "POST", "/api/chat/file-upload", {"profile": "missing"}, body)
    assert code == 404 and out["ok"] is False, (code, out)


# ------------------------------------------------------------ media upload

@pytest.mark.parametrize(("filename", "raw", "mime", "expected_name_ext",
                          "expected_mime"), [
    ("clip.wav", b"RIFF\x00\x00\x00\x00WAVEfmt ", "audio/wav", ".wav", "audio/wav"),
    ("voice.mp3", b"ID3\x04\x00\x00\x00\x00\x00\x00", "audio/mpeg", ".mp3", "audio/mpeg"),
    ("movie.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4", ".mp4", "video/mp4"),
])
def test_media_upload_stores_valid_clip(tmp_path, monkeypatch, filename,
                                        raw, mime, expected_name_ext,
                                        expected_mime):
    home = _home(tmp_path, monkeypatch)
    url = _data_url(raw, mime)
    code, out = HC.dispatch(None, "POST", "/api/chat/media-upload", {},
                            {"data_url": url, "filename": filename})
    assert code == 200 and out["ok"] is True, (code, out)
    target = Path(out["path"])
    assert target.parent == home / "images"
    assert target.read_bytes() == raw
    assert target.name.endswith(expected_name_ext)
    assert out["name"] == target.name
    assert out["bytes"] == len(raw)
    assert out["mime_type"] == expected_mime
    assert (target.stat().st_mode & 0o777) == 0o600


def test_media_upload_sanitizes_traversal_filename(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    raw = b"RIFF" + b"\x00" * 30
    code, out = HC.dispatch(
        None, "POST", "/api/chat/media-upload", {},
        {"data_url": _data_url(raw), "filename": "../../evil\x00name.wav"})
    assert code == 200 and out["ok"] is True, (code, out)
    target = Path(out["path"])
    assert target.parent == home / "images"
    assert "/" not in target.name and "\\" not in target.name
    assert "\x00" not in target.name and ".." not in target.name
    assert target.name.endswith(".wav")


@pytest.mark.parametrize(("body", "status"), [
    ({}, 400),
    ({"data_url": "not-a-data-url", "filename": "x.wav"}, 400),
    ({"data_url": "data:audio/wav,hello", "filename": "x.wav"}, 400),
    ({"data_url": "data:audio/wav;base64,!!!notbase64!!!", "filename": "x.wav"}, 400),
    ({"data_url": _data_url(b"hello", "text/plain"), "filename": "x.txt"}, 400),
    ({"data_url": _data_url(b"RIFF"), "filename": "no-extension"}, 400),
    ({"data_url": _data_url(b"RIFF"), "filename": "image.png"}, 400),
])
def test_media_upload_rejects_invalid_payloads(tmp_path, monkeypatch, body,
                                               status):
    home = _home(tmp_path, monkeypatch)
    code, out = HC.dispatch(None, "POST", "/api/chat/media-upload", {}, body)
    assert code == status and out["ok"] is False, (code, out)
    assert not (home / "images").exists()


def test_media_upload_oversized_is_refused_before_write(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    monkeypatch.setattr(HC, "CHAT_MEDIA_MAX_BYTES", 4)
    code, out = HC.dispatch(
        None, "POST", "/api/chat/media-upload", {},
        {"data_url": _data_url(b"12345"), "filename": "clip.wav"})
    assert code == 413 and out["ok"] is False, (code, out)
    assert "too large" in out["detail"].lower()
    assert not (home / "images").exists()


def test_media_upload_missing_named_profile_is_typed_404(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    code, out = HC.dispatch(
        None, "POST", "/api/chat/media-upload", {"profile": "missing"},
        {"data_url": _data_url(b"RIFF"), "filename": "clip.wav"})
    assert code == 404 and out["ok"] is False, (code, out)
