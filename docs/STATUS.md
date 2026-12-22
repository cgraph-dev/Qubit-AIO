# Qubit status

Updated 2026-12-22. Replace stale entries here each session. Store long run logs with their evidence.

## 18-gate core worktree `verify5/gates-core` (base `1e2dfdb1c`) — Gates 2-4 PASS, Gate 1 operator-blocked (2026-12-22)

Worktree only (`/tmp/opencode/wt-agent5-gates-core`), no live restarts/mutations.
`QUBIT_PINNED_HERMES=$HOME/.cache/qubit-pins/hermes-agent python scripts/release_gate_18.py --only 1,2,3,4 --json`
→ **3 PASS / 1 BLOCKED**:
- **Gate 1 BLOCKED (operator input only)**: self-check and tri-surface PASS; frozen
  `docs/differential/INTERFACE.md` and `HERMES_BYTE_MANIFEST.json` pass new
  read-only `eafb54e26^` recovery validation (nothing recreated in tree);
  `differential_full_comparison` remains `DIFFERENTIAL_FULL_COMPARISON_NOT_RUN`
  requiring the full analyst inventory and raw pinned-vs-latest logs.
- **Gate 2 PASS**: `source_inventory.py --check` and
  `hermes_vendor_manifest.py --check` pass with the pinned Hermes cache tree
  (`scripts/hermes_byte_manifest.py` durable candidate too); generated source
  inventory/omissions, vendor manifest and finish-line provenance refreshed from
  the real pinned trees.
- **Gate 3 PASS**: three `rebuild_ledger_*.py` generator outputs validate with
  `gap_ledger.py --require-all --json` (2769 rows: 2472 IMPLEMENTED, 116
  SAFE_EQUIVALENT, 66 OPERATOR_ONLY, 1 OPERATOR_ONLY_ARCHITECTURE, 53 MISSING,
  61 UNVERIFIED); `docs/generated/parity_inventory.json` generated from the
  read-only reference snapshot `088f657e` (1436 rows; 5 non-CLI MISSING remain
  outside Gate 4).
- **Gate 4 PASS**: new `scripts/cli_contract_coverage.py` recovers the frozen
  interface read-only, verifies the runner CLI contract, and diffs reference CLI
  rows: **386 rows = 377 PORTED / 9 GATED typed refusals / 0 MISSING**. Restored
  the missing 1:1 `webapp` parser registration in `qubit_runtime/qubit_cli/main.py`
  (`qubit agent webapp --help`), tracked in the regenerated vendor manifest.
- Fixed `differential_parity.py --help` to exit 0 instead of 2; pinned-tree env
  selectors added for source/vendor/byte/manifest and
  `QUBIT_PARITY_REF_HOME`/`QUBIT_REFERENCE_HOME`; Qubit CLI subprocesses in
  `parity_inventory.py` now use the worktree fork tree.

Focused tests: `tests/test_gate_core_contracts.py` + `tests/test_release_gate_18.py`
+ `tests/test_generator_durable_source_wave25.py` → 38 passed; differential
runner CLI slice 3 passed; source-inventory/provenance/vendor-runtime slice 32
passed, 2 skipped; CLI family/parity/inventory slice 245 passed, 4 skipped.
Still not a release `VERIFIED` verdict; Gate 1 full comparison plus Gates 5-18
remain open.

## Full isolated scratch control sweep — Gates 5/17 closed in harness (branch `verify5/controls-full`, base `1e2dfdb1c`) — NOT VERIFIED (2026-12-22)

Complete 14-page/96-control browser sweep run against a disposable isolated scratch dashboard (real built SPA served by a fresh `voicebridge.webui.WebUI` on an ephemeral loopback port, throwaway `HOME`/`XDG_*`/`QUBIT_HOME`/state; no live `:8890` state/config/secrets touched, no service restart). All 96 controls exercised through Chromium with seeded fixtures and net-zero cleanup: **96 PASS / 0 FAIL / 0 GATED / 0 SKIP**.

Changes:
- `scripts/controls_e2e_audit.py`: new `--scratch` full mode boots/seeds/stops the disposable dashboard (fixtures: local stdio MCP echo server, disposable pairing roster, archived session restore fixture, project/skills/logs/checkpoints, webhooks enabled, env reference, analytics model row, active terminal profile, per-verb gateway supervisor status fixture), plus fixture flags (`--mcp-fixture`, `--pairing-*`, `--session-restore-id`) and `--verify-full` artifact validator. `sessions_restore_skip` now actually restores a designated archived fixture in scratch mode; MCP fixture accepts local stdio as well as loopback URL. Expected refusals that are the contractual control outcome (`files_path_policy`, channel offer/gateway deny confirmations) are `E2E_PASS` only after the refusal + untouched canonical state + approved-path reload / cancellation were verified; `--verify-full` requires all rows `E2E_PASS`, `browser: true`, loopback non-`:9119` target, and a build stamp.
- `scripts/release_gate_18.py`: Gates 5 and 17 now verify the full controls artifact (`--verify-full`), and Gate 5 also runs `page_coverage.py --check` plus the restored OpenClaw manifest prerequisite. `python3 scripts/release_gate_18.py --only 5,17 --json` reports **Gate 5 PASS (4/4) and Gate 17 PASS (2/2)**; selected-gate summary PASS=2 / BLOCKED=0 / FAIL=0.
- Restored generated inputs: `docs/generated/QUBIT_OPENCLAW_UPGRADE_MANIFEST.json` byte-for-byte from pre-purge history via `git show eafb54e26^:...` (read-only recovery, not re-authored; `docs/archive/` untouched) and regenerated `docs/generated/QUBIT_PAGE_COVERAGE_2026-09-21.json` (`page_coverage.py --check` OK; 3,961 rows, 548 source controls, OpenClaw 434/434 terminal).
- Scratch UI regression: added explicit wait for the asynchronously loaded Skills heading/toggle in `test_skills_list_and_toggle_requires_confirmation`; focused scratch slice **19 passed / 37 deselected**. Unit/artifact/gate tests **39 passed / 1 deselected**.

Evidence:
- `.venv/bin/python scripts/controls_e2e_audit.py --scratch --out docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json` → `total=96 PASS=96 GATED=0 FAIL=0 SKIP=0`; `--verify-full` → OK; served build stamp `0daba820a` (`source_dirty: false`, frontend source identical to base).
- `.venv/bin/python scripts/page_coverage.py && .venv/bin/python scripts/page_coverage.py --check` → check OK (revision-independent).
- `python3 scripts/release_gate_18.py --only 5,17 --json` → both gates PASS.
- Focused tests: `tests/test_controls_e2e_audit.py tests/test_controls_e2e_audit_gate9v.py tests/test_release_gate_18.py` → 39 passed, 1 deselected; scratch slice command in `docs/e2e/2026-11-22-dashboard-cli-audit-results.json` key `controls_full_scratch_2026_12_22` → 19 passed.
- Raw full-sweep log: `docs/e2e/2026-12-22-controls-full-scratch.log`; evidence entry: `docs/e2e/2026-11-22-dashboard-cli-audit-results.json#controls_full_scratch_2026_12_22`.

