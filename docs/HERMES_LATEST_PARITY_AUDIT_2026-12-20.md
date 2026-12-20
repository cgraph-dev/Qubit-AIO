# Qubit :8890 vs latest Hermes — parity audit (2026-12-20)

Status: **OPEN — audit only; no fixes applied.**

## Scope and method

- **Live target:** `http://127.0.0.1:8890` (`voicebridge run`, pid 2945, service started 2026-12-18 09:57:10 EET).
- **Upstream source:** fresh clone of `github.com/NousResearch/hermes-agent` at
  `fba50117bf94b0a9cb5c77c3fa485d998829fb64` (2026-12-19 22:14:05 -0800).
- **Browser checks:** all 18 shared dashboard routes opened in Playwright, collecting
  console errors, failed requests, response statuses, and `/agent/api/*` JSON failures.
- **API checks:** direct token-authenticated probes against the live compat listener.
- **Static comparison:** latest `web/src` pages/components/libs vs
  `frontend/qubit-web/src`; latest `hermes_cli/web_routers` vs
  `voicebridge/qubit_compat_routes.py`.
- **Read-only:** no product code, config, or data was modified.

All shared pages loaded their initial view without 4xx page-load failures. The breaks
below are interaction, state, UX-parity, or backend-parity failures.

## Live bugs and breaks

### 1. `/chat` leaks PTY sessions and then refuses new connections

- Live: 5 orphaned `ui-tui/dist/entry.js` children under pid 2945 (oldest ~1h22m).
- Repro: open `/chat`, navigate away, return/reload `/chat`; page repeatedly shows:
  `Qubit chat could not start: this chat is already open in another connection; close that tab or press New chat`
- Live event feed shows a continuous `webui.pty.spawn_failed` loop.
- Code path: refusal check at `voicebridge/pty_ws.py:1091-1098`; detach/reattach logic at
  `voicebridge/pty_ws.py:1373`.
- Note: some leaked children were created by this audit's `/chat` probes; the oldest
  predates the audit.

### 2. System page has dead actions

- **Open console:** `frontend/qubit-web/src/pages/SystemPage.tsx:1544` opens
  `QubitConsoleModal`, which probes `/api/console` (`QubitConsoleModal.tsx:406`).
  Live returns `403 PTY_NO_SHELL`; the modal then recommends `/operations`, which is not
  a Qubit `App.tsx` route.
- **Download backup:** button at `frontend/qubit-web/src/pages/SystemPage.tsx:1590` calls
  `GET /agent/api/ops/backup/download`. Live always returns:
  `403 BACKUP_PASSPHRASE — Backup bundles are passphrase-encrypted on creation and never stored server-side; there is no archive to download.`
  (gate at `voicebridge/qubit_compat_routes.py:1153-1157`). The card still renders
  Create/Download backup controls.
- **Update check is degraded:** live `/agent/api/qubit/update/check` reports
  `state: DEGRADED`, `remote_branch_found: false`, `detail: origin/production has no head`,
  message `the update source has no branch origin/production`. The System page displays it.

### 3. Skills “Learn a skill” handoff is broken

- `frontend/qubit-web/src/pages/SkillsPage.tsx:259` navigates to `/chat?learn=<text>`.
- Nothing in Qubit reads `?learn` (`TerminalChatPage`, `ChatPage`, `ChatSidebar`,
  `lib/chat*` have no reference).
- Latest Hermes uses `web/src/lib/learn-handoff.ts` + `web/src/lib/use-learn-handoff.ts`
  to push the seed into the live PTY/WebSocket; Qubit lacks that handoff.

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

- `frontend/qubit-dist/build-info.json` says `source_head: 6e01aeb5c`, `source_dirty: true`.
- Service started Dec 18, while later commits changed `voicebridge/office/*` and
  `voicebridge/cli.py`. Dashboard Python (`webui.py`/`qubit_compat.py`) appears current for
  shared pages, but Office/CLI code loaded in-process is stale relative to the checkout.

## Shared-page verification

| Page | Verdict | Break / gap vs latest Hermes |
|---|---|---|
| `/chat` | **Broken interaction** | PTY leak/lock refusal; missing latest `learn-handoff`, `chunk-load-recovery`, terminal touch-scroll, SGR mouse report, panel-collapse behavior |
| `/sessions` | OK | Backend lacks `GET /api/sessions/{id}/messages/{message_id}`; live shows WhatsApp logged-out error + gateway degraded |
| `/files` | OK | Latest Hermes backend adds `files/ticket`, `files/download`, `files/stream`, `fs/rename`; all 404 in Qubit |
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
| `/config` | Divergence | Qubit structured form only; latest Hermes has Raw YAML editor (`getConfigRaw`/`saveConfigRaw`). Qubit intentionally gates `/api/config/raw` (`SECRET_NEVER_SERVED`); `/api/config/issues` 404 |
| `/env` | Divergence | Qubit intentionally removes reveal (`EnvPage.tsx:134`); latest Hermes has reveal button and `/api/providers/oauth/{id}/accounts*` (missing in Qubit) |
| `/system` | **Broken actions** | Open console → 403; Download backup → 403; update check DEGRADED; latest `BackendMigrationCard`/`MultiplexMigrateOffer` backend `/api/gateway/migrate/backends/*` all 404; latest ShellNotices/shared-metrics PUT 404 |
| `/docs` | OK | Qubit renders its own OpenAPI surface instead of latest Hermes docs iframe; works |

## Backend parity summary

Against latest Hermes `hermes_cli/web_routers` declarations (374 routes):

- **254** matched as implemented in `voicebridge/qubit_compat_routes.py` (582 Qubit routes).
- **32** matched as typed gates (`PTY_NO_SHELL`, `WS_SINGLE_PATH`, `SECRET_NEVER_SERVED`,
  `BLOCKED_REMOTE_SOURCE`, `GATEWAY_MIGRATE_OPERATOR_OWNED`, etc.).
- **88** missing (81 HTTP + 7 WebSocket declarations).
- Nuance: `GET /api/shared-metrics/consent` is served live via the fork/proxy path despite
  not being in the compat table; `PUT` is 404. Websocket routes overlap Qubit's own
  single-path WS surface and typed gates.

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

## Checklist

### Live runtime / interaction bugs

- [ ] Fix `/chat` PTY session ownership so reload/navigation reattaches or releases the
      terminal without `already open in another connection` loops.
- [ ] Reap or bound leaked `ui-tui` children and verify the 5 orphan processes clear.
- [ ] Make System “Open console” either connect on this listener or point to a real route
      (current `/operations` counterpart does not exist in `App.tsx`).
- [ ] Reconcile System “Download backup” with the `BACKUP_PASSPHRASE` refusal policy
      (remove/hide the action or implement the promised flow).
- [ ] Resolve update-check `DEGRADED` state (`origin/production` missing) or explain it
      accurately in the UI.
- [ ] Restart/redeploy `qubit-voicebridge` after Office/CLI commits if stale in-process
      modules matter for Office verification.

### Shared-page parity

- [ ] `/skills`: repair “Learn a skill” handoff (`/chat?learn=` currently has no reader);
      port or implement latest `learn-handoff`/`use-learn-handoff` behavior.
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
- [ ] Review the 32 typed gates; ensure each page that links to a gated action renders the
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

## Appendix B — typed-gated upstream route declarations (32)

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
