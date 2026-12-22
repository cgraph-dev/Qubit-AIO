# 18-Gate Release Contract Mapping (Recovered Read-Only)

**Status:** recovered mapping + harness guide. **Not a release verdict and not a
`VERIFIED` claim.** The pre-reset contract was purged in `eafb54e26`; recover
its text read-only with:

```bash
git show eafb54e26^:docs/archive/2026-09-22-pre-reset/QUBIT_FINAL_VERIFICATION_AND_RELEASE_GATE_2026-09-21.md
```

The archived file is historical-only and is never recreated or read by active
tests/generators. Gate definitions in `scripts/release_gate_18.py` were derived
from that read-only recovery; the harness runs only safe hermetic checks by
default, records typed blockers for live/operator/owner prerequisites, and never
promotes a partial check to a gate pass.

## Harness

```bash
python scripts/release_gate_18.py --plan --json
python scripts/release_gate_18.py --json --out /tmp/release-gate-18.json --log-dir /tmp/release-gate-18-logs
python scripts/release_gate_18.py --only 11,14 --json
python scripts/release_gate_18.py --include-expensive --json
python -m pytest -q tests/test_release_gate_18.py
```

Report fields: `verdict` (`VERIFIED` / `CODE_READY_OPERATOR_ACTIONS_REMAIN` /
`NOT_READY`), per-gate `automation` class and status (`PASS` / `FAIL` /
`BLOCKED` / `NOT_RUN`), per-check scoped evidence, `blockers`,
`release_blockers`, and `owner_actions`. Reports contain no timestamp and are
deterministic for the same inputs.

## Gate mapping

