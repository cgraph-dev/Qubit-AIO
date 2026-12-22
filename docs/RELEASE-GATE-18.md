# 18-Gate Release Contract Mapping (Recovered Read-Only)

**Status:** recovered mapping + harness guide. **Not a release verdict and not a
`VERIFIED` claim.** The pre-reset contract was purged in `c67424f29`; recover
its text read-only with:

```bash
git show c67424f29^:docs/archive/2026-09-22-pre-reset/QUBIT_FINAL_VERIFICATION_AND_RELEASE_GATE_2026-09-21.md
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
| 1 | Direct comparison against pinned AND latest upstream source | code + operator input | `scripts/differential_parity.py self-check` / `inventory` / `run` / `verify`; `scripts/tri_surface_parity.py`; fixtures under `tests/fixtures/differential/` | The frozen `INTERFACE.md` and byte manifest are validated READ-ONLY from `c67424f29^` (never recreated in the tree); `self-check` and tri-surface pass. The full pinned-vs-latest comparison still needs the operator-supplied full analyst inventory and retained raw logs. `DIFFERENTIAL_FULL_COMPARISON_NOT_RUN` (absent history keeps `DIFFERENTIAL_CONTRACT_ABSENT`/`DIFFERENTIAL_BYTE_MANIFEST_ABSENT`) |
| 2 | Exact source/path/provenance manifests | code + operator input | `QUBIT_PINNED_HERMES=<pinned tree> python scripts/source_inventory.py --check`; `QUBIT_PINNED_HERMES=<pinned tree> python scripts/hermes_vendor_manifest.py --check`; `python scripts/validate_dependency_ledger.py --json`; `tests/test_source_inventory.py` | Pinned-tree resolution now accepts `QUBIT_PINNED_HERMES`/`QUBIT_REFERENCE_HOME` (and OpenClaw equivalents) before the durable `~/.cache/qubit-pins/hermes-agent` candidate. Generated `docs/generated/QUBIT_SOURCE_INVENTORY.json`, `QUBIT_SOURCE_OMISSIONS.md`, `QUBIT_HERMES_VENDOR_MANIFEST.json` and `QUBIT_HERMES_FINISH_LINE_PROVENANCE.json` are refreshed from the real pinned trees. `PINNED_UPSTREAM_TREE_UNAVAILABLE`; stale manifests are `FAIL` |
| 3 | Complete capability inventory | code + operator input | `python scripts/gap_ledger.py --require-all --json`; `python scripts/parity_ledger.py --check`; `python scripts/audit_capability_gaps.py`; `python scripts/rebuild_ledger_{hermes,openclaw,qubit}.py --check`; `python scripts/parity_inventory.py --check` | Generate the gitignored per-surface ledgers with the three `rebuild_ledger_*.py` generators and the full reference inventory from the read-only reference snapshot (`QUBIT_PARITY_REF_HOME=<ref root> python scripts/parity_inventory.py`). `CAPABILITY_LEDGER_SECTIONS_MISSING`, `REFERENCE_PARITY_INVENTORY_ABSENT` |
| 4 | Full CLI coverage | code + operator input | `python scripts/cli_contract_coverage.py --json`; `python scripts/parity_inventory.py --check`; `tests/test_cli_family_parity8u.py`, `test_cli_family_parity9u.py`, `test_cli_parity_wave1.py`; `docs/FROZEN_TARGET.md` | `scripts/cli_contract_coverage.py` recovers the frozen interface read-only, verifies its CLI contract against `scripts/differential_parity.py`, and diffs reference CLI rows in `docs/generated/parity_inventory.json` (zero MISSING; every GATED row names an exact typed refusal code). Restored the 1:1 `webapp` subcommand parser registration in the fork CLI. `CLI_CONTRACT_ABSENT`, `REFERENCE_PARITY_INVENTORY_ABSENT` |
| 5 | Full dashboard/control coverage | operator/live | `scripts/page_coverage.py --check`; `scripts/controls_e2e_audit.py --scratch`; `scripts/controls_e2e_audit.py --verify-full`; stored `docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json` | **PASS on 2026-12-22**: full isolated scratch sweep 96/96 PASS (no SKIP/GATED/FAIL), all browser-exercised; `page_coverage.py --check` OK; pre-purge OpenClaw manifest recovered read-only from `git show c67424f29^:...` into `docs/generated/`. Harness Gate 5 PASS in `verify5/controls-full`. |
| 6 | Full voice coverage | operator/live | `scripts/voice_inventory_coverage.py --check`; `scripts/parity_oracle_e2e.py --json`; `scripts/audio_qualify.py --all --live`; `tests/test_voice_inventory_coverage.py` | Static fallback covers Qubit controls only (`source_present=false`); live STT/TTS/realtime matrix needs devices/credentials and reference oracle. `REFERENCE_PARITY_INVENTORY_ABSENT`, `LIVE_VOICE_MATRIX_NOT_RUN` |
| 7 | `/chat` terminal verification | operator/live | `tests/test_chat_terminal_parity9u.py` (supporting only); `scripts/hermes_latest_parity_e2e.py`; live `/chat` real-provider session log | Real provider session required; mock/HTTP shell does not pass. `LIVE_REAL_PROVIDER_CHAT_E2E_NOT_RUN` |
| 8 | `/qubit-chat` Brain4 voice verification | operator/live | `tests/test_chat_voice_e2e9u.py`, `tests/test_qubitchat_parity_audit9u.py` (supporting only); live `/qubit-chat` voice log | Real speech-in/out through Brain4 with audio devices/providers. `LIVE_QUBITCHAT_BRAIN4_VOICE_E2E_NOT_RUN` |
| 9 | Local/API model switching | operator/live | `tests/test_model_select_gate9u.py` (supporting only); live provider switching matrix log | Runtime switch per provider pair with follow-up request proof. `LIVE_MODEL_SWITCH_PROVIDER_MATRIX_NOT_RUN` |
| 10 | STT/TTS/realtime switching | operator/live | `tests/test_speech_realtime_profiles.py` (supporting only); `scripts/audio_qualify.py --all --live`; live switching matrix log | Audio hardware plus provider/config matrix. `LIVE_STT_TTS_REALTIME_SWITCH_MATRIX_NOT_RUN` |
| 11 | Migration and rollback | code/test automatable | `bash scripts/migration_rehearsal.sh`; `python scripts/rollback_drill.py --json`; `docs/MIGRATION.md` | Hermetic throwaway migrate/upgrade/rollback/uninstall and feature-flag drill |
| 12 | Packaging and clean install | code/test automatable | `scripts/clean_install_rehearsal.py --check`; `scripts/clean_install_check.sh --require-network`; `scripts/release_qualify.py --build --install --reproduce --unsigned-ok`; `scripts/artifact_install_e2e.py`; `scripts/verify_fresh_install.py`; `docs/V0.0.6-RELEASE-CHECKLIST.md` | Dashboard bundle `frontend/qubit-dist/index.html` and dependency network/toolchain needed; Windows/macOS and signing remain manual. `DASHBOARD_BUNDLE_ABSENT`, `FRONTEND_TOOLCHAIN_UNAVAILABLE` |
| 13 | Security and secret scanning | code/test automatable | `scripts/release_qualify.py --static --json`; `scripts/security_matrix.py --json`; `scripts/release_qualify.py --build --unsigned-ok` | Static tree scan is scoped; built wheel/sdist artifact content scan not run until packaging builds an artifact. `RELEASE_ARTIFACT_SECRET_SCAN_NOT_RUN` |
| 14 | Branding scan | code/test automatable | `scripts/qubit_public_surface_scan.py --json`; `scripts/check_qoffice_brand.py`; `tests/test_branding_runtime_surfaces8u.py`; policy in `docs/BRAND.md`, inventories in `docs/REBRAND_INVENTORY.md` and `docs/QOFFICE-REBRAND-INVENTORY.md` | Allowlisted residual classes are reported; public leaks fail |
| 15 | Deterministic artifacts | code + operator input | Two-run checks for `scripts/route_ownership_matrix.py --out` and `scripts/voice_inventory_coverage.py --out`; `tests/test_rebrand_determinism.py`; `scripts/page_coverage.py --check`; `scripts/identifier_rename.py --check` | Generated route-ownership and OpenClaw upgrade manifest absent; pinned source tree absent; identifier generator depends on purged historical manifest. `PINNED_SOURCE_TREE_UNAVAILABLE`, `GENERATED_ARTIFACT_ABSENT`, `OPENCLAW_UPGRADE_MANIFEST_ABSENT`, `PURGED_REBRAND_MANIFEST_ABSENT` |
| 16 | Full tests | code/test automatable (expensive) | `python -m pytest -q`; frontend `node_modules/.bin/vitest run`; `scripts/run_local_ci.py --job all`; `scripts/final_matrix.py` | Not run by default; requires `--include-expensive` and installed frontend deps; existing `evidence/phase-8/final-matrix-repo.json` is FAIL at an older commit. `EXPENSIVE_CHECK_NOT_RUN`, `FRONTEND_TOOLCHAIN_UNAVAILABLE` |
| 17 | Complete Playwright controls | operator/live | `scripts/controls_e2e_audit.py --scratch`; `scripts/controls_e2e_audit.py --verify-full`; stored `docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json`; raw log `docs/e2e/2026-12-22-controls-full-scratch.log` | **PASS on 2026-12-22**: complete 96-control Playwright sweep including mutation round-trips with net-zero cleanup against an isolated scratch dashboard; stored full-pass artifact verified; harness Gate 17 PASS in `verify5/controls-full`. |
| 18 | Independent read-only verifier | owner/process | Separate read-only verifier process re-runs Gates 1-17 from one evidence root and retains its report | Implementation agent cannot self-certify. `INDEPENDENT_READONLY_VERIFIER_NOT_RUN` |

## Worktree snapshot (2026-12-21)

Run on clean harness commit `778e89487` (base `1aa266d45`) with:

```bash
python scripts/release_gate_18.py --json --out /tmp/release-gate-18.json --log-dir /tmp/release-gate-18-logs
```

Observed: overall **NOT_READY** — **2 PASS** (Gates 11, 14), **1 FAIL**
(Gate 2: regenerated source inventory and vendor manifest are stale), **15
BLOCKED**, **0 NOT_RUN**; release blockers are missing owner decision and
non-PASS Phase 8 release evidence. (Historical snapshot; Gates 5/17 now pass
independently on branch `verify5/controls-full` as recorded above.) Scoped PASS checks also covered Gate 1
runner self-check/tri-surface identity, Gate 2 dependency lock, Gate 4 CLI
family tests, Gate 6 voice coverage fallback/tests, Gates 7-10 supporting
tests, Gate 12 packaging engine tests, Gate 13 static release checks + 21/21
security matrix, and Gate 15 two-run byte-identical route-ownership and
voice-coverage generators.

Re-run the harness for current evidence; do not treat this snapshot as a
release verdict. `evidence/phase-8/owner-release-decision.json` is absent and
`evidence/phase-8/release.json` is not `PASS`.

## Gates 1-4 snapshot (2026-12-22, worktree `verify5/gates-core`)

Run with the pinned tree env override:

```bash
QUBIT_PINNED_HERMES=$HOME/.cache/qubit-pins/hermes-agent \
  python scripts/release_gate_18.py --only 1,2,3,4 --json