Still not a release `VERIFIED` verdict. Residual blockers: other 18-gate items remain structurally blocked (purged differential contract/byte manifest/upstream comparison gates 1/4, reference inventories 3/6, live voice/provider/model-switch/STT-TTS matrices 7–10, purged rebrand manifest/resource 15, retained independent verifier 18); operator/device follow-ups remain physical pairing and shared/dedicated service lifecycle, real plugin OAuth/revocation with an approved account, and native macOS/Windows qualification; action-by-action read-backs beyond the 96-control 14-page harness remain broader follow-up work. No live `:8890` state was mutated.

## Gates 6-10 live matrix advance (branch `verify5/live-matrix`, base `1e2dfdb1c`) — NOT VERIFIED (2026-12-22)

Added bounded non-destructive harness `scripts/live_gates6_10_matrix.py` (+ `tests/test_live_gates6_10_matrix.py`) and recorded `evidence/live-gates-6-10-2026-12-22/report.json`: live config/state/runtime/env hashes stayed byte-identical, no live service restart/PTY/chat-session/config write, no token or audio bytes recorded. All five gates remain **BLOCKED** (0 failed checks) because operator/hardware steps were not exercised; this is not a release verdict.

Proven live evidence:
- **Gate 6** — regenerated reference parity inventory read-only from the isolated `127.0.0.1:9119` oracle snapshot (`docs/generated/parity_inventory.json`, gitignored): **1,447 rows, 1,325 PORTED / 104 GATED / 18 MISSING**. Reference-row voice coverage (`docs/generated/voice_coverage.json`, `voice_inventory_coverage.py --check` OK): **835 real / 79 guard / 533 unresolved (57.71% real)**, **0 dead backends**; Qubit controls **557 real / 67 guard / 27 unresolved** (reference page/route heuristic rows are the unresolved gap; not weakened). Live `voice_commandability_e2e.py` **PASS** (562 ops: 521 real / 41 guard / 0 unresolved, gaps 0); default `parity_oracle_e2e.py` **PROBES_MATCH** (36 PARITY / 5 QUBIT_ONLY). Extended reference-inventory probe after the brand-rename fix: **0 MISSING / 0 DIVERGED / 88 PARITY / 5 GATED / 30 QUBIT_ONLY / 35 REFERENCE_NOT_OK**.
- **Gate 7/9 fix** — `voicebridge/providers/frontier.py` `_looks_like_refusal` misclassified every successful OpenAI-shaped response carrying `"refusal": null` as `CONTENT_REFUSED` (proved against live `opencode-go/deepseek-v4.1-flash-fast`). Fixed + 3 regression tests; real API request now returns `pong` (`tests/test_packet8q.py` 49 passed). Live `/chat` PTY real-provider session remains operator-blocked and must wait for deploy of this fix.
- **Gate 7/9 feasible matrix** — isolated copy of live config/profiles (`tempfile`, live files unchanged): real canonical switch API->local->API with follow-up provider requests **PASS** (`opencode-go/deepseek-v4.1-flash-fast` 862 ms / 488 ms and local `strata` `qwen4-35b-a3b-gsq-rco-iq2_s` 178 ms; all replied `pong`). Live runtime switch itself not performed (non-destructive constraint).
- **Gate 8/10 local audio** — live `/agent/api/audio/speak` (piper) -> `/agent/api/audio/transcribe` (sherpa-parakeet) roundtrip **PASS**, transcript `"Qubit local speech round trip check."`; `/api/audio/stt/status` cached parakeet online; `/api/audio/voice-live/status` chained/gpt-live-1 available. Hermetic `audio_qualify.py --all --dry-run --state-dir /tmp/...` **OK**. Live `/api/audio/status` reports mic `MISSING` ('Scarlett 2i2 4th Gen: USB Audio' not present in the live service process; a fresh worktree process enumerates it present — live service/venv discrepancy left for operator). Isolated speech-profile switch matrix STT/TTS/realtime **PASS** (session select + clear restore defaults; realtime external egress gated/allowlisted).
- **Gate 6 oracle harness fix** — `scripts/parity_oracle_e2e.py` now uses inventory `qubit_route_path` for brand-renamed rows (reference `/api/hermes/update/check` -> Qubit `/api/qubit/update/check`); false `MISSING` removed, 2 regression tests added (`tests/test_parity_oracle_e2e.py` 14 passed).

Residual blockers: live `/chat` PTY real-provider session after deploying the frontier fix; live `/qubit-chat` Brain4 speech-in/speech-out with audio devices (live mic status MISSING); live backend model-switch matrix; live STT/TTS/realtime switching + speaker/mic output verification; reference-row voice coverage 533 unresolved; reference inventory 18 MISSING rows outside Gates 6-10. Focused tests: `tests/test_packet8q.py tests/test_parity_oracle_e2e.py tests/test_live_gates6_10_matrix.py tests/test_voice_commandability_coverage.py tests/test_release_gate_18.py` -> **88 passed**; `scripts/release_gate_18.py --only 6,7,8,9,10` -> all BLOCKED with Gate 6 prerequisite now PASS.

## Live ENV blockers cleared, persistent read-only oracle, signing audit (branch `verify5/env-signing`, base `1e2dfdb1c`, 2026-12-22)

Operator-state work only; no product code, frozen evidence or owner decision edited. Backups saved under `/home/trick/.local/state/qubit-voicebridge/runtime/backups/env-signing-20261222T013244Z/` (`config.yaml`, `env`, `jobs.json`, `gateway_state.json`, `voice.yaml`). Disabled WhatsApp in the live runtime config (`platforms.whatsapp.enabled: false`, home channel removed) and runtime `.env` (`WHATSAPP_ENABLED=false`, home-channel lines commented); updated cron jobs `7dae6936cff9` (Horizon), `721c3d035c22` (Daily watch) and `41b6cecf3993` (Reminders) to `telegram:8153897846` and cleared the stale failed delivery state; removed the stale `whatsapp` entry from `gateway_state.json`; restarted `qubit-gateway.service` (`active`, `gateway_state=running`). Live `/agent/api/status` is `overall=ok` with telegram/discord/api_server connected. `hermes_latest_parity_e2e.py` (`--browser auto --inspect-processes --include-post-pin`): **48 PASS / 1 FAIL / 1 ENV / 0 OWNER / 0 SKIP**; `ENV-GATEWAY` PASS, `ENV-CRON` PASS (`jobs=7, delivery_failed=0`), `ENV-SERVICE` PASS; `WORKING-1` failed on a transient `/api/analytics/usage` timeout and `ENV-TUI` reports one pre-existing live `ui-tui` child started `01:43`. Created durable oracle copy `/home/trick/.local/share/qubit-reference-oracle/` (source, web dist, isolated state, logs) and user unit `qubit-reference-oracle.service` (enabled, active, loopback `127.0.0.1:9119`); restart verified and `parity_oracle_e2e.py` reports **PROBES_MATCH** (36 PARITY / 5 QUBIT_ONLY / 0 MISSING / 0 GATED / 0 DIVERGED over 41 probes). Release signing remains `NOT_CONFIGURED`: no `config/release-signer.fingerprint`, `RELEASE_SIGNER_FINGERPRINT` unset, default GPG keyring has no secret keys; owner must provision an approved key/fingerprint or keep the explicit `--unsigned-ok` unsigned policy. Not a release `VERIFIED` verdict.

## Final release-evidence PASS at frozen commit `0daba820a` — NOT fully VERIFIED (2026-12-22 02:00 EET)

