**Work constraint — Qubit code frozen for this lane (2026-12-03).** Codex is running the
Qubit verification checklist and fixing bugs, so this lane makes **no Qubit code changes**.
Work is limited to the public `cgraph-dev/Qubit-Office` repo and Qubit **docs** (STATUS,
OPEN_THREADS, plans) so the standalone extraction stays tracked. Do not remove the Office
sidebar/route, change `voicebridge/office`/`business`, restart services, or edit the live
`/qubit-office` surface while this constraint is in force. Qubit-Office currently sits at
commit `338ed34` (Phase 1: configurable port, `/health`, backend switch).

**Qubit continuation lane (2026-12-16).** Rows 13, 15, 18, 22, 25 and 30 remain open. See dashboard_cron_editor_profile_approval_2026_12_16 in the dashboard audit. Continue independent action readbacks and verify vault rotation, devices and external integrations with designated test targets. Resolve Media Studio pin availability before install tests. Keep main product platform qualification last.

**Cron Pause and Resume approvals (2026-12-12).** Current Chromium evidence covers pending actions, approval and decline, delayed refresh, reload and isolation when two profiles share a job ID. Direct form and Approvals banner confirmations record their terminal state, and a confirmed mutation for a missing job records an abort. Scheduled execution and delivery remain outside this pass. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Cron profile list and recovery (2026-12-12).** Desktop and mobile Chromium verified pending profile switches, late responses, HTTP 503 recovery, a successful empty profile, and visible job titles. Retry matched an independent authenticated read of the selected profile. This pass covered the job list. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**WebChat session navigation and recovery (2026-12-12).** Browser and store evidence cover New Chat, reload, Back, initial history retry, interrupted-stream recovery without re-sending, and stale-stream isolation. The browser pass did not invoke live inference. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agents roster profile scope and retry (2026-12-12).** Browser and configuration evidence cover named profiles, stale refreshes, failure recovery and scoped settings links. The pass used saved profile settings and did not invoke a live model. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OmniRoute profiles and controls (2026-12-12).** Browser evidence covers the registry read, retry, clipboard result and local gateway links. The links used fixture pages. Live OmniRoute gateway and provider behavior remain unverified. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Harness Router project-scoped OpenCode (2026-12-12).** Isolated browser evidence covers the registered project picker, exact approval, and an OpenCode receipt. The fixture used the actual broker with an injected executor. External OpenCode execution and the remaining dashboard audit stay open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Harness Router custom creation and adapter selection (2026-12-12).** The browser and registry verify custom creation, exact decline, duplicate recovery, reload and a saved worker transcript. Coding selections now stop before falling through to the worker. Browser delegation through a project-scoped OpenCode run still needs coverage. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Harness Router session and task approvals (2026-12-11).** Browser and store evidence cover creation, decline, missing-session recovery, saved transcript resume, a successful and a failed fixture turn, and confirmed cancellation. Adapter-specific delegation and custom harness creation still need browser coverage. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Harness Router saved sessions and mobile navigation (2026-12-11).** Browser evidence covers Inspect, Follow live, missing-session recovery, session-scoped drafts, stale responses, and the mobile sidebar transition. Browser behavior for creating and resuming sessions and mutating tasks still needs coverage. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit Bot approved disposable retry (2026-12-11).** The browser and receipt stores now cover the human approval path for the original inline task in a disposable worktree. In-project and task-file runs stay outside Bot retry. The fixture child did not use an external OpenCode binary. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit Bot cross-process receipt cancellation (2026-12-11).** Browser and receipt evidence cover a separate Qubit process sharing the same local action store. Both processes need the updated code. Retries that require separate human confirmation still need coverage. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit Bot exact receipt retry (2026-12-11).** Browser and receipt evidence cover a repeat of the exact arguments and scope for a read-only OpenCode plan. Actions requiring separate human confirmation and cross-process cancellation still need coverage. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit Bot live receipt cancellation (2026-12-11).** Independent fixture evidence now covers an active broker in the dashboard process and leaves receipts without an active worker for normal restart recovery. Cross-process cancellation and receipt retry with the original arguments and exact scope remain open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit Bot task approvals and outcomes (2026-12-11).** Fixture evidence covers exact approvals and real journal transitions, cooperative pause, kept-prompt transfer on resume, and accurate feedback for unsupported task controls. Live action receipt cancellation still needs an active-run path. A fresh action store applies restart recovery before cancellation can read a running receipt. Receipt retry still needs the original arguments and exact scope. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit Bot workspace task reads (2026-12-11).** The browser and canonical Kanban ledger cover task selection, scoped receipts, missing IDs and retry after a failed read. Confirmation and saved effects of Bot workspace task actions still need separate browser coverage. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit TV dashboard controls (2026-12-11).** Browser storage and intercepted provider pages cover favorite sync, filtering, load and clear, invalid input and new window destinations. Live provider playback and account behavior were outside this pass. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**System portal status (2026-12-11).** Browser and independent HTTP evidence close the profile scoping error surfaced by the Guide audit. Fixture checks cover retry, route target, feature isolation and the current profile. Live account and subscription actions remain separately scoped. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Guide links (2026-12-11).** Browser and real Config HTTP evidence cover all 18 destinations, profile preservation, keyboard, Back and reload. The System visit surfaced a portal feature lookup that needs profile scoping. The Guide links themselves are covered. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Kitchen HTTPS and JavaScript analysis (2026-12-11).** Browser, Git transport logs and direct REA reads cover the successful clone, unavailable repository, content inventory, JavaScript analysis and temporary directory cleanup. SSH and external services were outside this pass. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Kitchen folder and source controls (2026-12-11).** Browser, HTTP and disk evidence cover folder selection, staging, analysis, result ownership, pending removal, and repo input validation. Remote cloning and external analysis were outside this pass. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Profile Builder Hub and MCP controls (2026-12-11).** Browser, scoped launch and disk read-back cover Hub search and staged selection, unfinished server protection, profile-scoped MCP persistence and partial-result feedback. Third-party Hub installation and live MCP connections remain separately scoped. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Profile Builder identity, model and skill controls (2026-12-11).** Browser, journal and saved profile settings cover catalog retry, model selection and reset, zero optional skills, create and cancel. Hub installation and MCP configuration in the builder still need separate control evidence. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Analytics dashboard controls (2026-12-11).** Browser, HTTP and SQLite evidence cover settings recovery, 7-, 30- and 90-day totals, keyboard sorting, usage refresh and retry, and the Config handoff. Continue item 13 on other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**API reference dashboard controls (2026-12-11).** Browser and independent OpenAPI reads cover filtering, keyboard group and operation disclosure, refresh errors, timeouts and retry. Continue item 13 on other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Memory Backends dashboard controls (2026-12-11).** Browser, journal and independent config reads cover local provider selection, cancellation, retry, and reload. Continue item 13 on other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenViking Studio dashboard controls (2026-12-11).** Browser and loopback HTTP evidence cover recheck, separate tab, explicit frame reload, and all 17 Studio jump controls. The November native Studio workflow evidence remains separate. Continue item 13 on other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Open Viking Resources (2026-12-11).** Browser, HTTP and disk evidence cover engine failures, retry, keyboard navigation to all destinations, and opening an exact local file through the Context Store. Local Studio navigation was exercised. External Studio operation and other dashboard controls remain separately scoped. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Open Viking Agent Hub (2026-12-11).** Browser, SQLite and clipboard evidence cover exact session selection, independent panel retry, skills filtering and pagination, and navigation to sibling views. The local Agent Hub list follows the serving dashboard profile. Resources and other dashboard controls remain in the item 13 audit. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Open Viking Retrieval (2026-12-11).** Browser and independent store reads cover keyword, filename and session-history search, source counts, pending response ordering, failed-query retry and empty results. Other dashboard actions remain in the item 13 audit. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Open Viking Uploads (2026-12-11).** Browser, journal and independent file reads cover Add resource and Add memory, cancellation, failure recovery and tab navigation. Other dashboard actions remain in the item 13 audit. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Context Store controls (2026-12-11).** Browser and independent file reads cover Preview, Source, Refresh, Retry, related-file navigation and the memory Uploads handoff. Upload submissions have separate browser and store evidence. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Canvas local controls (2026-12-11).** Chromium and independent file reads cover preview, add, remove, refresh, approval cancellation, entry verification and a local metadata capture. A connected remote Canvas and screenshot capture still need a working transport and live verification. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Board Admin controls (2026-12-11).** Browser, journal and kanban read-back cover tab and widget lifecycle, role grants, board switching and cancellation. The item 13 audit continues on other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Users admin controls (2026-12-11).** Chromium and independent stores cover Refresh, preference saves, Link, Unlink and Select account. Live provider sign-in and inference remain separately qualified. The item 13 audit continues on other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**MCP Calls (2026-12-11).** Browser and loopback transport receipts cover Invoke, List resources, Read resource, disabled-server refusal, pending read cancellation and failed-list retry. Remote MCP authentication remains tracked separately. Item 13 still includes other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Skills Review revision and draft actions (2026-12-11).** Browser, journal and persisted receipts cover the previously open Revise, Update-staged and Request-revision actions. The item 13 audit continues on other dashboard surfaces. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Skills Review controls (2026-12-11).** Browser, HTTP and persisted read-back cover the lifecycle filters, verdict buttons, proposal events, journal integrity, curator pins and exact backup restore. The later revision and draft pass covers the remaining Skills Review buttons. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Workspace controls (2026-12-11).** Chromium verified tab navigation, preview focus, dismissal during a pending read, and profile-scoped file, roster and run-status reads. Item 13 still needs qualification for dashboard actions outside the reconciled sample and recorded follow-up runs. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Approvals loading, retry and original-form confirmation (2026-12-10).** Desktop and mobile Chromium verified accurate queue states, retry after a failed read, exact named-profile Devices settlement and the Pairing form requirement. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Devices identity and cancelled approvals (2026-12-10).** Identity response order, error recovery, keyboard cancellation and named-profile rejection have desktop and mobile Chromium evidence. The physical device check remains part of item 18. Item 13 continues beyond its original 96-control sample. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Nodes revoke and registry recovery (2026-12-10).** Chromium, the approval journal and the node registry confirm cancellation and a successful revoke. The roster displays real registry read errors and can recover by refreshing. This extends item 13 beyond its original 96-control sample. Remote device actions still require separate qualification. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Webhooks and System checkpoint controls (2026-12-10).** The final two sample gaps now have desktop and mobile Chromium, loopback and disk evidence. The 96 sample controls are reconciled across recorded runs. Item 13 remains open for actions outside those 14 pages and their state and independent read-back coverage. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Channels approval cancellation (2026-12-10).** The channel toggle cancels the exact shared approval, and Chromium and the journal agree. The conservative sample gaps are in Webhooks and System. Item 13 still covers actions outside the sampled controls. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Skills search, category and Hub preview (2026-12-10).** Reconciled the three Skills sample gaps with desktop and mobile Chromium. The remaining sample gaps are in Channels, Webhooks and System. Item 13 also covers actions outside the sample. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Logs controls (2026-12-10).** All eight sampled controls have Chromium evidence on the disposable dashboard. The existing Keys Clear test also covers the last Keys skip, bringing the evidence count to at least 90 of 96 sampled controls. The remaining conservative sample gaps are in Skills, Channels, Webhooks and System. Item 13 also covers actions outside the sample. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Pairing and dashboard audit coverage (2026-12-10).** All four Pairing sample controls have browser evidence from disposable named profiles. The original 96-control sample now has evidence for at least 85 controls across recorded runs. The remainder of item 13 includes unreconciled sample controls and supported actions outside the harness. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**System power status and gateway cancellation (2026-12-10).** Chromium verified the power display under controlled healthy and failed reads, and cancelled all three real loopback gateway gates without a follow-up transition. Keep item 13 open for the remaining controls. Native service transitions remain part of the separate qualification. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Plugins catalog and controls (2026-12-10).** The default catalog keeps the latest search after delayed success and failure responses. Eight stock browser checks passed at desktop and mobile widths, and the ninth passed in a separate bundled-plugin toggle fixture with catalog read-back. Keep item 13 open for the remaining dashboard families. Item 22 still needs approved OAuth and the frozen Media Studio pin disposition. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Terminal model profile selection (2026-12-10).** The remaining Models audit skip now has browser, API and file evidence. The active profile reapplied successfully, and confirmed switches survived reload. Continue the other item 13 controls. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Models analytics period order (2026-12-10).** The latest period owns the displayed totals and error state. A seeded browser audit verified seven controls, including opening the model assignment menu and restoring focus on Escape. Active-profile reapply needs a fixture with an active terminal profile. Continue the other item 13 controls. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Profiles controls (2026-12-10).** All five profile audit checks passed with a disposable home and explicitly enabled fixture mutations. The default audit exercises four controls and skips create/delete. Continue the other item 13 controls. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**MCP dashboard controls (2026-12-10).** Discovery, approval settlement, enable and disable, delete cancellation and catalog disclosure have browser evidence from a disposable loopback fixture. Continue the other item 13 controls. Remote MCP authentication remains open under item 25. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Sessions source filter, import and restore (2026-12-10).** The source and file-picker selectors now pass. The archived restore, successful imports and duplicate-ID behavior have separate browser and SQLite evidence from disposable records. Continue the other item 13 control families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Sessions export, rename and pagination (2026-12-10).** Downloaded transcript JSON, cancelled rename, and the next and previous page controls now have stronger audit assertions. The 25-session fixture has desktop and mobile read-back evidence. Continue the other item 13 control families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Files control audit (2026-12-10).** The browser audit now handles registered and unregistered projects. Both produced three passes and the expected Path policy gate. The approved-root fixture has keyboard and touch navigation, refresh, approval, and exact binary read-back. Continue the other item 13 control families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config control audit (2026-12-10).** Scoped reset, JSON export and timezone selection have browser and independent config read-back. The audit verifies the unchanged Save action and all six Config controls pass. Continue the remaining item 13 control families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Sakuga input accessibility (2026-12-10).** The duplicate textbox roles found during the Keys audit are fixed in the shared input wrapper. The isolated production build has desktop and touch evidence for Keys and Logs. Continue the other item 13 control families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Sakuga button accessibility (2026-12-10).** The duplicate roles observed during the Keys audit are fixed in the shared button wrapper. Keys and Logs have keyboard or touch and accessible-name evidence from the isolated production build. Continue the other item 13 control families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Keys Clear read-back (2026-12-10).** The remaining Keys skip from the December 9 Keys and Logs replay has browser, HTTP and disk evidence. The custom key action wrapper exposes duplicate button roles, which the browser audit narrowed to the actual button in the selected row. Continue the other item 13 control families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Installed Linux sustained resource check (2026-12-09).** The installed dashboard wheel has six measured load bursts, database integrity and checkpoint evidence, and exact read-back after listener restart. Item 30 still needs native macOS and Windows qualification, including the direct historical Windows upgrade over a running gateway. Hosted CI is deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Installed Linux dashboard wheel (2026-12-09).** The Linux dashboard-enabled wheel has clean-install, HTTP and Chromium evidence. Item 30 still needs native macOS and Windows qualification, including the historical Windows transition over a running gateway, and sustained resource checks. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Installed Linux upgrade, rollback and history load (2026-12-09).** The latest Linux wheel upgrade, rollback, re-upgrade, malformed-wheel refusal, history concurrency and database-size samples have installed evidence. The checks used API-only wheels in a disposable home. Item 30 still needs native macOS and Windows qualification, including the direct historical Windows transition over a running gateway, plus any dashboard-enabled and sustained release checks that the Linux API probe did not exercise. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Six open checklist items (2026-12-09).** Items 13 and 30 still have local work. For item 13, reconcile the remaining control skips and cover untested actions with independent read-back. For item 30, finish historical installed update and rollback, remaining load and disk measurements, and native macOS and Windows qualification. Items 15, 18, 22 and 25 still need a configured vault, real channel and paired-device fixtures plus the service lifecycle, approved OAuth and a Media Studio pin decision, or approved provider and remote MCP access, respectively. Hosted CI and Qubit Office stay deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Workspace reads (2026-12-09).** Workspace file and run reads have two-profile browser and HTTP evidence. The legacy done fixture still normalizes to unknown at the source. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Computer navigation and profile scope (2026-12-09).** Agent Computer route history, profile-scoped file previews and canvas draft preservation have browser evidence. A live agent browser turn, a connected PiP surface and physical desktop execution still need verification. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Computer Browser status (2026-12-08).** Browser connectivity, refresh recovery and the Chat shortcut have local Chromium evidence. Opening a website through an agent turn, a connected PiP surface and physical desktop control still need verification. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Computer desktop actions (2026-12-08).** Presentation approval and descriptor persistence, refresh recovery, and the unattached PiP refusal have browser evidence. An attached PiP surface and physical desktop execution still need verification. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Computer Files (2026-12-08).** The Files panel has approval, navigation and native canvas-host read-back evidence. Browser and physical desktop controls still require verification. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Cards delegation (2026-12-08).** Delegation has browser and canonical transcript evidence in a disposable default profile. Live provider inference and named-profile delegation remain unverified. Item 13 remains open for other dashboard controls. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Cards Apps and navigation (2026-12-08).** Desktop and narrow browser checks cover both shortcuts, search, panel history, keyboard focus and the roster retry. Mail and Calendar had no verified standalone destinations in this panel. The Computer and Files destination controls have independent scope. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Cards Goals and Notifications (2026-12-08).** Goal reads, watch controls and receipt rendering have browser and independent-store evidence. The watch fixture queued a check. External execution and delivery remain unverified, and older SQLite watches have no automatic migration. Continue the item 13 control inventory. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Cards Ideas (2026-12-08).** Edit, accept and dismiss have approval and persistence evidence. The Ideas browser run used a stub worker launcher. Goals and Notifications have separate evidence above. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Cards activity and rich card reads (2026-12-08).** Agent Cards Activity and Rich card reads have browser evidence for the filter, selected-task refresh, missing card and recovery. The separate Ideas, Goals and Notifications controls remain for item 13. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Nodes local status and dispatch results (2026-12-08).** Nodes has local status dispatch evidence with result read-back, keyboard cancellation and refusal. The browser fixture used the local read path. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Nodes rename and registry consistency (2026-12-08).** Nodes now has rename evidence for cancellation, invalid input, exact approval replay and a successful replacement in the same registry. A focused test also covered a status operation that completed after rename. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Nodes enrollment, capabilities and removal (2026-12-08).** Nodes has browser evidence for enrollment, describe, capability refresh and removal. The fixture did not connect to endpoints or dispatch work. Rename and other dashboard actions remain for item 13. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Talk dashboard mode, transcript and audio (2026-12-08).** Talk has browser evidence for mode ordering, steer, transcript append, invalid tool arguments, broker refusal and audio player handling. The audio provider supplied a deterministic fixture. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Scheduler Media speech and power (2026-12-08).** Scheduler Media has browser acceptance evidence for speech preferences, custom profiles and power refresh. The fixture covered saved settings and status. Physical audio remains outside this check, and item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Scheduler Media Cron toggle (2026-12-08).** Scheduler Media has profile-scoped pause and resume evidence with exact approval replay, decline and unknown-ID feedback. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Background Tasks filter and lookup (2026-12-08).** Background Tasks has filter and lookup read-back evidence, including stale response handling, current failure and retry, and a missing record. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Scheduler Media and Background Tasks outcomes (2026-12-08).** Scheduler Media and Background Tasks now have browser evidence for task outcomes, with SQLite and HTTP transcript read-back and exact approval replay on Background Tasks. The reply used a deterministic fixture. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Task Inbox action read-back (2026-12-08).** Task Inbox has independent read-back evidence for Ideas dismissal and acceptance, active-session cancellation and transcript retry. The browser fixture used a worker launch stub and a deterministic local reply. Item 13 remains open for other dashboard actions. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Checkpoint and worktree prune keyboard controls (2026-12-08).** Checkpoints and Worktrees now have keyboard cancellation and confirmed prune evidence with independent file, Git and HTTP reads. The next uncovered family is Task Inbox, including separate read-back of Ideas and task controls. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Taskflows keyboard and action read-back (2026-12-08).** Chromium verified keyboard cancel, hook state persistence and a selected-job manual trigger. The trigger proof covers queueing for the next scheduler tick. Item 13 still needs the remaining route and action audit. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Worktrees and Taskflows refresh ordering (2026-12-08).** Worktrees and Taskflows ignore superseded reads and errors. The evidence covers delayed worktree, job and hook responses and four controlled Chromium races. Item 13 still needs the remaining route and action audit. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Checkpoint journal refresh ordering (2026-12-08).** The newest refresh owns the journal, total bytes, and load error. Disposable Chromium and delayed-response unit tests passed. Continue the remaining item 13 dashboard families. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**System checkpoint prune confirmation (2026-12-07).** Cancel and exact approval replay passed in a disposable browser with independent checkpoint read-back. The live System and Session Ops bundles match the tested build. Item 13 still needs the remaining route and action audit. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Frozen source audit (2026-12-07).** Use `--upstream` to point the audit at the pinned Git checkout when it lives outside the default directories. A fresh read found four short test files and zero missing production symbols. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Session Ops picker recovery (2026-12-07).** Refresh preserves the last list on error and ignores older snapshots. A disposable browser check recovered from HTTP 503 with separate HTTP read-back. Item 13 remains open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Session Ops draft scope (2026-12-07).** The goal and rewind drafts now clear when switching to another session. The disposable Chromium run and transcript read-back are recorded. Item 13 still needs the remaining route and action audit. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Approvals poll and settlement feedback (2026-12-07).** Older snapshots cannot replace newer rows, and settlement errors survive refresh. A Chromium fixture verified both cases on the served plugin. Item 15 still needs live external-vault evidence. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Keys replacement revisions across refresh (2026-12-07).** A draft retains its opening revision even when the roster has refreshed. Chromium verified the conflict and a new save after reopening. Item 15 still needs live external-vault evidence. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Keys custom drafts and recovery refresh (2026-12-07).** A failed save read-back triggers recovery without dropping a separate draft. The named-profile fixture verified the first-save collision response. Item 15 still needs live external-vault evidence. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config import and draft preservation (2026-12-06).** Chromium verified separate import and Save approvals, with the remaining edits held in the form until explicitly saved. Item 15 still needs live external-vault evidence. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Profile SOUL and model drafts (2026-12-06).** The editor now preserves a newer draft after a delayed read or save. Ordinary writes, separate reads and the earlier description scenarios passed in Chromium with fixture responses. Remaining dashboard actions and profile lifecycle checks are tracked under items 13 and 19. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Profile description drafts (2026-12-06).** The description card and editor now handle late save and generation results independently. Chromium covered both races and a normal save with a fixture. Remaining dashboard actions and profile lifecycle checks are still tracked under items 13 and 19. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Agent Workspace refresh and run lookup (2026-12-06).** Late preview and lookup results are ignored. The live bundle passed Chromium with controlled workspace responses. Item 13 still needs remaining route and action behavior checks. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Legacy route trailing slash (2026-12-06).** Local HTTP verified the same destinations and query context for HTML links with an extra trailing slash. Item 13 still needs the remaining route and action behavior checks. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Dashboard route registration (2026-12-06).** The fixed browser route table now has a server registration check. Live HTTP and Chromium covered the added routes and sampled direct navigation. Item 13 still needs remaining route behavior and action verification. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Old dashboard HTML links (2026-12-06).** The live browser verified Models and Config direct links, Back, reload, query and fragment retention. Item 13 still needs wider route and action behavior checks. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Dashboard alias queries (2026-12-06).** Live HTTP verified the nine public aliases, their HTML and trailing-slash spellings, and unchanged query parameters. Item 13 still needs the remaining route and action behavior checks. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Workspace rollback after rapid edits (2026-12-06).** A disposable registry kept five distinct snapshots and restored two independently selected revisions. Item 19 remains open for broader profile, agent and Operations acceptance. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Workspace registry concurrency (2026-12-06).** Separate local writers and CLI read-back verified concurrent project creation, rename and folder registration. Broader profile, agent and Operations acceptance remains open for item 19. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Hermes MCP credential rotation (2026-12-06).** Current local evidence covers revoked credentials, replacement read-back on cold start and sibling isolation. Item 25 still needs approved external provider and MCP test destinations. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Plugin update recovery (2026-12-06).** Catalog-managed and custom Git updates now have current local HTTP evidence for failed publication, recovery with a fresh approval and independent revision read-back. Item 22 still needs approved OAuth and external pin verification. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Curated plugin failures (2026-12-06).** The catalog now reports a missing source directory against its exact curated revision, including when independent writers record failures together. Item 22 still needs approved OAuth and external pin verification. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config approval execution records (2026-12-06).** Local HTTP checks covered simultaneous form and banner confirmation, separate execution records and refusal when the file is unavailable. Item 15 still needs live external-vault evidence. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Competing Config approval responses (2026-12-06).** Confirm and Cancel now keep one durable response between dashboard processes. The named-profile fixture covered both response orders and independent disk read-back. Item 15 still needs its remaining Config, Keys and Approvals acceptance. Hosted CI remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config approval recovery (2026-12-06).** The interrupted-write case now preserves the next staged approval across a restart. Item 15 remains open for its remaining Config, Keys and Approvals acceptance. Hosted CI is deferred per owner direction. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Release qualification cadence (2026-12-06).** Continue local checklist work and defer hosted CI until the checklist is complete, per owner direction. The current Linux wheel passed the named-profile install rehearsal and a separate installed device-token lifecycle probe. Item 30 still requires the remaining release and real upgrade checks. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Qubit Office standalone repo started (2026-12-03).** Public
`cgraph-dev/Qubit-Office` (commit `bd00f2c`) is the full Habblaud baseline at
`4ccce2537472`; CI is green. Next: Phase 1 configurable port + `/health` + `backend`
switch; Phase 2 Qubit adapter v1 (status/tower/stream/business reads, server-to-server
token); Phase 3 rebrand; Phase 4 dashboard launcher and retirement of the embedded
`/qubit-office` nav/route. The live Office page is unchanged until those phases pass.
Phase 1 is done at `338ed34` (configurable port, `/health`, backend switch; `qubit` mode is an
empty shell with a typed not-configured state). Next: Phase 2 Qubit adapter v1
(status/tower/stream/business reads, server-to-server token), then rebrand and launcher.

