"""Guarded refresh/capture tooling for Phase task evidence documents."""
from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

import p8r_fixture as fx


RE = fx.load_script("refresh_evidence")
VE = fx.load_script("verify_evidence")
CE = fx.load_script("capture_task_evidence")


def py(code: str) -> str:
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}"


def task_doc(**overrides):
    document = {
        "task_id": "P0-99",
        "status": "PASS",
        "generated_at": "2020-01-01T00:00:00Z",
        "inputs": [],
        "outputs": [],
        "commands": [{"cmd": py("print('ok')"), "exit_code": 0}],
        "limitations": ["keep this honest limitation"],
    }
    document.update(overrides)
    return document


def write_doc(directory: Path, name: str, document) -> Path:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    return path


@pytest.mark.parametrize("name", [
    "manifest.json",
    "contract.json",
    "final-matrix.json",
    "final-matrix-repo.json",
    "release.json",
    "owner-release-decision.json",
])
def test_refresh_refuses_non_task_documents_by_filename(tmp_path, name):
    path = write_doc(tmp_path, name, task_doc())
    before = path.read_bytes()

    report = RE.refresh(path, root=tmp_path)

    assert report["refused"] is True
    assert report["ok"] is False
    assert report["written"] is False
    assert any("non-task" in error for error in report["errors"])
    assert path.read_bytes() == before


@pytest.mark.parametrize("overrides", [
    {"schema": "qubit-office-phase-manifest/1"},
    {"schema": "qubit-office-phase0-contract/1"},
    {"schema": "qubit-office-final-matrix/1"},
    {"schema": "qubit-office-release-evidence/1"},
    {"schema": "qubit-office-release-decision/1"},
    {"evidence_hashes": {"evidence/x": "0" * 64}},
    {"kind": "office-feature-matrix"},
    {"document_type": "release-evidence"},
    {"decision": "APPROVED", "signed_by": "Owner"},
    {"task_id": ""},
])
def test_refresh_refuses_non_task_shapes_even_with_ordinary_filename(
        tmp_path, overrides):
    path = write_doc(tmp_path, "ordinary.json", task_doc(**overrides))
    before = path.read_bytes()

    report = RE.refresh(path, root=tmp_path)

    assert report["refused"] is True
    assert report["written"] is False
    assert report["errors"]
    assert path.read_bytes() == before


def test_refresh_refuses_frozen_docs_archive(tmp_path):
    path = write_doc(tmp_path / "docs" / "archive", "task-evidence.json",
                     task_doc())
    before = path.read_bytes()

    report = RE.refresh(path, root=tmp_path)

    assert report["refused"] is True
    assert any("archive" in error for error in report["errors"])
    assert path.read_bytes() == before


P7_01_COMMANDS = [
    {
        "cmd": "scripts/verify_simulation_actions.py --json",
        "exit_code": 0,
    },
    {
        "cmd": "-m pytest -q tests/phase7_actions tests/phase3_room_caps",
        "exit_code": 0,
    },
    {
        "cmd": "-m ruff check voicebridge/business/simulation.py",
        "exit_code": 0,
    },
    {
        "cmd": "-m py_compile voicebridge/business/simulation.py",
        "exit_code": 0,
    },
]


def test_refresh_refuses_p7_01_malformed_commands_without_running(tmp_path):
    marker = tmp_path / "should-not-exist"
    commands = [
        {"cmd": py(
            "import pathlib; pathlib.Path('should-not-exist').write_text('x')"),
         "exit_code": 0},
        *P7_01_COMMANDS,
    ]
    path = write_doc(tmp_path, "P7-01-actions.json",
                     task_doc(task_id="P7-01", commands=commands))
    before = path.read_bytes()

    report = RE.refresh(path, root=tmp_path)

    assert report["refused"] is True
    assert report["ok"] is False
    assert report["written"] is False
    assert not marker.exists()
    errors = " ".join(report["errors"])
    assert "command 2" in errors and "without an interpreter" in errors
    assert "command 3" in errors and "starts with option" in errors
    assert path.read_bytes() == before


