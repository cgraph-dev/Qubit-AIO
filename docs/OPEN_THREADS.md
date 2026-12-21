# Active follow-ups

Update the affected row when evidence changes. Include the build, check and remaining risk. Keep historical constraints scoped to their original work lane.

| Area | Next evidence |
| --- | --- |
| Dashboard | 2026-12-21 fresh read-only audit on deployed build `d645cb8f6` covered 96 controls across 14 pages (73 PASS, 0 FAIL, 1 GATED `/files` path policy, 22 SKIP; `/skills` gone, `/models` deployed and passing; 0 non-GET requests). All 22 remaining live-read-only skips now have fresh isolated scratch-WebUI browser coverage plus canonical read-backs (`19 passed` focused UI slice; evidence in `docs/e2e/2026-11-22-dashboard-cli-audit-results.json` key `controls_scratch_closure_2026_12_21`), and the MCP enable action now refreshes invocation state without reload. Still exercise outstanding actions and voice equivalents against the reference profile and finish full action-by-action keyboard/viewport/state/write read-backs across all destinations. `scripts/parity_oracle_e2e.py` is the read-only comparison harness. `~/.hermes` and the operator-owned reference install remain absent and `:9119` is still down; in the 2026-12-21 `verify2/voice-oracle` probe a temp copy of the pinned upstream snapshot at `/home/trick/Projects/.qubit-reference-routes.0l8chnNR/ref/hermes-agent` (`088f657e`) was built and run on loopback with isolated `HOME`/`HERMES_HOME`/`XDG_*` and stopped, yielding 36 PARITY / 4 QUBIT_ONLY / 1 REFERENCE_NOT_OK / 0 MISSING-GATED-DIVERGED over 41 probes. The operator must still restore a persistent reference dashboard for standing reruns; never touch `~/.hermes` or live `:8890` from the probe copy. |
| Voice | `scripts/voice_inventory_coverage.py` classifies legacy refusal/guidance entries from declared metadata and resolves with L1.5 disabled (`rows=613 real=546 guard=67 unresolved=0 dead_backends=0` on the Qubit-control fallback). `scripts/voice_commandability_e2e.py` verifies `/agent/api/ops` + `/agent/api/voice-edit/commands` read-only. Live deployed `:8890` probe on build `d645cb8f6`: **PASS**, `ops_catalog_match: true`, 562 voice rows (521 real / 41 guard / 0 unresolved), `gaps: 0`, 54 voice-edit examples; the prior 10 blank examples are fixed and deployed. Live STT/TTS/mic hardware commandability remains unverified. |
| Devices | Verify physical pairing and which process owns each service. |
| Plugins | Validate authorization, callback and revocation with the intended account. |
| Native clients | Exercise platform upgrades and retained user state. |
| Office | Verify continued delivery to existing application sessions, vault edits and withdrawal. Track asset coverage separately from owner approval. |
| Differential contract | Recover the frozen text from Git as described in the root instructions. Schema changes require the owner. |

Review [decisions](DECISIONS.md) and [sequencing](EXECUTION_PLAN.md) before resuming a lane.
The previous handoffs, including the December 3 Office-only constraint, are preserved by `git show 1a9ab9583:docs/OPEN_THREADS.md`.
