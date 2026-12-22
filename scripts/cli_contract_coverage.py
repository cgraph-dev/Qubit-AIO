#!/usr/bin/env python3
"""CLI contract + reference CLI coverage diff for 18-gate Gate 4 (read-only).

The frozen differential interface was purged in ``c67424f29``.  This tool
recovers it READ-ONLY from ``c67424f29^`` (or reads it if an owner ever
restores it in-tree), extracts the contractual CLI invocations, and verifies
the live ``scripts/differential_parity.py`` runner registers every one of them.
It then diffs the read-only reference CLI rows in
``docs/generated/parity_inventory.json`` (produced by
``scripts/parity_inventory.py`` from the pinned reference snapshot) against the
Qubit surface.

Exit codes: 0 PASS, 1 FAIL (real gap/unaccounted command), 2 usage,
3 BLOCKED (missing read-only contract or reference inventory).
No live service, restart, network call or repository write is made.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PURGE_COMMIT = "c67424f29"
PRE_PURGE_REF = f"{PURGE_COMMIT}^"
FROZEN_INTERFACE_REL = "docs/differential/INTERFACE.md"
FROZEN_README_REL = "docs/differential/README.md"
PARITY_INVENTORY_REL = "docs/generated/parity_inventory.json"
RUNNER_REL = "scripts/differential_parity.py"
FROZEN_REV_SOURCE = ROOT / "scripts" / "frozen_target_progress.py"
SCHEMA = "qubit-cli-contract-coverage/1"


def _git_show(root: Path, rel: str) -> str | None:
    proc = subprocess.run(
        ["git", "show", f"{PRE_PURGE_REF}:{rel}"],
        cwd=str(root), capture_output=True, text=True,
    )
    return proc.stdout if proc.returncode == 0 else None


def recover_frozen_text(root: Path, rel: str) -> tuple[str, str, str] | None:
    """Return (text, source_label, sha256) from the tree or pre-purge history."""
    path = root / rel
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        return text, f"tree:{rel}", hashlib.sha256(text.encode("utf-8")).hexdigest()
    text = _git_show(root, rel)
    if text is None:
        return None
    return (
        text,
        f"git {PRE_PURGE_REF}:{rel}",
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def _frozen_target_rev(root: Path) -> str:
    text = (root / FROZEN_REV_SOURCE.relative_to(ROOT)).read_text(encoding="utf-8")
    match = re.search(r'^FROZEN_REV\s*=\s*"([0-9a-f]{40})"', text, re.M)
    if match is None:
        raise SystemExit("cannot read FROZEN_REV from frozen_target_progress.py")
    return match.group(1)


def parse_contract_cli(text: str) -> list[dict[str, Any]]:
    """Extract the CLI invocations from the frozen interface's ``## CLI`` block."""
    specs: list[dict[str, Any]] = []
    in_cli = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("## "):
            in_cli = stripped.lower() == "## cli"
            continue
        if not in_cli or not stripped:
            continue
        if "scripts/differential_parity.py" not in stripped:
            continue
        tokens = stripped.split()
        try:
            idx = tokens.index("scripts/differential_parity.py")
        except ValueError:
            continue
        tail = tokens[idx + 1:]
        subcommand = None
        if tail and not tail[0].startswith("-"):
            subcommand = tail[0]
        options = sorted(set(re.findall(r"--[a-z][a-z0-9-]*", stripped)))
        specs.append({
            "line": stripped,
            "subcommand": subcommand,
            "options": options,
        })
    return specs