def test_real_p7_01_evidence_is_refused_read_only():
    path = fx.ROOT / "evidence" / "phase-7" / "P7-01-actions.json"
    before = path.read_bytes()

    report = RE.refresh(path, write=False)

    assert report["refused"] is True
    assert report["written"] is False
    errors = " ".join(report["errors"])
    assert "without an interpreter" in errors
    assert "starts with option" in errors
    assert path.read_bytes() == before


@pytest.mark.parametrize("command", [
    {"cmd": "", "exit_code": 0},
    {"exit_code": 0},
    {"cmd": "echo 'unterminated", "exit_code": 0},
    {"cmd": "-m pytest -q tests/x", "exit_code": 0},
    {"cmd": "scripts/not-a-real-script.py --json", "exit_code": 0},
    {"cmd": "definitely-not-an-executable-xyz --flag", "exit_code": 0},
    {"cmd": "echo ok", "exit_code": 0, "expected_exit": "0"},
    "not-an-object",
])
def test_refresh_refuses_each_malformed_command_shape(tmp_path, command):
    path = write_doc(tmp_path, "task.json",
                     task_doc(commands=[command]))
    before = path.read_bytes()

    report = RE.refresh(path, root=tmp_path)

    assert report["refused"] is True
    assert report["written"] is False
    assert report["errors"]
    assert path.read_bytes() == before


def test_refresh_preserves_non_pass_status_and_limitations(tmp_path):
    path = write_doc(tmp_path, "task.json", task_doc(
        status="FAIL",
        limitations=["keep this honest limitation",
                     "refresh failures: stale old note"],
    ))

    report = RE.refresh(path, root=tmp_path)

    doc = json.loads(path.read_text(encoding="utf-8"))
    assert report["written"] is True
    assert doc["status"] == "FAIL"
    assert "keep this honest limitation" in doc["limitations"]
    assert not any(note.startswith("refresh failures:")
                   for note in doc["limitations"])


def test_refresh_never_upgrades_release_status_to_pass(tmp_path):
    path = write_doc(tmp_path, "P8-05-release.json", task_doc(
        task_id="P8-05",
        status="PASS",
        release_status="READY_FOR_OWNER_DECISION",
        limitations=["no owner release decision exists"],
    ))

    report = RE.refresh(path, root=tmp_path)

    doc = json.loads(path.read_text(encoding="utf-8"))
    assert report["written"] is True
    assert doc["status"] == "READY_FOR_OWNER_DECISION"
    assert doc["release_status"] == "READY_FOR_OWNER_DECISION"
    assert not report["ok"]
    assert "no owner release decision exists" in doc["limitations"]


def test_refresh_marks_failed_command_fail_and_records_limitation(tmp_path):
    path = write_doc(tmp_path, "task.json", task_doc(commands=[
        {"cmd": py("import sys; sys.exit(1)"), "exit_code": 0},
    ]))

    report = RE.refresh(path, root=tmp_path)

    doc = json.loads(path.read_text(encoding="utf-8"))
    assert report["status"] == "FAIL"
    assert report["failures"]
    assert doc["status"] == "FAIL"
    assert doc["commands"][0]["exit_code"] == 1
    assert any(note.startswith("refresh failures:")
               for note in doc["limitations"])


