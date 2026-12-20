# Qubit status

Updated 2026-12-20. Replace stale entries here each session. Store long run logs with their evidence.

## Parity lane — models, cron, sessions, files

Closed four backend/UI parity gaps on branch `parity/models-cron-sessions-files`: dashboard MoA preset edits now use the validated, confirm-gated vendored config write and editable Models modal; `/api/sessions/{id}/messages/{message_id}` returns one full display row with lineage, credential redaction and typed 404s; paused cron draft routes (`GET/POST /api/cron/jobs/paused/{draft_id}`) and `POST /api/cron/jobs/{id}/cancel` operate on the real store with idempotent draft receipts, target checks and execution cancel markers; and `/api/files/ticket` mints/redeems path-bound tickets while `/api/fs/rename` is a confined, brokered, atomic no-replace rename capability. Focused new tests passed: 7 cron, 7 files, 3 sessions, 7 MoA backend, and 7 ModelsPage Vitest tests. The latest-Hermes `/api/gateway/migrate/backends/*` card remains product-specific out of scope.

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

Office `56dff37f` raises the enhanced meadow atlas opacity so the replacement is visibly active in close zoom. `a3622a18` waits for the enhanced terrain atlas before slicing cached coast tiles, fixing the race that left old terrain visible after asset decode. `7f03a327` integrates the enhanced transparent terrain sprite atlas into the live map material loader with animated runtime lighting, shadows and particles. `2a4a00bc` fixes the terrain ordering bug that hid the meadow material under the legacy turf fill and replaces repeating road grain with a continuous smooth surface. `dc96b7df` enables smooth close-zoom terrain interpolation and a 512px material tile so grass, roads and terrain stay cleaner at high magnification. `63a54fc5` refines the city-only exterior pass with smooth road bevels, lower-noise grain, curved grass blades and zoom-adaptive particles while keeping interiors unchanged. `6f21f310` adds volumetric exterior tree shading, contact shadows, rim highlights and high-zoom smoothing. `47dd4c9d` adds animated depth to the city terrain with crisp grass wind, sand drift, road sheen, airborne particles and zoom-safe water reflections below interactive layers. `20b6df51` records the P1 review set and applies GPU-assisted terrain materials to the actual city map with a Canvas fallback. `a9c0a80e` enforces map/interior frame budgets and preserves reduced-motion checks. `07ee3c44` adds distinct terrain materials and the asset prompt catalog. Focused checks pass (289 tests, 49 destinations). Solar lighting `716a117a` used simulated Bucharest weather (79 tests). Owner approvals cover only `420bfbec` lighting and windows and the December 20 title. New artwork awaits review. Personal vault file merge and withdrawal preserved a test annotation. Obsidian app editing was tested separately in an isolated vault. Shared inbox refresh works in Terminal and VS Code. Existing conversation sync remains partial. Follow [open threads](OPEN_THREADS.md) for separate integration checks.

For the full prior log run `git show 1a9ab9583:docs/STATUS.md`.