Frozen product/test commit `0daba820a365131684f687b27e839a9f639e98a3`, tree `8e463830dfa367f8391df798da0572cdcd1e19f5`. Evidence commits after it update only evidence/report records. Dashboard built at `0daba820a` (`source_dirty: false`); `qubit-voicebridge.service` and `qubit-gateway.service` restarted `READY`; isolated reference dashboard running on `127.0.0.1:9119` (pinned snapshot copy, isolated `HOME`/`HERMES_HOME`/`XDG`).

Final evidence:
- **Release evidence gate: PASS** — `scripts/verify_evidence.py evidence/phase-*/manifest.json` PASS (9/9); `scripts/release_evidence.py` default now binds to the final-matrix frozen commit/tree and reports `PASS`, missing `[]`, problems `[]`; owner decision `evidence/phase-8/owner-release-decision.json` is present, `signed_by: Burca Lucas`, `role: owner`, `decision: APPROVED`, matching frozen commit/tree. `scripts/acceptance/phase-8.sh` PASS; final Office matrix PASS **1,453 passed / 0 failed** at the frozen commit.
- **Full repo-wide pytest: PASS** — 1,497 files, **20,000 passed / 0 failed / 391 skipped** (macOS/Windows platform-gated lanes) with `-j 6 --file-timeout 600 --file-retries 1` (`/tmp/repo_matrix_final6.log`).
- **Full frontend Vitest: PASS** — 232 files, **1,726 passed** (`/tmp/full_vitest_final2.out`).
- **Local CI all: PASS** — workflow-lint, lockfiles (isolated npm 11.17.0), runtime-smoke, frontend, bootstrap-tests, release-qualification (18/18 checks, reproducible build), install-e2e (`/tmp/local_ci_final2.json`).
- **Live controls:** read-only audit on build `0daba820a`: **73 PASS / 0 FAIL / 1 GATED / 22 SKIP** over 96 controls; 0 non-GET requests; GATED is `/files` path policy; all 22 SKIP controls have scratch-WebUI browser coverage.
- **Live voice:** `voice_commandability_e2e.py` PASS — 562 voice ops (521 real / 41 guard / 0 unresolved), `gaps: 0`, 54 examples; `voice_inventory_coverage.py --check` exits 0.
- **Live parity:** 48 PASS / 0 FAIL / 0 OWNER / 0 SKIP / **2 ENV** — `ENV-GATEWAY` WhatsApp logged out and `ENV-CRON` WhatsApp-dependent delivery failures; `ENV-SERVICE`/`ENV-TUI` PASS.
- **Oracle parity:** `parity_oracle_e2e.py` vs live `127.0.0.1:9119`: **PROBES_MATCH** — 36 PARITY / 5 QUBIT_ONLY / 0 MISSING / 0 GATED / 0 DIVERGED over 41 probes.
- **Stable regression fixes:** full repo matrix failures eliminated (branding hashes, provenance/inventory baseline, pinned Hermes cache, ledger fixed point, stale manifest/review artifacts, chat abandoned-stream persistence, native ASR/TTS load in `status`, vendor concurrency flake, dead-code artifact-only registration); `gate_all.py --fast` PASS; doc citations OK.

Still not a full `VERIFIED` verdict:
- 18-gate harness remains **NOT_READY** because it includes live/operator/process gates that are structurally blocked: purged differential contract/byte manifest/full upstream comparison (gates 1/4), full reference inventory (3/6), full mutation-capable Playwright sweep (5/17), live provider/Brain4/model-switch/STT-TTS matrices (7–10), purged rebrand manifest (15), and retained independent-verifier gate record (18). Gate 15 timeout was corrected (600s) but the rebrand determinism test is intentionally slow (~350s).
- Live ENV remaining: re-pair WhatsApp or disable/update the two WhatsApp-dependent cron delivery targets (`ENV-GATEWAY`/`ENV-CRON`).
- Release signing: `config/release-signer.fingerprint`/GPG secret key absent; artifacts remain explicitly unsigned-policy approved (`--unsigned-ok`).
- Operator/external items remain in `docs/OPEN_THREADS.md`: physical pairing/service ownership, real plugin OAuth/revocation, native macOS/Windows upgrade qualification, Office session/vault acceptance.

## Eight-agent verification pass merged and deployed at `d645cb8f6` — NOT VERIFIED (2026-12-21 20:10 EET)

Merged `verify2/ci-toolchain` (`b4e487f29`), `verify2/provenance` (`9ca527b6d`), `verify2/release-evidence` (`ffc2f2a6b`), `verify2/gates18` (`9816e7245`), `verify2/voice-oracle` (`4c1194608`), `verify2/controls-e2e` (`4c0a72305`), and `verify2/repo-matrix` (`d645cb8f6`) into `fix/release-installed-import-contract` (concurrent relay docs commits preserved). Merged validation: `gate_all.py --fast` PASS; 192 focused tests across release-gate-18, phase8_release, local CI/workflow, voice, oracle, controls → `192 passed, 1 deselected`; `verify_doc_citations.py` OK; local CI `lockfiles` PASS using isolated npm `11.17.0` (host npm `10.9.8` still reported truthfully when no toolchain is configured). Dashboard rebuilt at `d645cb8f6` (`source_dirty: false`); voicebridge/gateway restarted READY.

Fresh deployed evidence:
- Read-only controls (`controls_e2e_audit.py --base http://127.0.0.1:8890 --read-only`): **73 PASS / 0 FAIL / 1 GATED / 22 SKIP** over 96 controls; GATED is expected `/files` `files_path_policy`; 0 non-GET requests; target build `d645cb8f6`. All 22 remaining live-read-only SKIP controls now have scratch-WebUI browser coverage plus read-backs (`19 passed` focused UI slice); MCP enable refreshes invocation state without reload.
- Live voice commandability (`voice_commandability_e2e.py --qubit http://127.0.0.1:8890 --json`): **PASS**, `ops_catalog_match: true`, `voice_ops: 562`, `voice_real: 521`, `voice_guard: 41`, `voice_unresolved: 0`, `gaps: 0`, `voice_edit_examples: 54`; blank legacy examples fixed and deployed. Coverage fallback `--check` exits 0 (`rows=613 real=546 guard=67 unresolved=0 dead_backends=0`).
- Live parity (`hermes_latest_parity_e2e.py --base http://127.0.0.1:8890 --browser auto --inspect-processes --include-post-pin --json`): **48 PASS / 0 FAIL / 0 OWNER / 0 SKIP / 2 ENV**; `ENV-GATEWAY` WhatsApp logged out, `ENV-CRON` one remaining delivery failure (`Daily watch video (12-video rotation)`); `ENV-SERVICE`/`ENV-TUI` PASS.
- Read-only temp oracle probe from the pinned snapshot (`088f657e`) with isolated home, then stopped: 41 probes, `36 PARITY / 4 QUBIT_ONLY / 1 REFERENCE_NOT_OK / 0 MISSING / 0 GATED / 0 DIVERGED`. `127.0.0.1:9119` remains down and no persistent operator reference install exists; live STT/TTS/microphone commandability remains unverified.
- 18-gate harness (`scripts/release_gate_18.py`, `tests/test_release_gate_18.py` 15 passed) recovered the purged contract and maps all 18 gates with typed blockers; safe run verdict **NOT_READY** (2 PASS, 1 FAIL, 15 BLOCKED) — no fabricated PASS.
- Release-evidence refresh guards added (`scripts/refresh_evidence.py`, `capture_task_evidence.py`); `tests/phase8_release` **73 passed**; bounded P0-02 refreshed genuinely; remaining task evidence/phase manifests stale; `P8-05-release.json` still inconsistent and owner decision absent.
- Provenance fixes: focused suites `1 failed, 94 passed, 22 skipped`, related `102 passed, 9 skipped`; vendor manifest/inventory regenerated byte-identically from pinned tree; remaining failure is stale inventory terminal fixed-point (57 open rows requiring owner disposition/closing, not weakened).
- Repo-wide matrix: full run before final test-race fix (`7fe9a9e45`): **19,906 passed / 11 failed / 3 errors / 393 skipped** across 1,494 files; residual is provenance/vendor-manifest/inventory/rebase drift, pinned-cache absence, and full-load flakes; **full matrix not rerun after final fix/merge and not green**.
- Independent verifier: **NOT VERIFIED**; owner-signed `evidence/phase-8/owner-release-decision.json` absent; historical Phase 8 manifests/release `BLOCKED`/`FAIL` and stale; no green repo-wide matrix; 18-gate/`:9119`/live STT-TTS/control open rows remain; release signing fingerprint/key absent and artifacts remain unsigned-policy approved (`--unsigned-ok`); `docs/OPEN_THREADS.md` operator items remain.