# OPEN_THREADS.md — durable handoff ledger

**Continuation checklist reaches 24 of 30 (2026-12-07).** Item 19 has evidence for the core profile, workspace, board, agent, Operations and Achievements paths. The current pass includes nested board controls, exact approval IDs, independent read-back and 133 focused checks. Qubit Office remains deferred. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

| Item | Acceptance still due |
|---|---|
| 13 | Worktrees and Session Ops have browser and independent read-back evidence, including compaction, branch switching, checkpoint restore and companions with deterministic model responses. Continue the other dashboard families and remaining fixture-dependent skips. |
| 15 | Run against an approved real external vault. The dashboard and CLI verified persistence for all 853 editable Config fields in two profiles. Credential read, rotation and masking have fixture evidence. The installed 1Password CLI reported zero configured accounts. |
| 18 | Use an explicit channel send and receive target and a physical paired device. Complete the real service lifecycle acceptance for shared and dedicated ownership. |
| 22 | Run OAuth with an approved test provider or account and resolve the frozen Media Studio pin disposition. The other four curated pins and their plugin manifests resolve. |
| 25 | Run approved real Hermes-compatible provider calls and authenticate to an approved remote MCP endpoint. Local checks already exercise provider calls, PKCE, revocation and replacement credentials. |
| 30 | Installed Linux has upgrade, rollback, dashboard wheel, and sustained workload evidence. Complete native macOS and Windows qualification, including the historical Windows service handoff. Hosted CI is deferred. |

**Device token concurrency (2026-12-06).** The disposable multi-process check covered concurrent issuance and rotation, redacted read-back and retained scope. Item 18 still needs explicit external channel targets and a physical paired-device run. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Webhooks history recovery (2026-12-06).** Browser coverage now includes an unreadable receipt log and reload after recovery. Keep item 18 open for the combined checklist acceptance, including real channel targets and physical device checks. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Historical Windows transition and remaining route parity (2026-12-03).** The combined current-install matrix passed 43 tests. The historical installer lives in a separate repository and needs a supported transition from that layout. The pinned source's database has passed the safe Linux import and rollback. Continue the compatibility routes that are still missing and broader behavioral acceptance. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Native release follow-up (2026-12-03).** The focused Windows Git execution, strict crash, checkout custody, and holder checks passed. Release coverage still requires the direct historical Windows upgrade over a running gateway, the exact-head combined matrix, and the remaining cross-platform delivery checks. The verified Git staging journey began with a fresh install. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Native Git private copies and marker PID (2026-12-03).** Read back the executable access and filtered-token process result on the private-copy stage. Read back the exact marker PID in the strict crash shard after the checkout lock change. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows bootstrap Git permissions (2026-12-03).** Recheck the standard-user Git assertion on the updated bootstrap. Checkout lock contention is still running. All assertions in the focused strict crash and holder shards passed. [Git permissions rerun](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47084632834) · [Checkout lock run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47079476586)

**Focused native Windows checks (2026-12-03).** Read back checkout lock contention, PortableGit staging permissions and PM process reporting in their focused hosted runs. Retain the separate Windows gateway-survival case that stopped at clone setup, the strict crash rerun and the historical Windows transition. [Checkout run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47079476586) · [Tools run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47079482516) · [PM holder run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47078336276)

**Windows crash completion follow-up (2026-12-03).** The earlier strict crash run passed all six checks. The later crash shard failed its final marker liveness check when a process was still present and the marker was absent. Verify the correlated completion rule and live delegate in the next strict run. [Later job](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47066153105/job/144124300711) · [Strict rerun](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47077687543)

