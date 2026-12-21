#!/usr/bin/env python3
"""Safely re-run the commands recorded in a task evidence document.

This is the integration-lead tool for the case where a parallel lane changed a
shared source file and the evidence's input hash went stale. It executes the
recorded commands for real, records their observed exit codes and tails, then
recomputes repository-relative input/output hashes. A non-zero command (other
than an explicitly expected one) makes the evidence ``FAIL`` and the tool exits
1 — it never upgrades a previously non-PASS result.

Safety rules (all validated before anything is executed or written):

* only **task** evidence documents are accepted (``task_id`` plus task shape);
  phase manifests, ``contract.json``, final-matrix, release and owner-decision
  documents are refused, as is anything under ``docs/archive/``;
* every recorded command must be an actual runnable invocation. Malformed
  entries (empty/missing ``cmd``, a bare option such as ``-m pytest ...``,
  unbalanced quotes, an interpreter-less ``*.py`` path, a missing or
  non-executable program) are refused with a clear error instead of being
  executed and marked PASS/FAIL;
* a refused/malformed document is never rewritten;
* existing status and limitations are preserved honestly. A document whose
  status is not ``PASS`` (or whose ``release_status`` is not ``PASS``) is never
  upgraded to ``PASS`` by refreshing, and existing limitations are kept.

Exit codes: 0 all refreshed documents are PASS, 1 a command failed (the
document is recorded as FAIL, or kept at its prior non-PASS status), 2 usage,
missing/refused/malformed document or IO error.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_evidence import command_problem  # noqa: E402

REFUSED_BASENAMES = frozenset({
    "manifest.json",
    "contract.json",
    "release.json",
    "owner-release-decision.json",
    "final-matrix.json",
    "final-matrix-repo.json",
    "QUBIT-OFFICE-DEPENDENCY-LOCK.json",
})
REFUSED_SCHEMA_PREFIXES = (
    "qubit-office-phase-manifest",
    "qubit-office-phase0-contract",
    "qubit-office-final-matrix",
    "qubit-office-release-evidence",
    "qubit-office-release-decision",
    "qubit-office-dependency-lock",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve(raw: str, root: Path = ROOT) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else Path(root) / path


def _iso_now(now: _dt.datetime | None = None) -> str:
    moment = now or _dt.datetime.now(_dt.timezone.utc)
    return (moment.astimezone(_dt.timezone.utc).replace(microsecond=0)
            .isoformat().replace("+00:00", "Z"))


def document_refusal(path: Path, doc: Any, root: Path = ROOT) -> str | None:
    """Return why ``doc`` is not a refreshable task evidence document."""
    path = Path(path)
    try:
        rel_parts = path.resolve().relative_to(Path(root).resolve()).parts
    except (OSError, ValueError):
        rel_parts = path.parts
    if len(rel_parts) >= 2 and rel_parts[-2:] == ("docs", "archive"):
        return "frozen docs/archive/ documents cannot be refreshed"
    if "docs" in rel_parts and "archive" in rel_parts:
        return "frozen docs/archive/ documents cannot be refreshed"
    name = path.name
    if name in REFUSED_BASENAMES or (
            name.startswith("final-matrix") and name.endswith(".json")):
        return f"refusing non-task document by filename: {name}"
    if not isinstance(doc, dict):
        return "document is not a JSON object"
    schema = doc.get("schema")
    if isinstance(schema, str):
        for prefix in REFUSED_SCHEMA_PREFIXES:
            if schema.startswith(prefix):
                return f"refusing non-task document by schema: {schema}"
        if "final-matrix" in schema or "release-decision" in schema:
            return f"refusing non-task document by schema: {schema}"
    if "evidence_hashes" in doc:
        return "refusing phase manifest shape (evidence_hashes)"
    if doc.get("kind") == "office-feature-matrix":
        return "refusing final-matrix document shape"
    if doc.get("document_type") == "release-evidence":
        return "refusing release-evidence document shape"
    if "decision" in doc and ("signed_by" in doc or "release_sha" in doc):
        return "refusing owner release decision document shape"
    task_id = doc.get("task_id")
    if not isinstance(task_id, str) or not task_id.strip():
        return "refusing non-task document: missing task_id"
    status = doc.get("status")
    if not isinstance(status, str) or not status.strip():
        return "malformed task evidence document: missing status string"
    return None


def validate_document(path: Path, doc: Any, *, root: Path = ROOT,
                      check_executable: bool = True) -> list[str]:
    refusal = document_refusal(path, doc, root=root)
    if refusal is not None:
        return [refusal]
    errors: list[str] = []
    commands = doc.get("commands")
    if not isinstance(commands, list) or not commands:
        return ["commands is missing or empty"]
    for index, command in enumerate(commands, 1):
        if not isinstance(command, dict):
            errors.append(f"command {index} is not an object")
            continue
        problem = command_problem(command.get("cmd"), root=root,
                                  check_executable=check_executable)
        if problem is not None:
            errors.append(f"command {index}: {problem}")
        expected = command.get("expected_exit", 0)
        if not isinstance(expected, int) or isinstance(expected, bool):
            errors.append(f"command {index}: expected_exit is not an integer")
    for label in ("inputs", "outputs", "limitations"):
        if label in doc and not isinstance(doc.get(label), list):
            errors.append(f"{label} is not a list")
    return errors


def run_commands(commands: list[dict[str, Any]], *, root: Path = ROOT,
                 timeout: float = 1800.0) -> tuple[list[dict[str, Any]],
                                                   list[str]]:
    executed: list[dict[str, Any]] = []
    failures: list[str] = []
    env = {**os.environ, "PYTHONPATH": str(root),
           "TMPDIR": os.environ.get("TMPDIR", "/tmp")}
    for index, command in enumerate(commands, 1):
        cmd = command["cmd"]
        expected = command.get("expected_exit", 0)
        try:
            result = subprocess.run(
                cmd, cwd=root, shell=True, capture_output=True, text=True,
                errors="replace", env=env, timeout=timeout)
            code = result.returncode
            stdout = result.stdout
            stderr = result.stderr
        except subprocess.TimeoutExpired as exc:
            code = 124
            stdout = exc.stdout or ""
            stderr = (exc.stderr or "") + f"\ntimed out after {timeout}s"
            if isinstance(stdout, bytes):
                stdout = stdout.decode("utf-8", "replace")
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", "replace")
        except OSError as exc:
            code = 127
            stdout = ""
            stderr = str(exc)
        executed.append({
            "cmd": cmd,
            "exit_code": code,
            "expected_exit": expected,
            "stdout_tail": "\n".join(stdout.strip().splitlines()[-20:]),
            "stderr_tail": "\n".join(stderr.strip().splitlines()[-20:]),
        })
        if code != expected:
            failures.append(
                f"command {index} exited {code}, expected {expected}")
    return executed, failures


def _update_hashes(rows: Any, root: Path) -> None:
    if not isinstance(rows, list):
        return
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            continue
        candidate = resolve(row["path"], root)
        if candidate.is_file():
            row["sha256"] = sha256_file(candidate)


def refresh(path: Path, *, root: Path = ROOT, write: bool = True,
            dry_run: bool = False, check_executable: bool = True,
            timeout: float = 1800.0,
            now: _dt.datetime | None = None) -> dict[str, Any]:
    path = Path(path)
    report: dict[str, Any] = {
        "path": str(path), "ok": False, "refused": False, "errors": [],
        "failures": [], "status": None, "written": False,
    }
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        report["errors"].append("file is missing")
        report["refused"] = True
        return report
    except (OSError, json.JSONDecodeError) as exc:
        report["errors"].append(f"cannot read: {exc}")
        report["refused"] = True
        return report
    errors = validate_document(path, doc, root=root,
                               check_executable=check_executable)
    if errors:
        report["errors"] = errors
        report["refused"] = True
        if isinstance(doc, dict) and isinstance(doc.get("status"), str):
            report["status"] = doc.get("status")
        return report

    original_status = doc.get("status")
    report["status"] = original_status
    commands = doc.get("commands", [])
    executed, failures = run_commands(commands, root=root, timeout=timeout)
    report["commands"] = executed
    report["failures"] = failures
    report["ok"] = not failures and original_status == "PASS"
    if dry_run or not write:
        return report

    old_limitations = doc.get("limitations")
    limitations = list(old_limitations) if isinstance(old_limitations, list) else []
    limitations = [note for note in limitations
                   if not (isinstance(note, str)
                           and note.startswith("refresh failures:"))]
    if failures:
        limitations.append("refresh failures: " + "; ".join(failures))

    release_status = doc.get("release_status")
    release_non_pass = isinstance(release_status, str) and release_status != "PASS"
    if failures:
        if original_status == "PASS":
            new_status = "FAIL"
        else:
            new_status = original_status
    elif original_status == "PASS" and not release_non_pass:
        new_status = "PASS"
    elif original_status == "PASS" and release_non_pass:
        new_status = release_status
    else:
        new_status = original_status

    doc["commands"] = executed
    _update_hashes(doc.get("inputs"), root)
    _update_hashes(doc.get("outputs"), root)
    doc["generated_at"] = _iso_now(now)
    doc["status"] = new_status
    doc["limitations"] = limitations
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    report["written"] = True
    report["ok"] = new_status == "PASS" and not failures
    report["status"] = new_status
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", nargs="+")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--dry-run", action="store_true",
                        help="validate and run commands without writing")
    parser.add_argument("--timeout", type=float, default=1800.0)
    args = parser.parse_args(argv)
    reports: list[dict[str, Any]] = []
    refused = False
    for raw in args.evidence:
        path = Path(raw)
        if not path.is_absolute():
            path = ROOT / path
        if not path.is_file():
            print(f"refresh_evidence: missing {path}", file=sys.stderr)
            return 2
        report = refresh(path, write=not args.dry_run,
                         dry_run=args.dry_run, timeout=args.timeout)
        reports.append(report)
        if report.get("refused") or report.get("errors"):
            refused = True
            label = ("malformed recorded commands" if not any(
                item.startswith(("refusing ", "frozen "))
                for item in report["errors"]) else "refused")
            print(f"refresh_evidence: {label} in {path}:", file=sys.stderr)
            for error in report["errors"]:
                print(f"  - {error}", file=sys.stderr)
    ok = (not refused and all(item["status"] == "PASS"
                              and not item["failures"] for item in reports))
    if args.json:
        print(json.dumps({"ok": ok, "results": reports}, indent=2,
                         sort_keys=True))
    else:
        for item in reports:
            if item.get("refused") or item.get("errors"):
                continue
            print(f"{item['status']} {item['path']}")
            for failure in item["failures"]:
                print(f"  - {failure}")
    if refused:
        return 2
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
