"""Vendored Qubit runtime — provenance and behavior proofs.

The product executes from the vendored runtime built on the pinned upstream source in this
tree (docs/archive/2026-09-21/QUBIT_OWNER_AMENDMENT_2026-09-11_HERMES_RUNTIME.md). These tests
prove the vendored runtime is present, byte-identical to the pin (per the per-file
manifest), importable, and that the real upstream CLI runs in-process from the
Qubit launcher — not from an external installation.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FORK = REPO / "qubit_runtime"
# Canonical generated provenance record (Owner Decision #24): the live v0.21.5
# vendored manifest under docs/generated/. The frozen 0.21.1 archive copy is
# historical lineage only and is never parsed here.
MANIFEST = REPO / "docs/generated" / "QUBIT_HERMES_VENDOR_MANIFEST.json"
PIN = "2237be355906fbe6065ce1815711eee52b2d646e"
W9_PIN = "69948c005791d4d0e51670ca015238c2c7663749"


def _manifest(path: Path = MANIFEST):
    return json.loads(path.read_text(encoding="utf-8"))


def test_fork_present_with_license_and_entrypoint():
    assert FORK.is_dir(), "vendored Hermes fork missing (qubit_runtime/)"
    assert (FORK / "LICENSE").is_file(), "upstream MIT LICENSE not retained"
    assert (FORK / "qubit_cli" / "main.py").is_file()
    assert (FORK / "pyproject.toml").is_file()


def test_manifest_pins_exact_revision_and_is_clean():
    # The canonical generated manifest records the W9 v0.21.5 pin. W9 is a
    # slice-by-slice vendor sync, so the fork intentionally carries a recorded
    # unported set (``missing_from_local``) until the remaining slices land.
    # The invariant is that every divergence is *recorded* (no UNEXPLAINED) and
    # that missing/extra/patched reconcile with the source inventory -- not that
    # the tree is fully synced.
    m = _manifest(MANIFEST)
    assert m["upstream_revision"] == W9_PIN
    assert m["upstream_repo"].endswith("/hermes-agent")
    assert m["local_root"] == "qubit_runtime"
    assert m["file_count"] > 1000
    # Pristine baseline identity + deterministic Qubit patch manifest (owner
    # amendment 2026-09-18). The shipped Qubit runtime is a source-level rebrand
    # of upstream, so ``patched`` is NOT empty by design; it must instead be an
    # explicit, owned, explained set, and there must be no silent divergence.
    assert m.get("classification_counts", {}).get("UNEXPLAINED", 0) == 0, (
        "fork diverges from the pinned upstream without a recorded patch")
    patch_manifest = m.get("patch_manifest") or {}
    assert set(m["patched"]) == set(patch_manifest), (
        "every patched file must carry a recorded patch + reason + test")
    for rel, entry in patch_manifest.items():
        assert entry.get("patch"), rel
        assert entry.get("reason"), rel
        assert entry.get("affected_regression_test"), rel

    # The recorded unported/added/changed sets must agree with the canonical
    # source inventory that is generated from the same tree. The inventory's
    # raw byte diff counts reference-only upstream test trees as ``missing``;
    # the canonical manifest records those as ``intentionally_omitted`` (owner
    # policy), and English-only owner deletions as ``owner_purged``, so the two
    # agree once every recorded omission set is accounted for.
    inv = json.loads(
        (REPO / "docs/generated" / "QUBIT_SOURCE_INVENTORY.json").read_text(
            encoding="utf-8"))
    bd = inv["hermes_byte_diff"]
    counts = bd["counts"]
    recorded_missing = (
        set(m["missing_from_local"]) | set(m["intentionally_omitted"])
        | set(m.get("owner_purged") or []))
    assert counts["missing"] == len(recorded_missing), (
        counts["missing"], len(recorded_missing))
    assert counts["extra"] == len(m["extra_local"])
    # The inventory compares the pinned checkout with EOL normalization, so a
    # CRLF-checkout-only difference is counted identical exactly as the
    # blob-based manifest classifies it. The two artifacts must agree exactly.
    inv_changed = {e["path"] for e in bd["changed"]}
    recorded = set(m["patched"])
    assert inv_changed == recorded, sorted(inv_changed ^ recorded)[:10]
    assert counts["changed"] == len(inv_changed)
    recon = bd.get("manifest_reconciliation") or {}
    assert recon.get("changed_equals_patched") is True
    assert recon.get("extra_equals_extra_local") is True


def test_manifest_covers_every_file_on_disk():
    m = _manifest(MANIFEST)
    expected = set(m["files"])
    # The manifest records the shipped source snapshot: git-tracked files.
    # Untracked build/run artifacts (web_dist bundles, egg-info, lock/result
    # files) are absent from a fresh clone, so they are not part of the
    # contract and would otherwise make this test depend on the operator's
    # working tree. This mirrors the generator's tracked-only snapshot.
    tracked = set()
    proc = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "--", "qubit_runtime"],
        capture_output=True, text=True,
    )
    if proc.returncode == 0:
        for line in proc.stdout.splitlines():
            if line.startswith("qubit_runtime/"):
                tracked.add(line[len("qubit_runtime/"):])
    actual = set()
    for p in FORK.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(FORK).as_posix()
        # Tool/cache dirs are never part of the vendored source snapshot; this
        # mirrors the manifest generator's _SKIP_DIR_PARTS / _SKIP_FILE_NAMES.
        # ``MagicMock`` is a test-only artifact: a test that patches a home
        # resolver with ``MagicMock`` makes ``Path(MagicMock())`` a relative
        # ``MagicMock/mock/<id>`` tree under the working directory. The
        # generator already excludes it, so the on-disk check must too.
        if ({"__pycache__", ".git", ".pytest_cache", ".pytest-cache",
             "MagicMock"} & set(Path(rel).parts)
                or Path(rel).name in {"test_durations.json", ".coverage",
                                      "coverage.xml"}
                or rel.endswith((".pyc", ".pyo"))):
            continue
        if tracked and rel not in tracked:
            continue
        actual.add(rel)
    assert actual <= expected, f"unmanifested files: {sorted(actual - expected)[:5]}"
    assert expected == actual, "manifest and on-disk fork disagree"


def test_runtime_is_importable_from_the_qubit_tree():
    """Prove the runtime imports from the fork (in a subprocess so the fork's
    top-level ``tests/``/``tools/`` trees cannot shadow this test session)."""
    code = (
        "import sys, pathlib\n"
        f"fork = pathlib.Path(r'{FORK}')\n"
        "sys.path.insert(0, str(fork))\n"
        "import qubit_cli.main as m\n"
        "p = pathlib.Path(m.__file__).resolve()\n"
        "assert p.is_relative_to(fork), p\n"
        "assert 'site-packages' not in str(p), p\n"
        "print('OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(REPO),
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-800:]
    assert "OK" in proc.stdout


def test_runtime_status_reports_fork_and_pin():
    from voicebridge import qubit_runtime as hr

    st = hr.status()
    assert st["runtime"] == "qubit-runtime-fork"
    assert st["present"] is True
    assert st["importable"] is True
    assert st["upstream_revision"] == W9_PIN
    # Qubit ships a source-level rebrand of upstream: patches are recorded and
    # owned in the patch manifest, not silent divergence (owner amendment
    # 2026-09-18). The runtime status must match the recorded patch set.
    m = _manifest(MANIFEST)
    assert st["patched"] == len(m["patched"]) == len(m["patch_manifest"])
    assert st["file_count"] > 1000


def test_qubit_launcher_runs_vendored_qubit_cli():
    env = dict(os.environ)
    home = tempfile.mkdtemp(prefix="hermes-home-")
    env["HOME"] = home
    env["XDG_CONFIG_HOME"] = os.path.join(home, ".config")
    env.pop("QUBIT_HOME", None)
    proc = subprocess.run(
        [sys.executable, "-m", "voicebridge", "agent", "--version"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-800:]
    out = proc.stdout + proc.stderr
    assert "OpenAI SDK" in out, out[-800:]


def test_qubit_parser_exposes_agent_dispatch():
    from voicebridge.cli import build_parser

    parser = build_parser()
    ns = parser.parse_args(["agent", "status"])
    assert ns.command == "agent"
    assert ns.agent_args == ["status"]