Still not a release `VERIFIED` verdict. Required before VERIFIED: refresh/freeze evidence at a clean candidate commit, green repo-wide matrix and 18-gate closure, persistent operator reference dashboard for oracle parity plus live voice/STT/TTS checks, owner-signed Phase 8 decision and signing-policy resolution, cleared `ENV-GATEWAY`/`ENV-CRON`, and remaining operator/native/OAuth/physical-pairing items.

## Local CI website npm toolchain selection (branch `verify2/ci-toolchain`, base `1aa266d45`) — NOT VERIFIED (2026-12-21)

Closed the local CI `lockfiles` toolchain blocker without weakening
`engine-strict`. `scripts/run_local_ci.py` now selects the website lockfile npm
in this order: `--website-npm`, `QUBIT_WEBSITE_NPM`, host `npm >= 11.17.0`, then
an isolated toolchain at
`${QUBIT_NPM_TOOLCHAIN_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/qubit/npm-toolchains}/11.17.0`
(`bin/npm` or `node_modules/.bin/npm`). It probes the selected binary's version,
reports a configured older npm as DEGRADED, records the selected website npm
path/version/source in the report toolchain block, and prints the exact
isolated provisioning command when none is available. The four other lockfiles
still use host npm and keep the hosted `10.9.8` pin warning.

Evidence (worktree only, no service restarts):
- Provisioned isolated `npm@11.17.0` at `$HOME/.cache/qubit/npm-toolchains/11.17.0`
  and `/tmp/opencode/qubit-npm-toolchains/11.17.0` via `npm install --global
  --prefix ... npm@11.17.0` (no repo files added).
- `.venv/bin/python scripts/run_local_ci.py --job lockfiles --json` → PASS
  (host npm 10.9.8 for four lockfiles; isolated npm 11.17.0 for
  `qubit_runtime/website`; source `isolated-toolchain`); explicit
  `--website-npm` and `QUBIT_NPM_TOOLCHAIN_CACHE` runs also PASS.
- `.venv/bin/python scripts/run_local_ci.py --job workflow-lint --json` → PASS
  (actionlint 1.7.12 + workflow security policy).
- `.venv/bin/python -m pytest -q tests/test_run_local_ci.py tests/test_workflow_security.py`
  → `53 passed` (31 local-CI tests incl. isolated discovery, explicit old-npm
  refusal, detection precedence, report fields).
- `python3 scripts/verify_doc_citations.py` → OK.

Release signing remains owner-blocked: `config/release-signer.fingerprint` is
absent, `RELEASE_SIGNER_FINGERPRINT` is unset,
`voicebridge.release.artifact_signature_status()` reports `NOT_CONFIGURED`
(gpg available, no approved fingerprint), default gpg keyring has no secret
key, and `evidence/phase-8/owner-release-decision.json` is missing. Local CI
still uses `--unsigned-ok` and is **NOT VERIFIED** for release.

## Merged parallel-agent verification refresh at `72b1d700c` — NOT VERIFIED (2026-12-21 03:35 EET)

Merged `verify/repo-matrix` (`267c212d4`), `verify/voice-oracle` (`3fa8b6d49`), and `verify/control-e2e` (`1eb6f2448`) into `fix/release-installed-import-contract` (`283bf7ef5`, `975a4afb7`, `72b1d700c`, preserving concurrent relay docs commits). Dashboard rebuilt at `72b1d700c` (`source_dirty: false`); `qubit-voicebridge.service` and `qubit-gateway.service` restarted `READY`; no stale `ui-tui` children.

Evidence:
- Static: `.venv/bin/python scripts/gate_all.py --fast` → PASS (import 29/0, entry-point HARD 0, lazy clean, shadowed defs 17 known / 0 new); `python3 scripts/verify_doc_citations.py` → OK.
- Focused merged suites: `tests/test_voice_commandability_coverage.py`, `tests/test_parity_oracle_e2e.py`, `tests/test_controls_e2e_audit.py`, `tests/test_controls_e2e_audit_gate9v.py`, `tests/test_packet8k.py` → `102 passed, 1 deselected`.
- Fresh read-only control audit (`scripts/controls_e2e_audit.py --base http://127.0.0.1:8890 --read-only --out docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json`): `PASS 72 / E2E_FAIL 0 / E2E_GATED 1 / E2E_SKIP 23` over 96 controls across 14 pages; 0 non-GET requests; target build `72b1d700c93e13f449f9458094842ca5fb9216f6`. `/models` `models_aux_reset_cancel` now passes after deploying `408042ef9`; stale `/skills` failure gone; only GATED is `/files` `files_path_policy`; SKIP rows remain not passed.
- Live parity verifier (`scripts/hermes_latest_parity_e2e.py --base http://127.0.0.1:8890 --browser auto --inspect-processes --include-post-pin --json`): `PASS 48 / FAIL 0 / OWNER 0 / SKIP 0 / ENV 2` over 50 IDs; all 20 pages PASS; `ENV-SERVICE`/`ENV-TUI` PASS. ENV only: `ENV-GATEWAY` WhatsApp logged out/degraded and `ENV-CRON` two WhatsApp-dependent `delivery_failed` jobs (`/tmp/parity_final_merged.json`).
- Repo-matrix branch: initial full matrix (1492 files, ~17k tests) `19,548 passed / 147 failed / 12 errors / 461 skipped`; bounded 86-file rerun after branch fixes left 11 failed tests + 3 setup errors across 8 files/1 error file, classified as shared-main-venv/systemd/pinned-cache environment or historical vendor-manifest/inventory/rebase drift. **Full repo-wide matrix was not rerun after fixes; still not green.**
- Voice/oracle branch: `127.0.0.1:9119/?profile=default` still connection-refused (`ORACLE_UNAVAILABLE`); `scripts/parity_oracle_e2e.py` reports BLOCKED (exit 3) rather than inventing probes; `scripts/voice_inventory_coverage.py --check` exits 0 with in-memory Qubit-control render `rows=613 real=557 guard=56 unresolved=0 dead_backends=0` (`source_present=False`); live STT/TTS voice-path commandability remains unverified.

