# Qubit status

Updated 2026-12-20. Replace stale entries here each session. Store long run logs with their evidence.

## Runtime

Commit `8e780dd0e` scales project context to the model window and isolates truncation warnings across copied contexts. The focused run passed 68 tests.

```sh
cd qubit_runtime
"$(git rev-parse --show-toplevel)/.venv/bin/python" -m pytest -q tests/agent/test_{small_project_context,prompt_builder,context_file_sources}.py
```

OpenCode loads this summary with repository rules. Claude reads the same rules through its root import. The project memory skill describes where to look next.

## Release evidence

The December 17 review left dashboard actions, physical pairing and service ownership, plugin authorization and native upgrades open. Regenerate the relevant ledgers before changing a verdict. No release matrix ran in this session.

## Office

The owner approved lighting and window placement in the HQ and venue captures from Office build `420bfbec`. Later artwork needs its own review. Follow [open threads](OPEN_THREADS.md) for separate integration checks.

For the full prior log run `git show 1a9ab9583:docs/STATUS.md`.
