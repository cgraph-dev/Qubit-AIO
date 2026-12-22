"""Focused checks for the 18-gate core (Gates 1-4) harness improvements.

Covers the read-only frozen-contract/reference CLI coverage instrument,
pinned-source selector fixes and the restored 1:1 ``webapp`` CLI port.
Nothing here starts a service, mutates host state or writes to the tree.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def _load(name: str, rel: str):
    path = REPO / rel
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    })
    return env


def _git_repo(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    (path / "seed.txt").write_text(path.name, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=path, check=True, env=_git_env())
    subprocess.run(["git", "add", "seed.txt"], cwd=path, check=True, env=_git_env())
    subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=path, check=True,
                   env=_git_env())
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=path, check=True,
        capture_output=True, text=True).stdout.strip()


# ------------------------------------------------------------------ selectors
def test_source_inventory_env_override_and_durable_cache_candidate(tmp_path,
                                                                   monkeypatch):
    si = _load("gatecore_source_inventory", "scripts/source_inventory.py")
    pinned = tmp_path / "pinned-hermes"
    sha = _git_repo(pinned)
    monkeypatch.setenv("QUBIT_PINNED_HERMES", str(pinned))
    env_paths = si._env_candidate_paths(*si.ENV_HERMES_CANDIDATE_VARS)
    assert env_paths == (pinned,)
    resolved = si._resolve_pin(
        None, sha, env_paths + tuple(si._HERMES_CANDIDATES),
        str(tmp_path / "fallback"))
    assert resolved == pinned
    cache = Path.home() / ".cache" / "qubit-pins" / "hermes-agent"
    assert cache in tuple(si._HERMES_CANDIDATES)


def test_vendor_and_byte_candidates_include_durable_cache():
    hvm = _load("gatecore_hvm", "scripts/hermes_vendor_manifest.py")
    hbm = _load("gatecore_hbm", "scripts/hermes_byte_manifest.py")
    expected = Path.home() / ".cache" / "qubit-pins" / "hermes-agent"
    assert expected in tuple(hvm.UPSTREAM_CANDIDATES)
    assert expected in tuple(hbm.DEFAULT_UPSTREAM_CANDIDATES)


def test_parity_inventory_ref_home_supports_reference_home_spelling(monkeypatch):
    from scripts import parity_inventory as pi

    monkeypatch.setenv("QUBIT_PARITY_REF_HOME", "/tmp/ref-parent")
    assert pi._resolve_ref_home() == Path("/tmp/ref-parent")
    monkeypatch.delenv("QUBIT_PARITY_REF_HOME")
    monkeypatch.setenv("QUBIT_REFERENCE_HOME", "/tmp/ref-parent/hermes-agent")
    assert pi._resolve_ref_home() == Path("/tmp/ref-parent")
    monkeypatch.delenv("QUBIT_REFERENCE_HOME")
    assert pi._resolve_ref_home() == Path.home() / ".hermes"


def test_parity_inventory_qubit_subprocesses_use_this_worktree(monkeypatch):
    from scripts import parity_inventory as pi

    monkeypatch.setattr(pi, "QUBIT_BIN", "/fake/qubit")
    env = pi._run_env_for(["/fake/qubit", "--help"])
    assert env is not None
    parts = env["PYTHONPATH"].split(os.pathsep)
    assert str(pi.REPO_ROOT) in parts[:2]
    assert str(pi.REPO_ROOT / "qubit_runtime") in parts[:2]
    assert pi._run_env_for(["/fake/hermes", "--help"]) is None


# --------------------------------------------------------------------- CLI bug
def test_differential_runner_help_exits_zero_and_usage_two():
    script = str(REPO / "scripts" / "differential_parity.py")
    help_proc = subprocess.run(
        [sys.executable, script, "--help"], cwd=str(REPO),
        capture_output=True, text=True, timeout=60)
    assert help_proc.returncode == 0, help_proc.stderr
    bad = subprocess.run(
        [sys.executable, script, "definitely-not-a-subcommand"],
        cwd=str(REPO), capture_output=True, text=True, timeout=60)
    assert bad.returncode == 2
    ver = subprocess.run(
        [sys.executable, script, "--version"], cwd=str(REPO),
        capture_output=True, text=True, timeout=60)
    assert ver.returncode == 0 and "schema 1" in ver.stdout


def test_webapp_parser_is_registered_in_the_fork_cli():
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([
        str(REPO / "qubit_runtime"), str(REPO),
        env.get("PYTHONPATH", ""),
    ])
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(REPO / 'qubit_runtime')!r})\n"
        "from qubit_cli.main import _build_cli_parser\n"
        "_, sub = _build_cli_parser()\n"
        "assert 'webapp' in sub.choices, 'webapp not registered'\n"
        "print('OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=str(REPO), env=env,
        capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-1000:]
    assert "OK" in proc.stdout


# -------------------------------------------------- CLI contract coverage tool
def test_cli_contract_coverage_recovers_frozen_interface_readonly():
    cc = _load("gatecore_cli_coverage", "scripts/cli_contract_coverage.py")
    recovered = cc.recover_frozen_text(cc.ROOT, cc.FROZEN_INTERFACE_REL)
    assert recovered is not None
    text, source, digest = recovered
    if not (REPO / cc.FROZEN_INTERFACE_REL).exists():
        assert source.startswith("git c67424f29^:")
    assert len(digest) == 64
    specs = cc.parse_contract_cli(text)
    subs = {s["subcommand"] for s in specs if s["subcommand"]}
    assert {"inventory", "run", "verify", "selftest"} <= subs
    assert any(s["subcommand"] is None and "--version" in s["options"]
               for s in specs)
    run_spec = next(s for s in specs if s["subcommand"] == "run")
    assert {"--inventory", "--fixtures-dir", "--out", "--family", "--row"} <= set(
        run_spec["options"])


def test_cli_contract_coverage_runner_surface_is_introspectable():
    cc = _load("gatecore_cli_coverage2", "scripts/cli_contract_coverage.py")
    surface = cc.runner_cli_surface(cc.ROOT)
    assert surface["ok"] is True
    assert {"inventory", "run", "verify", "selftest"} <= set(
        surface["subcommands"])
    assert "--version" in surface["top_options"]
    assert surface["version_ok"] is True


_RUNNER_STUB = '''#!/usr/bin/env python3
import argparse


def build_parser():
    p = argparse.ArgumentParser(prog="differential_parity")
    p.add_argument("--version", action="version",
                   version="scripts/differential_parity.py 1 (schema 1)")
    sub = p.add_subparsers(dest="command")
    inv = sub.add_parser("inventory")
    inv.add_argument("--out")
    inv.add_argument("--source")
    run = sub.add_parser("run")
    for opt in ("--inventory", "--fixtures-dir", "--out", "--family", "--row"):
        run.add_argument(opt)
    ver = sub.add_parser("verify")
    ver.add_argument("--report")
    sub.add_parser("selftest")
    sub.add_parser("self-check")
    return p


if __name__ == "__main__":
    build_parser().parse_args()
'''


def _synthetic_root(tmp_path: Path, *, classification: str = "PORTED",
                    with_inventory: bool = True) -> Path:
    root = tmp_path / "root"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "differential_parity.py").write_text(
        _RUNNER_STUB, encoding="utf-8")
    (root / "scripts" / "frozen_target_progress.py").write_text(
        'FROZEN_REV = "088f657ecf77674c7b8e2ededf4e3576d82e042c"\n',
        encoding="utf-8")
    (root / "docs" / "differential").mkdir(parents=True)
    (root / "docs" / "differential" / "INTERFACE.md").write_text(
        "# FROZEN interface\n## CLI\n"
        "python scripts/differential_parity.py inventory --out <json>\n"
        "python scripts/differential_parity.py run --inventory <json> "
        "--fixtures-dir tests/fixtures/differential --out <json> "
        "[--family NAME] [--row ID]\n"
        "python scripts/differential_parity.py verify --report <json>\n"
        "python scripts/differential_parity.py selftest\n"
        "python scripts/differential_parity.py --version\n",
        encoding="utf-8")
    (root / "docs" / "differential" / "README.md").write_text(
        "`self-check` (equivalently `--self-check`) validates defaults.\n",
        encoding="utf-8")
    if with_inventory:
        gen = root / "docs" / "generated"
        gen.mkdir(parents=True)
        rows = [
            {"surface": "cli", "side": "reference", "id": "hermes acp",
             "classification": classification,
             "qubit_counterpart": "qubit agent acp"},
            {"surface": "cli", "side": "reference", "id": "hermes logout",
             "classification": "GATED",
             "qubit_counterpart": "qubit logout -> typed refusal QUBIT_NATIVE_LOGOUT"},
        ]
        (gen / "parity_inventory.json").write_text(
            __import__("json").dumps({
                "generated_from": {
                    "reference": "hermes-agent 0.0.0 @ "
                                 "088f657ecf77674c7b8e2ededf4e3576d82e042c @ x"},
                "rows": rows,
            }), encoding="utf-8")
    return root


def test_cli_contract_coverage_synthetic_pass_and_failures(tmp_path):
    cc = _load("gatecore_cli_coverage3", "scripts/cli_contract_coverage.py")
    ok_root = _synthetic_root(tmp_path / "ok")
    code, report = cc.evaluate(ok_root)
    assert code == 0, report
    assert report["verdict"] == "PASS"
    assert report["reference_inventory"]["counts"] == {
        "total": 2, "ported": 1, "gated": 1, "missing": 0}
    assert report["runner"]["extra_documented"][0]["command"] == "self-check"

    miss_root = _synthetic_root(tmp_path / "miss", classification="MISSING")
    code, report = cc.evaluate(miss_root)
    assert code == 1
    assert any(b["code"] == "REFERENCE_CLI_MISSING_COMMANDS"
               for b in report["blockers"])

    absent_root = _synthetic_root(tmp_path / "absent", with_inventory=False)
    code, report = cc.evaluate(absent_root)
    assert code == 3
    assert any(b["code"] == "REFERENCE_PARITY_INVENTORY_ABSENT"
               for b in report["blockers"])
