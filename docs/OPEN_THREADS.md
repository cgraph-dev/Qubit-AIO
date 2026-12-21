# Active follow-ups

Update the affected row when evidence changes. Include the build, check and remaining risk. Keep historical constraints scoped to their original work lane.

| Area | Next evidence |
| --- | --- |
| Dashboard | 2026-12-21 read-only live audit on build `280ad7ef0` covered 96 controls across 14 pages (72 PASS, 1 GATED, 1 FAIL fixed in worktree `408042ef9` pending deploy, 22 SKIP; stale `/skills` category failure gone). Still exercise outstanding actions and their voice equivalents against the reference profile and finish keyboard/viewport/state/independent write read-backs. `scripts/parity_oracle_e2e.py` is the read-only comparison harness; in the 2026-12-21 session `127.0.0.1:9119` refused connections (`ORACLE_UNAVAILABLE`, exit 3), so the operator must restore the read-only reference dashboard and rerun the command before oracle parity can be measured. |
| Devices | Verify physical pairing and which process owns each service. |
| Plugins | Validate authorization, callback and revocation with the intended account. |
| Native clients | Exercise platform upgrades and retained user state. |
| Office | Verify continued delivery to existing application sessions, vault edits and withdrawal. Track asset coverage separately from owner approval. |
| Differential contract | Recover the frozen text from Git as described in the root instructions. Schema changes require the owner. |

Review [decisions](DECISIONS.md) and [sequencing](EXECUTION_PLAN.md) before resuming a lane.
The previous handoffs, including the December 3 Office-only constraint, are preserved by `git show 1a9ab9583:docs/OPEN_THREADS.md`.