**Windows venv holder native read-back (2026-12-03).** Verify the three Git and holder checks on the strict focused run. Continue the separate managed Git permissions job and historical Windows transition. The previous five gateway recovery failures are resolved in the hosted rerun. [Holder run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47075034050) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Historical state transition (2026-12-03).** The exact historical runtime database passed the safe Linux import, repeat and rollback journey. The separate historical Windows job still needs the old running gateway and its installer and update path, including a non-elevated read-back. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Pinned reference coverage (2026-12-03).** A disposable server from the exact reference pin supports side-by-side authenticated HTTP checks. Continue with route and action behavior and account for the reference's surface policy. The Graft index is refreshed and its installed file-size ceiling still excludes the large compatibility module. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Native gateway and managed Git access (2026-12-03).** The strict crash shard passed all six checks. The older general-0 shard repeated three failures. Read the updated general-0 ACL diagnostic and the updated general-1 gateway recovery result on their own revisions. The historical Windows migration and whole release gate remain open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Clean dashboard release follow-up (2026-12-03).** The disposable dashboard write checks cover MCP, Cron, Webhooks, hooks, Profiles and custom endpoints. Continue route and integration acceptance beyond those fixtures. The Sessions browser measurement covers startup transfer cost after the Office change. Sustained disk growth and the remaining native Windows assertions still need evidence. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Dashboard audit and Windows pause follow-up (2026-12-03).** The pinned reference source inventory is available in a disposable checkout. Continue route actions with fixtures and independent state read-back. Recheck the gateway shard with its nested runtime driver and the strict orphan marker result. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Release load and historical fixture follow-up (2026-12-03).** The long-history HTTP run covers ordered pagination, concurrent reads and writes, and local latency and memory measurements. Browser rendering and sustained disk growth remain open. The upstream Windows fixture needs an actual migration journey from its original install layout to Qubit. The present historical shard assumes the fixture is part of the Qubit checkout. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Targeted native crash and tool access checks (2026-12-03).** Use the dedicated Windows crash dispatch to verify all six assertions on the current revision. The standard-user Git diagnostics need the general-0 shard. Full-matrix evidence and the historical fixture remain open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows strict orphan marker read-back (2026-12-03).** Check the native crash job for all six assertions, including marker liveness while the child runs and cleanup after it exits. Check the standard-user Git diagnostics separately. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows orphan marker and tool access (2026-12-03).** The Desktop handoff child needs to keep the update marker live after its parent dies. Retest the native standard-user ACL case with the before-and-after evidence. The historical Windows fixture still requires its pinned revision. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows general-0 native follow-up (2026-12-03).** Recheck the checkout receipt and damaged-checkout diagnostics on the corrected revision. Inspect the standard-user denial for the staged Git executable. The ongoing crash and gateway run started from an earlier revision. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Release platform follow-up (2026-12-03).** The native macOS wheel install and dashboard probe passed. The artifact check covers the wheel and its installed runtime, with LaunchAgent dry-run evidence in the separate CI job. Continue Windows crash and gateway custody verification, historical fixture recovery, and the remaining cross-platform release checks. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows crash read-back after native progress (2026-12-03).** The next native run must check the recovered turn after each interrupted Git write and both Desktop handoff cases. The new Windows job uses the same hosted-runner gateway setting as standard Windows CI. Recheck the gateway custody shard on the new revision. macOS core dry-run and release-path checks passed on macOS 15 ARM64. Native full installation remains a separate release requirement. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Platform acceptance read-back (2026-12-03).** Confirm the macOS 15 installer assertions with the fresh-runtime fixtures. The currently running Windows install and update job predates the gateway custody correction. Use the subsequent Windows run to read back the five prior gateway recovery failures. The Linux replays establish the checkout mismatch, with the full native failure causes still under review. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**macOS hosted read-back (2026-12-03).** Re-run the opt-in core installer and LaunchAgent job on macOS 15 ARM64. The earlier attempt was cancelled by the runner service. The local checks use dry runs and fixture services, so they do not establish a native install or any voice support. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows Desktop handoff and TUI marker read-back (2026-12-03).** Check the native handoff and orphan cases after the PowerShell resolver repair. Check the TUI ownership marker alongside the Office filename fix and Git recovery cases. The earlier runner reported a dirty marker without recording its bytes. The local recreation demonstrates one mechanism and the new attribute covers that mechanism. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows checkout filename read-back (2026-12-03).** Retest the dirty-checkout cases after the Office timeline filename collision fix. If the TUI product marker still appears dirty, inspect its tracked bytes and installer writes independently. The native desktop handoff cases remain open. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows nested checkout crash recovery (2026-12-03).** The missing-constants case and both bootstrap recovery paths pass with real Git on Linux. Check the next native Windows crash and interrupted-pull jobs for a runnable, clean checkout. Prior dirty-file and desktop handoff failures also require native read-back. [Windows crash job](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47036423451/job/144013645148) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows interrupted-update follow-up (2026-12-03).** The normal install, update and following turn passed on hosted Windows. The interrupted-pull case still reports an unexpected dirty checkout. The installer now pins line endings before clone writes files. Recheck native interrupted-update outcomes and distinguish crash recovery from the two desktop handoff cases. [Windows run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47036423451) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Nested updater cleanup follow-up (2026-12-03).** Line-ending-only changes now clear from the owning Git checkout, including frontend paths outside the runtime directory. Continue the hosted managed Git and cleanup results. The cause of the prior Windows dirty-file reports still needs native evidence. [Windows run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47036423451) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows update after first-launch recovery (2026-12-03).** The shorter profile resolved the observed DLL startup failure in the fresh-install journey. Managed Git lookup now resolves the owning checkout. Wait for the next Windows run to establish whether update fetch now works. Historical and separate gateway recovery cases stay open. [Windows run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47015612660) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows crash read-back and extension stamp (2026-12-03).** The nested runtime target repair let the crash shard install and begin updating. Its first case stopped when Windows service enumeration failed. Evaluate the shorter-profile rerun before deciding whether the same product failure remains. The packaged extension build metadata now verifies in Chromium. Automatic pairing remains open. [Windows job](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47015232907/job/143942938109) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows normal profile depth follow-up (2026-12-03).** The production launcher hit a Windows DLL path-length error inside pytest’s disposable home. The hosted fixture now uses the profile depth of a typical Windows install. Continue with the hosted first-turn, update and recovery outcomes before attributing remaining failures to the product. [Pre-fix Windows run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47004503678) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows follow-up after the launcher repair (2026-12-03).** The hosted matrix still reports update, first-turn, gateway recovery and historical source failures. The nested runtime path blockers were repaired and replayed locally. Continue with the new hosted matrix. The Linux wheel now starts Browser Companion from a clean dependency install. Automatic extension pairing is still open. [Windows run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/47004503678) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows launcher and extension pairing follow-up (2026-12-03).** Continue hosted Windows acceptance on the launcher repair and retain the separate historical source blocker. The installed gateway supports the verified manual browser API-key connection. Automatic extension pairing is absent from both its capability response and routes, so it remains open. [Windows job](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/46998098420/job/143882911900) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Gateway packaging and Windows crash follow-up (2026-12-03).** Installed browser API-key connection passed after adding the gateway HTTP dependency in the disposable environment. Continue scoped pairing codes and the one-step gateway setup. The Windows crash job published six blocked crash cases and a failed install manifest. The test now exposes the underlying install error, which still needs a fresh hosted result. [Windows job](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/46998098420/job/143882911383) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Installed Browser Extension follow-up (2026-12-03).** Chromium opened the wheel-installed extension and its onboarding screen after the canvas fix. Missing extension build metadata and refused local gateway probes remained in the unpaired fixture. Continue with a paired disposable gateway and verify a release-stamped extension. The four general and crash Windows shards were still running at read-back. [Installed artifact evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Continuation count and Windows run follow-up (2026-12-03).** Use the numbered audit for the current twenty-one completed and nine open rows. The historical Windows shard stopped at fixture setup because its pinned commit was absent. Its eleven cases reached no install or update assertion. Continue the other four shards and recover the exact historical upgrade fixture or define a Qubit-native one with its own acceptance scope. [Windows job](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/46998098420/job/143882911942) · [Numbered audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Windows acceptance follow-up (2026-12-03).** Five independent hosted shards replaced the serial install/update job after forty recent runs ended as cancelled. Continue with the per-shard results. The historical gateway test needs a usable historical source that matches its upgrade contract. The original pin exists upstream, while both Qubit commit lookups report no match. [Windows run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/46998098420) · [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Release platform follow-up (2026-12-03).** Shared frontend lockfile installation passed the clean Linux dashboard build. The macOS manual job was cancelled before its first step. The dedicated Windows install/update runtime reached pytest and was cancelled before its crash-cell manifest check. The standard Windows CI and Linux artifact qualification passed on the preceding revision. Continue the platform install/update evidence and remaining release checks. [macOS run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/46876504972) · [Windows install/update run](https://github.com/cgraph-dev/Qubit-AIO/actions/runs/46867606501) · [Release evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Hermes live provider follow-up (2026-12-02).** Hermes-style Streamable HTTP authentication passed for a configured bearer and shared OAuth with PKCE. Both historical xAI provider modules passed authenticated HTTP against a synthetic endpoint. The row still needs a call to an approved external provider test destination with a defined credential scope. [Hermes authentication evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Hermes provider and MCP follow-up (2026-12-02).** The pinned Python plugin lifecycle, Markdown read-back and xAI web provider imports passed. Continue with a real provider call against an approved test destination and with Hermes-specific remote MCP authentication. [Hermes evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw continuation row closed (2026-12-02).** The verified host supports explicitly selected tool-only JavaScript packages with Node and bubblewrap on Linux. Broader SDK capabilities and full-feature cross-platform Nix builds remain outside this fixture evidence. Continue remaining Hermes and release checks. [OpenClaw host evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Nix OpenClaw follow-up (2026-12-02).** The minimal x86-64 Linux Nix package and isolated importer passed in the official Nix container. The full feature and cross-platform Nix matrix and Qubit-managed JavaScript host remain open. [Nix build evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw JavaScript follow-up (2026-12-02).** The Qubit broker reached a native SDK tool through an explicitly configured fixture relay. Continue the Qubit-managed JavaScript host and full Nix build. The fixture relay establishes the execution boundary and remains outside the shipped product. [Brokered invocation evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw OAuth follow-up (2026-12-02).** Interactive shared OAuth passed against a loopback provider, including browser decline, approval and cold token reuse. Review the OpenClaw JavaScript execution boundary inside Qubit and verify the full Nix build on a Nix runner. A third-party OAuth provider, if used, still needs an approved test account. [OAuth evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw packaged importer follow-up (2026-12-01).** The wheel passed in managed Python 3.14.9 from outside the checkout. The sealed layout passed after setuptools staged the reader and catalog next to the runtime. Continue a full Nix build on a Nix runner, JavaScript execution inside Qubit, and interactive OAuth authorization with an approved test provider. [Packaging evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw probe-alias follow-up (2026-12-01).** The importer preserves source order for colliding server prefixes. Older imports with colliding server names need a fresh migration to capture the original assignment. Continue JavaScript execution inside Qubit, interactive OAuth authorization, and installed packaging with the host isolated. The live gateway still had one active agent at verification. [Alias evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw tool filter follow-up (2026-12-01).** Raw-name filters now have live transport and disk snapshot evidence. Lazy startup drops ambiguous normalized tool names, and a refresh that filters out every tool clears the earlier snapshot. Continue decorated probe aliases and their collision rules, native JavaScript execution inside Qubit, interactive OAuth, and the packaged host-mode check. The live gateway still has one active agent and will load the change at its next restart. [Filter evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw host-mode follow-up (2026-12-01).** The bundled OpenClaw migration commands passed preview, confirmed apply and restore with host mode enabled. The installed catalog pin and profile selection gate the parser. Other catalog importer families and sync still require their existing runtime. Continue Qubit-side JavaScript execution, interactive OAuth authorization, transport-specific filters, and packaged host-mode verification where optional skills ship separately. [Host-mode evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw authenticated fixture follow-up (2026-11-30).** The native JavaScript SDK baseline and Qubit's migrated mTLS and shared OAuth access passed on loopback. Continue the host-isolated importer CLI, the Qubit-side JavaScript execution boundary, OAuth authorization and token issuance with an approved test provider, and transport-specific permission conformance. The OpenClaw checklist row stays open. [OpenClaw runtime evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenClaw importer follow-up (2026-11-30).** The cold install, named pin check, source detection, and disposable migration and restore passed. Host mode still leaves the catalog importer's CLI commands unavailable. Continue native JavaScript SDK invocation, transport and permission conformance, and approved OAuth and mTLS handshakes. The checklist row stays open. [OpenClaw evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Portable Agent Plugins row closed (2026-11-30).** The isolated Git-pinned fixture passed the full stdio lifecycle and an independent Streamable HTTP tool call. The portable manifest policy fix is on main. The live gateway reported two active agents and will load the fix at its next restart. Continue remaining Hermes, OpenClaw, and release checks. [Portable gateway evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**PicoClaw compatibility row closed (2026-11-30).** The Qubit preview and pinned native runtime boundaries have separate fixture evidence. The preview reports configured visibility and leaves execution to the owning runtime. Native hook changes were exercised across fresh isolated processes. Continue the portable plugin and remaining ecosystem checks. [PicoClaw audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenJarvis compatibility row closed (2026-11-30).** The disposable metadata and redaction matrix passed for the packaged launcher, the native launcher, and the module. The pinned standalone command remains a separate runtime contract. Native Python registration and automatic pipeline execution remain outside the preview surface. Continue with PicoClaw and the other CLI ecosystem rows. [OpenJarvis evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Webhook delivery approval follow-up (2026-11-30).** A destination edit now requires fresh confirmation for pending Test and Retry actions. The authenticated disposable receiver saw two signed requests across the initial failure and the newly approved retry. Six deployed route reads passed after VoiceBridge recovered. External account checks and physical device enrollment remain open. [Webhook approval evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Pinned test follow-up (2026-11-30).** The fresh-install login-shell lookup passed the isolated home-reset regression. The remaining pinned inventory rows represent local behavior differences introduced in `500824609`. The local tests verify arrival-order steering and a bounded extra probe for memory recovery. The full fresh-install cases and current release matrix remain open. [Shell and pinned test evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Pinned updater follow-up (2026-11-30).** The shared upstream-remote hint is restored and the regenerated pin inventory reports zero missing production definitions. Three test definitions remain. Continue the broader CLI and release verification using the matching release artifact. [Updater evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**CLI argument and profile follow-up (2026-11-30).** Both bridge launchers passed literal config reads, nested MCP profile selection and trailing Skills profile selection. Native stdio discovery and independent YAML reads confirmed exact child arguments and profile scope. Continue the remaining CLI families and degraded-input cases. The CLI checklist row stays open. [CLI argument and profile evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Expanded CLI audit started (2026-11-30).** The bridge and managed launchers agreed on scoped configuration and Markdown. The selected MCP registry alone changed after approval, and a disposable stdio tool confirmed timeout and interrupt cleanup. Continue the remaining CLI families and flag combinations. External OAuth, Media Studio access, live Obsidian and the gateway restart remain open. [CLI profile and MCP evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**External integration checks (2026-11-30).** GitHub confirmed four curated pins and the pinned Obsidian fixture files. Media Studio returned 404 for its repository and commit. Continue after access to that source, an approved OAuth account, and an active live Obsidian plugin and vault are available. The dashboard plugin update revision recorded twenty successful GitHub checks and one skipped macOS check. [Catalog and pin evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Plugin fixture lifecycle verified (2026-11-30).** The dashboard update and rollback cases now pass with a synthetic catalog and local Git origin, including independent native plugin invocation. Continue approved external OAuth and catalog pin verification. GitHub checks on the update commit are running. The messaging gateway still has an active agent. [Dashboard plugin update evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Plugin and Markdown skill lifecycle progress (2026-11-30).** Named editor isolation, public CLI Markdown, pinned clean install and activation controls passed in disposable fixtures. The pinned source index file comparison was skipped because the JSON file is absent in this checkout. The native update and rollback paths passed focused transaction checks. Continue the dashboard versioned update and rollback path and approved external OAuth. The previous frontend CI job passed on the corrected tests. [Plugin and Markdown skill evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named-profile MCP fixture row complete (2026-11-30).** The authenticated listener and native SDK fixture covered approval scope, mirror drift, live schema changes and cached tool availability. Runtime-write failure rollback passed in focused tests. The prior frontend CI failure came from stale Cron decline mocks, now corrected and passing locally. Continue the plugin and Markdown skill lifecycle. Approved external MCP calls, the gateway restart while it holds an active agent, and the current release matrix remain open. [Named-profile MCP evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**MCP and Toolsets fixture lifecycle complete (2026-11-30).** Native transports and authenticated dashboard registry operations have fixture evidence. Toolset approvals now update native configuration, including the selected profile. Earlier bridge-only records remain on disk and have no effect on native catalog entries. Continue named-profile MCP credential ownership, mirror failure recovery, discovery schema changes, and resources, prompts and filters. External MCP calls still need an approved endpoint. [MCP lifecycle and Toolsets evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**MCP streaming transport audit (2026-11-30).** Stateless, stateful and authenticated dashboard reply checks passed with a multiline SSE fixture and observed cleanup. The legacy-SSE fallback unit tests passed. Continue the wider MCP lifecycle and transport checks. The live OpenViking configuration already selects the verified JSON extraction mode. Obsidian remains unavailable on the live dashboard. [MCP streaming and live memory checks](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenViking Studio and model extraction (2026-11-30).** Browser resource upload and edit reached the configured OpenViking server, and CLI read-back matched. Model-based extraction, disk persistence and fresh agent recall passed with JSON mode in a disposable workspace. Default-mode compatibility with the tested model and live Obsidian verification remain open. The live OpenViking configuration was left as found. [OpenViking Studio and extraction evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenViking recovery verified in an isolated store (2026-11-30).** CLI and agent resource and memory checks passed, including reindex, recall, deletion, sibling scope and restart. Studio health tracked the outage and recovery. Continue external-store dashboard resource actions, model-based extraction, and live Obsidian verification. The messaging gateway remained active with one agent. [OpenViking recovery evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Memory integration progress (2026-11-29).** Obsidian note creation and refresh passed with the pinned plugin in disposable vaults. Graft passed fixture indexing, rebuild and MCP queries. Continue OpenViking writes, recall and offline recovery, and live Obsidian verification after the plugin is available. The installed Graft release skips qubit_compat.py because the file exceeds its 1 MB indexing limit. The messaging gateway still reports one active agent and its restart remains pending. [Obsidian and Graft evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Logs, Files, Reports and Analytics checklist row complete (2026-11-29).** Current disposable checks cover retained Logs, file mutations, saved report reads, and large cross-profile Analytics histories. Seventeen of thirty rows are complete. The Config row and live gateway restart remain open. [Reports and Analytics evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Files operations audited (2026-11-29).** The dashboard now shows completed uploads after a partial batch and settles declined file approvals. Continue report reads and independent Analytics totals on large histories. Config and the live gateway restart remain open. [Files audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Logs browser audit (2026-11-29).** The search and export fix passed Chromium and is deployed locally. Continue fixture file operations, report reads, and independent Analytics totals with large histories. The Config row and live gateway restart remain open. [Logs browser evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Retained Logs archives verified (2026-11-29).** The dashboard reads numbered rotations in the proper order and keeps an open snapshot stable during appends. Rotating or pruning the captured archive set expires it. Continue browser refresh and stale export verification, plus Files, Reports and Analytics. The Config row and live gateway restart remain open. [Rotated Logs evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Logs audit started (2026-11-29).** The audit covered sparse filtered history, append-safe pagination, masking, and rotation for the active log. Continue rotated archives, browser refresh and stale export checks, and the Files, Reports and Analytics items. Config fields and live-vault validation are tracked below. The live gateway restart remains pending. [Logs search and snapshot evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Context Engine Config verified (2026-11-29).** The field audit records 745 settings checked through confirmed dashboard saves and CLI reads in both profiles. Two named fixture engines and a default fixture engine were advertised only in their owning profiles and loaded by the native selector. Continue remaining Config fields and live-vault validation. The live gateway restart remains pending. [Context Engine Config evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Desktop and runtime Config fields (2026-11-29).** The audit records 744 settings checked through confirmed dashboard saves and CLI reads in both profiles. The desktop check resolved launcher options without opening Electron or testing a host keyring. Continue remaining settings and live-vault validation. The live gateway restart remains pending. [Desktop keyring and Config field evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**OpenTelemetry Config round-trip (2026-11-29).** The audit records 687 fields checked through confirmed dashboard saves and CLI reads in both profiles. The two telemetry labels also reached the exporter resource builder. Saves made with the earlier dashboard may have created nested keys and need to be entered again to apply. Continue the remaining Config fields and live-vault validation. The live gateway restart remains pending. [OpenTelemetry Config evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Runtime Config field sweep (2026-11-29).** The audit records 685 fields checked through confirmed dashboard saves and independent CLI reads in both profiles. Fix OpenTelemetry literal-dot resource attribute paths and confirm which labels the exporter owns. Continue remaining fields and live-vault validation. Apply the scheduler and turn-limit runtime changes when the live gateway is idle. [Runtime Config and turn-limit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Channel Config sweep and Cron worker limit (2026-11-29).** The audit now records 645 fields checked through confirmed saves and CLI reads in both profiles. Channel settings were checked with adapters disabled. The scheduler fallback passed in disposable profiles. Apply the scheduler change when the live gateway is idle. Continue the remaining field groups and live-vault validation. [Channel Config and Cron worker-limit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Auxiliary Config sweep (2026-11-29).** The audit now records 589 fields checked through confirmed saves and CLI reads in both profiles. The auxiliary sweep exercised settings persistence and route resolution in disposable profiles. Continue remaining field groups and live-vault validation. [Auxiliary Config evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Structured Config verified in disposable profiles (2026-11-29).** The audit now records 522 fields checked through confirmed saves and CLI reads in default and named profiles. The newest run covered structured routes and fallback lists, MoA, auxiliary model settings, and llama-server discovery ports. Continue remaining field groups and live-vault validation. [Structured Config evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config choice and list sweep expanded (2026-11-29).** The audit now has 505 distinct fields with confirmed dashboard saves and independent CLI reads in both profiles, alongside separate model, voice-shortcut and proxy-source evidence. Continue the remaining specialized and dependent fields and live-vault validation. [Config choice and list evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config scalar sweep expanded (2026-11-29).** Across three sweeps, 420 settings passed confirmed dashboard saves and independent CLI reads in both profiles, alongside the separate model and shortcut checks. Continue the remaining string, select, list, and specialized field checks plus live-vault validation. The ordinary CLI Config read still masks the recording shortcut. The audit read the exact known non-secret field with the CLI’s explicit raw option. [Config scalar sweep and shortcut evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Keys vault resolution exercised (2026-11-29).** The profile-scoped secret loader resolved an operator-mapped vault alias through a 1Password CLI fixture and authenticated a real loopback provider request. Continue the Config field sweep and live-vault account validation. [Vault resolution evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config model route fixed and sweep expanded (2026-11-29).** Default and named model saves preserve the route for same-provider changes and reflect later CLI changes. Across both sweeps, 112 additional settings have independent dashboard and CLI read-back in both profiles. Continue the remaining editable field groups and external vault resolution. [Config model and field evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config field persistence sweep started (2026-11-29).** Context-window set and reset now agree with the CLI for default and named profiles. Confirmed writes to 35 additional fields passed in each profile. Continue with the remaining editable fields and external vault resolution. [Config field evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config supervisor-managed application rechecked (2026-11-29).** The dashboard correctly targeted the disposable named standalone gateway, required confirmation, and applied its saved HTTP adapter port through a real systemd restart. Continue the broader Config field sweep and external vault resolution. [Managed restart evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Default and mixed CLI Config saves rechecked (2026-11-29).** Default dashboard overrides and named CLI set and unset passed overlapping writes against independent listeners. Continue the broader field sweep, supervisor-managed application, and external vault resolution. [Config writer evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config concurrency recheck (2026-11-29).** Two independent dashboard listeners now retain concurrent edits to the same named profile. Exact confirmation replay and CLI read-back passed. Continue the field sweep, default-listener and mixed CLI/dashboard producer concurrency, supervisor-managed application, and external vault resolution. [Config concurrency evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named gateway startup and authority row closed (2026-11-29).** Offline adoption, saved receipt replay, scoped approvals, emergency stop and reset, and the explicit transfer of old history all passed in disposable profiles. The named gateway test used local Ollama for ordinary inference and a deterministic provider response for command approvals. [Named gateway authority evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Deployed Chat and Workbench row closed (2026-11-29).** The live dashboard and owned terminal exercised local inference and recovery on a temporary named profile. The standalone test gateway initially picked up messaging adapters and failed to become ready. Passing a standalone gateway configuration with an empty platform list let the test run without any messaging adapter. Continue the separate named-profile gateway startup, approvals, stop and offline adoption row. [Deployed lifecycle evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Terminal model handoff row closed (2026-11-29).** The current source passed next-turn model adoption, context refusal, concurrent queue writes, credential scope, failover, transcript read-back and authenticated PTY reattach with two local inference endpoints. Chromium verified the repaired named voice-chat link. The broader deployed Chat and Workbench lifecycle stays open. [Terminal handoff evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Model picker rechecked (2026-11-29).** Both chat hosts, all six Models paths, scoped refresh, same-ID provider saves, failed-save recovery and provider-specific reasoning passed in disposable profiles. The terminal queue survived reload and the picker kept the active provider badge. The separate terminal handoff row still needs the owning PTY to apply the queued choice on the next eligible turn with an approved provider and verify credential scope and failover. [QAI-007 recheck evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named chat row closed (2026-11-28).** Two live local provider endpoints returned responses from distinct models in the same named conversation. This covers per-turn routing and reasoning. The separate model picker and terminal model handoff rows remain open. [Named chat provider switch audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named chat retry and load follow-up (2026-11-28).** The exact failed receipt, saved attachment and reasoning setting, retry replay, and transcript replacement passed through the named gateway. Four concurrent conversations recovered independently. Finish the distinct model and provider switch against an approved second provider and model. [Named chat retry audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named chat image and model follow-up (2026-11-28).** The disposable named gateway now has provider-level evidence for direct and delegated PNG turns, malformed image rejection, and per-turn model alias and reasoning scope. Continue with failed image retry through the original transcript and receipt, switching to a distinct model and provider, and error recovery under heavier concurrent load. [Named chat image and model audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named chat quiet turns (2026-11-28).** The relay’s keep-alive now covers pending admission and receipt calls. Two concurrent requests through the real local provider exercised completion and disconnect recovery. Continue the broader named-chat row with image turns, per-turn model and reasoning, and heavier-load verification. [Named chat quiet-stream audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Session history row closed (2026-11-28).** The final browser and store checks cover the archive recovery, rename, export and import sequence. The audit links together the earlier draft, comment, activity, destructive confirmation and isolation evidence. Continue with the other eighteen continuation rows. [Session history completion evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Sessions page browser checks (2026-11-28).** Four destructive dialogs passed cancellation and exact settlement on disposable profiles. The single-delete dialog still describes permanent deletion even though the canonical row is archived. Continue the remaining Sessions UI actions and adjust that copy to match recovery. [Sessions browser confirmation audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Session confirmation ownership (2026-11-28).** Confirmed actions rejected changes to the operation, target, profile and prune filters. Browser interaction and the remaining session-history actions still need coverage. Prune and empty cleanup retain their existing operation and filter semantics. [Session confirmation audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Session artifact ownership (2026-11-28).** Disposable HTTP and sidecar reads verified draft content and metadata, comment targeting, activity, concurrent profile isolation, and archive recovery. Continue with the UI flows and exact confirmations for destructive session maintenance. [Session artifacts audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Session portability (2026-11-28).** Authenticated export, additive import, duplicate IDs, lineage, archive and restore passed in sibling profiles. Continue against comment and draft ownership, exact destructive confirmations, and the remaining history actions. The existing route-wiring profile 404 assertion and retry TOOLSET_CONFIG_ERROR were reproduced on the previous checkout. [Session portability and archive audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Read-only named legacy history (2026-11-28).** Browser verification covered the pending named read, the saved history view, and the new conversation after copying. The source remained unchanged. Continue named sending inside Workbench and deployed named-profile inference. [Read-only legacy history audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Exact Workbench conversation handoff (2026-11-28).** A real Ollama turn proved the handoff retains the exact named session. Legacy history offers its native copy action and the authenticated copy API preserves the source. The native Chat page still shows a composer beside that legacy copy action. Continue named sending inside Workbench, legacy composer behavior, and approved deployed inference. [Exact named conversation audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Workbench named conversations (2026-11-28).** The chooser provides named history and a handoff to Qubit Chat without a shared profile switch. Chromium followed the handoff and created one profile-scoped draft. Continue with named conversation writes inside Workbench, managed profile activation, and approved deployed inference. [Workbench profile chooser audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Workbench profile ownership (2026-11-28).** Both aliases passed authenticated named list and search with a duplicate ID in the default store. The chooser still sends its target to the canonical registry in the query while the registry reads the body. The chooser can open or create a session after a successful switch. Wire the selected owner into those operations before enabling the switch. [Workbench history list audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named terminal lifecycle (2026-11-28).** The disposable native PTY passed exact resume, resize, reconnect by attach key and by fresh ticket, transcript replay, and orphan cleanup. Continue with a deployed named profile and approved provider for next-prompt credential scope, inference, and failover. [Named terminal audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Workbench named-session links (2026-11-26).** Chromium verified both aliases preserve the selected named transcript across reload without switching the shared active profile. The explicit link reads history. Continue native named Workbench conversation handling, the separate profile chooser switch defect, deployed real inference with an approved profile, and PTY lifecycle. [Workbench named-session audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Named chat and Workbench (2026-11-26).** With system Ollama active, an isolated named gateway streamed real inference, replayed a completed submission once, settled a real cancellation, and adopted an offline draft on restart. Workbench profile/switch forwarded the name only in the query while the canonical handler reads the body. The session read used the listener store even with a named profile in the query. Repair request-scoped Workbench history and verify both aliases after reload. Deployed inference still needs an approved test profile. The live registry contained only default. [Named chat and Workbench audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Kanban Goal exact-content verification (2026-11-26).** Explicit SHA-256 criteria now verify declared local file contents against runtime evidence. The browser rehearsal covered accepted and rejected bytes, and the focused tests covered a file change during judging. Continue natural-language effect verification, non-file and remote effects, and deployed task mutations. [Goal exact-content audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Kanban Goal file evidence (2026-11-26).** File tools now tie failed edit recovery to the resolved target. Browser and disk evidence covers an unrelated successful retry and a successful retry on the requested file. Exact requested contents, tool claims with no attempted effect, other kinds of effects, and deployed task mutations still need verification. [Goal file evidence audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Kanban Goal tool evidence (2026-11-26).** The known false report is blocked when the runtime sees failed attempts without a successful action. A tool outcome alone does not verify the intended effect or its relevance to the goal. False claims without tool attempts, unrelated successes, and deployed task mutations remain open. System Ollama is active again. [Goal tool evidence audit](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Kanban Goal mode real browser settlement (2026-11-26).** A successful real worker and judge verdict now has disposable Chromium, CLI, and SQLite evidence. The real judge also falsely completed an impossible task after the worker substituted a different equation and claimed nonexistent files. Replaying the original goal and report with stricter judge prompts still returned Done. Resolve the false completion and verify tool-backed evidence before closing Goal mode. Deployed judging and task mutations remain open while system Ollama is unavailable. [Real browser judge evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Kanban Goal worker deadline (2026-11-26).** The worker deadline now interrupts provider requests and recovery waits. In disposable Chromium, both cards released ownership and showed Blocked after reload. Continue with successful browser settlement from a real judge, judge timeout behavior, tool-backed evidence, and deployed mutations once system Ollama is available. [Goal worker deadline evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Browser Goal mode with local inference (2026-11-26).** The deployed Kanban bundle has disposable Chromium evidence for cancellation, approval, running feedback, replay rejection, and a Blocked card after judge timeouts. The worker transcript and native board independently confirmed one spent turn and no completion. A second card showed that one goal turn can contain many worker tool and API calls. The disposable listener was stopped during provider recovery, then the CLI reclaimed the card. Continue with bounded worker recovery, a successful real judge verdict through the browser, tool-backed evidence, and deployed task mutations once system Ollama is available. [Browser Goal mode evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Profiles, workspaces, and related controls (2026-11-25).** Disposable HTTP and CLI checks covered profile lifecycle, archive recovery, sibling isolation, and workspace selection and archive. Profile gateway ownership and the core Kanban lifecycle now have fixture evidence, including Chromium create approval and decline. Operations settlement, Agents roster refresh, and Achievements rescan and reset now have browser evidence. Workbench workspace add, rename, unregister, and reorder now have browser evidence. Transcript-driven voice reorder has confirmation, cancellation, stale-order, and CLI read-back evidence. Touch emulation verified Move up and Move down, exact approval, and reload. Kanban completion notes now have confirmed Operations, CLI, voice-transcript, and drawer read-back evidence. The card drawer, bulk toolbar, and bulk drag into Done save approved completion notes, with Chromium and CLI read-back evidence. Native parent dependencies have browser, CLI, snapshot, and transcript-driven voice evidence. Native Goal mode now saves settings and has an explicitly approved Operations, CLI and voice runner. The card drawer now starts the same approved run. The real local worker and judge now have disposable CLI and SQLite evidence. Continue live dashboard Goal mode execution, tool-evidence verification, other advanced options, broader Operations and Agents controls, and physical device checks. [Profile and workspace evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Deployed local inference (2026-11-25).** The system Ollama service is inactive and requires administrator authentication to start. A temporary loopback instance confirmed real generation and native CLI transcript persistence. Continue the deployed dashboard chat and mutation checks once the service is available and the current build is deployed. [Local inference evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**System, Gateway, Channels, Webhooks, Pairing, and Devices (2026-11-25).** Continue deployed mutation checks, delivery with approved provider accounts, and physical device enrollment. Telegram, Slack, and Discord native adapters passed against loopback stand-ins. Confirmed outbound delivery, in-process dispatch, and signed HTTP dispatch also passed with explicit fixture targets. The legacy raw-body HTTP path remains verification-only. Focused pairing and device API checks covered scope retention, typed refusals, and redaction. The read-only deployed routes, disposable supervisor cases, exact webhook approvals, signed failure and retry, and desktop and mobile webhook edits have evidence. [System and webhook evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Cron, scheduler, and task subpages (2026-11-25).** The Cron row passed at the disposable scope. Production mutations and external delivery remain tracked under live operator verification. The next dashboard row covers System, Gateway, Channels, Webhooks, Pairing, and Devices. [Cron recheck evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Dashboard data controls (2026-11-25).** The Logs, Files, Reports, and Analytics row is complete at the disposable scope. The next dashboard row covers Cron, scheduler, and task subpages. The earlier live service and operator verification remain tracked separately. [Audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Live Logs audit (2026-11-25).** Live read-only pagination and search passed. Continue control behavior and export, level and component filters, then the related Files, Reports, and Analytics workflows. The installation health follow-up is resolved on the local deployment. [Live audit evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Live source deployment (2026-11-25).** The dashboard serves the new source build and the gateway reports the replacement process. The deployed per-control sweep and approved provider calls remain open. The local service PATH now supports Graft MCP. See the later installation health follow-up above. [Live deployment evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Keys rotation and restart-dependent configuration (2026-11-25).** Loopback credential rotation, file-backed reference resolution and removal, CLI read-back, and startup policy application passed. Continue the field sweep and the supervisor-managed gateway restart. The external vault reference is stored but resolves to AUTH_MISSING because the provider resolver currently supports env and file references. [Rehearsal evidence](e2e/2026-11-22-dashboard-cli-audit-results.json)

**Config, Keys, and Approvals (2026-11-25).** Continue field-by-field coverage, Keys vault and rotation with an approved fixture provider, and gateway reload of restart-dependent settings. Config read-back, approval scope and cancellation, concurrent listener saves, and reference clearing passed in the [disposable rehearsal](e2e/2026-11-22-dashboard-cli-audit-results.json).

**Dashboard defect recheck (2026-11-25).** The seven repaired defects passed in the current source build using disposable loopback state. Re-run the deployed cases when port 8890 serves the new revision. The broader dashboard action audit still needs to capture the 404 on a fresh chat's default session and test the optional artwork pack with that pack installed. See the [recheck results](e2e/2026-11-22-dashboard-cli-audit-results.json).

**Dashboard route and control audit (2026-11-25).** The current built-in and checked-in overlay routes and sidebar destinations were reconciled with the historical inventory. Chromium verified Workbench handoffs, session reload, Back and alias query preservation in a disposable build. Remaining scope includes per-control write and read-back verification, error/retry and accessibility coverage, installed overlay behavior, and the deployed dashboard. See the [current route reconciliation](e2e/2026-11-22-dashboard-cli-audit-results.json).

**Model picker and terminal handoff (2026-11-25).** QAI-007 passed on both chat hosts and the Models aliases in disposable state. The disposable owning PTY applied the queued provider before the next prompt. It refused a low-context choice, isolated overlapping queue writes, reattached without a browser token and switched to a configured loopback fallback during an outage. Native tests covered the confirmation boundary. The deployed dashboard reports the older source revision `3d6595549`, and external provider checks need an approved provider and test profile. See the [acceptance evidence](e2e/2026-11-24-packaged-acceptance.json).

**Session history and maintenance (2026-11-24).** The disposable session-history row is complete. The deployed build reported source revision `3d6595549`. Recheck the new build on the deployed dashboard when it is updated and an approved disposable profile is available. The named activity response includes scoped events and a transcript summary. Git and media readiness remain listener-scoped. See the [acceptance evidence](e2e/2026-11-24-packaged-acceptance.json).

**Named-profile turn recovery (2026-11-24).** The owning gateway now checks the original submission receipt and can stop a detached turn. The browser preserves the unresolved submission while the tab is open, blocks another send in the same conversation, and refreshes the transcript before clearing the pending turn. Named-profile dashboard image turns passed with a disposable native-vision provider. Turn-scoped model and reasoning selections passed against two disposable loopback providers. Concurrent disposable testing covered an SSE keep-alive, a provider failure and follow-up, and completion and cancellation after separate relay disconnects. Retry of the latest settled failed turn passed in disposable text and PNG sessions. The gateway refuses to replay tool activity and checks that retained attachments are still available. The deployed dashboard still serves an older build. Verify the deployed flow with an approved disposable profile and provider. See the [disposable acceptance evidence](e2e/2026-11-24-packaged-acceptance.json).

**Named-profile dashboard approval and history transfer (2026-11-24).** The installed owner resumes an approval-blocked dashboard turn when an authenticated native viewer settles the matching prompt ID and execution generation. The dashboard now presents and settles the pending command over that owner protocol in disposable state. Verify the deployed flow and transcript refresh after a reload during a turn. The legacy history action now copies active transcript rows into a new conversation in the owning profile. The disposable source rehearsal passed a subsequent turn and same-request retry after gateway restart. The deployed build still needs an approved disposable profile and provider for the requested checks. Evidence is in the [installed acceptance results](e2e/2026-11-24-packaged-acceptance.json).

**Packaged acceptance and Workbench follow-up (2026-11-24):** The [acceptance results](e2e/2026-11-24-packaged-acceptance.json) capture the Linux release and installed HTTP evidence. Track GitHub checks and deployment of the Workbench health fix. The installed cancellation fix passed against a quiet loopback provider. Continue the installed timeout, disconnect, keep-alive and concurrency cases and the populated-state upgrade and rollback. Live inference and PTY checks require an approved disposable profile and provider endpoint. The frozen-target inventory refresh stopped because the configured upstream clone was absent.

**Qubit Office live deploy — 2026-11-14 (`main` `d72d3c611`, owner-approved):** The feature branch
`feat/qoffice-next` was merged into `main` (`55c512261`), the Office bundle and dashboard were
rebuilt, the package was reinstalled into `/home/trick/venvs/qubit-0.0.13` as `0.0.15` (code-only),
the rebuilt assets were synced into `voicebridge/_data`, and the bridge was restarted. Live `:8890`
now shows the new shell toolbar (**Command Center / Timeline / Studio**); Studio opens **21 panel
rows**, the **Rooms** builder and **6 outside zones**; `/chat` and `/qubit-office` are 200 with **0
console errors**. Rollbacks: branch `backup/pre-qoffice-deploy-20261114-201306`, static backup
`~/.cache/qubit-qoffice-deploy-20261114-201853`, Python package backup
`~/.cache/qubit-qoffice-py-20261114-202436`. Repo-wide matrix is still FAIL on pre-existing files;
owner release decision not signed; **no `VERIFIED`**.

**Phase 8 repo-wide matrix ran — release remains BLOCKED (2026-11-14, `feat/qoffice-next`):** The
canonical root suite (`qubit_runtime/scripts/run_tests_parallel.py`, `tests/`, 6 workers) ran on frozen
`864891f96` (tree `ba368148b`): **56 failing files + 1 error file**, so **no VERIFIED claim**. Triage:
the 5 branch-only failures were fixed or classified — four were caused by operator paths embedded in
my own acceptance/verifier scripts (now `$HOME`/generic), and `test_qbpv2_chat_transport.py` fails
identically on the base (10 failures, live local Ollama, ~12 min). After the fixes, **no new Office
failure remains**: all 53 remaining failing files reproduce at the base commit `47491b2e3` or are
environmental. Evidence: `evidence/phase-8/final-matrix-repo.json`. The bounded Office feature matrix
still PASSED on `e215be57c` (tree `0069d110e`). **Release blockers:** a green repo-wide matrix and the
owner release decision record. No owner signature, `VERIFIED`, `COMPLETE`, or `100%` claim.

**Qubit Office Phase 8 implementation complete — release BLOCKED on owner decision (2026-11-14, `feat/qoffice-next`, not merged):**
P8-01..P8-04 are implemented and green; P8-05 release-evidence tooling correctly returns
`READY_FOR_OWNER_DECISION`, and `scripts/acceptance/phase-8.sh` exits **2/BLOCKED** rather than
faking a release. Delivered: deterministic 100-floor/3,075-desk/1,000-agent scale fixture with
active-set caps (40/80), pathfinding/event budgets and honest `not_measured` GPU/heap fields
(P8-01); a 21-row executable OWASP ASI01–10 + MCP matrix (PKCE/audience/redirect/state/replay/
schema hash/allowlist/SSRF/sandbox/approval/A2A/kill switch; 21/21, 138 focused tests) (P8-02);
encrypted snapshot/restore/tenant-replay/kill-switch/deployment-ring drills with measured RPO/RTO
(P8-03); observability/evals + accessibility honesty + performance/device/context-loss matrices
(P8-04); and release-evidence/decision + bounded Office feature-matrix tooling (P8-05). The bounded
Office feature matrix **PASSED** on frozen `e215be57c` (tree `0069d110e`) over 59 targets; it is
explicitly **not the repo-wide matrix**. **Remaining blockers:** owner release decision record
(human), and for a `VERIFIED` verdict the repo-wide final matrix on a frozen SHA. No owner
signature was fabricated; **no `VERIFIED`/`COMPLETE`/`100%`** is claimed.

**Qubit Office Phase 7 interactions/FX/simulation accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):**
`bash scripts/acceptance/phase-7.sh` exits 0 and writes `evidence/phase-7/manifest.json`
(`status: PASS`) after accepted Phase 0–6 manifests. Five lanes: P7-01 needs/traits/relationships +
a 40-action catalog with deterministic utility selection, preconditions/cooldowns/props/rooms,
consent/mature routing and declared-only effects (18 checks, 25 tests); P7-02 consequence engine
(effects bounded, simulation effects separated from authoritative HR/legal/business receipts,
approval/consent for sensitive consequences, recovery paths, audit/dead-letter) and P7-03
mature-content policy (off by default, owner per-department opt-in, consent/age/privacy/HR checks,
fade-to-black, no real-world drug instructions, audit) (13 checks, 48 tests); P7-04 event-to-FX
schema + pure client planner (priority/cancel/replay/dedupe, reduced-motion critical cues,
disable-nonessential, typed asset fallback, no FX from empty events; 17 Python + 21 UI tests);
P7-05 outside-life/weather/seasons/social graph projection from source events only (no fake
activity, active-zone bounds, scoped social ACL; 13 checks, 30 tests); and P7-06 deterministic
simulation replay/audit with typed divergence incidents, cancel/retention and no external side
effects (14 checks, 57 tests). Two test-helper name collisions (`conftest` imports across dirs)
were fixed by moving helpers to uniquely named modules. **Measured:** gates 0–7 PASS; broad
business/office/world/UI/simulation regression **1164 passed**. **Honest limits:** mature content is
off/default-gated and was not rendered; no live canvas/FX renderer; replay divergence is digest-based
and cannot catch a semantic error shared by recorder and replayer; no full matrix, no `VERIFIED`.
Next: Phase 8 scale/security/release/recovery and final evidence.

