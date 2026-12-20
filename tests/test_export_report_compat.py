"""Latest-Hermes report export routes (preflight + export) on the compat surface.

``GET /api/fs/export-report/preflight`` reports per-format availability without
building the documents environment; ``POST /api/fs/export-report`` writes the
approved Markdown snapshot into a fresh ``<stem>-export`` folder beside the
report through the bundled helper and returns its reopen check, refusing
remote/unapproved/sensitive paths and symlink destinations.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from voicebridge import qubit_compat as HC


APPROVED = """# Review

Handling time fell 32%.[1] See the [plan](https://example.org/plan).

| Metric | Value |
| --- | --- |
| Handling time | -32% [1] |

## Sources

[1] https://example.com/pilot — Pilot results
"""


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    monkeypatch.setenv("QUBIT_HOME", str(tmp_path / "qhome"))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _project(cfg, folder):
    from voicebridge import projects as PJ

    created = PJ.create(cfg, "Work", [str(folder)], requested_by="t",
                        confirmed=True, use=True)
    assert created.get("state") == "OK", created
    return created


@pytest.fixture
def env(tmp_path, monkeypatch):
    from voicebridge import compat_report_export as RE

    cfg = _cfg(tmp_path, monkeypatch)
    root = tmp_path / "project"
    root.mkdir()
    _project(cfg, root)
    report = root / "review.md"
    report.write_text(APPROVED.replace("32%", "30%"), encoding="utf-8")
    # The test host has no selected documents environment.
    monkeypatch.setattr(RE, "_documents_python", lambda: None)
    return cfg, root, report, RE


# ------------------------------------------------------------------ routes

def test_export_report_routes_registered_and_in_openapi():
    expected = {
        ("GET", "/api/fs/export-report/preflight"): "h_export_report_preflight",
        ("POST", "/api/fs/export-report"): "h_export_report",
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


# ------------------------------------------------------------- preflight

def test_preflight_reports_formats_without_building_documents_env(
        env, monkeypatch):
    cfg, _root, report, RE = env

    def boom(*args, **kwargs):
        raise AssertionError("preflight must not launch the helper when documents are absent")

    monkeypatch.setattr(RE.subprocess, "run", boom)
    code, out = HC.dispatch(
        cfg, "GET", "/api/fs/export-report/preflight",
        {"path": str(report)}, {})
    assert code == 200, (code, out)
    formats = out["formats"]
    assert formats["md"] == {"available": True}
    assert formats["docx"] == {"available": False, "reason": "documents_env_missing"}
    assert formats["pdf"] == {"available": False, "reason": "documents_env_missing"}


def test_preflight_missing_path_and_missing_profile_are_typed(env):
    cfg, _root, _report, _RE = env
    code, out = HC.dispatch(
        cfg, "GET", "/api/fs/export-report/preflight", {}, {})
    assert code == 400 and out["ok"] is False, (code, out)
    code, out = HC.dispatch(
        cfg, "GET", "/api/fs/export-report/preflight",
        {"path": "/tmp/x.md", "profile": "missing"}, {})
    assert code == 404 and out["ok"] is False, (code, out)


def test_preflight_runs_helper_when_documents_python_present(env, monkeypatch):
    cfg, _root, report, RE = env
    calls = []

    def fake_helper(python, args):
        calls.append((python, args))
        return {
            "ready": ["md"],
            "unavailable_codes": {"docx": "python_docx_missing",
                                  "pdf": "needs_word"},
        }

    monkeypatch.setattr(RE, "_documents_python", lambda: Path(sys.executable))
    monkeypatch.setattr(RE, "_run_helper", fake_helper)
    code, out = HC.dispatch(
        cfg, "GET", "/api/fs/export-report/preflight",
        {"path": str(report)}, {})
    assert code == 200, (code, out)
    assert out["formats"]["md"] == {"available": True}
    assert out["formats"]["docx"] == {
        "available": False, "reason": "python_docx_missing"}
    assert out["formats"]["pdf"] == {"available": False, "reason": "needs_word"}
    assert calls and calls[0][1][:2] == ["--preflight", "--formats"]


def test_preflight_remote_workspace_reports_reason(env, monkeypatch):
    cfg, _root, report, RE = env
    monkeypatch.setattr(RE, "_remote_fs_backend", lambda path, profile: object())
    code, out = HC.dispatch(
        cfg, "GET", "/api/fs/export-report/preflight",
        {"path": str(report)}, {})
    assert code == 200, (code, out)
    assert all(v == {"available": False, "reason": "remote_workspace"}
               for v in out["formats"].values())


# ---------------------------------------------------------------- export

def test_export_markdown_snapshot_and_reopen_check(env):
    cfg, root, report, _RE = env
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": APPROVED})
    assert code == 200 and out["ok"] is True, (code, out)
    out_dir = root / "review-export"
    assert out["out_dir"] == str(out_dir)
    assert (out_dir / "review.md").read_text(encoding="utf-8") == APPROVED
    assert out["outputs"]["md"]["verified"] is True
    assert out["outputs"]["md"]["path"] == str(out_dir / "review.md")
    assert out["formats"]["md"] == {"available": True}
    assert out["formats"]["docx"] == {
        "available": False, "reason": "documents_env_missing"}
    assert out["formats"]["pdf"] == {
        "available": False, "reason": "documents_env_missing"}
    record = json.loads((out_dir / "review.export.json").read_text("utf-8"))
    assert record["outputs"]["md"]["path"] == "review.md"
    assert str(root) not in json.dumps(record)
    assert not list(root.glob(".qubit-export-*"))


@pytest.mark.parametrize("dangling", [
    APPROVED.replace("fell 32%.[1]", "fell 32%.[2]"),
    "Finding [^1].\n\n[^1]: https://example.org/study — Pilot\n\nLimits:\n\n> Excludes rollout costs [37].",
])
def test_dangling_citation_refused_before_write(env, dangling):
    cfg, root, report, _RE = env
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": dangling})
    assert code == 422, (code, out)
    assert "citations without a Sources entry" in out["detail"]
    assert not list(root.glob("review-export*"))


def test_unknown_format_refused_with_400_before_write(env):
    cfg, root, report, _RE = env
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": APPROVED, "formats": ["odt"]})
    assert code == 400 and out["ok"] is False, (code, out)
    assert not list(root.glob("review-export*"))


def test_unavailable_only_formats_are_typed_failure_not_404_500(env):
    cfg, root, report, _RE = env
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": APPROVED, "formats": ["pdf"]})
    assert code == 422, (code, out)
    assert "documents" in out["detail"]
    assert not list(root.glob("review-export*"))


def test_export_refuses_unapproved_and_remote_paths(env, monkeypatch):
    cfg, _root, report, RE = env
    outside = report.parent.parent / "outside.md"
    outside.write_text("# x")
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(outside), "content": APPROVED})
    assert code == 403, (code, out)
    monkeypatch.setattr(RE, "_remote_fs_backend", lambda path, profile: object())
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": APPROVED})
    assert code == 409 and out["detail"] == "remote_workspace", (code, out)


def test_export_refuses_image_linked_to_secret(env):
    cfg, root, report, _RE = env
    secret = root / ".env"
    secret.write_text("SYNTHETIC_TOKEN=not-a-real-value\n", encoding="utf-8")
    (root / "chart.png").symlink_to(secret)
    content = APPROVED.replace("## Sources", "![chart](chart.png)\n\n## Sources")
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": content})
    assert code in (403, 422), (code, out)
    assert secret.read_text(encoding="utf-8") == "SYNTHETIC_TOKEN=not-a-real-value\n"
    assert not list(root.glob("review-export*"))


def test_every_helper_write_is_guarded_and_retry_uses_fresh_folder(env):
    cfg, root, report, _RE = env
    secret = root / ".env"
    secret.write_text("OPENAI_API_KEY=sk-test\n", encoding="utf-8")
    planted = root / "review-export"
    planted.mkdir()
    (planted / "review.export.json").symlink_to(secret)
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": APPROVED})
    assert code == 403, (code, out)
    assert secret.read_text(encoding="utf-8") == "OPENAI_API_KEY=sk-test\n"
    assert not (planted / "review.md").exists()

    # A prior plain export is never replaced: a retry lands in a fresh folder.
    imported = root / "retry.md"
    imported.write_text("# old")
    first = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(imported), "content": "# First", "formats": ["md"]})
    second = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(imported), "content": "# Second", "formats": ["md"]})
    assert first[0] == second[0] == 200
    assert first[1]["out_dir"] != second[1]["out_dir"]
    assert Path(first[1]["outputs"]["md"]["path"]).read_text() == "# First"
    assert Path(second[1]["outputs"]["md"]["path"]).read_text() == "# Second"


def test_content_too_large_is_413_before_write(env, monkeypatch):
    cfg, root, report, RE = env
    monkeypatch.setattr(RE, "_FS_TEXT_WRITE_MAX_BYTES", 16)
    code, out = HC.dispatch(
        cfg, "POST", "/api/fs/export-report", {},
        {"path": str(report), "content": "x" * 32})
    assert code == 413 and out["ok"] is False, (code, out)
    assert not list(root.glob("review-export*"))


def test_session_id_ownership_refusals_are_404(env):
    cfg, _root, report, _RE = env
    for sid in ("", "missing-session"):
        code, out = HC.dispatch(
            cfg, "GET", "/api/fs/export-report/preflight",
            {"path": str(report), "session_id": sid}, {})
        assert code == 404 and out["code"] == "SESSION_NOT_FOUND", (sid, code, out)
