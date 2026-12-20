# Qubit :8890 vs latest Hermes — parity audit (2026-12-20)

Status: **OPEN — audit only; no fixes applied.**

Latest atomic reverification: **2026-12-20 15:25 EET** against upstream
`89d051cef4283d8006fb52186e751282c05f9d42`. See
[Atomic reverification pass](#atomic-reverification-pass-2026-12-20-1525-eet).

Earlier reverification: **2026-12-20 14:47–14:55 EET**; see
[Reverification pass](#reverification-pass-2026-12-20-14471455-eet).

## Scope and method

- **Live target:** `http://127.0.0.1:8890` (`voicebridge run`, pid 2945, service started 2026-12-18 09:57:10 EET).
- **Upstream source (initial pass):** `fba50117bf94b0a9cb5c77c3fa485d998829fb64`
  (2026-12-19 22:14:05 -0800).
- **Upstream source (reverify):** `89d051cef4283d8006fb52186e751282c05f9d42`
  (2026-12-20 18:09:43 +0530). Between these pins, no `hermes_cli/web_routers` file
  changed; under `web/src` only `web/src/components/SharedMetricsConsentBanner.tsx`
  (copy edit) and `web/src/i18n/en.ts` changed, so shared-page/route parity counts are
  unchanged.
- **Browser checks:** all 19 shared dashboard routes (including `/profiles/new`) opened in
  Playwright across two passes, collecting console errors, failed requests, response
  statuses, and `/agent/api/*` JSON failures.
- **API checks:** direct token-authenticated probes against the live compat listener.
- **Static comparison:** latest `web/src` pages/components/libs vs
  `frontend/qubit-web/src`; latest `hermes_cli/web_routers` vs
  `voicebridge/qubit_compat_routes.py`.
- **Read-only:** no product code, config, or data was modified.

All shared pages loaded their initial view without 4xx page-load failures. The breaks
below are interaction, state, UX-parity, or backend-parity failures.

## Live bugs and breaks

### 1. `/chat` leaks PTY sessions and can refuse new connections

- Initial pass (08:33 EET): 5 orphaned `ui-tui/dist/entry.js` children under pid 2945;
  after navigating away and returning/reloading `/chat`, the page repeated:
  `Qubit chat could not start: this chat is already open in another connection; close that tab or press New chat`
  and the live event feed showed a continuous `webui.pty.spawn_failed` loop.
- Reverification pass (14:47–14:55 EET): `/chat` loaded and reattached successfully across
  navigate + reload, but **4–5** `ui-tui` children remained live, oldest **7h42m**, far
  beyond `IDLE_TIMEOUT_S = 30 * 60` (`voicebridge/pty_ws.py:65`). The reaper only sweeps
  `_detached` / `_detached_keyless` (`voicebridge/pty_ws.py:1291-1318`), and `_pump`'s
  idle-timeout only runs while a client is connected (`voicebridge/pty_ws.py:1220`), so
  sessions outside those sets or failing teardown persist for hours.
- Code path for refusal: `voicebridge/pty_ws.py:1091-1098`; detach/reattach logic at
  `voicebridge/pty_ws.py:1373`.
- Note: some leaked children were created by this audit's `/chat` probes; the oldest
  predates the audit.

### 2. System page has dead actions

- **Open console:** `frontend/qubit-web/src/pages/SystemPage.tsx:1544` opens
  `QubitConsoleModal`, which probes `/api/console` (`QubitConsoleModal.tsx:406`).
  Live returns `403 PTY_NO_SHELL`. The modal recommends `/operations`; reverify confirmed
  `/operations` is a real route and renders the Qubit Operations page cleanly — the dead
  part is the console connection itself, not the fallback link. (Initial pass incorrectly
  said `/operations` did not exist.)
- **Download backup:** button at `frontend/qubit-web/src/pages/SystemPage.tsx:1590` calls
  `GET /agent/api/ops/backup/download`. Live always returns:
  `403 BACKUP_PASSPHRASE — Backup bundles are passphrase-encrypted on creation and never stored server-side; there is no archive to download.`
  (gate at `voicebridge/qubit_compat_routes.py:1153-1157`). The card still renders
  Create/Download backup controls.
- **Restore upload:** `SystemPage.tsx:646` calls `POST /api/ops/import-upload`; live
  returns `403 IMPORT_REVIEW_REQUIRED` (gate at `qubit_compat_routes.py:677`). The
  “Restore upload” control still renders.
- **Restore from path:** `SystemPage.tsx:647` → `POST /api/ops/import`. Compat maps
  `archive`→`bundle` and `force`→`apply` (`qubit_compat_operations.py:224-227`); a
  UI-shaped probe reached `backup_restore` and failed on the nonexistent test path, not
  on arg names, so this path is wired (not exercised with a real archive).
- **Update check is degraded:** live `/agent/api/qubit/update/check` reports
  `state: DEGRADED`, `remote_branch_found: false`, `detail: origin/production has no head`,
  message `the update source has no branch origin/production`. The System page displays it.

### 3. Skills “Learn a skill” handoff is broken on live `/chat`

- `frontend/qubit-web/src/pages/SkillsPage.tsx:259` navigates to `/chat?learn=<text>`.
- Live `/chat` maps to `TerminalChatPage` (`frontend/qubit-web/src/App.tsx:865`), which
  reads only `?resume=` / `?profile=` and has no `?learn` handling.
  `frontend/qubit-web/src/pages/ChatPage.tsx` (used for `/qubit-chat`) also has no
  `learn` reader; neither do `ChatSidebar` or `lib/chat*`.
- Correction from reverify: a legacy vendored web tree still reads it at
  `qubit_runtime/web/src/pages/ChatPage.tsx:1346-1355` (`searchParams.get("learn")`),
  so the initial “nothing anywhere reads `?learn`” was too broad — but that tree is not
  the live dashboard route.
- Latest Hermes uses `web/src/lib/learn-handoff.ts` + `web/src/lib/use-learn-handoff.ts`
  (router state + PTY handoff); Qubit’s live dashboard lacks that.

### 4. MCP UI exposes internal refusal code

- Non-invocable servers render `MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED` directly as
  card text/badge (`frontend/qubit-web/src/pages/McpPage.tsx:1056-1064`).
- Live `/mcp` shows it for airtable, atlassian, cgraph, etc. Latest Hermes shows
  auth/test/tool state instead.

### 5. Webhook signature scheme missing

- Latest Hermes adds `signature: generic|github|gitlab|linear` in create/list
  (`web/src/lib/api-webhooks.ts`, `web/src/pages/WebhooksPage.tsx:85`).
- Qubit create handler only accepts `secret_ref` (`voicebridge/qubit_compat.py:4701-4727`);
  live `/agent/api/webhooks` list has no `signature` field, and Qubit UI has no signature
  selector.

### 6. Shared-metrics consent surface is incomplete

- `frontend/qubit-web/src/components/SharedMetricsConsentBanner.tsx` exists but is not
  mounted anywhere.
- Live `GET /agent/api/shared-metrics/consent` → 200, but `PUT` → `404 no compat route`.
- Latest Hermes mounts it through `web/src/components/ShellNotices.tsx` in `App.tsx`.

### 7. Runtime freshness note

- `frontend/qubit-dist/build-info.json` says `source_head: 6e01aeb5c`, `source_dirty: true`
  (built 2026-12-20 06:36 UTC).
- Reverified: checkout HEAD had moved to `6a5f4a536`, but
  `git diff --name-only 6e01aeb5c..HEAD -- voicebridge frontend/qubit-web frontend/qubit-dist`
  is empty; dashboard code/build are current with the checkout.
- Service pid 2945 is still the Dec 18 09:57 process. Commits after that start changed
  `voicebridge/office/*` and `voicebridge/cli.py`, so Office/CLI code loaded in-process may
  be stale relative to the checkout.

## Shared-page verification

| Page | Verdict | Break / gap vs latest Hermes |
|---|---|---|
| `/chat` | **Leak / earlier lock refusal** | 4–5 `ui-tui` children persist up to 7h42m (past 30m idle timeout); initial pass saw `spawn_failed` lock loop, reverify reattached OK; missing latest `learn-handoff`, `chunk-load-recovery`, terminal touch-scroll, SGR mouse report, panel-collapse behavior |
| `/sessions` | OK | Backend lacks `GET /api/sessions/{id}/messages/{message_id}`; live shows WhatsApp logged-out error + gateway degraded |
| `/files` | OK | Text/SVG/PNG reads via `GET /api/files/read` and base64 JSON downloads via `GET /api/files/download`, `/api/files/stream`, `/api/fs/download` verified 200; missing latest `POST /api/files/ticket` + `POST /api/fs/rename` (both 404) |
| `/analytics` | OK | Hidden-by-config explanation displays instead of figures; backend analytics routes work |
| `/models` | OK | MoA is read-only (`/agent/api/model/moa` returns `read_only: true`); latest Hermes lets you edit presets from the dashboard |
| `/logs` | OK | No functional break found |
| `/cron` | OK | Latest Hermes backend adds paused-draft routes + `/cancel`; all missing in Qubit |
| `/skills` | **Feature broken** | Learn handoff does not reach chat; no latest update-all/action-log UX; `/api/skills/hub/updates` 403 `BLOCKED_REMOTE_SOURCE`, `/api/skills/lock` 404 |
| `/plugins` | Gap | Missing latest “Update all” + auto-update switch; `GET/PUT /api/dashboard/plugins/auto-update` 404; `POST /agent/api/dashboard/agent-plugins/update-all` 403 `BLOCKED_REMOTE_SOURCE` |
| `/mcp` | UX defect | Raw `MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED` exposed; `PUT /api/mcp/servers/{name}/tools` 404 |
| `/channels` | Major gap | Older layout (live shows Telegram third-party QR warning, “3 of 32 channels configured”); latest Hermes adds Available Platforms catalog, Relay Link panel, signature polling. Qubit lacks all: `/api/messaging/platforms/signature`, `/api/messaging/catalog`, `/api/messaging/relay*` → 404 |
| `/webhooks` | Gap | Has rotate/test/deliveries/retry, but no signature scheme field and backend ignores it |
| `/pairing` | OK | Page is effectively identical; backend works |
| `/profiles` | Minor gap | Missing latest `UnfinishedDeletesNotice` / `ProfileCreationReceipt`; `/api/profiles/{name}/export/download` 404; import/open-terminal/desktop-overlay typed gates remain |
| `/profiles/new` | OK | Profile builder loads step 1 cleanly (no console/API errors); latest `ProfileCreationReceipt` / notices UX absent |
| `/config` | Divergence | Qubit structured form only; latest Hermes has Raw YAML editor (`getConfigRaw`/`saveConfigRaw`). Live `/api/config/raw`: GET 403 `SECRET_NEVER_SERVED`, PUT 403 `WRITE_BROKERED`; `/api/config/issues` 404 |
| `/env` | Divergence | Qubit intentionally removes reveal (`EnvPage.tsx:134`); latest Hermes has reveal button and `/api/providers/oauth/{id}/accounts*` (missing in Qubit); live reveal 403 `SECRET_NEVER_SERVED` |
| `/system` | **Broken actions** | Open console → 403 (modal `/operations` fallback works); Download backup → 403 `BACKUP_PASSPHRASE`; Restore upload → 403 `IMPORT_REVIEW_REQUIRED`; Restore path wired; update check DEGRADED; latest `BackendMigrationCard`/`MultiplexMigrateOffer` backend `/api/gateway/migrate/backends/*` all 404; latest ShellNotices/shared-metrics PUT 404 |
| `/docs` | OK | Qubit renders its own OpenAPI surface instead of latest Hermes docs iframe; works |

## Backend parity summary

Against latest Hermes `hermes_cli/web_routers` declarations (374 routes; reverified unchanged
at `89d051cef4`):

- **253** matched as implemented in `voicebridge/qubit_compat_routes.py` (582 Qubit routes),
  using first-match dispatch order.
- **33** matched as typed gates (`PTY_NO_SHELL`, `WS_SINGLE_PATH`, `SECRET_NEVER_SERVED`,
  `BLOCKED_REMOTE_SOURCE`, `GATEWAY_MIGRATE_OPERATOR_OWNED`, `IMPORT_REVIEW_REQUIRED`, etc.).
- **88** missing (81 HTTP + 7 WebSocket declarations).
- Nuance: `GET /api/shared-metrics/consent` is served live via the fork/proxy path despite
  not being in the compat table; `PUT` is 404. Websocket routes overlap Qubit's own
  single-path WS surface and typed gates. Reverification corrected the prior 254/32 split
  because `POST /api/ops/import-upload` is gated ahead of the generic `/api/ops/{name}`
  pattern (confirmed live 403 `IMPORT_REVIEW_REQUIRED`).

Notable missing groups:

- Messaging relay/catalog/signature: `/api/messaging/relay*`,
  `/api/messaging/catalog*`, `/api/messaging/platforms/signature`.
- Plugin auto-update/update-all routes.
- Gateway backend migration: `/api/gateway/migrate/backends/*`.
- Shared metrics consent write: `PUT /api/shared-metrics/consent`.
- Webapp/cloud/gateway-connections/transfer/linear/export-report routes (latest Hermes
  features).
- File/misc backend additions: `/api/files/ticket`, `/api/fs/rename`,
  `/api/fs/export-report/*`, `/api/cron/jobs/paused/*`, `/api/cron/jobs/{id}/cancel`,
  `/api/mcp/servers/{name}/tools`, `/api/skills/lock`,
  `/api/profiles/{name}/export/download`, `/api/providers/oauth/{id}/accounts*`,
  `/api/sessions/{id}/messages/{message_id}`.
- `/api/hermes/update*` is intentionally removed in Qubit (renamed to `/api/qubit/update*`
  per `qubit_compat_routes.py:1129`), so latest Hermes clients calling the Hermes path get 404.

## Observed environment state (not code bugs)

- Gateway reports `degraded`: WhatsApp is `fatal` / `whatsapp_logged_out`;
  Telegram/Discord/api_server are connected. This explains the `/sessions` platform error.
- Reverified at 14:55 EET: gateway still `degraded` for the same logged-out WhatsApp state.
- Cron state: live `/cron` loads; 3 jobs report `delivery_failed` (Horizon news briefing (3h),
  Reminders (2-hourly), Daily watch video (12-video rotation)). The `Error:` text on the page
  is job state, not a page-load error.

## Reverification pass (2026-12-20 14:47–14:55 EET)

Method: re-ran browser probes over all 19 shared routes (including `/profiles/new`) plus
`/operations`; re-probed every previously reported missing/gated live endpoint; re-ran the
Hermes route comparison at the new upstream HEAD; re-read the source paths behind earlier
claims. No product code, config, or data changed.

### Upstream refresh

- Latest upstream HEAD is now `89d051cef4283d8006fb52186e751282c05f9d42`
  (2026-12-20 18:09:43 +0530, `perf(skills): skip unchanged index downloads (#171018)`).
- Delta from the initial audit pin `fba50117...` touches 103 files overall, but under
  `hermes_cli/web_routers` and `web/src` only two files change:
  `web/src/components/SharedMetricsConsentBanner.tsx` (copy update) and `web/src/i18n/en.ts`.
  No shared route/page code changed; counts and findings below hold.
- Checkout HEAD at reverify was `6a5f4a536`; `frontend/qubit-dist/build-info.json` is
  unchanged (`source_head: 6e01aeb5c`, dirty, built 06:36 UTC); no dashboard files changed
  between `6e01aeb5c` and HEAD. Service pid 2945 is still the Dec 18 process.

### Confirmed still true at reverify time

- All 19 shared routes load without console errors, failed requests, or non-2xx page-load
  API responses. `/profiles/new` loads the 5-step profile builder; `/operations` renders
  the Qubit Operations page cleanly.
- Live statuses unchanged: `GET /ops/backup/download` 403 `BACKUP_PASSPHRASE`,
  `POST /ops/import-upload` 403 `IMPORT_REVIEW_REQUIRED`, `GET /console` 403 `PTY_NO_SHELL`,
  `PUT /shared-metrics/consent` 404, `GET /config/raw` 403, `GET /env/reveal` 403,
  messaging signature/catalog/relay 404, plugin auto-update 404, gateway migrate backends
  404, `GET /skills/hub/updates` 403, `PUT /skills/lock` 404, cron paused 404,
  profile export 404, oauth accounts 404, fs export-report preflight 404, git github-pr 404.
- `GET /shared-metrics/consent` 200; `GET /api/qubit/update/check` still `DEGRADED`
  (`origin/production` absent).
- Files download verified for text, SVG, and a PNG via `GET /files/read` → data URL; no
  binary-download break found.
- Restore-from-path is wired: `api.runImport` sends `archive/force/passphrase`, compat maps
  `archive`→`bundle` and `force`→`apply` (`qubit_compat_operations.py:224-227`), and a
  UI-shaped probe reached `backup_restore` and failed on the missing path (not arg names).
- Live System page still contains the `Open console`, `Download backup`, `Restore upload`,
  and `Restore path` controls.

### Corrections and additions to the initial pass

- **`/operations` exists.** Initial pass claimed the console modal pointed at a nonexistent
  route. Reverified: `/operations` loads the Qubit Operations page with no errors. The dead
  part is the console connection itself (`/api/console` → 403 `PTY_NO_SHELL`).
- **`/chat` leak is real; refusal is not currently persistent.** At reverify 4–5 `ui-tui`
  children were live, oldest **7h42m** (past `IDLE_TIMEOUT_S = 30m`); `/chat` loaded and
  reattached across navigate + reload this pass. The initial pass's repeated
  `webui.pty.spawn_failed` loop remains a valid observed failure mode when orphan sessions
  hold the lease; the durable finding is the unreaped children.
- **Learn handoff correction.** `qubit_runtime/web/src/pages/ChatPage.tsx:1346-1355` does
  read `?learn` (legacy vendored web tree), so “nothing in Qubit reads it” was too broad.
  The live `/chat` route (`frontend/qubit-web/src/App.tsx:865` → `TerminalChatPage`) and
  `frontend/qubit-web/src/pages/ChatPage.tsx` (`/qubit-chat`) do not read it; the live
  dashboard flow is broken. Latest Hermes uses router state + `use-learn-handoff`/PTY.
- **New dead System action:** “Restore upload” (`SystemPage.tsx:646` →
  `POST /api/ops/import-upload`) is refused by `IMPORT_REVIEW_REQUIRED`; “Restore path”
  remains wired via `/api/ops/import`.
- **Route counts corrected:** first-match dispatch order (`/api/ops/import-upload` is gated
  before the generic `/api/ops/{name}`) gives **253 implemented / 33 gated / 88 missing**
  (initial doc said 254 / 32). Appendix B now lists 33 gates including
  `POST /api/ops/import-upload`.
- **Additional upstream-only web files reviewed:** `AllowlistInput` (used by latest
  ChannelsPage), `CockpitSidebarSlot`, `DashboardDeprecatedBanner`, `DashboardMovingModal`,
  `LaunchLinkRequired`, `auth-widget-visibility`, `chat-channel-id`, `chat-panel-collapsed`,
  `launch-session`, `pty-mouse-report`, `terminal-appearance`, `terminal-touch-scroll`,
  `xterm-webgl-gating`, `chunk-load-recovery`, `session-mutations`, `plugin-update`,
  `skill-hub-installed`, `usePlatformsSignaturePoll`, `learn-handoff`/`use-learn-handoff`,
  and the newer `api-*` split files. Qubit has inline equivalents for some
  (`SessionsPage_sources` source chips, live “copy last response”, `QubitConsoleModal`);
  Hermes-only product notices (`DashboardMoving/Deprecated`, `LaunchLinkRequired`,
  `CockpitSidebarSlot`) are deliberate divergences; the rest map to the page gaps above.

### Reverification checklist (completed)

- [x] Fetch latest upstream HEAD and diff against initial pin.
- [x] Probe all 19 shared pages plus `/profiles/new` and `/operations`.
- [x] Re-probe every previously reported missing/gated endpoint.
- [x] Re-check `/chat` leak/navigation behavior and live child count.
- [x] Re-check Files binary download path.
- [x] Re-check System restore-path argument mapping.
- [x] Correct prior inaccurate claims and recount routes using first-match order.

## Atomic reverification pass (2026-12-20 15:25 EET)

Baseline: live pid 2945 (service start 2026-12-18 09:57:10 EET) healthy `READY`;
upstream remote HEAD still `89d051cef4283d8006fb52186e751282c05f9d42`; checkout HEAD
`a80d72337`; `frontend/qubit-dist/build-info.json` unchanged
(`source_head: 6e01aeb5c`, dirty, built 06:36 UTC); dashboard files unchanged from
`6e01aeb5c` to HEAD. Four `ui-tui/dist/entry.js` children were live at 15:28 EET
(oldest 8h14m, youngest 34m), all past the 30m `IDLE_TIMEOUT_S` except the newest.

### Working / verified PASS

| Item | Atomic evidence |
|---|---|
| 19 shared routes + `/operations` | Fresh Playwright sweep of all pages: final URL matched, body rendered, zero console errors, zero failed page API requests, zero non-2xx page-load API responses, no page-level error strings. `/chat` rendered 9543 chars of terminal content with no error hits; `/profiles/new` rendered 5-step builder; `/operations` rendered H1 `OPERATIONS` (20 KB). |
| Core page-load reads | All 200: `/api/status`, `/api/sessions`, `/api/files`, `/api/logs`, `/api/cron/jobs?profile=all`, `/api/skills`, `/api/dashboard/plugins`, `/api/mcp/servers`, `/api/messaging/platforms`, `/api/webhooks`, `/api/pairing`, `/api/profiles`, `/api/config`, `/api/env`, `/api/system/stats`, `/api/memory`, `/api/model/moa`, `/api/gateway`, `/api/analytics`, `/api/analytics/usage`, `/api/analytics/models`. |
| File read/download routes | `GET /api/files/read` 200 data URL for text/SVG/PNG; `GET /api/files/download`, `GET /api/files/stream`, `GET /api/fs/download` all 200 with base64 JSON envelope for README.md. |
| System fallback route | `/operations` exists and renders cleanly; the console modal's `/operations` recommendation is valid. |
| System restore-path wiring | UI-shaped `POST /api/ops/import` reached `backup_restore` and returned `400 PortableError` for a nonexistent path (arg mapping `archive`→`bundle`, `force`→`apply` works; not applied). |
| System backup-create guard | `POST /api/ops/backup` with empty passphrase returns expected `400 BAD_ARGS`; UI blocks empty passphrase before sending (not tested with a real passphrase). |
| Intentional hidden/read-only surfaces | `/analytics` hidden explanation renders while analytics APIs 200; `/api/model/moa` returns `read_only: true`; pairing page 200; `/api/hermes/update/check` 404 (intentional `/api/qubit/update*` rename). |
| Shared metrics read | `GET /api/shared-metrics/consent` 200. |

### Broken / dead actions and live failures

| Item | Atomic evidence |
|---|---|
| `/chat` PTY leak / earlier lock refusal | 4 live `ui-tui` children; oldest 8h14m, >30m `IDLE_TIMEOUT_S`; `/chat` loaded and reattached this pass without error, while initial pass observed repeated `webui.pty.spawn_failed` lock refusal. Reaper only sweeps `_detached`/`_detached_keyless` (`pty_ws.py:1291-1318`). |
| System “Open console” | Live `GET /api/console` 403 `PTY_NO_SHELL`; System page still renders the control. Fallback `/operations` works. |
| System “Download backup” | Live `GET /api/ops/backup/download?archive=x` 403 `BACKUP_PASSPHRASE`; System page still renders the control. |
| System “Restore upload” | Live `POST /api/ops/import-upload` 403 `IMPORT_REVIEW_REQUIRED`; System page still renders the control. |
| Skills “Learn a skill” | `SkillsPage.tsx:259` navigates `/chat?learn=...`; live `/chat` is `TerminalChatPage` (`App.tsx:865`) and does not read `?learn`; frontend `/qubit-chat` `ChatPage.tsx` also has no reader. Legacy `qubit_runtime/web/src/pages/ChatPage.tsx:1350` is not the live route. |
| MCP raw refusal code | Live `/mcp` renders `MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED` in card text; render at `McpPage.tsx:934-935,1059`. |
| Shared metrics write/banner | `PUT /api/shared-metrics/consent` 404; `SharedMetricsConsentBanner` exists but has no mount outside its own file in `frontend/qubit-web/src`. |
| Update check state | `GET /api/qubit/update/check` 200 but `state: DEGRADED`, `remote_branch_found: false`, message `origin/production` missing; System page shows it. |

### Parity gaps still open (current page loads OK; latest feature absent)

| Page/area | Atomic live/static status |
|---|---|
| `/sessions` | `GET /api/sessions/x/messages/1` 404; live shows WhatsApp logged-out error + gateway degraded. |
| `/files` | `POST /api/files/ticket` 404, `POST /api/fs/rename` 404; download/stream/read routes verified working. |
| `/models` | MoA read-only (`read_only: true`); latest Hermes edits presets. |
| `/cron` | `GET /api/cron/jobs/paused/x` 404, `POST /api/cron/jobs/x/cancel` 404; 3 jobs `delivery_failed`. |
| `/skills` | `GET /api/skills/hub/updates` 403 `BLOCKED_REMOTE_SOURCE`, `PUT /api/skills/lock` 404; Learn handoff broken; no latest update-all UX. |
| `/plugins` | `GET/PUT /api/dashboard/plugins/auto-update` 404; `POST /api/dashboard/agent-plugins/update-all` 403 `BLOCKED_REMOTE_SOURCE`. |
| `/mcp` | `PUT /api/mcp/servers/airtable/tools` 404; raw invocation code exposed. |
| `/channels` | `GET /api/messaging/platforms/signature`, `/messaging/catalog`, `/messaging/relay` 404; `POST /messaging/catalog/x/install`, `/messaging/relay/x/link` 404; live older layout (`3 of 32 channels configured`); latest `AllowlistInput` also absent. |
| `/webhooks` | Live list has no `signature` field; backend create reads `secret_ref` only; latest signature selector absent. |
| `/profiles` + `/profiles/new` | `POST /api/profiles/default/export/download` 404; `POST /api/profiles/import` 403 `PROFILE_IMPORT_REVIEW`, `POST /open-terminal` 403 `PTY_NO_SHELL`, `GET /desktop-overlay` 403 `DESKTOP_OVERLAY_ONLY`; unfinished-delete notice / creation receipt absent. |
| `/config` | `GET /api/config/raw` 403 `SECRET_NEVER_SERVED`, `PUT /api/config/raw` 403 `WRITE_BROKERED`, `GET /api/config/issues` 404; Raw YAML editor absent. |
| `/env` | `POST /api/env/reveal` 403 `SECRET_NEVER_SERVED`; `GET /api/providers/oauth/qubit/accounts` 404; reveal/accounts UI absent. |
| `/system` | `GET /api/gateway/migrate/backends/plan|status` 404; latest backend-migration card / ShellNotices absent; shared-metrics PUT 404; dead console/backup/restore-upload actions above. |
| `/docs` | Works as Qubit OpenAPI page (intentional divergence from latest Hermes docs iframe). |

### Atomic corrections to earlier doc

- **Files table corrected:** `/api/files/download`, `/api/files/stream`, and `/api/fs/download`
  are implemented (`voicebridge/qubit_compat_routes.py:1223-1226`) and live 200 returning
  base64 JSON; only `POST /api/files/ticket` and `POST /api/fs/rename` are 404. Earlier doc
  wrongly listed download/stream as 404.
- **Config raw codes clarified:** `GET /api/config/raw` is 403 `SECRET_NEVER_SERVED`;
  `PUT /api/config/raw` is 403 `WRITE_BROKERED` (not the same code).
- **Profiles export/download method:** the missing route is `POST
  /api/profiles/{name}/export/download`, confirmed 404 with a POST probe.
- **Route counts reconfirmed at latest HEAD:** route files unchanged between the previous
  reverify and `89d051cef4`; first-match counts remain **253 implemented / 33 gated /
  88 missing** out of 374 upstream declarations. `GET /api/shared-metrics/consent` remains
  the one missing declaration that still answers 200 via the proxy path.
- **Baseline refresh:** checkout HEAD is now `a80d72337`; dashboard diff from build source
  `6e01aeb5c` remains empty, so the live dashboard code/build assumptions still hold.

### Atomic reverification checklist (completed)

- [x] Recheck live service pid/start/health and build-info.
- [x] Recheck upstream remote HEAD and web/router delta from prior pin.
- [x] Sweep all 19 shared pages plus `/operations` for console/API/page errors.
- [x] Probe all core page-load APIs.
- [x] Probe file read, download, and stream routes on text/binary files.
- [x] Probe every System action endpoint (console, backup, restore upload/path, update).
- [x] Re-probe every reported parity-gap endpoint with exact HTTP method.
- [x] Recheck chat TUI child count/age and current navigate/reload behavior.
- [x] Recheck Learn handoff, MCP raw code, shared-metrics mount, and webhook signature source.
- [x] Correct Files/config/profiles-method inaccuracies and re-confirm route counts.
- [x] Verify no product code/config changed during this audit.

## Checklist

### Live runtime / interaction bugs

- [ ] Fix `/chat` PTY session ownership so reload/navigation reattaches or releases the
      terminal without `already open in another connection` loops.
- [ ] Reap or bound leaked `ui-tui` children and verify the long-lived orphan processes
      (observed >8h, far past the 30m idle timeout) clear.
- [ ] Make System “Open console” either connect on this listener or point at the working
      `/operations` page directly (modal `/operations` recommendation itself is valid).
- [ ] Reconcile System “Download backup” with the `BACKUP_PASSPHRASE` refusal policy
      (remove/hide the action or implement the promised flow).
- [ ] Reconcile System “Restore upload” with `IMPORT_REVIEW_REQUIRED` (currently a dead
      control); verify “Restore path” end-to-end with a real archive.
- [ ] Resolve update-check `DEGRADED` state (`origin/production` missing) or explain it
      accurately in the UI.
- [ ] Restart/redeploy `qubit-voicebridge` after Office/CLI commits if stale in-process
      modules matter for Office verification.

### Shared-page parity

- [ ] `/skills`: repair “Learn a skill” handoff (live `/chat` = `TerminalChatPage` has no
      `?learn` reader; only legacy `qubit_runtime/web/.../ChatPage.tsx` reads it); port
      latest `learn-handoff`/`use-learn-handoff` behavior.
- [ ] `/skills`: add latest hub update/installed-state UX and decide policy for
      `GET /api/skills/hub/updates` + `PUT /api/skills/lock`.
- [ ] `/plugins`: add “Update all” and auto-update switch, or surface clear typed-refusal
      UI; backend lacks `/api/dashboard/plugins/auto-update`.
- [ ] `/mcp`: replace raw `invocation_code` badge with user-facing status and add
      `/api/mcp/servers/{name}/tools` parity if tool editing is required.
- [ ] `/channels`: port latest `ChannelsCatalog`, `ChannelsRelayLink`,
      `usePlatformsSignaturePoll`; backend needs signature/catalog/relay routes.
- [ ] `/webhooks`: add signature scheme selector + persistence
      (`generic`/`github`/`gitlab`/`linear`).
- [ ] `/profiles`: add latest unfinished-delete notice / creation receipt, and decide
      export/download parity.
- [ ] `/profiles/new`: keep the step flow covered; add latest receipt/notice parity if desired.
- [ ] `/sessions` `/files` `/cron`: decide backend-only parity for missing single-message,
      `files/ticket`, `fs/rename`, and cron paused/cancel routes (currently 404; no live
      page-load break).
- [ ] `/models`: decide whether dashboard MoA editing is required (Qubit currently
      read-only); latest Hermes edits presets.
- [ ] `/system`: port latest `BackendMigrationCard`/`MultiplexMigrateOffer` and
      `/api/gateway/migrate/backends/*`, or document deliberate product divergence.
- [ ] `/system` + shell: mount shared-metrics consent surface and implement
      `PUT /api/shared-metrics/consent`, or remove the dead component/endpoints.
- [ ] `/chat`: port latest `chunk-load-recovery`, terminal touch-scroll, SGR mouse
      reporting, panel-collapse and other terminal UX gaps as applicable.
- [ ] `/config` `/env`: document deliberate Qubit policy divergences (`SECRET_NEVER_SERVED`,
      no Raw YAML editor, no reveal, no OAuth account management) or add safe parity.

### Backend route parity

- [ ] Review the 88 missing upstream route declarations in the appendix; classify each as
      port, intentional Qubit policy divergence, or Hermes-only (cloud/webapp/desktop).
- [ ] Review the 33 typed gates; ensure each page that links to a gated action renders the
      refusal honestly instead of a dead button.
- [ ] Preserve the intentional `/api/hermes/update*` removal (renamed
      `/api/qubit/update*`), and ensure no Qubit page calls the removed path.

### Verification follow-up

- [ ] Re-run browser/API parity probes after fixes; require `/chat` reload + multi-tab
      navigation to pass without `spawn_failed` events or leaked `ui-tui` children.
- [ ] Re-check every Systems action button against live API status (no 403 dead actions).
- [ ] Re-run route coverage comparison against the pinned Hermes commit and record new
      implemented/gated/missing counts.

## Appendix A — missing upstream route declarations (88)

```text
WEBSOCKET /api/audio/speak-stream (audio.py)
POST      /api/audio/stt-lease (audio.py)
WEBSOCKET /api/audio/transcribe-stream (audio.py)
GET       /api/audio/voice-live/gemini/models (audio.py)
POST      /api/audio/voice-live/release (audio.py)
POST      /api/chat/file-upload (uploads.py)
POST      /api/chat/media-upload (files.py)
GET       /api/cloud/agents (cloud.py)
POST      /api/cloud/agents/{agent_id}/connect (cloud.py)
POST      /api/cloud/agents/{agent_id}/start (cloud.py)
POST      /api/cloud/agents/{agent_id}/token (cloud.py)
GET       /api/cloud/machines (cloud.py)
POST      /api/cloud/machines/refresh (cloud.py)
GET       /api/config/issues (config_env.py)
WEBSOCKET /api/console (chat_ws.py)
GET       /api/cron/jobs/paused/{draft_id} (cron.py)
POST      /api/cron/jobs/paused/{draft_id} (cron.py)
POST      /api/cron/jobs/{job_id}/cancel (cron.py)
GET       /api/dashboard/plugins/auto-update (dashboard_ui.py)
PUT       /api/dashboard/plugins/auto-update (dashboard_ui.py)
POST      /api/desktop-plugins/adopt (desktop_plugins.py)
WEBSOCKET /api/events (chat_ws.py)
POST      /api/files/ticket (files.py)
POST      /api/fs/export-report (report_export.py)
GET       /api/fs/export-report/preflight (report_export.py)
POST      /api/fs/rename (files.py)
GET       /api/gateway-connections (gateway_connections.py)
POST      /api/gateway-connections (gateway_connections.py)
POST      /api/gateway-connections/last-used (gateway_connections.py)
POST      /api/gateway-connections/launch-mode (gateway_connections.py)
DELETE    /api/gateway-connections/{connection_id} (gateway_connections.py)
DELETE    /api/gateway-connections/{connection_id}/oauth (gateway_connections_reach.py)
GET       /api/gateway-connections/{connection_id}/oauth (gateway_connections_reach.py)
POST      /api/gateway-connections/{connection_id}/oauth/complete (gateway_connections_reach.py)
POST      /api/gateway-connections/{connection_id}/oauth/start (gateway_connections_reach.py)
POST      /api/gateway-connections/{connection_id}/primary (gateway_connections.py)
DELETE    /api/gateway-connections/{connection_id}/ssh (gateway_connections_reach.py)
GET       /api/gateway-connections/{connection_id}/ssh (gateway_connections_reach.py)
POST      /api/gateway-connections/{connection_id}/ssh (gateway_connections_reach.py)
POST      /api/gateway-connections/{connection_id}/test (gateway_connections.py)
POST      /api/gateway/migrate/backends/apply (backend_migration.py)
GET       /api/gateway/migrate/backends/plan (backend_migration.py)
POST      /api/gateway/migrate/backends/restore (backend_migration.py)
GET       /api/gateway/migrate/backends/status (backend_migration.py)
GET       /api/git/github-pr (git.py)
POST      /api/hermes/update (actions.py)
GET       /api/hermes/update/active-work (actions.py)
POST      /api/hermes/update/cancel (actions.py)
POST      /api/hermes/update/channel (actions.py)
GET       /api/hermes/update/check (actions.py)
GET       /api/hermes/update/receipt (actions.py)
WEBSOCKET /api/host-terminal (webapp.py)
GET       /api/linear/issue (linear.py)
PUT       /api/mcp/servers/{name}/tools (mcp.py)
POST      /api/messaging/catalog/{name}/install (messaging.py)
GET       /api/messaging/platforms/signature (messaging.py)
GET       /api/messaging/relay (messaging_relay.py)
GET       /api/messaging/relay/link/{code} (messaging_relay.py)
DELETE    /api/messaging/relay/{platform}/accounts/{platform_user_id} (messaging_relay.py)
POST      /api/messaging/relay/{platform}/link (messaging_relay.py)
GET       /api/ops/backup/chunk (transfer.py)
POST      /api/ops/transfer/chunk (transfer.py)
POST      /api/ops/transfer/pack (transfer.py)
POST      /api/ops/transfer/pack/discard (transfer.py)
GET       /api/ops/transfer/profiles (transfer.py)
POST      /api/ops/transfer/profiles (transfer.py)
GET       /api/ops/transfer/profiles/status (transfer.py)
POST      /api/ops/transfer/profiles/undo (transfer.py)
POST      /api/ops/transfer/restore (transfer.py)
POST      /api/profiles/{name}/export/download (profiles.py)
GET       /api/providers/oauth/nous/handoff (oauth.py)
GET       /api/providers/oauth/{provider_id}/accounts (oauth.py)
DELETE    /api/providers/oauth/{provider_id}/accounts/{entry_id} (oauth.py)
WEBSOCKET /api/pty (chat_ws.py)
GET       /api/sessions/{session_id}/messages/{message_id} (sessions.py)
GET       /api/shared-metrics/consent (shared_metrics.py)
PUT       /api/shared-metrics/consent (shared_metrics.py)
PUT       /api/skills/lock (skills.py)
POST      /api/webapp-access/restart (webapp_access.py)
POST      /api/webapp-access/start (webapp_access.py)
POST      /api/webapp-access/stop (webapp_access.py)
POST      /api/webapp/experiments/evaluate (webapp.py)
POST      /api/webapp/socket-ticket (webapp.py)
POST      /api/webapp/window-ticket (webapp.py)
WEBSOCKET /api/ws (chat_ws.py)
GET       /webapp/launch (webapp.py)
GET       /webapp/window (webapp.py)
POST      /webapp/window-session (webapp.py)
```

## Appendix B — typed-gated upstream route declarations (33)

```text
GET       /api/audio/elevenlabs/voices                                 PROVIDER_EXTERNAL
POST      /api/audio/tts-lease                                         AUDIO_LEASE_DESKTOP
POST      /api/audio/voice-live/session                                VOICE_LIVE_VENDOR_DIRECT
GET       /api/config/raw                                              SECRET_NEVER_SERVED
PUT       /api/config/raw                                              SECRET_NEVER_SERVED
GET       /api/credentials/pool                                        SECRET_NEVER_SERVED
POST      /api/credentials/pool                                        SECRET_NEVER_SERVED
DELETE    /api/credentials/pool/{provider}/{index}                     SECRET_NEVER_SERVED
POST      /api/cron/fire                                               CRON_FIRE_EXTERNAL
POST      /api/dashboard/agent-plugins/activate                        BLOCKED_REMOTE_SOURCE
POST      /api/dashboard/agent-plugins/update-all                      BLOCKED_REMOTE_SOURCE
POST      /api/desktop-plugins/reconcile                               DESKTOP_PLUGINS_RECONCILE_UNAVAILABLE
WEBSOCKET /api/display/ws                                              WS_DESKTOP_CLIENT_ONLY
POST      /api/env/reveal                                              SECRET_NEVER_SERVED
POST      /api/gateway/migrate                                         GATEWAY_MIGRATE_OPERATOR_OWNED
GET       /api/git/gh-auth                                             GH_AUTH_OPERATOR
POST      /api/git/review/create-pr                                    GIT_WRITE_BROKERED
POST      /api/git/review/pr-list                                      GIT_WRITE_BROKERED
POST      /api/git/review/push                                         GIT_WRITE_BROKERED
GET       /api/git/review/ship-info                                    GIT_SHIP_GH_EXTERNAL
POST      /api/health/retirement                                       RETIREMENT_OPERATOR_OWNED
GET       /api/media                                                   MEDIA_NOT_SERVED
GET       /api/ops/backup/download                                     BACKUP_PASSPHRASE
POST      /api/ops/import-upload                                       IMPORT_REVIEW_REQUIRED
POST      /api/profiles/import                                         PROFILE_IMPORT_REVIEW
POST      /api/profiles/sessions/pull-requests                         GH_PR_EXTERNAL
GET       /api/profiles/{name}/desktop-overlay                         DESKTOP_OVERLAY_ONLY
POST      /api/profiles/{name}/open-terminal                           PTY_NO_SHELL
POST      /api/providers/custom-endpoints/validate                     NETWORK_PROBE_BLOCKED
POST      /api/providers/validate                                      NETWORK_PROBE_BLOCKED
POST      /api/sessions/owner-backfill                                 SESSIONS_RECEIPT_STORE
GET       /api/skills/hub/updates                                      BLOCKED_REMOTE_SOURCE
GET       /api/ssh/ownership                                           SSH_OWNERSHIP_OPERATOR
```
