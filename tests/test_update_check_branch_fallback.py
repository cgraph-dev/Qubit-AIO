"""Update check falls back to the remote default branch when `update.branch` is unset.

A Qubit-AIO checkout's default branch is `main`, while the canonical Qubit
repository default is `production`. With no explicit `update.branch`, check()
must not report DEGRADED forever on `origin/production` when the remote HEAD
advertises `main`; an explicit branch still wins and keeps its typo visible.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

LOCAL_SHA = "a" * 40
REMOTE_SHA = "b" * 40
LEGACY_ORIGIN = "https://github.com/cgraph-dev/Qubit-AIO.git"


class _Cfg:
    def __init__(self, data=None):
        self._d = data or {}

    def get(self, *path, default=None):
        node = self._d
        for key in path:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node


class _FakeGit:
    def __init__(self, *, default_branch="main"):
        self.default_branch = default_branch
        self.calls = []

    def __call__(self, argv, timeout):
        argv = list(argv)
        self.calls.append(argv)
        args = argv[3:] if len(argv) > 3 else []
        if args[:2] == ["remote", "get-url"]:
            return 0, LEGACY_ORIGIN + "\n", ""
        if args[:1] == ["rev-parse"]:
            return 0, LOCAL_SHA + "\n", ""
        if args[:2] == ["status", "--porcelain"]:
            return 0, "", ""
        if args[:2] == ["ls-remote", "--symref"]:
            return 0, f"ref: refs/heads/{self.default_branch}\tHEAD\n", ""
        if args[:1] == ["ls-remote"]:
            ref = args[-1]
            if ref == f"refs/heads/{self.default_branch}" or ref == self.default_branch:
                return 0, f"{REMOTE_SHA}\trefs/heads/{self.default_branch}\n", ""
            return 0, "", ""
        return 1, "", f"unexpected {args}"


def test_check_uses_remote_default_branch_when_branch_unset(tmp_path):
    from voicebridge import update_manager as UM

    repo = tmp_path / "install"
    (repo / ".git").mkdir(parents=True)
    fake = _FakeGit()
    out = UM.check(_Cfg({"update": {"repo_root": str(repo)}}), git=fake)

    assert out["state"] == "OK", out
    assert out["remote"] == "origin"
    assert out["branch"] == "main"
    assert out["ref"] == "main" and out["ref_kind"] == "branch"
    assert out["remote_revision"] == REMOTE_SHA
    assert any(c[3:6] == ["ls-remote", "--symref", "origin"] for c in fake.calls)


def test_check_explicit_missing_branch_stays_degraded_without_fallback(tmp_path):
    from voicebridge import update_manager as UM

    repo = tmp_path / "install"
    (repo / ".git").mkdir(parents=True)
    fake = _FakeGit()
    out = UM.check(
        _Cfg({"update": {"repo_root": str(repo), "branch": "no-such-branch"}}),
        git=fake,
    )

    assert out["state"] == "DEGRADED"
    assert out["remote_branch_found"] is False
    assert "no-such-branch" in (out["message"] or "")
    assert not any(c[3:5] == ["ls-remote", "--symref"] for c in fake.calls)
