# Active follow-ups

Update the affected row when evidence changes. Include the build, check and remaining risk. Keep historical constraints scoped to their original work lane.

| Area | Next evidence |
| --- | --- |
| Dashboard | 2026-12-21 fresh read-only audit on build `72b1d700c` covered 96 controls across 14 pages (73 PASS, 0 FAIL, 1 GATED `/files` path policy, 22 SKIP; `env_toggle_advanced` and channel configure/timing repaired in the harness). All 22 remaining live-read-only skips now have fresh isolated scratch-WebUI browser coverage plus canonical read-backs (`19 passed` focused UI slice; evidence in `docs/e2e/2026-11-22-dashboard-cli-audit-results.json` key `controls_scratch_closure_2026_12_21`), and the MCP enable action now refreshes invocation state without reload. Still exercise outstanding actions and voice equivalents against the reference profile, finish full action-by-action keyboard/viewport/state/write read-backs across all destinations, and restore the `:9119` reference dashboard (`ORACLE_UNAVAILABLE`) before oracle parity can be measured. |
| Devices | Verify physical pairing and which process owns each service. |
| Plugins | Validate authorization, callback and revocation with the intended account. |
| Native clients | Exercise platform upgrades and retained user state. |
| Office | Verify continued delivery to existing application sessions, vault edits and withdrawal. Track asset coverage separately from owner approval. |
| Differential contract | Recover the frozen text from Git as described in the root instructions. Schema changes require the owner. |

Review [decisions](DECISIONS.md) and [sequencing](EXECUTION_PLAN.md) before resuming a lane.
The previous handoffs, including the December 3 Office-only constraint, are preserved by `git show 1a9ab9583:docs/OPEN_THREADS.md`.
