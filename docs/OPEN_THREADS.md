# Active follow-ups

Update the affected row when evidence changes. Include the build, check and remaining risk. Keep historical constraints scoped to their original work lane.

| Area | Next evidence |
| --- | --- |
| Dashboard | 2026-12-22 full isolated scratch control sweep on branch `verify5/controls-full`: **96/96 PASS / 0 FAIL / 0 GATED / 0 SKIP** through Chromium against a disposable isolated WebUI with seeded fixtures and net-zero cleanup (artifact `docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json`, `--verify-full` OK, `page_coverage.py --check` OK). 18-gate harness `--only 5,17` reports **Gate 5 PASS and Gate 17 PASS**; `files_path_policy` and expected confirm-deny controls now record `E2E_PASS` after refusal/cancel/state verification. Still NOT VERIFIED overall: other gates (differential/upstream, reference inventories, live voice/provider/STT-TTS matrices, rebrand manifest, independent verifier) remain blocked; physical pairing/service ownership, real plugin OAuth/revocation, native macOS/Windows qualification, and action-by-action read-backs beyond the 96-control harness remain open. The isolated `:9119` oracle remains **PROBES_MATCH** (36 PARITY / 5 QUBIT_ONLY / 0 MISSING / 0 GATED / 0 DIVERGED over 41 probes); never touch `~/.hermes` or live `:8890`. |
| Voice | `scripts/voice_inventory_coverage.py` classifies legacy refusal/guidance entries and resolves with L1.5 disabled (`rows=613 real=546 guard=67 unresolved=0 dead_backends=0` fallback). `scripts/voice_commandability_e2e.py` live probe on deployed build `0daba820a`: **PASS**, `ops_catalog_match: true`, 562 voice rows (521 real / 41 guard / 0 unresolved), `gaps: 0`, 54 examples. Live STT/TTS/mic hardware commandability remains unverified. |
| Devices | Verify physical pairing and which process owns each service. |
| Plugins | Validate authorization, callback and revocation with the intended account. |
| Native clients | Exercise platform upgrades and retained user state. |
| Office | Verify continued delivery to existing application sessions, vault edits and withdrawal. Track asset coverage separately from owner approval. |
| Differential contract | Recover the frozen text from Git as described in the root instructions. Schema changes require the owner. |

Review [decisions](DECISIONS.md) and [sequencing](EXECUTION_PLAN.md) before resuming a lane.
The previous handoffs, including the December 3 Office-only constraint, are preserved by `git show 1a9ab9583:docs/OPEN_THREADS.md`.
