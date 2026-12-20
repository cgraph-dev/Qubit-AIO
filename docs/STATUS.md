# Qubit status

Updated 2026-12-20. Replace stale entries here each session. Store long run logs with their evidence.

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

## Release evidence

The December 17 review left dashboard actions, physical pairing and service ownership, plugin authorization and native upgrades open. Regenerate the relevant ledgers before changing a verdict. No release matrix ran in this session.

## Office

Office `b39d28a1` fits venue canvases to the available space and assigns furnishings by activity. 132 focused tests passed. The review covers 49 destinations in three themes and desktop layout checks at the hospital and island.

Office `716a117a` shares solar time and weather across the map, venue backgrounds and windows. The client built and 79 focused tests passed. Browser checks used simulated Bucharest time and weather. Personal location was not requested.

The owner approved lighting and window placement in the HQ and venue captures from Office build `420bfbec`. The owner separately approved the title captures for the December 20 loading screen. Office `353b4f18` checked 150 seating and theme combinations. Visual approval remains open. Personal vault file merge and withdrawal preserved a test annotation. Obsidian app editing was tested separately in an isolated vault. Shared inbox refresh works in Terminal and VS Code. Existing conversation sync remains partial. Follow [open threads](OPEN_THREADS.md) for separate integration checks.

For the full prior log run `git show 1a9ab9583:docs/STATUS.md`.
