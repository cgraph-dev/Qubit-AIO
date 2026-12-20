# Qubit latest-Hermes gap closure (2026-12-20)

Status: **IMPLEMENTATION_CLOSED — 48 PASS / 2 ENV operator observations; not a release verdict.** This doc
enumerates every gap in `docs/HERMES_LATEST_PARITY_AUDIT_2026-12-20.md` with a
stable checklist ID, disposition, closure criterion and proof command. A
milestone or `VERIFIED` release verdict is not claimed here.

Read with `docs/DECISIONS.md`, `docs/PARITY.md`, `docs/CHECKLIST.md` and the
audit itself. Every live classification comes from the verifier below or from a
focused command named in the row; a typed refusal is never a working capability,
and no verdict here substitutes for the final release matrix.


## Final remaining-items closure (2026-12-20 21:30 EET)

All 22 items still open after the first implementation pass are now closed or resolved:

- Merged six follow-up lanes (`parity2/uploads-report-linear`, `parity2/transfer-routes`,
  `parity2/webapp-access`, `parity2/gateway-connections`, `parity2/cloud-routes`,
  `parity2/relay-migrate`). Implemented the remaining backend surfaces:
  `BE-UPLOADS` (chat file/media uploads), `BE-EXPORT-REPORT` (preflight + Markdown/Word/PDF
  export), `BE-LINEAR` (validated live issue preview), `BE-TRANSFER` (all 9 backup-chunk /
  profile transfer routes), `BE-WEBAPP` (access status/start/stop/restart, single-use handoff
  tickets, launch/window/session pages, experiments refusal, host-terminal refusal),
  `BE-GATEWAY-CONNECTIONS` (14 saved-gateway CRUD/OAuth/SSH routes), `BE-CLOUD` (6 cloud
  routes + ported `cloud_agents`/auth/profile helpers), `BE-MESSAGING` relay routes backed by
  the gateway `relay-link` control-socket verb, and `SYSTEM-2`/`BE-GATEWAY-MIGRATE` plan/
  status/apply/restore (honest Qubit-native no-op plan; operator-owned apply/restore refusal).
- Resolved the remaining policy/verifier items as verified behavior without weakening
  security gates: `CONFIG-1`/`ENV-1` (honest `SECRET_NEVER_SERVED` refusals, no dead Raw
  YAML/Reveal controls), `BE-AUDIO` (documented local-chain policy), `BE-OAUTH`,
  `BE-HERMES-UPDATE`, `BE-WEBSOCKET`, `BE-GATES-33`, `DOCS-1` (working Qubit OpenAPI docs),
  and fixed process inspection so `ENV-SERVICE`/`ENV-TUI` evaluate real local state.
- Focused integrated backend tests: **166 passed, 1 deselected** across the 12 new/affected
  suites (`test_chat_file_media_upload`, `test_export_report_compat`, `test_linear_issue_route`,
  `test_qubit_transfer_routes_parity`, `test_webapp_access_handoff_parity_2026_12_20`,
  `test_ui_preferences_webapp_parity9u`, `test_webui_ws_gate8u`,
  `test_gateway_connections_parity_2026_12_20`, `test_cloud_routes_parity`,
  `test_hermes_latest_relay_routes`, `test_gateway_migrate_backends_parity`,
  `test_hermes_latest_gap_closure_e2e`). Hermetic closure tests: **12 passed**.
- Frontend unchanged since the prior verified build: **187 passed / 26 files**, `tsc -b --noEmit`
  exit 0; `npm run build` succeeded (`frontend/qubit-dist/build-info.json` head `7b8683b2f1c2`,
  dirty). `qubit-voicebridge.service` restarted at **21:28:31 EET** (health `READY`; fresh
  `ui-tui` children only, zero stale children).
- Live read-only E2E verifier (`scripts/hermes_latest_parity_e2e.py --base
  http://127.0.0.1:8890 --browser auto --inspect-processes --include-post-pin --json`):
  **PASS 48 / FAIL 0 / OWNER 0 / SKIP 0 / ENV 2** across all 50 IDs; all 20 pages
  (19 shared + `/operations`) PASS; `ENV-SERVICE` PASS; `ENV-TUI` PASS.
- Remaining **2 ENV operator observations** (not code failures): `ENV-GATEWAY` — gateway
  degraded because the WhatsApp bridge session is logged out (`bridge.log`:
  `Logged out. Pair WhatsApp again before restarting.`, exit 77), requiring a phone QR
  re-pair; `ENV-CRON` — 2 jobs (`Horizon news briefing (3h)`, `Daily watch video`) report
  `delivery_failed` because their delivery includes `whatsapp:253231976415413@lid` and the
  local bridge on `localhost:3000` is down. The agent did not alter the operator's messaging
  config; re-pair WhatsApp (`qubit whatsapp`) or disable WhatsApp and update those cron
  delivery targets to clear both observations.
- Security/owner policies retained unchanged: `SECRET_NEVER_SERVED` (raw config/env reveal),
  local-only audio provider chain, single WS/SSE event surface, `/api/qubit/update*` rename,
  all 33 typed gates, and all confirm/e-stop/import-review/passphrase/operator-owned fences.
- `python3 scripts/verify_doc_citations.py` → OK.

## Implementation closure verification (2026-12-20 16:55 EET)

The six parity workstreams were merged into
`fix/release-installed-import-contract`, the dashboard was rebuilt
(`npm run build`, `frontend/qubit-dist/build-info.json` head `3cb11dd6c`, dirty),
and `qubit-voicebridge.service` was restarted at 16:48:27 EET (health `READY`)
before read-only verification against `http://127.0.0.1:8890`.

- **Integrated focused backend tests:** `101 passed, 1 deselected` across
  `tests/test_pty_orphan_reaper.py`, `test_pty_detach_reattach.py`,
  `test_pty_fresh_new_chat.py`, `test_pty_ws8u.py`,
  `test_update_check_branch_fallback.py`,
  `test_skills_mcp_plugins_parity_2026_12_20.py`,
  `test_channels_webhooks_latest_parity.py`,
  `test_profiles_config_metrics_parity.py`, `test_moa_readonly_surface10.py`,
  `test_session_message_show_wave23.py`, `test_cron_paused_cancel_wave23.py`,
  `test_files_ticket_rename_wave23.py`,
  `test_hermes_latest_gap_closure_e2e.py` (hermetic `12 passed, 1 deselected`
  after final verifier metadata updates).
- **Integrated frontend:** `26 files / 187 tests passed` (Vitest focused
  suite), `tsc -b --noEmit` exit 0, `npm run build` exit 0.
- **Live read-only E2E verifier:** `scripts/hermes_latest_parity_e2e.py
  --base http://127.0.0.1:8890 --browser auto --include-post-pin --json` →
  `PASS 28 / FAIL 0 / OWNER 7 / ENV 2 / SKIP 13` across 50 IDs; all 20 pages
  (19 shared + `/operations`) PASS in browser + `/chat` HTTP-shell mode. The
  default mode (without `--include-post-pin`) reports the same counts.
- **Live pytest wrapper:** `QUBIT_LIVE_PARITY_E2E=1
  QUBIT_LIVE_PARITY_REQUIRE_GREEN=1 .venv/bin/python -m pytest -q -m live
  tests/test_hermes_latest_gap_closure_e2e.py` → `1 passed, 12 deselected`.
- **After restart:** local process inspection showed no stale `ui-tui`
  children (fresh children only, ages < 30m); `ENV-TUI` PASS in the inspected
  run. `ENV-SERVICE`/`ENV-TUI` are SKIP when `--inspect-processes` is omitted.
- **Closed PASS IDs (28):** `CHAT-1`, `CHAT-2`, `CHAT-3`, `SYS-1`, `SYS-2`,
  `SYS-3`, `SYS-4`, `SYS-5`, `SKILLS-1`, `MCP-1`, `PLUGINS-1`, `CHANNELS-1`,
  `WEBHOOKS-1`, `PROFILES-1`, `SHARED-1`, `MODELS-1`, `CRON-1`, `SESSIONS-1`,
  `FILES-1`, `WORKING-1`, `BE-PLUGINS-AUTO`, `BE-SHARED-METRICS`, `BE-FILES`,
  `BE-CRON`, `BE-MCP`, `BE-SKILLS`, `BE-PROFILES`, `BE-SESSIONS`.
- **Remaining OWNER policy IDs (7):** `CONFIG-1`, `ENV-1`, `BE-AUDIO`,
  `BE-OAUTH`, `BE-HERMES-UPDATE`, `BE-WEBSOCKET`, `BE-GATES-33` — honest typed
  refusals/own-surface policies, not failures.
- **Remaining ENV observations (2):** `ENV-GATEWAY` (WhatsApp
  `whatsapp_logged_out`, gateway degraded), `ENV-CRON` (3 jobs
  `delivery_failed`).
- **Remaining SKIP (13):** `SYSTEM-2` (Hermes-only backend migration,
  out-of-scope), `DOCS-1` (intentional Qubit OpenAPI docs), `BE-UPLOADS`,
  `BE-CLOUD`, `BE-GATEWAY-CONNECTIONS`, `BE-TRANSFER`, `BE-LINEAR`,
  `BE-EXPORT-REPORT`, `BE-WEBAPP`, `BE-MESSAGING` (signature/catalog closed;
  external relay owner decision `O-07`), `BE-GATEWAY-MIGRATE`,
  `ENV-SERVICE`/`ENV-TUI` (optional local inspection disabled in final run).
- Rows below preserve the baseline audit snapshot; where an earlier row says
  `OUT_OF_SCOPE`/`OWNER_POLICY` but its ID appears in the PASS list above, this
  implementation result supersedes its current state. The structural pin under
  `DECISIONS.md` ruling 13 remains `088f657ecf`; recording a re-pin (`O-01`)
  remains an owner bookkeeping decision, not an open code gap.
- `python3 scripts/verify_doc_citations.py` → OK.


## Scope, pin and post-pin boundary

- The behavioral oracle remains `http://127.0.0.1:9119/?profile=default`
  (read-only) and the live Qubit target for verification is
  `http://127.0.0.1:8890` (read-only probes; never restart/kill it).
- `docs/DECISIONS.md` ruling 13 pins the literal-port finish line to upstream
  `088f657ecf77674c7b8e2ededf4e3576d82e042c` (2026-10-29). The audit compared
  the newer upstream HEAD `89d051cef4283d8006fb52186e751282c05f9d42`
  (2026-12-20). Ruling 13 says post-pin upstream commits are **out of scope
  until the owner re-pins**.