| # | Gate | Automation | Current commands / evidence | Owner / blocker codes |
| --- | --- | --- | --- | --- |
| 1 | Direct comparison against pinned AND latest upstream source | code + operator input | `scripts/differential_parity.py self-check` / `inventory` / `run` / `verify`; `scripts/tri_surface_parity.py`; fixtures under `tests/fixtures/differential/` | Recover purged differential interface read-only; supply pinned + latest upstream trees and pinned byte manifest. `DIFFERENTIAL_CONTRACT_ABSENT`, `DIFFERENTIAL_BYTE_MANIFEST_ABSENT`, `DIFFERENTIAL_FULL_COMPARISON_NOT_RUN` |
| 2 | Exact source/path/provenance manifests | code + operator input | `scripts/source_inventory.py --check`; `scripts/hermes_vendor_manifest.py --check`; `scripts/validate_dependency_ledger.py --json`; `tests/test_source_inventory.py` | Pinned upstream clones matching provenance commits; manifests in `docs/generated/` and `THIRD_PARTY_NOTICES.md`. `PINNED_UPSTREAM_TREE_UNAVAILABLE`; stale manifests are `FAIL` |
| 3 | Complete capability inventory | code + operator input | `scripts/gap_ledger.py --require-all --json`; `scripts/parity_ledger.py --check`; `scripts/audit_capability_gaps.py`; `rebuild_ledger_*.py --check` | Generated per-surface ledger sections and reference parity inventory are absent. `CAPABILITY_LEDGER_SECTIONS_MISSING`, `REFERENCE_PARITY_INVENTORY_ABSENT` |
| 4 | Full CLI coverage | code + operator input | `scripts/parity_inventory.py --check`; `tests/test_cli_family_parity8u.py`, `test_cli_family_parity9u.py`, `test_cli_parity_wave1.py`; `docs/FROZEN_TARGET.md` | Frozen contractual CLI set is purged with the differential interface; reference CLI oracle needed. `CLI_CONTRACT_ABSENT`, `CLI_FULL_COVERAGE_DIFF_NOT_RUN` |
| 5 | Full dashboard/control coverage | operator/live | `scripts/page_coverage.py --check`; `scripts/controls_e2e_audit.py --base http://127.0.0.1:8890`; stored `docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json` | Stored audit is read-only partial (96 controls: 72 PASS, 1 GATED, 23 SKIP on build `72b1d700c`); OpenClaw upgrade manifest absent. `CONTROLS_E2E_INCOMPLETE`, `OPENCLAW_UPGRADE_MANIFEST_ABSENT`, `LIVE_DASHBOARD_CONTROL_COVERAGE_NOT_RUN` |
| 6 | Full voice coverage | operator/live | `scripts/voice_inventory_coverage.py --check`; `scripts/parity_oracle_e2e.py --json`; `scripts/audio_qualify.py --all --live`; `tests/test_voice_inventory_coverage.py` | Static fallback covers Qubit controls only (`source_present=false`); live STT/TTS/realtime matrix needs devices/credentials and reference oracle. `REFERENCE_PARITY_INVENTORY_ABSENT`, `LIVE_VOICE_MATRIX_NOT_RUN` |
| 7 | `/chat` terminal verification | operator/live | `tests/test_chat_terminal_parity9u.py` (supporting only); `scripts/hermes_latest_parity_e2e.py`; live `/chat` real-provider session log | Real provider session required; mock/HTTP shell does not pass. `LIVE_REAL_PROVIDER_CHAT_E2E_NOT_RUN` |
| 8 | `/qubit-chat` Brain4 voice verification | operator/live | `tests/test_chat_voice_e2e9u.py`, `tests/test_qubitchat_parity_audit9u.py` (supporting only); live `/qubit-chat` voice log | Real speech-in/out through Brain4 with audio devices/providers. `LIVE_QUBITCHAT_BRAIN4_VOICE_E2E_NOT_RUN` |
| 9 | Local/API model switching | operator/live | `tests/test_model_select_gate9u.py` (supporting only); live provider switching matrix log | Runtime switch per provider pair with follow-up request proof. `LIVE_MODEL_SWITCH_PROVIDER_MATRIX_NOT_RUN` |
| 10 | STT/TTS/realtime switching | operator/live | `tests/test_speech_realtime_profiles.py` (supporting only); `scripts/audio_qualify.py --all --live`; live switching matrix log | Audio hardware plus provider/config matrix. `LIVE_STT_TTS_REALTIME_SWITCH_MATRIX_NOT_RUN` |
| 11 | Migration and rollback | code/test automatable | `bash scripts/migration_rehearsal.sh`; `python scripts/rollback_drill.py --json`; `docs/MIGRATION.md` | Hermetic throwaway migrate/upgrade/rollback/uninstall and feature-flag drill |
| 12 | Packaging and clean install | code/test automatable | `scripts/clean_install_rehearsal.py --check`; `scripts/clean_install_check.sh --require-network`; `scripts/release_qualify.py --build --install --reproduce --unsigned-ok`; `scripts/artifact_install_e2e.py`; `scripts/verify_fresh_install.py`; `docs/V0.0.6-RELEASE-CHECKLIST.md` | Dashboard bundle `frontend/qubit-dist/index.html` and dependency network/toolchain needed; Windows/macOS and signing remain manual. `DASHBOARD_BUNDLE_ABSENT`, `FRONTEND_TOOLCHAIN_UNAVAILABLE` |
| 13 | Security and secret scanning | code/test automatable | `scripts/release_qualify.py --static --json`; `scripts/security_matrix.py --json`; `scripts/release_qualify.py --build --unsigned-ok --json` (`--include-expensive`, requires built dashboard bundle and clean tree) | Static tree scan is safe by default; the built wheel/sdist content scan is an expensive check that reports `RELEASE_ARTIFACT_BUILD_UNAVAILABLE`/`DASHBOARD_BUNDLE_ABSENT` when prerequisites are unavailable, or real FAIL on artifact hits. |
| 14 | Branding scan | code/test automatable | `scripts/qubit_public_surface_scan.py --json`; `scripts/check_qoffice_brand.py`; `tests/test_branding_runtime_surfaces8u.py`; policy in `docs/BRAND.md`, inventories in `docs/REBRAND_INVENTORY.md` and `docs/QOFFICE-REBRAND-INVENTORY.md` | Allowlisted residual classes are reported; public leaks fail |
| 15 | Deterministic artifacts | code + operator input | Two-run checks for `scripts/route_ownership_matrix.py --out`, `scripts/voice_inventory_coverage.py --out` and `scripts/rebuild_ledger_qubit.py --out`; `tests/test_rebrand_determinism.py`; `scripts/page_coverage.py --check`; `scripts/identifier_rename.py --check`; `scripts/rebuild_ledger_qubit.py --check`; `scripts/hermes_vendor_manifest.py --check` | Determinism checks cover route ownership, voice coverage and the Qubit ledger; on-disk generated route ownership is required, and optional `--check`s run when their gitignored output exists; OpenClaw manifest, pinned vendor trees and the purged rebrand ledger remain operator/owner inputs. `GENERATED_ARTIFACT_ABSENT`, `OPENCLAW_UPGRADE_MANIFEST_ABSENT`, `PINNED_UPSTREAM_TREE_UNAVAILABLE`, `PINNED_UPSTREAM_TREE_MISMATCH`, `PURGED_REBRAND_MANIFEST_ABSENT` |
| 16 | Full tests | code/test automatable (expensive) | `bash scripts/run_tests.sh -j 6 --file-timeout 600 --file-retries 1` (canonical per-file isolated runner; host HOME preserved for read-only host assets/models); frontend `npm test` in `frontend/qubit-web` (runs the pretest asset prep then full vitest); `scripts/run_local_ci.py --job all`; `scripts/final_matrix.py` | Not run by default; requires `--include-expensive` and installed frontend deps; existing `evidence/phase-8/final-matrix-repo.json` is FAIL at an older commit. `EXPENSIVE_CHECK_NOT_RUN`, `FRONTEND_TOOLCHAIN_UNAVAILABLE` |
| 17 | Complete Playwright controls | operator/live | `scripts/controls_e2e_audit.py --base http://127.0.0.1:8890 [--allow-live-mutations]`; `scripts/route_e2e_audit.py`; stored `docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json` | Full control sweep including allowed mutations; stored read-only artifact is partial. `CONTROLS_E2E_INCOMPLETE`, `LIVE_FULL_PLAYWRIGHT_CONTROLS_NOT_RUN` |
| 18 | Independent read-only verifier | owner/process | Separate read-only verifier process re-runs Gates 1-17 from one evidence root and retains its report | Implementation agent cannot self-certify. `INDEPENDENT_READONLY_VERIFIER_NOT_RUN` |

## Worktree snapshot (2026-12-21)

Run on clean harness commit `778e89487` (base `1aa266d45`) with:

```bash
python scripts/release_gate_18.py --json --out /tmp/release-gate-18.json --log-dir /tmp/release-gate-18-logs
```

Observed: overall **NOT_READY** — **2 PASS** (Gates 11, 14), **1 FAIL**
(Gate 2: regenerated source inventory and vendor manifest are stale), **15
BLOCKED**, **0 NOT_RUN**; release blockers are missing owner decision and
non-PASS Phase 8 release evidence. Scoped PASS checks also covered Gate 1
runner self-check/tri-surface identity, Gate 2 dependency lock, Gate 4 CLI
family tests, Gate 6 voice coverage fallback/tests, Gates 7-10 supporting
tests, Gate 12 packaging engine tests, Gate 13 static release checks + 21/21
security matrix, and Gate 15 two-run byte-identical route-ownership and
voice-coverage generators.

Re-run the harness for current evidence; do not treat this snapshot as a
release verdict. `evidence/phase-8/owner-release-decision.json` is absent and
`evidence/phase-8/release.json` is not `PASS`.