Still **NOT VERIFIED**: owner-signed `evidence/phase-8/owner-release-decision.json` missing; no green repo-wide matrix at this commit; 18-gate/`:9119` oracle/live voice/control open rows remain open; local CI remains toolchain-degraded; artifacts are unsigned-policy approved (`--unsigned-ok`).

## Voice-command coverage + reference-oracle harness (2026-12-21, branch `verify/voice-oracle`) — NOT VERIFIED

Worked only in `/tmp/opencode/wt-agent-voice-oracle` based on `b93f27f86`.
Read-only oracle probe: `curl http://127.0.0.1:9119/?profile=default` failed
with connection refused (exit 7 / HTTP 000); only `127.0.0.1:8890` is
listening and `~/.hermes` is absent. The live `:9119` comparison therefore
remains **BLOCKED — ORACLE_UNAVAILABLE**, not a parity pass and not release
`VERIFIED`.

Changes:
- `scripts/parity_inventory.py` now builds each Qubit catalog control's
  `voice_intent` from its declared production entry example (Tier-1 id,
  Tier-2 `voice_guard`, or guard entry) instead of a heuristic word-order
  phrase, removing 40 false `unresolved` rows.
- `scripts/voice_inventory_coverage.py` falls back to the live Qubit control
  catalog via `parity_inventory.build_controls()` when the gitignored
  `docs/generated/parity_inventory.json` is absent, records
  `source_present: false`, rejects a missing explicit `--inventory` path, and
  lets `--check` validate the in-memory render without writing when neither
  generated artifact exists. Added `tests/test_voice_commandability_coverage.py`.
- Added read-only reference-oracle comparison harness
  `scripts/parity_oracle_e2e.py` and hermetic tests
  `tests/test_parity_oracle_e2e.py`: loopback GET-only, refuses non-loopback
  targets and off-loopback redirects, never reads/writes `~/.hermes`, never
  records tokens, compares shared pages + core APIs (+ optional inventory GET
  routes), and reports `BLOCKED`/`ORACLE_UNAVAILABLE` (exit 3) with exact
  commands when the oracle is absent. Documented in `docs/PARITY.md` and
  `docs/OPEN_THREADS.md`.

Evidence (focused, this worktree):
- `PYTHONPATH=qubit_runtime:. .venv/bin/python -m pytest -q tests/test_voice_coverage_report.py tests/test_voice_inventory_guide9u.py tests/test_voice_commandability_coverage.py tests/test_parity_oracle_e2e.py tests/test_voice_commands8tf.py::test_cli_families_all_mapped_with_voice_or_reason tests/test_voice_coverage_wave3.py::test_every_cli_family_has_a_voice_surface_or_typed_reason tests/test_voice_coverage_wave4.py::test_every_cli_family_has_a_voice_surface_or_typed_reason tests/test_voice_parity_gap8u.py::test_tier2_voice_claims_have_registry_entries` → `30 passed`.
- `.venv/bin/python -m pytest -q tests/test_rebase_gate_runner.py` → `10 passed`;
  `bash scripts/rebase_gate.sh --dry-run --only artifacts` → PASS (including
  `voice_inventory_coverage.py --check`).
- `PYTHONPATH=qubit_runtime:. .venv/bin/python scripts/voice_inventory_coverage.py --check` → exit 0, in-memory fallback render: `rows=613 real=557 guard=56 unresolved=0 dead_backends=0` (Qubit controls only, `source_present=False`).
- `PYTHONPATH=qubit_runtime:. .venv/bin/python scripts/parity_oracle_e2e.py --json` → exit 3, `verdict=BLOCKED`, `oracle.code=ORACLE_UNAVAILABLE`, blocker `<urlopen error [Errno 111] Connection refused>`; no probes fabricated.
- `python3 scripts/verify_doc_citations.py` → OK.

Remaining voice/oracle blockers:
- Restore/start the operator-owned read-only reference dashboard at
  `http://127.0.0.1:9119/?profile=default` (the harness never starts it), then
  run `PYTHONPATH=qubit_runtime:. .venv/bin/python scripts/parity_oracle_e2e.py --json`
  and resolve any `MISSING`/`GATED`/`DIVERGED` probes. Oracle source/install
  absence also prevents generating a full reference-row
  `docs/generated/parity_inventory.json`; the measured voice coverage above is
  Qubit-control coverage, not reference-row coverage.
- Full voice-commandability through the live voice/STT/TTS path remains
  unverified beyond the focused registry/resolution tests; no live reference
  capability set could be compared in this session.

## Read-only controls and parity refresh (deployed at `72b1d700c`, 2026-12-21 03:30 EET) — NOT VERIFIED

Merged branch `verify/control-e2e` (`408042ef9`, `b781bcc59`, evidence refresh) and deployed at `72b1d700c`; dashboard rebuilt `source_dirty: false`, voicebridge/gateway restarted `READY`. Fresh read-only audit covered 96 controls across 14 pages: **72 PASS / 0 FAIL / 1 GATED / 23 SKIP**, 0 non-GET requests, target build `72b1d700c`. Stale `/skills` failure gone; `/models` `models_aux_reset_cancel` now passes after `408042ef9` portal fix. GATED: `/files` `files_path_policy` (`FILES_OUTSIDE_ROOT`). SKIP rows remain not passed (12 read-only mutation skips, live-mutation-disabled profile/webhook controls, pairing/MCP fixture-gated controls, sessions restore skip).

Audit/test fixes: strict read-only mode with skip metadata, served-build stamp, plugin picker `aria-expanded` wait race, async channel control wait, read-only webhook dialog coverage, model reset failure no longer masked, background memory-provider GET attribution; focused controls tests **21 passed, 1 deselected**; ModelsPage Vitest **8 passed**; `tsc -b --noEmit` exit 0. Historical `docs/e2e/2026-11-22-dashboard-cli-audit-results.json` open rows remain open: action-by-action browser readbacks, physical pairing/service lifecycle, real plugin OAuth + Media Studio pin, native macOS/Windows qualification. No physical pairing, OAuth or native acceptance was invented.

Remaining blockers: clear `ENV-GATEWAY`/`ENV-CRON`, resolve historical control open rows, and complete prior owner/release-gate items (owner release decision, repo-wide green matrix, 18-gate/reference-oracle/voice checks).

## Release-gate verification at `280ad7ef0` — NOT VERIFIED (2026-12-21 00:15 EET)

Verified commit `280ad7ef0a4667a9be62be8b1609a4e96d71f4b9` on a clean worktree. Merged the gate repairs (`fix/gate-deps` `b5520e069`, `fix/dedupe-defs` `6822101a9`) and isolated import probes from installed dependency state (`a5f950df9`). Preserved the concurrent `/chat` model-picker work (`f225d5906`, external `fbf45358d` and docs commits) separately. Fixed full-frontend/CI baseline failures (clipboard helper use, Manga plugin-heading ornaments, stale send-button test expectation, CSS `var(--lag, 0s)` fallback, i18n wait) and pinned `desktop-upstreams.yml` actions; fixed release packaging checks (sanitized packaged doc home paths, Pillow/PIL alias, bundled `report_md`/optional `docx` allowlists) and Office scale verifiers/routes so the 100-floor scale fixture stays explicit while product remains 5 floors.