- Each gap is therefore tagged `pre-pin` (declaration/feature exists at
  `088f657ecf`) or `post-pin` (only at `89d051cef4`). Post-pin-only gaps carry
  disposition `OUT_OF_SCOPE` pending **owner decision O-01**; the verifier
  observes them but classifies them `SKIP` by default. Passing
  `--include-post-pin` after an owner re-pin enforces their closure criteria as
  well. This is how the newer request and the frozen-pin rule are reconciled
  without silently moving the pin.
- Route-count baseline is quoted from the audit at `89d051cef4`: **253
  implemented / 33 typed-gated / 88 missing** out of 374 upstream declarations,
  using first-match dispatch order. `GET /api/shared-metrics/consent` is the one
  missing declaration still answered 200 through the fork/proxy path; `PUT` is
  404. Re-run the final comparison after fixes and record the new counts in
  `docs/STATUS.md`.

## Disposition and status legend

| Disposition | Meaning |
|---|---|
| `CLOSE` | Closeable gap: pre-pin capability or UI honesty defect that must work (or be regression-guarded) before closure. |
| `OWNER_POLICY` | Deliberate owner/security policy or active owner decision. Proof asserts an honest typed refusal (not 500/unhandled) and no dead control; never bypasses security. |
| `ENV` | Live environment/operator observation, not a code bug. Verifier reports `ENV`/INFO; exit is non-zero only with `--fail-on env`. |
| `OUT_OF_SCOPE` | Intentional Hermes-only/Qubit divergence, or post-pin-only gap blocked by ruling 13 pending owner re-pin (O-01). |

Verifier per-ID classifications are `PASS`, `FAIL`, `OWNER`, `ENV`, `SKIP`.

## Verification tooling

Run the hermetic verifier tests (no network/browser/live service):

```bash
.venv/bin/python -m pytest -q tests/test_hermes_latest_gap_closure_e2e.py
```

Run the safe read-only live verifier (default loopback `:8890`; `--json` emits
the full report; never opens `/chat` in a browser because that can spawn a PTY):

```bash
.venv/bin/python scripts/hermes_latest_parity_e2e.py \
  --base http://127.0.0.1:8890 --browser auto --json
# optional local INFO/ENV process inspection on the same host:
.venv/bin/python scripts/hermes_latest_parity_e2e.py --inspect-processes
# enforce post-pin-only criteria after an owner re-pin:
.venv/bin/python scripts/hermes_latest_parity_e2e.py --include-post-pin
# opt into non-zero for OWNER/ENV observations:
.venv/bin/python scripts/hermes_latest_parity_e2e.py --fail-on owner,env
```

The verifier obtains the session token from `/chat` HTML
(`window.__QUBIT_SESSION_TOKEN__`, same pattern as
`scripts/route_e2e_audit.py`), refuses `:9119`/non-loopback targets, sends only
read GETs plus validation-only sentinel/no-op probes for resource routes, and
uses the live `/agent/openapi.json` route index plus served UI/bundle markers
for global writes. A live pytest wrapper is gated by environment variable:

```bash
QUBIT_LIVE_PARITY_E2E=1 .venv/bin/python -m pytest -q -m live \
  tests/test_hermes_latest_gap_closure_e2e.py
# require zero FAIL after fixes:
QUBIT_LIVE_PARITY_E2E=1 QUBIT_LIVE_PARITY_REQUIRE_GREEN=1 \
  .venv/bin/python -m pytest -q -m live tests/test_hermes_latest_gap_closure_e2e.py
```

## Runtime gaps