**Qubit Office Phase 6 Character Studio/UI/world accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):**
`bash scripts/acceptance/phase-6.sh` exits 0 and writes `evidence/phase-6/manifest.json`
(`status: PASS`) after accepted Phase 0–5 manifests. Five lanes: P6-01 Character Studio adapters
(Habblaud/LimeZu character/portrait projections, 23 verifier checks, 35 UI tests); P6-02 room
builder/styles (draft→preview→validate→approve→publish/undo/rollback, 16×12 cells, paths/egress/
collision/capacity, unique department style; 29 checks, 26 UI tests); P6-03 outside-world
presentation (landmarks/lobby/elevators/weather/day-night, active-zone only) and P6-06 licence-aware
asset build + local-first sync/conflict/export/exit (provenance required, paid-art leak scan, safe
close); P6-04 a 21-panel inventory with authority/permissions/empty/error/retry/typed refusal/real
action per panel; P6-05 WCAG 2.2 AA shell wiring (skip links, focus restore, live announcements,
reduced-motion, 24px targets, reflow) plus a deterministic accessibility audit. The lead mounted a
**Studio dock** (Panel Inventory / Room Builder / Outside World) in `OfficeAppShell`; the full
Phase 6 UI suite is **199 passed**. **Measured:** gates 0–6 PASS; broad business/office/world/UI
regression **1042 passed**. **Honest limits:** axe-core is unavailable offline (no axe run claimed),
no real screen-reader/zoom/touch session, no live browser E2E; paid art was not read; the committed
game bundle was not rebuilt; no full matrix, no `VERIFIED`. Next: Phase 7 interactions/FX/simulation.

**Qubit Office Phase 5 business operations accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):**
`bash scripts/acceptance/phase-5.sh` exits 0 and writes `evidence/phase-5/manifest.json`
(`status: PASS`) after accepted Phase 0–4 manifests. Five lanes: P5-01 Etsy sandbox operations
(niche/asset ref → draft → exact-intent approval → injected sandbox publish receipt → order/
entitlement → support → refund → payout → balanced ledger/reconciliation; 24 verifier checks);
P5-02 paper/testnet trading readiness (market snapshots, strategy registry, deterministic
backtest with fees/slippage/no look-ahead, paper broker/OMS, risk veto/kill switch, double-entry
portfolio; live capital is a typed refusal without owner sign-off; 32/32 checks); P5-03 CRM/consent/
support (dedupe, suppression, single-owner leases, SLA/handoff, internal vs customer notes) and
P5-04 marketing (draft → brand/legal check → exact-payload approval → sandbox receipt, rate
limits, no fake engagement); P5-05 finance (balanced double-entry, provider idempotency, unknown →
reconcile, refunds/chargebacks/payouts) and P5-08 multi-entity books/business factory (structure-only
cloning, no inherited authority/budget/keys); P5-06 legal (versioned contracts/clauses, approval-for-
signing, obligations/renewals, jurisdiction rules) and P5-07 people/procurement/analytics (lifecycle
with immediate revocation, SoD, KPI drill-through, stale/unknown honesty). **Schema:** the 30
module-owned legal/people/metric tables were moved into the single `schema.py` v6 migration; the
modules now verify/no-op instead of owning DDL. A duplicate `test_verifier.py` basename was renamed
to keep collection deterministic. **Measured:** gates 0–5 PASS; broad business/office/world/workforce
regression **927 passed**. **Honest limits:** every external provider is injected/fake; no live
Etsy/social/payment/bank/legal/HR/tax API, signatures or money movement; Trading is paper/testnet
only; no full matrix. **Not done:** live deploy, `VERIFIED`. Next: Phase 6 Character Studio/styles/
outside-world panels.

**Qubit Office Phase 4 workforce/collaboration accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):**
`bash scripts/acceptance/phase-4.sh` exits 0 and writes `evidence/phase-4/manifest.json`
(`status: PASS`) after accepted Phase 0/1/2/3 manifests. Five lanes: P4-01 `workforce.py` provisions
one durable session/workspace/task + explicit grants per agent, reports paused/revoked/archived/
disconnected/unknown as non-working and seed agents as projection (18/18 verifier checks); P4-02
`threads.py` (owner↔agent, room, direct; ordering/RYW, dedupe, offline replay, participant ACL,
mention authorization) and P4-03 `delegation.py` (bounded depth/waves/handoffs/retries, no-progress,
lease/fence loss stops effects, single-writer worktree/artifact versions); P4-04 `capability_runtime.py`
routes model/tool/MCP/terminal/browser/files/messages/memory/connectors through the one ToolGateway
with policy/egress/budget/approval checks, and P4-06 `safety.py` adds baseline/anomaly, quarantine,
pause/stop/revoke/archive and an out-of-band kill switch over injected stoppers (13/13 verifier
checks); P4-05 `memory_projection.py` builds department/office Obsidian MOCs, backlinks, ACL-filtered
views, rebuild/export and `office/global|department|agent` OpenViking scopes; P4-07
`operator_timeline.py` + `Timeline.tsx` project the causal run/task/tool/approval/artifact/receipt/
reconciliation timeline with cost/evidence/unknown and replay-stubbed effects, mounted in the shell.
**Measured:** gates 0–4 PASS; broad business/office/world/workforce regression **783 passed**;
P4-07 UI Vitest **62 passed**. **Honest limits:** kill-switch stoppers are injected, not wired to
live services; threads use the injected event-log seam; delegation worktrees are references; replay
stubs effects; no live browser/PTY/OpenViking. **Not done:** live deploy, full matrix, `VERIFIED`.
Next: Phase 5 business operations (Etsy, Trading paper/testnet, CRM/support, finance, legal,
procurement, marketing, research).

**Qubit Office Phase 3 campus/maps/shell accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):**
`bash scripts/acceptance/phase-3.sh` exits 0 and writes `evidence/phase-3/manifest.json`
(`status: PASS`) after accepted Phase 0/1/2 manifests. Five lanes: P3-01 full campus data with a
Trading Department floor (100 floors / 5 wings / 300 rooms / 575 cells / 3,075 desks / 0 staffed;
Trading `floor-023`, 16 rooms, 13 roles) + P3-03 versioned `qubit-office-map/1` with Tiled
round-trip, strict validation and a publish/undo/rollback registry; P3-02 room capability manifests
(77 manifests, 300/300 rooms covered, decorative room refused, Trading execution/risk/approval
separation); P3-04 renderer-neutral floor/culling/LRU/dirty/context-loss contract + measured
data-path budget verifier (GPU/heap explicitly `not_measured`); P3-05 command-center shell over a
real read-only projection (search/roster/filters/inbox/deep links/semantic DOM) mounted in
`OfficeAppShell` without breaking docks/menu; P3-06 outside-world data (6 zones / 20 chunks / 8
portals / 15 assets) and P3-07 canonical `CharacterProfile` store (versioned revisions/rollback,
paid-art guard, Habblaud/LimeZu projections) + Character Studio mounted in the Agent Control
drawer. **Measured:** gates 0–3 PASS; broad business/office/world regression **677 passed**; Phase 3
focused Python + UI suites green; Character Studio mount wiring pinned. **Known:** three
shell-CSS assertions in `tests/test_office_game_shell.py` fail identically on base `c95366a3f` and
are excluded from the gate; GPU frame/heap/live-browser metrics are not measured. **Not done:** live
deploy, real browser/Phaser E2E, full matrix, `VERIFIED`. Next: Phase 4 full workforce/collaboration.

**Qubit Office Phase 2 workforce/runtime accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):**
`bash scripts/acceptance/phase-2.sh` exits 0 and writes `evidence/phase-2/manifest.json`
(`status: PASS`) after checking accepted Phase 0/1 manifests. Five lanes: P2-01 agent registry +
`AgentControlService.effective_profile` (explicit/inherited/effective/denied grants, skills as
requirements, MCP schema hashes, model route/fallback) with schema v5; P2-02 durable
sessions/workspaces/checkpoints/handoffs/recovery + P2-05 typed A2A handoff (recipient acceptance,
ACL, no privilege inheritance); P2-03 `AgentBackend` adapter/registry + `DynamicCapabilityCatalog`
(catalog sources, complete schema hashes, typed availability, `policy.compile_snapshot`);
P2-04 event-log-authoritative memory with Obsidian projection, ACL/provenance/confidence/expiry,
quarantine, supersede/delete/rebuild and an injected OpenViking adapter; P2-06 `TurnOrchestrator`
(fake `ModelPort`, gateway-bound tool calls, approval-gated write, artifact/receipt/before-after
checkpoints, `unknown` never completed, resume from validated checkpoint, step/tool limits);
P2-07 effective-state projection + independent verifier + accessible panel mounted in the Agent
Control drawer (read-only route). **Measured:** combined Phase 2+1+0 focused **521 passed**; broader
business/office regression **475 passed**; P2-07 Vitest **9 passed**; verifier **16/16 checks**.
**Honest limits:** no live model/provider/MCP/network; `NativeBackend` wiring to the runtime port is
still the lead's step; memory recall is per single aggregate; approval postcondition validation and
out-of-process isolation are not implemented; UI `tsc` still reports the 3 pre-existing
PhaserSceneHost/phaser errors only. **Not done:** live deploy, real external effects, full matrix,
`VERIFIED`. Next: Phase 3 full campus data/maps/renderer/shell.

**Qubit Office Phase 1 execution boundary accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):**
`bash scripts/acceptance/phase-1.sh` exits 0 and writes `evidence/phase-1/manifest.json` with
`status: PASS` after checking the accepted Phase 0 manifest/contracts. Five integrated lanes:
P1-01 identity (principals, RBAC+ABAC, deny-by-default, tenant/audience-bound sessions, step-up,
immediate revocation) + P1-02 authoritative append-only event log/outbox/projection checkpoints +
P1-04 task/workspace/lease records with single-writer/fencing/handoff (schema v4, additive); P1-03
capability catalog + frozen policy snapshot and ToolGateway enforcement incl. execution-time
approval payload binding; P1-05 typed A2A fabric (ACL, spoof/dup/replay/over-delegation refused)
and P1-06 durable approvals bound to canonical normalized intent (approve A/execute B fails,
edit/delegate/expiry); P1-07 secrets vault/sandbox/egress and P1-08 dependency-free OpenTelemetry
GenAI trace seam (content capture off); P1-09 encrypted snapshot/verify/tenant-restore/replay with
measured RPO/RTO; P1-10 hermetic reference lane owner → session → scoped context → read tool →
owner-approved fake provider write → receipt/artifact → checkpoints → restart → `unknown` →
reconciled `completed`, with one trace and no network. **Measured:** combined Phase 1+0 suite
**426 passed**; broader business/office regression **306 passed**; phase gate focused suite green.
**Honest limits:** identity evaluation is not yet wired into the gateway snapshot (a seam exists),
approval postcondition validation and out-of-process sandbox/KMS/OTel exporters are not implemented,
A2A defaults to the authoritative event-log adapter only in the reference lane, backup is
single-process. **Not done:** live service/deploy, real external side effects, full matrix,
`VERIFIED`. Next: Phase 2 agent runtime/sessions/memory/handoffs behind these contracts.

**Qubit Office Phase 0 accepted — 2026-11-14 (branch `feat/qoffice-next`, not merged):** P0-01..P0-09
are implemented with real evidence and the gate `bash scripts/acceptance/phase-0.sh` exits 0,
writing `evidence/phase-0/manifest.json` with `status: PASS`. Five disjoint lanes were integrated:
domain/event/agent/session/run JSON contracts + validator (P0-02); per-file asset ledger re-measured
at **57,268 files / 904,388,468 bytes** with the stale 1,523/404 MB doc corrected (P0-03); approved
dependency lock + validator (P0-04); OWASP ASI01–ASI10 + mandatory-gate threat catalog with real
denial tests (P0-05); hermetic staged replay with a blocked network (P0-06); deterministic campus
fixture **100 floors / 5 wings / 300 rooms / 575 cells / 3,075 desks / 0 staffed agents** (P0-07);
honest data-path renderer benchmark selecting the pinned Phaser/Habblaud path (P0-08); and additive
Business OS schema v3 (`bos_checkpoint`, `bos_outbox`) + recovery/reconciliation tests (P0-09).
Combined focused set **203 passed**; new scripts ruff/compile clean. **Next:** Phase 1 — identity,
event log/outbox, capability gateway, runs/leases/checkpoints, A2A, approval execution binding,
secrets/sandbox/egress, OTel, backup/restore, then the P1-10 reference lane. **Not done:** no live
service, no real external write, no full matrix, and **no `VERIFIED`/COMPLETE claim**; renderer GPU
frames and the production pack licences remain unmeasured.

**Controls artifact lane — 2026-11-11 (branch `feat/controls-artifact`, not merged):** `docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json` regenerated against a throwaway scratch dashboard on `:8892` with `--allow-live-mutations` (96 controls: 77 PASS / 3 GATED / 1 FAIL / 15 SKIP; the one FAIL is the `/skills` category-filter selector timeout, recorded honestly). The artifact test target pin was relaxed to `validate_target(artifact["target"])` so a scratch loopback port is valid (the mutating controls require one). Focused `test_controls_e2e_audit.py` + `test_controls_e2e_audit_gate9v.py` → **19 passed, 1 deselected**. No live service/config touched; no full matrix, no `VERIFIED`.

**Live office theme deploy — 2026-11-10 (merged, live-verified):** All four lanes are merged through `integration/office-theme` and `main` (`0c5c3f79d`, audit guard `15e16f145`): `feat/office-habblaud-assets` (contains the theme shell), `feat/office-db-adopt` (automatic read-old adoption), `feat/office-ui-followup` (iframe dataset marker + non-overlapping dual docks), and `feat/office-classic-gate` (classic rollback proof). Live `:8890` serves `limezu`: marker present, 6 floor surfaces, 4 rooms / 10 agents, 0 tower 503s, dual docks 24 px apart with a clickable Agents Close, classic rollback verified by a live restart (inactive classic payload, no theme marker/style/URLs; provider tests pin procedural fallback) and then reverted to `limezu`. The tower 503 fix is `2f8a8f990`; the full evidence is in `docs/STATUS.md` (2026-11-10). Lifecycle: profile/webhook mutations in `scripts/controls_e2e_audit.py` now require `--allow-live-mutations`; the state.db FATAL was the live audit run, not a DB loss. **Open:** structural cgroup separation for agent PTYs/tests (recommended, not implemented); HUD dock occludes the office top-right Panels icons while open; the generated controls artefact `docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json` is absent; no full matrix, no `VERIFIED`.

**Wave-2 hardening — 2026-11-11 (merged to main):** `main` is `08fc88c5f`; the integration branch merged the five lanes (PTY cgroup isolation + slice probe, HUD docks below the toolbar, scratch controls artifact, theme packaging durability, live-write tripwire). Live deploy is on the bridge (`_data` runtime + HUD bundle); a new `/chat` child runs in `qubit-agents.slice`, and the deployed write guard refused a temp production-shaped home while allowing scratch. **Next:** run the full matrix once now that implementation is frozen; confirm the live office/HUD once more; no `VERIFIED` until that pass. Scratch-only `/skills` audit FAIL remains a fixture-selector limitation.

## ▶ Resume point — 2026-10-28 (W69 merged)

**State:** `main` at `ce104699e` after the five-lane W69 merge; live `qubit-voice-typing` restarted on the merged wake/barge-in code (pid `3201624`), wake `engine: kws`, `segmenter: silero`, hotkey child healthy. `/chat` remains on the active API profile (`opencode-go/deepseek-v4.1-flash`); local model is still `qubit-brain` at 32k.

**W69 outcome:** wake KWS conditioning + diagnostics, generation-fenced barge-in takeover, bounded connector pagination, a broad matrix report (`docs/MATRIX-W69-2026-10-28.md`), and `qubit-brain` raised to a **65,536-token** window (GGUF max 262,144) so local `local`/`detail` role tiers clear the 64,000 tool-use floor. A real `qubit agent run simple` returned `CTX64_OK` on `ollama/qubit-brain`.

**Do next (in order):**
1. Regenerate the gitignored `docs/generated/*` artifacts (the W70 tests no longer depend on them, but `test_qbpv2_agent4_tri_parity.py` does): `python scripts/rebuild_ledger_openclaw.py`.
2. Run the full canonical matrix (qubit_runtime per-file runner + root + frontend where practical); no `VERIFIED` until one clean pass. The W70 repairs are merged and the originally failing files are green.
3. Record the final matrix evidence in `docs/STATUS.md`; no milestone claims before it.

## Wave 65 — 2026-10-27 (P8 decision + CLI reachability)

- ✅ D8 dual-publish, D12 qubit unit candidates, D21 audit, D16 website rebrand (469 files), D17/D18 prose-only, D19 evidence framing.
- ✅ Launcher fixes: `qubit agent roles|run` keep the `agent` token; `qubit connectors status|list|accounts` forward; connect/rename/disconnect confirm-gated. Tests pin both.
- ✅ Verified: 5 launcher/dual-publish + 102 roles/connector/D12 + 27 root role/bridge/rebrand; brand guard **OK (46)**; compileall clean; live preflight 3 active, `/chat` 200, 8 roles, typed connector rows.
- 🔴 No website build, no full matrix, no `VERIFIED`.

## Wave 64 — 2026-10-27 (readiness wave)

- ✅ 8 lanes merged: model tiers, deterministic case transforms, cold-start warm, connector status, display health, role-voice harness, P8 sign-off pack, matrix baseline.
- ✅ Merged-tree evidence: roles **74 passed**; new focused set **84 passed**; HUD/voice **192 passed**; runtime/recipes/connectors/traces/evals **695 passed, 6 skipped**; audit **CLEAN 8/8**; role voice **CLEAN 8/8**; connector status typed rows; live `display_health.x11=true`.
- ✅ Matrix baseline: chunks 1/2 green (572 + 138); chunks 3/4 timed out at 23%/31% under host load; 29 chunk-3 failures reproduce only in the combined run and **47 tests pass per file**; 21 chunk-4 failures pass alone.
- 🔴 No single uninterrupted full-matrix pass, so **no `VERIFIED`**; no owner live voice role/selection turn; `roles.model_tiers` empty by default.

## Wave 63 — 2026-10-27 (OpenJarvis 8-agent absorption)

- ✅ Seven worktrees (core, orchestrator, react, operative, openhands, pack, audit) merged cleanly; each committed in its own worktree.
- ✅ Contract `qubit_runtime/roles/base.py`; auto-discovered registry; role runner through `RuntimePort` (native), typed `role_engine_unsupported` for engines that cannot honour prompt/toolsets; recipe aliases dispatch the existing recipes.
- ✅ CLI `qubit agent roles [--json]` / `qubit agent run <role> --prompt ...`; voice bridges for 7 roles; `resolve("fix this code")` → `role_openhands`.
- ✅ Verified: audit **CLEAN (8/8, 0 wrappers)**; `qubit_runtime/tests/roles` **60 passed**; root absorption/voice **26 passed**; real `simple` turn returned `ROLES_OK`; `monitor` returned the real read-only sections.
- 🔴 No full matrix, no `VERIFIED`; `model_tier` is advisory; OpenJarvis not installed.

## Wave 62 — 2026-10-27 (Tk HUD actions, live connector refusals, bridge DISPLAY)

- ✅ `tests/test_voice_edit_hud_actions9u.py`: real Tk `PreviewOverlay` + real `DesktopHelper`; Apply/Copy/Edit/Retry/Revert/Cancel, disabled-before-preview, edited preview, stale-transcript clear, no lift/geometry across 40 partials. Focused 8-file Tk/voice set **112 passed**.
- ✅ Live bridge DISPLAY defect cleared: the pre-restart bridge (pid 2466) had no `DISPLAY`, so live `voice_edit.capture` was `unsupported_session`; after restarting `qubit-voicebridge` a real selection captured `available: true, char_count: 23, captured_via: "clipboard", app_class: "code_code"`. Scratch window/files removed.
- ✅ Voice logs: weather answered at 12:41:42 and 12:43:33; one PTT at 12:41:34 was a ~0.1 s tap → empty transcript (not a fault); one `MODEL_UNAVAILABLE` from the 4 s brain classifier on a cold model (direct 30 s call succeeded after 17.5 s).
- ✅ Connector refusals: Google Contacts/Calendar and Dropbox name the missing token path (no credentials on this host); Apple Contacts/Calendar/Health/Music raise `reason=not_supported, platform=linux` with the required framework.
- ✅ P8 inventory reviewed read-only; no deletions or renames.
- 🔴 No full matrix, no `VERIFIED`; broader 33-file voice run hit the 900 s cap at 39% (no failures observed).

## Wave 60 — 2026-10-27 (HUD + connector/runtime/remediation fleet)

- ✅ Voice Edit panel: the native Tk cyberpunk HUD is the final panel; a Next.js/Three.js web HUD was built then removed at owner direction (Wave 61).
- ✅ Google Calendar/Dropbox wired; Apple pack platform-gated; `rust_local` registered as optional; token writes atomic; pin TTL; stream-json tools; PII policy; deep-research provider/citation fixes; offline variant selector; P8 inventory.
- ✅ Audit blockers fixed: engine flag precedence, trace WAL snapshot reads, gateway status identity, capture-before-show, stale transcript, contact shapes, recipe terminal/titles.
- ✅ Focused: 733+6 skipped runtime/CLI/connector/recipe/trace/eval set, 134 root voice/HUD, 89 extra, 57 frontend; live HUD screenshot.
- 🟡 Next: exercise one real mic turn through the web HUD (confirm partials/preview/actions), then consider making `web` the default; live connector probes when owner credentials exist; owner sign-off rows from `docs/PHASE8_INVENTORY.md`.
- ℹ️ HUD build: `npm ci && npm run build` in `frontend/voice-edit-hud` (export is gitignored; basePath `/voice-edit`); missing export falls back to Tk with a typed hint.
- 🔴 Not done: full matrix, `VERIFIED`, Tk removal.