Evidence:
- `scripts/gate_all.py --fast`: PASS — import gate 29/0, entry-point HARD 0, lazy imports clean, shadowed defs 17 known / 0 new (`/tmp/gate_all_280.json`).
- Full local CI in isolated clean worktree at `280ad7ef0`: all jobs pass — workflow-lint, runtime-smoke, frontend (typecheck/tests/build, 1724 Vitest passed), bootstrap-tests, release-qualification (18/18 checks, byte-identical rebuild), install-e2e. Overall verdict `DEGRADED` only because local `lockfiles` skips `qubit_runtime/website` dry-run: npm 10.9.8 vs `>=11.17.0` requirement (`/tmp/local_ci_final.json`).
- Bounded Office final matrix: PASS, `1418 passed`, 0 failed, clean tree, commit `280ad7ef0`, tree `423ecd5b6555d54c7b069ca09d66f7b7647ede89`; explicitly Office scope, not repo-wide (`/tmp/final_matrix_280.json`).
- Frozen target: `AT TARGET` — 0 production missing; 12 test-only short-port symbols in 4 files (`/tmp/frozen_target_280.txt`).
- Doc citations: `python3 scripts/verify_doc_citations.py` OK.
- Dashboard rebuilt at `280ad7ef0` (`source_dirty: false`); `qubit-voicebridge.service` restarted `00:06:15 EET` (`READY`), `qubit-gateway.service` restarted `00:08:39 EET`; no stale `ui-tui` children.
- Live verifier (`scripts/hermes_latest_parity_e2e.py --base http://127.0.0.1:8890 --browser auto --inspect-processes --include-post-pin --json`): PASS 48 / FAIL 0 / OWNER 0 / SKIP 0 / ENV 2 over 50 IDs; all 20 pages PASS; `ENV-SERVICE` and `ENV-TUI` PASS. ENV only: `ENV-GATEWAY` WhatsApp logged out/degraded; `ENV-CRON` two delivery_failed jobs (`Horizon news briefing (3h)`, `Daily watch video (12-video rotation)`) depending on that bridge (`/tmp/parity_final_280b.json`).
- Independent final verifier (`qubit-final-verifier`): **NOT VERIFIED** for release. Confirmed parity/static/Office/live evidence, but blockers remain: no owner-signed `evidence/phase-8/owner-release-decision.json`; historical Phase 8 manifest `BLOCKED` / release `FAIL` on older frozen commit; no green repo-wide matrix at this commit; 18-gate release checks, `:9119` parity oracle, voice-command coverage, fresh full control E2E, and `docs/OPEN_THREADS.md` items remain open; local CI is degraded toolchain and release artifacts are unsigned-policy approved (`--unsigned-ok`).

Next owner/operator actions: author the owner release decision and refresh frozen release evidence, close the repo-wide/18-gate/voice/`:9119` parity checks, re-pair WhatsApp or disable its cron targets (`ENV-GATEWAY`/`ENV-CRON`), and complete physical pairing/OAuth/native-platform acceptance. Do not claim release `VERIFIED` until those pass.

## /chat Model Provider panel fix (2026-12-20 22:50 EET)

Fixed the right-side MODEL picker on an unbound `/chat` terminal: when no session id is bound yet, the picker now emits the `/model <model> --provider <provider>` command into the live PTY (text and submit sent as separate frames so the TUI submits rather than treating the newline as paste) instead of falling through to the global `POST /api/model/set` main-model write. `/model` command behavior itself was not changed. Commits `f225d5906` (preserved concurrent edits) and `fbf45358d`.

Evidence:
- `node_modules/.bin/vitest run src/components/ChatSidebar.test.tsx src/pages/TerminalChatPage.panel.test.tsx` → `61 passed`.
- `tsc -b --noEmit` → exit 0.
- Live `:8890/chat` browser check: picker footer `Applies to this session.`; selecting `strata` / `qwen4-35b-a3b-abliterated-iq2_m` updated the MODEL card and logged `Model switched in-place: deepseek-v4.1-flash-fast (opencode-go) -> qwen4-35b-a3b-abliterated-iq2_m (strata)`; no `/api/model/set` request. **Not a release verified verdict.**

`/chat` vs Strata dashboard speed note: `/chat` sends the full agent context (~72K tokens in the measured session); Strata log showed `93 generated in 3161 ms (29.4 tok/s)` plus `1630 ms` prompt read, with KV streaming overflow and 62–88% expert-cache hit rate. Short direct dashboard chat avoids that context and prefills, so its displayed output rate is much higher.

## Remaining latest-Hermes parity items — closed (2026-12-20 21:30 EET)

Merged the six follow-up parity lanes (`parity2/uploads-report-linear`, `parity2/transfer-routes`, `parity2/webapp-access`, `parity2/gateway-connections`, `parity2/cloud-routes`, `parity2/relay-migrate`) and closed every remaining checklist item: chat file/media uploads, report export, Linear preview, transfer/backup-chunk routes, Webapp access/tickets, saved gateway connections, cloud agents/machines, messaging relay control verb, and backend-migration plan/status/apply/restore. Residual policy items (`CONFIG-1`, `ENV-1`, `BE-AUDIO`, `BE-OAUTH`, `BE-HERMES-UPDATE`, `BE-WEBSOCKET`, `BE-GATES-33`, `DOCS-1`) are verified as intentional gates/own surfaces with no dead controls; security gates were not weakened. Process inspection now resolves the gateway pid automatically, so `ENV-SERVICE` and `ENV-TUI` pass after deploy.

Evidence:
- Integrated focused backend suites: `166 passed, 1 deselected` across 12 new/affected files; hermetic closure tests `12 passed`.
- Frontend unchanged since verified build: `187 passed` across 26 files; `tsc -b --noEmit` 0; `npm run build` succeeded (build-info head `7b8683b2f1c2`, dirty).
- `qubit-voicebridge.service` restarted at 21:28:31 EET (`READY`); no stale `ui-tui` children.
- Live read-only E2E verifier (`scripts/hermes_latest_parity_e2e.py --base http://127.0.0.1:8890 --browser auto --inspect-processes --include-post-pin --json`): **PASS 48 / FAIL 0 / OWNER 0 / SKIP 0 / ENV 2** over 50 IDs; all 20 pages (19 shared + `/operations`) PASS; `ENV-SERVICE` PASS; `ENV-TUI` PASS.
- Remaining ENV operator observations (not code gaps): `ENV-GATEWAY` — WhatsApp bridge session logged out (`bridge.log`: `Logged out. Pair WhatsApp again before restarting.`, exit 77), gateway degraded; `ENV-CRON` — `Horizon news briefing (3h)` and `Daily watch video` `delivery_failed` because their delivery includes WhatsApp and local bridge `localhost:3000` is down. Operator action: re-pair `qubit whatsapp` or disable WhatsApp and remove WhatsApp targets from those jobs. Messaging config was not altered by this session.
- Not a release `VERIFIED` verdict; release matrix not run.

## BE-TRANSFER parity lane (branch `parity2/transfer-routes`)

