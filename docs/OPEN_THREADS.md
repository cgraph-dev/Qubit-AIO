# Active follow-ups

Update the affected row when evidence changes. Include the build, check and remaining risk. Keep historical constraints scoped to their original work lane.

| Area | Next evidence |
| --- | --- |
| Dashboard | 2026-12-22 final read-only audit on deployed build `0daba820a` covered 96 controls across 14 pages (73 PASS, 0 FAIL, 1 GATED `/files` path policy, 22 SKIP; 0 non-GET requests). All 22 live-read-only skips have isolated scratch-WebUI browser coverage plus read-backs (`19 passed` focused UI slice; evidence key `controls_scratch_closure_2026_12_21`), and the MCP enable action refreshes invocation state without reload. Still finish full action-by-action keyboard/viewport/state/write read-backs across all destinations. `scripts/parity_oracle_e2e.py` compares against the isolated reference dashboard now running on `127.0.0.1:9119`: **PROBES_MATCH** (36 PARITY / 5 QUBIT_ONLY / 0 MISSING / 0 GATED / 0 DIVERGED over 41 probes). Convert that isolated probe process into an operator-owned persistent service if it must survive reboot; never touch `~/.hermes` or live `:8890`. |
| Voice | `scripts/voice_inventory_coverage.py` classifies legacy refusal/guidance entries and resolves with L1.5 disabled (`rows=613 real=546 guard=67 unresolved=0 dead_backends=0` fallback). `scripts/voice_commandability_e2e.py` live probe on deployed build `0daba820a`: **PASS**, `ops_catalog_match: true`, 562 voice rows (521 real / 41 guard / 0 unresolved), `gaps: 0`, 54 examples. Live STT/TTS/mic hardware commandability remains unverified. |
| Devices | Verify physical pairing and which process owns each service. |
| Plugins | Validate authorization, callback and revocation with the intended account. |
| Native clients | Exercise platform upgrades and retained user state. |
| Office | Verify continued delivery to existing application sessions, vault edits and withdrawal. Track asset coverage separately from owner approval. |
| Differential contract | Recover the frozen text from Git as described in the root instructions. Schema changes require the owner. |

Review [decisions](DECISIONS.md) and [sequencing](EXECUTION_PLAN.md) before resuming a lane.
The previous handoffs, including the December 3 Office-only constraint, are preserved by `git show 1a9ab9583:docs/OPEN_THREADS.md`.