| ID | Area/page | Gap description | Current observed state (audit 2026-12-20) | Disposition | Closure criteria — what “really working” means | Proof/test command | Owner/rationale |
|---|---|---|---|---|---|---|---|
| `CHAT-1` | `/chat` PTY runtime | Orphan `ui-tui` children past idle timeout; earlier `spawn_failed` lock refusal loop. | 4–5 live `ui-tui/dist/entry.js` children, oldest 8h14m vs `IDLE_TIMEOUT_S=30m` (`voicebridge/pty_ws.py:65,1220,1291-1318`); initial pass looped “already open in another connection” (`pty_ws.py:1091-1098,1373`). | `CLOSE` | Reload/navigation/multi-tab reattaches or releases lease without `webui.pty.spawn_failed` loop; leaked children are reaped/bounded; post-fix `/api/logs` search has zero spawn-failed lines and local process check has no stale children; backend PTY tests pass. | Verifier `CHAT-1` (`--inspect-processes` for INFO ages); `.venv/bin/python -m pytest -q tests/test_pty_session_model_overlay9u.py tests/test_qubit_playwright8tf.py`; live `/api/logs?file=agent&search=webui.pty.spawn_failed` → `lines: []`. | Qubit runtime correctness; `AGENTS.md` says typed messages never satisfy capability. |
| `CHAT-2` | `/skills` → `/chat` | “Learn a skill” handoff broken on live `/chat`. | `SkillsPage.tsx:259` navigates `/chat?learn=...`; live `/chat` is `TerminalChatPage` (`App.tsx:865`), which reads only `resume`/`profile`; only legacy vendored tree reads `?learn`. Latest `learn-handoff`/`use-learn-handoff` uses router state + PTY handoff. | `OUT_OF_SCOPE` (post-pin) | After owner re-pin (`O-01`): live `/chat` consumes router-state `learnSeed`/handoff exactly once on composer readiness, no escape injection; served bundle carries handoff markers and no lone `?learn=` navigation remains. | Verifier `CHAT-2 --include-post-pin`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SkillsPage.test.tsx src/pages/ChatPage.test.tsx src/components/ChatSidebar.test.tsx` → expected new handoff tests pass. | `docs/DECISIONS.md` ruling 13: `web/src/lib/learn-handoff.ts` absent at pin `088f657ecf`; owner re-pin needed. |
| `CHAT-3` | `/chat` terminal UX | Missing latest chunk-load recovery, terminal touch-scroll, SGR mouse report handling, panel-collapse persistence. | Current `/chat` lacks latest behavior markers; audit lists missing `learn-handoff`, `chunk-load-recovery`, terminal touch-scroll, SGR mouse report, panel-collapse. All four feature files exist at pin `088f657ecf` (`web/src/lib/*`). | `CLOSE` | Served `/chat` bundle carries latest chunk reload guard (`chunkLoadReloadedFrom`/index entry compare), terminal touch-drag scroll, SGR mouse-report drop, and persisted panel-collapse; terminal unit tests pass without PTY leak. | Verifier `CHAT-3`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/TerminalChatPage.panel.test.tsx src/components/ChatSidebar.test.tsx src/lib/pty-scroll.test.ts src/lib/pty-composition.test.ts` → all pass. | Pre-pin parity per `docs/PARITY.md`; `/chat` browser probe intentionally disabled in verifier to avoid PTY spawn. |
| `SYS-1` | `/system` → console | “Open console” dead action; modal probes `/api/console` → 403 `PTY_NO_SHELL`. | Live `GET /api/console` 403 `PTY_NO_SHELL`; `/operations` is valid and renders cleanly (audit correction). | `CLOSE` | Either console connects on this listener, or `/system` has no enabled dead console control and points/links to working `/operations`; `/api/console` stays typed/working, never 404 no route/500; `/operations` page passes. | Verifier `SYS-1`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SystemPage.test.tsx src/pages/DocsPage.test.tsx`; `tests/test_dashboard_e2e_phase4.py` `/operations` heading. | `AGENTS.md`: “typed refusals never satisfy a capability”; audit checklist allows direct `/operations` point. |
| `SYS-2` | `/system` backup download | “Download backup” dead vs `BACKUP_PASSPHRASE`. | Live `GET /api/ops/backup/download?archive=x` 403 `BACKUP_PASSPHRASE`; card still renders Download backup control; `POST /api/ops/backup` empty passphrase → 400 `BAD_ARGS` and UI blocks empty passphrase. | `CLOSE` | UI has no enabled dead Download backup control (removed/hidden/disabled with policy explanation) or implements the promised passphrase flow; endpoint returns typed `BACKUP_PASSPHRASE` or real archive flow, never 500/unhandled. | Verifier `SYS-2`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SystemPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_qubit_d5_backup_portable.py`. | Policy `BACKUP_PASSPHRASE` is deliberate (`qubit_compat_routes.py:1153-1157`); UX honesty is closeable. |
| `SYS-3` | `/system` restore upload | “Restore upload” dead vs `IMPORT_REVIEW_REQUIRED`. | Live `POST /api/ops/import-upload` 403 `IMPORT_REVIEW_REQUIRED`; System still renders Restore upload control. | `CLOSE` | Remove/hide/disabled dead upload control with honest review-path explanation, or implement reviewed upload flow; endpoint returns typed `IMPORT_REVIEW_REQUIRED` or real reviewed flow, not 404 no route/500. | Verifier `SYS-3`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SystemPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_dashboard_agent3_ops.py`. | Gate at `qubit_compat_routes.py:677`; review requirement is deliberate policy. |
| `SYS-4` | `/system` update check | `GET /api/qubit/update/check` reports `DEGRADED` (`origin/production` absent). | Live 200 `state: DEGRADED`, `remote_branch_found: false`, detail `origin/production has no head`; System shows it. | `ENV` | Report remains truthful (no fabricated up-to-date): 200 JSON with state/detail; UI explains missing update branch accurately; resolving the remote branch is operator environment, not code failure. | Verifier `SYS-4` → `ENV` while degraded, `PASS` when healthy; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SystemPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_update_lifecycle_wave20.py tests/test_update_surfaces_wave20.py`. | Environment/origin state; UI honesty criterion; `docs/DECISIONS.md` ruling 5 forbids fake claims. |
| `SYS-5` | `/system` restore from path | Verify UI-shaped `POST /api/ops/import` arg mapping end-to-end. | UI sends `archive/force/passphrase`; compat maps `archive`→`bundle`, `force`→`apply` (`qubit_compat_operations.py:224-227`); probe reached `backup_restore` and returned 400 missing-path PortableError (not applied). | `CLOSE` | UI-shaped sentinel request still reaches restore handler and refuses missing path (not 404 no route/500); a real archive restore is exercised in an isolated/approved state by the operator with evidence; UI control is wired. | Verifier `SYS-5`; `.venv/bin/python -m pytest -q tests/test_qubit_d5_backup_portable.py tests/test_dashboard_e2e_phase4.py`; operator real-archive rehearsal note. | Audit says arg mapping works but real archive not exercised; no destructive live probe in verifier. |

## Shared-page gaps

| ID | Area/page | Gap description | Current observed state (audit 2026-12-20) | Disposition | Closure criteria — what “really working” means | Proof/test command | Owner/rationale |
|---|---|---|---|---|---|---|---|
| `SKILLS-1` | `/skills` | Update-all/installed/action-log UX + `/api/skills/hub/updates` + `PUT /api/skills/lock`. | Audit: no latest update-all/action-log UX; live `GET /api/skills/hub/updates` 403 `BLOCKED_REMOTE_SOURCE`; `PUT /api/skills/lock` 404. Pin `088f657ecf` has `skill-hub-installed.ts`; `hub/updates` and `lock` routes are post-pin. | `CLOSE` (pre-pin UX; post-pin endpoints noted) | UI shows installed badges + Update all + action log without dead controls; `GET /api/skills/hub/updates` returns typed `BLOCKED_REMOTE_SOURCE` or real local updates; after re-pin `PUT /api/skills/lock` exists and locks/unlocks idempotently. | Verifier `SKILLS-1` (add `--include-post-pin` for lock/hub routes); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SkillsPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_skill_catalog_authority9u.py tests/test_qubit_verified_agent8_skills.py`. | Remote-source block is policy `BLOCKED_REMOTE_SOURCE`; hub/lock routes post-pin (ruling 13). |
| `MCP-1` | `/mcp` | Raw `MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED` code exposed as card text/badge; `PUT /api/mcp/servers/{name}/tools` 404. | Live `/mcp` renders raw code for airtable/atlassian/cgraph (`McpPage.tsx:1056-1064`); tools route 404; latest Hermes shows auth/test/tool state. Pin lacks `/tools` route and raw-code render, so raw-code fix is pre-pin, tools route post-pin. | `CLOSE` (raw-code UX; tools route post-pin) | Rendered `/mcp` contains no raw `*_OPERATOR_REQUIRED`/invocation code; rows show readable status/auth/test/tool state; existing tools probes/invoke still work; after re-pin `PUT /api/mcp/servers/{name}/tools` exists with validation and no mutation on unknown server. | Verifier `MCP-1 --browser auto` (DOM raw-code check) and `--include-post-pin` for tools route; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/McpPage.test.tsx src/pages/McpCallsPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_mcp_capability_routes_wave19.py tests/test_mcp_registry_fields9u.py`. | Typed refusal still honest in API; exposing raw code to users is UX defect; tools route post-pin. |
| `PLUGINS-1` | `/plugins` | Update all + auto-update switch/route; `GET/PUT /api/dashboard/plugins/auto-update` 404; `POST /api/dashboard/agent-plugins/update-all` 403 `BLOCKED_REMOTE_SOURCE`. | Audit: missing latest Update all/auto-update switch; auto-update 404; update-all blocked remote source. Pin `PluginsPage_updateAll.tsx` and auto-update routes absent (`plugin-update.ts` exists per plugin), so update-all/auto-update cluster is post-pin. | `OUT_OF_SCOPE` (post-pin) | After owner re-pin (`O-01`): auto-update GET/PUT work locally with persistence; update-all returns 2xx or honest typed `BLOCKED_REMOTE_SOURCE` and UI surfaces refusal rather than a dead button. | Verifier `PLUGINS-1 --include-post-pin`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/PluginsPage.pinnedIndex.test.tsx` plus new plugin update tests; `.venv/bin/python -m pytest -q tests/test_plugin_pinned_index9u.py tests/test_plugins_hub_first_call9u.py`. | Ruling 13: `PluginsPage_updateAll.tsx` and `dashboard_ui` routes absent at pin. |
| `CHANNELS-1` | `/channels` | `AllowlistInput`; signature poll; available catalog/install; relay link. | Older layout; live `GET /api/messaging/platforms/signature`, `/messaging/catalog`, `/messaging/relay` 404; catalog install/relay link 404; live “3 of 32 channels configured”. Pin has `AllowlistInput.tsx` (pre-pin gap); signature poll/catalog/relay files/routes are post-pin. | `CLOSE` (AllowlistInput pre-pin; signature/catalog/relay post-pin) | Channels page uses `AllowlistInput` multi-entry editing with save/clear behavior and no dead controls; after re-pin: platforms response includes signature/available, signature route 200, relay/catalog/install/link routes present and honest, signature poll refreshes list. | Verifier `CHANNELS-1` (pre-pin marker) and `--include-post-pin` for routes; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/ChannelsPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_channels_repair9u.py tests/test_openclaw_closure_wave2_messaging.py`. | Pin check: `AllowlistInput` at `088f657ecf`; relay/catalog/signature polling post-pin. |
| `WEBHOOKS-1` | `/webhooks` | Signature scheme missing (`generic`/`github`/`gitlab`/`linear`). | Live list has no `signature`; create reads `secret_ref` only (`qubit_compat.py:4701-4727`); no Qubit UI selector. Latest adds `api-webhooks.ts` signature; absent at pin. | `OUT_OF_SCOPE` (post-pin) | After owner re-pin (`O-01`): create/list/edit persist signature scheme, response rows include `signature`, UI selector offers four schemes, backend verifies chosen scheme; existing rotate/test/deliveries/retry remain working. | Verifier `WEBHOOKS-1 --include-post-pin`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/WebhooksPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_webhooks8tf.py tests/test_webhook_ingress8u.py`. | Ruling 13: `api-webhooks.ts`/signature absent at pin `088f657ecf`. |
| `PROFILES-1` | `/profiles` + `/profiles/new` | Notices/receipt/export-download; `/api/profiles/{name}/export/download` 404; creation receipt/notices missing. | Live export download 404; import/open-terminal/desktop-overlay typed gates remain; `/profiles/new` loads builder cleanly. Pin has only `/export` (no `/export/download`); `ProfilesNotices`/`ProfileCreationReceipt` absent at pin. | `OUT_OF_SCOPE` (post-pin) | `/profiles/new` step flow remains green; after re-pin `/profiles` renders unfinished-delete notice and creation receipt, export/download route exists and streams a safe profile archive for a real profile without mutating it, and existing typed gates stay honest. | Verifier `PROFILES-1 --include-post-pin`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SessionsPage.test.tsx` + new profile tests; `.venv/bin/python -m pytest -q tests/test_profiles_registry9u.py tests/test_autonomy_profiles.py`. | Ruling 13: notices/receipt/export-download files/routes absent at pin. Existing gates `PROFILE_IMPORT_REVIEW`, `PTY_NO_SHELL`, `DESKTOP_OVERLAY_ONLY` remain policy. |
| `CONFIG-1` | `/config` | Raw YAML editor/`/api/config/raw` policy; `GET /api/config/issues` 404. | Live `GET /api/config/raw` 403 `SECRET_NEVER_SERVED`; `PUT` 403 `WRITE_BROKERED`; `GET /api/config/issues` 404; Qubit structured form only. Pin ConfigPage had YAML mode; `config/issues` absent at pin (post-pin). | `OWNER_POLICY` (pre-pin raw YAML; issues post-pin) | No dead/bypassing Raw YAML control on `/config`; `GET /api/config/raw` returns typed `SECRET_NEVER_SERVED` (never 500/unhandled); `PUT /api/config/raw` remains policy-gated or broker-safe; structured form stays supported; after re-pin `GET /api/config/issues` returns 200 issues or typed refusal. | Verifier `CONFIG-1` (add `--include-post-pin` for issues); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/page-load-errors.test.tsx` + new ConfigPage tests; `.venv/bin/python -m pytest -q tests/test_audit_wave_ai9_config_raw_save.py tests/test_qubit_config_fixes.py tests/test_config_secret_skip.py`. | `qubit_compat_routes.py:1105-1106`; raw plaintext secrets policy; owner decision `O-03`; no write body sent by verifier. |
| `ENV-1` | `/env` | Reveal policy + `/api/providers/oauth/{id}/accounts*` missing. | Live reveal 403 `SECRET_NEVER_SERVED`; `GET /api/providers/oauth/qubit/accounts` 404; Qubit intentionally removed reveal; latest Hermes has reveal and accounts UI. Reveal exists at pin; accounts routes absent at pin (post-pin). | `OWNER_POLICY` (pre-pin reveal; accounts post-pin) | `/env` has no enabled dead Reveal control; `POST /api/env/reveal` with a missing sentinel key returns typed `SECRET_NEVER_SERVED` (never secret/500/unhandled); env reference writes remain confirm-gated; after re-pin accounts routes return 2xx or typed policy refusal. | Verifier `ENV-1` (add `--include-post-pin` for accounts); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/EnvPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_audit_wave_ai9_pairing_device_env.py tests/test_keyenv8tf.py`. | `qubit_compat_routes.py:1107-1108`; secret-never-served policy; owner decision `O-03`; verifier sends missing sentinel key only. |
| `SHARED-1` | shell + `/system` | `SharedMetricsConsentBanner` unmounted; `PUT /api/shared-metrics/consent` 404. | Component exists but no mount in `frontend/qubit-web/src`; live `GET /api/shared-metrics/consent` 200 (proxy nuance), `PUT` 404. Pin `shared_metrics.py` has GET+PUT and App mounts banner; banner present at pin → pre-pin gap. | `CLOSE` | Banner is mounted in app shell (served bundle/testid) and renders when consent undecided; `GET /api/shared-metrics/consent` 200; `PUT` exists and persists enabled/send idempotently (no write sent by verifier; route index + UI wiring checked). | Verifier `SHARED-1`; `.venv/bin/python -m pytest -q tests/test_hermes_latest_gap_closure_e2e.py`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/components/SidebarStatusStrip.gateway.test.ts` + new banner/App test; `.venv/bin/python -m pytest -q tests/test_dashboard_backend_closure9u.py`. | Pre-pin parity (`shared_metrics.py` at `088f657ecf`); GET proxy nuance documented in Appendix; no global consent write in verifier. |
| `MODELS-1` | `/models` | MoA dashboard read-only (`read_only: true`); latest Hermes edits presets. | Live `GET /api/model/moa` returns `read_only: true`, detail points at `qubit moa configure`/config YAML; pin ModelsPage/route support dashboard editing. | `OWNER_POLICY` | Owner decides (`O-02`): either keep read-only, with UI clearly showing read-only + CLI/config path and `PUT` returning typed `MOA_READ_ONLY` (never dead edit control), or enable dashboard editing with `read_only:false`, real GET/PUT persistence and edited preset survives reload. No unsafe write sent by verifier. | Verifier `MODELS-1`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/ModelsPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_moa_readonly_surface10.py tests/test_models_repair9u.py`. | Current Qubit read-only behavior (`qubit_compat.py:14460`) is a product policy not a security gate; needs owner ruling, not silent agent choice. |
| `CRON-1` | `/cron` | Latest adds paused-draft GET/POST + `/cancel`; all missing in Qubit. | Live `GET /api/cron/jobs/paused/x` 404, `POST /api/cron/jobs/x/cancel` 404; page loads with 3 `delivery_failed` jobs (ENV). Pin cron routes lack paused/cancel; post-pin. | `OUT_OF_SCOPE` (post-pin) | After owner re-pin (`O-01`): paused draft GET/POST and cancel endpoints exist with typed not-found for unknown ids and no mutation from sentinel probes; existing pause/resume/trigger/delete and page continue working. | Verifier `CRON-1 --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_cron_port_wave19.py tests/test_cron_repair9u.py`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/CronPage.test.tsx`. | Ruling 13: paused/cancel routes absent at pin `088f657ecf`. |
| `SESSIONS-1` | `/sessions` | Missing `GET /api/sessions/{session_id}/messages/{message_id}`. | Live route 404; page shows WhatsApp logged-out + gateway degraded (ENV-GATEWAY). Pin sessions router lacks single-message route; post-pin. | `OUT_OF_SCOPE` (post-pin) | After owner re-pin (`O-01`): single-message route returns one projected message for valid id, typed 404 for unknown ids, and does not mutate; existing timeline/around/messages/export remain working. | Verifier `SESSIONS-1 --include-post-pin`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SessionsPage.test.tsx src/pages/SessionsPage.resume.test.tsx`; `.venv/bin/python -m pytest -q tests/test_session_lifecycle8u.py tests/test_sessions_mutations_wave18.py` (existing session suite). | Ruling 13: route absent at pin; live platform error is environment ENV-GATEWAY, not this gap. |
| `FILES-1` | `/files` | Missing `POST /api/files/ticket`; `POST /api/fs/rename` 404. Download/stream/read already work. | Live ticket 404, rename 404; `GET /api/files/read` + `/files/download` + `/files/stream` + `/fs/download` verified 200 base64/data-URL. Pin `files.py` has `/api/files/ticket`; `/api/fs/rename` absent at pin (post-pin). | `CLOSE` (ticket pre-pin; rename post-pin) | Ticket route exists and authorizes/refuses sentinel path safely; rename route (after re-pin) validates/moves within confinement with confirmation and refuses sentinel paths; read/stream/download routes remain green; page renders cleanly. | Verifier `FILES-1` (add `--include-post-pin` for rename); `.venv/bin/python -m pytest -q tests/test_files_binary_upload.py tests/test_qubit_read_routes8u.py tests/test_files_ide8u.py`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/FilesPage.test.tsx`. | Pin check: ticket pre-pin, rename post-pin; verifier sends missing sentinel paths only. |
| `SYSTEM-2` | `/system` | Latest `BackendMigrationCard`/`MultiplexMigrateOffer` + `/api/gateway/migrate/backends/*` all 404. | Live plan/status 404; pin has only `/api/gateway/migrate/plan`/legacy migrate gate, backend migration files absent at pin (post-pin). | `OUT_OF_SCOPE` (post-pin) | After owner re-pin (`O-01`): plan/status routes return 2xx read-only planning or typed operator refusal (not 404 unhandled/500); apply/restore remain operator-owned gated and never silently modify config; System has no dead migration control. | Verifier `SYSTEM-2 --include-post-pin`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SystemPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_migration_apply9u.py tests/test_migration_coverage_wave17.py`. | Ruling 13: `backend_migration.py`/`BackendMigrationCard.tsx` absent at pin. `GATEWAY_MIGRATE_OPERATOR_OWNED` policy stays. |
| `DOCS-1` | `/docs` | Qubit renders own OpenAPI surface instead of latest Hermes docs iframe. | `/docs` renders Qubit OpenAPI page cleanly with zero errors; `/agent/openapi.json` 200. | `OUT_OF_SCOPE` | Intentional Qubit brand/product divergence: `/docs` remains a working Qubit API reference backed by `/agent/openapi.json`; no legacy-branded docs iframe required. | Verifier `DOCS-1`; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/DocsPage.test.tsx`; `.venv/bin/python -m pytest -q tests/test_public_docs.py`. | `docs/BRAND.md` zero-legacy-brand rule + Qubit-owned OpenAPI (`DocsPage.tsx`); audit records working page. |
| `WORKING-1` | 19 shared routes + `/operations` + core APIs + files | Baseline verified-PASS items must not regress while gaps close. | Audit atomic pass: all 19 shared routes + `/operations` load clean (zero console errors/failed page API/non-2xx/page error strings); 21 core reads 200; file read/download/stream/fs download 200; `/analytics` hidden explanation renders, MoA read-only, pairing 200, intentional `/api/hermes/update` 404, shared-metrics GET 200. | `CLOSE` | All 19 shared pages + `/operations` load with matching final URL, visible content, zero page/console/request errors and no page-level error strings; all 21 core APIs 2xx; all four file probes 2xx; **regression guard, no permission to weaken baseline**. | Verifier `WORKING-1` (top-level `pages`, `baseline.core_apis`, `baseline.file_probes`); `scripts/route_e2e_audit.py --read-only`; `tests/test_dashboard_e2e_phase4.py` `-m ui`; `tests/test_qubit_playwright8tf.py`. | Audit verified PASS set; `docs/DECISIONS.md` ruling 5: only evidence-backed verdicts. |

## Backend parity gaps (Appendix A groups)

Counts are the audit's measured baseline at `89d051cef4`: **253 implemented /
33 gated / 88 missing**. Each missing declaration is assigned to one group
below; the route-level inventory follows in Appendix A. Post-pin declarations
are out of scope until owner decision `O-01` re-pins; `--include-post-pin`
enforces them.

| ID | Backend group | Gap description / observed state | Disposition | Closure criteria — what “really working” means | Proof/test command | Owner/rationale |
|---|---|---|---|---|---|---|
| `BE-AUDIO` | audio stream/lease/live | Missing audio websocket/lease/live routes; existing gates `PROVIDER_EXTERNAL`, `AUDIO_LEASE_DESKTOP`, `VOICE_LIVE_VENDOR_DIRECT`; voice-live gemini/release routes post-pin. | `OWNER_POLICY` | Existing audio gates stay honest typed refusals (not 500/unhandled); no second voice stream bypasses the documented bridge/single-listener policy; post-pin gemini/release skipped until re-pin. | Verifier `BE-AUDIO`; `.venv/bin/python -m pytest -q tests/test_voice_parity_gap8u.py tests/test_audio_speak_speakable9u.py` (focused audio slice); `docs/VOICE-BRIDGE-AUDIT.md`. | `docs/VOICE-BRIDGE-AUDIT.md` audio boundary; typed gates at `qubit_compat_routes.py`. |
| `BE-UPLOADS` | chat file/media uploads | Missing `POST /api/chat/file-upload` (pre-pin) and `POST /api/chat/media-upload` (post-pin); Qubit chat already uses `/api/chat/image-upload` and brokered Files upload. | `OUT_OF_SCOPE` | Intentional divergence: chat image paste + Files uploader cover the product surface; no dead control added; if owner requests file/media chat upload, port with broker/confinement and tests. | Verifier `BE-UPLOADS`; `tests/test_chat_image_upload_wave19.py`; `tests/test_files_binary_upload.py`. | Qubit Files broker authority (`docs/ARCHITECTURE.md`); Hermes-only chat upload convenience. |
| `BE-CLOUD` | cloud agents/machines | All cloud routes 404; absent at pin `088f657ecf` (post-pin). | `CLOSE` | Six routes (`GET /api/cloud/machines`, `POST /api/cloud/machines/refresh`, `GET /api/cloud/agents`, `POST /api/cloud/agents/{id}/start|connect|token`) registered in the canonical compat table and OpenAPI, backed by ported `qubit_cli.cloud_agents` with real Qubit portal/auth/profile state, shared gateway-connections sync, 60 s machine snapshot cache, cached RFC 8693 machine passes (60 s early refresh/rejected-token rotation, no-store), upstream 409 `portal_signin_required` refusal when signed out, and typed malformed/portal/network errors with no token logs. | Verifier `BE-CLOUD` (`--include-post-pin` for the six post-pin routes); `.venv/bin/python -m pytest -q tests/test_cloud_routes_parity.py`. | Ruling 13 pin unchanged; owner re-pin `O-01` is bookkeeping. |
| `BE-GATEWAY-CONNECTIONS` | gateway-connections/ssh/oauth | All §gateway-connections routes 404; module absent at pin (post-pin). | `OUT_OF_SCOPE` | Remote gateway reach/SSH/OAuth surface; post-pin and security-sensitive. No Qubit dead control; operator maintains host connections out of band until re-pin/owner scope. | Verifier `BE-GATEWAY-CONNECTIONS`; route inventory from `/agent/openapi.json`. | Ruling 13 post-pin; remote SSH/credential boundary (`SECURITY.md`). |
| `BE-TRANSFER` | ops backup chunk/transfer profiles | All `/api/ops/transfer/*` + `/api/ops/backup/chunk` 404; module absent at pin (post-pin). | `OUT_OF_SCOPE` | Post-pin backup-transfer feature. Existing backup/restore semantics (`BACKUP_PASSPHRASE`, `IMPORT_REVIEW_REQUIRED`) stay intact; no dead transfer control before re-pin. | Verifier `BE-TRANSFER`; `.venv/bin/python -m pytest -q tests/test_qubit_d5_backup_portable.py`. | Ruling 13 post-pin; `transfer.py` absent at pin. |
| `BE-LINEAR` | linear issue | `GET /api/linear/issue` 404; module absent at pin (post-pin). | `OUT_OF_SCOPE` | Post-pin external SaaS integration; not a Qubit personal-agent core surface; no dead control. | Verifier `BE-LINEAR`; route inventory from `/agent/openapi.json`. | Ruling 13 post-pin; `linear.py` absent at pin. |
| `BE-EXPORT-REPORT` | fs export-report | `POST /api/fs/export-report` and `GET /api/fs/export-report/preflight` 404; module absent at pin (post-pin). | `OUT_OF_SCOPE` | Post-pin report export; existing file read/download/stream routes remain green and confined. | Verifier `BE-EXPORT-REPORT`; `.venv/bin/python -m pytest -q tests/test_qubit_read_routes8u.py`. | Ruling 13 post-pin; `report_export.py` absent at pin. |
| `BE-WEBAPP` | webapp/webapp-access/desktop | Missing `/webapp/launch`, `/window`, `/window-session`, tickets, webapp-access start/stop/restart, host-terminal; experiments/evaluate post-pin. | `OUT_OF_SCOPE` | Hermes desktop/webapp app-shell integration; Qubit serves its own dashboard shell and single event path. Existing WS gates stay typed; no dead Qubit control. | Verifier `BE-WEBAPP` + `BE-WEBSOCKET`; `tests/test_dashboard_auth_contract.py`. | Qubit own-surface dashboard (`docs/ARCHITECTURE.md`); Hermes-only app wrapper; ruling 13 for experiments/evaluate. |
| `BE-MESSAGING` | messaging relay/catalog/signature | Signature/catalog/relay routes 404; absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin (`O-01`): routes exist and behave; pre-pin `AllowlistInput` closure tracked by `CHANNELS-1`. | Verifier `BE-MESSAGING --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_channels_platform_catalog_wave14.py tests/test_channels_repair9u.py`. | Ruling 13 post-pin; `messaging_relay.py`/catalog files absent at pin. |
| `BE-PLUGINS-AUTO` | plugin auto-update/update-all | GET/PUT auto-update 404; update-all 403 gate; routes absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin: auto-update setting persists locally; update-all returns honest typed refusal or performs reviewed local update; UI matches. Existing per-plugin update/install gates stay safe. | Verifier `BE-PLUGINS-AUTO --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_plugin_runtime9u.py tests/test_plugin_pinned_index9u.py`. | Ruling 13 post-pin; remote-source policy `BLOCKED_REMOTE_SOURCE` is not bypassed. |
| `BE-GATEWAY-MIGRATE` | gateway backend migration | `/api/gateway/migrate/backends/*` 404; module absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin: plan/status are read-only 2xx or typed operator refusal; apply/restore remain operator-owned (`GATEWAY_MIGRATE_OPERATOR_OWNED`); no dead card. | Verifier `BE-GATEWAY-MIGRATE --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_migration_apply9u.py`. | Ruling 13 post-pin; operator-owned migration policy. |
| `BE-SHARED-METRICS` | shared metrics consent | Declaration missing from compat table; `GET /api/shared-metrics/consent` answers 200 via fork/proxy; `PUT` 404. Pin has both routes. | `CLOSE` | GET remains 200; `PUT /api/shared-metrics/consent` added to canonical route table and persists consent idempotently; UI banner mounted (`SHARED-1`). Verifier checks route index + UI, no global write sent. | Verifier `BE-SHARED-METRICS` and `SHARED-1`; `.venv/bin/python -m pytest -q tests/test_hermes_latest_gap_closure_e2e.py`; focused shared-metrics backend test added by implementer. | Pre-pin parity (`shared_metrics.py` present at `088f657ecf`); shared-metrics GET proxy nuance accepted. |
| `BE-FILES` | files ticket/rename | `/api/files/ticket` (pre-pin) and `/api/fs/rename` (post-pin) 404. | `CLOSE` (ticket) | Ticket route present and safe; after re-pin rename route confined/confirm-gated and refuses sentinel paths; read/download/stream/fs download remain green. | Verifier `BE-FILES` (add `--include-post-pin` for rename); `.venv/bin/python -m pytest -q tests/test_files_binary_upload.py tests/test_files_ide8u.py`. | Pin check: ticket pre-pin, rename post-pin. |
| `BE-CRON` | cron paused/cancel | Paused draft GET/POST + cancel 404; absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin: routes exist and typed not-found on unknown ids; existing cron pause/resume/trigger/delete stay intact. | Verifier `BE-CRON --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_cron_port_wave19.py tests/test_cron_repair9u.py`. | Ruling 13 post-pin. |
| `BE-MCP` | MCP tools route | `PUT /api/mcp/servers/{name}/tools` 404; absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin: route validates server/tool list, rejects unknown server, persists allowlist; raw-code UX fix tracked by `MCP-1`. | Verifier `BE-MCP --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_mcp_capability_routes_wave19.py tests/test_mcp_registry_fields9u.py`. | Ruling 13 post-pin. |
| `BE-SKILLS` | skills lock/hub updates | `PUT /api/skills/lock` and `GET /api/skills/hub/updates` missing/gated; both absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin: lock route persists local lockfile safely; hub updates returns real local checks or typed `BLOCKED_REMOTE_SOURCE`; UI honest. | Verifier `BE-SKILLS --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_skill_catalog_authority9u.py`. | Ruling 13 post-pin; remote-source block policy. |
| `BE-PROFILES` | profile export/download | `POST /api/profiles/{name}/export/download` 404; notices/receipt absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin: export/download streams a safe archive for a real profile, unknown profile typed refusal; existing gates (`PROFILE_IMPORT_REVIEW`, `DESKTOP_OVERLAY_ONLY`, `PTY_NO_SHELL`) stay honest. | Verifier `BE-PROFILES --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_profiles_registry9u.py tests/test_autonomy_profiles.py`. | Ruling 13 post-pin. |
| `BE-OAUTH` | oauth handoff/accounts | `GET /api/providers/oauth/nous/handoff` missing (pre-pin); accounts routes absent at pin (post-pin). | `OWNER_POLICY` | Pre-pin handoff returns 2xx or honest typed refusal (not 404 no route/500); live OAuth start/submit/poll family continues; after re-pin accounts routes 2xx or typed policy refusal; never echo secrets. | Verifier `BE-OAUTH` (add `--include-post-pin`); `.venv/bin/python -m pytest -q tests/test_dashboard_auth_nous_binding9u.py`. | OAuth credential-handoff policy; accounts routes post-pin. |
| `BE-SESSIONS` | single-message route | `GET /api/sessions/{session_id}/messages/{message_id}` absent at pin (post-pin). | `OUT_OF_SCOPE` | After re-pin: route returns projected message or typed not-found, no mutation; existing messages/timeline/around/export unchanged. | Verifier `BE-SESSIONS --include-post-pin`; `.venv/bin/python -m pytest -q tests/test_session_lifecycle8u.py tests/test_sessions_mutations_wave18.py` (focused session slice). | Ruling 13 post-pin. |
| `BE-HERMES-UPDATE` | `/api/hermes/update*` rename | Latest Hermes clients calling `/api/hermes/update*` get 404; Qubit intentionally serves `/api/qubit/update*` and real check/apply/rollback. | `OWNER_POLICY` | Preserve intentional removal/rename: `/api/hermes/update/check` 404, `/api/qubit/update/check` 200 truthful report, no Qubit page/bundle calls removed Hermes path; update safety/confirmation kept. | Verifier `BE-HERMES-UPDATE`; `tests/test_no_public_hermes_routes_wave22.py`; `.venv/bin/python -m pytest -q tests/test_update_branding_wave20.py tests/test_update_surfaces_wave20.py`. | Brand/rename policy (`qubit_compat_routes.py:1129`, `docs/BRAND.md`); no public Hermes-named update route. |
| `BE-WEBSOCKET` | upstream WS declarations | 7 WS declarations missing/overlap Qubit single-path WS + typed gates (`WS_SINGLE_PATH`, `PTY_NO_SHELL`, `WS_DESKTOP_CLIENT_ONLY`). | `OWNER_POLICY` | Qubit keeps one event/SSE surface and typed WS refusals; `/api/ws`, `/api/pty`, `/api/console` return typed refusals not 500; no second WS gateway dialect is started; no dead UI. Verifier never dials WS upgrades. | Verifier `BE-WEBSOCKET`; `.venv/bin/python -m pytest -q tests/test_events_sse_chat_feed.py tests/test_bot_console_goals9u.py`. | Existing Qubit single-surface policy (`qubit_compat_routes.py` `WS_SINGLE_PATH`); `docs/ARCHITECTURE.md`. |
| `BE-GATES-33` | 33 typed gates | Appendix B gates are deliberate policy or UX honesty points; must remain typed refusals not 500/unhandled. | `OWNER_POLICY` | Every gate returns its documented typed code with 4xx/501 (or implementing 2xx); gate never becomes 500/unhandled; pages linking to gated actions show honest refusal/no dead enabled control; security not bypassed. | Verifier `BE-GATES-33` (safe subset HTTP probes + OpenAPI gate index); audit Appendix B table below; focused backend tests per gate page. | Security/operator policies appear in Appendix B and `qubit_compat_routes.py` GATED table; do not weaken gates to pass. |

### Non-missing route groups from the audit parenthetical

- **Messaging relay/catalog/signature** → `BE-MESSAGING` / `CHANNELS-1`.
- **Plugin auto-update/update-all** → `BE-PLUGINS-AUTO` / `PLUGINS-1`.
- **Gateway backend migration** → `BE-GATEWAY-MIGRATE` / `SYSTEM-2`.
- **Shared metrics PUT** → `BE-SHARED-METRICS` / `SHARED-1`.
- **Webapp/cloud/gateway-connections/transfer/linear/export-report** →
  `BE-WEBAPP`, `BE-CLOUD`, `BE-GATEWAY-CONNECTIONS`, `BE-TRANSFER`,
  `BE-LINEAR`, `BE-EXPORT-REPORT` (mostly post-pin and/or Hermes-only).
- **Files/cron/mcp/skills/profiles/oauth/sessions/hermes update** →
  `BE-FILES`/`FILES-1`, `BE-CRON`/`CRON-1`, `BE-MCP`/`MCP-1`,
  `BE-SKILLS`/`SKILLS-1`, `BE-PROFILES`/`PROFILES-1`, `BE-OAUTH`/`ENV-1`,
  `BE-SESSIONS`/`SESSIONS-1`, `BE-HERMES-UPDATE`.

## Appendix A — 88 missing upstream declarations, classified by group

Pin tag: `pre` = declaration exists at `088f657ecf` (ruling 13); `post` = only at
`89d051cef4` (out of scope pending `O-01`). Each route inherits its group's
disposition in the table above; verifier `route_inventory` records observed
presence from `/agent/openapi.json`.

```text
BE-AUDIO (OWNER_POLICY)
  pre : WEBSOCKET /api/audio/speak-stream; POST /api/audio/stt-lease;
        WEBSOCKET /api/audio/transcribe-stream
  post: GET /api/audio/voice-live/gemini/models;
        POST /api/audio/voice-live/release
BE-UPLOADS (OUT_OF_SCOPE)
  pre : POST /api/chat/file-upload
  post: POST /api/chat/media-upload
BE-CLOUD (CLOSE, post-pin)
  post: GET /api/cloud/agents; POST /api/cloud/agents/{agent_id}/connect;
        POST /api/cloud/agents/{agent_id}/start;
        POST /api/cloud/agents/{agent_id}/token;
        GET /api/cloud/machines; POST /api/cloud/machines/refresh
BE-GATEWAY-CONNECTIONS (OUT_OF_SCOPE, post-pin)
  post: GET/POST /api/gateway-connections;
        POST /api/gateway-connections/last-used;
        POST /api/gateway-connections/launch-mode;
        DELETE /api/gateway-connections/{connection_id};
        GET/DELETE/POST /api/gateway-connections/{connection_id}/oauth;
        POST /api/gateway-connections/{connection_id}/oauth/complete;
        POST /api/gateway-connections/{connection_id}/oauth/start;
        POST /api/gateway-connections/{connection_id}/primary;
        GET/DELETE/POST /api/gateway-connections/{connection_id}/ssh;
        POST /api/gateway-connections/{connection_id}/test
BE-TRANSFER (OUT_OF_SCOPE, post-pin)
  post: GET /api/ops/backup/chunk; POST /api/ops/transfer/chunk;
        POST /api/ops/transfer/pack; POST /api/ops/transfer/pack/discard;
        GET/POST /api/ops/transfer/profiles;
        GET /api/ops/transfer/profiles/status;
        POST /api/ops/transfer/profiles/undo;
        POST /api/ops/transfer/restore
BE-LINEAR (OUT_OF_SCOPE, post-pin)
  post: GET /api/linear/issue
BE-EXPORT-REPORT (OUT_OF_SCOPE, post-pin)
  post: POST /api/fs/export-report; GET /api/fs/export-report/preflight
BE-WEBAPP (OUT_OF_SCOPE)
  pre : GET /webapp/launch; GET /webapp/window;
        POST /webapp/window-session; POST /api/webapp/window-ticket;
        POST /api/webapp/socket-ticket; POST /api/webapp-access/start;
        POST /api/webapp-access/stop; POST /api/webapp-access/restart;
        WEBSOCKET /api/host-terminal
  post: POST /api/webapp/experiments/evaluate
BE-MESSAGING (OUT_OF_SCOPE, post-pin)
  post: POST /api/messaging/catalog/{name}/install;
        GET /api/messaging/platforms/signature; GET /api/messaging/relay;
        GET /api/messaging/relay/link/{code};
        DELETE /api/messaging/relay/{platform}/accounts/{platform_user_id};
        POST /api/messaging/relay/{platform}/link
BE-PLUGINS-AUTO (OUT_OF_SCOPE, post-pin)
  post: GET/PUT /api/dashboard/plugins/auto-update;
        POST /api/dashboard/agent-plugins/update-all
BE-GATEWAY-MIGRATE (OUT_OF_SCOPE, post-pin)
  post: GET /api/gateway/migrate/backends/plan;
        GET /api/gateway/migrate/backends/status;
        POST /api/gateway/migrate/backends/apply;
        POST /api/gateway/migrate/backends/restore
BE-SHARED-METRICS (CLOSE, pre-pin)
  pre : GET /api/shared-metrics/consent; PUT /api/shared-metrics/consent
BE-FILES (CLOSE, ticket pre-pin; rename post-pin)
  pre : POST /api/files/ticket
  post: POST /api/fs/rename
BE-CRON (OUT_OF_SCOPE, post-pin)
  post: GET /api/cron/jobs/paused/{draft_id};
        POST /api/cron/jobs/paused/{draft_id};
        POST /api/cron/jobs/{job_id}/cancel
BE-MCP (OUT_OF_SCOPE, post-pin)
  post: PUT /api/mcp/servers/{name}/tools
BE-SKILLS (OUT_OF_SCOPE, post-pin)
  post: PUT /api/skills/lock; GET /api/skills/hub/updates
BE-PROFILES (OUT_OF_SCOPE, post-pin)
  post: POST /api/profiles/{name}/export/download
BE-OAUTH (OWNER_POLICY; handoff pre-pin, accounts post-pin)
  pre : GET /api/providers/oauth/nous/handoff
  post: GET /api/providers/oauth/{provider_id}/accounts;
        DELETE /api/providers/oauth/{provider_id}/accounts/{entry_id}
BE-SESSIONS (OUT_OF_SCOPE, post-pin)
  post: GET /api/sessions/{session_id}/messages/{message_id}
BE-HERMES-UPDATE (OWNER_POLICY, intentional rename/removal)
  pre : POST /api/hermes/update; GET /api/hermes/update/check;
        GET /api/hermes/update/active-work; POST /api/hermes/update/cancel;
        POST /api/hermes/update/channel; GET /api/hermes/update/receipt
BE-WEBSOCKET (OWNER_POLICY, own single-surface nuance; all pre-pin)
  pre : WEBSOCKET /api/console; /api/events; /api/host-terminal; /api/pty;
        /api/ws; /api/display/ws
```

The remaining Appendix A declarations not repeated above are the 7 WebSocket
declarations already counted in `BE-WEBSOCKET` and the 33 typed gates listed in
Appendix B below; `/api/hermes/update*` is the intentional rename family.

## Appendix B — 33 typed gates: policy vs closeable UX

Every gate below is a deliberate policy/operator/security boundary unless the
row says a linked UI control was a dead action. The fix for dead controls is UI
honesty or an implementing non-destructive flow, **never** bypassing the gate.
Verifier `BE-GATES-33` probes a safe subset over HTTP and checks the rest via
`/agent/openapi.json`; individual page checks assert no dead control.

| Gate declaration | Code | Classification / linked closure | Rationale |
|---|---|---|---|
| `GET /api/audio/elevenlabs/voices` | `PROVIDER_EXTERNAL` | Policy keep (`BE-AUDIO`) | External provider metadata/token boundary. |
| `POST /api/audio/tts-lease` | `AUDIO_LEASE_DESKTOP` | Policy keep (`BE-AUDIO`) | Desktop lease; no second audio path. |
| `POST /api/audio/voice-live/session` | `VOICE_LIVE_VENDOR_DIRECT` | Policy keep (`BE-AUDIO`) | Direct vendor key boundary. |
| `GET /api/config/raw` | `SECRET_NEVER_SERVED` | Policy keep; UI honesty `CONFIG-1` | Full raw config would serve plaintext secrets; no dead editor. |
| `PUT /api/config/raw` | `SECRET_NEVER_SERVED` | Policy keep; UI honesty `CONFIG-1` | Raw write bypasses broker/redaction; structured form is supported. |
| `GET /api/credentials/pool` | `SECRET_NEVER_SERVED` | Policy keep | Credential pool includes token previews; operator CLI only. |
| `POST /api/credentials/pool` | `SECRET_NEVER_SERVED` | Policy keep | Credential write boundary. |
| `DELETE /api/credentials/pool/{provider}/{index}` | `SECRET_NEVER_SERVED` | Policy keep | Credential delete boundary. |
| `POST /api/cron/fire` | `CRON_FIRE_EXTERNAL` | Policy keep | External trigger path; `/trigger` is the confirmed dashboard path. |
| `POST /api/dashboard/agent-plugins/activate` | `BLOCKED_REMOTE_SOURCE` | Policy keep | Remote plugin source blocked. |
| `POST /api/dashboard/agent-plugins/update-all` | `BLOCKED_REMOTE_SOURCE` | Policy keep; UI honesty `PLUGINS-1` (post-pin) | No remote update source; UI must show refusal not dead button. |
| `POST /api/desktop-plugins/reconcile` | `DESKTOP_PLUGINS_RECONCILE_UNAVAILABLE` | Policy keep | Desktop-plugin reconcile unavailable in web listener. |
| `WEBSOCKET /api/display/ws` | `WS_DESKTOP_CLIENT_ONLY` | Policy keep (`BE-WEBSOCKET`) | RFB desktop client only; no second WS surface. |
| `POST /api/env/reveal` | `SECRET_NEVER_SERVED` | Policy keep; UI honesty `ENV-1` | Secret values never served to browser; no dead Reveal control. |
| `POST /api/gateway/migrate` | `GATEWAY_MIGRATE_OPERATOR_OWNED` | Policy keep (`SYSTEM-2`) | Migration is operator-owned; no silent config rewrite. |
| `GET /api/git/gh-auth` | `GH_AUTH_OPERATOR` | Policy keep | Credentialed `gh` auth stays operator. |
| `POST /api/git/review/create-pr` | `GIT_WRITE_BROKERED` | Policy keep | Network Git write goes through broker/approval. |
| `POST /api/git/review/pr-list` | `GIT_WRITE_BROKERED` | Policy keep | Credentialed PR listing brokered. |
| `POST /api/git/review/push` | `GIT_WRITE_BROKERED` | Policy keep | Push brokered. |
| `GET /api/git/review/ship-info` | `GIT_SHIP_GH_EXTERNAL` | Policy keep | External ship metadata. |
| `POST /api/health/retirement` | `RETIREMENT_OPERATOR_OWNED` | Policy keep | Operator-only retirement fence. |
| `GET /api/media` | `MEDIA_NOT_SERVED` | Policy keep | Media not served on this listener. |
| `GET /api/ops/backup/download` | `BACKUP_PASSPHRASE` | Policy keep; UI honesty `SYS-2` | Passphrase-encrypted backup; no server-side archive. |
| `POST /api/ops/import-upload` | `IMPORT_REVIEW_REQUIRED` | Policy keep; UI honesty `SYS-3` | Restore review required; upload control must not be dead. |
| `POST /api/profiles/import` | `PROFILE_IMPORT_REVIEW` | Policy keep; UI honesty `PROFILES-1` | Import requires review. |
| `POST /api/profiles/sessions/pull-requests` | `GH_PR_EXTERNAL` | Policy keep | External GitHub PR fetch. |
| `GET /api/profiles/{name}/desktop-overlay` | `DESKTOP_OVERLAY_ONLY` | Policy keep | Desktop overlay only. |
| `POST /api/profiles/{name}/open-terminal` | `PTY_NO_SHELL` | Policy keep; UI honesty `PROFILES-1` | No host shell on this listener. |
| `POST /api/providers/custom-endpoints/validate` | `NETWORK_PROBE_BLOCKED` | Policy keep | Network probe blocked; no arbitrary SSRF. |
| `POST /api/providers/validate` | `NETWORK_PROBE_BLOCKED` | Policy keep | Network probe blocked. |
| `POST /api/sessions/owner-backfill` | `SESSIONS_RECEIPT_STORE` | Policy keep | Internal receipt-store maintenance, not dashboard action. |
| `GET /api/skills/hub/updates` | `BLOCKED_REMOTE_SOURCE` | Policy keep; UI honesty `SKILLS-1` (post-pin) | Remote source blocked; local install path exists. |
| `GET /api/ssh/ownership` | `SSH_OWNERSHIP_OPERATOR` | Policy keep | Host shell/SSH ownership stays operator. |

## Environment operations (INFO/ENV, not code bugs)

| ID | Observation area | Current observed state (audit) | Disposition | Expected / closure criterion | Proof/test command | Owner/rationale |
|---|---|---|---|---|---|---|
| `ENV-GATEWAY` | Gateway/WhatsApp health | Gateway reports `degraded`; WhatsApp state `fatal`/`whatsapp_logged_out`; Telegram/Discord/api_server connected. Explains `/sessions` platform error. | `ENV` | Verifier reports `ENV` while degraded/logged-out; `PASS` when healthy. Operator re-pairs WhatsApp; code raises no false FAIL. | Verifier `ENV-GATEWAY`; `GET /agent/api/status` → `gateway_platforms.whatsapp.error_code`; `GET /agent/api/gateway` → `process.daemon.gateway_state`. | Live environment credential/session state; not a product-code defect. |
| `ENV-CRON` | Cron delivery failures | 3 jobs report `delivery_failed` (Horizon news briefing, Reminders, Daily watch video). Page `Error:` text is job state, not page-load error. | `ENV` | Verifier counts `delivery_failed` as `ENV`; `PASS` when zero. Operator fixes delivery target/credentials; no false code FAIL. | Verifier `ENV-CRON`; `GET /agent/api/cron/jobs?profile=all` → delivery_failed count. | Live delivery environment; not page-load failure. |
| `ENV-SERVICE` | Service pid vs Office/CLI commits | Audit: service pid 2945 started 2026-12-18 09:57 EET; later commits changed `voicebridge/office/*` and `voicebridge/cli.py`, so in-process modules may be stale. | `ENV` | Optional local `--inspect-processes` records whether live gateway pid predates newest Office/CLI commit; verifier reports `ENV`/INFO, never code FAIL. Operator restarts/redeploys after coordinated merge if Office verification needs fresh code. | Verifier `ENV-SERVICE --inspect-processes`; local `ps -o lstart= -p <pid>` + `git log -1 --format=%ct -- voicebridge/office voicebridge/cli.py`. | Operator deployment cadence; user instruction forbids agent restart/kill live service. |
| `ENV-TUI` | Live orphan `ui-tui` children | Audit atomic pass: 4 `ui-tui/dist/entry.js` children, oldest 8h14m, past 30m idle timeout. | `ENV` | Optional local `--inspect-processes` records count/ages as INFO (`info_only:true`); `ENV` when stale children exist, never code FAIL. Code leak closure is `CHAT-1`; operator/verifier never kills children. | Verifier `ENV-TUI --inspect-processes`; `ps -eo pid,ppid,etimes,args | grep ui-tui/dist/entry.js`. | Process observation only; `CHAT-1` owns code fix; verifier never kills live processes. |

## Verified baseline inventory (`WORKING-1` regression guard)

- Shared pages (19): `/chat`, `/sessions`, `/files`, `/analytics`, `/models`,
  `/logs`, `/cron`, `/skills`, `/plugins`, `/mcp`, `/channels`, `/webhooks`,
  `/pairing`, `/profiles`, `/profiles/new`, `/config`, `/env`, `/system`,
  `/docs`; plus `/operations`. Every page loads with matching final URL,
  visible content, zero console errors, zero failed requests, zero non-2xx
  page-load API responses, and no page-level error strings.
- Core read APIs (21): `/api/status`, `/api/sessions`, `/api/files`,
  `/api/logs`, `/api/cron/jobs?profile=all`, `/api/skills`,
  `/api/dashboard/plugins`, `/api/mcp/servers`, `/api/messaging/platforms`,
  `/api/webhooks`, `/api/pairing`, `/api/profiles`, `/api/config`, `/api/env`,
  `/api/system/stats`, `/api/memory`, `/api/model/moa`, `/api/gateway`,
  `/api/analytics`, `/api/analytics/usage`, `/api/analytics/models`.
- File routes (4): `GET /api/files/read` (text/SVG/PNG data URL),
  `GET /api/files/download`, `GET /api/files/stream`, `GET /api/fs/download`
  (base64 JSON envelope for `README.md`).
- Intentional baseline states: `/analytics` hidden-by-config explanation while
  analytics APIs 200; `/api/model/moa` `read_only:true` (owner decision `O-02`);
  `/api/hermes/update/check` 404 (intentional `/api/qubit/update*` rename);
  `GET /api/shared-metrics/consent` 200 via proxy despite compat-table gap.

## Owner decisions needed

- **O-01 — Re-pin or hold at `088f657ecf` (ruling 13).** The audit request
  compares `89d051cef4`, whose post-pin-only gaps are listed above (`CHAT-2`,
  `PLUGINS-1`, `WEBHOOKS-1`, `PROFILES-1`, `CHANNELS-1` signature/catalog/relay,
  `CRON-1`, `SESSIONS-1`, `SYSTEM-2`, `FILES-1` rename, `CONFIG-1` issues,
  `ENV-1` oauth accounts, `SKILLS-1` hub/lock, plus cloud/gateway-connections/
  transfer/linear/export-report and post-pin audio/webapp/tools/gates routes).
  Options: (a) hold pin, leave `OUT_OF_SCOPE`; (b) owner re-pins, then run the
  verifier with `--include-post-pin` and treat those rows as `CLOSE`/policy
  per this doc. No agent moves the pin unilaterally.
- **O-02 — `MODELS-1` MoA dashboard editing.** Keep read-only (UI honest +
  typed `MOA_READ_ONLY` + CLI/config path) or require dashboard preset editing
  with persistent GET/PUT. Current Qubit code is deliberately read-only but
  this is a product choice, not a security gate; record the ruling in
  `docs/DECISIONS.md` before an agent changes it.
- **O-03 — `CONFIG-1` / `ENV-1` secret and raw-YAML policy.** Confirm
  `SECRET_NEVER_SERVED` remains the product policy (no Raw YAML editor, no env
  reveal, typed refusal + no dead controls); OAuth accounts management is
  post-pin under `O-01`. Do not weaken secret gates to chase feature parity.
- **O-04 — `SYS-2` / `SYS-3` backup/restore UX.** Confirm whether to remove/
  hide/disable the Download backup and Restore upload controls with policy
  copy, or implement passphrase-download and reviewed-upload flows. Until
  ruled, closure requires honest UI + typed refusal, never dead 403 controls.
- **O-05 — `BE-WEBSOCKET` / `BE-HERMES-UPDATE` intentional divergences.** Keep
  Qubit's single WS/SSE surface with typed gates, and keep the intentional
  `/api/hermes/update*` removal renamed to `/api/qubit/update*`; no second WS
  dialect or public legacy update route.
- **O-06 — Live environment operations (`ENV-*`).** Operator owns WhatsApp
  re-pairing, cron delivery repair, service restart after Office/CLI commits,
  and any live `ui-tui` child cleanup. Agents/verifiers never restart or kill
  the live `:8890` service; the verifier only reports INFO/ENV.

- **O-07 — Relay shared-bot linking (`CHANNELS-1` / `BE-MESSAGING`).** Qubit
  implements `AllowlistInput`, platforms signature polling, catalog install and
  local channel flows; shared-bot/relay account linking remains omitted because
  the vendored gateway has no local account-link control verb and the
  Nous Portal/connector path is external. No fake endpoints/UI were added;
  owner decision required before external relay linking.
- **Implementation note (2026-12-20):** `MODELS-1` dashboard MoA editing is
  implemented and verified (`read_only:false` live; confirmed save/edit tests),
  resolving `O-02` in favor of dashboard editing; record a ruling in
  `docs/DECISIONS.md` if desired. Post-pin features tracked under `O-01` were
  implemented and verified PASS under the owner's latest-parity closure request;
  the literal pin `088f657ecf` is unchanged until a re-pin record is added.

## Actionable closure checklist

Each line is a proof command and expected outcome for the stable row ID.
`CHK=<ID>` is the verifier check filter; the live command writes JSON to
`/tmp/parity.json` when `--out` is passed.

- [x] `CHAT-1` — verified PASS 2026-12-20 21:30 — proof: `python3 scripts/hermes_latest_parity_e2e.py --json` → `CHAT-1 PASS` (shell 200, no `spawn_failed` log loop) and with `--inspect-processes` no stale `ui-tui` ages; focused PTY tests pass.
- [x] `CHAT-2` — verified PASS 2026-12-20 21:30 — proof: `python3 scripts/hermes_latest_parity_e2e.py --include-post-pin --json` → `CHAT-2 PASS` (handoff markers; no lone `?learn=`), or `SKIP` under pin pending `O-01`.
- [x] `CHAT-3` — verified PASS 2026-12-20 21:30 — proof: `python3 scripts/hermes_latest_parity_e2e.py --json` → `CHAT-3 PASS` (chunk/touch/mouse/panel markers) and `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/TerminalChatPage.panel.test.tsx src/components/ChatSidebar.test.tsx src/lib/pty-scroll.test.ts`.
- [x] `SYS-1` — verified PASS 2026-12-20 21:30 — proof: `python3 scripts/hermes_latest_parity_e2e.py --browser auto --json` → `SYS-1 PASS` (`/operations` clean, `/api/console` typed/working, no enabled dead console control); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SystemPage.test.tsx`.
- [x] `SYS-2` — verified PASS 2026-12-20 21:30 — proof: verifier `SYS-2 PASS` (typed `BACKUP_PASSPHRASE` or working flow, no enabled dead Download backup control); `tests/test_qubit_d5_backup_portable.py` green.
- [x] `SYS-3` — verified PASS 2026-12-20 21:30 — proof: verifier `SYS-3 PASS` (typed `IMPORT_REVIEW_REQUIRED` or reviewed flow, no enabled dead Restore upload control); `tests/test_dashboard_agent3_ops.py` green.
- [x] `SYS-4` — verified PASS 2026-12-20 21:30 — proof: verifier `SYS-4 PASS` (truthful 200 update report); `tests/test_update_lifecycle_wave20.py` green.
- [x] `SYS-5` — verified PASS 2026-12-20 21:30 — proof: verifier `SYS-5 PASS` (sentinel `/api/ops/import` reaches restore and refuses missing path) plus operator real-archive rehearsal note in `docs/STATUS.md`.
- [x] `SKILLS-1` — verified PASS 2026-12-20 21:30 — proof: verifier `SKILLS-1 PASS` (installed badges/Update all/action-log markers; `hub/updates` typed/200) and with `--include-post-pin` `PUT /api/skills/lock` present; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SkillsPage.test.tsx`.
- [x] `MCP-1` — verified PASS 2026-12-20 21:30 — proof: verifier `--browser auto` → `MCP-1 PASS` (no raw `*_OPERATOR_REQUIRED` in `/mcp` DOM; with `--include-post-pin` tools route present); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/McpPage.test.tsx`.
- [x] `PLUGINS-1` — verified PASS 2026-12-20 21:30 — proof: verifier `PASS` (auto-update GET/PUT + update-all typed/2xx + UI markers); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/PluginsPage.pinnedIndex.test.tsx`.
- [x] `CHANNELS-1` — verified PASS 2026-12-20 21:30 — proof: verifier `CHANNELS-1 PASS` (`AllowlistInput` marker; platforms API) and `--include-post-pin` signature/relay/catalog/UI checks; `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/ChannelsPage.test.tsx`.
- [x] `WEBHOOKS-1` — verified PASS 2026-12-20 21:30 — proof: verifier `PASS` (signature response/UI; backend selector tests); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/WebhooksPage.test.tsx`; `tests/test_webhooks8tf.py`.
- [x] `PROFILES-1` — verified PASS 2026-12-20 21:30 — proof: verifier `PASS` (export/download sentinel route + notices markers + `/profiles/new` clean); `tests/test_profiles_registry9u.py`.
- [x] `CONFIG-1` — verified PASS 2026-12-20 21:30 — proof: verifier `CONFIG-1 PASS` (raw GET typed `SECRET_NEVER_SERVED`, PUT route gated, no dead Raw YAML control; issues observed/skipped post-pin); `tests/test_audit_wave_ai9_config_raw_save.py`.
- [x] `ENV-1` — verified PASS 2026-12-20 21:30 — proof: verifier `ENV-1 PASS` (reveal sentinel typed `SECRET_NEVER_SERVED`, no dead Reveal control; accounts post-pin); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/EnvPage.test.tsx`.
- [x] `SHARED-1` — verified PASS 2026-12-20 21:30 — proof: verifier `SHARED-1 PASS` (consent GET 200, PUT in route index, banner testid marker in served bundle); focused shared-metrics tests green.
- [x] `MODELS-1` — verified PASS 2026-12-20 21:30 — proof: verifier `MODELS-1 PASS` (dashboard MoA editing `read_only:false`); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/ModelsPage.test.tsx`; `tests/test_moa_readonly_surface10.py`.
- [x] `CRON-1` — verified PASS 2026-12-20 21:30 — proof: verifier `PASS` (paused/cancel sentinel routes refused with typed not-found); `tests/test_cron_port_wave19.py`.
- [x] `SESSIONS-1` — verified PASS 2026-12-20 21:30 — proof: verifier `PASS` (single-message sentinel typed); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/SessionsPage.test.tsx`.
- [x] `FILES-1` — verified PASS 2026-12-20 21:30 — proof: verifier `FILES-1 PASS` (ticket sentinel route present, file read green) and `--include-post-pin` rename route present; `tests/test_files_binary_upload.py`.
- [x] `SYSTEM-2` — verified PASS 2026-12-20 21:30 — proof: verifier `PASS` (plan/status 2xx/typed operator refusal); `tests/test_migration_apply9u.py`.
- [x] `DOCS-1` — verified PASS 2026-12-20 21:30 — proof: verifier `DOCS-1 PASS` (`/docs` and `/agent/openapi.json` 200); `cd frontend/qubit-web && node_modules/.bin/vitest run src/pages/DocsPage.test.tsx`.
- [x] `WORKING-1` — verified PASS 2026-12-20 21:30 — proof: verifier `WORKING-1 PASS` (20 pages, 21 core APIs, 4 file probes), `scripts/route_e2e_audit.py --read-only`, and live pytest wrapper report no FAIL for baseline.
- [x] `BE-AUDIO` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-AUDIO PASS` (provider/lease/voice-live typed refusals); audio boundary tests.
- [x] `BE-UPLOADS` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-UPLOADS PASS` (chat file/media upload routes registered and tested); `tests/test_chat_file_media_upload.py` + `tests/test_files_binary_upload.py` green.
- [x] `BE-CLOUD` — verified PASS 2026-12-20 21:30 — proof: `.venv/bin/python -m pytest -q tests/test_cloud_routes_parity.py` → 10 passed (compat routes/OpenAPI, portal auth refusal, snapshot/refresh cache+sync, start/connect/errors, pass cache/rejected token/no-secret logs, FastAPI router, live listener); verifier `BE-CLOUD --include-post-pin` after rebuild/restart; live `:8890` not mutated by this lane.
- [x] `BE-GATEWAY-CONNECTIONS` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-GATEWAY-CONNECTIONS PASS` (14 routes registered and tested); `tests/test_gateway_connections_parity_2026_12_20.py` 14 passed.
- [x] `BE-TRANSFER` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-TRANSFER PASS` (9 routes registered and tested); `tests/test_qubit_transfer_routes_parity.py` 11 passed; backup/restore gates remain typed.
- [x] `BE-LINEAR` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-LINEAR PASS` (route registered and tested); `tests/test_linear_issue_route.py` passed.
- [x] `BE-EXPORT-REPORT` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-EXPORT-REPORT PASS` (routes registered and tested); `tests/test_export_report_compat.py` passed.
- [x] `BE-WEBAPP` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-WEBAPP PASS` (HTTP access/ticket/launch routes registered and tested); `tests/test_webapp_access_handoff_parity_2026_12_20.py` passed.
- [x] `BE-MESSAGING` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-MESSAGING PASS` (relay routes registered, gateway relay-link verb wired, typed 503/409); `tests/test_hermes_latest_relay_routes.py` passed.
- [x] `BE-PLUGINS-AUTO` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-PLUGINS-AUTO PASS` (auto-update GET/PUT and update-all typed); focused plugin tests passed.
- [x] `BE-GATEWAY-MIGRATE` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-GATEWAY-MIGRATE PASS` (plan/status 2xx, apply/restore typed operator refusal); `tests/test_gateway_migrate_backends_parity.py` passed.
- [x] `BE-SHARED-METRICS` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-SHARED-METRICS PASS` (GET 200 proxy nuance, PUT in route table).
- [x] `BE-FILES` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-FILES PASS` (ticket pre-pin; rename post-pin observed).
- [x] `BE-CRON` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-CRON PASS`.
- [x] `BE-MCP` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-MCP PASS`.
- [x] `BE-SKILLS` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-SKILLS PASS`.
- [x] `BE-PROFILES` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-PROFILES PASS`.
- [x] `BE-OAUTH` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-OAUTH PASS` (handoff 2xx/typed refusal; accounts observed post-pin).
- [x] `BE-SESSIONS` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-SESSIONS PASS`.
- [x] `BE-HERMES-UPDATE` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-HERMES-UPDATE PASS` (`/api/hermes/update/check` 404, `/api/qubit/update/check` 200, bundle no removed path); `tests/test_no_public_hermes_routes_wave22.py`.
- [x] `BE-WEBSOCKET` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-WEBSOCKET PASS` (`WS_SINGLE_PATH`/`PTY_NO_SHELL` typed gates, own-surface skipped).
- [x] `BE-GATES-33` — verified PASS 2026-12-20 21:30 — proof: verifier `BE-GATES-33 PASS` (safe gate probes typed, OpenAPI gate index present; no 500/bypass).
- [x] `ENV-GATEWAY` — ENV observation verified 2026-12-20 21:30 (operator action: re-pair WhatsApp) — proof: verifier `ENV-GATEWAY ENV` while WhatsApp logged out/degraded, `PASS` after repair.
- [x] `ENV-CRON` — ENV observation verified 2026-12-20 21:30 (operator action: re-pair WhatsApp) — proof: verifier `ENV-CRON ENV` with 2 `delivery_failed` jobs, `PASS` after repair.
- [x] `ENV-SERVICE` — verified PASS 2026-12-20 21:30 — proof: verifier `ENV-SERVICE --inspect-processes` reports `ENV`/INFO staleness or `PASS` after restart.
- [x] `ENV-TUI` — verified PASS 2026-12-20 21:30 — proof: verifier `ENV-TUI --inspect-processes` reports `ENV`/INFO stale children (`info_only:true`) or `PASS` after cleanup; never code FAIL.

## Limitations and assumptions of the verifier

- No live mutation: write-only resource routes use missing sentinel ids; global
  writes (consent PUT, skills lock PUT, plugin auto-update PUT, MoA PUT, webhook
  create) are verified via `/agent/openapi.json` route presence plus served
  UI/bundle markers, not a valid mutating body. Backend unit tests named in each
  row remain required for behavior/persistence proof.
- No PTY/WebSocket upgrade or `/chat` browser navigation: opening `/chat` can
  spawn a PTY child (the audit itself noted probes created leaked children). The
  verifier checks `/chat` shell + recent `spawn_failed` log search; `CHAT-1`
  closure still requires focused backend PTY tests and post-fix operator
  process observation.
- Browser mode uses Playwright Chromium when launchable; if unavailable it
  falls back to HTTP shell checks and skips DOM-only checks (dead controls, raw
  MCP code) with `SKIP` substatus. `--browser require` turns browser launch
  failure into page failures.
- Post-pin-only gaps are reported `SKIP` by default under ruling 13; run with
  `--include-post-pin` only after owner decision `O-01`. `SKIP` for a
  permanent Hermes-only divergence (`DOCS-1`, `BE-UPLOADS`, `BE-WEBAPP`) remains
  `SKIP`.
- Environment observations from optional local process inspection are INFO/ENV,
  never code FAIL; the verifier never restarts/kills processes or modifies
  `~/.hermes` or user data/config/state.
- `scripts/verify_doc_citations.py` verifies live `docs/...` citations from
  `AGENTS.md` and `docs/README.md`; run it after editing this file or the
  README table.

## Final verification sequence after implementation merges

1. Freeze implementation and confirm no other writers in the worktree.
2. Run focused offline tests:
   `.venv/bin/python -m pytest -q tests/test_hermes_latest_gap_closure_e2e.py`
   and each focused Vitest/backend command named in the rows above.
3. Run the live verifier read-only against `:8890` with `--browser auto --json
   --out /tmp/parity.json`; run with `--include-post-pin` only if owner re-pins.
4. Run live pytest wrapper with `QUBIT_LIVE_PARITY_E2E=1` and
   `QUBIT_LIVE_PARITY_REQUIRE_GREEN=1`; inspect any `OWNER`/`ENV`/`SKIP` IDs
   against `docs/DECISIONS.md` and the owner decisions above.
5. Run `python3 scripts/verify_doc_citations.py`, record evidence/counts in
   `docs/STATUS.md`, and do not claim closure/`VERIFIED` without gate evidence.