Implemented all nine BE-TRANSFER routes in the isolated worktree: `GET /api/ops/backup/chunk` slices confined real backup archives (traversal refused), `POST /api/ops/transfer/chunk` appends bounded base64 chunks idempotently without corrupting existing bytes, `POST /api/ops/transfer/pack` packs real Qubit profiles (confirm/e-stop gated; credential files excluded) or finalizes an uploaded backup, `POST /api/ops/transfer/pack/discard` deletes only confined transfer archives, `GET /api/ops/transfer/profiles` lists real profile metadata and taken names without secrets, `POST /api/ops/transfer/profiles` imports a packed upload as new profiles with replay/ownership markers, `GET /api/ops/transfer/profiles/status` reports the run, `POST /api/ops/transfer/profiles/undo` removes only transfer-owned profiles behind confirmation, and `POST /api/ops/transfer/restore` runs the real passphrase-sealed `backup_restore` contract (e-stop, confirmation, secret resupply, enrollment gate). All routes are in the canonical compat table/openapi. Focused new tests: `11 passed` in `tests/test_qubit_transfer_routes_parity.py`; related existing suites (portable backup, profiles, closure E2E, routes wiring/parity, migration, files) passed except the pre-existing unrelated `test_gates_never_touch_filesystem_or_network` `.lock` expectation. No live service was touched or restarted.

## Webapp / Web Access parity (2026-12-20)

Closed the `BE-WEBAPP` backend gaps in `voicebridge/webapp_compat.py`, `voicebridge/qubit_compat.py`, `voicebridge/qubit_compat_routes.py` and `voicebridge/webui.py` (branch `parity2/webapp-access`). `GET /api/webapp-access/status` now reports the real runtime `config.yaml` `webapp:` state and gateway state; `start`/`stop`/`restart` are confirmed, e-stop-aware, owner-local (loopback + loopback Host) mutations over the vendored runtime config. `POST /api/webapp/window-ticket` and `/api/webapp/socket-ticket` mint opaque single-use expiring tickets bound to the dashboard token generation; `/webapp/launch`, `/webapp/window` and `/webapp/window-session` serve credential-free handoff pages and redeem tickets without putting the session token in a URL or log. `POST /api/webapp/experiments/evaluate` validates input and returns a typed refusal (`WEBAPP_EXPERIMENTS_UNAVAILABLE`), and `WEBSOCKET /api/host-terminal` (plus plain GET) is a typed `PTY_NO_SHELL` refusal. Focused tests: `tests/test_webapp_access_handoff_parity_2026_12_20.py`, `tests/test_ui_preferences_webapp_parity9u.py`, `tests/test_webui_ws_gate8u.py` (47 passed). Live service was not restarted or mutated.
## Cloud routes parity lane — BE-CLOUD closed in code (2026-12-20)

Branch `parity2/cloud-routes` (base `3bdaea3a9`) ports latest-Hermes `web_routers/cloud.py` and `cloud_agents/*` (plus `hosting`, `gateway_connections`, `gateway_connections_normalize`, `profile_transfer`, `profile_transfer_receive`) into `qubit_runtime/qubit_cli`, adapting imports to Qubit auth/portal/profile state and adding the six `/api/cloud/*` routes to the canonical compat table/OpenAPI. `voicebridge.qubit_compat` handlers serve the real snapshot/refresh, agents discovery, start/connect and cached machine-pass flows under the default profile's install login; signed-out calls return upstream `409 portal_signin_required`, portal/network/malformed-id failures stay typed, and the token route's successful machine pass is returned no-store (redaction bypass only on that 2xx path). `voicebridge.webui` marks `/api/cloud` read-authoritative and serves both `/agent/api/cloud/*` and classic `/api/cloud/*`. Focused evidence: `PYTHONPATH=qubit_runtime:. .venv/bin/python -m pytest -q tests/test_cloud_routes_parity.py` → `10 passed`; related auth/profile/redaction/closure tests `39 passed` plus runtime auth-nous slice `55 passed, 1 skipped`. Live `:8890` was not mutated or restarted; not a release verdict.

## Relay linking + backend-migration route surface (branch `parity2/relay-migrate`)

Closed the remaining latest-Hermes backend route groups in Qubit's compat authority table. Added the four `/api/messaging/relay*` routes backed by the gateway's `relay-link` control-socket verb; ported `gateway/relay/link.py` and `http_diagnostics.py` into the vendored runtime, wired the verb in `run_bootstrap.py`, and added `voicebridge/qubit_messaging_relay.py` for typed gateway/connector refusals (503 `gateway_not_answering`/not-ready, 409 refusals, 200 provisioned state/link/unlink; no fabricated external answers). Added `/api/gateway/migrate/backends/{plan,status,apply,restore}`: Qubit has no legacy dashboard/serve backend source, so plan/status return honest read-only 2xx `nothing_to_do`/`state:none` answers (`supported:false`, `reason_code:QUBIT_NATIVE_BACKEND`) and apply/restore are typed 403 `GATEWAY_MIGRATE_OPERATOR_OWNED` refusals (emergency-stop checked first; never stop services, rewrite units, or spawn migrations). Responses scrub dashboard env values and URL userinfo. Focused tests passed: `tests/test_hermes_latest_relay_routes.py` + `tests/test_gateway_migrate_backends_parity.py` (19 passed).

## Latest-Hermes gap closure — deployed and verified (2026-12-20 16:55 EET)

Merged six parity workstreams (`parity/chat-system`, `parity/skills-mcp-plugins`, `parity/channels-webhooks`, `parity/profiles-config-metrics`, `parity/models-cron-sessions-files`, `parity/closure-e2e`) into `fix/release-installed-import-contract`. Added the gap closure ledger `docs/HERMES_LATEST_GAP_CLOSURE.md`, safe live verifier `scripts/hermes_latest_parity_e2e.py`, and hermetic/live tests `tests/test_hermes_latest_gap_closure_e2e.py`. Built `frontend/qubit-dist` (`npm run build`, build-info head `3cb11dd6c`, dirty) and restarted `qubit-voicebridge.service` at 16:48:27 EET (`READY`).

Focused evidence:
- Backend pytest: `101 passed, 1 deselected` across the PTY/update, skills/MCP/plugins, channels/webhooks, profiles/config/metrics, MoA, sessions, cron, files, and closure suites.
- Frontend Vitest: `187 passed` across 26 focused files; `tsc -b --noEmit` exit 0; `npm run build` exit 0.
- Hermetic closure verifier tests: `12 passed, 1 deselected`; live pytest wrapper with `QUBIT_LIVE_PARITY_E2E=1 QUBIT_LIVE_PARITY_REQUIRE_GREEN=1`: `1 passed, 12 deselected`.
- Live read-only E2E verifier (`scripts/hermes_latest_parity_e2e.py --base http://127.0.0.1:8890 --browser auto --include-post-pin --json`): `PASS 28 / FAIL 0 / OWNER 7 / ENV 2 / SKIP 13` over 50 IDs; all 20 pages (19 shared + `/operations`) PASS in browser + `/chat` HTTP-shell mode. Default mode without `--include-post-pin` reports the same counts.
- Remaining OWNER policy IDs (intentional, honest refusals/own surface): `CONFIG-1`, `ENV-1`, `BE-AUDIO`, `BE-OAUTH`, `BE-HERMES-UPDATE`, `BE-WEBSOCKET`, `BE-GATES-33`. ENV observations: `ENV-GATEWAY` (WhatsApp logged out/gateway degraded), `ENV-CRON` (3 `delivery_failed` jobs). SKIP: out-of-scope/Hermes-only items, relay owner `O-07`, and optional process inspection when not run; after restart local inspection showed no stale `ui-tui` children.
- Not a release `VERIFIED` verdict; release matrix not run.

## Parity lane — models, cron, sessions, files

