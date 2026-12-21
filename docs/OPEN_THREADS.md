# Active follow-ups

Update the affected row when evidence changes. Include the build, check and remaining risk. Keep historical constraints scoped to their original work lane.

| Area | Next evidence |
| --- | --- |
| Dashboard | 2026-12-21 post-deploy read-only audit on build `72b1d700c` covered 96 controls across 14 pages (72 PASS, 0 FAIL, 1 GATED `/files` path policy, 23 SKIP; stale `/skills` failure gone, `/models` fix deployed and passing). Still exercise outstanding actions and their voice equivalents against the reference profile and finish keyboard/viewport/state/independent write read-backs. `scripts/parity_oracle_e2e.py` is the read-only comparison harness; in the 2026-12-21 session `127.0.0.1:9119` refused connections (`ORACLE_UNAVAILABLE`, exit 3), so the operator must restore the read-only reference dashboard and rerun the command before oracle parity can be measured. |
| Devices | Verify physical pairing and which process owns each service. |
| Plugins | Validate authorization, callback and revocation with the intended account. |
| Native clients | Exercise platform upgrades and retained user state. |
| Office | Verify continued delivery to existing application sessions, vault edits and withdrawal. Track asset coverage separately from owner approval. |
| Differential contract | Recover the frozen text from Git as described in the root instructions. Schema changes require the owner. |

Review [decisions](DECISIONS.md) and [sequencing](EXECUTION_PLAN.md) before resuming a lane.
The previous handoffs, including the December 3 Office-only constraint, are preserved by `git show 1a9ab9583:docs/OPEN_THREADS.md`.