## Wave 59 — 2026-10-27 (Phase 4: monitor_operative recipe)

- ✅ Read-only `monitor_operative` over existing surfaces: cron (failed/paused/overdue/next run/ticker), kanban board stats (blocked/oldest-ready/repeated failures; overdue explicitly `not_supported`), memory provider discovery, compression counters via `SessionDB(read_only=True)`. No mutations; each section degrades typed; facts bounded/redacted.
- ✅ `qubit recipe list|run monitor_operative [--engine] [--dry-run] [--json]`; voice `recipe_monitor_operative` ("what's my operative status", "monitor my work"); cron spec `0 */4 * * *`, no job created.
- ✅ Shared recipe section collection moved to `recipes/sections.py`; morning_digest behavior preserved.
- ✅ Tests: recipes + trace integration **72 passed**; monitor voice **5 passed**.
- 🔴 No service restart, no live owner-profile probe, no live cron job, no full matrix, no `VERIFIED`.

---

## Wave 58 — 2026-10-26 (RuntimePort Phase 3 completion: `chat -q`)

- ✅ Native `-Q`/`-q` single-query turns now cross `RuntimePort` via `run_agent_through_port` (thread-local callbacks re-bound on the port worker; raw envelope retained). Non-native `chat -q` skips native agent construction and runs through P2; interactive chat/TUI and native-only flags refuse typed (exit 2).
- ✅ Focused gate: 52 passed (new `test_chat_query_engine.py` 16 + oneshot/single-query/quiet suites).
- 🟡 Non-native resume supplies native-store history but does not persist the new turn (P2 stateless); clarify is bounded by the non-interactive note; no live OpenJarvis turn probe.
- 🔴 No service restart (CLI-only), no full matrix, no `VERIFIED`.

---

## Wave 56 — 2026-10-26 (Phase 5: Google Contacts connector)

- ✅ Read-only `connectors/google_contacts.py` over the existing `$QUBIT_HOME/google_token.json` and google-auth refresh path; `list`/`search` (People API, bounded), typed `missing_credential`/`missing_scope`/`reauthorize_required`/401/403/429/timeout/network/HTTP errors; results bounded and token-safe.
- ✅ Exposed as the read-only `google_contacts` tool/toolset with `search`/`list`; discovery only when the existing token is present. No second OAuth flow/store, no writes.
- ✅ Tests: connectors **45 passed**; focused tool registry/toolset/config set **184 passed, 6 pre-existing skips**.
- 🟡 Live probe blocked on owner Google credentials with Contacts scope; a cold-cache search may be stale immediately after the warmup (documented). Token refresh persists to the same file using the skill's existing pattern.
- 🔴 Not done: Apple Calendar/Contacts/Health/Music, Dropbox; live probe; service restart; full matrix; `VERIFIED`.

## Wave 55 — 2026-10-26 (Phase 4: morning_digest recipe)

- ✅ `qubit_runtime/recipes/` typed `RecipeSpec` + registry + RuntimePort runner; `morning_digest` collects weather/calendar/unread mail deterministically and degrades each section with a stable typed reason (`missing_connector`, `missing_credential`, `connector_not_configured`, `tool_error`). Health is honestly unavailable (no connector). Facts/brief redacted; model only writes from facts.
- ✅ CLI `qubit recipe list|run morning_digest [--engine] [--dry-run] [--json]`; native default, OpenJarvis through P2 with typed refusal (not live-probed). Exit 0/2/1/130.
- ✅ Voice: additive `recipe_morning_digest` bridge with "give me my morning digest" aliases, running the read-only recipe and speaking the redacted brief. **Live:** bridge restarted 00:29; alias resolution confirmed in-process; `/chat` 200.
- ✅ Cron helper builds the job spec; no live job created. Owner command recorded in STATUS.
- ✅ Tests: recipes 43 passed; voice recipe 5 passed; runtime 75 passed in the lane. Merge gate: 48 focused passed.
- 🟡 Degraded: no health connector; calendar/mail need the existing Google Workspace token; weather needs its script/network; no live connector probe; no dashboard recipe surface.
- 🔴 Not done: `monitor_operative`/`deep_research`, full matrix, `VERIFIED`.

## Wave 54 — 2026-10-26 (RuntimePort Phase 3: `qubit -z` through the port)

- ✅ `qubit -z/--oneshot` now runs through `RuntimePort` with the native backend; `--engine` (default `native`) accepted on the top-level/chat parsers. `_run_agent` became a factory + `run_turn`; `_CapturingAgent` preserves the raw envelope, usage file, exit mapping and the historical re-raise.
- ✅ Default native call shape is unchanged (no stream callback, no `None` system/task kwargs; contextvars cross to the worker). `--engine openjarvis` uses P2 with a typed refusal (exit 2) and no fallback; non-native flags are refused, not ignored.
- ✅ Focused `nice -n 10` run: 205 passed in the lane (12 new engine tests + a contextvars pin). Merge gate re-ran 42 focused oneshot/runtime tests → 42 passed.
- 🟡 `qubit chat -q` is still native-only and refuses other engines; OpenJarvis turns do not write the native session store (P2 is stateless).
- 🔴 Not done: no service restart (CLI-only change), no full matrix, no `VERIFIED`.

## Wave 53 — 2026-10-26 (Voice Edit panel + live dictation)

- ✅ `voicebridge/voice_edit/overlay.py` redesigned (status pill, live meter, flat actions, diff counts, compact history, dynamic sizing); 757 focused Voice Edit/STT/overlay tests pass; real-Tk visual check on `:0`.
- ✅ Words stream while speaking: helper shows the panel on the hotkey, forwards partials, and the STT client composes segment-aware cumulative text. Wake path shows its final words immediately.
- 🟡 Not live: `qubit-voice-typing.service` was not restarted (outside the authorized restart set). Run `systemctl --user restart qubit-voice-typing` to load the new panel.

## Wave 52 — 2026-10-26 (OpenJarvis test scenarios ported)

- ✅ 11 missing upstream scenarios ported as Qubit-native tests (7 skills, 4 runtime); no upstream import/network; provenance recorded. `tests/runtime` + git skill sources 88 passed; focused hub 144 passed/1 skipped; merged focused set 111 passed.
- 🔴 Not ported (deliberate): their importer/trust layer, eval telemetry/energy sampler, OpenClaw payload runner, GitHub recursive resolver, commit-drift override, live external suite.

## Wave 51 — 2026-10-26 (Cron notice formatting)

- ✅ `cron/notice_format.py` + delivery integration: one status icon, bounded summary, structured details, local/relative times, configured-link only, per-transport rendering/escaping, plain fallback, redaction before truncation. 23 notice tests + 599-file matrix green in the lane; 111 focused passed on merged main.
- ✅ Live: gateway+bridge restarted 22:47 (identify ready, protocol 1, epoch 25; `/chat` 200; Telegram polling); new notices apply to deliveries after the restart. No scheduling/behaviour change.

## Wave 50 — 2026-10-26 (RuntimePort Phase 2: OpenJarvis engine)

- ✅ `agent/runtime_openjarvis.py` (pinned out-of-process `jarvis ask --json` adapter), registered as a non-default engine; `qubit runtime engines|run --engine openjarvis` work. No in-process import; no cross-engine session store.
- ✅ Typed refusals for missing binary, unverifiable/dirty checkout, commit mismatch, binary `g<sha>` mismatch, interface mismatch, invalid/oversized prompt and unresolvable home. Cancel/timeout/Ctrl-C kill the process group (descendants included) and emit exactly one terminal event. Provenance recorded (`THIRD_PARTY_NOTICES.md`).
- ✅ `tests/runtime` **70 passed**; three adversarial reviews, all findings fixed; live turn through OpenJarvis 0583901 + Ollama returned `PORT_OJ_OK5` with usage.
- 🟡 Next: Phase 3 — route the simpler `qubit` oneshot path through the port with `--engine` default `native`; reconcile streaming; keep focused chat/oneshot tests green.
- 🟡 In flight this session (separate worktrees): cron message polish, Voice Edit UI redesign, and selective port of the upstream OpenJarvis test *scenarios* for the adapted surfaces.
- 🔴 Not done: Phase 4–8; no product caller uses OpenJarvis yet; no service restart (diagnostic only); no `VERIFIED`.

## Wave 49 — 2026-10-26 (RuntimePort Phase 1)

- ✅ `agent/runtime_port.py`, `runtime_native.py`, `runtime_registry.py`; diagnostic `qubit runtime engines|run`; no product caller touched.
- ✅ 22 runtime tests + 18 focused chat checks; live `PORT_OK` on `deepseek-v4.1-flash`. Reviewer's two blockers (factory outside try; uncooperative cancel could hang) fixed and pinned.
- 🟡 Next: Phase 2 OpenJarvis backend (out-of-process, pinned commit); then Phase 3 routes oneshot/chat through the port.
- 🔴 Not done: Phase 2–8; no full-matrix rerun (owner waived).

## Wave 48 — 2026-10-26 (OpenJarvis skill sources; Telegram @QubitBot)

- ✅ Owner waived the single clean full-matrix run; split-pass evidence accepted; `VERIFIED` not claimed; Windows out of scope.
- ✅ Ported OpenJarvis's Hermes/OpenClaw resolver semantics into `tools/skills_hub_git_sources.py`; hub/security/installer unchanged; 7 new tests + 137 focused hub tests green; `hermes:`/`openclaw:` search/install proven on local origins; provenance recorded.
- ✅ Telegram handle: `/setusername` does not exist; new **@QubitBot** created, token swapped, gateway restarted, `getMe`/polling confirmed. Old-bot inbound round-trip proven earlier (`message_id 302`).
- 🟡 @QubitBot inbound needs one owner message; then `/deletebot` the old `hermes...` bot.
- 📋 Next: Phase 1 RuntimePort (native) then the OpenJarvis backend; program/spec updated.

## Wave 47 — 2026-10-26 (W49 sign-off; runtime-boundary program queued)

- ✅ 293-file recheck closed: 248/482 → 249/249 lane files green, then the full matrix's 31 extra files green. 107 commits, 310 files changed from `8443a63b4`.
- ✅ Non-gateway full pass 35,646 tests: 5 files/6 tests + 1 non-zero + 1 no-run, all re-ran green alone. Gateway: earlier full pass + 17 failed files re-ran green alone (second pass stopped at 70% under host load).
- ✅ Frozen-pin **AT TARGET** (2,623/2,623); brand **OK (46)**; frontend **1,166 passed** + `tsc` 0; Docker **12 passed**; E2E **26 passed**; live restarted on `0058fd633`, identify ready, `/chat` 200, Telegram polling connected, browser write-path + reload + 0 console errors.
- 🟡 Not proven this session: one clean full-matrix pass (the host ran a 3D game at ~230% CPU; split passes + per-file reruns instead), and a live Telegram **inbound** owner reply (outbound `sendMessage` 200, `message_id 302`).
- 🟡 `VERIFIED` not claimed for the same two reasons; the owner decision on accepting split-pass evidence is open.
- 📋 Next thread: runtime boundary + OpenJarvis program. Spec `docs/superpowers/specs/2026-10-26-runtime-boundary-and-openjarvis-design.md`, program `docs/superpowers/plans/2026-10-26-runtime-boundary-and-openjarvis-program.md`, Phase 1 `docs/superpowers/plans/2026-10-26-phase-1-runtime-port-native-backend.md`. Execution chosen: **native** for Phase 1, subagent-driven for later bulk phases. Gated on P0 sign-off.


## Wave 45 — 2026-10-24 (CI runner online; GitHub billing gate)

- ✅ `qubit-ci.yml` added (actionlint-clean); self-hosted runner `qubit-local` online.
- ❌ Every run still `startup_failure` 0 s / no jobs / `path: BuildFailed`, even fresh filename and one-line echo; Actions enabled, repo healthy. Account's private-repo Actions minutes exhausted/spending limit — owner must raise billing or make the repo public.
- 🟡 Docker daemon works; Dockerfile paths fixed; harness image build still heavy.
- 🟡 `~/.hermes` moved to `~/.hermes.retired-20261024`; `.pre-retirement` kept.
- 🔴 Remaining: 22 e2e probes; Docker image build; CI billing; `VERIFIED`; no service restart.

## Wave 44 — 2026-10-24 (Docker repaired; CI account-blocked; old home moved)

- ✅ Docker daemon repaired (stale docker0 network DB/interface, buildx installed, enabled); `docker run` smoke passes. Dockerfile rebrand paths fixed; harness image build still heavy.
- ✅ CI workflow committed; GitHub Actions starts but every run is `startup_failure` 0 s/no jobs — account private-repo Actions billing/limit. Owner must raise the limit or add a self-hosted runner.
- ✅ `~/.hermes` (stale lock only) moved to `~/.hermes.retired-20261024`; `.pre-retirement` kept; services/chat unaffected.
- 🔴 Remaining: 22 e2e probes; Docker image build; CI billing; `VERIFIED`; no service restart (another agent owns the tree).

## Wave 43 — 2026-10-24 (B1 retired, AT TARGET)

- ✅ Added the pin's inert `_gateway_lock_handle = None` (no readers/writers) and removed the exclusion; audit now **AT TARGET** (0 missing, 100%).
- ✅ No runtime behavior change; runtime ownership remains `process_ownership`. `test_status.py` + `test_control_listener_fatal.py` 92 passed / 5 skipped.
- ✅ Docs: FROZEN_TARGET numbers/exclusions, DECISIONS ruling 10, STATUS.
- 🔴 Remaining: 22 e2e/upgrade probes; Windows/Docker skips; no `VERIFIED`; services not restarted (another agent owns the tree).

## Wave 42 — 2026-10-24 (all PRODUCT GAP groups closed)

- ✅ Discord turn-prompt parity (14), Discord stale voice binding (11), WhatsApp multiplex (7) fixed and unxfailed; PRODUCT GAP mentions 6 → 0.
- ✅ Focused: Discord slash 28, voice set 112, WhatsApp set 157 — green.
- 🟡 22 e2e/upgrade `wave-25` probes remain the backlog (full managed-env update check hangs here); partial harness work discarded, no red.
- 🔴 Remaining: 22 e2e probes; no `VERIFIED`; B1 exclusion; Windows/daemon/e2e skips; retirement; backend fixes need a gateway restart.

## Wave 41 — 2026-10-24 (149 wave-25 markers closed; parity restored)

- ✅ 171 → 22 `wave-25` markers; 3 wave-20 and the last 2 wave-23 markers also removed.
- ✅ Real fixes: guest-free-tier/dead-claim stamp, desktop free-tier retry, owed-migration error, source `aheadOfRelease`/rollback, late browser-plugin import, async-delegation terminal target, plugin-guard GitLab/catalog cap, cron owner store/corrupt-store/ladder/script, computer-use per-capture vision, gmail `[]`, API `include_unconfigured`, voice role grant.
- ✅ PRODUCT GAP 17 → 6 mentions; 3 real groups remain (Discord prompt parity 12, Discord stale voice binding 7, WhatsApp multiplex 4).
- ✅ 5 upstream test symbols restored with R2/fork bodies; short-port back to 1 (B1), dead 25 test-side, 0 production.
- 🟡 22 e2e/upgrade probes remain xfailed (full managed-env update check hangs on this host); runtime-mirror harness committed.
- 🔴 Remaining: 22 e2e probes; 3 PRODUCT GAP groups; no `VERIFIED`; B1; Windows/daemon/e2e skips; retirement; all backend fixes need a gateway restart.

## Wave 40 — 2026-10-24 (17 wave-30 markers closed)

- ✅ ACP cold/resume wire controls unxfail; frozen editor-MCP schema enforced in production (owner-scoped).
- ✅ 8 daemon-readiness markers cleared by pinning QUBIT_HOME (+2 real TUI command-discovery delegations); 5 local-recovery peer markers cleared; hosted-room `/events` 401 fixed to share the room grant with status.
- ✅ Settings config-set marker removed with harness keepalive/deadline fixes; kanban dispatcher retained non-strict with measured production transport-budget evidence.
- ✅ Verified on merged main: ACP 7, daemon 11, peers 5, hosted room 15, settings 2, kanban 3+5 xpassed — all green.
- 🔴 Remaining: broader xfail backlog outside this metric (155 wave-25 + 11 PRODUCT GAP); no `VERIFIED`; B1 exclusion; Windows/daemon/e2e skips; retirement; all backend fixes need a gateway restart (none done).

## Wave 39 — 2026-10-24 (real gaps from broader regressions fixed)

- ✅ MCP wrapped-401 classification (27+67+20 passed), managed-dir env layering (107), backup suite (94), catalog/providers (27), web health/plugin brand/skill-count/FTS doctor (114), WAL contention + state-file hang (301; 289 twice), and the three wave-36 product gaps (/diff frozen policy, chat endpoint flags, parked served set).
- ✅ Complete-tree `wave-2x` markers are now **0**.
- 🟡 **17 `wave-30` markers remain** in a separate class (ACP cold/resume, daemon readiness, frozen MCP schema, hosted-room events 401, plus two non-strict load flakes) — next wave targets them.
- 🔴 Remaining: the 17 wave-30 markers; no `VERIFIED`; B1 exclusion; Windows/daemon/e2e skips; retirement not executed; no service restart (fixes are on disk only).

## Wave 36 — 2026-10-24 (MCP storm fixed; 10 skips closed; regressions green)

- ✅ MCP: unresolved env refs fail closed; auth-rejected servers bounded (5 probes, 300→3600 s backoff, latch) with explicit revival; discovery cannot bypass; stderr capped at 16 MiB. 7 new tests, 143 focused passed.
- ✅ 10 more hermetic skip removals after pinning `QUBIT_HOME` + bounding reads/WS opens; one re-skipped for in-file state leakage; `test_config_policy_daemon` remains with production evidence.
- 🔁 Dead-symbol cleanup attempted then reverted: it regressed short-port 1→30 by deleting upstream-defined test symbols.
- ✅ Regressions: gateway 41/44 clean, non-gateway 37/41 (1190 passed), voice 455/455, browser 12/12 with 0 idle polling. All deterministic failures found were fixed (turn-runner fakes, write-safety env gate, SOUL migration, Node brand, ACP xfail).
- 🟡 MCP fix is not live (gateway restart needed); `mcp-stderr.log` truncated 214 MiB→0 manually.
- 🔴 Remaining: no `VERIFIED`; B1 exclusion; remaining Windows/daemon/e2e skips; retirement not executed; no service restart.

## Wave 35 — 2026-10-23 (Telegram live; two skips closed)

- ✅ Telegram is configured and connected in polling mode (`@hermes_2ilminaltdmccwkh_bot`, owner chat); `getMe`/`getChat` OK.
- ✅ The two "live Telegram" tests are hermetic (fixture BotAPI). Their blocker was the DELETE-mode `state.db` read lock (5 s default). Bound at 30 s, no assertion change: startup/SIGKILL recovery 1 passed; pause notice 2 passed (`deaed99e7`, re-run on merged `main`).
- ✅ Real round-trip PASS: message 241 → owner replied `TG_E2E_OK_20261023` at 20:40:39 → assistant replied exactly at 20:40:46 (7 s), in the long-lived Telegram session `20261002_073827_abd0a053` (verified in `runtime/state.db`).
- 🔴 Remaining: no `VERIFIED`; B1 exclusion; remaining Windows/daemon/e2e skips; retirement not executed.

## Wave 34 — 2026-10-23 (frontend green; live E2E chat)

- ✅ Backend regression (read-only): 30 files → **166 passed, 0 failed, 5 skipped** across all wave-32 surfaces.
- ✅ Frontend: **147 files / 1166 tests pass**, `tsc -b` clean, eslint 0 errors (108 warnings) after reconciling stale route/Kitchen assertions, using `lib/clipboard.ts` in OmniRoute, and typing two test mocks (`8d18d3c35`); served bundle rebuilt.
- ✅ Live E2E through the real dashboard with the real model: New Chat → prompt → exact reply `E2E_OK_20261023`; session `20261023_194637_dd96c6` persisted (`state.db`, 2 messages, 0 tool calls), API + reload agree, status `ready`, 0 console errors; screenshots `/tmp/opencode/w34/`.
- 🔴 Remaining: no `VERIFIED` (owner gate + full release matrix); B1 exclusion; live/Windows/e2e skips; retirement not executed.

## Wave 33 — 2026-10-23 (dashboard request storm fixed)

- ✅ Root cause measured live: `/api/events/stream` replays ~1,913 historical journal frames on connect; each `session.updated`/`model.changed` frame fired `/api/model/info` + `/api/config`. Page load: 56 config + 67 model-info requests in 6 s (the wave-32 "idle polling" observation).
- ✅ Fix (`b2ee20b3c`, `6231a81ca`): refresh only for our session or an id-less broadcast + 200 ms trailing coalescing; user actions stay immediate.
- ✅ Verified: ChatSidebar 20/20, `tsc -b` clean, eslint 0 errors, build succeeded and the served bundle was rebuilt; live reload now **2 config + 3 model-info** in 6 s, 0 console errors, resumed transcript/status `ready` render. No service restart.
- 🔴 Remaining: the server still replays the full journal on connect (cursor trimming is a separate change); no E2E/`VERIFIED`; B1 exclusion, documented live/Windows/e2e skips, and retirement are unchanged.

## Wave 32 — 2026-10-23 (seven skips closed; browser E2E PASS)

- ✅ Six product gaps fixed and seven skips removed (all re-run on merged `main`): API authority fixture port; hosted-mux canonical single service; cold-profile WS scope key; classic one-shot gateway session store + frozen reasoning/`max_turns`; boot recovery of queued `/v1/runs` + API clarify ACK; top-level `-z` first-run guard.
- ✅ Focused verification: api authority 1+1, crash recovery 1, pending daemon 1, hosted mux 5, cold multiplex 1, secondary local 1, session policy 22, first-run live 3, hosted attachments 24+16, session-store 1, TUI first-run 2, oneshot 2+14, main lifecycle 5 — all passed.
- ✅ Browser E2E (read-only Playwright): 12 checks PASS; resumed 691-message transcript renders, status `ready`, reload rehydrates, responsive/sidebar/search pass, 0 console errors, 0 failed requests; screenshots in `/tmp/opencode/w32-e2e/`. Destructive controls and error states not exercised → no `VERIFIED`.
- 🟡 New observation: idle dashboard polling is heavy (73 config + 102 model-info calls in 59 s). Next investigation.
- 🔴 Remaining: 1 production symbol = declared B1 exclusion; Windows/e2e/live harnesses are documented skips; no E2E release verdict; retirement not executed. Measured absent 0, short-port 1/1, total 1, markers 0, 0 production dead / 32 test-side.

## Wave 31 — 2026-10-23 (absent 0; total missing 1 declared)