```

Observed **3 PASS / 1 BLOCKED**:
- **Gate 1 BLOCKED (operator input only)**: `differential_self_check` PASS,
  `tri_surface_canonical_identity` PASS, `differential_contract_present` PASS
  (read-only `git c67424f29^:docs/differential/INTERFACE.md`),
  `differential_byte_manifest_present` PASS (read-only
  `git c67424f29^:docs/differential/byte_manifest/hermes/HERMES_BYTE_MANIFEST.json`),
  `differential_full_comparison` BLOCKED
  (`DIFFERENTIAL_FULL_COMPARISON_NOT_RUN`: needs the full analyst inventory and
  raw pinned-vs-latest comparison logs).
- **Gate 2 PASS**: source inventory check, vendor manifest check, dependency
  ledger check and source-inventory tests all pass with the pinned Hermes tree.
- **Gate 3 PASS**: three generated ledger sections validate via
  `gap_ledger.py --require-all --json`; `docs/generated/parity_inventory.json`
  is generated from the read-only reference snapshot (`088f657e`).
- **Gate 4 PASS**: read-only frozen interface CLI contract verified against the
  runner; reference CLI inventory has 386 rows = 377 PORTED / 9 GATED typed
  refusals / 0 MISSING.

The ledgers and `docs/generated/parity_inventory.json` are gitignored
regenerable artifacts; generate them before running Gates 3-4 on a fresh
worktree (each generator is deterministic):

```bash
python scripts/rebuild_ledger_hermes.py
python scripts/rebuild_ledger_openclaw.py
python scripts/rebuild_ledger_qubit.py
QUBIT_PARITY_REF_HOME=<read-only ref root> python scripts/parity_inventory.py
```