def test_refresh_respects_expected_nonzero_and_updates_hashes(tmp_path):
    input_path = tmp_path / "input.txt"
    output_path = tmp_path / "output.txt"
    input_path.write_text("input\n", encoding="utf-8")
    command = py(
        "import pathlib; "
        "p=pathlib.Path('output.txt'); "
        "p.write_text(pathlib.Path('input.txt').read_text().upper()); "
        "print('captured')")
    path = write_doc(tmp_path, "task.json", task_doc(
        inputs=[{"path": str(input_path), "sha256": "0" * 64}],
        outputs=[{"path": str(output_path), "sha256": "1" * 64}],
        commands=[
            {"cmd": command, "exit_code": 1},
            {"cmd": py("import sys; sys.exit(1)"), "exit_code": 1,
             "expected_exit": 1},
        ],
    ))

    report = RE.refresh(path, root=tmp_path)

    doc = json.loads(path.read_text(encoding="utf-8"))
    assert report["written"] is True
    assert doc["status"] == "PASS"
    assert doc["commands"][0]["exit_code"] == 0
    assert doc["commands"][0]["expected_exit"] == 0
    assert "captured" in doc["commands"][0]["stdout_tail"]
    assert doc["commands"][1]["expected_exit"] == 1
    assert doc["inputs"][0]["sha256"] == fx.sha256_file(input_path)
    assert doc["outputs"][0]["sha256"] == fx.sha256_file(output_path)
    assert output_path.read_text(encoding="utf-8") == "INPUT\n"
    assert doc["generated_at"] != "2020-01-01T00:00:00Z"
    assert "keep this honest limitation" in doc["limitations"]


def test_refresh_dry_run_validates_without_writing(tmp_path):
    path = write_doc(tmp_path, "task.json", task_doc())
    before = path.read_bytes()

    report = RE.refresh(path, root=tmp_path, dry_run=True, write=False)

    assert report["refused"] is False
    assert report["written"] is False
    assert path.read_bytes() == before


def test_verify_evidence_flags_p7_01_malformed_recorded_commands():
    doc = task_doc(task_id="P7-01", generated_at=RE._iso_now(),
                   commands=P7_01_COMMANDS)

    checked = VE.check_task(doc, max_age_days=30.0)

    problems = " ".join(checked["problems"])
    assert "command 1" in problems and "without an interpreter" in problems
    assert "command 2" in problems and "starts with option" in problems


def test_capture_task_evidence_refuses_malformed_and_non_task_outputs(tmp_path):
    out = write_doc(tmp_path, "manifest.json", {"phase": 0, "status": "PASS"})
    before = out.read_bytes()

    report = CE.capture("P0-99", out, [py("print('ok')")], root=tmp_path)

    assert report["refused"] is True
    assert report["written"] is False
    assert out.read_bytes() == before

    malformed_out = tmp_path / "new-task.json"
    report = CE.capture("P0-99", malformed_out, ["-m pytest -q tests/x"],
                        root=tmp_path)
    assert report["refused"] is True
    assert not malformed_out.exists()


def test_capture_task_evidence_writes_hashes_and_honest_failure(tmp_path):
    input_path = tmp_path / "input.txt"
    input_path.write_text("real input\n", encoding="utf-8")
    out = tmp_path / "P0-99.json"

    report = CE.capture(
        "P0-99", out,
        [py("import pathlib; pathlib.Path('made.txt').write_text('x')")],
        inputs=[str(input_path)], outputs=["made.txt"],
        limitations=["captured honestly"], root=tmp_path)

    doc = json.loads(out.read_text(encoding="utf-8"))
    assert report["status"] == "PASS"
    assert report["written"] is True
    assert doc["task_id"] == "P0-99"
    assert doc["status"] == "PASS"
    assert doc["inputs"][0]["sha256"] == fx.sha256_file(input_path)
    assert doc["outputs"][0]["sha256"] == fx.sha256_file(tmp_path / "made.txt")
    assert "captured honestly" in doc["limitations"]

    failed_out = tmp_path / "P0-98.json"
    report = CE.capture("P0-98", failed_out,
                        [py("import sys; sys.exit(2)")], root=tmp_path)
    failed = json.loads(failed_out.read_text(encoding="utf-8"))
    assert report["status"] == "FAIL"
    assert failed["status"] == "FAIL"
    assert any(note.startswith("capture failures:")
               for note in failed["limitations"])