- ✅ 7 lanes (4 implementation + 3 read-only) off `369be9e6a`: the last 25 absent files ported (`012af7548`, `4676abfcd`, `e196866df`); live/Windows/e2e harnesses are documented module skips naming the missing subsystem.
- ✅ R2 divergence: the pin's three stable-lookup test names restored with R2 `ChannelRecord` bodies/docstrings; no GitHub resolution; test short-port symbols 3 → 0 (`d648edc9c`).
- ✅ Worker rotation: the wave-30 FIFO skip was a harness misattribution (DELETE-mode read contention + receipt timeout); bounded retries/timeouts, no production change, 3 consecutive 2/2 passes (`82513bd33`).
- ✅ Multiplex: secondary local pick unskipped via `QUBIT_HOME` (2× pass, `bb898b336`); six remaining live skips have precise evidence (`3050876cd`).
- ✅ Measured: absent **25 → 0**; short-port **4 sym / 2 files → 1 sym / 1 file** (declared B1 `_gateway_lock_handle`); total missing **4 → 1**; markers **0**; 0 production dead / 32 test-side; brand OK (46).
- ✅ Final focused matrix (read-only): 33 files → **208 passed, 7 skipped, 1 xfailed, 6 xpassed, 0 failed / 0 timeout** (load 6.3 → 4.3).
- ✅ Live (read-only): four units active; identify ready/protocol 1/`authority_epoch=17`; `/chat` 200 SPA; `/qubit-chat` 200; `/api/health` 200; no voice tracebacks; EG2 enabled and model present. `/v1/models` absent because `platforms.api_server.enabled=false`; `/health` is the SPA catch-all (use `/api/health`).
- ✅ Docs: `docs/FROZEN_TARGET.md` §Numbers updated to the measured state and the retirement gate reworded to "zero apart from declared exclusions".
- 🔴 Remaining: **1 production symbol = the owner-declared B1 exclusion** (verdict `NOT AT TARGET -- 1 production missing`); six live harnesses are documented skips; no E2E/`VERIFIED`; retirement not executed (`~/.hermes`, `~/.hermes.pre-retirement` remain); no service restart (post-reboot units already run the wave-30 tree; orb active at ~one core).

## Wave 30 — 2026-10-23 (25 absent; 0 markers)

- ✅ 7 lanes: strict `wave-2x parity defect` markers **77 → 0**; absent files **87 → 25**; 8 production defects fixed.
- ✅ Root cause of most markers: ported peers set only `HERMES_HOME` (fork resolves `QUBIT_HOME`) → `session.create` refused `storage_unavailable`; setting both homes cleared 17 markers without touching assertions (`984c5119a`).
- ✅ Production: profile-scoped child notices, fail-fast DELETE claim writes, `soul` profile create, service consent admission, free-inference eligibility, HERMES_HOME+QUBIT_HOME child publication, model lock in TurnRunner build, prune `deleted_ids`, explicit `stdin=` on 30 children, completion retry refund, webhook signing provenance, startup-restore author admissions, batched completion scope, local read/setting commands, single-line ensure JSON, and LOCAL `policy.platform` + frozen skills prompt.
- ✅ Measured: markers **0**; absent **25**; total missing **4** = production **1** (declared B1 `_gateway_lock_handle`) + tests **3** (deliberate R2 stable-lookup adaptation); 0 production dead / 34 test-side.
- 🟡 Documented non-strict intermittent under host load (load reached ~16 during the wave): `test_session_kanban` real dispatcher, `test_session_setting_commands` config-set (each passes alone).
- 🟡 Daemon/multiplex/live/Windows/e2e harnesses were skipped with exact reasons; `test_worker_compression_admission` rotation FIFO identity is **unverified, not fixed** (state.db locked under the hermetic host).
- 🔴 Remaining: 25 absent files (mostly live/daemon/Windows/e2e and asset-dependent CLI suites); no service restart (running services still serve pre-wave code); no E2E/`VERIFIED`; retirement checklist not executed.

## Wave 29 — 2026-10-22 (87 absent; 77 markers)

- ✅ 4 lanes: 52 cases fixed, 29 absent files + 26 fixtures ported into the audit-visible tree.
- ✅ Measured: markers **88 → 77**; absent **148 → 87**; short-port **1** (B1); total **1**; production **1**; 0 production dead (34 test-side).
- ✅ Performance: stray orb at ~78% CPU for 2h41m killed; load ~16 → ~1.3. Possible manual orb killed by lane cleanup; orb unit inactive pending WIP.
- 🔴 Remaining: 77 xfail markers; 87 absent test files; orb WIP; no E2E/release verdict.

## Wave 28 — 2026-10-22 (148 missing; 88 markers)

- ✅ 4 lanes: 24 more markers fixed, 30 absent files ported into the audit-visible tree, stale bot-delivery test reconciled.
- ✅ Measured: markers **112 → 88**; absent **178 → 148**; short-port **1** (B1); total **1**; production **1**; 0 production dead (33 test-side).
- ✅ Crash follow-up: new report was a combined orb test run (known Qt teardown), removed; notifier masked; managed-worker fix remains.
- 🔴 Remaining: 88 xfail markers; 148 absent test files; orb inactive pending WIP; no E2E/release verdict.

## Wave 27 — 2026-10-22 (crash fix; 112 markers)

- ✅ 4 lanes: 14 gateway defect cases, 23 absent gateway files, profile/CI fixes; markers 126 → 112.
- ✅ Crash investigation: test-induced `agent.managed_worker` SIGABRT at Python finalization; fixed with flush + `os._exit`; 11 worker tests pass; crash file removed.
- ✅ Notifier: `update-notifier-crash.path` masked (GUI notifier failed without DBUS); reversible.
- ✅ Measured: absent **201 → 178**; short-port **1** (B1); total **1**; production **1**; 0 production dead (33 test-side).
- 🔴 Remaining: 112 xfail markers; 178 absent test files; orb inactive pending its uncommitted WIP; no E2E/release verdict.

## Wave 25 — 2026-10-22 (short-port 1; code parity at pin)

- ✅ 8 lanes: 50+ defect cases fixed, **92/101 short-port symbols closed**, 38 absent files ported, release/install long tail, detector split, EG2 template docs.
- ✅ **Short-port 101 → 1** (only the owner-declared B1 exclusion); **total missing symbols 101 → 1**; 0 production dead (33 test-side).
- 🟡 Absent files remain 201 by the audit because the 38 new files live in the root `tests/` tree; effective ported files +38.
- 🔴 Remaining: 126 strict xfail markers; 201 absent test files (non-blocking for retirement); no global E2E/release verdict.
- ✅ Live: applied; bridge/gateway/orb verified.

## Wave 24 — 2026-10-22 (101 missing; 50 defects fixed)

- ✅ 50 more cases fixed (gateway/CLI/tools), 42 absent + 23 short-port files ported, source R2 tests adapted to the fork's contract, relay admission guard fixed, 15 dead test helpers removed.
- ✅ Measured: absent **243 → 201**; short-port **117 → 101**; total **117 → 101**; production **1** (declared B1); **0 production dead** (5 test-side).
- 🔴 Remaining: 122 xfail markers; 301 test symbols (201 absent + 100 short-port); no E2E/release verdict.
- ✅ Live: applied; bridge/gateway/orb verified.

## Wave 23 — 2026-10-22 (117 missing; EG2 augmenter live)

- ✅ EG2 L1.5 voice augmenter added (`b27d555bc`), flag enabled live: max-sim, UNKNOWN-only, pending/risk veto; 26 tests, real-model probe; 0 executable high-risk routes across 39 probes + 710 utterances.
- ✅ 3 defect lanes fixed 78 cases; short-port lane closed ~137 symbols in 27 files; absent lane ported 39 files (72 new strict xfails).
- ✅ Measured: absent **283 → 243**; short-port **253 → 117**; total **253 → 117**; production **1** (declared B1); **0 production dead** (13 test helpers).
- 🔴 Remaining: 120 xfail markers; 359 test symbols; no global E2E/release verdict.
- ✅ Live: bridge/orb restarted, `/chat` 200, augmenter active.

## Wave 22 — 2026-10-22 (253 missing; 103 wave-20 xfails)

- ✅ 4 continuation lanes: 69 more wave-20 defects fixed (172 → 103), 40 more test files (27 new wave-22 xfails), shared/relay metrics, plugin FIFO, legacy routes, update stop reasons, TUI model/profile scope.
- ✅ EG2 voice benchmark: EG2 q4 94.5% top-1 vs EG1 93.2%, nomic 90.4%, deterministic 92.5%; `det→EG2 on UNKNOWN` 97.3%. Not safe as a replacement (1 high-risk misroute, missed e-stop). Opt-in L1.5 only, with risk veto.
- ✅ Measured: absent **286 → 283**; short-port **155/309 → 116/253**; total **309 → 253**; production **1** (declared B1); dead **0**.
- 🔴 Remaining: 103 wave-20 + 27 wave-22 xfails; 283 absent + 253 short-port test symbols.
- ✅ Live applied. No global E2E/release verdict.

## Wave 21 — 2026-10-22 (83 defects fixed)

- ✅ Fixed 83 of the 255 wave-20 defects across gateway, CLI/agent, and TUI/hosted/ACP; wave-20 xfails **255 → 172**, 0 new.
- ✅ Regression set (notifications/local automation/completion delivery): **94 passed, 1 xfailed**. Dead **0**; production **1** (declared B1); total missing **309**; absent **286**.
- 🔴 Remaining: 172 wave-20 xfails (daemon/native-HTTP groups, plugin admission FIFO, kanban timestamps, relay subprocess↔authority conflict, release/source-channel R2 divergence); 286 absent + 309 short-port test symbols.
- ✅ Live: production fixes applied (restart + identify/chat verification). No global E2E/release verdict.

## Wave 20 — 2026-10-21 (309 missing; 0 dead)

- ✅ Ported ~280 upstream test files across 8 disjoint lanes (gateway A/B/C, qubit_cli A/B, agent, tools, tui/acp/rest).
- ✅ Measured: absent **361 → 286**; short-port **328/638 → 155/309**; total **638 → 309**; production **1** (declared B1); dead **0**.
- 🟡 255 newly exposed production defects are strict xfails (`wave-20 parity defect: …`): gateway authority/settlement/watchdog, API idempotency/steer, managed-worker drain, CLI update/doctor/session, agent provider/pricing, MCP/browser/connectors, hosted-room/ACP onboarding.
- 🔴 Remaining: 286 absent + 309 short-port test symbols; 255 xfails.
- 🟡 No service restart for this test-only wave; no global E2E/release verdict.

## Wave 19 — 2026-10-21 (0 dead; 0 wave-18 xfails)

- ✅ Fixed 118 parity-exposed defects across reasoning, compression, safe-worker/MCP, gateway lifecycle, state/session, connectors/files, onboarding/config, TUI/hosted/approval/browser; the last (cron manual-run exit code) fixed separately.
- ✅ Measured: dead **0** (12 benign exclusions); production **1** (declared B1); total missing **638**; absent **361**; wave-18 xfails **0**; 43-file consolidated run **349 passed**; brand guard OK.
- ✅ Live: four units restarted; identify ready; `/chat` 200; orb waiter ready. No global E2E/release verdict.
- 🔴 Remaining: 361 absent + 638 short-port test symbols.

## Wave 18 — 2026-10-21 (0 dead)

- ✅ Landed: bot-chat authority FIFO + cron parking, hot-serve reserve/serve + single-application `one_turn_route`, local `review.summary` + reset-tip barrier + title parent revision, non-mutating export + duck-typed fanout drain, ACP launch flags + `gpt-6.1-sol`, detector FP classes, 58 parity files.
- ✅ Measured: dead **17 → 0** (13 benign exclusions); production **1** (declared B1); total missing **642 → 638**; absent **420 → 361**; wave-17 xfails **0**; brand guard OK.
- 🟡 119 parity-exposed defects are strict xfails (signed-thinking replay, compression telemetry/rollback, Gemini decode ceiling, MCP deadline, safe-worker policy, onboarding half-rebrand, queue/stop/settlement races, connector identity/files, session ledger/compaction, TUI onboarding/fanout).
- 🔴 Remaining: 361 absent + 638 short-port test symbols; 119 xfailed defects.
- ✅ Live: four units restarted; identify ready/epoch 7; `/chat` 200; orb waiter ready. No global E2E/release verdict.

## Wave 17 — 2026-10-21 (17 dead)

- ✅ Landed: write-file baseline (9 xfails→pass), shared metrics connector/tool_search + recommendation floor (7 xfails→pass), compaction events + auxiliary relay (call_role split fixed), inline bootstrap shape + left-core, agent plugins + skills-guard v10/plugin-guard v11, release admission (10 dead resolved) + `select_apply_target`, 28 test files ported.
- ✅ Measured on merged `main`: dead **27 → 17** (10 resolved, 0 new); production **1** (declared B1); total missing **766 → 642**; absent **448 → 420**; brand guard OK.
- 🔴 New defects xfailed strict (unported): ACP launch flags dropped; ultrafast catalog omits `gpt-6.1-sol`; bot-chat owner-read not parked/receipted; local viewer misses `review.summary`; resume reset-tip unknown admission; read-only export mutates `state.db`; title transfer parent revision fence; fanout drain concrete-`WSTransport` only.
- 🔴 Remaining: 17 dead (bot-chat authority/FIFO, hot-serve pair, `one_turn_route`, detector FPs); 420 absent + 642 short-port test symbols.
- 🟡 Wave 16 applied live; wave 17 restart follows the commit. No global E2E/release verdict.

## Wave 16 — 2026-10-21 (F5 ported; 27 dead)

- ✅ Owner rulings: B1 `_gateway_lock_handle` declared an exclusion (upstream-dead at the pin); F4 kept fatal (pin behaviour) and documented; F5 rejected — all 21 exclusion rows ported literally.
- ✅ Landed: f5-small (housekeeping, backup 3, ACP fingerprint, bot_relay 2, llamacpp, cron newlines, `legacy_digests`; `_tool_prefix` was already live), f5-release (source_releases 4, loop/heartbeat managers, resume refusal, classic launch policy), authority `adopt_agent` + its ported test, API canonical projection + clarify/resolve routes, 26-file test-parity batch, orb `ExecStartPre` display wait.
- ✅ Measured on merged `main`: dead **29 → 27** (2 resolved, 0 new); production missing **20 → 1** (declared B1); total missing **922 → 766**; absent **451 → 448**; brand guard OK.
- 🔴 Residuals: 27 dead (deferred groups in `TRIAGE.md` §Wave 15); 448 absent + 766 short-port test symbols; parity defects triaged but unported (write_file baseline, shared metrics connector rows, recommendation floor, compaction events, auxiliary relay, inline bootstrap identity, left-core, agent plugins, skills guard); orb installed unit not refreshed and no service restarted; frontend bundle still stale.
- 🟡 No service restart, nothing applied live, no global E2E/release verdict.

## Wave 15 — 2026-10-21 (29 dead symbols)

- ✅ Landed: API caller system/instructions + canonical stream; shutdown PID/lock ordering + admitted completion; compressed receipt + hosted work evidence; snapshot restore + frozen config credentials; shared approval snapshot + connectors guest identity; long-home control pointer/loop-tick witness/session reset/dashboard issuer/coding posture; inbound plugin-injection + turn-hygiene mixin inheritance.
- ✅ Dead **32 → 29** merged (0 new). All wave-15 branches merged; worktrees removed.
- 🔴 Residuals: `test_session_authority_cancel_settlement` needs `authority.adopt_agent` in `run_turn_runner.py`; `test_api_canonical_projection` API-lane-owned; 16 pre-existing connector-operation/managed failures; 29 dead = deferred architectural/release groups.
- 🟡 Live services were not restarted this wave; existing gateway is on the authority boot path.

---

## Wave 14 — 2026-10-20 (32 dead symbols)

- ✅ Landed: relay metadata handoff; coding-worktree note; Codex rotating ids; backup-cron keyword; per-skill plugin notice; launcher legacy alias; `request`/`request.cancel` order; cross-process skills index; HX013 sleep rule; four gateway-gap tests (production already conformed).
- ✅ Dead **34 → 32** merged (0 new). Test gap **525 → 492** absent (30 files/81 tests).
- 🔴 New defects: API caller system/instructions dropped; shutdown releases PID/lock before drain; compression receipt transcript; hosted work-evidence capture; snapshot restore drops gateway session; config credential recovery; admitted completion dropped; shared approval snapshot; canonical stream events; `tools.connectors.ensure_guest_identity`.
- 🔴 Remaining: 32 dead, 492 absent + 924 short-port tests, B1/F4/F5, retirement checklist.

---

## Wave 13 — 2026-10-20 (34 dead symbols)

- ✅ Landed: API admission/interrupted-run/`/chat`; overflow detach + attachment Path; `route_runtime` fallback + `@file` cwd; MSGraph admission + ACP no-MCP; HTTP lifespan/WS auth; `_compression_tip_on`, `SessionEntry.yolo`, terminal-retirement gaps.
- ✅ Dead **46 → 34** merged (12 resolved, 0 new; 6 deleted with exclusions). Test gap **566 → 536** absent (30 files/60 tests).
- 🟡 Combined-process-only isolation leak: `test_ingress_admission_off_loop` fails with leaked profile scope when run beside other files; passes alone and under `scripts/run_tests.sh` per-file isolation.
- 🔴 New defects: relay metadata handoff; coding-worktree prompt note; Codex rotated item ids; `backup_cron_prompts` `hermes_home`; per-skill plugin notice; launcher legacy alias; `request.cancel` ordering; cross-process skills index; 56 gateway behavior gaps.
- 🔴 Remaining: 34 dead, 536 absent + 914 short-port tests, B1/F4/F5, retirement checklist.

---

## Wave 12 — 2026-10-20 (56 → 46 dead symbols)

- ✅ Landed (`e79624c65`, `a0d165157`, `6e4f36cd9`, `a23e4621f`, `11fe1ce99`): api/runs helper dedup; hosted-room work-evidence test port; cron-health and profile-export test callers restored for `_metric`/`_seed_stores`; terminal-retirement test port; clarify interrupt withdrawal for unlimited waits + its `has_pending` test.
- ✅ Dead **56 → 46** (10 resolved, 0 new); all 46 remaining triaged at the pin in `TRIAGE.md` §Wave 12.
- ✅ Deletion recorded: `legacy_digests` (test helper) in `docs/FROZEN_TARGET.md`.
- 🔴 Newly exposed, xfailed: retired-row backfill via `update_token_counts`/`ensure_session`; reset-child delete leaves the logical parent; `prune_sessions` does not reclaim past-horizon retirement tombstones.
- 🔴 Blockers unchanged: hosted-room attachments/`input_context`; bot-chat authority/FIFO family; durable run admission + clarify/resolve-unknown routes; hot-serve (`serve_profile_runtime` durable recovery can double-admit); inbound/turn mixins; `completion_admission`; `one_turn_route`; release admission; HX013.

---

## Wave 12 — 2026-10-20 (46 dead symbols; brand strings fixed)

- ✅ Landed: reasoning-field rejection recovery; codex compaction attempt records; hygiene `trigger="gateway_hygiene"`; dead **56 → 46** (0 new); parity 25 files/48 tests (absent 596 → 571); user-facing `~/.hermes` guidance replaced with Qubit wording (`check_brand_half_rename.py` OK, 46 globals).
- 🔴 New defects: API admission alias, `prompt_attachments.Path`, `_compression_tip_on`, `SessionEntry.yolo`, `route_runtime` fallback, model alias, `@file` cwd, interrupted-run status, MSGraph admit, ACP MCP discovery, HTTP lifespan/WS, event overflow; plus three dead-12 xfails (late backfill resurrects retired session, reset-child delete leaves parent, tombstone prune).
- 🟡 Load-bearing `hermes` names remain and are allowed: `HERMES_*` env vars, the legacy home fallback (`_LEGACY_HOME_DIR`), wire-protocol keys (`hermes.status`, `hermes.run`, ACP `hermes` meta), upstream attribution/provenance, and tests.
- 🔴 Remaining: 46 dead, 571 absent + 897 short-port tests, B1/F4/F5 owner items, retirement checklist.

---

## Wave 11 — 2026-10-20 (56 dead symbols; retirement audit)

- ✅ Landed: API chat `_handle_message` seam + keyed Responses durable replay; strict web models; session-delete retirement; DELETE-mode `_read_ctx` deadlock; watch completion identity; HMWA signature; worker usage projection; `/stop`/`/new` durable follow-up cancel.
- ✅ Dead **73 → 56** merged (0 new); test gap **639 → 610** absent (29 files/67 tests).
- 📋 `docs/RETIREMENT-READINESS.md`: production gap = 10 symbols (9 declared exclusions + undeclared `_gateway_lock_handle`); audits use `~/upstream/hermes-agent`, not `.pre-retirement`; live identify is ready; frontend bundle stale.
- 🔴 Next wave: reasoning-field rejection recovery; codex compaction attempt record; hygiene `trigger="gateway_hygiene"`; B1 exclusion declaration (owner); remaining dead/test parity.
- 🔴 Owner: F4 control-socket fatal vs non-fatal; F5 exclusion sign-off; retirement checklist unassigned.

---

## Wave 10 — 2026-10-20 (73 dead symbols)

- ✅ Landed: cron transport-only + queued delivery (with the upstream owner-seam test port), internal-wake anchor, A2A `input_id`, `machine.facts`, notification-poller stop, memory-target contract, state transactional worker methods, compression `trigger=`, reasoning replay/carriers, skills-hub raw fetch, connector wire identity.
- ✅ Dead **85 → 73** merged (13 resolved; 1 new is the `cron_owner` pytest fixture, known FP). Test gap **683 → 660** absent (23 files/61 tests).
- 🔴 Next wave: `_ResponsesStream` durable replay; `web_models` strict coercion; session-delete admission/worker retirement; `_completion_delivery_identity` watch branches; `_hmwa_first_contact_notes` signature; API chat `_handle_message` seam; legacy desktop `_read_ctx` hang; managed-worker usage keys; messaging stop timeouts.
- 🔴 Remaining: 73 dead, 660 absent + 911 short-port tests, retirement, F4/F5.

---

## Wave 9 — 2026-10-20 (security parity + 85 dead symbols)

- ✅ Landed: cron give-up/pause, approval warnings crash, safe-worker guards, parked-auth retry, `/reload-mcp` content-aware, startup delegation restore, gateway SPA-token withholding, `retire_runtime_sessions`, native ingress trust, Discord role reauth, ACP edit-approval cwd/boundary.
- ✅ Dead **103 → 85** merged (0 new); test parity 25 files/79 tests (absent 730 → 704 on the branch).
- 🟡 Not merged: cron agent transport-only (`726144831`) regresses 18 pre-pin `test_scheduler.py` bodies; port the upstream owner-seam test first.
- 🔴 Next wave: internal-wake reply anchor; A2A `input_id`; `machine.facts`; TUI notification poller; `_memory_target_error` signature; cron queued delivery; `SessionDB` transactional worker methods; compression `trigger=`; reasoning replay/carriers; skills-hub raw fetch; connector wire identity.
- 🔴 Remaining: 85 dead, 704 absent tests, retirement, F4/F5.

---

## Wave 8 — 2026-10-20 (live boot applied; 103 dead symbols)

Full evidence in `docs/STATUS.md` (top entry).

- ✅ Live: gateway restarted onto the merged boot path; identify publishes `runtime_protocol=1`, `state=ready`, `session-authority-v1`; `/chat` session survived.
- ✅ Closed: list_sessions mixed-clock TypeError; ACP pre-editor credential binding; three bot-delivery gaps (profile scope, no fallback, stale-owner refusal). Dead **128 → 103** (0 new); test gap **756 → 736** absent.
- 🔴 New defects for the next wave: cron agent prompt preparation (should be transport-only); cron `CronExecutionUnknown` pause/give-up; approval warnings-shape unpack crash; safe-worker MCP spawn + plugin-load guards; `/reload-mcp` content-aware schema (3 call sites); gateway startup restore of undelivered delegation completions; parked MCP auth retry loop.
- 🟡 Bot delivery's full authority-only mailbox/relay rewrite is deferred (architectural; local mailbox queue and tests still in place).
- 🔴 Owner: F4 fatal vs non-fatal control-socket bind; F5 exclusions without sign-off.

---

## Wave 7 — 2026-10-20 (10 lanes; defects closed, 128 dead symbols)

Full evidence in `docs/STATUS.md` (top entry). Durable state:

- ✅ Closed: the 9 parity defects (memory `patch`, Alibaba refusal classes, TUI history identity, ACP read-only catalog, session-search read path, bot receipt lock, `mark_job_run(execution_id=)`, session-key namespace) and F2 (duplicate `_start_gateway_*` helpers). Theme callbacks were already correct on HEAD; the upstream test was ported.
- ✅ Measured on merged main: dead symbols **167 → 128** (0 new); absent test files **783 → 764**; `test_source_channel_integration.py` **23 failed → 33 passed**; 158 focused tests green.
- 🟡 Not live: boot/worker changes remain merged-but-not-running (no service restart).
- 🔴 New defects exposed by the parity lane, unmodified: (1) `gateway/session.py:1297::list_sessions` raises `TypeError` comparing naive vs aware `updated_at` when recovered UTC routes meet legacy local-time routes; (2) ACP credential binding is replaced after the editor path (`tests/acp_adapter/test_policy_identity_compat.py`).
- 🔴 Owner decisions still open: F4 control-socket bind failure is fatal in `run_bootstrap.py:855` (old body and `control_socket.py:191` say non-fatal); F5 exclusions added to `docs/FROZEN_TARGET.md` without sign-off.
- 🔴 Remaining: 128 dead symbols (deferred blockers in `TRIAGE.md` §Wave 7), 764 absent + 894 short-port test symbols, retirement.