def _run(root: Path, argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        argv, cwd=str(root), capture_output=True, text=True, timeout=60,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def runner_cli_surface(root: Path = ROOT) -> dict[str, Any]:
    """Inspect the live differential runner's registered CLI surface."""
    script = str(root / RUNNER_REL)
    rc, help_text = _run(root, [sys.executable, script, "--help"])
    if rc != 0:
        return {"ok": False, "detail": f"--help exit {rc}", "subcommands": {},
                "top_options": []}
    match = re.search(r"\{([a-z0-9_,-]+)\}", help_text)
    subcommands = match.group(1).split(",") if match else []
    top_options = sorted(set(re.findall(r"--[a-z][a-z0-9-]*", help_text)))
    sub_table: dict[str, list[str]] = {}
    for sub in subcommands:
        sub_rc, sub_help = _run(root, [sys.executable, script, sub, "--help"])
        if sub_rc != 0:
            return {"ok": False, "detail": f"{sub} --help exit {sub_rc}",
                    "subcommands": sub_table, "top_options": top_options}
        sub_table[sub] = sorted(set(re.findall(r"--[a-z][a-z0-9-]*", sub_help)))
    version_rc, version_out = _run(root, [sys.executable, script, "--version"])
    return {
        "ok": True,
        "detail": "",
        "subcommands": sub_table,
        "top_options": top_options,
        "version_ok": version_rc == 0 and bool(version_out.strip()),
        "version_output": version_out.strip(),
    }


def evaluate(root: Path | None = None) -> tuple[int, dict[str, Any]]:
    root_path = Path(root or ROOT).resolve()
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "contract": {},
        "runner": {},
        "reference_inventory": {},
        "verdict": "BLOCKED",
        "blockers": [],
    }
    frozen = recover_frozen_text(root_path, FROZEN_INTERFACE_REL)
    if frozen is None:
        report["blockers"].append({
            "code": "FROZEN_DIFFERENTIAL_CONTRACT_UNAVAILABLE",
            "class": "operator_input",
            "detail": (
                f"{FROZEN_INTERFACE_REL} is absent and not retrievable from "
                f"{PRE_PURGE_REF}; recover the frozen v1 contract read-only"),
        })
        return 3, report
    text, source_label, digest = frozen
    specs = parse_contract_cli(text)
    report["contract"] = {
        "path": FROZEN_INTERFACE_REL,
        "source": source_label,
        "sha256": digest,
        "cli_specs": specs,
    }
    blockers: list[dict[str, Any]] = []
    if not specs:
        blockers.append({
            "code": "CLI_CONTRACT_EMPTY",
            "class": "code",
            "detail": "frozen interface CLI section contains no runner invocations",
        })

    surface = runner_cli_surface(root_path)
    report["runner"] = surface
    if not surface.get("ok"):
        blockers.append({
            "code": "RUNNER_CLI_INSPECTION_FAILED",
            "class": "code",
            "detail": str(surface.get("detail")),
        })
    else:
        if not surface.get("version_ok"):
            blockers.append({
                "code": "RUNNER_VERSION_COMMAND_FAILED",
                "class": "code",
                "detail": "--version did not return success output",
            })
        contract_subs = {s["subcommand"] for s in specs if s["subcommand"]}
        runner_subs = set(surface["subcommands"])
        for spec in specs:
            sub = spec["subcommand"]
            if sub is None:
                # Top-level invocation, e.g. ``--version``.
                missing = [o for o in spec["options"]
                           if o not in surface["top_options"]]
                if missing:
                    blockers.append({
                        "code": "CLI_CONTRACT_OPTION_MISSING",
                        "class": "code",
                        "detail": f"top-level missing options {missing} "
                                  f"for {spec['line']}",
                    })
                continue
            if sub not in runner_subs:
                blockers.append({
                    "code": "CLI_CONTRACT_COMMAND_MISSING",
                    "class": "code",
                    "detail": f"contract subcommand {sub!r} is not registered",
                })
                continue
            missing = [o for o in spec["options"]
                       if o not in surface["subcommands"].get(sub, [])]
            if missing:
                blockers.append({
                    "code": "CLI_CONTRACT_OPTION_MISSING",
                    "class": "code",
                    "detail": f"subcommand {sub!r} missing options {missing}",
                })
        extra = sorted(runner_subs - contract_subs)
        readme = recover_frozen_text(root_path, FROZEN_README_REL)
        readme_text = readme[0] if readme else ""
        extra_documented: list[dict[str, str]] = []
        for name in extra:
            if re.search(rf"\b{re.escape(name)}\b", readme_text):
                extra_documented.append({
                    "command": name,
                    "reason": (
                        f"documented in read-only {FROZEN_README_REL} "
                        f"(not part of the frozen v1 CLI command list)"),
                })
            else:
                blockers.append({
                    "code": "CLI_CONTRACT_UNACCOUNTED_COMMAND",
                    "class": "code",
                    "detail": f"runner registers unaccounted subcommand {name!r}",
                })
        surface["contract_subcommands"] = sorted(contract_subs)
        surface["extra_documented"] = extra_documented

    # --- reference CLI inventory diff -------------------------------------
    inv_path = root_path / PARITY_INVENTORY_REL
    if not inv_path.is_file():
        report["blockers"] = blockers + [{
            "code": "REFERENCE_PARITY_INVENTORY_ABSENT",
            "class": "operator_input",
            "detail": f"{PARITY_INVENTORY_REL} is absent; generate it from the "
                      "read-only reference snapshot with scripts/parity_inventory.py",
        }]
        report["verdict"] = "BLOCKED"
        return 3, report
    try:
        inv = json.loads(inv_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        blockers.append({
            "code": "REFERENCE_PARITY_INVENTORY_INVALID",
            "class": "code",
            "detail": f"{PARITY_INVENTORY_REL} cannot be parsed: {type(exc).__name__}",
        })
        inv = {}
    rows = inv.get("rows") if isinstance(inv, dict) else None
    rows = rows if isinstance(rows, list) else []
    ref = [r for r in rows if isinstance(r, dict)
           and r.get("surface") == "cli" and r.get("side") == "reference"]
    generated_ref = str((inv.get("generated_from") or {}).get("reference", "")) \
        if isinstance(inv, dict) else ""
    sha_match = re.search(r"@\s*([0-9a-f]{40})\b", generated_ref)
    reference_commit = sha_match.group(1) if sha_match else ""
    expected_rev = _frozen_target_rev(root_path)
    if not ref:
        blockers.append({
            "code": "REFERENCE_CLI_INVENTORY_EMPTY",
            "class": "code",
            "detail": "parity inventory has no reference CLI rows",
        })
    if reference_commit != expected_rev:
        blockers.append({
            "code": "REFERENCE_CLI_REVISION_MISMATCH",
            "class": "code",
            "detail": f"inventory reference commit {reference_commit or 'unknown'} "
                      f"!= frozen target {expected_rev}",
        })
    counts = {"total": len(ref), "ported": 0, "gated": 0, "missing": 0}
    missing: list[str] = []
    gated: list[dict[str, str]] = []
    bad: list[str] = []
    seen: set[str] = set()
    for row in ref:
        rid = str(row.get("id") or "")
        cls = str(row.get("classification") or "")
        if not rid or rid in seen:
            bad.append(f"duplicate/empty reference CLI id {rid!r}")
            continue
        seen.add(rid)
        counterpart = str(row.get("qubit_counterpart") or "")
        if cls == "PORTED":
            counts["ported"] += 1
            if not counterpart:
                bad.append(f"{rid}: PORTED without counterpart")
        elif cls == "GATED":
            counts["gated"] += 1
            code_match = re.search(r"typed refusal\s+([A-Z0-9_]+)",
                                   counterpart)
            if code_match is None:
                bad.append(f"{rid}: GATED without exact typed refusal code")
            else:
                gated.append({"id": rid, "code": code_match.group(1),
                              "counterpart": counterpart})
        elif cls == "MISSING":
            counts["missing"] += 1
            missing.append(rid)
        else:
            bad.append(f"{rid}: unknown classification {cls!r}")
    if missing:
        blockers.append({
            "code": "REFERENCE_CLI_MISSING_COMMANDS",
            "class": "code",
            "detail": f"{len(missing)} reference CLI command(s) have no Qubit "
                      f"counterpart: {', '.join(missing[:20])}",
        })
    for problem in bad:
        blockers.append({
            "code": "REFERENCE_CLI_ROW_INVALID",
            "class": "code",
            "detail": problem,
        })
    report["reference_inventory"] = {
        "path": PARITY_INVENTORY_REL,
        "generated_reference": generated_ref,
        "reference_commit": reference_commit,
        "expected_commit": expected_rev,
        "counts": counts,
        "missing": missing,
        "gated": gated,
    }
    report["blockers"] = blockers
    if blockers:
        report["verdict"] = "FAIL"
        return 1, report
    report["verdict"] = "PASS"
    return 0, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true",
                        help="print the deterministic JSON report")
    args = parser.parse_args(argv)
    code, report = evaluate()
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"cli contract coverage: {report['verdict']}")
        for blocker in report.get("blockers", []):
            print(f"  - {blocker['code']}: {blocker['detail']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
