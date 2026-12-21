#!/usr/bin/env python3
"""Capture a fresh task evidence document from real recorded commands.

This is the guarded creation companion to ``scripts/refresh_evidence.py``.
It runs the supplied commands for real, records observed exit codes/tails,
hashes declared inputs/outputs, and writes a task evidence document. It refuses
non-task output paths (manifests, contracts, final-matrix, release, owner
decision, anything under ``docs/archive/``) and refuses malformed/unrunnable
recorded commands before executing or writing anything. Status is ``PASS``
only when every command met its expected exit code; it never invents an
owner signature or upgrades a failed result.

Exit codes: 0 captured PASS, 1 a command failed (document is FAIL), 2 usage,
refused, malformed command or IO error.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from refresh_evidence import (  # noqa: E402
    _iso_now, _update_hashes, document_refusal, run_commands,
)
from verify_evidence import command_problem  # noqa: E402


def capture(task_id: str, out: Path, commands: list[Any], *,
            inputs: list[str] | None = None, outputs: list[str] | None = None,
            limitations: list[str] | None = None, root: Path = ROOT,
            write: bool = True, dry_run: bool = False,
            check_executable: bool = True, timeout: float = 1800.0,
            now: _dt.datetime | None = None) -> dict[str, Any]:
    out = Path(out)
    report: dict[str, Any] = {
        "path": str(out), "ok": False, "refused": False, "errors": [],
        "failures": [], "status": None, "written": False,
    }
    if not isinstance(task_id, str) or not task_id.strip():
        report["errors"].append("task_id is missing or empty")
    skeleton = {"task_id": task_id, "status": "PASS"}
    refusal = document_refusal(out, skeleton, root=root)
    if refusal is not None:
        report["errors"].append(refusal)
    if out.exists():
        try:
            existing = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report["errors"].append(f"cannot read existing output: {exc}")
        else:
            existing_refusal = document_refusal(out, existing, root=root)
            if existing_refusal is not None:
                report["errors"].append(existing_refusal)
    normalized: list[dict[str, Any]] = []
    if not isinstance(commands, list) or not commands:
        report["errors"].append("commands is missing or empty")
    else:
        for index, raw in enumerate(commands, 1):
            if isinstance(raw, str):
                command = {"cmd": raw}
            elif isinstance(raw, dict):
                command = dict(raw)
            else:
                report["errors"].append(
                    f"command {index} is not a string or object")
                continue
            problem = command_problem(command.get("cmd"), root=root,
                                      check_executable=check_executable)
            if problem is not None:
                report["errors"].append(f"command {index}: {problem}")
            expected = command.get("expected_exit", 0)
            if not isinstance(expected, int) or isinstance(expected, bool):
                report["errors"].append(
                    f"command {index}: expected_exit is not an integer")
            normalized.append(command)
    if report["errors"]:
        report["refused"] = True
        return report
    executed, failures = run_commands(normalized, root=root, timeout=timeout)
    status = "PASS" if not failures else "FAIL"
    rows_in = [{"path": path} for path in (inputs or [])]
    rows_out = [{"path": path} for path in (outputs or [])]
    _update_hashes(rows_in, root)
    _update_hashes(rows_out, root)
    doc = {
        "task_id": task_id,
        "status": status,
        "generated_at": _iso_now(now),
        "inputs": rows_in,
        "outputs": rows_out,
        "commands": executed,
        "limitations": list(limitations or []),
    }
    if failures:
        doc["limitations"].append("capture failures: " + "; ".join(failures))
    report["status"] = status
    report["failures"] = failures
    report["commands"] = executed
    if dry_run or not write:
        report["ok"] = status == "PASS"
        return report
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    report["written"] = True
    report["ok"] = status == "PASS"
    return report


def _load_commands_file(path: Path) -> list[Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("commands file must contain a JSON list")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--command", action="append", default=[],
                        help="recorded command string (repeatable)")
    parser.add_argument("--commands-file", default=None,
                        help="JSON list of command strings or objects")
    parser.add_argument("--input", action="append", default=[])
    parser.add_argument("--output", action="append", default=[])
    parser.add_argument("--limitation", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--timeout", type=float, default=1800.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    commands: list[Any] = list(args.command)
    if args.commands_file:
        try:
            commands.extend(_load_commands_file(Path(args.commands_file)))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"capture_task_evidence: {exc}", file=sys.stderr)
            return 2
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    report = capture(
        args.task_id, out, commands, inputs=args.input, outputs=args.output,
        limitations=args.limitation, write=not args.dry_run,
        dry_run=args.dry_run, timeout=args.timeout)
    if report.get("refused") or report.get("errors"):
        print(f"capture_task_evidence: refused {out}:", file=sys.stderr)
        for error in report["errors"]:
            print(f"  - {error}", file=sys.stderr)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    elif not (report.get("refused") or report.get("errors")):
        print(f"{report['status']} {out}")
    if report.get("refused") or report.get("errors"):
        return 2
    return 0 if report.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
