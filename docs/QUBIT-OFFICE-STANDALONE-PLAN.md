# Qubit Office — standalone app extraction plan

**Status:** implementation plan. **Not a verdict.** No phase is done until its acceptance command
and evidence exist. This plan does not close the HUD/Workbench/extension parity gaps or the
business-OS gaps in `docs/QUBIT-DIRECTION-AND-GAP-REVIEW.md`; it changes how the Office is packaged
and owned.

**Owner decisions this plan implements:**

- Qubit Office becomes a **standalone client+server app** in a new public repo,
  `cgraph-dev/Qubit-Office`, with its own release cycle.
- The Qubit dashboard sidebar becomes a **launcher** for that app; the embedded `/qubit-office`
  page is retired after the standalone path works.
- The repo carries **Habblaud completely** (client, server, mod, Docker, docs), rebranded to
  **Qubit Office**, with the upstream MIT licence and attribution preserved.
- The app keeps Habblaud's Claude Code and Codex paths 1:1 and adds **Qubit as an additional
  source**, not as a mode that disables the upstream sources.
- The Qubit backend (`voicebridge/office`, `voicebridge/business`) **stays in Qubit** and is
  reached through a versioned local API; it is not copied into the new repo.

---


## Implementation checklist

Qubit Office is independently installable. Claude Code and Codex run through their existing
sources. Host Office discovers a running local Qubit listener when both services share the same OS user and discovery directory.

| Work | Acceptance check |
| --- | --- |
| [x] Preserve the standalone Office and its upstream baseline | Start Office without Qubit configuration. Compare the pinned upstream tree and run the inherited Office tests. |
| [x] Launcher and rollback | Chromium checked the launcher and Retry. The server-side health check detected a retained Office build on a separate port, and focused tests checked the voice shortcut. |
| [x] Local Qubit discovery | Start either app first, connect automatically over a private Unix socket, and reconnect after a Qubit restart. Keep manual connection and Office-only startup available. |
| [x] Qubit connection and roster | Authenticate privately from Office to Qubit. See seated and unassigned agents, rooms, status, and activity history from the selected listener profile. Reject a bad token, sibling profile, and browser Origin. |
| [x] Show Qubit in Office and explain how to connect | Header and sidebar show the connected profile. Recent dashboard chats reopen in their own Qubit session. The header offers setup help even when Qubit is absent. |
| [x] Assign a Qubit task from Office | Decline without saving, then send through the composer and verify the exact task in Qubit’s work store. |
| [x] Bounded assigned-task worker pass | Run a fixture Office task on the exact selected seat and send its reply to review. Overlapping dispatcher passes are refused. |
| [x] Check Office worker admission before taking a turn | A dry run and manual run report blocked assigned tasks without consuming their turns. A denied task remains available when the blocker is cleared. |
| [x] Let recurring message passes reach eligible seats | Verify a one-turn pass leaves unfunded and exhausted seats' tasks queued and executes the next eligible task. Verify another pass can execute the next task. |
| [x] Review unsettled Office charges | List the blocking receipts and record the confirmed provider charge or explicitly book the recorded cap in the existing ledger. Keep interrupted tasks excluded from replay. |
| [x] Overnight live worker qualification | The isolated live canary passed on December 13. One local model turn settled and 32 later processes left the task alone. See the evidence below. |
| [x] Agent lifecycle | The private bridge test created, stopped, resumed, and reopened the same seat's canonical session with a controlled runtime and Qubit's actual approval and session stores. |
| [x] Per-agent model assignment | Read the profile catalog and save an exact provider/model pair for one seat. Chromium verified decline, approval and independent saved-state read-back with a fixture catalog. |
| [x] Per-chat model selection | Use the same provider catalogue, retain the native cost warning and queue the approved pair for one chat. Chromium verified the stored request with the current model and sibling chat preserved. |
| [x] Live per-agent model routing | In an isolated Office profile, the selected pair survived process restarts and appeared in the durable receipt after a real local Gemma turn. A two-endpoint test independently confirmed that the seat used its selection. |
| [x] Open a seat’s session in Qubit | Open the native dashboard terminal in a new tab using the existing seat-owned session ID and its profile. Verify an unrelated session with the seat’s slug is never selected. |
| [x] Office terminal for Qubit | Open the agent panel terminal, stream saved messages for the exact seat or chat, and assign tasks through the worker composer. Chromium verified empty and populated sessions, live fixture updates, and sibling isolation. |
| [x] Send and start a task from a worker terminal | Confirm one exact message and launch its task. Verify that a backlogged seat reopens its saved conversation, and that the native adapter receives prior messages. |
| [x] Partial replies for Office-started tasks | Display Qubit runtime deltas separately from saved messages. Chromium verified recovery on reload, segment clear, final reply and sibling isolation with a controlled runtime. |
| [x] Stop an Office-started turn | Confirm the stop on the exact task, clear its preview, record the cancelled result, and preserve the run receipt. Chromium verified the flow with a controlled worker. |
| [x] Recover an interrupted Office task | Persist the receipt link before execution. After the worker releases its lock without an outcome, report the interrupted state and retain the receipt without replaying the task. |
| [x] Interactive turns in Office | A real local model turn reached the selected endpoint. Chromium verified Allow once and Deny in the seat terminal. A scripted local provider exercised a real MCP tool and native cancellation while a request awaited approval. |
| [x] Run and review a queued task from Office | Open the worker's terminal, start one task after confirmation, and read the reported state. The CEO owner's accept and reject actions use the Qubit review store. |
| [x] Skills, MCP, plugins, and tools | A native Office worker exercised permitted and refused profile skill reads, file reads, stdio MCP calls, and portable plugin calls against a scripted local model. |
| [ ] User setup and release | Clean Office-only install, optional Qubit discovery and restart, standalone and dashboard builds, and Node and Docker packaging passed. The deployed embedded plugin route returns 404. Authenticated Codex queued delivery passed. Hosted Claude verification still requires a signed-in Claude account. |

