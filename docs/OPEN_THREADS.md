# Active follow-ups

Update the affected row when evidence changes. Include the build, check and remaining risk. Keep historical constraints scoped to their original work lane.

| Area | Next evidence |
| --- | --- |
| Dashboard | 2026-12-21 post-deploy read-only audit on build `72b1d700c` covered 96 controls across 14 pages (72 PASS, 0 FAIL, 1 GATED `/files` path policy, 23 SKIP; stale `/skills` failure gone, `/models` fix deployed and passing). Still exercise outstanding actions and their voice equivalents against the reference profile and finish keyboard/viewport/state/independent write read-backs. `scripts/parity_oracle_e2e.py` is the read-only comparison harness. `~/.hermes` and the operator-owned reference install remain absent and `:9119` is still down; in the 2026-12-21 `verify2/voice-oracle` probe a temp copy of the pinned upstream snapshot at `/home/trick/Projects/.qubit-reference-routes.0l8chnNR/ref/hermes-agent` (`088f657e`) was built and run on loopback with isolated `HOME`/`HERMES_HOME`/`XDG_*` and stopped, yielding 36 PARITY / 4 QUBIT_ONLY / 1 REFERENCE_NOT_OK / 0 MISSING-GATED-DIVERGED over 41 probes. The operator must still restore a persistent reference dashboard for standing reruns; never touch `~/.hermes` or live `:8890` from the probe copy. |
| Voice | `scripts/voice_inventory_coverage.py` now classifies legacy refusal/guidance entries from declared metadata and resolves with L1.5 disabled (`rows=613 real=546 guard=67 unresolved=0 dead_backends=0` on the Qubit-control fallback). New `scripts/voice_commandability_e2e.py` verifies `/agent/api/ops` + `/agent/api/voice-edit/commands` read-only. Live probe on deployed `:8890` matched the 613-op catalog and resolved all 562 voice rows (521 real / 41 guard / 0 unresolved), but flagged 10 blank local examples (`tab_new`, `tab_list`, `tab_switch`, `tab_duplicate`, `tab_close`, `open_folder`, `repo_edit`, `vscode_open`, `code_mcp_probe`, `compound`); the worktree fix is not deployed. Live STT/TTS/mic hardware commandability remains unverified. |
| Devices | Verify physical pairing and which process owns each service. |
| Plugins | Validate authorization, callback and revocation with the intended account. |
| Native clients | Exercise platform upgrades and retained user state. |
| Office | Verify continued delivery to existing application sessions, vault edits and withdrawal. Track asset coverage separately from owner approval. |
| Differential contract | Recover the frozen text from Git as described in the root instructions. Schema changes require the owner. |

Review [decisions](DECISIONS.md) and [sequencing](EXECUTION_PLAN.md) before resuming a lane.
The previous handoffs, including the December 3 Office-only constraint, are preserved by `git show 1a9ab9583:docs/OPEN_THREADS.md`.