---

## Wave 6 — 2026-10-20 (residuals + dead symbols + test parity + adversarial verify)

Full evidence in `docs/STATUS.md` (top entry). Durable state:

- ✅ Landed: `same_create_retry` + contract test (`5c578fcdd`); source-release test-stub sync (`b9e1a3b3b`); dead symbols **216 → 167** on merged main (0 new) incl. worker output-log port (`023b9e479`); 20 test files ported, absent tests **804 → 784** (`8f0e0fafe`); connectors-only reader + brand copy fixed (`74ecc8410`).
- 🟡 **Not applied live:** the boot/worker changes are still merged-but-not-running (no service restart by design).
- 🔴 **Owner decisions needed:** F4 — a control-socket bind failure is now fatal in `run_bootstrap.py:855`, while the old `run.py` body and `control_socket.py:191` call it non-fatal. F5 — the dead-symbol wave added exclusions to `docs/FROZEN_TARGET.md:51-55` (owner-declared table) without sign-off.
- 🔴 **Next structural lane:** F2 — seven `_start_gateway_*` helpers exist twice (`run.py` vs `run_bootstrap.py`) with divergent bodies; two tests import the stale copies (`test_multiplex_hot_serve.py:167`, `test_startup_restart_race.py:382`). De-dup carefully; `_start_gateway_replace_existing_instance` is live in both contexts.
- 🔴 **9 production defects found by the test-parity lane, unmodified:** memory single-op `patch` unreachable (`tools/memory_tool.py:104,136`; `qubit_cli/write_approval_commands.py:105`); Alibaba content-policy refusal classes (`agent/error_classifier.py:359`); repeated-answer history reconcile by `(role,text)` instead of row identity (`tui_gateway/server.py:3153`); theme callbacks absent (`tui_gateway/agent_callbacks.py:146`); ACP `list_sessions` creates storage / ignores read-only catalog (`acp_adapter/session.py:210`); session-search read path creates the DB (`tools/session_search_tool.py:629`); bot receipt reader lacks the writer lock (`tools/bot_live_delivery.py:459`); `cron.jobs.mark_job_run` lacks `execution_id` (`cron/jobs.py:2424`); duplicate session-key namespace inverse (`gateway/session.py:666` vs `qubit_state_keys.py:77`). Each has the upstream test named in `docs/STATUS.md`.
- 🔴 **Still open:** 167 dead symbols; 784 absent + 894 short-port test symbols; retirement.

---

## Wave 5 — 2026-10-20 (5 lanes merged; boot fix not live)

Full evidence is in `docs/STATUS.md` (top entry). Durable state:

- ✅ Merged on `main`: `49f749514` (scoped turn half + fanout overflow), `c7f5c7409` (3 security/correctness defects), `b0a3d8613` (titled session / welcome trial / owner prune), `bd4e2d913` (dead-symbol tranche 3 + 17), `f3a1e6898` (boot reservation + session authority; `worker.adopt` rung 4 on a scratch home).
- 🟡 **Not applied live:** the boot/worker changes are merged but the running `qubit-gateway.service` still executes the pre-merge code (no restart by design). A restart is needed to exercise it live; prove on a scratch home first if in doubt.
- 🔴 **Open residuals (pre-existing, named by the lanes, not fixed):**
  - ✅ Fixed on branch `fix/residual-gw-wave6` (`f33527445`): `same_create_retry` is defined in `qubit_state_local.py`, with both call sites' retry/conflict paths tested.
  - ✅ Already fixed in `main` by `6a8dbf5c1` (canonical contract module imported), pinned by `d4bd5e917`; the boot path now validates against `CanonicalSnapshot`, not `SessionCreateResult`.
  - `test_source_release_channels.py` / `test_source_release_probe.py` still have pre-existing failures unrelated to `_probe`/forward-only (later `_prepare_git_command` lambda signature, zip fallback, config-probe subprocess).
- 🔴 **Remaining milestone work:** 216 dead symbols (13 deferred architectural ports, evidence in `TRIAGE.md`); 1,691 test symbols / 804 files (non-blocking); retirement steps. Re-run `qubit_runtime/scripts/check_dead_symbols.py` and `scripts/audit_sync_completeness.py` rather than quoting these counts.

---

## 0. THE ONE THING THAT MATTERS MOST

**🔴 The entire session's work is UNCOMMITTED.**

- `git log -1` = `bd6ec9042 Add OmniRoute opt-in integration design spec`
  (2026-10-11 **08:08**). Nothing since — the session's last ~22 hours produced
  **zero commits**.
- `git status` shows **23 changed/untracked paths**, including every fix below:
  `voicebridge/qubit_compat.py`, `webui.py`, `agent.py`, `mcp_servers.py`,
  `voicebridge/kitchen.py` (new), `voicebridge/viking_studio.py` (new),
  `frontend/qubit-web/src/App.tsx`, `OpenVikingStudioPage.tsx` (new),
  `OmniRoutePage.tsx` (new).
- **Next action:** review the diff and **commit** (the owner's own
  `autobackup` branch / `auto-push repos` cron at 23:30 nightly only pushes
  what is committed). This is the highest-value action in the file — until it
  is committed, a crash loses everything and the next agent re-does it all.

---

## 1. Unfinished / at-risk items, prioritized

### P1 — Live verification gaps (things "done" in source but never seen working)

| # | Item | Where it got to | Evidence | Next action | State |
|---|------|-----------------|----------|-------------|-------|
| 1.1 | **Sidebar grouping / collapsible groups not seen rendering** | Source has groups (`App.tsx:398` `"Voice & Speech"`, `:407` `"Tasks & Scheduling"`, children at `:401`/`:410`); bundle rebuilt (`qubit-dist/index.html` 2026-10-12 09:00). Owner said *"sidebar menu still the same wtf"* twice (archive_006:171, archive_007:1) | Recurring complaint across 3 archives; each time answer was "hard-reload, asset hash changed" | Have an agent **drive a real browser** (Playwright was unavailable all session — "socket-path error") to `http://127.0.0.1:8890/chat`, hard-reload, and screenshot the rendered sidebar. Confirm group parents collapse/expand. | 🟡 |
| 1.2 | **OpenViking studio iframe never seen rendering** | `OpenVikingStudioPage.tsx` wrote + typechecks (0 tsc errors, archive_002:56); routes `/api/qubit/viking/studio-health` + `/studio-wiring` now exist in `viking_studio.py` | `viking_studio.py:37-38…138`; route gate `webui.py:1771` | Load `/open-viking` in a browser and confirm `:1933/studio` actually appears in the iframe (CSP is server-side-proxied but the iframe itself was never eyeballed). | 🟡 |
| 1.3 | **Kitchen backend wired but untested end-to-end** | `voicebridge/kitchen.py` exists (built 08:30); route `webui.py:1784` `POST /api/qubit/kitchen/analyze`; uses REA's `_rea_analyze_js` | `kitchen.py:147`, `:192`; `KitchenPage.tsx` modified | Paste a real repo into `/kitchen` and confirm the decompose→capabilities→plan pipeline returns results (not the old "UI SHELL ONLY"). | 🟡 |

### P2 — OpenViking memory stack (largely working; two loose ends)

