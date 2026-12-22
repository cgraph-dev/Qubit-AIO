#!/usr/bin/env python3
"""Recovered 18-gate release harness with honest scoped evidence.

The pre-reset ``QUBIT_FINAL_VERIFICATION_AND_RELEASE_GATE_2026-09-21.md``
contract was purged in ``c67424f29``.  This script recovers the gate
definitions in memory (archived files are never read or recreated), maps each
gate to current concrete commands/artifacts/owners, runs safe hermetic checks
by default, and reports ``PASS`` / ``FAIL`` / ``BLOCKED`` / ``NOT_RUN`` without
weakening a gate or turning a partial check into a pass.

Recovery command (read-only, recorded only; never run by this script)::

    git show c67424f29^:docs/archive/2026-09-22-pre-reset/QUBIT_FINAL_VERIFICATION_AND_RELEASE_GATE_2026-09-21.md

Usage::

    python scripts/release_gate_18.py --plan --json
    python scripts/release_gate_18.py --json --out /tmp/release-gate-18.json
    python scripts/release_gate_18.py --only 11,14 --json
    python scripts/release_gate_18.py --include-expensive --json

Exit codes: 0 report produced, 2 usage/IO. No live service mutation, restart,
publish or network call is made by the harness.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

REPO = Path(__file__).resolve().parent.parent

SCHEMA = "qubit-release-gate-18/1"
CONTRACT_SOURCE = (
    "QUBIT_FINAL_VERIFICATION_AND_RELEASE_GATE_2026-09-21.md "
    "(pre-reset; historical-only, recovered read-only)"
)
CONTRACT_RECOVERY = (
    "git show c67424f29^:docs/archive/2026-09-22-pre-reset/"
    "QUBIT_FINAL_VERIFICATION_AND_RELEASE_GATE_2026-09-21.md"
)
FROZEN_PRE_PURGE_REF = "c67424f29^"
HERMES_CONTRACT_PIN = "69948c005791d4d0e51670ca015238c2c7663749"
GATE_STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_RUN")
VERDICTS = ("VERIFIED", "CODE_READY_OPERATOR_ACTIONS_REMAIN", "NOT_READY")
AUTOMATION_CLASSES = (
    "code_automatable",
    "code_automatable_with_operator_input",
    "operator_live",
    "owner_process",
)
OPERATOR_ACTION_CLASSES = frozenset({
    "operator_input", "operator_live", "owner_process",
})
DEFAULT_TIMEOUT = 120


@dataclasses.dataclass(frozen=True)
class CheckSpec:
    id: str
    kind: str
    required: bool = True
    command: tuple[str, ...] = ()
    scope: str = ""
    timeout: int = DEFAULT_TIMEOUT
    blocker_code: str = ""
    blocker_class: str = "code"
    blocker_detail: str = ""
    owner_action: str = ""
    requires: tuple[str, ...] = ()
    blocker_patterns: tuple[tuple[str, str, str, str], ...] = ()
    generator: tuple[str, ...] = ()
    artifact: str = ""
    artifact_kind: str = ""


@dataclasses.dataclass(frozen=True)
class GateSpec:
    id: int
    slug: str
    title: str
    automation: str
    owner: str
    proves: str
    pass_criteria: str
    commands: tuple[str, ...]
    artifacts: tuple[str, ...]
    checks: tuple[CheckSpec, ...]
    notes: str = ""


@dataclasses.dataclass
class CommandResult:
    returncode: int
    output: str


def bcs(
    id: str,
    kind: str,
    *,
    required: bool = True,
    command: Sequence[str] = (),
    scope: str = "",
    timeout: int = DEFAULT_TIMEOUT,
    blocker_code: str = "",
    blocker_class: str = "code",
    blocker_detail: str = "",
    owner_action: str = "",
    requires: Sequence[str] = (),
    blocker_patterns: Sequence[tuple[str, str, str, str]] = (),
    generator: Sequence[str] = (),
    artifact: str = "",
    artifact_kind: str = "",
) -> CheckSpec:
    return CheckSpec(
        id=id,
        kind=kind,
        required=required,
        command=tuple(command),
        scope=scope,
        timeout=timeout,
        blocker_code=blocker_code,
        blocker_class=blocker_class,
        blocker_detail=blocker_detail,
        owner_action=owner_action,
        requires=tuple(requires),
        blocker_patterns=tuple(blocker_patterns),
        generator=tuple(generator),
        artifact=artifact,
        artifact_kind=artifact_kind,
    )


def pytest_cmd(*paths: str) -> tuple[str, ...]:
    return (
        "python", "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "--basetemp", "{tmp}/pytest", *paths,
    )


def pinned_blocker_pattern() -> tuple[tuple[str, str, str, str], ...]:
    return ((
        r"pin not found",
        "PINNED_UPSTREAM_TREE_UNAVAILABLE",
        "operator_input",
        "pinned Hermes/OpenClaw upstream clones matching the provenance pins are unavailable",
    ),)


def catalog() -> tuple[GateSpec, ...]:
    return (
        GateSpec(
            1,
            "differential_parity",
            "Direct comparison against pinned AND latest upstream source",
            "code_automatable_with_operator_input",
            "Owner/operator supplies pinned + latest upstream trees, pinned byte manifest and read-only contract recovery.",
            "Qubit's claimed behavior matches both the contractual pinned upstream trees and the latest available upstream source, with every divergence dispositioned.",
            "Every contract row is IMPLEMENTED, SAFE_EQUIVALENT, or OPERATOR_ONLY; zero OPEN rows; any pinned-vs-latest delta enumerated and dispositioned; raw logs retained.",
            (
                "python scripts/differential_parity.py self-check",
                "python scripts/differential_parity.py inventory && python scripts/differential_parity.py run && python scripts/differential_parity.py verify <report>",
                "python scripts/tri_surface_parity.py",
            ),
            (
                "docs/differential/INTERFACE.md (absent; recover read-only with git show; do not recreate)",
                "docs/differential/byte_manifest/hermes/HERMES_BYTE_MANIFEST.json",
                "tests/fixtures/differential/",
                "raw differential logs and comparison JSON",
            ),
            (
                bcs(
                    "differential_self_check",
                    "safe",
                    required=False,
                    command=("python", "scripts/differential_parity.py", "self-check"),
                    timeout=60,
                    scope="runner defaults, committed seed schema and determinism only; not a full comparison",
                ),
                bcs(
                    "tri_surface_canonical_identity",
                    "safe",
                    required=False,
                    command=("python", "scripts/tri_surface_parity.py"),
                    timeout=60,
                    scope="canonical CLI/dashboard/voice identity battery; not the Gate 1 upstream comparison",
                ),
                bcs(
                    "differential_contract_present",
                    "frozen_prerequisite",
                    requires=("docs/differential/INTERFACE.md",),
                    artifact_kind="differential_contract",
                    blocker_code="DIFFERENTIAL_CONTRACT_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="frozen differential contract is absent from the tree and not retrievable read-only from c67424f29^; recover it read-only without recreating archived files",
                    owner_action="recover the frozen differential contract read-only (git show c67424f29^:docs/differential/INTERFACE.md); schema changes require owner sign-off",
                ),
                bcs(
                    "differential_byte_manifest_present",
                    "frozen_prerequisite",
                    requires=("docs/differential/byte_manifest/hermes/HERMES_BYTE_MANIFEST.json",),
                    artifact_kind="byte_manifest",
                    blocker_code="DIFFERENTIAL_BYTE_MANIFEST_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="canonical pinned upstream byte manifest is absent from the tree and not retrievable read-only from c67424f29^; it can also be regenerated from the pinned source with scripts/hermes_byte_manifest.py",
                    owner_action="supply/regenerate the pinned upstream byte manifest and set QUBIT_DIFFERENTIAL_BYTE_MANIFEST for the full comparison",
                ),
                bcs(
                    "differential_full_comparison",
                    "operator",
                    blocker_code="DIFFERENTIAL_FULL_COMPARISON_NOT_RUN",
                    blocker_class="operator_input",
                    blocker_detail="full comparison against pinned AND latest upstream trees has not been executed; the frozen contract and byte manifest are validated read-only, but the full analyst inventory and raw comparison logs are still operator-supplied inputs",
                    owner_action="run scripts/differential_parity.py inventory/run/verify against pinned and latest upstream trees with the frozen contract (recovered read-only) and regenerated byte manifest, and retain raw logs/JSON",
                ),
            ),
        ),
        GateSpec(
            2,
            "provenance_manifests",
            "Exact source/path/provenance manifests",
            "code_automatable_with_operator_input",
            "Operator supplies pinned upstream clones matching the recorded commits; owner retains license provenance.",
            "Every upstream-derived file, adaptation, and vendor tree is recorded with exact upstream repository, commit, source path, license, and local changes.",
            "Every derived path has an exact commit plus source path and a license entry; no unrecorded copy; divergence from a manifest is a failure.",
            (
                "python scripts/source_inventory.py --check",
                "python scripts/hermes_vendor_manifest.py --check --finish-line-check",
                "python scripts/validate_dependency_ledger.py --json",
                "python -m pytest -q tests/test_source_inventory.py",
            ),
            (
                "docs/generated/QUBIT_SOURCE_INVENTORY.json",
                "docs/generated/QUBIT_HERMES_VENDOR_MANIFEST.json",
                "docs/generated/HERMES_SOURCE_COMPARISON.json",
                "docs/generated/HERMES_SOURCE_COMPARISON_FINISH_LINE.json",
                "docs/generated/QUBIT_HERMES_FINISH_LINE_PROVENANCE.json",
                "docs/generated/QUBIT_SOURCE_OMISSIONS.md",
                "THIRD_PARTY_NOTICES.md",
                "docs/QUBIT-OFFICE-DEPENDENCY-LOCK.json",
            ),
            (
                bcs(
                    "source_inventory_check",
                    "safe",
                    command=("python", "scripts/source_inventory.py", "--check"),
                    timeout=180,
                    scope="regenerates the source inventory in memory and diffs committed artifacts",
                    blocker_patterns=pinned_blocker_pattern(),
                    owner_action="supply pinned upstream clones matching the provenance commits and rerun manifest checks",
                ),
                bcs(
                    "hermes_vendor_manifest_check",
                    "safe",
                    command=("python", "scripts/hermes_vendor_manifest.py", "--check"),
                    timeout=300,
                    scope="regenerates per-file vendor provenance in memory and diffs committed manifests",
                    blocker_patterns=pinned_blocker_pattern(),
                    owner_action="supply pinned upstream clones matching the provenance commits and rerun manifest checks",
                ),
                bcs(
                    "dependency_ledger_check",
                    "safe",
                    required=False,
                    command=("python", "scripts/validate_dependency_ledger.py", "--json"),
                    timeout=60,
                    scope="Office approved dependency lock only; not full source/vendor provenance",
                ),
                bcs(
                    "source_inventory_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd("tests/test_source_inventory.py"),
                    timeout=90,
                    scope="committed inventory shape/determinism tests; not the pinned-tree manifest check",
                ),
            ),
        ),
        GateSpec(
            3,
            "capability_inventory",
            "Complete capability inventory",
            "code_automatable_with_operator_input",
            "Operator supplies reference/pinned ledgers where required; owner dispositions any OPEN row.",
            "The full capability surface is inventoried and every entry is dispositioned.",
            "Every capability row is IMPLEMENTED, SAFE_EQUIVALENT, OPERATOR_ONLY, or OPEN; counts reconcile; any OPEN row bars VERIFIED.",
            (
                "python scripts/gap_ledger.py --require-all --json",
                "python scripts/parity_ledger.py --check",
                "python scripts/audit_capability_gaps.py",
                "python scripts/rebuild_ledger_hermes.py --check",
                "python scripts/rebuild_ledger_openclaw.py --check",
                "python scripts/rebuild_ledger_qubit.py --check",
            ),
            (
                "docs/generated/QUBIT_GAP_LEDGER.hermes.json",
                "docs/generated/QUBIT_GAP_LEDGER.openclaw.json",
                "docs/generated/QUBIT_GAP_LEDGER.qubit.json",
                "docs/generated/QUBIT_SOURCE_INVENTORY.json",
                "docs/generated/parity_inventory.json",
                "docs/PARITY_LEDGER.json",
                "docs/PARITY_STATUS.md",
                "docs/HERMES_LATEST_GAP_CLOSURE.md",
            ),
            (
                bcs(
                    "gap_ledger_required",
                    "safe",
                    command=("python", "scripts/gap_ledger.py", "--require-all", "--json"),
                    timeout=60,
                    scope="validates, merges and reconciles the three per-surface capability ledgers",
                    blocker_patterns=((
                        r"missing required sections",
                        "CAPABILITY_LEDGER_SECTIONS_MISSING",
                        "code",
                        "docs/generated/QUBIT_GAP_LEDGER.{hermes,openclaw,qubit}.json are absent; regenerate and reconcile the three ledgers",
                    ),),
                ),
                bcs(
                    "reference_inventory_prerequisite",
                    "prerequisite",
                    requires=("docs/generated/parity_inventory.json",),
                    blocker_code="REFERENCE_PARITY_INVENTORY_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="docs/generated/parity_inventory.json is absent; Qubit-control fallback does not cover the reference capability surface",
                    owner_action="supply the read-only reference install and generate the full parity inventory",
                ),
            ),
        ),
        GateSpec(
            4,
            "cli_coverage",
            "Full CLI coverage",
            "code_automatable_with_operator_input",
            "Operator supplies the frozen contractual CLI set and read-only reference CLI; owner signs any divergence.",
            "Every contractual CLI command and subcommand is registered and behaviorally covered.",
            "Registered commands equal the contractual set; zero unaccounted commands; each command passing or dispositioned with exact reason.",
            (
                "python scripts/cli_contract_coverage.py --json",
                "python scripts/parity_inventory.py --check",
                "python -m pytest -q tests/test_cli_family_parity8u.py tests/test_cli_family_parity9u.py tests/test_cli_parity_wave1.py",
            ),
            (
                "docs/differential/INTERFACE.md (absent; frozen contractual surface)",
                "docs/generated/parity_inventory.json",
                "CLI inventory diff and coverage test logs",
            ),
            (
                bcs(
                    "cli_family_supporting_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd("tests/test_cli_family_parity8u.py"),
                    timeout=90,
                    scope="CLI family/voice parity tests only; not a registered-vs-contract diff",
                ),
                bcs(
                    "cli_contract_present",
                    "frozen_prerequisite",
                    requires=("docs/differential/INTERFACE.md",),
                    artifact_kind="differential_contract",
                    blocker_code="CLI_CONTRACT_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="contractual CLI set frozen in the purged differential interface is absent from the tree and not retrievable read-only from c67424f29^; recover read-only without inventing commands",
                    owner_action="recover the frozen differential interface read-only (git show c67424f29^:docs/differential/INTERFACE.md) and supply the read-only reference CLI oracle",
                ),
                bcs(
                    "cli_full_coverage_diff",
                    "safe",
                    command=("python", "scripts/cli_contract_coverage.py", "--json"),
                    timeout=120,
                    scope="recovers the frozen differential interface read-only, verifies its CLI contract against scripts/differential_parity.py, and diffs every reference CLI row in docs/generated/parity_inventory.json (zero MISSING; typed refusals named)",
                    blocker_patterns=(
                        (
                            r"FROZEN_DIFFERENTIAL_CONTRACT_UNAVAILABLE",
                            "CLI_CONTRACT_ABSENT",
                            "operator_input",
                            "frozen differential interface cannot be recovered read-only from c67424f29^",
                        ),
                        (
                            r"REFERENCE_PARITY_INVENTORY_ABSENT",
                            "REFERENCE_PARITY_INVENTORY_ABSENT",
                            "operator_input",
                            "docs/generated/parity_inventory.json is absent; generate it from the read-only reference oracle",
                        ),
                    ),
                    owner_action="generate docs/generated/parity_inventory.json from the read-only reference oracle, keep every reference CLI row dispositioned, and recover the frozen interface read-only if absent",
                ),
            ),
        ),
        GateSpec(
            5,
            "dashboard_control_coverage",
            "Full dashboard/control coverage",
            "operator_live",
            "The complete dashboard control sweep runs against an isolated scratch dashboard (or operator live target) and Gate 17 is the complete Playwright control sweep.",
            "Every contractual dashboard control is present and wired.",
            "Every control claimed IMPLEMENTED is exercised through the browser and passes; unwired controls are OPEN and bar VERIFIED.",
            (
                "python scripts/page_coverage.py --check",
                "python scripts/controls_e2e_audit.py --scratch --out docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                "python scripts/controls_e2e_audit.py --verify-full --out docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                "scripts/dashboard_control_inventory.cjs (static control inventory helper)",
            ),
            (
                "docs/generated/QUBIT_PAGE_COVERAGE_2026-09-21.json",
                "docs/generated/QUBIT_OPENCLAW_UPGRADE_MANIFEST.json",
                "docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                "docs/OPEN_THREADS.md",
            ),
            (
                bcs(
                    "controls_e2e_artifact",
                    "artifact",
                    artifact="docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                    artifact_kind="controls_e2e",
                ),
                bcs(
                    "page_coverage_artifact_prerequisite",
                    "prerequisite",
                    requires=("docs/generated/QUBIT_OPENCLAW_UPGRADE_MANIFEST.json",),
                    blocker_code="OPENCLAW_UPGRADE_MANIFEST_ABSENT",
                    blocker_class="code",
                    blocker_detail="docs/generated/QUBIT_OPENCLAW_UPGRADE_MANIFEST.json is absent; page_coverage.py --check fails closed and active generators must not read docs/archive",
                ),
                bcs(
                    "page_coverage_check",
                    "safe",
                    command=("python", "scripts/page_coverage.py", "--check"),
                    blocker_code="PAGE_COVERAGE_DRIFT",
                    blocker_class="code",
                    blocker_detail="page_coverage.py --check failed or the generated page-coverage artifact is absent/stale",
                    blocker_patterns=((
                        r"check FAILED|is absent|differs from regenerated",
                        "PAGE_COVERAGE_DRIFT", "code",
                        "page_coverage.py --check failed; regenerate the source coverage artifact",
                    ),),
                ),
                bcs(
                    "full_dashboard_control_coverage_evidence",
                    "safe",
                    command=("python", "scripts/controls_e2e_audit.py",
                             "--verify-full", "--out",
                             "docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json"),
                    blocker_code="LIVE_DASHBOARD_CONTROL_COVERAGE_NOT_RUN",
                    blocker_class="operator_live",
                    blocker_detail="stored controls artifact is not a complete browser-exercised full sweep",
                    blocker_patterns=((
                        r"FAIL:",
                        "LIVE_DASHBOARD_CONTROL_COVERAGE_NOT_RUN",
                        "operator_live",
                        "stored controls artifact is not a complete browser-exercised full sweep",
                    ),),
                    owner_action="run the complete browser sweep (scripts/controls_e2e_audit.py --scratch or against a live dashboard) and store the full-pass artifact",
                ),
            ),
        ),
        GateSpec(
            6,
            "voice_coverage",
            "Full voice coverage",
            "operator_live",
            "Operator runs supported STT/TTS/realtime providers on live hardware/credentials; reference dashboard supplies the behavioral oracle.",
            "Every contractual voice path works across the supported STT/TTS/realtime matrix.",
            "Each supported voice configuration has a passing result or a named operator prerequisite; untested configuration is OPEN.",
            (
                "python scripts/voice_inventory_coverage.py --check",
                "python scripts/parity_oracle_e2e.py --json",
                "python scripts/audio_qualify.py --all --live",
                "python -m pytest -q tests/test_voice_inventory_coverage.py",
            ),
            (
                "docs/VOICE-BRIDGE-AUDIT.md",
                "docs/generated/voice_coverage.json",
                "docs/generated/parity_inventory.json",
                "live voice provider/matrix logs",
            ),
            (
                bcs(
                    "voice_coverage_check",
                    "safe",
                    required=False,
                    command=("python", "scripts/voice_inventory_coverage.py", "--check"),
                    timeout=60,
                    scope="Qubit-control registry coverage fallback only (source_present=false when reference inventory is absent); not live STT/TTS proof",
                ),
                bcs(
                    "voice_coverage_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd("tests/test_voice_inventory_coverage.py"),
                    timeout=60,
                    scope="registry coverage report tests only",
                ),
                bcs(
                    "reference_parity_inventory_prerequisite",
                    "prerequisite",
                    requires=("docs/generated/parity_inventory.json",),
                    blocker_code="REFERENCE_PARITY_INVENTORY_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="docs/generated/parity_inventory.json is absent; Qubit-control fallback is not reference-row voice coverage",
                    owner_action="supply the read-only reference install and generate the full parity inventory",
                ),
                bcs(
                    "live_voice_matrix",
                    "live",
                    blocker_code="LIVE_VOICE_MATRIX_NOT_RUN",
                    blocker_class="operator_live",
                    blocker_detail="live STT/TTS/realtime matrix across supported configurations has not been run",
                    owner_action="run supported STT/TTS/realtime configurations on the live voice path with audio devices/credentials and retain logs; static coverage is not a pass",
                ),
            ),
        ),
        GateSpec(
            7,
            "chat_terminal",
            "/chat terminal verification",
            "operator_live",
            "Operator runs a real-provider /chat session on the live dashboard; a mock-only/HTTP-shell run does not pass.",
            "The terminal chat surface works end-to-end against a real provider.",
            "A live provider session produces a correct response with no fallback/mock; mock-only runs do not pass.",
            (
                "python -m pytest -q tests/test_chat_terminal_parity9u.py",
                "python scripts/hermes_latest_parity_e2e.py --base http://127.0.0.1:8890 --browser auto --json",
                "(operator) live /chat real-provider session log",
            ),
            ("raw /chat real-provider E2E log", "docs/HERMES_LATEST_GAP_CLOSURE.md"),
            (
                bcs(
                    "chat_terminal_supporting_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd("tests/test_chat_terminal_parity9u.py"),
                    timeout=90,
                    scope="served-shell/parity tests only; not a real-provider session",
                ),
                bcs(
                    "live_chat_real_provider",
                    "live",
                    blocker_code="LIVE_REAL_PROVIDER_CHAT_E2E_NOT_RUN",
                    blocker_class="operator_live",
                    blocker_detail="live /chat real-provider E2E has not been run; mock/HTTP-shell checks do not pass Gate 7",
                    owner_action="open /chat on the live :8890 dashboard, run a real-provider session with no mock/fallback, and retain the raw log/trace",
                ),
            ),
        ),
        GateSpec(
            8,
            "qubitchat_brain4_voice",
            "/qubit-chat Brain4 voice verification",
            "operator_live",
            "Operator runs real speech-in/speech-out through Brain4 on live /qubit-chat with audio hardware and provider configuration.",
            "The /qubit-chat voice surface works through the Brain4 voice path.",
            "Real speech-in/speech-out through Brain4 completes; any escalation path is exercised and logged.",
            (
                "python -m pytest -q tests/test_chat_voice_e2e9u.py tests/test_qubitchat_parity_audit9u.py",
                "(operator) live /qubit-chat Brain4 voice run log",
            ),
            ("raw /qubit-chat Brain4 voice run log", "docs/VOICE-BRIDGE-AUDIT.md"),
            (
                bcs(
                    "qubitchat_voice_supporting_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd("tests/test_qubitchat_parity_audit9u.py"),
                    timeout=60,
                    scope="audit/audit-guard tests only; not live speech-in/speech-out",
                ),
                bcs(
                    "live_qubitchat_brain4_voice",
                    "live",
                    blocker_code="LIVE_QUBITCHAT_BRAIN4_VOICE_E2E_NOT_RUN",
                    blocker_class="operator_live",
                    blocker_detail="live /qubit-chat Brain4 speech-in/speech-out verification has not been run",
                    owner_action="run real speech-in/speech-out through Brain4 on live /qubit-chat with audio devices/providers, exercise any escalation path, and retain the log",
                ),
            ),
        ),
        GateSpec(
            9,
            "model_switching",
            "Local/API model switching",
            "operator_live",
            "Operator runs runtime local/API provider switches on the live backend with configured providers/credentials.",
            "The model backend can switch between local and API providers at runtime.",
            "Each supported provider-pair switch completes and a subsequent request is served by the newly selected backend with no stale backend use.",
            (
                "python -m pytest -q tests/test_model_select_gate9u.py",
                "(operator) live provider switching matrix log",
            ),
            ("raw switching E2E log covering each provider pair",),
            (
                bcs(
                    "model_select_supporting_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd("tests/test_model_select_gate9u.py"),
                    timeout=60,
                    scope="model-selection gate tests only; not runtime provider switching",
                ),
                bcs(
                    "live_model_switch_matrix",
                    "live",
                    blocker_code="LIVE_MODEL_SWITCH_PROVIDER_MATRIX_NOT_RUN",
                    blocker_class="operator_live",
                    blocker_detail="runtime local/API provider switch matrix has not been run",
                    owner_action="switch each supported local/API provider pair at runtime on the live backend and prove a subsequent request is served by the newly selected backend; retain the log",
                ),
            ),
        ),
        GateSpec(
            10,
            "stt_tts_realtime_switching",
            "STT/TTS/realtime switching",
            "operator_live",
            "Operator runs live STT/TTS/realtime component switches with audio hardware and provider configuration.",
            "Speech components can switch STT, TTS, and realtime modes at runtime.",
            "Each supported switch completes and audio output matches the selected configuration.",
            (
                "python -m pytest -q tests/test_speech_realtime_profiles.py",
                "python scripts/audio_qualify.py --all --live (requires VOICE_BRIDGE_QUALIFY=1)",
                "(operator) live STT/TTS/realtime switching matrix log",
            ),
            ("docs/VOICE-BRIDGE-AUDIT.md", "raw STT/TTS/realtime switching matrix log"),
            (
                bcs(
                    "speech_profiles_supporting_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd("tests/test_speech_realtime_profiles.py"),
                    timeout=60,
                    scope="speech profile registry tests only; not runtime component switching or audio verification",
                ),
                bcs(
                    "live_stt_tts_realtime_switch_matrix",
                    "live",
                    blocker_code="LIVE_STT_TTS_REALTIME_SWITCH_MATRIX_NOT_RUN",
                    blocker_class="operator_live",
                    blocker_detail="live STT/TTS/realtime switching matrix has not been run",
                    owner_action="switch STT, TTS and realtime modes at runtime across the supported matrix and verify audio output matches the selected configuration; retain the log",
                ),
            ),
        ),
        GateSpec(
            11,
            "migration_rollback",
            "Migration and rollback",
            "code_automatable",
            "Code/test harness (hermetic throwaway state); operator supplies any live legacy home only for a separate live drill.",
            "Migration from the prior state succeeds and rollback restores the prior state.",
            "Forward migration succeeds; rollback restores prior behavior; both are reproduced from a clean starting state.",
            ("bash scripts/migration_rehearsal.sh", "python scripts/rollback_drill.py --json"),
            (
                "docs/MIGRATION.md",
                "migration/upgrade/rollback/uninstall rehearsal log",
                "feature-flag rollback drill JSON",
            ),
            (
                bcs(
                    "migration_rehearsal",
                    "safe",
                    command=("bash", "scripts/migration_rehearsal.sh"),
                    timeout=120,
                    scope="hermetic migrate -> upgrade -> rollback -> uninstall rehearsal in a throwaway /tmp tree",
                ),
                bcs(
                    "rollback_drill",
                    "safe",
                    command=("python", "scripts/rollback_drill.py", "--json"),
                    timeout=120,
                    scope="hermetic feature-flag flip/rollback and user-state preservation drill",
                ),
            ),
        ),
        GateSpec(
            12,
            "packaging_clean_install",
            "Packaging and clean install",
            "code_automatable",
            "Automatable in a clean build environment with dashboard bundle, wheel builder and dependency network; operator/host supplies prerequisites; Windows/macOS execution remains manual.",
            "The packaged artifact installs and runs in a clean environment.",
            "Clean install completes; installed entry points start and serve; building from a dirty tree without a clean-install run does not pass.",
            (
                "python scripts/clean_install_rehearsal.py --check",
                "python scripts/clean_install_check.sh --require-network",
                "python scripts/release_qualify.py --build --install --reproduce --unsigned-ok --out <dir>",
                "python scripts/artifact_install_e2e.py --build --require-network --require-clean --json",
                "python scripts/verify_fresh_install.py --build --require-clean --require-network --json",
            ),
            (
                "frontend/qubit-dist/index.html (built dashboard bundle)",
                "built wheel/sdist artifacts",
                "clean-install log from a throwaway venv/HOME",
                "docs/V0.0.6-RELEASE-CHECKLIST.md",
            ),
            (
                bcs(
                    "packaging_engine_tests",
                    "safe",
                    required=False,
                    command=pytest_cmd(
                        "tests/test_artifact_install_e2e.py",
                        "tests/test_clean_install_isolation.py",
                    ),
                    timeout=90,
                    scope="packaging engine/isolation contract tests only; not a clean install",
                ),
                bcs(
                    "clean_install_preflight",
                    "safe",
                    command=("python", "scripts/clean_install_rehearsal.py", "--check"),
                    timeout=60,
                    scope="hermetic packaging precondition and isolation-plan check; not an install",
                    blocker_patterns=(
                        (
                            r"dashboard bundle .*absent",
                            "DASHBOARD_BUNDLE_ABSENT",
                            "operator_input",
                            "frontend/qubit-dist/index.html is absent; build it with scripts/build_dashboard.sh before clean-install rehearsal",
                        ),
                        (
                            r"\bDEGRADED\b",
                            "PACKAGING_PREREQUISITE_DEGRADED",
                            "operator_input",
                            "clean-install rehearsal reports a DEGRADED prerequisite",
                        ),
                    ),
                    owner_action="build the dashboard bundle and run the clean-install rehearsal in a fresh environment with network/build prerequisites",
                ),
                bcs(
                    "clean_install_real",
                    "expensive",
                    requires=("frontend/qubit-dist/index.html",),
                    command=(
                        "python",
                        "scripts/artifact_install_e2e.py",
                        "--build",
                        "--require-network",
                        "--require-clean",
                        "--json",
                        "--report",
                        "{tmp}/artifact-install-e2e.json",
                    ),
                    timeout=1200,
                    blocker_code="DASHBOARD_BUNDLE_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="frontend/qubit-dist/index.html is absent; full clean-install artifact E2E requires a built dashboard bundle and network/dependency prerequisites",
                    owner_action="build frontend/qubit-dist and run artifact_install_e2e.py from a clean commit in a throwaway venv/HOME with network",
                    scope="builds the wheel and installs/starts it in a throwaway venv/HOME",
                ),
            ),
            notes="Windows/macOS execution and signed artifacts remain manual per docs/V0.0.6-RELEASE-CHECKLIST.md; unsigned policy is explicit (--unsigned-ok).",
        ),
        GateSpec(
            13,
            "security_secret_scan",
            "Security and secret scanning",
            "code_automatable",
            "Code/test scanners for source tree and release artifacts; operator supplies the built artifact for artifact-content scanning.",
            "No secrets or credentials are present in source or artifacts.",
            "Zero real secrets; every scan hit is proven to be a false positive with cited evidence.",
            (
                "python scripts/release_qualify.py --static --json --out <dir>",
                "python scripts/security_matrix.py --json",
                "python scripts/release_qualify.py --build --unsigned-ok --out <dir>",
            ),
            (
                "release_qualify static report (provenance, dependency/SBOM, secret + machine-path scans)",
                "security_matrix JSON (OWASP ASI + MCP denial tests)",
                "artifact member content scan log",
            ),
            (
                bcs(
                    "release_qualify_static",
                    "safe",
                    command=("python", "scripts/release_qualify.py", "--static", "--json", "--out", "{tmp}/release-qualify"),
                    timeout=180,
                    scope="hermetic static release checks: provenance, dependency/SBOM, secret + machine-path scans over the checkout tree",
                ),
                bcs(
                    "security_matrix",
                    "safe",
                    command=("python", "scripts/security_matrix.py", "--json"),
                    timeout=180,
                    scope="OWASP Agentic Top 10 + MCP security denial matrix",
                ),
                bcs(
                    "artifact_secret_scan",
                    "blocker",
                    blocker_code="RELEASE_ARTIFACT_SECRET_SCAN_NOT_RUN",
                    blocker_class="code",
                    blocker_detail="release_qualify --static scans the source tree (vendored runtime exempt); built wheel/sdist artifact_content_scan has not run",
                    owner_action="after building the release artifact (Gate 12), run release_qualify --build (or artifact_install_e2e on the wheel) and retain artifact secret/machine-path scan evidence",
                ),
            ),
        ),
        GateSpec(
            14,
            "branding_scan",
            "Branding scan",
            "code_automatable",
            "Code/test scanners; owner maintains the documented allowlist in docs/BRAND.md.",
            "No unintended legacy or third-party branding remains on the public surface.",
            "Every residual legacy string is on the allowlist (runtime strings, desktop app, and vendor trees included); unallowlisted leakage is a failure.",
            (
                "python scripts/qubit_public_surface_scan.py --json",
                "python scripts/check_qoffice_brand.py",
                "python -m pytest -q tests/test_branding_runtime_surfaces8u.py",
                "python scripts/check_brand_half_rename.py (slow writer/reader guard)",
            ),
            (
                "docs/BRAND.md",
                "docs/REBRAND_INVENTORY.md",
                "docs/QOFFICE-REBRAND-INVENTORY.md",
                "public surface scan JSON report",
            ),
            (
                bcs(
                    "public_surface_scan",
                    "safe",
                    command=("python", "scripts/qubit_public_surface_scan.py", "--json"),
                    timeout=180,
                    scope="deterministic read-only public-surface scan across cli, routes, update_receipt, voice, bundles and source_strings; allowlisted residual classes reported",
                ),
                bcs(
                    "qoffice_brand_guard",
                    "safe",
                    command=("python", "scripts/check_qoffice_brand.py"),
                    timeout=60,
                    scope="Qubit Office visible-brand and legal/provenance notice guard",
                ),
                bcs(
                    "runtime_brand_tests",
                    "safe",
                    command=pytest_cmd("tests/test_branding_runtime_surfaces8u.py"),
                    timeout=60,
                    scope="runtime/desktop public branding and preserved wire/legal identifier tests",
                ),
            ),
        ),
        GateSpec(
            15,
            "deterministic_artifacts",
            "Deterministic artifacts",
            "code_automatable_with_operator_input",
            "Code generators where inputs are present; operator supplies pinned trees/reference home/purged-contract inputs required by the full generated-artifact set.",
            "Generated artifacts are reproducible.",
            "Two independent generation runs produce byte-identical output; any byte difference is a failure; every generated artifact is covered.",
            (
                "python scripts/route_ownership_matrix.py --out <dir>",
                "python scripts/voice_inventory_coverage.py --out <dir>",
                "python scripts/page_coverage.py --check",
                "python scripts/identifier_rename.py --check",
                "python -m pytest -q tests/test_rebrand_determinism.py",
                "python scripts/rebuild_ledger_qubit.py --check",
                "python scripts/hermes_vendor_manifest.py --check",
            ),
            (
                "two-run byte hashes for each generated artifact",
                "docs/generated/QUBIT_ROUTE_OWNERSHIP.json",
                "docs/generated/QUBIT_OPENCLAW_UPGRADE_MANIFEST.json",
                "docs/generated/QUBIT_PAGE_COVERAGE_2026-09-21.json",
            ),
            (
                bcs(
                    "generator_determinism_route_ownership",
                    "determinism",
                    generator=("python", "scripts/route_ownership_matrix.py", "--out", "{out}"),
                    timeout=120,
                    scope="two independent generations of the route-ownership matrix byte-compared",
                ),
                bcs(
                    "generator_determinism_voice_coverage",
                    "determinism",
                    generator=("python", "scripts/voice_inventory_coverage.py", "--out", "{out}"),
                    timeout=120,
                    scope="two independent generations of the voice-coverage report byte-compared",
                ),
                bcs(
                    "rebrand_engine_determinism_test",
                    "safe",
                    command=pytest_cmd("tests/test_rebrand_determinism.py"),
                    timeout=600,
                    scope="rebrand transform two-run byte determinism test",
                    blocker_patterns=((
                        r"pinned source unavailable",
                        "PINNED_SOURCE_TREE_UNAVAILABLE",
                        "operator_input",
                        "rebrand determinism test requires the pinned upstream source tree at ~/.cache/qubit-pins/hermes-agent",
                    ),),
                    owner_action="supply the pinned upstream source tree and rerun the rebrand determinism test",
                ),
                bcs(
                    "generated_route_ownership_prerequisite",
                    "prerequisite",
                    requires=("docs/generated/QUBIT_ROUTE_OWNERSHIP.json",),
                    blocker_code="GENERATED_ARTIFACT_ABSENT",
                    blocker_class="code",
                    blocker_detail="docs/generated/QUBIT_ROUTE_OWNERSHIP.json is not committed; route_ownership_matrix.py --check reports STALE",
                ),
                bcs(
                    "generated_openclaw_manifest_prerequisite",
                    "prerequisite",
                    requires=("docs/generated/QUBIT_OPENCLAW_UPGRADE_MANIFEST.json",),
                    blocker_code="OPENCLAW_UPGRADE_MANIFEST_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="docs/generated/QUBIT_OPENCLAW_UPGRADE_MANIFEST.json is absent; requires pinned OpenClaw tree and generator input",
                    owner_action="supply the pinned OpenClaw tree and regenerate the upgrade manifest",
                ),
                bcs(
                    "purged_rebrand_manifest_prerequisite",
                    "blocker",
                    blocker_code="PURGED_REBRAND_MANIFEST_ABSENT",
                    blocker_class="operator_input",
                    blocker_detail="identifier_rename.py --check depends on a purged historical rebrand manifest; archived files must not be recreated and active generators must not read docs/archive",
                    owner_action="owner ruling required before any regenerated replacement provenance artifact is authored",
                ),
            ),
            notes="Only generators with present, non-archived inputs were executed; missing artifact inputs and the full generated-artifact set keep this gate BLOCKED.",
        ),
        GateSpec(
            16,
            "full_tests",
            "Full tests",
            "code_automatable",
            "Automated repo-wide pytest and frontend vitest in a clean environment with installed frontend/node dependencies; integration lead schedules the frozen run.",
            "The complete automated suite passes.",
            "Zero failures and zero errors; skips enumerated and justified; a focused or partial run is not this gate.",
            (
                "python -m pytest -q",
                "cd frontend/qubit-web && node_modules/.bin/vitest run",
                "python scripts/run_local_ci.py --job all",
                "python scripts/final_matrix.py --out <dir>",
            ),
            (
                "full pytest log",
                "full frontend vitest log",
                "evidence/phase-8/final-matrix-repo.json (existing evidence FAIL at older frozen commit; not current)",
            ),
            (
                bcs(
                    "full_pytest_matrix",
                    "expensive",
                    command=("python", "-m", "pytest", "-q", "-p", "no:cacheprovider"),
                    timeout=7200,
                    scope="repo-wide pytest configured by pytest.ini; focused/partial runs do not count",
                ),
                bcs(
                    "full_frontend_vitest",
                    "expensive",
                    requires=("frontend/qubit-web/node_modules/.bin/vitest",),
                    command=("frontend/qubit-web/node_modules/.bin/vitest", "run"),
                    timeout=3600,
                    blocker_code="FRONTEND_TOOLCHAIN_UNAVAILABLE",
                    blocker_class="operator_input",
                    blocker_detail="frontend/qubit-web/node_modules/.bin/vitest is absent in this worktree; run npm ci with the locked toolchain before full vitest",
                    owner_action="install frontend dependencies (npm ci) with the declared Node/npm toolchain and run the full vitest suite",
                    scope="full frontend vitest suite",
                ),
            ),
            notes="Existing evidence/phase-8/final-matrix-repo.json is FAIL at an older frozen commit and cannot prove current HEAD.",
        ),
        GateSpec(
            17,
            "complete_playwright_controls",
            "Complete Playwright controls",
            "operator_live",
            "The complete Playwright control sweep runs against an isolated scratch dashboard (or operator live target); partial/read-only sweeps do not pass.",
            "Every dashboard control is verified through the browser UI.",
            "Every contractual control is exercised and passes; a partial control sweep is not this gate.",
            (
                "python scripts/controls_e2e_audit.py --scratch --out docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                "python scripts/controls_e2e_audit.py --verify-full --out docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                "python scripts/controls_e2e_audit.py --base http://127.0.0.1:8890 --out docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                "python scripts/route_e2e_audit.py --base http://127.0.0.1:8890 --inventory docs/generated/parity_inventory.json",
            ),
            (
                "docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                "raw full Playwright run log and trace",
            ),
            (
                bcs(
                    "controls_e2e_artifact",
                    "artifact",
                    artifact="docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json",
                    artifact_kind="controls_e2e",
                ),
                bcs(
                    "full_playwright_controls_evidence",
                    "safe",
                    command=("python", "scripts/controls_e2e_audit.py",
                             "--verify-full", "--out",
                             "docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json"),
                    blocker_code="LIVE_FULL_PLAYWRIGHT_CONTROLS_NOT_RUN",
                    blocker_class="operator_live",
                    blocker_detail="full Playwright control sweep exercising every contractual control has not been recorded",
                    blocker_patterns=((
                        r"FAIL:",
                        "LIVE_FULL_PLAYWRIGHT_CONTROLS_NOT_RUN",
                        "operator_live",
                        "full Playwright control sweep exercising every contractual control has not been recorded",
                    ),),
                    owner_action="run the full Playwright control audit with every control exercised (including allowed mutations with net-zero cleanup) against a scratch or live dashboard; retain raw log/evidence",
                ),
            ),
        ),
        GateSpec(
            18,
            "independent_verifier",
            "Independent read-only verifier",
            "owner_process",
            "Separate independent read-only verifier process (not the implementation agent); owner retains the verifier report.",
            "The evidence survives reproduction by an independent party.",
            "The verifier re-runs Gates 1-17 independently and reproduces the same results; failure to reproduce voids release.",
            (
                "(manual) independent read-only verifier process re-runs Gates 1-17 from one evidence root and retains a report",
            ),
            (
                "independent verifier report produced by a separate read-only process",
            ),
            (
                bcs(
                    "independent_readonly_verifier",
                    "owner",
                    blocker_code="INDEPENDENT_READONLY_VERIFIER_NOT_RUN",
                    blocker_class="owner_process",
                    blocker_detail="Gate 18 requires a separate read-only verifier process; implementation agent cannot self-certify",
                    owner_action="run an independent read-only verifier to reproduce Gates 1-17 from one evidence root and retain its report before computing the release verdict",
                ),
            ),
        ),
    )


CommandRunner = Callable[[list[str], int, dict[str, str], Path], CommandResult]


@dataclasses.dataclass
class RunContext:
    root: Path
    python: str
    tmp_root: Path
    log_dir: Path | None
    include_expensive: bool
    plan_only: bool
    command_runner: CommandRunner


def git_identity(root: Path) -> dict[str, str]:
    info = {"commit": "unknown", "tree": "unknown", "working_tree": "unknown"}
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
            text=True, check=True)
        tree = subprocess.run(
            ["git", "rev-parse", "HEAD^{tree}"], cwd=root, capture_output=True,
            text=True, check=True)
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=root, capture_output=True,
            text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return info
    info["commit"] = head.stdout.strip()
    info["tree"] = tree.stdout.strip()
    info["working_tree"] = "clean" if not status.stdout.strip() else "dirty"
    return info


def isolated_env(root: Path, home: Path) -> dict[str, str]:
    drop = {
        "QUBIT_HOME", "HERMES_HOME", "QUBIT_PARITY_REF_HOME",
        "QUBIT_SCRATCH_DIR", "VOICE_BRIDGE_QUALIFY",
        "QUBIT_LIVE_PARITY_E2E", "QUBIT_LIVE_PARITY_REQUIRE_GREEN",
    }
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["XDG_DATA_HOME"] = str(home / ".local" / "share")
    env["XDG_STATE_HOME"] = str(home / ".local" / "state")
    env["XDG_CACHE_HOME"] = str(home / ".cache")
    env["PYTHONPATH"] = str(root)
    env["GIT_AUTHOR_NAME"] = "QubitReleaseGate"
    env["GIT_AUTHOR_EMAIL"] = "release-gate@example.invalid"
    env["GIT_COMMITTER_NAME"] = "QubitReleaseGate"
    env["GIT_COMMITTER_EMAIL"] = "release-gate@example.invalid"
    return env


def default_command_runner(argv: list[str], timeout: int,
                           env: dict[str, str], cwd: Path) -> CommandResult:
    try:
        proc = subprocess.run(
            argv, cwd=str(cwd), env=env, capture_output=True, text=True,
            timeout=timeout)
        return CommandResult(proc.returncode, (proc.stdout or "") + (proc.stderr or ""))
    except subprocess.TimeoutExpired as exc:
        out = ""
        if exc.stdout:
            out += exc.stdout if isinstance(exc.stdout, str) else exc.stdout.decode(errors="replace")
        if exc.stderr:
            out += exc.stderr if isinstance(exc.stderr, str) else exc.stderr.decode(errors="replace")
        return CommandResult(124, out + f"\nTIMEOUT after {timeout}s")
    except OSError as exc:
        return CommandResult(127, f"{type(exc).__name__}: {exc}")


def _result(spec: CheckSpec, *, status: str, blocker_code: str = "",
            blocker_class: str = "code", detail: str = "",
            exit_code: int | None = None, log: str | None = None,
            sha256: str | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": spec.id,
        "kind": spec.kind,
        "required": spec.required,
        "scope": spec.scope,
        "command": list(spec.command or spec.generator),
        "status": status,
        "blocker_code": blocker_code,
        "blocker_class": blocker_class if status != "PASS" else "",
        "detail": detail,
        "owner_action": spec.owner_action if status != "PASS" else "",
        "exit_code": exit_code,
    }
    if log is not None:
        row["log"] = log
    if sha256 is not None:
        row["sha256"] = sha256
    return row


def _expand_argv(template: Sequence[str], python: str, check_dir: Path,
                 out_path: Path | None = None) -> list[str]:
    argv: list[str] = []
    for token in template:
        value = token.replace("{tmp}", str(check_dir))
        if out_path is not None:
            value = value.replace("{out}", str(out_path))
        if value == "python":
            value = python
        argv.append(value)
    return argv


def _run_command(argv: list[str], spec: CheckSpec, ctx: RunContext,
                 check_dir: Path, log_lines: list[str]) -> tuple[CommandResult, str | None]:
    home = check_dir / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = isolated_env(ctx.root, home)
    log_lines.append("$ " + " ".join(argv))
    try:
        result = ctx.command_runner(argv, spec.timeout, env, ctx.root)
    except Exception as exc:
        result = CommandResult(125, f"{type(exc).__name__}: {exc}")
    log_lines.append(f"[exit {result.returncode}]")
    log_lines.append(result.output)
    log_name = None
    if ctx.log_dir is not None:
        log_name = spec.id + ".log"
        ctx.log_dir.mkdir(parents=True, exist_ok=True)
        (ctx.log_dir / log_name).write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return result, log_name


def classify_command_result(spec: CheckSpec, returncode: int, output: str) -> tuple[str, str, str, str]:
    if returncode == 0:
        return "PASS", "", "", ""
    lowered = output or ""
    for pattern, code, klass, detail in spec.blocker_patterns:
        if re.search(pattern, lowered, re.IGNORECASE | re.MULTILINE):
            return "BLOCKED", code, klass, detail
    return "FAIL", "COMMAND_EXIT_NONZERO", "code", f"exit_code={returncode}"


def _recover_frozen_text(root: Path, rel: str) -> tuple[str, str, str] | None:
    """Read a frozen historical artifact without recreating it in the tree.

    Prefers an existing in-tree file; otherwise recovers the file content
    read-only from the pre-purge git tree. Returns (text, source, sha256).
    """
    path = root / rel
    if path.is_file():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return None
        return (
            text,
            f"tree:{rel}",
            hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )
    try:
        proc = subprocess.run(
            ["git", "show", f"{FROZEN_PRE_PURGE_REF}:{rel}"],
            cwd=str(root), capture_output=True, text=True,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return (
        proc.stdout,
        f"git {FROZEN_PRE_PURGE_REF}:{rel}",
        hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest(),
    )


def _validate_frozen_contract(text: str) -> list[str]:
    problems: list[str] = []
    if not text.strip():
        problems.append("frozen contract is empty")
        return problems
    for marker in ("FROZEN interface", "scripts/differential_parity.py",
                   "## CLI", "## Normalizer allowlist",
                   "## Fail-closed gates"):
        if marker not in text:
            problems.append(f"frozen contract missing marker {marker!r}")
    return problems


def _validate_byte_manifest(root: Path, rel: str, text: str) -> list[str]:
    problems: list[str] = []
    try:
        doc = json.loads(text)
    except ValueError as exc:
        return [f"byte manifest is not valid JSON: {type(exc).__name__}"]
    if not isinstance(doc, dict):
        return ["byte manifest is not a JSON object"]
    if doc.get("artifact") != "HERMES_BYTE_MANIFEST":
        problems.append(f"artifact={doc.get('artifact')!r}")
    contract = doc.get("contract") if isinstance(doc.get("contract"), dict) else {}
    if contract.get("pinned_commit") != HERMES_CONTRACT_PIN:
        problems.append(f"pinned_commit={contract.get('pinned_commit')!r}")
    entries = doc.get("manifest")
    if not isinstance(entries, list) or not entries:
        problems.append("manifest entries missing/empty")
        entries = []
    offenders = []
    for entry in entries:
        if not isinstance(entry, dict):
            offenders.append("<entry-not-object>")
            continue
        classification = str(entry.get("classification") or "").upper()
        if classification not in ("IDENTICAL", "NOT_APPLICABLE"):
            offenders.append(str(entry.get("path") or "<unknown-path>"))
    if offenders:
        problems.append(
            f"{len(offenders)} non-identical manifest entries "
            f"(first: {offenders[0]})")
    companion_rel = str(Path(rel).parent / "manifest.sha256")
    companion = _recover_frozen_text(root, companion_rel)
    if companion is not None:
        declared = ""
        for line in companion[0].splitlines():
            digest, _, name = line.partition("  ")
            if name.strip() == Path(rel).name:
                declared = digest.strip()
                break
        actual = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if declared and declared != actual:
            problems.append("manifest.sha256 mismatch")
    return problems


def _evaluate_frozen_prerequisite(spec: CheckSpec, ctx: RunContext) -> dict[str, Any]:
    details: list[str] = []
    first_missing = None
    for rel in spec.requires:
        recovered = _recover_frozen_text(ctx.root, rel)
        if recovered is None:
            first_missing = rel
            break
        text, source, digest = recovered
        if spec.artifact_kind == "differential_contract":
            problems = _validate_frozen_contract(text)
        elif spec.artifact_kind == "byte_manifest":
            problems = _validate_byte_manifest(ctx.root, rel, text)
        else:
            problems = [f"unsupported artifact_kind {spec.artifact_kind!r}"]
        if problems:
            return _result(
                spec, status="FAIL", blocker_code="FROZEN_ARTIFACT_INVALID",
                blocker_class="code",
                detail=f"{rel} ({source}) invalid: " + "; ".join(problems[:5]),
            )
        details.append(f"{rel} verified read-only from {source}; sha256={digest}")
    if first_missing is not None:
        return _result(
            spec, status="BLOCKED",
            blocker_code=spec.blocker_code or "FROZEN_PREREQUISITE_ABSENT",
            blocker_class=spec.blocker_class or "operator_input",
            detail=spec.blocker_detail or (
                f"{first_missing} is absent and not retrievable read-only from "
                f"{FROZEN_PRE_PURGE_REF}"),
        )
    return _result(spec, status="PASS", detail="; ".join(details))


def _evaluate_artifact(spec: CheckSpec, ctx: RunContext) -> dict[str, Any]:
    rel = spec.artifact
    path = ctx.root / rel
    if not path.is_file():
        return _result(
            spec, status="BLOCKED",
            blocker_code=spec.blocker_code or "ARTIFACT_ABSENT",
            blocker_class=spec.blocker_class if spec.blocker_code else "operator_live",
            detail=f"{rel} is absent",
        )
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _result(
            spec, status="FAIL", blocker_code="ARTIFACT_INVALID",
            blocker_class="code", detail=f"{rel} cannot be parsed: {type(exc).__name__}",
        )
    if spec.artifact_kind == "controls_e2e":
        counts = doc.get("counts") if isinstance(doc, dict) else {}
        counts = counts if isinstance(counts, dict) else {}
        total = int(counts.get("total", 0) or 0)
        passed = int(counts.get("E2E_PASS", 0) or 0)
        failed = int(counts.get("E2E_FAIL", 0) or 0)
        gated = int(counts.get("E2E_GATED", 0) or 0)
        skipped = int(counts.get("E2E_SKIP", 0) or 0)
        build = doc.get("target_build") if isinstance(doc, dict) else {}
        source_head = build.get("source_head", "unknown") if isinstance(build, dict) else "unknown"
        read_only = bool(doc.get("read_only")) if isinstance(doc, dict) else False
        detail = (
            f"stored artifact {rel}: total={total} PASS={passed} FAIL={failed} "
            f"GATED={gated} SKIP={skipped} read_only={read_only} "
            f"target_build={str(source_head)[:12]}"
        )
        if failed > 0:
            return _result(
                spec, status="FAIL", blocker_code="CONTROLS_E2E_FAILURES",
                blocker_class="code", detail=detail,
            )
        if total == 0 or read_only or gated > 0 or skipped > 0 or passed != total:
            return _result(
                spec, status="BLOCKED", blocker_code="CONTROLS_E2E_INCOMPLETE",
                blocker_class="operator_live",
                detail=detail + "; partial/read-only audit is not a full Gate 5/17 pass",
            )
        return _result(spec, status="PASS", detail=detail)
    return _result(spec, status="FAIL", blocker_code="ARTIFACT_UNSUPPORTED",
                   blocker_class="code", detail=f"unsupported artifact kind {spec.artifact_kind!r}")


def _evaluate_determinism(spec: CheckSpec, gate_id: int,
                          ctx: RunContext) -> dict[str, Any]:
    check_dir = ctx.tmp_root / f"gate{gate_id:02d}_{spec.id}"
    run1 = check_dir / "run1.json"
    run2 = check_dir / "run2.json"
    run1.parent.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = []
    log_name = None
    digests: list[str] = []
    for out_path in (run1, run2):
        argv = _expand_argv(spec.generator, ctx.python, check_dir, out_path)
        res, log_name = _run_command(argv, spec, ctx, check_dir, log_lines)
        if res.returncode != 0:
            status, code, klass, detail = classify_command_result(spec, res.returncode, res.output)
            return _result(spec, status=status, blocker_code=code,
                           blocker_class=klass, detail=detail,
                           exit_code=res.returncode, log=log_name)
        try:
            data = out_path.read_bytes()
        except OSError as exc:
            return _result(
                spec, status="FAIL", blocker_code="GENERATED_ARTIFACT_READ_FAILED",
                blocker_class="code",
                detail=f"cannot read generation output: {type(exc).__name__}",
                exit_code=res.returncode, log=log_name,
            )
        digests.append(hashlib.sha256(data).hexdigest())
    if digests[0] != digests[1]:
        return _result(
            spec, status="FAIL", blocker_code="GENERATED_ARTIFACT_BYTES_DIFFER",
            blocker_class="code",
            detail=f"run1_sha256={digests[0]} run2_sha256={digests[1]}",
            exit_code=0, log=log_name,
        )
    return _result(
        spec, status="PASS", detail=f"two independent generations byte-identical; sha256={digests[0]}",
        exit_code=0, log=log_name, sha256=digests[0],
    )


def evaluate_check(spec: CheckSpec, gate_id: int, ctx: RunContext) -> dict[str, Any]:
    if ctx.plan_only:
        return _result(spec, status="NOT_RUN", blocker_code="PLAN_ONLY",
                       blocker_class="code", detail="not executed (--plan)")
    if spec.kind == "frozen_prerequisite":
        return _evaluate_frozen_prerequisite(spec, ctx)
    missing = [rel for rel in spec.requires if not (ctx.root / rel).exists()]
    if missing:
        return _result(
            spec, status="BLOCKED",
            blocker_code=spec.blocker_code or "PREREQUISITE_PATH_MISSING",
            blocker_class=spec.blocker_class if spec.blocker_code else "code",
            detail=spec.blocker_detail or f"missing prerequisite path: {missing[0]}",
        )
    if spec.kind == "prerequisite":
        return _result(spec, status="PASS",
                       detail="prerequisite present: " + ", ".join(spec.requires))
    if spec.kind == "blocker":
        return _result(
            spec, status="BLOCKED", blocker_code=spec.blocker_code or "GATE_BLOCKED",
            blocker_class=spec.blocker_class,
            detail=spec.blocker_detail or "typed gate blocker",
        )
    if spec.kind == "live":
        return _result(
            spec, status="BLOCKED", blocker_code=spec.blocker_code or "LIVE_REQUIRED",
            blocker_class=spec.blocker_class or "operator_live",
            detail=spec.blocker_detail or "live/manual verification required",
        )
    if spec.kind == "operator":
        return _result(
            spec, status="BLOCKED", blocker_code=spec.blocker_code or "OPERATOR_INPUT_REQUIRED",
            blocker_class=spec.blocker_class or "operator_input",
            detail=spec.blocker_detail or "operator-supplied input/action required",
        )
    if spec.kind == "owner":
        return _result(
            spec, status="BLOCKED", blocker_code=spec.blocker_code or "OWNER_ACTION_REQUIRED",
            blocker_class=spec.blocker_class or "owner_process",
            detail=spec.blocker_detail or "owner/process action required",
        )
    if spec.kind == "artifact":
        return _evaluate_artifact(spec, ctx)
    if spec.kind == "determinism":
        return _evaluate_determinism(spec, gate_id, ctx)
    if spec.kind == "expensive" and not ctx.include_expensive:
        return _result(
            spec, status="NOT_RUN", blocker_code="EXPENSIVE_CHECK_NOT_RUN",
            blocker_class="code", detail="not executed; rerun with --include-expensive",
        )
    if spec.kind not in ("safe", "expensive") or not spec.command:
        return _result(
            spec, status="FAIL", blocker_code="CHECK_SPEC_INVALID",
            blocker_class="code", detail=f"invalid check kind/command: {spec.kind!r}",
        )
    check_dir = ctx.tmp_root / f"gate{gate_id:02d}_{spec.id}"
    check_dir.mkdir(parents=True, exist_ok=True)
    argv = _expand_argv(spec.command, ctx.python, check_dir)
    log_lines: list[str] = []
    res, log_name = _run_command(argv, spec, ctx, check_dir, log_lines)
    status, code, klass, detail = classify_command_result(spec, res.returncode, res.output)
    if status == "PASS":
        detail = "exit_code=0"
    return _result(spec, status=status, blocker_code=code, blocker_class=klass,
                   detail=detail, exit_code=res.returncode, log=log_name)


def gate_status_from_checks(checks: Sequence[dict[str, Any]]) -> str:
    if any(c.get("status") == "FAIL" for c in checks):
        return "FAIL"
    required = [c for c in checks if c.get("required", True)]
    if not required:
        return "NOT_RUN"
    if any(c.get("status") == "BLOCKED" for c in required):
        return "BLOCKED"
    if any(c.get("status") == "NOT_RUN" for c in required):
        return "NOT_RUN"
    if all(c.get("status") == "PASS" for c in required):
        return "PASS"
    return "NOT_RUN"


def _gate_blockers(checks: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for check in checks:
        if check.get("status") == "PASS":
            continue
        required = bool(check.get("required", True))
        if not required and check.get("status") != "FAIL":
            continue
        rows.append({
            "check": check.get("id", ""),
            "required": required,
            "status": check.get("status", ""),
            "code": check.get("blocker_code") or (
                "CHECK_FAILED" if check.get("status") == "FAIL" else check.get("status", "")),
            "class": check.get("blocker_class") or "code",
            "detail": check.get("detail", ""),
            "owner_action": check.get("owner_action", ""),
        })
    return rows


def collect_release_blockers(root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    decision = root / "evidence" / "phase-8" / "owner-release-decision.json"
    if not decision.is_file():
        rows.append({
            "code": "OWNER_RELEASE_DECISION_MISSING",
            "class": "owner_process",
            "detail": "evidence/phase-8/owner-release-decision.json is absent; owner signature is required",
            "owner_action": "owner authors and signs evidence/phase-8/owner-release-decision.json",
        })
    release = root / "evidence" / "phase-8" / "release.json"
    if not release.is_file():
        rows.append({
            "code": "PHASE8_RELEASE_EVIDENCE_MISSING",
            "class": "code",
            "detail": "evidence/phase-8/release.json is absent",
            "owner_action": "generate phase-8 release evidence and owner decision after gates pass",
        })
    else:
        try:
            doc = json.loads(release.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            rows.append({
                "code": "PHASE8_RELEASE_EVIDENCE_INVALID",
                "class": "code",
                "detail": f"evidence/phase-8/release.json cannot be parsed: {type(exc).__name__}",
                "owner_action": "repair/regenerate phase-8 release evidence",
            })
        else:
            status = doc.get("status") if isinstance(doc, dict) else None
            if status != "PASS":
                problems = doc.get("problems", []) if isinstance(doc, dict) else []
                if not isinstance(problems, list):
                    problems = []
                detail = f"status={status}; problems={' | '.join(str(p) for p in problems[:5])}"
                rows.append({
                    "code": "PHASE8_RELEASE_EVIDENCE_NOT_PASS",
                    "class": "code",
                    "detail": detail,
                    "owner_action": "refresh phase-8 evidence and complete the owner decision after gates pass",
                })
    return rows


def compute_verdict(gates: Sequence[dict[str, Any]],
                    release_blockers: Sequence[dict[str, Any]] = (), *,
                    complete_catalog: bool = True,
                    plan_only: bool = False) -> tuple[str, list[str]]:
    if plan_only:
        return "NOT_READY", ["plan only: no gate was executed"]
    if not complete_catalog:
        return "NOT_READY", ["partial gate selection cannot approve a release"]
    reasons: list[str] = []
    failures = [g for g in gates if g.get("status") == "FAIL"]
    not_run = [g for g in gates if g.get("status") == "NOT_RUN"]
    blocked = [g for g in gates if g.get("status") == "BLOCKED"]
    if failures:
        reasons.append("FAIL gates: " + ",".join(str(g["id"]) for g in failures))
    if not_run:
        reasons.append("NOT_RUN gates: " + ",".join(str(g["id"]) for g in not_run))
    release_code = [b for b in release_blockers if b.get("class") not in OPERATOR_ACTION_CLASSES]
    if release_code:
        reasons.append("release blockers: " + ",".join(str(b.get("code")) for b in release_code))
    gate_code_blockers: list[str] = []
    for gate in blocked:
        for blocker in gate.get("blockers", []):
            if blocker.get("required", True) and blocker.get("class") not in OPERATOR_ACTION_CLASSES:
                gate_code_blockers.append(f"{gate['id']}:{blocker.get('code')}")
    if gate_code_blockers:
        reasons.append("code-side gate blockers: " + ",".join(gate_code_blockers))
    if failures or not_run or release_code or gate_code_blockers:
        return "NOT_READY", reasons
    if all(g.get("status") == "PASS" for g in gates) and not release_blockers:
        return "VERIFIED", ["all 18 gates PASS and no release blockers remain"]
    actions: list[str] = []
    for gate in blocked:
        for blocker in gate.get("blockers", []):
            if blocker.get("required", True):
                actions.append(f"gate {gate['id']}: {blocker.get('code')}")
    for blocker in release_blockers:
        actions.append(f"release: {blocker.get('code')}")
    reasons.append("named operator/owner actions remain: " + "; ".join(actions))
    return "CODE_READY_OPERATOR_ACTIONS_REMAIN", reasons


def run_report(root: Path | None = None,
               gate_ids: Sequence[int] | None = None,
               *,
               include_expensive: bool = False,
               plan_only: bool = False,
               log_dir: Path | None = None,
               command_runner: CommandRunner | None = None) -> dict[str, Any]:
    root_path = Path(root or REPO).resolve()
    specs = catalog()
    by_id = {spec.id: spec for spec in specs}
    selected = [spec.id for spec in specs] if gate_ids is None else list(gate_ids)
    complete_catalog = selected == [spec.id for spec in specs]
    runner = command_runner or default_command_runner
    gate_results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="qubit-release-gate-18-") as tmp:
        ctx = RunContext(
            root=root_path,
            python=sys.executable,
            tmp_root=Path(tmp),
            log_dir=Path(log_dir) if log_dir else None,
            include_expensive=include_expensive,
            plan_only=plan_only,
            command_runner=runner,
        )
        for gate_id in selected:
            spec = by_id[gate_id]
            checks = [evaluate_check(check, spec.id, ctx) for check in spec.checks]
            status = gate_status_from_checks(checks)
            gate_results.append({
                "id": spec.id,
                "slug": spec.slug,
                "title": spec.title,
                "automation": spec.automation,
                "owner": spec.owner,
                "proves": spec.proves,
                "pass_criteria": spec.pass_criteria,
                "commands": list(spec.commands),
                "artifacts": list(spec.artifacts),
                "notes": spec.notes,
                "status": status,
                "checks": checks,
                "blockers": _gate_blockers(checks),
            })
    release_blockers = collect_release_blockers(root_path)
    verdict, reasons = compute_verdict(
        gate_results, release_blockers,
        complete_catalog=complete_catalog, plan_only=plan_only,
    )
    summary = {status: 0 for status in GATE_STATUSES}
    for gate in gate_results:
        summary[gate["status"]] = summary.get(gate["status"], 0) + 1
    automation_counts: dict[str, int] = {}
    for gate in gate_results:
        automation_counts[gate["automation"]] = automation_counts.get(gate["automation"], 0) + 1
    all_blockers: list[dict[str, Any]] = []
    owner_actions: list[dict[str, Any]] = []
    for gate in gate_results:
        for blocker in gate["blockers"]:
            row = dict(blocker)
            row["gate"] = gate["id"]
            all_blockers.append(row)
            if blocker.get("owner_action"):
                owner_actions.append({
                    "gate": gate["id"],
                    "action": blocker["owner_action"],
                    "unblocks": blocker["code"],
                })
    for blocker in release_blockers:
        if blocker.get("owner_action"):
            owner_actions.append({
                "gate": None,
                "action": blocker["owner_action"],
                "unblocks": blocker["code"],
            })
    return {
        "schema": SCHEMA,
        "mode": "plan" if plan_only else "run",
        "contract": {
            "source": CONTRACT_SOURCE,
            "recovery_command": CONTRACT_RECOVERY,
            "archive_read_or_modified": False,
        },
        "scope": {
            "complete_catalog": complete_catalog,
            "selected_gate_ids": selected,
            "include_expensive": bool(include_expensive),
        },
        "git": git_identity(root_path),
        "verdict": verdict,
        "verdict_reasons": reasons,
        "summary": {"gates": len(gate_results), **summary},
        "automation_counts": automation_counts,
        "gates": gate_results,
        "blockers": all_blockers,
        "release_blockers": release_blockers,
        "owner_actions": owner_actions,
    }


def parse_gate_ids(value: str | None) -> list[int] | None:
    if value is None:
        return None
    ids: list[int] = []
    for part in value.split(","):
        text = part.strip()
        if not text:
            continue
        if not text.isdigit():
            raise ValueError(f"invalid gate id: {text!r}")
        number = int(text)
        if number < 1 or number > 18:
            raise ValueError(f"gate id out of range 1..18: {number}")
        if number not in ids:
            ids.append(number)
    if not ids:
        raise ValueError("no gate ids selected")
    return ids


def format_verdict(report: dict[str, Any]) -> str:
    lines = [
        f"verdict: {report['verdict']}",
        "reason: " + "; ".join(report["verdict_reasons"]),
        f"gates: {report['summary']['gates']} "
        + " ".join(f"{k}={report['summary'].get(k, 0)}" for k in GATE_STATUSES),
    ]
    for gate in report["gates"]:
        lines.append(
            f"Gate {gate['id']:2d} [{gate['status']:8s}] {gate['slug']}: {gate['title']}"
        )
        for blocker in gate["blockers"]:
            lines.append(
                f"  - {blocker['code']} ({blocker['class']}): {blocker['detail']}"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", action="store_true",
                        help="emit the gate mapping/plan without executing commands")
    parser.add_argument("--only", default=None,
                        help="comma-separated gate ids (1-18); default all 18")
    parser.add_argument("--include-expensive", action="store_true",
                        help="also run expensive full-suite/packaging checks")
    parser.add_argument("--json", action="store_true",
                        help="print the deterministic JSON report")
    parser.add_argument("--out", default=None,
                        help="write the JSON report to this path")
    parser.add_argument("--log-dir", default=None,
                        help="write raw per-check command logs here")
    parser.add_argument("--root", default=str(REPO),
                        help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        gate_ids = parse_gate_ids(args.only)
    except ValueError as exc:
        parser.error(str(exc))
        return 2
    report = run_report(
        Path(args.root),
        gate_ids,
        include_expensive=args.include_expensive,
        plan_only=args.plan,
        log_dir=Path(args.log_dir) if args.log_dir else None,
    )
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    if args.json:
        print(text, end="")
    else:
        print(format_verdict(report))
        if args.out:
            print(f"report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