**24 of 25 checks passed.** Hosted Claude delivery still needs a signed-in Claude account.

**Rollout follow-up.** The operator profile remains unqualified. The last preview showed 20 eligible and seven unfunded tasks. The isolated test left all 27 tasks untouched.

### Overnight worker evidence · 2026-12-13

The isolated Gemma worker ran under the user timer. The verifier reported `passed=true` at 06:03 Europe/Bucharest after 7.981 hours. An independent count of the worker journal found 33 distinct processes, one run and one session. Only the first process selected the task. All 33 rows recorded one cumulative turn and a settled receipt. The initial local route reported `UNKNOWN_SPEND` and the zero provider charge was attested. This checks restart behavior after settlement. It does not exercise the operator queue or recovery during an interrupted turn.

The temporary result file is gone. Read the retained verifier output and worker records on the original machine with these commands.

```sh
journalctl --user -u qubit-office-canary-verify-1nnn5u.service --no-pager -o cat
journalctl --user -u qubit-office-canary-worker-1nnn5u.service --no-pager -o cat
```

Implementation order follows the dependency chain above. Settle profile and agent identity
before exposing writes. Reuse Qubit for execution, approvals, and model resolution. Office
renders state and sends user actions. It keeps its existing Claude Code and Codex adapters
and never imports their sessions into Qubit's state.

The isolated integration check started Office with the bridge disabled, then enabled it against a
Qubit listener with a named fixture profile, rooms, agents, and saved activity. Chromium
opened the configured Office port in a new tab and recovered through Retry after the fixture
service was stopped and restarted. The model test verified that another seat retained its default. The task check verified that declining preserved the draft and confirming assigned one task to the selected seat. Live provider turns and interactive Qubit PTYs remain open.

## Persistent agents and the Office terminal

A worker seat owns one primary conversation in its Qubit profile. The seat ID and
creation identity select the conversation, so a similarly named chat or a seat
in another profile stays separate. A recent dashboard chat keeps its existing
session. The terminal streams saved user and assistant messages for either kind.
Opening a new worker's terminal shows an empty conversation. Its first assigned
turn creates the durable session. The composer assigns work through the existing
Office queue, which uses the seat's model selection.