| # | Item | Where it got to | Evidence | Next action | State |
|---|------|-----------------|----------|-------------|-------|
| 2.1 | **VLM switched to qubit-brain-vision** | `ov.conf` → `ollama/qubit-brain-vision:latest`, `think:false`, `num_ctx:32768`; config `vision.model: qubit-brain-vision` (line 243). Fixed the `empty_response` extraction failure | `~/.openviking/ov.conf`; `runtime/config.yaml:241-243` | None — working. Extraction proven end-to-end (real profile/preference/event files in store). | ✅ |
| 2.2 | **`memory.custom_templates_dir` guardrail** | Set in `ov.conf` → `/home/trick/.openviking/custom_templates`; drops the `avatar`/`introduction` fields that caused the model to **invent a fake avatar URL** | `ov.conf` `memory.custom_templates_dir`; archive_005:50 (proven across 4 clean extractions) | Verify the dir still holds the custom YAMLs and that the loader glob is **non-recursive** (a `memory/` subdir silently loads 0 schemas — pitfall hit in archive_005:50). | ✅ |
| 2.3 | **`每日节奏确认.md` invented Chinese event** | Was flagged as still in the store (archive_005:71,73) | `find` for it on disk = **absent** | None — gone. | ✅ |
| 2.4 | **Andrei Popescu contamination** | Test probe injected fake user persona → overwrote `identity.md`, created false `profile.md` + `preferences/andrei popescu/` (archive_004:108) | `find` = absent; store clean | None — cleaned. **Design risk remains:** OpenViking has no test/prod separation; any input becomes durable truth. Namespace writes before building Qubit Office (multi-bot). | ✅ (risk noted) |
| 2.5 | **Nested-GET 404 for Obsidian notes** | Root cause: `qubit_asgi.py:145` regex rendered `/notes/{name:path}` as `[^/]+`. Fix added: GET route `.+` + `h_plugin_obsidian_note_get` (`qubit_compat.py:9504`, `:16819`) | Route rows present in `qubit_compat.py` | Fix is in the tree but was awaiting a **restart** (archive_005:15). Service last started 08:48; confirm live: `curl /api/plugins/obsidian-memory/notes/<nested/path>`. | 🟡 |
| 2.6 | **`POST /refresh` bridge (Obsidian read staleness)** | Root cause: `_vault_caches` (line 139) populated once, cleared only by `invalidate_cache()`; `/refresh` was not bridged → read API served stale data | Bridge now present: `qubit_compat.py:9504` + `:16803` `h_plugin_obsidian_refresh`, proxy `:16754` | This was the **Qubit Office blocker** (write a note, other bots can't read it). Confirm live with a real write→refresh→read round-trip. | 🟡 |
| 2.7 | **QueueManager drain timeout** | `[QueueManager] Drain timeout for SessionC…` — commit queue not draining cleanly (archive_003:37) | Log line; not re-investigated | Low priority — extractions now land async (~1 min). Watch if extraction latency regresses. | 🟡 |

### P2 — Sidebar / IA (Decisions in force)

| # | Item | Where it got to | Evidence | Next action | State |
|---|------|-----------------|----------|-------------|-------|
| 2.8 | **Do NOT delete the pages** | Verified NOT to be useless across 3 rounds. `/qubit-talk` = voice console; `/webchat` = target of `/webchat` slash command + 3 voice commands (`voice_commands.py:8780`); 5 OpenViking pages = only UI for the local context engine; `/computer` = 975-line impl, 4 endpoints all 200 | archive_002:54,60,69; archive_007:57 | **Leave them.** If revisiting, the live risk is the voice-command + chat-route-contract tests, not the pages. | ✅ (ruled) |
| 2.9 | **Grouping: nothing deleted, only renamed/grouped** | `Talk`→"Voice & Speech", `Qubit Memory Backends`→"Memory Providers", dropped "Qubit" from WebChat; Tasks 5-flat → 1 parent + 4 children | `App.tsx:398,407`; archive_002:101 | Verify in browser (see 1.1). | 🟡 |
| 2.10 | **`/qubit-chat` kept for voice** | Owner ruling: "leave /qubit-chat cos we need that for voice" (archive_006:146) | `App.tsx` | None. | ✅ (ruled) |

### P3 — Tooling & hygiene

| # | Item | Where it got to | Evidence | Next action | State |
|---|------|-----------------|----------|-------------|-------|
| 3.1 | **graphify dropped** | Verdict: redundant with graft, needs an LLM, not in AGENTS.md, no MCP server, was eating ~1.65 GB | `graphify-out*` dirs **absent** from repo root; `.graphifyignore` untracked (new) | Confirm the CLI uninstall decision (`uv tool uninstall graphifyy`) if disk is tight. Don't rebuild. | ✅ (dirs gone) |
| 3.2 | **graft staleness** | `graft/INDEX.md` mtime 2026-10-12 08:10; `graft/` is 944 MB. Prior `graft build` was killed/restarted; `graft check` hung past 5 min twice | `graft/INDEX.md`; archive_006:99,118 | Run `graft build` to completion after the uncommitted changes land; investigate whether `graft` can **scope** to `voicebridge/` + `frontend/` (full scan of 28,904 files is why check/build hang). | 🟡 |
| 3.3 | **REA MCP registered** | `runtime/config.yaml:1067` `rea:` → `command: rea, args: [--mcp]`; 170 tools verified; parses JS/.NET without Ghidra | `runtime/config.yaml:1067-1070` | Registered by hand (sanctioned writer). Needs a **restart** to load into the running process (archive_006:206). | 🟡 |
| 3.4 | **69 "impeccable" skill files in .claude/.cursor/.gemini/.github/.kiro** | An `impeccable` bump 0.1.11→0.1.14 with a 20 MB binary appeared in the tree; flagged "don't let it ride on our commit" | archive_003:127 | Decide: separate commit or exclude. Check `git status` at commit time. | 🔴 |
| 3.5 | **`rea doctor` healthy:false** | Only the native-engine checks fail (hopper/ghidra/ida missing). `node` ✅ `host` ✅ | archive_006:181 | Install Ghidra only if native binary RE is needed; JS/Electron path already works. | ✅ (understood) |
| 3.6 | **Disk reclamation** | Freed ~6.6 GB (uv/npm/pip caches, qubit scratch, graphify bloat). Now `/` 118 G free, 72% used | `df -h` | **Still reclaimable, needs owner call:** ~3.9 GB of `qubit-aio-*`/fix branches (`restore/qubit-aio-full` has 1 uncommitted file); `.config/Code` 6.8 G; `.cache/qubit-pins` 3.6 G; `.wine-flstudio` 3.4 G (owner said delete; **still present**). Check each for unmerged work before deleting. | 🔴 |
| 3.7 | **AION2 = 82 GB of `.steam`** | Explained the "60 GB vanished" — the game install. Not a leak | archive_006:130 | None. | ✅ |
| 3.8 | **Rotate the sudo password** | Agent noted the owner's sudo password is in the session transcript (archive_003:127) | transcript | **Security follow-up — not yet confirmed done.** Rotate it. | 🔴 |

---

## 2. The "14 tests" — actual completion status

Owner sent the tests in three batches (archive_005:10 = 6 core + 3 enhancement;
archive_005:42 = 7 upgrade). The owner counted **"14 tests"** (archive_005:68).
Final tally as reported in **archive_005:71** and **:73**, cross-checked on disk:

**Batch A — 6 core stress tests**
| Test | Verdict | Evidence |
|------|---------|----------|
| 1 Recursive vault linking | PASS | `AI_Brain/Master_Brain_Map.md` (6,713 B) exists |
| 2 Context compression (<30-word L0) | PASS | 27 words, counted from disk |
| 3 Bi-directional schema sync | PASS (test) / **premise false** | inodes differ, no symlink — proven |
| 4 Deep hierarchy blind-query | PASS | `ALPHA-OMECRON-9` returned rank 1, score 0.720 — **but anchor deleted after** (not re-runnable) |
| 5 Ubuntu hardware ingest | PASS | `AI_Brain/Ubuntu_Hardware_Profile.md` (3,187 B) exists |
| 6 Memory sanity cleanup | PASS (0 deletions) | `AI_Brain/Memory_Sanity_Report.md` (2,787 B) exists |

**Batch B — 3 enhancements**
| Item | Verdict |
|------|---------|
| Enh 1 Autonomous watcher | PASS at the time — **but `~/vault_watcher.py` was deleted; not running now** |
| Enh 2 Dataview generator | PASS (block written) — **rendering unverified** (needs Obsidian Dataview plugin) |
| Enh 3 Self-evolution manifesto | PASS — `AI_Brain/Agent_Optimization_Manifesto.md` (5,837 B) exists |

**Batch C — 7 upgrades**
| Test | Verdict |
|------|---------|
| 1 Auto-pruning context optimizer | **NO-OP** — nothing was 72h stale (correct, but not a demonstration) |
| 2 Predictive task caching | PASS — `ov find` returned correct note (0.803); `Cache_*.md` files exist |
| 3 Local code sandbox | PASS — `AI_Brain/Draft_Script_Specs.md` + validated script |
| 4 Git-backed versioning | PASS — vault repo exists (`de700d2 agent(sync):…`), but only 1 file committed |
| 5 Chronos cron injection | PASS — `AI_Brain/System_Cron_Registry.md` (5,528 B) exists |
| 6 Cross-note conflict resolver | PASS — `AI_Brain/System_Conflict_Report.md` (8,786 B) exists |
| 7 Visual metric canvas | PASS — `AI_Brain/Live_System_Canvas.md` (4,946 B) exists |

**Truly abandoned / never ran (the honest gaps):**
- **Test 2 "Semantic Needle in a Haystack" (limbic)** — ❌ **NEVER RAN.** Required
  the `limbic` library, which is broken on this machine (964-byte tokenizer vs
  its 1024 floor). An agent substituted the plugin list endpoint — *not the test
  as written*. Owner accepted OpenViking covers the capability (archive_005:73).
- **Test 6 "Travel Planner"** — ❌ **NEVER RAN** in that batch (owner's message
  was truncated before the instructions). **Later DONE** in archive_006:12 —
  `AI_Brain/Travel/` has 6 files incl. `Rome_Trip_October_2026.md` (5,867 B).
  ⚠️ That run **edited `Point-A.md`** (md5 `710299f5…` → `308b5461…`); revert =
  delete lines 21–23 if unwanted.

**Sidebar / OpenViking items — completed vs abandoned:**
- **Completed:** OpenViking VLM fix, extraction pipeline, `ov` CLI CRUD, Obsidian
  **writes**, `custom_templates_dir` invention guardrail, studio backend routes,
  `/refresh` bridge (code), REA registration, graphify removal, save ~6.6 GB.
- **Abandoned / still open:** browser-render verification of the sidebar + studio
  page; the limbic Test 2; Obsidian read-staleness **live** confirmation; the
  3.9 GB branch cleanup decision; sudo-password rotation; and — above all — the
  **uncommitted working tree**.

---

## 3. Why this recurred, and the mechanism to stop it

**Root cause of the amnesia.** Each archive ends with a "Still open / needs you"
list (archive_002:161, 003:127, 004:108, 005:73, 006:206, 007:57) written into
the *chat transcript* — not into a file. The next agent, starting fresh, never
reads the prior transcript. So the same "needs a restart" / "still pending"
items re-appeared for days, and the owner saw "work stopped" as breakage.

**Smallest durable fix (this file).** `docs/OPEN_THREADS.md` is now the ledger.
The convention: **at the end of every turn that leaves anything incomplete,
append/update the relevant row here** — one line, with `where it got to`,
`evidence`, and `next action`. Cheap, greppable, version-controlled, and it
survives compaction because it is on disk.

**Agent rule (recommend adding to `AGENTS.md` — NOT yet applied; the file is
write-protected and the edit needs owner approval):**
> Before starting work, read `docs/OPEN_THREADS.md`. When you stop — for any
> reason: iteration cap, compaction, interruption — update it with what is still
> open and the exact next action. A turn that leaves work incomplete and does
> not update this file is an incomplete turn.

**Enforcement hook (cheap, optional):** the `auto-push repos` cron (23:30) could
append a diff-stat line + `git status --short` to a `docs/OPEN_THREADS.log` so
even an abrupt kill leaves a breadcrumb of the working tree's dirty state.
Not implemented here — recommend only if the agent rule alone proves
insufficient.

---

## 4. Office game frontend programme — session 2026-10-14

Working from `docs/game-office/frontend-game/README.md` (the audited baseline + rebuild plan).
Owner directive: *"apply and start"*, then *"verify and fix and continue"*.

| # | Item | Where it got to | Evidence | Next action | State |
|---|------|-----------------|----------|-------------|-------|
| 4.1 | **Frontend amendment applied** | Appended to the LIVING log `05-AMENDMENT-LOG.md` (§ Frontend amendment): C4 reaffirmed, C7 clarified, viewpoint-vs-relocation split, blanket source-string bans superseded, execution partition superseded, plus the T1–T6 test-change list. No C-rule or frozen contract edited in place | `docs/game-office/05-AMENDMENT-LOG.md` § Frontend amendment | None — done as the plan's F00 required | ✅ |
| 4.2 | **`docs/STATUS.md` does not exist** | Repo-context and several authority docs reference it; `test -e docs/STATUS.md` = **absent**, not merely unread. No substitute invented; resolving authorities named instead | `frontend-game/README.md` § Authority (updated 2026-10-14) | Owner: name the governing authority, or restore `docs/STATUS.md` | 🔴 |
| 4.3 | **F01 baseline + fixture done** | 9 office files archived with SHA-256 (`evidence/baseline-archive/`); `tower-recording.json` copied byte-identically (sha `fbb9a00c…`) with `PROVENANCE.md`; 606 sprite assets + the 7-module load order recorded | `evidence/F01-BASELINE-INVENTORY.md`, `fixtures/PROVENANCE.md` | None | ✅ |
| 4.4 | **F02 done and VERIFIED LIVE** | Three defects fixed in `qubit-office.js`: (1) listeners never bound — effect read `canvasRef.current` at mount while the loading branch renders no canvas; (2) Fit/Reset no-ops — `fitRef` overwritten by the live camera every redraw, and `fit`/`reset` set `_auto` while `redraw()` read `_autoZoom`; (3) inspector went stale — `setPick` stored the payload object | **Live browser probe after a bridge restart**: canvas listeners `[]` → 6; `wheel_changed_pixels` false → **true**; `drag_changed_pixels` false → **true**; panel age advanced `165547s` → `165548s` across a poll | None | ✅ |
| 4.5 | **F03 done** | `opts.state` threaded into `drawAgentSprite`, so the atlas resolves all twelve poses instead of falling back to walking/idle (`sprites.js:938-944` documents the seam) | `tests/test_office_interaction_lifecycle.py`; sprite + visual suites green | Atlas pose IDs not independently re-derived by the live probe — stated as the one F03 claim not pixel-proven | 🟡 |
| 4.6 | **F04 done — engine CHOSEN: Phaser 4.2.1** | Owner ruling *"best one with most features and newest and most capable to work with ai"* → `phaser@4.2.1` pinned exactly. MIT (Richard Davey / Phaser Studio), source unmodified, no Phaser code copied in. `PhaserSceneHost.ts` implements `SceneHost` beside the retained `CanvasSceneHost` fallback (one-argument swap). **Live browser proof**: Phaser 4.2.1 boots in Chrome with **zero errors**; `textures.createCanvas` / `getContext` / `refresh` all present and a written pixel reads back; canvas count 1 → 0 after `destroy(true)`. **Cost: 7.29 MB raw / 1.25 MB gzip** — ~500× the rest of the plugin; NOT promoted to the served entry, held by a test | `tests/test_office_game_packaging.py` (20 passed); `evidence/F04-ENGINE-DECISION.md`; decision recorded in `frontend-game/10-DECISIONS.md` | **Owner decision:** whether to promote `qubit-office.game.js` as the served entry given 1.25 MB gzip, or custom-build/lazy-load Phaser. Also: add Phaser to `THIRD_PARTY_NOTICES.md` before publication | ✅ (decision + host) / 🔴 (promotion) |
| 4.7 | **Tests added, full game suite green** | `test_office_interaction_lifecycle.py` (18), `test_office_game_packaging.py` (12), `test_office_game_adapter.py` (15), `test_office_game_navigation.py` (16); T2 C4-over-the-whole-plugin-dir in `test_office_tower_plugin.py`; `test_office_inspector.py` harness adapted (not weakened — both MUTATION tests still pass) | `61 passed` (the 4 new suites) and `273 passed` (12 office suites) | None | ✅ |
| 4.11 | **F05 done** | `game/types.ts` typed from the REAL recorded payload + `game/adapter.ts`: serialized abortable loads, revision fence, stale retention, visibility pause, provenance. Tests caught and I fixed 2 real defects (dispose left `loading` true; a failed read claimed a payload while reporting provenance `none`) | `tests/test_office_game_adapter.py`; fence falsifiable (disabling it fails the out-of-order test) | None | ✅ |
| 4.12 | **F06 done — BOTH halves** | `game/navigation.ts` pure reducer (5 place kinds, portal graph DERIVED from the real floorplan, deep-link encode/decode, capped Back, typed refusals) + `game/input.ts` input-context router (containment chain world ⊂ panel ⊂ modal ⊂ text ⊂ editor; innermost-first). Wired into the shell: `keydown` on the container, routed, applied via `travel`/`back`. **Two real bugs found by tests and fixed**: skipping the `lobby → floor 1` portal made the boardroom unreachable; the panel guard `!active.includes("world")` never fired because `world` is always the base context, so the world walked under an open panel | `tests/test_office_game_navigation.py` (16) + `tests/test_office_game_input_context.py` (16); 3 falsification runs (typing guard → 4 fail; portal skip → 1 fail; deleted binding → 1 fail) | None | ✅ |
| 4.13 | **Wiring test caught being a false positive** | `test_the_built_artifact_actually_wires_the_keyboard_and_navigation` originally asserted `"keydown" in src` — which passes even when only `removeEventListener` remains, i.e. on a completely dead keyboard. Strengthened to match `addEventListener("keydown",` by shape; re-falsified and confirmed it now fails on the dead-binding mutation | mutation: deleting the binding + re-running the strengthened assertion | None | ✅ |
| 4.8 | **Bridge restarted for verification** | `systemctl --user restart qubit-voicebridge.service`; MainPID 153843 → **281483**. Clean start, listening on 0.0.0.0:8890 | `journalctl --user -u qubit-voicebridge.service` | None — user's call was granted | ✅ |
| 4.9 | **The office API is `/agent/api/office/tower`, not `/api/office/tower`** | A bare `curl /api/office/tower` returns 404 and looks like a missing route; the SPA rewrites the `/agent` prefix (`webui.py:2484-2488`). With the session token from `window.__QUBIT_SESSION_TOKEN__`, `/agent/api/office/tower` returns **200** with real data | `webui.py:2484`; live 200 | Worth knowing before anyone debugs a "missing" route again | ✅ |
| 4.10 | **All work UNCOMMITTED** | This session: modified `05-AMENDMENT-LOG.md`, `frontend-game/README.md`, `60-IMPLEMENTATION-PLAN.md`, `OPEN_THREADS.md`, `qubit-office.js`, `qubit-office.bundle.js`, `tests/test_office_{inspector,tower_plugin}.py`; new `docs/game-office/frontend-game/` (+evidence, +fixture provenance), `plugins/qubit-office/game/` (7 files), `frontend/qubit-web/vite.office-game.config.ts`, `tests/test_office_game_{packaging,adapter,navigation}.py`, `tests/test_office_interaction_lifecycle.py` | `git status --short` | Owner: the pre-existing 43-file dirty tree plus these. Not committed — the owner's call (see § 0, still the top of this file) | 🔴 |

**Next in the plan:** **F08 (responsive shell, panels, settings) is PARTIAL** — see its STATUS block in
`60-IMPLEMENTATION-PLAN.md` for what landed and the four items still open (the world not growing to fill
the shell was the largest; it is now fixed and verified live). **F07 is done** (playable slice, 17 tests,
committed `186abf7d4`); **F09 (character roster, profile, dialogue shell)** and **F12 (operational
panels)** are DONE — see § 4.14 below.

### 4.14 — Current state of Qubit Office (re-verified 2026-10-14, evidence-backed)

VERIFIED by running, this session. "VERIFIED" below means the exact command was run and its output is
the evidence; "NOT VERIFIED" means it is claimed or plausible but was not exercised live.

| # | Claim | State | Exact evidence |
|---|-------|-------|----------------|
| 4.14a | **The REAL third-party office app is vendored** — `github.com/marmottajr/habblaud`, MIT, commit `4ccce2537472`, client build output only (server / Claude Code mod / Docker NOT vendored) | **VERIFIED** | `.venv/bin/python scripts/vendor_habblaud.py --check` → `ok: 77 files, **2147631** bytes, commit 4ccce2537472` (exit 0). `PROVENANCE.json` records source URL, commit, MIT licence and per-file sha256. Lives at `frontend/qubit-app/plugins/qubit-office/habblaud/`. **CORRECTED 2026-10-15:** this row previously read `--src /tmp/habblaud-full --check` and `2147125 bytes`; `--check` needs no `--src`, no checkout exists at that path, and the byte total had drifted (the tree is also now English-pinned, hence 2147631 not 2147637). |
| 4.14b | **The vendored app is served and renders** | **VERIFIED (served AND renders)** | `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8890/plugin-apps/qubit-office/habblaud/` → **200**. The body is the real Habblaud `index.html` (pt-BR, `<canvas id="world">`, module `bundle/main-DND_b4_E.js`). Bundle + an asset also return 200. **Pixel-verified** by headless-chrome probe: default `/qubit-office` frame reports `Habblaud Connected 4 rooms 10 agents` with **0 page errors**; an earlier probe of the same page counted **22,776 non-background canvas pixels across 162 tones** (a black/empty canvas would be one tone). |
| 4.14c | **Which implementation is the default on `/qubit-office`** | **VERIFIED — the VENDORED APP** | `game/entry.ts` mounts the vendored app by default; the hand-built shell is opt-in via `?shell=1`. Live probe (headless chrome): plain `/qubit-office` → **1 iframe**, src `/plugin-apps/qubit-office/habblaud/`, frame text `Habblaud Connected 4 rooms 10 agents`; `?shell=1` → **0 iframes, 2 canvases** (the old shell). NOTE: `manifest.json` line 11 still declares `"entry": "qubit-office.game.js"` — that is the plugin entry, and the *entry itself* chooses the app. Both statements are true at different layers; do not read the manifest as "which renderer you get". An earlier revision of this row claimed the hand-built renderer was the default — **that was measured before the inversion landed and is corrected here.** |
| 4.14d | **The default/fallback switch** | **VERIFIED — `?shell=1` opts back into the hand-built shell; `?app=1` is a compat alias that also wins** | `game/entry.ts:81`: `const wantShell = params.has("shell") && !params.has("app")`. **CORRECTED 2026-10-15:** this row previously claimed "the earlier `?app=1` form is gone". It is NOT gone — it is a deliberate backward-compatibility alias for bookmarks from the first Habblaud preview, and it *overrides* `shell` (`?shell=1&app=1` mounts the app). The vendored app is still the unconditional default. `tests/test_office_game_shell.py::test_the_default_renderer_is_the_app_and_the_shell_is_opt_in` now evaluates the real expression under node for all four param cases. |
| 4.14e | **F09 (character roster, profile, dialogue shell) is DONE** | **VERIFIED (tests pass)** | `tests/test_office_game_character.py` — real count in § 4.14g (run together with F12). |
| 4.14f | **F12 (operational panels, boardroom) is DONE** | **VERIFIED (tests pass)** | `tests/test_office_game_operational.py` — real count in § 4.14g. |
| 4.14g | **The office game suite passes** | **VERIFIED 2026-10-15** | `.venv/bin/python -m pytest tests/test_office_game_*.py -q` → **`212 passed in 110.04s`**, exit 0, **0 skipped**. **CORRECTED 2026-10-15:** this row previously read `211 passed`, and at an earlier point `3 failed, 209 passed` — the three failures were stale tests pinning the pre-rewrite contract of `entry.ts`/`office-api.ts` and were reconciled in `d50a56945`. F09+F12 alone: `pytest tests/test_office_game_character.py tests/test_office_game_operational.py -q` → `66 passed`. |
| 4.14h | **The vendored app is the DEFAULT renderer of the Office tab; the F00–F17 packets describe the fallback** | **VERIFIED 2026-10-15** | **CORRECTED:** this row previously called the vendored route a "PARALLEL track" with "no reconciliation document yet". Both parts were stale. The vendored app is the default at `/qubit-office` (see § 4.14c) and the hand-built packet renderer is the opt-in fallback (`?shell=1`). Reconciliation now exists: `docs/OFFICE-DOC-RECONCILIATION.md`, plus `docs/OFFICE-LIVE-VERIFICATION.md`, `docs/BROWSER-PARITY-FINDINGS.md`, `docs/FIREFOX-PARITY-FINDINGS.md`, `docs/OFFICE-ACCEPTANCE-AND-RISK.md`, `docs/VENDOR-REPRODUCIBILITY.md`, `docs/VENDOR-ATOMIC-PUBLISH-FIX.md`. The packets remain the plan of record for the hand-built renderer they describe. |
| 4.14i | **`docs/STATUS.md` exists** | **VERIFIED present 2026-10-15** | `ls -la docs/STATUS.md` → `6172` bytes. **CORRECTED:** this row previously stated the file did not exist and recorded its absence as a labelled unknown. It exists now (as of 2026-10-15 17:18). |
| 4.14j | **Work is COMMITTED; the tree is clean** | **VERIFIED 2026-10-15** | `git status --short \| wc -l` → **0**. **CORRECTED:** this row previously read **49** dirty entries with HEAD at `3d7989e36`. HEAD is now `fba27ca06` (through `c3b005f18` checkpoint → `ead2053b5` clarify/vendor/office rescue → `80f232080` A8 token fix → `baf6093f5` clarify tests → `fba27ca06` vendor preload assertions). |

### 4.15 — Office test toolchain: the `NODE_ENV=production` trap (2026-10-14)

`pytest tests/test_office_game_*.py` errors when `NODE_ENV=production` is set in the shell: `npm ci` /
`npm install` then defaults to `--omit=dev`, installs no devDependencies, and
`frontend/qubit-web/node_modules` loses `typescript` and `vite`. `scripts/build_dashboard.sh` also
`rm -rf`s that dir unless `KEEP_NODE_MODULES=1`. Two symptoms: the office suites used to echo
`N skipped` as a **false green** (fixed — they now error, see below), and the packaging suite failed
with `Cannot find module .../typescript/bin/tsc`. Recovery — set `NODE_ENV=development` first, then:

```
npm install --include=dev --prefix frontend/qubit-web typescript vite   # restore the tree copy
KEEP_NODE_MODULES=1 scripts/build_dashboard.sh                          # rebuild keeping node_modules
export QUBIT_TSC=/path/to/tsc                                          # or point straight at one
```

`tests/_office_toolchain.py` self-heals: when no `tsc` resolves it installs `typescript@5.9.2` into
`~/.local/state/qubit-voicebridge/runtime/cache/scratch/ts-tool` (outside the tree, so a dashboard build
cannot delete it) and the suites **RUN**. With `QUBIT_TSC_SELF_HEAL=0` and no compiler, every office
suite **ERRORS at collection** naming the exact install command — never a skip. Falsified both ways
2026-10-14 (hide `tsc` + `SELF_HEAL=0` → collection error; hide `tsc` + self-heal → `18 passed`).

**Intermittent test failure — ROOT-CAUSED AND FIXED 2026-10-15.** Running
`pytest tests/test_office_vendor_habblaud.py tests/test_office_assets_vendored.py tests/test_office_plugin_app.py -q`
once produced **`5 failed, 81 passed`**; four re-runs produced `86 passed` every time; no root cause was found
at the time. The root cause is now identified and repaired:

`scripts/vendor_habblaud.py::vendor()` **deleted the destination tree and wrote `PROVENANCE.json`
mid-assembly**, so any concurrent reader — including these tests, which hash the tree against that
record — could observe a half-generated directory. **Measured on the old algorithm: 0 of 90,818
concurrent reads were consistent; 19 were inconsistent.** The intermittent first-run failure was a
**correct detection of an inconsistent tree**, not a broken test.

The fix (commit `ca03150e8`) makes publish order the consistency barrier: the record is unlinked
first, every file is written, and the record is written **last** via temp-file + `os.replace`; `LICENSE`
is copied the same way. Full write-up: `docs/VENDOR-ATOMIC-PUBLISH-FIX.md`, including one residual
hole that is **deliberately not closed** (~1 in 600k reads can still catch an in-place file overwrite,
because `copytree` writes non-atomically). Treat the vendored-app hash assertions as **reliable but
still fenced against concurrent re-vendors** — and assert **exit code + file count, never the byte
total**, which drifts legitimately across rebuilds.

---

*Generated 2026-10-12 by mining session `20261010_005652_080bf0` archives
001–007. Re-verify any 🟡/🔴 row against the worktree before acting — status
claims here are as-of this date and the tree is still changing.*

---

## SESSION 2026-10-16 — 5-lane catch-up + rebrand ruling

**State verified on disk 2026-10-16 ~08:40.** Branch `pre-sync-worktree-snapshot`,
HEAD `2808e2a58`, tree clean, **85 ahead / 0 behind `canonical/main`** (a clean superset, not
a divergence). Tagged `session/2026-10-16-catchup`.

### 🔴 THE LOSS RISK: nothing is pushed

`git branch -r --contains HEAD` is empty — every commit below is **local-only**. Remote is
`canonical` → `github.com/cgraph-dev/Qubit-AIO.git`. Push before doing anything else.

### ✅ Landed this session (12 commits)

| Commit | What |
|---|---|
| `080514a2d` | **SUPERVISED_CHILD dual-read**: writers emit `QUBIT_*`, 10 readers accept both. Fixes the `venv_sync.py:308` split-brain. 22 tests; 7 proven red without the change. |
| `3301809e6` | lane-6 report (`REPORT-supervised-marker.md`) |
| `70260712c` | **`docs/REBRAND-SWEEP-PLAN.md`** — the 630-symbol sweep design |
| `63b458a41` | `scripts/upstream_drift_report.py` + pin reconciliation (reads `FROZEN_REV` from one home, fails closed; **did not touch** the `69948c0057` anchor — still 16 occurrences) |
| `73a78da84` | drift report doc |
| `2808e2a58` | `docs/DRIFT-REPORT-2026-10-16.txt` — verified, deterministic |
| `6db59dfeb` | **HEAD defect fix**: branch rows lacked `message_identity()`; ported from `sync-w24` `8efc0dd62`. Verified independently. |
| `6ee2adf0c` | Office memory-receipt fix (concurrent session's work, frozen + attributed) |
| `516a5390a`…`62e7a4518` | `scripts/check_commit_hygiene.py` + 27 tests + report |
| `d2c467e9a`,`1b21b26a1`,`b8cd9c233` | `sync-w24` safe subset (2 of 86) + manifests |

### Verified findings worth not re-deriving

- **Upstream drift = 3,895 commits, but only 298 genuine production-file additions.** 1,114
  we already carry (upstream merely newer); 127 deleted. The commit count overstates work ~5×.
  Re-run: `scripts/upstream_drift_report.py` (~9 min, deterministic).
- **`sync-w24`'s 86 "TAKE" paths: 84 are unsafe.** Proven: all 84 delete 1–67 non-blank HEAD
  lines, and 43 carry Hermes-branded branch-only content. `deferred.json` has per-path detail.
- **`sync-w24` is not a stale dead branch** — it carried a real fix HEAD never took
  (`8efc0dd62`), now landed. Re-read it for content, not only for conflicts.
- **Agent lane `catchup-1` went the INVERSE direction** (~140 `QUBIT_*`→`HERMES_*` in tests,
  treating drift as spec). Parked at `parked/catchup-1-hermes-direction` with a git note.
  Not salvageable under the owner ruling except one `lambda force, **kw` signature fix
  (recorded in the sweep plan).
- **`hermes_cli` test lane hit its iteration cap** at 338 failing (from 535). Unfinished —
  needs re-dispatch. Its orphaned edits are at `/tmp/preserved-ag1-leftovers.patch`.

### 🟡 Open

- **Push the branch.** Highest priority; nothing is backed up.
- **`hermes_cli` tests**: 338 failing remain (`qubit_runtime/tests/hermes_cli/`). Re-dispatch.
- **Rebrand sweep**: Phase 0 (manifest tool) not started. See `docs/REBRAND-SWEEP-PLAN.md`.
- **`check_commit_hygiene.py` reports 13 live violations** — the peer worktree dirt is
  expected; the `stranded_branch_commits` one is the push issue above.
- **Stale stash recovery**: another session's 590-line office WIP was found in `stash@{0}` and
  preserved to `/tmp/preserved-stash0-office-590lines.patch` (sha256 `4a16d9bc…`). **The stash
  stack is shared across worktrees — never bare `git stash pop` in a worktree you did not
  create.** Its owning session should reclaim it.

---

## COVERAGE GAP found 2026-10-16 (during the 8-lane dispatch)

**🔴 Root `tests/` — 904 files — is not covered by any current lane** (all 8 lanes target
`qubit_runtime/tests/*`). It is a real separate tree, not a symlink to `qubit_runtime/tests/`.

It has live failures. Sampled at `9facd1ca9`:

- `tests/agent/test_auxiliary_client.py::TestGetTextAuxiliaryClient::test_returns_none_when_nothing_available`
  fails: the test stubs `_read_nous_auth`, `_resolve_codex_credential_and_base` and
  `_resolve_api_key_provider` all to `None`, yet `get_text_auxiliary_client()` still returns an
  `openai.OpenAI` instance — so a **fourth resolution path** exists that the test does not stub.
  Likely a stale test (a route landed upstream) rather than a code bug, but that must be proven,
  not assumed: check whether the new path is legitimate and the test is behind, or whether the
  path should have been gated on credentials.

**Action for the next session:** dispatch a lane for `tests/` (root) with the same protocol as
lanes 8–11 (measure baseline first, per-class verdicts, isolation check, PROGRESS.md trail).
Also still uncovered: `frontend/` (TS/Vitest) and the `ui-tui` vitest suite.

**Why it was not dispatched immediately:** 8 lanes were already running and loadavg was 19.06
with 22 GB free. Adding a 9th heavy pytest lane risks an OOM-kill that would corrupt a
running lane's run, which costs more than the delay.

---

## 2026-10-16 (later) — restart recovery, a caught regression, and stale lesson

### The regression that validated the sweep plan

A lane renamed one env var to its canonical `QUBIT_*` name and added a dual-read alias
(`anon_auth.GUEST_ONBOARDING_ENV`). It **looked** correct and followed the documented
single-write/dual-read pattern — and **broke 20 tests** (baseline 1 failed → 21 failed).

Cause: it migrated the *reader* while the **writers and the tests still set the old spelling**.
Dual-read is only half a migration. Reverted as `ad2e66acc`.

**Rule for any future env-var rename (all three together, never one):**
readers, every writer (setenv / `.env` line / launcher / systemd unit / launchd plist), AND the
tests. Then report a **before/after failure count** — the harness makes this one run, and it is
what would have caught this in seconds instead of by hand.

### 🔴 HARD RULE: never bare `git stash`/`pop` in this repo

The stash stack is **shared across worktrees** and holds **13 entries from prior sessions**
(`stash@{0}` is a 590-line office WIP, preserved to `/tmp/preserved-stash0-office-590lines.patch`,
sha256 `4a16d9bc…`). A bare `git stash pop` collided with it **twice in one session** and produced
4 merge conflicts in files that were never mine.

To get a baseline without touching the stash: `git checkout HEAD~1 -- <file>`, run, then
`git checkout HEAD -- <file>`. Never `git stash`.

### Verified Phase 0 tooling (branch `agent/catchup-12`)

`scripts/rebrand_sweep.py` — runs, gates CI, honours the pin deny-list. Measured at `ad2e66acc`:

```
symbols=926 (hermes=670 qubit=256)  dual_spelled=91 (undeclared=88)
boundary=432   deny_list=18 files
```

So the plan's original figures (630 / 231 / 152) have **drifted** — recompute, do not quote them.
`--check` exits 1, listing 88 symbols spelling both ways in code with no declared dual-read.
Safety verified: the frozen pin `69948c0057` is still 16 occurrences in `scripts/`, and the branch
modifies none of the 18 deny-listed files.

### Landed during recovery (all pushed to canonical/main)

| Commit | What |
|---|---|
| `2c9bf297f` | **Fourth branch-copy path** carries `message_identity()` — sibling to CLI/workdir/Desktop. Falsified 3-red-without / 3-green-with. |
| `ad2e66acc` | Revert of the `GUEST_ONBOARDING` regression |
| `0b21c3a5f` | Phase 0 sweep tooling (recovered) |
| `7f2a2098c` | sync-triage hunk matrix harness |

Rescued-but-unlanded: a `QUBIT_GUEST_ONBOARDING` change that needs writers+tests moved with it.
---

## 2026-10-17 — Desktop vitest: node-builtin tests are dead in the jsdom project

**🔴 OPEN (documented, not fixed).** `apps/desktop/src/**` tests that import a `node:`
builtin cannot run under the `ui` vitest project, which pins `environment: 'jsdom'`.
Vite externalizes `node:` for browser compatibility and jsdom has no loader for it, so the
suite fails at import with `Error: No such built-in module: node:` — reported as `(0 test)`,
i.e. the file never even collects.

**Scale (measured).** 12 of the 14 `src/**` tests importing a `node:` builtin have no
`@vitest-environment` directive and are in this state:

```
src/app/chat/right-rail/preview-act.test.ts
src/app/chat/right-rail/preview-file-save-scope.test.tsx
src/app/right-sidebar/files/ipc.test.ts
src/components/assistant-ui/thread/system-message.test.tsx
src/components/assistant-ui/tool/inline-edit-persistence.test.tsx
src/components/pane-shell/pane-visibility.test.ts
src/components/ui/__tests__/no-native-title.test.ts
src/lib/speech-text.identifier-corpus.test.ts
src/plugins/hermes-bots/cron-prompt.test.ts
src/plugins/hermes-bots/group-chat-view.inline-code.test.tsx
src/plugins/hermes-bots/group-chat-view.wrap.test.tsx
src/plugins/hermes-bots/relay-deliver-budget.test.ts
src/store/nanostores-batch-guard.test.ts
```

Only `src/hover-variant.test.ts` is fine, because it imports **no app code** — a pure node
test that carries `// @vitest-environment node` and so runs correctly.

**What does NOT work (probed, not assumed).** A minimal reproduction (one file using
`node:child_process` + jsdom) was used to test each candidate; all still failed with
`No such built-in module: node:`:

- `test.server.deps.inline: [/node:/]`  ·  `inline: true`
- `ssr.noExternal: true`  ·  `resolve.conditions: ['node']`
- `test.pool: 'forks'`
- `test.server.deps.external: [/node:/]`
- `resolve.alias` mapping each `node:<m>` to `<m>`
- static **and** dynamic `await import('node:child_process')` inside a test body

So it cannot be fixed by a config knob. The two requirements are mutually exclusive in one
file: a `node` environment gives real builtins but no `window`; `jsdom` gives `window` but no
builtins. `// @vitest-environment node` alone swaps one failure for the other
(`ReferenceError: window is not defined` from the app import graph).

**The real fix (not done).** `cron-prompt.test.ts` needs both: it shells out (`spawnSync`) and
imports `./cron`, whose module graph reaches `src/store/onboarding-gate.ts`, which calls
`loadGate()` at import time and dereferences `window.hermesDesktop`. Hand-stubbing `window` in
the test fails twice over — vitest hoists static imports above any statement in the file, and
the graph then wants `window.addEventListener` and more (it pulls `src/sdk/index.ts`). The
prescribed fix is the one the root AGENTS.md gives for logic trapped in a god-file:
**extract the pure functions** (`routinePrompt`, `normalizedProfileName`, `routineInputError`,
`isLegacyDelegatedRoutine`, plus `shellQuote` and the three literals they use) into a light
`cron-prompt.ts` sibling with no React/SDK import, and point the test at that. `botsText()`
(from `./i18n`, which imports `@qubit/plugin-sdk`) is the coupling to break or pass in.

**Interim state.** `cron.tsx`'s delegation wrapper was rebranded to `qubit -p … chat` and the
test's assertion moved with it (commit `3338de83a`) — the pairing is correct, but the test
cannot execute until the above is done, so it currently proves nothing.