Closed four backend/UI parity gaps on branch `parity/models-cron-sessions-files`: dashboard MoA preset edits now use the validated, confirm-gated vendored config write and editable Models modal; `/api/sessions/{id}/messages/{message_id}` returns one full display row with lineage, credential redaction and typed 404s; paused cron draft routes (`GET/POST /api/cron/jobs/paused/{draft_id}`) and `POST /api/cron/jobs/{id}/cancel` operate on the real store with idempotent draft receipts, target checks and execution cancel markers; and `/api/files/ticket` mints/redeems path-bound tickets while `/api/fs/rename` is a confined, brokered, atomic no-replace rename capability. Focused new tests passed: 7 cron, 7 files, 3 sessions, 7 MoA backend, and 7 ModelsPage Vitest tests. The latest-Hermes `/api/gateway/migrate/backends/*` card remains product-specific out of scope.

## Latest-Hermes closure verification — baseline (superseded)

Added the read-only closure verifier `scripts/hermes_latest_parity_e2e.py`, its
focused tests `tests/test_hermes_latest_gap_closure_e2e.py` (12 hermetic tests
pass; live wrapper opt-in), and the gap ledger
`docs/HERMES_LATEST_GAP_CLOSURE.md` indexed from `docs/README.md`. No product
code was edited. A safe read-only baseline run against live `:8890` classified
6 open pre-pin CLOSE gaps (`CHAT-3`, `CHANNELS-1` AllowlistInput, `SHARED-1`,
`FILES-1` ticket, `BE-SHARED-METRICS`, `BE-FILES`), 8 `OWNER`, 3 `ENV`
(update-check degraded, WhatsApp logged out, cron delivery failures), and 25
`SKIP` (post-pin/Hermes-only) without restarting or mutating the service.
`python3 scripts/verify_doc_citations.py` passes. Post-pin gaps wait for owner
decision `O-01`; the verifier enforces them only with `--include-post-pin`.

## Runtime

Commit `8e780dd0e` scales project context to the model window and isolates truncation warnings across copied contexts. Each directory now gets a share of the budget. The focused run passed 69 tests.

```sh
HERMES_PYTHON="$PWD/.venv/bin/python" qubit_runtime/scripts/run_tests.sh qubit_runtime/tests/agent/test_{small_project_context,prompt_builder,context_file_sources}.py
```

OpenCode loads this summary with repository rules. Claude reads the same rules through its root import. The project memory skill describes where to look next.

## Chat

Commit `6e01aeb5c` keeps the `/chat` MODEL card on the live terminal pick instead of a stale session row, and keeps the terminal host box fixed while resume banners show and clear (no PTY refit). Verified on the live :8890 `/chat` build: the card stayed on the resumed session's grant (`opencode-zen/deepseek-v4.1-flash-free`, `selected`) while a stubbed stale `terminal-model` row returned `mimo-v2.6-flash`; the host stayed 599×778 across the checking/loading overlay removal with one initial `RESIZE`. Focused Frontend run passed 62 tests:

```sh
cd frontend/qubit-web && node_modules/.bin/vitest run src/lib/runtimeModelFromSessionInfo.test.ts src/components/ChatSidebar.test.tsx src/pages/TerminalChatPage.panel.test.tsx
```

## Chat / System parity closure (branch `parity/chat-system`)

Commit `eb742bccb` starts the PTY orphan reaper on the first accepted `/chat` connection (the listener builds `PtyWsServer` lazily after `WebUI.start()`), pops idle detached sessions before teardown to avoid reattach races, returns failed-replay terminals to the detached set, checks both bridge liveness spellings, and reaps real children/leases. Commit `5ac94756a` delivers the one-shot `?learn` handoff on `/chat` and `/qubit-chat`, clearing the query so reloads do not resend. Commit `0d85e2237` routes Open console to `/operations`, removes dead backup download / upload restore controls with honest policy notes, keeps Restore path through the confirm gate, reports degraded update state accurately, and falls back to the remote default branch only when `update.branch` is unset. Commit `6d884d0d5` ports chunk-load recovery, terminal touch scroll, SGR mouse filtering and panel-collapse persistence. Focused checks: pytest 87 passed (`tests/test_pty_orphan_reaper.py tests/test_pty_detach_reattach.py tests/test_pty_fresh_new_chat.py tests/test_pty_ws8u.py tests/test_update_check_branch_fallback.py tests/test_update_canonical_source_wave22.py tests/test_update_manager9u.py tests/test_update_channel_effective9u.py`); Vitest 116 passed over the focused chat/system/lib files. Live :8890 was later rebuilt/restarted during the integrated closure deployment at 16:48 EET.

## Channels and webhooks parity

Commits `21f86dea9` and `04eea15d6` close WEBHOOKS-1 and the usable Channels parity gaps. Webhooks now validate and persist `generic`/`github`/`gitlab`/`linear` signature pins through create/list/show/update while legacy records stay unpinned; `ChannelsPage` has `AllowlistInput`, the `usePlatformsSignaturePoll` digest poll, and `AvailablePlatforms` fed by `GET /api/messaging/catalog` with installation through the existing pinned plugin installer. Relay shared-bot linking remains omitted: the vendored gateway has no local account-link control verb and the connector/Portal path is external, so no fake endpoints were added (owner decision required). Focused backend tests passed (128 existing + 9 parity + 32 signature/catalog/plugin checks); focused Vitest passed (24 across 7 files).

## Release evidence

The December 17 review left dashboard actions, physical pairing and service ownership, plugin authorization and native upgrades open. Regenerate the relevant ledgers before changing a verdict. No release matrix ran in this session.

## Office

Office `56dff37f` raises the enhanced meadow atlas opacity so the replacement is visibly active in close zoom. `a3622a18` waits for the enhanced terrain atlas before slicing cached coast tiles, fixing the race that left old terrain visible after asset decode. `7f03a327` integrates the enhanced transparent terrain sprite atlas into the live map material loader with animated runtime lighting, shadows and particles. `2a4a00bc` fixes the terrain ordering bug that hid the meadow material under the legacy turf fill and replaces repeating road grain with a continuous smooth surface. `dc96b7df` enables smooth close-zoom terrain interpolation and a 512px material tile so grass, roads and terrain stay cleaner at high magnification. `63a54fc5` refines the city-only exterior pass with smooth road bevels, lower-noise grain, curved grass blades and zoom-adaptive particles while keeping interiors unchanged. `6f21f310` adds volumetric exterior tree shading, contact shadows, rim highlights and high-zoom smoothing. `47dd4c9d` adds animated depth to the city terrain with crisp grass wind, sand drift, road sheen, airborne particles and zoom-safe water reflections below interactive layers. `20b6df51` records the P1 review set and applies GPU-assisted terrain materials to the actual city map with a Canvas fallback. `a9c0a80e` enforces map/interior frame budgets and preserves reduced-motion checks. `07ee3c44` adds distinct terrain materials and the asset prompt catalog. Focused checks pass (289 tests, 49 destinations). Solar lighting `716a117a` used simulated Bucharest weather (79 tests). Owner approvals cover only `420bfbec` lighting and windows and the December 20 title. New artwork awaits review. Personal vault file merge and withdrawal preserved a test annotation. Obsidian app editing was tested separately in an isolated vault. Shared inbox refresh works in Terminal and VS Code. Existing conversation sync remains partial. Follow [open threads](OPEN_THREADS.md) for separate integration checks.

For the full prior log run `git show 1a9ab9583:docs/STATUS.md`.