[StarNet's agent model](https://github.com/androoAGI/starnet#features) offers a
useful pattern for long-lived teams. Give each worker a clear role, its own memory
and workspace, and explicit tool access. Shared business briefs, files and task
handoffs belong to the team. Keep individual conversation histories separate.
Store lasting decisions in workspace notes and use task receipts to show who did
the work and what they produced. Preserve the seat identity when a worker restarts.

The next lifecycle work should settle these acceptance checks.

- [x] Send and start a task, then reopen the same seat and transcript after reload.
  The Office runner restores active conversation history when it builds the next turn.
- [x] Show partial replies for Office-started tasks and restore them when the panel reopens.
- [ ] Qualify the seat workspace and live tool policies for interactive and assigned turns.
- [ ] Serialize turns for the same seat across Office and background workers.
  Keep the queue visible and let different seats progress independently.
- [ ] Verify explicit cancellation and restart recovery with saved turn receipts.
  Closing a terminal panel should leave assigned work running.
- [ ] Verify each seat's permitted skills, MCP connections and tools with a real
  authorized provider turn and a denied action.

Future business workflows can add schedules, budgets and approval policies to
that lifecycle. Each shop or channel can provide a team with its own workspace
and connector permissions. Run receipts and outputs give the operator a place
to review work before publishing or spending.

## Habblaud comparison and release gaps

Qubit Office advances to Habblaud 1.0.8 via merge `c18e053` with upstream
`3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587` as a parent. The earlier 0.11.0
comparison below records the original import. The merged build passes
TypeScript, translations and 3,247 tests with four skipped. Isolated runtime
checks cover Grok discovery, the OpenCode v2 observer, and external events.
Chromium verified the deployed launcher, Codex transcript, Qubit task panel and
World launch dialog. The Node install rebuilt the PTY module and verified a
local Claude Code CLI invocation through it. The standalone Docker image also
served the 1.0.8 health response and client from a disposable loopback container.

The [pinned Habblaud 0.11.0 source](https://github.com/marmottajr/habblaud/tree/4ccce2537472fe5a8d432f06974494d2e778ff15)
contains 460 tracked paths. The original Office import has all 460, with 459 identical blobs.
The 0.11.0-based Office kept 447 at the original paths. The other 13 are 12 rebranded plugin paths
and one replaced README animation. In separate checkouts, TypeScript and the production
build passed for both projects. The pin passed 1,330 tests with two skips. Office passed
1,338 tests with two skips. The workflows below track installed behavior.

| Area | Evidence and remaining release work |
| --- | --- |
| Standalone install, roster, UI and history | The pinned tree includes accounts, rooms, activity, terminals, history, timelapse, settings and demo mode. Office carries the routes and their inherited tests. Finish clean-install and upgrade smoke tests on the supported deployment paths. |
| Claude Code | With 2.1.346 and a loopback model, the native CLI received an Office message, retained its conversation UUID through terminal takeover and exercised Allow, Deny and Return to terminal. Hosted activity remains to be exercised. |
| Codex | The 0.147.0 binary sent four lifecycle events during a loopback model turn, and Office returned the transcript. The live ChatGPT account displayed its 5-hour and weekly meters in Chromium. With 0.177.3, an authenticated Office test delivered a queued message to the intended Codex session, and the hosted model's reply appeared in that same conversation. |
| Qubit source | Discovery, profile isolation, agent models, task assignment and terminal transcript have browser fixture evidence. The CEO accepts messages and the owner reviews its work. |
| Qubit execution | Add the direct-turn flow, persistent queue and run status, cancellation, reconnect and an owner review action. Qualify per-agent provider and tool calls and the supported one-click worker setup. The persistent agents checklist above tracks the lifecycle. |
| Release and recovery | Node clean install, Docker startup, dashboard launcher, private discovery, installed Claude Code mod against a local test endpoint, and the voice command router have passing checks. The previous Node bundle was retained for rollback. Live microphone, hosted-account checks and unattended worker recovery still need qualification. |

[Habblaud 1.0.8](https://github.com/marmottajr/habblaud/tree/3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587)
adds Grok Build discovery, an OpenCode server observer, an external-agent event endpoint,
and expanded Codex daemon integration.
The isolated upstream 1.0.8 build and TypeScript check passed, with 3,239 tests passed
and four skipped. A three-way preview against the pinned base reports 59 conflicting
paths, including lockfiles and local and remote access controls. Office's merge keeps
the upstream World and custom company branding, with account creation optional.
Keep business connectors,
automated publishing and team schedules in the future business work.

Performance work starts with measuring roster and transcript loads with several active
agents. The Office terminal currently polls and replaces its saved transcript snapshot when
it changes. Benchmark cursor-based updates and shared polling per agent before changing it.
Measure cold provider catalogue loads and bundle startup on the same fixtures.
On the installed loopback services, a read-only sample across ten workers
measured a 31 ms median and 125 ms maximum for concurrent task reads. Four
concurrent terminal opens measured a 31 ms median and 105 ms maximum for initial
transcripts, with four messages total. Two provider catalogue reads took 49 ms and
44 ms. These measurements establish a small-workload baseline.

## 1. Target architecture

```text
New tab / launcher
      │
      ▼
Qubit-Office app (:4747 or configured)        Qubit dashboard (:8890)
  Node server + shared client                    sidebar launcher
      │                                            │
      ├── Claude Code files                       ├── health check / open URL
      ├── Codex events                            └── optional start/stop
      └── Qubit local API  ◀── server-to-server token, never browser CORS

Qubit backend: voicebridge/office + voicebridge/business (source of truth)
```

Rules:

1. **One UI owner.** The Qubit-Office app owns its UI. Qubit does not patch its DOM. No iframe
   surgery, no injected menu/skin/brand.
2. **One authority.** For Qubit mode, Qubit remains the data and agent authority. The Office app
   reads/writes through the API; it does not open `office.db`, start a second agent loop, or keep a
   second memory/bus.
3. **Two builds, one client.** Standalone = full Habblaud server + shared client. Optional plugin =
   client-only build served by Qubit. The client keeps the Claude Code and Codex sources and adds
   Qubit as another source; there is no switch that disables the upstream sources.
4. **Server-to-server Qubit access.** The Office Node server calls Qubit's local API; the browser
   only talks to the Office server. This avoids CORS, cookie and token-in-URL problems.
5. **No paid art in the public repo.** Habblaud code/assets follow their MIT licence and NOTICE;
   LimeZu packs are built locally from the owner's purchase and never committed.

---

## 2. Phases

### Phase 0 — repo, licence, baseline

- Create `cgraph-dev/Qubit-Office` **public** (owner: `cgraph-dev`; authenticated `gh` account is
  `cgraph-dev`). Do not create it until the open questions in §6 are answered.
- Import the **upstream full Habblaud repo at pin `4ccce2537472fe5a8d432f06974494d2e778ff15`**
  (client, server, mod, Docker, docs, tests). This is the baseline, not the current vendored build.
- Keep `LICENSE` (MIT, Copyright (c) 2026 Márcio Junior) and add `PROVENANCE.md` with the upstream
  repo, pin, source paths and local changes. Keep the attribution; rebrand only product surfaces.
- Decide what to do with the existing local Habblaud changes (2Five room art, Sakuga controls, theme
  assets): start from clean upstream and port them as an **optional theme/patch branch**, not mixed
  into the baseline. This is what makes future upstream upgrades cheap.
- Add CI (lint, typecheck, tests, build), a README, and a `docs/` index.

**Acceptance:** a clean checkout builds and runs upstream Habblaud at the pin; the licence and
provenance are present; no Qubit code has been copied in yet.

**Phase 0 evidence (2026-12-03):** public repo
https://github.com/cgraph-dev/Qubit-Office at commit `bd00f2c` (462 files; no
`node_modules` or `dist`); upstream MIT `LICENSE`, `PROVENANCE.md`, `QUBIT-INTEGRATION.md` and
a README banner; CI run `47080197589` **success**. Local baseline: `npm ci`; `npm run
typecheck`; `npm test` -> **114 files / 1330 passed, 2 skipped**; `npm run build` -> client and
server bundles built. Qubit adapter, rebrand and launcher are not started.

### Phase 1 — standalone app works

- Keep Habblaud's Node server, mod and Docker. It runs at `localhost:<port>` as it does today.
- Make the port configurable (`QUBIT_OFFICE_PORT`, default 4747) and add `/health`.
- Do **not** add a backend switch or a Qubit empty shell: the app keeps Habblaud's Claude Code and
  Codex behaviour 1:1. Qubit is added later as an additional source.
- Verify the upstream Claude Code and Codex paths still render.

**Acceptance:** `npm start` serves the app; `/health` is 200; the Claude/Codex paths still render.

**Phase 1 evidence (2026-12-03, corrected 2026-12-12):** commit `338ed34` introduced the port,
`/health`, and a temporary `QUBIT_OFFICE_BACKEND=qubit` empty shell. The shell was **removed** by
the rebrand commit `44d7355` so the app is 1:1 with Habblaud; the final tree keeps
`QUBIT_OFFICE_PORT`/`QUBIT_OFFICE_HOST` and a lightweight `GET /health`, and `/api/health` keeps
the upstream payload. CI runs `47084729754` (initial) and `48882774292` (rebrand) **success**;
the final local run is **116 files / 1336 tests passed, 2 skipped**; client+server build.

### Phase 2 — Qubit adapter (server-side)

Add a Qubit client in the Office Node server. It talks to Qubit's local API, not the browser.

Contract (v1, versioned; add to Qubit as the stable Office API):

- `GET  /api/office/v1/status` — connection, profile, schema version.
- `GET  /api/office/v1/tower` — the same tower report Qubit Office uses today.
- `GET  /api/office/v1/stream` — SSE snapshot/feed (or a server-side poll + local fan-out).
- `GET  /api/office/v1/business/<read>` — the routed business reads (overview, directory, roles,
  floors, war room, command center, operator timeline, agents, Etsy status).
- `POST /api/office/v1/business/<write>` — only the operations the Office UI actually uses; every
  mutation is confirmation-gated and payload-bound.
- `GET  /api/office/v1/health` — liveness.

Auth: a **local server-to-server token** stored in the Qubit profile and read by the Office server;
never the dashboard session token, never a query string. Bind loopback. Typed errors for
not-configured, wrong-profile, revoked and unavailable.

Data mapping: reuse Qubit's existing `office_stream.to_snapshot`, tower, and business bridge shapes
where possible; do not invent a second schema. The adapter should be thin.

**Acceptance:** with Qubit running, the Office app (standalone) renders the real tower and stream;
a read returns real data; a write either settles the shared approval or returns a typed refusal;
wrong profile and bad token are refused; no browser CORS is involved.

### Phase 3 — rebrand to Qubit Office

- Rebrand **product surfaces only**: document title, PWA, wordmark, in-app labels, errors, docs,
  favicon, screenshots.
- Keep the upstream MIT `LICENSE`, `PROVENANCE.md`, the upstream copyright and the "based on
  Habblaud" attribution. Do not delete legal notices.
- Do not use the Habblaud logo/name as the product brand; replace the product identity, keep the
  provenance.
- Remove any Hermes/OpenClaw brand from user-facing copy where it is not attribution/legal.
- Art: keep Habblaud's MIT imagery with notice; **exclude** LimeZu paid packs; ship the theme
  recipe if a theme pack is used.

**Acceptance:** a brand scan finds no legacy product name on user-visible surfaces except
attribution/legal; the licence/provenance are intact; the app still builds.

**Phase 3 evidence (2026-12-12, executed before Phase 2):** commit `44d7355` in
`cgraph-dev/Qubit-Office` (CI run `48882774292` **success**) rebranded the package/repository
identity, author metadata, licence addition, product copy, locale keys, env prefix
(`QUBIT_OFFICE_*`), data directory (`~/.qubit-office`), Docker/remote names, mod/plugin names,
logo, favicons, signage and pixel wordmark; the upstream `LICENSE`, attribution and
`UPSTREAM-CHANGELOG.md` are kept. Commit `bb2a321` replaced the primary screenshots and hero with
captures from the rebranded app. Final local run: typecheck, i18n check, **116 files / 1336 tests
passed, 2 skipped**, client+server build. The upstream name remains only in
provenance/licence/attribution and the kept upstream changelog. The Qubit-specific
2Five/Sakuga/theme work is still a separate optional branch.

### Phase 4 — Qubit dashboard launcher


- Add a config `office.url` (default `http://127.0.0.1:4747`) and an optional
  `office.launch_service` (systemd user unit / Docker) for Start.
- Replace the sidebar **Office** entry with a launcher: check `/health`; open the Office URL in a
  new tab; if down, show a typed "not running" state with a Start action (if configured).
- Keep the embedded `/qubit-office` route behind a feature flag (`office.mode: embedded|standalone`)
  for one release. Remove the route/nav only after the standalone launcher passes.
- Decide the service shape: `qubit-office.service` (systemd user) or Docker; the launcher and the
  docs must agree on one.
- Update voice commands: "open office" opens the standalone URL; the old page route is no longer the
  product surface.
- Update tests/docs that assert the sidebar entry and the `/qubit-office` page.

**Acceptance:** from a clean dashboard, the sidebar opens the standalone app at the configured port;
the health gate shows the real state; the embedded Office is either flagged or removed; no dead
link; voice opens the same URL.

**Phase 4 state (2026-12-12):** launcher implemented in commit `683fcb3d5`. `/qubit-office` now
renders `OfficeLauncherPage`, which checks the standalone app's public `/health` probe (CORS added
in Qubit-Office commit `eea9408`), opens `http://<host>:4747/` in a new tab, and shows a typed
not-running state with a Retry action. The dashboard no longer loads or routes the old
`qubit-office` plugin bundle (`usePlugins` filters it; the `PluginPage` special case is removed).
The old embedded plugin code and its server routes remain dead for a separate cleanup; the Qubit
backend (`voicebridge/office`, `voicebridge/business`) stays as the source of truth. The served
dashboard bundle and live service were not rebuilt/restarted in this change; Codex verifies after.

### Phase 5 — optional client-only plugin (later)

Only if the owner wants the Office inside the dashboard as well:

- A `plugin/` build of the same client, with a manifest and an entry that calls
  `window.__QUBIT_PLUGINS__.register`.
- Token/base-path/CSP handling in the Qubit host; no Node server inside the dashboard.
- A hidden tab or explicit install; it is a convenience build, not the default.

**Acceptance:** the plugin build renders the same client against the Qubit adapter; it does not
require the standalone server; it is not the default distribution.

### Phase 6 — packaging and public release

- Node + Docker run instructions; a downloadable release; checksums; no paid art.
- Document the three backends and the Qubit API v1.
- Add a compatibility table: Qubit-Office version ↔ Qubit API version ↔ Habblaud pin.
- Public release only after the rebrand, licence and attribution checks pass.

**Acceptance:** a fresh clone/install runs; the public tree has no secrets, no operator paths, no
paid art; the licence/provenance are present; the API compatibility table exists.

### Phase 7 — verification

- Qubit mode: real tower, stream, a business read, a confirmed write and a typed refusal.
- Claude/Codex modes: the existing upstream behaviour still works.
- Rebrand scan; licence/provenance; no legacy brand on product surfaces.
- Security: loopback, server-to-server token, no token in URL/logs, path traversal, SSE.
- Multi-profile: the configured profile is the one served; a sibling profile is refused.
- Restart/recovery: the Office app recovers; the Qubit API is not mutated by reads.
- Dashboard launcher: health gate, open, start (if configured), dead-link refusal.
- Docs: README, install, API v1, compatibility, rollback.

---

## 3. The Qubit API contract (v1)

The existing Qubit office endpoints are close; this plan adds a stable version prefix and a
server-to-server auth path. Do not expose the dashboard's browser session token to the Office app.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/office/v1/status` | schema, profile, health |
| GET | `/api/office/v1/tower` | office tower report |
| GET | `/api/office/v1/stream` | SSE snapshot/feed |
| GET | `/api/office/v1/business/...` | routed business reads |
| POST | `/api/office/v1/business/...` | confirmation-gated writes |
| GET | `/api/office/v1/health` | liveness |

Rules: versioned, typed errors, loopback default, server-to-server token, no query token, no
write without confirmation, no dashboard session token in the Office app.

---

## 4. Migration and rollback

The dashboard launches the standalone server at `office.url`. Roll back by starting a previously
built Qubit Office revision in a separate checkout with a separate data directory. The retained
`c18e053` build is the tested fallback for the launcher and Office client. The embedded bundle is
retained for the release cleanup tracked above.

1. Prepare the fallback from the Qubit Office repo with
   `git worktree add --detach ../Qubit-Office-rollback c18e053`. Run `npm ci` and `npm run build`
   inside that checkout if you need to rebuild the artifact.
2. Start the fallback on a separate port with a fresh Office data directory. For an isolated smoke
   check, set `QUBIT_OFFICE_DISCOVERY=0` and use an empty home or dedicated provider directories.
   The test used `QUBIT_OFFICE_PORT=4848`. Check that `GET http://127.0.0.1:4848/health` identifies
   Qubit Office and that the root page returns HTTP 200.
3. If switching the dashboard, set `office.url` to the fallback's loopback address, restart the
   dashboard service to reload its configuration, and open `/qubit-office`. Confirm the running
   address and use **Open Qubit Office**. An Office data migration requires its own rehearsal
   before pointing an earlier binary at a production data directory.
4. To return to the current Office build, restore the previous `office.url`, restart the dashboard,
   verify **Open Qubit Office**, and stop the fallback process.

Verification on December 12 used a browser-local stopped response followed by **Retry** against
the live dashboard. Separately, the real launcher probe reported stopped, running, and stopped
as the retained server was started and stopped on port 4848. Its client returned HTTP 200.
No live Office service switch or production data migration was needed for the rehearsal.

---

## 5. What this plan does **not** fix

- The HUD control half (31 missing POST actions) and the HUD React port.
- The Workbench/extension parity gaps.
- The business-OS M3 first dollar, M5/M7/M8, capability grants, invariants and the unreachable
  phase-5 modules.
- Voice coverage and the security token injector (`_serve_qubit_index`).

Those remain in `docs/QUBIT-DIRECTION-AND-GAP-REVIEW.md` and must be scheduled separately. This plan
makes the Office a real app; it does not make the business real or the HUD complete.

---

## 6. Open questions (answer before Phase 0)

1. **Repo owner/visibility:** `cgraph-dev/Qubit-Office`, public? (the authenticated `gh` account is
   `cgraph-dev`; the name is free).
2. **Service manager:** systemd user unit (`qubit-office.service`) or Docker as the default? Both?
3. **Port:** 4747 or another? Configurable is required; what is the default?
4. **Local Habblaud changes:** carry the 2Five/Sakuga/theme work into the new repo, or start clean
   upstream and port it as an optional theme branch?
5. **Rebrand depth:** replace the logo/art too, or keep Habblaud's MIT art with attribution and
   rebrand only text/marks? (Paid LimeZu art is excluded either way.)
6. **Qubit API auth:** a generated local token, or a one-time ticket exchanged for a session? Do we
   want the Office server to hold a long-lived local token?
7. **Plugin build:** build it now, or defer until the standalone app is stable?
8. **Scope of the new repo:** client + server + mod + Docker (full Habblaud), or client + server
   only? ("Completely" suggests all; the mod instruments Claude Code.)
9. **Versioning:** how does Qubit-Office state its required Qubit API version and Habblaud pin?

---

## 7. Recommended first commit sequence

1. `chore: scaffold Qubit-Office from Habblaud 4ccce25` (public repo, licence, provenance, CI).
2. `feat: configurable port, health, backend switch`.
3. `feat: Qubit adapter v1 (status/tower/stream/business reads)`.
4. `feat: rebrand product surfaces; preserve licence/provenance`.
5. `feat: dashboard launcher + health gate + feature flag`.
6. `feat: Qubit adapter writes (confirmation-gated)`.
7. `test: Qubit/Claude/Codex modes, rebrand, security, restart`.
8. `docs: install, API v1, compatibility, rollback`.
9. `chore: remove the embedded Office nav/route after the standalone release`.

## City and business follow-up · 2026-12-14

The owner's [city brief](de%20facut.txt) sets the direction for the separate Qubit Office client. The [nine department guide](https://docs.google.com/document/u/0/d/16RKSTbYzbiVX_1eUy-33ve3lYiFzMhNhTT8AitgtBCU/mobilebasic) contributes the department split. Replace Slack with native Office panels for goal threads, handoffs, files, review, approvals, costs and reports. Keep tenant data separate and the dashboard launcher independent of the city client. A visible light, an idle interaction and a delivery receipt are different things. Only a recorded worker result supports a delivery claim.

The standalone repository tracks these steps in its city business plan, W1–W12. Begin at City Hall with live session data and a synthetic pilot. Preserve the current approval rules and the separate standalone qualification count.
