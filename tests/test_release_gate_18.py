"""Tests for the recovered 18-gate release harness (scripts/release_gate_18.py)."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "release_gate_18.py"


def _load():
    name = "release_gate_18_under_test"
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rg():
    return _load()


def _gate_row(gate_id: int, status: str, blockers: list[dict] | None = None):
    return {"id": gate_id, "status": status, "blockers": blockers or []}


def test_catalog_has_18_ordered_gates_with_required_mapping(rg):
    gates = rg.catalog()
    assert [g.id for g in gates] == list(range(1, 19))
    assert len({g.slug for g in gates}) == 18
    expected_phrases = {
        1: "pinned and latest upstream",
        2: "provenance",
        3: "capability inventory",
        4: "cli coverage",
        5: "dashboard",
        6: "voice coverage",
        7: "/chat",
        8: "/qubit-chat",
        9: "model switching",
        10: "stt/tts/realtime",
        11: "migration",
        12: "packaging",
        13: "security",
        14: "branding",
        15: "deterministic",
        16: "full tests",
        17: "playwright",
        18: "independent",
    }
    for gate in gates:
        assert gate.automation in rg.AUTOMATION_CLASSES
        assert gate.owner
        assert gate.proves
        assert gate.pass_criteria
        assert gate.commands
        assert gate.artifacts
        assert gate.checks
        assert any(c.required for c in gate.checks)
        assert expected_phrases[gate.id] in gate.title.lower()


def test_automation_split_identifies_code_live_and_owner_gates(rg):
    by_id = {g.id: g for g in rg.catalog()}
    for gate_id in (11, 13, 14):
        assert by_id[gate_id].automation == "code_automatable"
    for gate_id in (5, 6, 7, 8, 9, 10, 17):
        assert by_id[gate_id].automation == "operator_live"
    assert by_id[18].automation == "owner_process"
    for gate_id in (1, 2, 3, 4, 15):
        assert by_id[gate_id].automation == "code_automatable_with_operator_input"


def test_check_commands_are_safe_and_do_not_contain_live_or_release_verbs(rg):
    forbidden = (
        "systemctl", "allow-live-mutations", "--live", "git push", "git tag",
        "npm publish", "twine upload", "gh release", "restart",
    )
    for gate in rg.catalog():
        for check in gate.checks:
            argv = " ".join(check.command or check.generator).lower()
            for token in forbidden:
                assert token not in argv, (
                    f"gate {gate.id} check {check.id} contains forbidden token {token!r}: {argv}")


def test_plan_is_deterministic_and_executes_nothing(rg):
    res1 = subprocess.run(
        [sys.executable, str(SCRIPT), "--plan", "--json"],
        cwd=str(REPO), capture_output=True, text=True, timeout=60,
    )
    res2 = subprocess.run(
        [sys.executable, str(SCRIPT), "--plan", "--json"],
        cwd=str(REPO), capture_output=True, text=True, timeout=60,
    )
    assert res1.returncode == 0, res1.stderr
    assert res2.returncode == 0, res2.stderr
    assert res1.stdout == res2.stdout
    doc = json.loads(res1.stdout)
    assert doc["schema"] == rg.SCHEMA
    assert doc["mode"] == "plan"
    assert doc["verdict"] == "NOT_READY"
    assert "plan only" in " ".join(doc["verdict_reasons"])
    assert "generated_at" not in doc
    assert doc["contract"]["archive_read_or_modified"] is False
    assert "eafb54e26^:docs/archive" in doc["contract"]["recovery_command"]
    assert doc["scope"]["complete_catalog"] is True
    assert len(doc["gates"]) == 18
    assert doc["summary"]["NOT_RUN"] == 18
    assert doc["summary"]["PASS"] == 0
    for gate in doc["gates"]:
        assert gate["status"] == "NOT_RUN"
        for check in gate["checks"]:
            assert check["status"] == "NOT_RUN"
            assert check["blocker_code"] == "PLAN_ONLY"


def test_invalid_gate_selection_is_usage_error(rg):
    for bad in ("0", "19", "abc", ""):
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "--only", bad, "--plan", "--json"],
            cwd=str(REPO), capture_output=True, text=True, timeout=60,
        )
        assert res.returncode == 2, (bad, res.returncode, res.stderr)


def test_classify_command_result_is_fail_closed(rg):
    spec = rg.bcs(
        "x", "safe",
        command=("python", "x.py"),
        blocker_patterns=((
            r"pin not found", "PINNED_UPSTREAM_TREE_UNAVAILABLE",
            "operator_input", "missing pin",
        ),),
    )
    assert rg.classify_command_result(spec, 0, "") == ("PASS", "", "", "")
    status, code, klass, detail = rg.classify_command_result(spec, 1, "noise")
    assert (status, code, klass) == ("FAIL", "COMMAND_EXIT_NONZERO", "code")
    assert detail == "exit_code=1"
    status, code, klass, detail = rg.classify_command_result(spec, 2, "hermes pin not found")
    assert (status, code, klass, detail) == (
        "BLOCKED", "PINNED_UPSTREAM_TREE_UNAVAILABLE", "operator_input", "missing pin")


def test_gate_status_from_checks_keeps_partial_checks_from_passing(rg):
    def row(status, required=True):
        return {"status": status, "required": required}
    assert rg.gate_status_from_checks([row("PASS"), row("PASS")]) == "PASS"
    assert rg.gate_status_from_checks([row("PASS"), row("BLOCKED", False)]) == "PASS"
    assert rg.gate_status_from_checks([row("PASS"), row("NOT_RUN", False)]) == "PASS"
    assert rg.gate_status_from_checks([row("PASS"), row("BLOCKED")]) == "BLOCKED"
    assert rg.gate_status_from_checks([row("PASS"), row("NOT_RUN")]) == "NOT_RUN"
    assert rg.gate_status_from_checks([row("PASS"), row("BLOCKED"), row("NOT_RUN")]) == "BLOCKED"
    assert rg.gate_status_from_checks([row("PASS"), row("FAIL", False)]) == "FAIL"
    assert rg.gate_status_from_checks([row("BLOCKED"), row("FAIL")]) == "FAIL"
    assert rg.gate_status_from_checks([row("PASS", False)]) == "NOT_RUN"


def test_evaluate_check_blocks_manual_and_missing_prerequisites(rg, tmp_path):
    called = []

    def never(argv, timeout, env, cwd):
        called.append(argv)
        raise AssertionError("command should not run")

    tmp = tmp_path / "tmp"
    ctx = rg.RunContext(
        root=tmp_path, python=sys.executable, tmp_root=tmp, log_dir=None,
        include_expensive=False, plan_only=False, command_runner=never,
    )
    live = rg.bcs("live", "live", blocker_code="LIVE_X", blocker_class="operator_live")
    r = rg.evaluate_check(live, 7, ctx)
    assert r["status"] == "BLOCKED" and r["blocker_code"] == "LIVE_X"
    owner = rg.bcs("owner", "owner", blocker_code="OWNER_X", blocker_class="owner_process")
    assert rg.evaluate_check(owner, 18, ctx)["status"] == "BLOCKED"
    blocker = rg.bcs("b", "blocker", blocker_code="CODE_X", blocker_class="code")
    assert rg.evaluate_check(blocker, 3, ctx)["blocker_class"] == "code"
    expensive = rg.bcs("e", "expensive", command=("python", "x.py"))
    r = rg.evaluate_check(expensive, 16, ctx)
    assert r["status"] == "NOT_RUN" and r["blocker_code"] == "EXPENSIVE_CHECK_NOT_RUN"
    prereq = rg.bcs(
        "p", "prerequisite", requires=("needed.json",),
        blocker_code="NEEDED_ABSENT", blocker_class="operator_input",
        blocker_detail="needed.json absent",
    )
    r = rg.evaluate_check(prereq, 1, ctx)
    assert r["status"] == "BLOCKED" and r["blocker_code"] == "NEEDED_ABSENT"
    (tmp_path / "needed.json").write_text("{}", encoding="utf-8")
    r = rg.evaluate_check(prereq, 1, ctx)
    assert r["status"] == "PASS"
    missing_expensive = rg.bcs(
        "ep", "expensive", requires=("needed.json",), command=("python", "x.py"),
    )
    (tmp_path / "needed.json").unlink()
    r = rg.evaluate_check(missing_expensive, 12, ctx)
    assert r["status"] == "BLOCKED" and r["blocker_code"] == "PREREQUISITE_PATH_MISSING"
    assert called == []


def test_evaluate_safe_command_uses_isolated_env(rg, tmp_path):
    seen = {}

    def fake(argv, timeout, env, cwd):
        seen["argv"] = argv
        seen["env"] = env
        seen["cwd"] = cwd
        return rg.CommandResult(0, "ok")

    ctx = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp_path / "tmp",
        log_dir=None, include_expensive=False, plan_only=False,
        command_runner=fake,
    )
    spec = rg.bcs("safe", "safe", command=("python", "x.py", "{tmp}/out"))
    result = rg.evaluate_check(spec, 11, ctx)
    assert result["status"] == "PASS" and result["exit_code"] == 0
    assert seen["argv"][0] == "/fake/python"
    assert seen["argv"][2].startswith(str(tmp_path / "tmp"))
    assert seen["env"]["HOME"].startswith(str(tmp_path / "tmp"))
    assert seen["env"]["PYTHONPATH"] == str(tmp_path)
    assert "QUBIT_HOME" not in seen["env"]
    assert seen["cwd"] == tmp_path


def test_determinism_check_compares_two_runs(rg, tmp_path):
    counter = {"n": 0}

    def fake(argv, timeout, env, cwd):
        out = Path(argv[argv.index("--out") + 1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"same-bytes\n")
        counter["n"] += 1
        return rg.CommandResult(0, "")

    ctx = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp_path / "tmp",
        log_dir=None, include_expensive=False, plan_only=False,
        command_runner=fake,
    )
    spec = rg.bcs(
        "det", "determinism",
        generator=("python", "gen.py", "--out", "{out}"),
    )
    result = rg.evaluate_check(spec, 15, ctx)
    assert result["status"] == "PASS"
    assert counter["n"] == 2
    assert result["sha256"]

    def fake_different(argv, timeout, env, cwd):
        out = Path(argv[argv.index("--out") + 1])
        out.write_bytes(str(counter["n"]).encode("ascii"))
        counter["n"] += 1
        return rg.CommandResult(0, "")

    ctx2 = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp_path / "tmp2",
        log_dir=None, include_expensive=False, plan_only=False,
        command_runner=fake_different,
    )
    result = rg.evaluate_check(spec, 15, ctx2)
    assert result["status"] == "FAIL"
    assert result["blocker_code"] == "GENERATED_ARTIFACT_BYTES_DIFFER"


def test_controls_artifact_is_not_green_when_read_only_or_incomplete(rg, tmp_path):
    artifact = tmp_path / "docs" / "generated" / "QUBIT_CONTROLS_E2E_2026-09-23.json"
    artifact.parent.mkdir(parents=True)
    spec = rg.bcs("controls", "artifact", artifact="docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json", artifact_kind="controls_e2e")
    ctx = rg.RunContext(
        root=tmp_path, python=sys.executable, tmp_root=tmp_path / "tmp",
        log_dir=None, include_expensive=False, plan_only=False,
        command_runner=rg.default_command_runner,
    )
    artifact.write_text(json.dumps({
        "counts": {"total": 96, "E2E_PASS": 72, "E2E_FAIL": 0, "E2E_GATED": 1, "E2E_SKIP": 23},
        "read_only": True,
        "target_build": {"source_head": "72b1d700c93e13f449f9458094842ca5fb9216f6"},
    }), encoding="utf-8")
    result = rg.evaluate_check(spec, 17, ctx)
    assert result["status"] == "BLOCKED"
    assert result["blocker_code"] == "CONTROLS_E2E_INCOMPLETE"
    assert "total=96" in result["detail"] and "SKIP=23" in result["detail"]
    artifact.write_text(json.dumps({
        "counts": {"total": 1, "E2E_PASS": 0, "E2E_FAIL": 1, "E2E_GATED": 0, "E2E_SKIP": 0},
        "read_only": False,
    }), encoding="utf-8")
    assert rg.evaluate_check(spec, 17, ctx)["status"] == "FAIL"
    artifact.write_text(json.dumps({
        "counts": {"total": 1, "E2E_PASS": 1, "E2E_FAIL": 0, "E2E_GATED": 0, "E2E_SKIP": 0},
        "read_only": False,
    }), encoding="utf-8")
    assert rg.evaluate_check(spec, 17, ctx)["status"] == "PASS"


def test_run_report_never_executes_live_or_owner_checks(rg, tmp_path):
    calls = []

    def fake(argv, timeout, env, cwd):
        calls.append(argv)
        return rg.CommandResult(0, "")

    (tmp_path / "docs" / "generated").mkdir(parents=True)
    report = rg.run_report(
        tmp_path, gate_ids=[7], command_runner=fake,
    )
    assert report["verdict"] == "NOT_READY"
    assert report["scope"]["complete_catalog"] is False
    gate = report["gates"][0]
    assert gate["status"] == "BLOCKED"
    assert any(b["code"] == "LIVE_REAL_PROVIDER_CHAT_E2E_NOT_RUN" for b in gate["blockers"])
    assert len(calls) == 1
    assert "test_chat_terminal_parity9u.py" in " ".join(calls[0])

    calls.clear()
    report18 = rg.run_report(tmp_path, gate_ids=[18], command_runner=fake)
    assert report18["gates"][0]["status"] == "BLOCKED"
    assert calls == []
    calls.clear()
    report11 = rg.run_report(tmp_path, gate_ids=[11], command_runner=fake)
    assert report11["gates"][0]["status"] == "PASS"
    assert len(calls) == 2


def test_compute_verdict_honors_frozen_verdict_precedence(rg):
    all_pass = [_gate_row(i, "PASS") for i in range(1, 19)]
    assert rg.compute_verdict(all_pass)[0] == "VERIFIED"
    assert rg.compute_verdict(all_pass, plan_only=True)[0] == "NOT_READY"
    assert rg.compute_verdict(all_pass, complete_catalog=False)[0] == "NOT_READY"

    operator_blocked = list(all_pass)
    operator_blocked[6] = _gate_row(7, "BLOCKED", [{
        "required": True, "code": "LIVE_X", "class": "operator_live",
    }])
    assert rg.compute_verdict(operator_blocked)[0] == "CODE_READY_OPERATOR_ACTIONS_REMAIN"

    code_blocked = list(all_pass)
    code_blocked[2] = _gate_row(3, "BLOCKED", [{
        "required": True, "code": "CODE_X", "class": "code",
    }])
    assert rg.compute_verdict(code_blocked)[0] == "NOT_READY"

    not_run = list(all_pass)
    not_run[15] = _gate_row(16, "NOT_RUN")
    assert rg.compute_verdict(not_run)[0] == "NOT_READY"

    failed = list(all_pass)
    failed[12] = _gate_row(13, "FAIL")
    assert rg.compute_verdict(failed)[0] == "NOT_READY"

    assert rg.compute_verdict(
        all_pass,
        [{"code": "OWNER_MISSING", "class": "owner_process"}],
    )[0] == "CODE_READY_OPERATOR_ACTIONS_REMAIN"
    assert rg.compute_verdict(
        all_pass,
        [{"code": "CODE_BLOCKER", "class": "code"}],
    )[0] == "NOT_READY"


def test_collect_release_blockers_is_honest(rg, tmp_path):
    rows = rg.collect_release_blockers(tmp_path)
    codes = {r["code"] for r in rows}
    assert "OWNER_RELEASE_DECISION_MISSING" in codes
    assert "PHASE8_RELEASE_EVIDENCE_MISSING" in codes
    phase8 = tmp_path / "evidence" / "phase-8"
    phase8.mkdir(parents=True)
    (phase8 / "owner-release-decision.json").write_text("{}", encoding="utf-8")
    (phase8 / "release.json").write_text(json.dumps({
        "status": "FAIL", "problems": ["phase 8 manifest: status is 'BLOCKED'"],
    }), encoding="utf-8")
    rows = rg.collect_release_blockers(tmp_path)
    assert [r["code"] for r in rows] == ["PHASE8_RELEASE_EVIDENCE_NOT_PASS"]
    assert rows[0]["class"] == "code"
    (phase8 / "release.json").write_text(json.dumps({"status": "PASS"}), encoding="utf-8")
    assert rg.collect_release_blockers(tmp_path) == []


def test_only_selection_reports_partial_without_claiming_verdict(rg):
    res = subprocess.run(
        [sys.executable, str(SCRIPT), "--only", "18", "--json"],
        cwd=str(REPO), capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    doc = json.loads(res.stdout)
    assert doc["scope"]["complete_catalog"] is False
    assert doc["verdict"] == "NOT_READY"
    assert len(doc["gates"]) == 1
    assert doc["gates"][0]["id"] == 18
    assert doc["gates"][0]["status"] == "BLOCKED"


def test_gate12_clean_install_and_gate13_artifact_scan_are_real_expensive_checks(rg):
    gates = {g.id: g for g in rg.catalog()}
    clean = {c.id: c for c in gates[12].checks}["clean_install_real"]
    assert clean.kind == "expensive"
    assert "--require-clean" in clean.command
    assert any(code == "CLEAN_INSTALL_PREREQUISITE_UNAVAILABLE"
               for _pat, code, _cls, _detail in clean.blocker_patterns)
    scan = {c.id: c for c in gates[13].checks}["artifact_secret_scan"]
    assert scan.kind == "expensive"
    assert "scripts/release_qualify.py" in scan.command
    assert "--build" in scan.command and "--unsigned-ok" in scan.command
    assert scan.requires == ("frontend/qubit-dist/index.html",)
    assert any(code == "RELEASE_ARTIFACT_BUILD_UNAVAILABLE"
               for _pat, code, _cls, _detail in scan.blocker_patterns)


def test_gate13_artifact_scan_blocks_without_dashboard_and_passes_when_built(rg, tmp_path):
    gate = {g.id: g for g in rg.catalog()}[13]
    spec = {c.id: c for c in gate.checks}["artifact_secret_scan"]

    def runner(argv, timeout, env, cwd):
        return rg.CommandResult(0, "PASS")

    tmp = tmp_path / "tmp"
    ctx = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp, log_dir=None,
        include_expensive=True, plan_only=False, command_runner=runner,
    )
    r = rg.evaluate_check(spec, 13, ctx)
    assert r["status"] == "BLOCKED"
    assert r["blocker_code"] == "DASHBOARD_BUNDLE_ABSENT"

    dist = tmp_path / "frontend" / "qubit-dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html></html>", encoding="utf-8")
    r = rg.evaluate_check(spec, 13, ctx)
    assert r["status"] == "PASS"

    ctx.include_expensive = False
    r = rg.evaluate_check(spec, 13, ctx)
    assert r["status"] == "NOT_RUN"
    assert r["blocker_code"] == "EXPENSIVE_CHECK_NOT_RUN"


def test_gate13_artifact_build_failure_is_typed_operator_blocker(rg, tmp_path):
    gate = {g.id: g for g in rg.catalog()}[13]
    spec = {c.id: c for c in gate.checks}["artifact_secret_scan"]
    dist = tmp_path / "frontend" / "qubit-dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html></html>", encoding="utf-8")

    def runner(argv, timeout, env, cwd):
        return rg.CommandResult(4, '{"verdict":"DEGRADED","detail":"build failed (network downstream)"}')

    ctx = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp_path / "tmp",
        log_dir=None, include_expensive=True, plan_only=False,
        command_runner=runner,
    )
    r = rg.evaluate_check(spec, 13, ctx)
    assert r["status"] == "BLOCKED"
    assert r["blocker_code"] == "RELEASE_ARTIFACT_BUILD_UNAVAILABLE"
    assert r["blocker_class"] == "operator_input"


def test_gate15_checks_reflect_present_and_missing_inputs(rg, tmp_path):
    gate = {g.id: g for g in rg.catalog()}[15]
    checks = {c.id: c for c in gate.checks}
    assert checks["generator_determinism_qubit_ledger"].kind == "determinism"
    assert "scripts/rebuild_ledger_qubit.py" in checks["generator_determinism_qubit_ledger"].generator
    assert checks["rebuild_ledger_qubit_check"].required is False
    assert "scripts/page_coverage.py" in checks["page_coverage_check"].command
    assert "scripts/identifier_rename.py" in checks["identifier_rename_check"].command
    assert "scripts/hermes_vendor_manifest.py" in checks["hermes_vendor_manifest_check"].command

    calls = []

    def runner(argv, timeout, env, cwd):
        calls.append(argv)
        return rg.CommandResult(0, "ok")

    ctx = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp_path / "tmp",
        log_dir=None, include_expensive=False, plan_only=False,
        command_runner=runner,
    )
    page = rg.evaluate_check(checks["page_coverage_check"], 15, ctx)
    assert page["status"] == "BLOCKED"
    assert page["blocker_code"] == "OPENCLAW_UPGRADE_MANIFEST_ABSENT"
    ident = rg.evaluate_check(checks["identifier_rename_check"], 15, ctx)
    assert ident["status"] == "BLOCKED"
    assert ident["blocker_code"] == "PURGED_REBRAND_MANIFEST_ABSENT"
    assert calls == []

    generated = tmp_path / "docs" / "generated"
    generated.mkdir(parents=True)
    (generated / "QUBIT_OPENCLAW_UPGRADE_MANIFEST.json").write_text("{}", encoding="utf-8")
    page = rg.evaluate_check(checks["page_coverage_check"], 15, ctx)
    assert page["status"] == "PASS"
    ledger = tmp_path / "docs" / "archive" / "2026-09-21"
    ledger.mkdir(parents=True)
    (ledger / "QUBIT_REBRAND_MANIFEST.json").write_text("{}", encoding="utf-8")
    ident = rg.evaluate_check(checks["identifier_rename_check"], 15, ctx)
    assert ident["status"] == "PASS"


def test_gate15_vendor_manifest_missing_pins_is_operator_blocker(rg, tmp_path):
    gate = {g.id: g for g in rg.catalog()}[15]
    spec = {c.id: c for c in gate.checks}["hermes_vendor_manifest_check"]

    def runner(argv, timeout, env, cwd):
        return rg.CommandResult(1, "upstream pin not found: /tmp/opencode/pinned/hermes-agent")

    ctx = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp_path / "tmp",
        log_dir=None, include_expensive=False, plan_only=False,
        command_runner=runner,
    )
    r = rg.evaluate_check(spec, 15, ctx)
    assert r["status"] == "BLOCKED"
    assert r["blocker_code"] == "PINNED_UPSTREAM_TREE_UNAVAILABLE"
    assert r["blocker_class"] == "operator_input"


def test_gate16_uses_canonical_runner_and_frontend_workdir(rg):
    gate = {g.id: g for g in rg.catalog()}[16]
    checks = {c.id: c for c in gate.checks}
    pytest_check = checks["full_pytest_matrix"]
    assert "scripts/run_tests.sh" in pytest_check.command
    assert "-j" in pytest_check.command
    assert pytest_check.preserve_home is True
    vitest = checks["full_frontend_vitest"]
    assert vitest.workdir == "frontend/qubit-web"
    assert vitest.command == ("npm", "test")


def test_workdir_is_used_for_command_and_hermes_python_is_dropped(rg, tmp_path, monkeypatch):
    (tmp_path / "frontend" / "web").mkdir(parents=True)
    seen = {}

    def runner(argv, timeout, env, cwd):
        seen["env"] = env
        seen["cwd"] = cwd
        return rg.CommandResult(0, "ok")

    monkeypatch.setenv("HERMES_PYTHON", "/somewhere/else/bin/python")
    ctx = rg.RunContext(
        root=tmp_path, python="/fake/python", tmp_root=tmp_path / "tmp",
        log_dir=None, include_expensive=False, plan_only=False,
        command_runner=runner,
    )
    spec = rg.bcs("wd", "safe", command=("python", "x.py"),
                  workdir="frontend/web")
    resent = rg.evaluate_check(spec, 16, ctx)
    assert resent["status"] == "PASS"
    assert seen["cwd"] == (tmp_path / "frontend" / "web").resolve()
    assert "HERMES_PYTHON" not in seen["env"]
    assert seen["env"]["HOME"] == str((tmp_path / "tmp" / "gate16_wd" / "home"))

    spec_host = rg.bcs("host", "safe", command=("python", "x.py"),
                       preserve_home=True)
    resent = rg.evaluate_check(spec_host, 16, ctx)
    assert resent["status"] == "PASS"
    assert seen["env"]["HOME"] != str((tmp_path / "tmp" / "gate16_host" / "home"))
    assert seen["env"]["HOME"] == os.environ.get("HOME")
