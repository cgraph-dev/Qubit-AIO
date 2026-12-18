# QUBIT CITY — ULTIMATE PRODUCT, ARCHITECTURE, ART & IMPLEMENTATION HANDBOOK

**Version:** 1.0 · 18 December 2026  
**Audience:** The lead coding agent and its specialist implementation agents  
**Development targets:** `cgraph-dev/Qubit-AIO` and `cgraph-dev/Qubit-Office`  
**Production delivery:** `cgraph-dev/Qubit` (promote only through its established release procedure)  
**Purpose:** One definitive implementation specification, source audit, dependency-ordered backlog, and acceptance contract. This supersedes conflicting *product-direction* instructions in earlier City plans. It does not silently override security policies, licensing, repository contribution rules, or established execution invariants.

> **The owner operates a real AI organization by walking around a living pixel-art city and talking to its people. Qubit does the actual work. Habblaud provides the living workplace and terminal foundation. The thirteen reference projects supply organizational and specialist capabilities. Gradium Infinite Radio supplies the desired environmental quality bar. None of these is a reason to create a second assistant, fake work, or an unrelated dashboard.**

## Table of contents

1. [Mission and mandatory interpretation](#1-mission-and-mandatory-interpretation)
2. [Evidence, source scope, and corrections](#2-evidence-source-scope-and-corrections)
3. [Audit of Qubit-AIO, Qubit-Office and Habblaud](#3-audit-of-qubit-aio-qubit-office-and-habblaud)
4. [Target architecture and data ownership](#4-target-architecture-and-data-ownership)
5. [Organization, assistant, council and workflows](#5-organization-assistant-council-and-workflows)
6. [Agent runtime, staffing, terminals and workspaces](#6-agent-runtime-staffing-terminals-and-workspaces)
7. [Game world, room engine and art bible](#7-game-world-room-engine-and-art-bible)
8. [Native UI and interaction design](#8-native-ui-and-interaction-design)
9. [Building and department catalog](#9-building-and-department-catalog)
10. [All 13 reference repositories: capability contracts](#10-all-13-reference-repositories-capability-contracts)
11. [Persistent operation, memory, business and revenue](#11-persistent-operation-memory-business-and-revenue)
12. [Security, privacy, permissions, and licensing](#12-security-privacy-permissions-and-licensing)
13. [Dependency-ordered implementation checklist](#13-dependency-ordered-implementation-checklist)
14. [Tests, visual gates, pilots and definition of done](#14-tests-visual-gates-pilots-and-definition-of-done)
15. [Agent work allocation and handoff protocol](#15-agent-work-allocation-and-handoff-protocol)
16. [Source register and review evidence](#16-source-register-and-review-evidence)
17. [Start instructions for the implementing LLM](#17-start-instructions-for-the-implementing-llm)

---

## 1. Mission and mandatory interpretation

### 1.1 The product is an operating city, not a city-shaped status screen

Build a persistent AI-operated organization capable of working on software, services, research, documents, creative projects and approved real business operations. The owner is the human founder and final authority. The City is an interactive game-like control surface. Qubit is the agent runtime and tool execution backend. The business workflow continues with the City window closed when the host and authorized services remain available. On return, the City reflects actual activity, results, blockers and costs.

The desired workflow:

1. The owner enters the mansion (Billionaire Island / Island HQ), approaches the chief assistant, and talks normally by text or optional voice.
2. The assistant understands whether the request is a simple task, exploratory conversation, research assignment, project, business venture, or operational problem. Simple requests do not require a committee or artificial project setup.
3. When useful, it brings the right specialists into an actual council meeting. They independently research and reason, discuss differences, and produce evidence-backed proposals. The owner can join, interrupt, ask individual participants questions, or request a revision.
4. The assistant returns a coherent plan or recommendation and asks for approval only when required. An approved scope gives the team permission to execute bounded internal actions without repeatedly asking the owner about routine details.
5. The assistant/COO/department leads select or provision Qubit workers with relevant skills and permissions. Rooms, desks, teams and workspaces appear automatically from real assignments. Agents travel through the city and work in suitable buildings; do not make real execution wait for cosmetic walking.
6. Specialists use actual tools: files, browser, research, Git, code, shell, connected services, skills, MCP servers, plugins, and appropriately configured external engines. Their distinct identities, conversations, workspaces, task records and evidence remain inspectable.
7. Agents coordinate dependencies, meet as needed, review one another, correct failures, report progress and request assistance. Supervisor review and objective acceptance checks determine completion, not a worker's claim.
8. Deliverables land in a real project outbox and the owner receives a concise report. Authorized background maintenance and business operations continue with bounded budgets and verifiable results.
9. The owner supplies legal identity, company registration, credentials and sensitive approvals where needed. Revenue, customers, costs and commercial results are recorded from trustworthy external evidence; no promise of profit or fully autonomous legal operation is made.

### 1.2 Design hierarchy when requirements conflict

1. Truth, permissions, isolation, financial integrity and recovery.
2. Working Qubit-native execution and agent/organization continuity.
3. Owner's agent-first gameplay and actual deliverables.
4. Unified native Habblaud interface and coherent, high-quality playable interiors.
5. Additional reference-project capabilities and optional polish.

Do not sacrifice a working terminal to improve a screenshot. Do not retain a misleading fake business feature because its animation looks nice. Do not mark visual work complete merely because operational tests pass, or operational work complete merely because visual tests pass. Both are release gates.

### 1.3 Non-goals and explicit prohibitions

- No second competing general-purpose agent runtime, business task queue, accounting ledger, or unrestricted executor.
- No separate illustrated room preview beside the playable room; no scene buttons substituting for doors, characters and physical objects.
- No imported third-party dashboard or iframe as the primary experience. Optional diagnostic deep links are allowed.
- No generated collage of mismatched room images, inconsistent scale, perspective or inaccessible furniture.
- No demo activity labeled as live, fake paid revenue, invented customers, fabricated terminal output or simulated council presented as actual model work.
- No new global permission merely because a sprite walks into a building or a prop is placed.
- No blanket installation of the thirteen apps, cloning proprietary code, installing unreviewed talent packages or bypassing provider usage rules.
- No endless agent loops that spend tokens simply to make the city look busy. Idle/leisure simulation is cheap and separate from real work.
- No full rewrite, unnecessary changes to the production repository, deletion of user data, or publishing/force-pushing without authorization.

---

## 2. Evidence, source scope, and corrections

### 2.1 What was reviewed and what remains unverified

This handbook consolidates the owner's uploaded 304-line blueprint (`Pasted text.txt`), prior master directive, the eight supplied screenshots (city, original Office, agent drawers, live terminal and mansion split view), GitHub repository inspection, upstream READMEs and selected source/docs, and the publicly retrievable Infinite Radio page and room directory. All thirteen distinct reference repositories were individually inspected by README and/or tree; the main products received focused source-level review of their integration seams. Source identifiers are in §16.

**Important limitation:** this is a comprehensive product/architecture review and targeted source audit, not a claim that every source file in tens of thousands of files was read, that each upstream app was installed, or that the owner's local running installation was tested. The actual live Gradium hero/room image pixels were not accessible through the available text browser; the page and room links were verified, but a rendered visual capture must be done during Phase A. No images from unrelated sites are substitutes for the actual Gradium reference. The owner's description and screenshots establish the design requirement; proposed art details below are implementation targets, not claims about unobserved Gradium artwork.

GitHub default-branch snapshots may lag the developer's local changes. One supplied terminal screenshot explicitly shows a local branch ahead of `origin/main` by 36 commits, and the developer reported new Qubit/Paperclip/Strata changes and 47 passed tests, one skipped. Treat this as a report, not independent evidence. Inspect those local commits and the actual running versions before changing them. Do not reset the local checkout to the reviewed GitHub snapshot.

### 2.2 Critical discoveries that change the previous plan

| ID | Finding | Source | Correct action |
|---|---|---|---|
| F01 | The original Office is a live session visualizer with a functioning terminal and a procedural room/layout engine. | Habblaud source [H1–H5]; Office README, screenshots | Extend, do not replace. |
| F02 | Habblaud groups rooms by normalized working directory and project/worktree identity, not semantic task type. | `server/model/rooms.ts`, `shared/projects.ts` [H1–H2] | Add company/project/capability-based allocation on top. |
| F03 | Office venue rendering already reuses the original room builder, pathfinder and renderer through a private, disconnected snapshot. | `venueWorld.ts`, `venueSnapshot.ts` [O4] | Do not invent a third renderer. Refactor venue projection to combine authoritative occupancy with labeled ambience and retain simulation isolation. |
| F04 | Current venue styles frequently substitute themed installations and palettes into an Office-shaped layout. | `world/layout/venue.ts` [O4] | Build architectural room programs and geometry; palette swaps are insufficient. |
| F05 | The Mansion has UI shortcuts and forms; the screenshot shows a separate scene and generic inbox form. | User screenshot; `island-room.ts`, `island-hq.ts` [O4] | One navigable Mansion, agent-first conversation, context panels. Locate exact local split-scene code before removing it. |
| F06 | The existing `council.ts` animates two visitors passing a paper over a timed interaction. | [O4] | Retain only as optional ambient animation; build a real server-side meeting and bind its events. |
| F07 | Qubit-AIO already contains an organization store, worker seats, task queue, proposals, review, metered runner, receipts, budgets, autowork, and existing CLI. | [Q3–Q5] | REUSE these; earlier suggestions of building a completely new company engine would duplicate them. Extend missing semantics with migrations. |
| F08 | Office bridge already has native Qubit task assignment/run, model selection, terminal/history, approval/stop and optional background dispatch. | [O2], `server/sources/qubit.ts`, terminal source [O5] | Repair and expand the real bridge rather than adding a second local Strata text-only workflow. |
| F09 | The existing business plan's W1–W3 are marked checked; W4–W12 are open in the reviewed docs. | [O3] | Revalidate checked items; W4–W8 are the main product gap. Do not equate docs with runtime proof. |
| F10 | `ISLAND-HQ-PLAN.md` records a decision to avoid installing all 13 apps and use optional data exchange. | [O3] | Good anti-duplication decision, but too narrow if previews are treated as functional integration. Adopt capabilities with live contracts. |
| F11 | The older Qubit-AIO tree also contains embedded Office/game variants and extensive business design documents. | [Q2], [Q6] | Audit routes and launchers, designate the standalone City as primary, prevent duplicated active UIs/authority. Retain compatibility where needed. |
| F12 | Current main-branch OpenCognit Desktop is proprietary; the discontinued MIT platform lives on `legacy`. | [R09] | No code port from proprietary app; evaluate clean-room behavior or license-compatible legacy source. |
| F13 | Obsidian Releases is a distribution/community registry, not the Obsidian source. | [R07] | Use compatibility metadata only; Obsidian itself is optional. |
| F14 | The supplied references list duplicates Obsidian Skills; the actual plan identifies OpenViking as the thirteenth distinct project. | Original blueprint lines 290–304; [O3] | Maintain exactly 13 distinct reference IDs. |
| F15 | License compatibility is not uniform: Qubit original material is described as non-commercial, Office is MIT, OpenViking AGPL-3.0; other dependencies differ. | [Q1], [R08], [R09] | Resolve commercial usage, redistribution and asset licensing explicitly. |
| F16 | The screenshot shows an approval form under a simple greeting. | Owner screenshot | Separate chat, proposal, executable task, and approval; do not manufacture approval cards for ordinary messages. |

### 2.3 Preserve what the developer did correctly

Keep original terminal UX, live provider connections, map and existing venue interactions, sidebar identity, source-specific status, session discovery, original Habblaud art attribution, native Qubit dispatch/review mechanisms, local-first service separation, secure bridge discovery, budget and receipt safeguards, explicit demo/live separation, and existing passing tests. Existing basic company editor, room notes, import parsers, search and export functionality can serve as migration inputs. Do not delete these indiscriminately.

### 2.4 Current milestone truth table (not a completion score)

| Capability | Reviewed evidence | Status to start |
|---|---|---|
| Original Office rooms, sidebar, terminal | Source and owner screenshots | Preserve; retest live |
| City overview and venue navigation | Source and screenshots | Existing; visual coherence gaps |
| Native worker execution | Qubit source + bridge docs | Implemented primitives; local end-to-end verification pending |
| Qubit organization/finance/task/review | Python source modules | Substantial foundation; check profile/company scope and API exposure |
| Background autowork | `autowork.py` and dispatch docs | Implemented mechanism; disabled by default; qualify company use |
| Mansion HQ | Forms, shortcuts, scene screenshot | Partial; redesign in world |
| Real council | Visual `council.ts`, open W5 | Missing/partial in reviewed path; inspect unpushed work |
| Company task graph and delegation | Open W6; Qubit task primitives | Extend existing primitives; do not assume complete |
| Role registry, hiring, scope | `org.py`/Qubit skills; open W4 | Partial; enforce stable identities and capabilities |
| Persistent room allocation across City | Original auto rooms; private venue snapshots | Partial; unify stable assignment projection |
| Business pilots/revenue | W9–W12 unchecked; reported local work | Not independently demonstrated |
| All 13 integrations | Existing docs cover imports, searches and exports | Partial/design; qualify each separately |
| Infinite Radio grade art | Owner screenshot mismatch | Major open work; capture actual visual reference |

---

## 3. Audit of Qubit-AIO, Qubit-Office and Habblaud

### 3.1 Qubit-AIO: actual execution and business foundation

Qubit-AIO is the active development source of the personal Qubit agent. The `Qubit` production repository is a delivery stage of the same product, not another runtime. The architecture describes a local-first Python runtime, CLI, dashboard, voicebridge, gateway, tools, skills, plugins and model/provider selection. The adapter registry is primarily a registry/documentation scaffold; the actual discovery lives in runtime code. Do not mistake registering a YAML entry for installing a functional adapter. [Q1–Q2]

| Existing seam | Reviewed behavior / source inventory | Required work |
|---|---|---|
| `qubit_runtime/run_agent.py`, `agent/runtime_port.py`, `agent/runtime_native.py`, `agent/runtime_registry.py` | Runtime facade and engine-neutral turn contract; native engine; diagnostic engine paths may differ from actual product chat/gateway paths | Route City execution through verified production-equivalent seat/worker path. Reuse typed turn events and cancellation where supported. |
| `qubit_runtime/tools/skills_tool.py`, `qubit_runtime/qubit_cli/plugins.py`, `plugins_discovery.py` | Profile/bundled skills and plugin contribution discovery | Effective capability manifest per seat, versioned skill onboarding and evaluations. |
| `qubit_runtime/tools/mcp_tool_discovery.py`, `mcp_tool_registration.py`, `registry.py` | Configured MCP discovery/registration and tool registry | Expose actually available, permitted and healthy capabilities; tool-specific scope, approval, data-flow metadata. |
| `adapters/README.md`, `registry.yaml`, `registry.py` | Five extension seams: skills, plugins, MCP, channels, tools | Use these, adding executable integration code behind real seams. Do not create a duplicate plugin loader. |
| `voicebridge/office/store.py` | Existing SQLite `office.db`, schema `qubit-office/3` in reviewed source; append-only ledger triggers, views, migrations, profile-relative state | Add or migrate company-scoped fields/relations transactionally; backup and verify; never create a second authoritative business DB without an explicit migration. |
| `voicebridge/office/org.py` | Departments, rooms, hiring, seats, supervisor tree, span and cycle validation; current rules CEO root, max span 7, chain limit | Extend/reconcile with company/portfolio hierarchy, assistant and role templates; retain no-cycle/self-review invariants. |
| `voicebridge/office/work.py` | Task creation/claim/review/rework, machine-checkable exit check, real run attribution and turn budget | Add dependency graph, plan revision, evidence, company/workspace binding, review policies and document-task checks. Map states rather than blindly rewriting them. |
| `voicebridge/office/dispatch.py` | Select eligible worker, claim, budget, real turn, exit check, review; explicit reviewer verdict | Add durable idempotency, dependencies, task-specific capability admission, bounded parallelism and reconciliation. Keep exit-check security. |
| `voicebridge/office/runner.py` | e-stop → consent → admission → receipt → execution → finish/settle, real events/artifacts; cost in cents plus finer evidence | Preserve ordering; add run/event correlation, stream bridge, workspace and effective policy revision; handle unknown usage honestly. |
| `voicebridge/office/task_proposal.py` | Proposal is separate from task; approval by one level above turns it into ordinary task; caps pending proposals | Connect council and proactive opportunities to proposals instead of automatically treating chat as authorization. |
| `voicebridge/office/autowork.py` | Existing bounded cron-shaped tick, opt-in and off by default, uses existing budgets/run path | Extend company scope, scheduled work, sleep/quota-aware priorities and report. Never start a competing loop. |
| `voicebridge/office/receipts.py`, `ledger.py`, `consent.py`, `envelope.py`, `caps.py`, `escalation.py`, `messages.py`, `review.py`, `agent_memory.py`, `business.py`, `agency_org.py` | Modules present in tree; some responsibilities documented in runner/org/CLI | Inspect live call sites and tests before editing; reuse existing policies, accounting, inbox, business and memory primitives; close gaps with evidence. |
| `voicebridge/office/world/`, `room_layout.py`, `seating_plan.py`, `tower_stream.py` | Existing world/domain projection modules present | Decide what remains canonical geometry vs Office projection. Do not create a second room identity system. |
| `voicebridge/cli.py`, `tests/test_office_cli_completeness.py` | Existing CLI; docs record 84 verbs tested for parser/dispatch/gate wiring in a hermetic store | Expose needed authorized operations through existing bridge/API; extend CLI only if necessary. A CLI wiring test is not a real provider run. |
| `frontend/qubit-app/plugins/qubit-office*` | Legacy/alternate embedded Office surfaces in tree | Reconcile deployment/launcher; standalone Office is primary city. Inventory real users of old surfaces before deprecating them. |

**Major architectural correction:** earlier discussions treated Qubit as only an LLM tool executor and suggested creating company orchestration inside the Node UI server. That would miss the actual `voicebridge/office` implementation. Use the Qubit office domain as the canonical business execution spine. Keep existing service boundaries and extend its missing company/project/meeting features there or through explicitly owned adjunct tables/services. The City Node server is a local presentation/bridge server, not a second business runtime. If audit reveals a current newer canonical service already exists, adopt it via an explicit ADR and migration, not a new parallel database.

**Specific risks to inspect:** profile-level versus company-level permissions; task exit-check commands and safe CWD; whether direct chat and worker dispatch use the same tools safely; per-seat memory and transcript isolation; how autowork handles reviewer outcomes, unknown receipts and restart; whether store migration limits (e.g. 5 floors) incorrectly constrain City geometry; provider quotas vs dollar spend; whether the locally reported Strata runner uses the full native Qubit tool path or a text-only shortcut; production/development drift. Do not infer correctness from module names.

### 3.2 Qubit-Office: actual City implementation

Office is TypeScript/Node/Vite/Canvas based, with a local server, original Habblaud-derived session visualization, provider hooks, map and venue extensions. Package metadata declares Node 22.12+, `vitest`, Playwright tooling, xterm packages and optional `node-pty`. The server binds to loopback by default. Qubit uses private local discovery or explicit bridge token, and selected profile/account mapping. [O1–O2]

| File / group | What was found | What to change |
|---|---|---|
| `README.md`, `QUBIT-INTEGRATION.md`, `AGENTS.md` | Live workspace, Qubit worker seats, standalone app and original World truthfulness contract; docs distinguish demo | Preserve launch, discovery, supported providers, attribution, i18n and truthful public World data. |
| `server/sources/qubit.ts`, `qubit-discovery.ts` | Qubit source polls roster, maps status, binds profile, proxies actual sessions | Add company/seat/task/run IDs and capabilities through versioned bridge, verified ownership; support event replay and typed unavailable states. |
| `client/src/ui/terminal.ts`, `qubit-terminal.ts`, `qubit-tasks.ts`, `pty.ts`, `ptypane.ts`, `ptyapi.ts`, `server/http/terminal.ts` | Original rich floating transcript, live SSE, tool result grouping, history, task panel, Qubit deep link and optional PTY | Centralize all agent interaction on this existing system. Add native chat mode, actual shell only with proper scoped PTY capability, workspace/deep links and meeting transcript reuse. |
| `client/src/ui/town/island-hq.ts` | Company dialog, assistant/departments and explicit separate message requests; filters usable workers by permissions and scope | Replace owner-as-dispatcher with assistant-driven workflow; maintain editable company settings as secondary panel. |
| `client/src/ui/town/island-room.ts` | DOM overlay buttons for ledger, board and guide and character shortcuts | Move physical props into room scene/interaction registry; DOM accessibility layer can mirror their real hit targets, not become unrelated controls. |
| `client/src/ui/town/venueWorld.ts` | Private OfficeStore feeding original world renderer; creates/destroys local venue scene | Keep core renderer; remove duplicate preview presentation, merge layout/cast projection with stable backend room assignments and explicit ambience. |
| `client/src/ui/town/venueSnapshot.ts` | Creates local synthetic venue room IDs, pinned desks, guests, overflow floors; only visitors in local simulation | Use stable real room/workspace/occupancy records when live; unify map, room, sidebar and agent state. Keep pure simulation in demo/leisure namespace. |
| `client/src/world/layout/venue.ts`, `departmentRoom.ts`, `departments`, `grounds`, `venuePalette.ts`, `render/venueHorizon.ts` | Existing venue-specific palettes, exhibits, installations, backgrounds | Build actual distinct room programs with real geometry; reuse asset/render primitives. Windows/horizon should belong to wall geometry, not independent viewport. |
| `client/src/ui/town/council.ts`, `councilNote.ts` | Timed visual exchange / meeting-related presentation | Render actual meeting participant state; do not let visual timer create business decisions. Keep leisure chat distinct. |
| `client/src/ui/town/desks`, `floors`, `mission`, `business`, `business-access`, `recruit`, `signals` and `server/model/business-accounts.ts` | Existing company/room UI and access helpers; reviewed docs describe local notes and account-specific business records | Audit actual persistence; migrate browser-local authoritative assignments/notes to Qubit company domain; maintain import conflict previews and manual override. |
| `shared/companies`, `shared/types`, `server/model/office`, `client/src/net/store` | Existing schema and session snapshot path | Extend shared versioned projection; avoid changing existing provider semantics unnecessarily. |
| `docs/city/BUSINESS.md`, `ISLAND-HQ-PLAN.md`, `ISLAND-IMPORT.md`, `ISLAND-SOURCES.md`, `ISLAND-MEMORY.md`, `ISLAND-EVIDENCE.md`, `ISLAND-USAGE.md` | Current roadmap and reference connection guides; read-only search/export/parser behavior | Keep historical checklist IDs, link them to the new backlog. Upgrade from informational interfaces to tested capability workflows. |

Some paths above are module stems where the exact filename/extension must be verified on the current checkout. The locally shown right sidebar may contain unpushed code not present in the remote tree; locate its component and layout owner with a search for the visible labels (`Local Strata`, `Review evidence`, `Approve step`, `Billionaire Island`) and trace the actual rendering path before patching. Never assume that the uploaded local screenshot is identical to GitHub main.

### 3.3 Habblaud baseline: what makes original rooms and terminals work

Reviewed exact imported baseline `marmottajr/habblaud@3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587` as recorded in `QUBIT-INTEGRATION.md`. [H1–H5]

- `server/model/rooms.ts`: normalize CWD/file URI, allocate stable room slots, reuse freed slots after a cooldown and disambiguate duplicate display names. This is automatic *workspace* grouping, not a semantic task classifier.
- `shared/projects.ts`: `projectRoot()` folds Claude/Codex worktree paths into project root; `groupProjects()` associates rooms and main sessions; `onlyProject()` filters to a project's actual agents/rooms. Be careful with path case on Linux when extending the existing behavior; test real path semantics and symlinks.
- `client/src/world/layout/room.ts`: deterministic seeded variations, 16×12-tile original project room template, six face-to-face workstations, meeting corners, wall items, chair/desk spots, floor, walls, doors and walkable area. This is a working *layout language*, not a mandate that every city building must be 16×12 or use six desks.
- `client/src/world/layout/builder.ts`: `AreaBuilder` builds absolute coordinates from local tile coordinates; floor/rug/wall/furniture definitions; explicit seating/interaction spots, walkable and blocked regions, depth sorting bias. Extend these concepts so distinctive rooms have coherent geometry. Preserve deterministic identity and testability.
- `layout/building.ts`, `corridor.ts`, `geometry.ts`, `types.ts`, `sim/room-state.ts`, `sim/behavior.ts`, `sim/character.ts`, `sim/steps.ts`, `sim/spots.ts`, `sim/elevator.ts`: source paths present; trace their actual rendering and state invariants during Phase A. Maintain navigation, agent placement, elevators, work/idle status and provider-driven behavior.
- `client/src/ui/terminal.ts` and `server/http/terminal.ts`, source-specific terminal code: preserve original terminal component model and server interfaces; separate live session, ended historical session and optional shell. The terminal the owner likes is a transcript/action interface, not proof that every provider supports arbitrary PTY or cross-provider session resumption.

**What to take from upstream:** room identity, path grouping, deterministic generation, coherent collision/spot model, actual session binding, reusable terminal design, live provider events, window/sidebar behavior and regression tests. **What to add:** semantic room selection from approved tasks, company/team scope, variable dimensions, template families, connected rooms, real meeting occupancy, higher-quality art, interactive objects, full operational panels. Do not copy upstream's limitations as product requirements.

---

## 4. Target architecture and data ownership

### 4.1 One coherent stack

```text
 Human owner / controller
          │  chat, voice, click, inspect, authorize
          ▼
 QUBIT CITY (Qubit-Office, native Habblaud-style UI)
 city/world ── real room/agent projection ── sidebars + floating terminals
          │  authenticated commands / snapshots / replayable events
          ▼
 Office local Node bridge (provider adapters, safe launch, presentation)
          │  private local transport, negotiated capabilities
          ▼
 QUBIT-AIO business/organization domain (extend voicebridge/office)
 goals → plans → proposals → approvals → task DAG → review → outcomes
 organization / meetings / schedules / audit / ledger / tenant policy
          │  native worker admission / same execution path
          ▼
 Qubit agent runtime (models, skills, plugins, tools, MCP, browser, files)
          │  bounded tools, credentials and authorized services
          ▼
 projects / repositories / artifacts / verified real-world integrations
```

Paperclip, OneManCompany, StarNet, Autonomous Company, etc. inform or extend the middle layers through verified adapters. Obsidian and OpenViking support knowledge. Clipy, OpenMAIC and Vibe-Trading are specialist tools. External agents may execute through authorized Qubit provider adapters; the company still uses one task authority. No presentation component can directly mutate company state by modifying its visual snapshot.

### 4.2 Authoritative ownership (proposed; audit existing mappings first)

| Domain | Authority | Projections / interoperability |
|---|---|---|
| Human identity, company membership and action policy | Qubit authenticated profile + company-scoped domain (migrate existing Office account mapping) | City controls, authorized external adapters |
| Company, business/legal entity, goals, plan revisions, department, role, staffing, meetings, tasks, dependencies, review, schedules | Qubit Office domain store; extend existing SQLite and commands | City boards, optional Paperclip mapped mirror/API |
| Execution session, tool calls, output, actual provider identity | Qubit runtime / authorized provider adapter | Office terminal, task run evidence |
| Run receipts, budgets, financial entries | Existing Qubit ledger/receipts and verified accounting connectors | Finance panels, reconciled Paperclip cost mirror |
| Agent capability registry | Qubit runtime effective config + policy + health | Agent drawer, HR, tools catalog |
| Art/layout templates, camera, selected panel and local UI preferences | Qubit-Office versioned world/UI state | Renderer; never grants rights |
| Real room assignment and occupancy | Company room allocation records and active session/meeting state | Map, sidebar and one world renderer |
| Canonical decisions, artifacts and record revisions | Company store + scoped workspace | Markdown/Canvas export, OpenViking indexed copy |
| Leisure/decorative state | Local presentation namespace | Not included in live task/finance/public World records |

If Paperclip is later chosen as the actual task/organization authority rather than a mirror, design and approve a full migration with a single scheduler, single ownership map, rollback and conflict resolution. Do not have Paperclip and Qubit independently claim the same tasks. The default recommendation is Qubit owns execution and tasks; Paperclip capabilities are reused via native logic or a controlled adapter.

### 4.3 Persistent record contract

Reuse existing IDs/tables where possible. New names below are logical contracts, not instructions to create duplicate schemas.

| Record | Minimum attributes / invariant |
|---|---|
| Tenant/owner/company/legal entity | stable IDs, authenticated subject, region, currencies, data/retention policy, legal setup status; all records scoped |
| Goal/project | company ID, owner, brief, success measures, priority, status, budget, artifact root, external issue IDs |
| Plan revision | immutable version, goal, tasks, assumptions, acceptance checks, permissions, risk, maximum spend, decision link; material edits invalidate approval |
| Agent/seat/role | stable identity and profile, charter revision, effective model/tools/skills, manager, company scope, status, concurrency and budget; visitor and real principal distinct |
| Workspace | canonical resolved path or authorized remote root, repo/branch/worktree, company/project, access grants, file lock policy, artifact storage |
| Building/room/desk | stable venue/template/room IDs, company/project/capability, capacity, allocation revision, seats, physical geometry reference; visual positions are not security grants |
| Meeting | meeting ID, company/project, initiating agent, agenda, participants, room, permissions, round limit, deadline, message IDs, report, dissent, action items |
| Task and dependency | plan revision, assignee/supervisor/reviewer, scope, capabilities, priority, explicit checks, input artifact revisions, attempts, deadline, task state and dependency edges |
| Run | task ID, actual seat, provider/profile/session/turn ID, attempt number, start/end, policy revision, lease, event cursor, outcome, artifact and receipt links |
| Artifact/review | content hash, path/URI, type, author, run, task, revision, review checks/results, reviewer and decision; do not overwrite accepted evidence |
| Approval | exact action and immutable request revision/hash, actor, scope, cost, destination, policy, expiry, decision, idempotency token; old approval cannot authorize changed action |
| Schedule | company/goal, allowed operation, timezone, next run, cadence, cap, quiet hours, max attempts, pause/stop, active lease |
| Event | monotonic event cursor, stable event ID, aggregate/revision, actor, correlation/causation, company, timestamp, safe payload |
| Memory | source ID/hash, company scope, author, revision, provenance, validity, sensitivity, index/URI, supersession, deletion propagation |
| Ledger/receipt/revenue | source, amount/currency/precision, company, run/transaction IDs, type, estimated/reserved/settled/unknown, reconciliation and correction records |

### 4.4 Command and event interfaces

Extend existing bridge/CLI with typed, versioned equivalents of these commands. Names below are proposed logical commands; inspect existing endpoints before inventing routes.

```text
assistant.send / assistant.resume
company.get / company.list / company.pause / company.resume
meeting.create / meeting.invite / meeting.respond / meeting.cancel
plan.propose / plan.revise / approval.decide
staff.find / staff.provision / staff.assign / staff.release
task.create_from_plan / task.claim / task.start / task.cancel / task.review
workspace.open / terminal.attach / terminal.send / terminal.stop
room.allocate / room.assign / room.release (authorized projection commands)
schedule.enable / schedule.pause / schedule.run_now
artifact.list / artifact.open / memory.search / report.get
```

Each mutation includes authenticated actor, company, expected revision, idempotency key and correlation ID. Server derives real permissions; browser cannot supply an actor identity and become it. Event examples: `meeting.invited`, `meeting.turn_completed`, `plan.approved`, `task.created`, `task.claimed`, `run.started`, `tool.completed`, `artifact.recorded`, `review.rejected`, `task.accepted`, `receipt.unsettled`, `room.assignment_changed`, `company.paused`. Translate existing events rather than creating duplicate event histories.

### 4.5 Correct state machines and recovery

```text
Conversation (chat) ── optional ──> Proposal (draft/revised)
   no approval needed                   │ scoped approval
                                        ▼
                              Approved plan revision
                                        │ transactional task creation
                                        ▼
Task: queued/blocked → ready → leased/running → review → accepted → archived
                              │              │        │
                              │              │        └ reject → fixing → ready
                              │              └ check failed → fixing/failed
                              └ stop / timeout / interrupted → reconcile / cancel
```

Map this to actual Qubit `open/running/review/fixing/accepted/rejected/abandoned` state vocabulary. Do not add a competing status machine; additional plan and dependency fields may be derived or migrated. Only accepted dependencies unlock downstream work. Approval does not mean run has started. Model completion is not acceptance. `unknown` is a real state, never zero or success. Preserve separate provider/session status, business task status and visual activity.

Use a transaction/outbox or equivalent crash-safe protocol between plan approval, task creation and bridge dispatch. A stable dispatch key prevents duplicate tasks on double click, reconnect or retry. A lease prevents two workers claiming same work. An external side effect that times out becomes `unknown` until verified; do not blindly retry money, messages or publishing. Persist cursor and replay events; snapshot rebuild after disconnect. Existing unsettled receipt safeguards must stay enforced, while unrelated work is only released if actual accounting/policy permits. Do not bypass a global unsettled-receipt block merely to create prettier activity.

## 5. Organization, assistant, council and workflows

### 5.1 Organization design

The owner is a human (founder/controller), not a generated worker. Preserve existing Qubit CEO-root invariant unless a migration intentionally revises it. Nora (or owner-selected identity) is the persistent chief of staff/assistant; the CEO/COO may be an existing real seat behind that role or a separate coordinator. Do not silently duplicate the CEO. Define a mapping from stable persona to actual Qubit seat; user can rename persona without changing identity. A straightforward hierarchy is owner → executive seat/COO → department leads → specialists; chief assistant is the owner's conversational interface and coordinator, with explicit delegated authority, not a bypass of the hierarchy.

Use shared platform departments (executive, finance, compliance, security, QA, HR, knowledge) and company-specific product/sales/operations teams. A shared role can work for multiple businesses only using separate scoped task contexts and memory grants; never share customer data across them. Single human owner can operate many ventures and personal tasks without making them all one legal entity or accounting book. For simple non-business tasks use a personal project workspace with no commercial assumptions.

### 5.2 The starter organization

Use existing seats when compatible; do not spawn everyone merely because a role template exists. Starter roles are functional templates, not a requirement for simultaneous model calls.

| Role | Responsibilities | Required skills / tools | Acceptance / escalation |
|---|---|---|---|
| Chief assistant / executive coordinator | Intake, understand owner intent, maintain threads, summon specialists, summarize decisions, delegate approved work, report | Conversation, planning, company records, meeting tools, scoped research | Clear goal and evidence; escalate material scope, risk, unresolved conflict, human actions |
| COO / project lead | Project decomposition, dependencies, staffing, scheduling, handoffs, risk and outcomes | Task graph, capability matching, workload planning, budgets, reports | Ready tasks have inputs/checks, no dependency cycles, no duplicate work |
| HR / training lead | Interview/recruit verified candidates, version charters, assign supervisors and skills, evaluate, offboard | Talent registry, permission review, skill/test discovery, coaching | Role fit based on evidence; no unreviewed code or permissions |
| CFO | Estimate costs, reconcile actual receipts, track authorized budgets, pricing and business metrics | Ledger read/write through authorized accounting tools, verified records, analysis | Distinguish forecast vs actual; never move funds without authority |
| Research / strategy | Explore opportunity, competitors, market evidence, alternatives | Browser/search, sources, research memory, document tools | Source-linked facts, assumptions, uncertainty, recency |
| Product / UX lead | Requirements, customer problems, design, prototypes | Product planning, design skills, accessible UI, artifacts | Traceability to requirements, review and test evidence |
| Engineering lead and specialists | Build code, infrastructure, integrations, tests, maintain products | Git, scoped shell, files, browser, code tools, selected CLI providers | Real diff/artifacts, tests, review; no unauthorized deployment |
| Brand / creative / marketing | Design, copy, content, SEO, campaign preparation | Creative tools, design, research, brand memory, permitted media | Rights, substantiated claims, accessibility, owner approval to publish unless specifically preauthorized |
| Sales / support / customer success | Authorized intake, qualified opportunities, service and ticket response drafts | CRM/support connectors, scoped data, templates | Consent, recipient correctness, compliance, no unsolicited spam |
| QA and reliability | Independent acceptance, regression, evidence, incident response | Test runner, browser, Clipy, artifact review, monitoring | Cannot self-review; exact failures and rework instructions |
| Compliance / legal-risk reviewer | Identify issues, data rules, claim/contract risks | Current sources, policy checks, privacy tools | Flags limitations; legal decisions and signatures belong to human/professional |
| Security / red team | Secrets, access, dependency and prompt-injection review, stop incidents | Scoped security checks and audit tools | Authorized environments only; no unauthorized probing |
| Knowledge keeper / archivist | Provenance, decisions, reusable playbooks, archive, revision retrieval | Obsidian formats, Qubit memory, OpenViking if approved | Correct scope, citations, supersession, deletion propagation |

Additional specialist templates: frontend/backend/full-stack, DevOps, data engineering, UI artist, game environment artist, sound designer, video editor, translator, copywriter, SEO researcher, support, partnerships, vendor operations, finance analyst, educator, QA automation, technical writer. Import roles/skills only after license and safety review, with explicit source/version. A role is instructions + tested capability manifest + policies + workspace + supervisor, not just a portrait or a prompt.

### 5.3 Agent charter template (required for each executable seat)

```yaml
role_id: designer-ui-v1
role_version: 1
name: UI Designer
mission: Produce accessible, coherent interface designs and verifiable assets.
company_scope: assigned_company
supervisor_role: product_lead
outputs: [design_spec, prototype, asset_manifest]
required_skills: [design_system, accessibility, artifact_review]
required_capabilities: [workspace_read, workspace_write]
optional_capabilities: [browser_research, image_generation]
forbidden: [unauthorized_publish, credential_export, cross_company_access]
workspace_policy: project_scoped
reviewer: designated_independent_supervisor
limits: {max_concurrent_runs: 1, max_attempts: 3}
escalate_when: [missing_tool, scope_change, conflicting_requirements, budget_block]
acceptance: [approved_design_spec, visual_review, accessibility_check]
```

This is a proposed schema example. Actual config must integrate with existing Qubit policy and tool registry, not grant capabilities based solely on a YAML string. Include measured skill evaluation, model requirements, cost/turn limits, data sources and output format. Roles must be provider-neutral where possible. Do not invent workers' credentials or external service accounts.

### 5.4 Chief assistant experience and intent routing

Nora is physically present in the Mansion. Click her from the world, left sidebar or a notification: same real session and agent drawer. Default interaction is normal chat, not a task/approval form. Thread is durable per owner/company/goal, supports attachments, optional voice transcript preview, history search and resume. The assistant has tools to read company state and create proposals/meetings/tasks within policy. It must not depend on visual presence or browser tab to remember a project.

| Intent | Expected behavior |
|---|---|
| Greeting or simple question | Reply normally; no approval card or bogus task completion |
| Personal letter/document | Draft actual file/text; ask only for material missing details; optional reviewer; external sending separate approval |
| Brainstorm | Record options and assumptions; no work beyond authorized research until direction chosen |
| Complex project/new business | Ask necessary questions, convene appropriate council, offer practical options with estimates/evidence, produce plan revision |
| Status question | Query actual task/meeting/receipt/artifact data, cite records and unknowns, give next decision |
| Instruction to proceed | Resolve intended plan revision; validate scope and caps; create durable tasks exactly once |
| Change direction / pause | Explain consequences, revise plan, cancel or pause only affected work; preserve receipts and evidence |
| Missing credentials or identity | Create specific owner request; do not impersonate owner, guess credentials or loop |

### 5.5 Real meetings and councils (not animations)

Borrow the useful OneManCompany behavior: agents may convene meetings themselves. A meeting is a server-side event with authorized participants, role, agenda, purpose, input evidence, deadline, max turns, budget, room/capacity, moderator and result. For consequential questions use a separate critic/QA member. Do not force every task through a council. A team lead may call a short blocker/hand-off meeting without human approval if inside the authorized policy.

Meeting protocol:

1. Initiator creates meeting and selects participants by capability, conflict/availability and budget.
2. Participants have independent Qubit sessions; collect separately attributed initial positions before synthesis. A single model role-playing several speakers is not the independent council test.
3. Moderator shares approved context and responses; bounded rounds of discussion permit challenges, counterproposals and dissent. Do not expose private model chain-of-thought; show actual user-visible responses, sources, decisions and tool evidence.
4. Allow the owner to interrupt, join, question a member, postpone/cancel, or ask for more evidence. Maintain event order, participants and task links.
5. Produce an immutable meeting report: attendees, agenda, options, facts/sources, assumptions, risk, estimate, dissent, decision recommendation, actions, owner of each action and next review. Preserve disagreement.
6. Planning actions produce proposals, not automatic external actions. Approved plan revision becomes task DAG; routine internal meetings can delegate within existing scope without another owner approval.
7. Meeting room occupancy tracks actual meeting join/leave states. Do not force everyone to physically arrive before the first model call; animate transit independently. A completed meeting remains inspectable.

### 5.6 Plan and execution contract

Each plan card includes objective, expected outcome, company/goal, owner, alternatives, constraints, assumptions, legal/financial risks, workspace, role requirements, deliverable and acceptance criteria, task dependencies, costs/limits, external actions, human approvals and stop/review date. Use existing Qubit task proposal/approval machinery and extend plan-level correlation. A simple task may be a one-node graph. The task creator cannot self-approve a sensitive action or manufacture its exit check to always pass.

Example: owner asks to create a website. Research → requirements → design → implementation → independent QA → accepted artifact → deployment proposal → authorized release → maintenance. Designer and developer can work in separate scoped worktrees after dependency is ready. Marketing copy may proceed in parallel after requirements. A failed QA sends exact failing check to the worker, preserves prior artifact and does not unlock release. Owner only sees key decisions and exceptional blockers by default.

Use safe typed checks for non-code work (artifact exists, required sections/format, source metadata, independent review). Existing shell `exit_check` must be validated, bounded, scoped and not execute untrusted model-supplied arbitrary commands. Do not equate syntactic success with factual correctness; reviewer must check semantic deliverable. For critical external actions, validate on the server immediately before execution, not just when a plan was approved.

---

## 6. Agent runtime, staffing, terminals and workspaces

### 6.1 Capability discovery and automatic recruitment

All *real* agents should be capable of working through Qubit. They do not all need identical access. Give each a role-specific set of installed skills, real tools and connected services, with least privilege and consent. The effective capability manifest distinguishes installed, configured, authenticated, healthy, permitted, quota-limited, unsupported and unavailable. A missing credential is a blocker, not evidence that a tool exists in a role. Use Qubit existing discovery/adapters; test actual tool invocation through the target seat.

A visitor may be an external live agent, an available Qubit talent candidate, a real user, or an ambient simulated NPC. Give each a clearly marked type, inspectable profile, role candidates, and status. For a hireable visitor, the user or approved HR tool can interview and provision a genuine Qubit seat with persistent ID, scoped workspace, charter, tools, supervisor and model. Once provisioned, the same visual identity becomes a working resident and has real terminal capability. A purely simulated visitor cannot have a functioning terminal until provisioned; no fake terminal. For an already-connected Claude/Codex/Qubit visitor, bind to its actual provider session and capabilities. The owner wants every usable agent/visitor to become actionable, not a forced fake execution session for every decorative sprite.

Recruitment pipeline: find matching existing seat → verify required capability/availability → select and assign, or shortlist trusted role templates → review role/skill provenance, permissions and cost → provision actual seat with HR/manager policy → run small competency check → assign → evaluate evidence → reassign/release/offboard. Human approval for new credentials, paid resources, risky permissions or external talent code as policy requires. Preserve previous work history and ownership. No installation of arbitrary remote skills based on a model-generated URL.

### 6.2 Agent and task identity binding

Keep stable agent ID distinct from provider session ID, room ID, current task ID and terminal connection ID. A seat can have multiple historical runs but one or policy-bounded concurrent writer per workspace. Every terminal request resolves company + profile + seat + actual session/turn; never return the latest message from another task. Existing Qubit profile-scoped seat IDs and source types must survive. Agent may change model at permitted turn boundaries; record revision and provider in run. If switching engines cannot resume the same conversation, offer a deliberate context handoff/new session, not a fake continuation.

### 6.3 Universal terminal specification

Use the existing `TerminalPanel`, `TerminalLog`, SSE init/append, provider badge, tool grouping, history, task list, composer, reply cards and controls. The owner's preferred original terminal is the reference for every conversation and detailed work window.

| Action | Required behavior |
|---|---|
| Open terminal in City | Actual live conversation/stream or ended history; clear mode; task/run selection, search, filters, copy, expand, stop, approvals, artifacts |
| Send message | Ordinary chat vs assign task vs run/queue clearly distinguished; proper seat and scope; no automatic approval widget for plain chat |
| Open in Qubit | Verified dashboard session link; if new seat lacks session, show truthful initialization path; no random session URL |
| Open in Codex / Claude | Attach/resume actual compatible existing session when supported; otherwise explicit new coding session in authorized workspace with context; no cross-provider impersonation |
| Open in VS Code | Native host bridge opens approved real workspace or artifact; show path/branch, validate action and avoid shell string interpolation |
| Open folder | Host-native file manager on resolved authorized workspace; disabled when remote/unsupported |
| Open shell / PTY | Optional real local scoped terminal with policy and user authorization; never confuse transcript with shell, do not expose credentials; disabled by default where unsupported |
| Inspect files and diff | List exact scoped paths, repo branch, revision, artifact hashes and change evidence; read permissions independent of visual seat |

Preserve resize/move/focus/minimize/close behavior where supported, reconnect cursor and scroll state; introduce shared window manager only to eliminate duplicated chrome, not replace mature terminal unnecessarily. Test active and historical Claude, Codex and Qubit sessions, model switch, multi-terminal, live reconnect, permission request, tool output rendering, stop, keyboard and accessibility. Avoid rendering raw HTML from tool output.

### 6.4 Workspace control and engineering coordination

A project workspace root is explicitly registered and resolved. Department bindings point to permitted subfolders or separate worktrees. Use one writer per conflicting file/worktree, explicit file/task leases or merge policy, read-only shared references, branch protection, checks and review. For concurrent workers, separate branches/worktrees when appropriate, record base commit and merge strategy. No cross-company path escapes, `..`, symlink escape, secret/config leakage, command injection, unreviewed dependency installation or destructive Git. Preserve existing read-only Git inspection tools and expand carefully.

Offer a Qubit-native coding workbench: task board, file ownership, real terminal, diff, preview, test report and conflict warning. Borrow OpenCognit patterns without proprietary code. Provider credentials remain in existing secure config; do not copy all user environment variables into worker processes. User may choose local Strata model or configured cloud provider; actual tool support and limits depend on model and harness, not UI labels. Local tokens being nominally free does not remove CPU/GPU, disk, time, privacy or concurrency limits.

---

## 7. Game world, room engine and art bible

### 7.1 Primary visual reference: Gradium Infinite Radio

Official reference: https://gradium.ai/infinite-radio/ [G1]. The owner explicitly identifies the hero palace/cutaway, individual room gallery, furniture, lighting, distinct environments, terrain, decoration and character presentation as the target quality. The site exposes a room directory with The Lounge, The Library, Le Salon, LiveKit, Modal, The Hot Mic, Desk 4B, History on Trial, The Paradox Lab and numerous other rooms; direct pages for Lounge, Library and Salon were retrieved [G2–G4]. This confirms the room-led reference structure. It does **not** establish exact visible colors, asset dimensions or camera angles from the text retrieval.

**Mandatory art-review task (A07):** in a browser with the actual page rendered, capture the full hero at 1920×1080 and 1440×900, zoomed building sections, and a representative sample of at least 12 gallery/individual rooms (prefer all accessible rooms). Record date, URL, viewport, screenshots in a private reference/evidence folder, and note what is observed: camera angle, grid, cutaway walls, elevation, terrain, path continuity, furniture-to-person ratios, lighting/shadow direction, material treatment, composition, color, decoration, sprite readability and how interaction targets are presented. Record any static-art vs dynamic behavior distinction. If site has changed or cannot render, ask owner for actual screenshots; do not silently substitute unrelated references. Do not redistribute Gradium images or extract proprietary assets as game assets without permission. Use reference for art direction; produce original or appropriately licensed modular assets.

### 7.2 World requirement: one real navigable environment

The current Mansion screenshot is unacceptable as a final design: small generic floor plan floating over water, a second ocean-view lounge illustration beside it, empty space, inconsistent scale, generic Inbox/chat form. The ocean-view lounge should become the actual lounge inside the Mansion, not a picture next to it.

Keep one primary playable world viewport between collapsible sidebars. City map → street/building frontage → interior → room/floor are connected camera/scene levels of the same logical spatial model. Separate renderer scenes or canvases can be implementation internals for loading/LOD, but only one main playable viewport is visible at a time; the scene has stable coordinates, doorway mapping, avatar identity and context. No independent scene-selector panel, no disconnected secondary scene. Clicking a door or approaching it leads to a coherent room transition; keyboard/accessibility shortcuts may mirror the same action. Back restores prior location/camera. The user can also click from sidebars to focus agents and navigate directly, without forcing a long walk.

### 7.3 Projection and scale — settle once, do not mix

The original Habblaud engine uses tile-based top-down/three-quarter-style room geometry and sprite placements. Earlier discussion suggested a 2:1 cutaway because the owner wants the Gradium quality; do not assume Gradium's exact projection from text. Art/engine leads must compare a high-quality Habblaud-compatible cutaway against the rendered reference and settle a consistent projection for each coherent world scale. If adopting a 2:1 isometric cutaway, prototype it with existing logical coordinates, not a second unrelated room state. Example transform (proposal, only if selected):

```text
screen_x = origin_x + (tile_x - tile_y) * half_tile_width
screen_y = origin_y + (tile_x + tile_y) * half_tile_height - elevation * vertical_scale
```

Use the same transform for floors, furniture anchors, wall faces, doors, avatar feet, hit tests, navigation overlay and shadows. For an orthogonal cutaway use a consistent alternative and documented inverse transform. Never rotate or scale isolated assets to fake a different camera. Camera zoom is uniform, with pixel-art sampling configured consistently. Atlas sprites have declared native pixel dimensions, foot anchor, footprint, height, render layer and direction variants. Decide dimensions after the reference study and golden room review, rather than inventing arbitrary numbers. At all zooms a chair, desk, door and character must remain physically compatible. Exterior vs interior detail may use deliberate LOD, but entrances, building orientation, proportions and spatial transitions must match.

### 7.4 Spatial/asset schema

Extend `AreaBuilder`, existing layout and world type contracts, not a parallel screenshot-rendering framework. Proposed logical asset/room fields:

```yaml
room_template_id: mansion.council.v1
projection_profile: city-cutaway-v1
bounds: {width_tiles: 24, depth_tiles: 16} # example, final scale from golden room
floor_z: 0
walls: [segment_with_thickness_height_and_doorways]
portals: [stable_door_id_target_room_and_landing_tile]
walkable: [nav_regions]
blocked: [wall_and_furniture_footprints]
props: [asset_id_anchor_footprint_height_depth_layer]
interaction_spots: [seat_desk_door_table_board_and_accessible_hit_target]
light_sources: [anchor_radius_temperature_intensity_and_occlusion]
zone: executive
capacity: 8
```

Use original seeded layout for general office fallback; bespoke room programs for architectural variety. Each prop's collision footprint is not its painted pixel bounds; tall art can occlude characters correctly while feet stay on the walkable plane. Use consistent foot-based sorting or a stable depth graph for tall overlapping geometry. Validate graph reachability from entrance to all required interactive spots, seating approaches and exits. Stairs/elevator/door transitions connect correct floor IDs; pathfinding uses walkable polygons/tiles and portal graph, not screen coordinates. Doors must align on both sides. Ensure wheelchair/accessible navigation equivalents where appropriate and keyboard interaction independent of sprite position.

### 7.5 Art direction and asset production rules

Aim for curated, authored architecture and richness, not a collection of generic office boxes. Define a style sheet before producing dozens of rooms: approved projection, line weight, pixel clusters, palette families, light direction, wall height and thickness, floor tiling, shadow treatment, sprite proportions, outlines, materials, texture density, object dimensions, animation frames, readability and zoom. At least one approved room with characters and furniture becomes the golden reference.

- **Architecture:** layered cutaway with visible wall volume, connected halls, doors, stairs, landings, windows, columns, arches, trim, ceiling/roof transition and believable dimensions. Distinguish public areas, private offices, technical spaces and service corridors.
- **Composition:** design rooms with focal point, circulation, secondary detail and negative space; do not fill all walkable space with decor. View should feel like a real place, not a tiled catalogue. Rooms vary in size, function, shape, furnishing and lighting.
- **Lighting:** consistent daylight direction and contact shadows; warm lamp pools, window light, ambient occlusion, local emissive fixtures, night variation. Work/status indicators are distinct from aesthetic lighting. No overexposed neon or blur that destroys pixel clarity.
- **Furniture:** use reusable material/asset families but curate per room. Beds, desks, chairs, tables, screens, shelves, studio equipment, finance counters, plants and outdoor fixtures have real dimensions, collision, seat/interaction anchors. No stretched asset or mixed art perspective. Add custom furniture when reuse looks generic.
- **Terrain:** coherent shoreline/sea wall, paths, slopes, grass, rocks, trees, planted beds, terraces, road intersections, bridges and ferry/dock access. Continuity from exterior to entrance; smooth authored transitions between biomes. Match relative scale and perspective. Vehicles and people follow appropriate paths; no trees/roads floating over water or disconnected alleys.
- **Characters:** one sprite scale and consistent facing, feet, walk cycle, seating, working/reading/talking gestures, optional portraits/outfits with role identifiers. Readable silhouette at normal zoom; no inconsistent detailed portrait pasted on tiny incompatible avatar. Role/outfit visual changes do not change permissions.
- **Assets:** original or license-compatible atlases/tiles/props, each with manifest, source/license, dimensions, anchor, footprint, palette, revision and export provenance. If generative art is used for concepts, rebuild as modular runtime assets, clean seams and test collisions. Do not use a whole generated room as a flat background with fake hotspots as the final playable room. Decorative murals/backdrop layers may be raster art, but never replace floor/wall/door geometry.
- **Performance:** chunk/cull offscreen world, reuse sprite atlas, cache static geometry and light maps, update active actors/events only, minimize DOM overlays, honor reduced motion and muted audio. Measure on the owner's Linux desktop/reference hardware, record scene occupancy and FPS/frame time. Suggested target 60 fps for normal room exploration and 30 fps minimum at the agreed busy-city test, not a guarantee without profiling.

### 7.6 Mansion golden slice

Create a real estate plan with shoreline, ferry/bridge approach, entry, terrace and connected rooms, rather than a rectangular reskinned office. Example program (adapt to actual island footprint without breaking city identity):

| Space | Art and geometry target | Operational interaction |
|---|---|---|
| Arrival / boat landing | Dock, steps, garden path, stone gate, palms, coastal rail, entrance aligned to map | Welcome, company selection if needed; no generic scene selector |
| Grand foyer | Double-height impression, marble/stone, stairs/arches, chandelier, art and plants, open circulation | Navigate to executive, council, library and lounge |
| Nora's executive office | Curated desk, visitor chair, task board, bookshelves, ocean-facing wall windows, warm lighting | Click Nora → existing persistent terminal/conversation; desk opens current brief |
| Council room | Proper large table, 6–10 seats (capacity from template), wall board, lighting, windows, visible approaches | Meeting occupancy and actual transcript; owner can join/interject |
| Private lounge | Integrate the current right-hand ocean-view concept into the actual architecture: seating, coffee table, window light, connected doors, believable walls | Informal brainstorm by clicking assistant/guest; no separate picture panel |
| Library/study | Tall shelves, reading desk, lamps, texture, quiet reading nooks | Search approved knowledge/decisions, open sources |
| Communications / decision room | Mission board, inbox/ledger desk, monitor wall, seating | Reports, approvals, real exceptions and cost dashboard |
| Terrace/greenhouse | Connected outdoor area, patterned stone, rail, plants, coherent shoreline and light | Leisure and opt-in conversation; no fake operational events |
| Suite/service areas | Distinct decor and optional private rooms | Ambient / archive functions as chosen; no gratuitous paid agent calls |

Acceptance: owner physically navigates from dock through foyer to Nora, council, lounge, library and return; each room has a distinct authored layout, actual doors, collision, lights and characters at same scale; click interactions open correct records. Sidebars collapse without revealing a second scene. Night version remains readable. A meeting and live task can run while owner walks away. The visual reviewer compares the hero and sample-room captures from Gradium and signs off the golden room, with owner aesthetic approval before duplicating style across the city.

### 7.7 Automatic room creation — Habblaud plus operational semantics

Original auto room logic is correct for coding session CWDs. Extend it without disrupting the original tower. The business orchestrator identifies required department/capability from plan tasks (typed, not an uncontrolled LLM-generated room name). Allocate stable room by `(company_id, project_id, department_id, template_id, allocation_index)` or equivalent mapping to existing room identity. Reuse an existing appropriate room if capacity and permissions allow. Overflow allocates additional room/floor; idle desks do not impersonate workers. Shared platform buildings can host isolated rooms of several companies. Project rooms can be persistent or temporary depending on purpose; archive metadata/artifacts and release seats without deleting history. Keep unique IDs through restart, map, street, room, sidebar and terminal. A company/project can have multiple rooms and a room can host many tasks, but assignment is explicit.

```text
Approved task graph → role/capability demand → assign actual seat
→ choose department and workspace → allocate stable room and desk
→ publish assignment / execution events → place avatar and animate
→ update task/occupancy/status → release/archive when policy says so
```

The scheduler must not depend on browser or camera. Live room occupancy is a read-model of real assignment and active work/meeting state. A private local simulation may augment it with leisure visitors, but never excludes working agents solely because they are not currently visiting a venue. Distinguish reserved desks, current occupants, offsite/remote execution, working, idle, waiting and disconnected. Do not double-render one agent in two active rooms as if physically present; show reserved/remote indicators where necessary. A walk animation is presentation latency, not proof of dispatch or a prerequisite for execution.

### 7.8 Event-driven city life

Keep parks, zoo, beach, restaurants, coffee, table tennis, boats, traffic and decorative day/night ambience. Idle agents can socialize without paid model turns. Real conversations/brainstorms are explicit events with budget. Work signals: actual run started → desk/work animation; waiting tool approval → raised hand and exact request; actual meeting join → participant seating; accepted handoff → courier/trail; blocked task → badge; verified release → optional celebration. Distinguish weather ambience from real incident alert; if weather reflects workload/error metrics, make it opt-in and labeled, with actual source record accessible. Never turn fictional coins or game achievements into revenue. Real cost and financial metrics remain separate. Use city lights from authoritative status, not simulated activity. No public Habblaud World submission of fabricated data.

---

## 8. Native UI and interaction design

### 8.1 Canonical layout

```text
┌───────────────────── global Habblaud-style top bar ─────────────────────┐
│ provider status / usage / map / search / filters / settings / e-stop   │
├────────────────┬───────────────────────────────────┬───────────────────┤
│ LEFT: people   │                                   │ RIGHT: operations │
│ companies      │         ONE PLAYABLE WORLD        │ goal/overview     │
│ projects/rooms │    city → building → real room    │ council/projects  │
│ agents/visitors│                                   │ tasks/review      │
│ provider badges│   floating terminal/panels above  │ inbox/finance     │
│ search/status  │                                   │ knowledge/tools   │
├────────────────┴──────────── activity bar ─────────┴───────────────────┤
```

Preserve the top bar, left sidebar, agent drawer and terminal visual identity. Use compact dark purple/burgundy frames, pixel headings/icons, gold action accent, readable standard body font, subtle textures and consistent spacing. The current right-hand chat form is not the permanent right rail. Reuse existing CSS variables/style components before introducing new ones; inventory actual colors/fonts/borders/shadows rather than approximating. Make both rails collapsible, width constrained/resizable if consistent with existing controls; on smaller screens use drawers/overlay and preserve usable world. Opening a panel must not move or reset the camera unexpectedly.

### 8.2 Left sidebar: people and spatial navigator

Default as original Habblaud: grouped project/room and provider sessions, real agents, current activity, status and search. Extend with company, department, project and visitors filters, available talent, active meeting/room, role and workload. Contextual building view lists people/assigned rooms and reserved/remote status, not a blank panel merely because no leisure visitors are present. Click any real agent opens same canonical drawer and terminal; locate/follow/center preserved. Distinguish live Qubit, external Codex/Claude, historical session, disconnected, candidate and decorative NPC. No two competing agent panels.

### 8.3 Right sidebar: operations navigator, not another application

Make it the operational counterpart to the left sidebar, with concise status rows, counts and click targets. Detailed workflows open floating native panels. Use context: Mansion shows all-company decisions/reports; City Hall shows portfolio/goal/task health; engineering shows current project/dependencies/QA; Bank shows budget/receipts; Library shows relevant decisions. Global inbox and emergency stop remain accessible. Selecting a company/room filters records, never grants access. Don't show every integration as permanent tabs. Allow pinned modules and compact disclosure. No default chat textarea occupying the entire rail.

| Native panel | Data/controls (real) | Reference capability |
|---|---|---|
| Executive overview | Goals, progress from accepted deliverables, recent reports, next decision, budget, health | Paperclip + OMC |
| Org / staffing | Hierarchy, role charters, real seat capacity, interview/hire/offboard, supervisors | OMC + Paperclip |
| Projects / task board | Goal tree, list/kanban, dependency graph, owner, reviewer, actual runs, artifact links | Paperclip + OMC |
| Council / meetings | Active/past meetings, participant states, transcript, evidence, options, dissent and actions | OMC |
| Workbench / outbox | Workspace, files, diffs, previews, tests, deliverables and terminal links | StarNet + OpenCognit + Qubit |
| Communications / inbox | Direct messages, team handoffs, mentions, exceptions, acknowledgements, unread | StarNet + AgruAI |
| Approvals | Exact action, revision, cost, destination, policy, evidence, approve/deny/revise/expire | Paperclip + AgruAI + Qubit |
| Background operations | Routines, next run, checkpoint, pause/resume, quota, backoff, errors, morning reports | Autonomous Company + SleepyToken |
| Financial control | Budget caps/reserved/settled/unknown, provider receipts, invoices, verified revenue, separate estimates | Qubit ledger + Paperclip + finance connectors |
| Knowledge | Source search, revision graph, decisions, approved lessons, Markdown/Canvas and OpenViking | Obsidian + OpenViking |
| Capabilities | Actual configured skills/tools/MCPs/plugins, model/provider, permissions and health | Qubit + StarNet |
| Training / evaluations | Training modules, evaluated skills, score evidence, feedback and retry | OpenMAIC + OMC |
| Screen/video evidence | Local recording references, transcript moments, redacted failure evidence | Clipy |
| Research lab | Historical dataset, strategy runs, paper simulation results, risk comparisons | Vibe-Trading |

Each panel has empty/loading/error/stale/unavailable/disabled states and permission-aware actions. Counts come from server records, not guessed from chat. Details can open from world objects, agent drawer, inbox, left or right rail using the same panel route and context. UI controls are secondary shortcuts, not required to perform a simple agent conversation.

### 8.4 Native interaction and window contract

| Click/interaction | Actual target |
|---|---|
| Agent sprite, portrait or sidebar row | Canonical Agent drawer / persistent terminal, ask or inspect, follow, current work, model, supervisor, capabilities |
| Meeting table or participant seat | Actual meeting record, join or transcript, participant details |
| Whiteboard / planning desk | Scoped goal, plan revision or task board |
| Computer / workstation | Correct seat terminal and project workspace |
| Bookcase / library desk | Scoped source/decision search, open artifact |
| Reception desk | Intake/talent roster; activate real worker with policy |
| Mail desk / courier | Exact message/handoff and delivery status |
| Bank counter / ledger | Real receipts, budgets, financial records |
| Door / stairs / elevator | Connected physical destination, not a generic scene button |
| Raised hand / speech indicator | Specific approval, question, message or blocker, never auto-approve |

Use a shared interaction registry mapping `world_object_id` to typed domain target (`agent`, `meeting`, `room`, `project`, `artifact`, `approval`, etc.). Hit testing, hover, keyboard focus and accessible DOM targets reference same geometry. Server validates target identity and authorization; renderer cannot invoke unauthorized action just by object placement. Provide accessible keyboard navigation and optional panel shortcuts for users who cannot navigate sprites. Do not hide critical controls behind an animation.

Extract shared PanelFrame, FloatingWindow, SectionHeader, AgentRow, StatusBadge, CompactMetric, TaskCard, Timeline, ApprovalCard, Tabs, ContextMenu, NotificationRow, empty/error state and inspector from existing visual language. Existing terminal is golden chrome: consistent titlebar, focus, z-order, close/minimize/resize, keyboard Esc, drag bounds, readable contrast and stream area. Use native components instead of React iframe or imported Paperclip/OMC/StarNet design. Maintain existing `tr()` localization and `shared/locales` checks, accessibility labels, keyboard focus, touch targets, responsive layout and reduced motion. Do not render unsafe Markdown/HTML.

---

## 9. Building and department catalog

Preserve actual map geography first. Audit canonical venue IDs and exact display names against current town catalog; do not invent duplicate buildings or change saved IDs. Group zones and assign roles based on real needs. This table is a target mapping, not a claim that every room exists now. `venue.ts` contains many of these venue IDs, including `island`, `hall`, `tech`, `hospital`, `police`, `bank`, `exchange`, `school`, `studio`, `cinema`, `station`, `airport`, `market`, `farm`, `port`, `cave`, `castle`, `dungeon`, `hotel`, `arcade`, etc. Keep user-owned names unless an intentional rename/migration is approved.

| Zone / building | Operational role | Distinct interior program and interactions |
|---|---|---|
| Island Mansion | Owner, chief assistant, executive council | Foyer, executive office, council, lounge, library, terrace, report desk |
| City Hall | COO, portfolio, project management | Atrium, mission control, project offices, boardroom, handoff desk |
| Hotel / reception | Intake, HR, interviews, visiting talent | Concierge, waiting lounge, interview room, training/recruitment office |
| Original HQ tower | Existing coding workspaces, live sessions | Preserve original Habblaud office rooms, terminal, automatic CWD grouping |
| Tech / Garage / Iron Borough | Engineering, DevOps, integrations | Engineering bays, code labs, server room, build bench, review area |
| Arcade / Gardens | Product and UX | Prototype studio, testing zone, UX workshop, design wall |
| Cinema / Theatre / Studio / TV | Creative, video, audio, production | Editing booths, recording room, lighting, theater stage, media QA |
| Neon Alley / Central Station | Brand, growth, content/distribution | Campaign studio, editorial room, publication queue, authorized distribution |
| Airport / Marina | Sales, partnerships, inbound opportunities | Arrival desk, prospect room, partnership meeting space |
| Restaurant / Cafe / Pool | Customer support/community or leisure as selected | Customer intake/service desks separated from ambient seating; feedback archive |
| Farm / Market / Harbor / Port | Data collection, operations, approved suppliers | Processing bays, inventory board, logistics, integration workrooms |
| Bank / Stock Exchange / Brokerage | CFO, receipts, budgets, research | Vault/ledger, finance desk, simulation research floor; no live trade by default |
| Police / Military Base | Compliance, access and security | Risk review room, incident desk, secure records and authorization panel |
| Hospital / Fire Station | QA, reliability, incident response | Test labs, monitors, triage room, failure and recovery records |
| Prison / Dungeon | Quarantine for broken/unsafe tasks; authorized red-team testing | Isolated review lab and blocked-work panel; no punitive fake agent behavior |
| School | Skills, training, evaluations | Classrooms, tutor workstations, whiteboards, lesson archive |
| Library / Homes / Suburbs | Knowledge, agent profiles and optional community | Shelves, reading room, research desks; homes as ambient/profile spaces |
| Cave / Castle | Research and innovation | Distinct experimental labs; proposals, evidence, approved bounded experiments |
| Cemetery / archive | Completed projects, retired roles, postmortems | Calm archive/records, restore links; no deletion by visual visit |
| Park / Beach / Zoo / Ping-pong / Forest / Fair / Courts / Sports | Leisure, informal opt-in brainstorm, capacity visibility | Authored landscape, activities, walkable paths; free ambience separate from work |
| Mail office / newsroom | Handoffs, daily summary, delivery evidence | Courier desk, mailboxes, editorial board; reuse existing venue if possible |
| Construction site | Project lifecycle / expansion | Visible progress only from real milestone/allocation events; no fake percent |

Original uploaded map suggestions: government/finance around central plaza, security near hospital, tech/product southwest, media east strip, sales gates airport/marina, research north, data/growth east, school/homes northwest, leisure coast and owner island southeast. Preserve that logic where feasible. Main avenue and ring/coastal paths must actually connect entrances. Add ferries/bridge/train links only if navigation graph supports them. Do not remodel the entire city unnecessarily before the golden slice and style decision. Buildings can have permanent public rooms and automatically generated project rooms. Real estate scale is not a permission boundary.

## 10. All 13 reference repositories: capability contracts

### 10.1 Integration strategy and required audit for every source

The owner wants the **functional capabilities** of all thirteen projects combined into one coherent city. It is not necessary or desirable to embed all their UIs or run all their schedulers. Every useful capability must have an explicit adoption decision, real integration or native implementation, and test. Preserve the existing import/preview paths as optional interoperability, not the finish line. The selected approach may be API/MCP, plugin, skill, adapter, standalone scoped service, license-compatible source port, or native implementation with documented behavioral parity. Dependencies are opt-in where appropriate; the basic business loop works even without optional services installed.

For each R01–R13, maintain `docs/integrations/<id>-<slug>.md` (proposed path) with pinned source revision, reviewed files, upstream capabilities, capability-to-Qubit mapping, license and provenance, chosen method, runtime/service owner, authentication/permissions, data flow, dependencies, supported versions, tests, real evidence and fallback/uninstall. Record `UNASSESSED`, `DESIGN_REFERENCE`, `PARTIAL_IMPORT`, `IMPLEMENTED`, `LIVE_VERIFIED`, `BLOCKED`, or `NOT_APPLICABLE` per capability; no blanket integrated badge. `NOT_APPLICABLE` requires reason (e.g. proprietary UI, live trading excluded). `IMPLEMENTED` is not live verified. Pin dependencies/fixtures and revalidate on upgrades. Never run arbitrary installation commands from upstream READMEs on the owner's machine without review.

Priority: R03/R05/R01/R02/R04 are foundational management patterns; R06/R08 knowledge; R09/R10 engineering and operations; R07 compatibility; R11/R13 specialist delivery and training; R12 paper-only research. Stage exact development order in §13. The existing Office documents already pin some input formats; reuse parsers and regression tests before expanding.

### R01 — StarNet (`androoAGI/starnet`)

**Source review:** README and `docs/STARNET_BEHAVIOR_CONTRACT.md` read; repo tree examined, branch `feat/harness-backend`, tree endpoint ref SHA `9e6b45c9d78dc24815656131853732ffc798b7ee`, MIT declaration. StarNet describes a local desktop pixel-art station with real model/tool calls, distinct crew identities, scoped workspaces, capabilities, consent, real ledgers, live state, schedules/night shift, recipes, MCP, messaging, push-to-talk, outbox deliverables and a terminal that uses the same runtime state. Its behavior contract distinguishes decoration from equipment, rooms from agent scope, recipes from routines, connections from actual readiness. The public release platform information does not establish support on the owner's Linux host. [R01]

**Adopt:** truthful live state; agent/room/capability projection; physical object interactions; separate workspaces; agent crew/role loadout; task briefs; deliverable outbox; context-aware communications; recipes/routines; night shift limits; connector health; voice input; inspectable approvals. StarNet maps an object's equipment grant to runtime scope in its own design; in Qubit City an object can request/use an *existing explicit grant*, never confer privilege solely by placement. Roads represent actual authorized handoffs, not an unrestricted communication route.

**Method and location:** native Qubit capability/consent model plus Office world and UI components; evaluate reusable MIT behavior contracts/algorithms at pinned revision, do not bring StarNet's sidecar model engine as another scheduler. Existing layout import from StarNet is interoperability, not the core integration. Mansion communication, Workbench/Outbox, Routines, Tools and handoffs panels. Inspect `docs/EXECUTION_BACKENDS.md`, `docs/ACP_EDITORS.md`, `docs/PLUGINS.md`, `docs/station-builder.md`, sidecar execution/persistence and frontend station builder before porting.

**Live acceptance:** create two authorized real Qubit workers in different workspaces; produce artifacts and hand off one accepted deliverable through an allowed lane; deny unrelated access; show the same run in terminal, room, outbox and event ledger; close City while routine runs; recover it; verify decoration grants nothing and an unconfigured connector is shown unavailable. Voice remains optional and does not start work just by entering a room.

### R02 — Autonomous Company (`maxmiksa/autonomous-company`)

**Source review:** README and repo tree examined, `main`, SHA `0ace207cec069ab1d52e2c2761afcab50fa285f4`, MIT declaration. Describes continuous bounded cycles with separate CLI calls, shared consensus/checkpoint file, charter/role definitions, team formation, research/coding/marketing, backoff, circuit breaker, rollback, product catalog and parallel products. It includes a substantial skill library; inspect individual licenses/sources and instructions. Showcase explicitly distinguishes recorded work and sample values. [R02]

**Adopt:** continuous organization cycles, current objective/next action/priority issues, product portfolio, deliberate maintenance, consensus/checkpoint summaries, independent review, backoff, bounded autonomous work and morning report. Agent-created opportunities should become proposals, not automatic unlimited execution. Borrow eligible role/skill templates with provenance; no impersonation of experts or copying third-party skills without license review.

**Method:** extend existing `voicebridge/office/autowork.py`, proposal, work/dispatch, scheduling and checkpoint mechanisms. Reuse its mature guard ordering and existing cron service. Read `scripts/core/auto-loop.sh`, `memories/consensus.template.md`, `ENGINE_ADAPTERS.md`, `.claude/skills/team/SKILL.md` if present at pinned ref, role and safety code. Native Operations/Portfolio panel with next run, checkpoint, priority, outcomes, errors, pause. Existing consensus Markdown import is a one-time read-only summary, not a live cycle.

**Live acceptance:** run an approved internal maintenance goal over multiple bounded ticks; interrupt one, restart host worker, resume at correct checkpoint without duplicate work; fail a tool, back off and raise exception; enforce caps and owner pause; show actual journal/artifacts, not sample metrics. Repeat with two company scopes.

### R03 — OneManCompany (`1mancompany/OneManCompany`)

**Source review:** README, `docs/task-system.md`, `mkdocs-docs/guide/meetings.md`, tree inspected, `main`, SHA `3fde1888941248351e5cfc0b153d9149fda73d81`, Apache-2.0 declaration. Describes agent OS above underlying agents, company hierarchy, HR, talent marketplace, interviews, performance coaching, tasks, meeting rooms, cross-functional delegation, execution and shared learning. Task doc defines lifecycle with dependency blocking, supervisor acceptance and retrospective; meetings guide describes employee-initiated synchronous meetings with structured reports. Tree exposes concrete role guides/skills, hiring/onboarding/offboarding workflows, task dispatch SOP and project intake/retrospective. [R03]

**Adopt (high priority):** persistent organization, executive assistant, HR, role/skill templates, agent-initiated meetings (`pull_meeting`-style operation), task decomposition/routing, dependency unlock on accepted work, cross-functional handoffs, supervisor reviews, bounded rework, project retrospective, training and role evolution. Borrow relevant SOPs and skills after license/provenance checks. Do not copy their authority model blindly: Qubit already has CEO root, review and consent invariants. Simple-task auto-accept may only be used for clearly authorized low-risk cases with validated checks; do not remove independent review for consequential work.

**Method:** implement missing business behaviors using Qubit org/task/proposal/runner APIs, not OMC's second runtime; if an external talent catalog is useful, wrap read-only metadata, version and review packages before installing. Inspect `company/human_resource/workflows/`, `company/operations/sops/`, actual `task_lifecycle.py`, meeting tools, `docs/vessel-system.md`, `src/onemancompany/core/project_archive.py` and role templates. Native Org, Council, HR, Projects, Training panels and room occupancy. Existing `project.yaml` metadata import is partial.

**Live acceptance:** owner tells assistant to research and build a bounded project; assistant requests real meeting of independent specialist seats, participants disagree, moderator records plan; HR selects existing eligible agent or creates one with validated skill, supervisor and workspace; approved graph dispatches; one specialist calls follow-up meeting without owner micromanagement; QA rejects an artifact, worker fixes it, supervisor accepts and unblocks dependent task; retrospective retained. Invalid self-review, supervisor cycles and untrusted talent rejected.

### R04 — AgruAI (`agruai/multiagent-business-automation`)

**Source review:** README and tree inspected, `main`, SHA `121795b031db69a9972075988d027e7cb80a40aa`; repository metadata did not establish a license (verify actual license/permissions before reuse). Describes FastAPI/React, LangGraph checkpointed workflows, cofounder/manager/finance/marketing/legal/sales agents, shared graph/vector/cache infrastructure, human approval interrupts, monitoring, reports, CRM and social integration. Tree includes role agent and API controllers. [R04]

**Adopt:** intake → structured brief/PRD → domain analysis → plan/review → report, explicit pause/resume at approval, evidence-rich timeline, failure/timeout management, concise morning/executive brief, CRM and customer workflows where independently authorized. Confidence numbers are model signals, not proof; do not treat confidence threshold as legal/financial approval. Do not import its demo state or require Slack, Neo4j, Qdrant, Redis or LangGraph merely to make a local approval work.

**Method:** native company state machine and Qubit gates, with optional verified external connector for domain tools if licensed. Clean-room implementation of general workflow patterns if licensing unclear. Inspect `backend/agents/cofounder_agent.py`, `enhanced_manager_agent.py`, `langgraph_agent_base.py`, `prd_agent_mapper.py`, `backend/api/langgraph_controller.py`, integration/approval/health endpoints and timeline format. Native Inbox, Approval, Timeline and Report panels. Existing imported `timeline.json` is reference only.

**Live acceptance:** a customer-policy draft flows from intake through real specialists; approval interrupt persists after disconnect; rejection returns to correct author; accepted revision resumes exactly once; expired/denied/changed approval cannot run. A CRM/customer connector is tested on an authorized sandbox or remains blocked with reason; no unauthorized messages or public posting.

### R05 — Paperclip (`paperclipai/paperclip`)

**Source review:** README and recursive tree examined, `master`, SHA `c0f368c1b25f9cd764d2bea79329f62fe8241f6d`, MIT declaration. Node/React organization above agent harnesses, goals, org chart, agents, tasks/issues, budgets, governance, history and agent coordination. Tree contains company/membership, agents/runtime state, wakeups, task sessions, approvals, budget policies/incidents, cost events, accounting, workspaces, secrets, decision/coordination schemas. Current Office docs pin a particular older issue-list API for read-only lookup; local developer screenshot claims synchronized projects/goals/assignments/approvals, not yet independently verified. [R05, O6]

**Adopt (high priority):** company/goal tree, org chart, role/manager, project/issue lifecycle, task ownership, dependencies, assignment, budget allocation/caps, approvals, execution/heartbeat/audit, activity feed, board/filter views, role/workspace and cost observability. Review current upstream docs/API and adapters; do not presume all fields/routes are stable. Use financial metrics correctly: AI spend is not business revenue. Add verified commercial revenue ledger separately.

**Method:** choose controlled integration after audit. Prefer Qubit authoritative tasks and execution with a versioned Paperclip adapter/mirror for approved data, or selectively port MIT domain patterns. Reuse current local synchronization if real and safe. Define mapping `company↔company`, `goal↔goal`, `project↔project`, `task↔issue`, `seat↔agent`, `approval↔approval`, `run↔run`, `receipt↔cost`. Persist external IDs, revision/cursor, sync direction, field ownership, idempotency, conflicts and deletion handling. No uncontrolled two-way writes or Paperclip heartbeat starting a duplicate Qubit run. If using Paperclip as read/write management backend, ensure Qubit is only executor and specify authoritative fields and migration. Inspect `docs/api/issues.md`, `server/src/routes/issues.ts`, actual company/goal/agent/approval/cost APIs, `packages/db/src/schema/`, adapter contracts and authentication. Native right-side Projects, Task Board, Org, Budget and Approval windows; no embedded React dashboard as primary UI.

**Live acceptance:** create approved goal/task in City; exactly one actual Qubit run; real issue linked to task, agent and receipt when configured; revision/approval changes sync once; concurrent external update yields controlled conflict, no duplicate; company A cannot access B board; outage preserves local work and shows stale state; disable adapter without losing canonical tasks. Capture provider run, DB/event IDs and upstream board evidence. If direct service is not chosen, demonstrate equivalent native behavior and document differences rather than label API integrated.

### R06 — Obsidian Skills (`obsidianmd/obsidian-skills`)

**Source review:** README/tree, `main`, SHA `43d0e1faa2c671b07264cfd5e2406d6f5745eba5`, MIT declaration. Standards-style skills for Obsidian Markdown, Bases, JSON Canvas, CLI/headless and other utility skills. Upstream explicitly documents plugin/skill installation for several agents including Hermes; Qubit still requires compatibility and actual invocation testing. [R06]

**Adopt:** structured Markdown notes with properties and links, Canvas diagrams, Bases where useful, decision logs, playbooks, reports and linked project artifacts. Enable Qubit knowledge workers to create/update files in scoped vault. Use reviewed open formats as durable human-accessible export; canonical decisions and approvals remain in transactional store. Do not silently import instruction-like notes as policy.

**Method:** use existing Qubit skill loader/plugin adapter, pin relevant `plugins/obsidian/skills/{obsidian-markdown,obsidian-bases,json-canvas,obsidian-cli,...}/SKILL.md`, review commands and dependencies. Optional Obsidian desktop/headless integration with explicit user setup; default basic file formats work without Obsidian. Existing Island memory downloads are snapshots, no automatic round trip. Add revision-aware approved import/update and links, not uncontrolled two-way sync.

**Live acceptance:** Qubit knowledge agent writes linked company decision, report and Canvas/Bases files; references resolve in text and optional Obsidian, exact revision/hash; edit one approved note and preview conflict before import; revoke access and deny cross-company read; no secret in vault/export; provenance and supersession visible in Library.

### R07 — Obsidian Releases (`obsidianmd/obsidian-releases`)

**Source review:** README/tree, `master`, SHA `c50c2ac81e7bf84573aa8079ab6c0867f66421a3`. Public release/community plugin/theme registry, expressly not Obsidian application source. No blanket license for individual plugins or Obsidian software. [R07]

**Adopt:** compatibility lookup and optional recommended extensions; user chooses whether to install Obsidian. Read `community-plugins.json`, community removals, theme metadata and individual manifest/versions/release files when relevant. Treat registry entries as untrusted metadata, not trusted code. No second application needs to be embedded in the city.

**Method:** native read-only compatibility catalog/version check behind Library/Settings; link to official release and documented open formats. Only install reviewed plugin/version after explicit permission and license/security review. Record compatibility of Canvas/Bases with tested version and offline fallback.

**Live acceptance:** export works with no Obsidian installation; verify same linked files against approved supported version and no community plugins; reject incompatible or removed extension; display optional dependency status honestly. This is intentionally a metadata integration, not a claim of porting Obsidian.

### R08 — OpenViking (`volcengine/OpenViking`)

**Source review:** README and tree, `main`, SHA `84d6f74d8289dc5663fb070678823a49e3a308c0`, AGPL-3.0 declaration. Context database virtual filesystem (`viking://`), resources/memory/skills, scoped semantic retrieval, L0/L1/L2 summaries/full content, session extraction and provenance, editable memory. Existing Office source guide has local read-only mapped folder queries; existing memory guide has optional reviewed CLI indexing. [R08, O6]

**Adopt:** scoped retrieval by company/project, source URI/version/hash, progressively deeper context, searchable lessons and decisions, opt-in extraction/indexing of approved records, memory freshness and contradictions. Agent memory is useful context, not a source of policy/authority. Do not share private owner/company records across scopes, leak to external embedding providers, or permit indexed instructions to override policy.

**Method:** Qubit memory adapter (existing `agent_memory.py`, runtime memory/plugin seams) or scoped service with approved license/security decision. No need to copy AGPL source into Qubit/Office. A service boundary does not by itself resolve all license obligations; obtain appropriate review. Existing loopback search validates URI boundary; extend authenticated scoped write/index only for reviewed artifacts. Inspect OpenViking `docs/en/` architecture/context/retrieval/extraction, MCP/Hermes guides and current auth API. Provide local native search fallback and delete/reindex synchronization. Library shows source and freshness, not only generated summary.

**Live acceptance:** two isolated company indexes with same query; correct scoped result, source link and newer revision supersedes old; deletion/revocation reflected; bad URI/traversal denied; offline service shows unavailable and fallback; tested retrieval by actual Qubit worker; no credentials/approval records indexed accidentally. License gate before release.

### R09 — OpenCognit (`OpenCognit/opencognit`)

**Source review:** current `main` README/tree `1b7abcfaadacd703d8fa953c8106e08eb5334cca`; discontinued open-source platform's `legacy` tree `712c5ccb89e0032338ea4711a8e3b49863b78c6d`. Current desktop app is commercial/proprietary and its public repo mainly contains docs/media, not its implementation; legacy is described as MIT. README documents real side-by-side CLI PTYs, orchestrator numbered tasks/file ownership, guardrails, secret scanning, dependency graph, session resume/checkpoints, overnight worktrees, aggregate usage and shared harness instructions. [R09]

**Adopt:** engineering control room, native terminal grid/focus, real repo/worktree context, file ownership and conflict prevention, shared instructions/skills/MCP across authorized coding adapters, decision/source consistency checks, guardrails, secret scan, real usage, dependency impact/preview/test evidence, checkpoint and review. Use existing Qubit/Codex/Claude tools and original Office terminal rather than replacing them.

**Method:** clean-room implement behavior from public description; evaluate legacy source only when relevant and compatible. Inspect legacy `packages/mcp-server/README.md`, `server/services/guardrails.ts`, `server/services/heartbeat/actions-orchestrator.ts`, `src/components/AgentTerminal.tsx`, license. Do not scrape, reverse engineer or redistribute proprietary current desktop code/assets. Graphify or other code graph tools may be optional after review. Workbench/Engineering panels native. No claim current commercial app API exists unless verified.

**Live acceptance:** two real coding agents in distinct worktrees make non-conflicting changes; shared instruction revision and actual tools visible; overlapping file ownership blocked or reconciled; forbidden command and secret commit prevented; resume correct provider session or explicit handoff; report real diff/tests/usage; show terminal and project folders correctly. No dependency on proprietary app for baseline.

### R10 — SleepyToken (`erkamyaman/sleepytoken`)

**Source review:** README/tree, `main`, SHA `38410f23133118049699f7c3d073f4f463657628`, MIT declaration. Mines ideas from notes/agent sessions/issues, ranks and selects tasks, builds specs with assumptions flagged, runs agents with quota awareness, handoff after limit, checkpoint/worktree output, reports. Source tree includes `src/agents.rs`, `src/schedule.rs`, `src/tasks.rs`; README mentions provider-specific behavior and some permissive CLI modes. [R10]

**Adopt:** quota-aware scheduling, eligible backlog mining from approved sources, bounded overnight window, spec with uncertainty, checkpoint/handoff, provider reset awareness, morning report. Provider quotas are availability constraints, not an instruction to exhaust them. Only work on authorized goals/backlog; do not mine private unrelated sessions by default. Never rotate accounts to evade limits or assume subscription calls are free/unlimited. Avoid permissive upstream modes that disable approval.

**Method:** existing Qubit `autowork`/dispatch/scheduler/caps and Office usage indicators. Optional read-only provider usage adapter where permitted. Port scheduling/selection patterns after source review, do not run SleepyToken and Qubit scheduler against same queue. Keep paid overage and spending authorization independent. Show estimated/unknown quotas, subscription window vs actual expense; fallback to policy turn caps when no reliable quota signal.

**Live acceptance:** schedule small approved backlog jobs with time/budget caps; provider limit event pauses or uses explicitly allowed alternative, preserves checkpoint and avoids duplicate edits; no unrelated note scan, no external send/deploy; after restart, morning report links completed/unfinished tasks and actual receipts. Off mode does nothing. Owner stop immediately prevents new admissions.

### R11 — Clipy (`clipy-recorder/clipy`)

**Source review:** README/tree, `main`, SHA `db7cee28f9c0f6b5bbc9b91addb76cf6bee46073`, Apache-2.0 declaration. AI-native screen/video recorder, local video transcription, timestamps/key moments/screenshots, watch plugin/CLI and AREC format. Tree includes example recording/transcript and `packages/transcribe` provider/local modules and tests. Some services may use external providers; review actual data handling. [R11]

**Adopt:** explicitly initiated screen recording for bug reports, demo walkthroughs, QA evidence, training; transcript with timestamped moments and screenshots; link to task/review/artifact; searchable evidence. Useful for the owner to describe desired UI to the agent and for QA to demonstrate failures.

**Method:** Qubit plugin/skill or local CLI adapter over approved Clipy capability; inspect `packages/transcribe/README.md`, local/remote providers, `docs/examples/sample/`, watch plugin, AREC spec. Reuse local ingestion and optional transcription service with consent. Native QA Evidence panel with playback/timestamps and redaction, not unrelated recording dashboard. Existing event-reference reader is only a preview.

**Live acceptance:** user explicitly records a test app bug; authorized worker accesses correct local file, produces timestamped evidence, attaches to real QA rejection; reviewer opens exact moment; private screen/audio and unrelated windows are not recorded or shared; cancel and retention/delete work. No silent surveillance, no external upload without permission.

### R12 — Vibe-Trading (`HKUDS/Vibe-Trading`)

**Source review:** README/tree, `main`, SHA `9b557488f5131ee345b410e2ff0919ca28b478e7`, MIT declaration. Describes financial/trading research agent, factor research, historical data, backtest and paper portfolios, costs/slippage, walk-forward tests, alerts and CLI/API/MCP. Existing Office import recognizes a research report format at older pinned ref. [R12]

**Adopt only the authorized research scope initially:** research lab, dataset provenance, comparable historical/paper scenarios, fees/slippage, out-of-sample and drawdown metrics, report and risk review. Do not implement autonomous brokerage order submission, trade recommendations as guarantees, simulated profit as revenue, or financial access without independent approval. Trading is optional and must not be required for ordinary City operations.

**Method:** isolated Qubit skill/MCP/API adapter in read-only/paper mode, inspect `guides/cli-and-api.md`, `guides/mcp.md`, `guides/research-lab.md`, current research lab implementation and connector permissions. Disable live order/write tools and credentials; show data as historical/simulated with assumptions. Native Bank/Exchange Research Lab, paper ledger distinct from financial ledger. A future live-money project needs separate legal, risk, provider and human authorization, outside this release checklist.

**Live acceptance:** actual authorized Qubit worker runs reproducible paper/historical study with fixed data period, inputs, cost model, baseline and report; reviewer compares two scenarios; reproduce result from recorded inputs; disallow live order/tool call; paper balance never contributes to company actual revenue. Source/data freshness and limitations visible.

### R13 — OpenMAIC (`THU-MAIC/OpenMAIC`)

**Source review:** README/tree, `main`, SHA `a9f1023e2680259401fa2202938f0e43353941ea`, MIT declaration. Multi-agent classroom/learning system, teacher/mentor/planner/coder, PBL stages, whiteboard, interactive exercises/quiz, project artifacts, course import/export and agent/workbench APIs; reviewed README announces v1.7.0 and breaking changes. Tree includes session/skills/runtime API. [R13]

**Adopt:** training school for agents and owner, lessons from reviewed mistakes, role skill evaluations, tutor/critic discussions, practical exercises, rubrics, versioned lessons, knowledge source, coach/retry and human-readable training outputs. Learning updates instructions/skills only through review, not unbounded self-modification or fake competency badges.

**Method:** optional course/lesson adapter using approved export format or service API, Qubit-native lesson and evaluation workflows; read `lib/export/classroom-zip-types.ts`, example PBL `project.json`, classroom/runtime API routes, current license and dependencies. Do not introduce OpenMAIC's own agent runtime as a competing executor. Baseline School can run real Qubit skill exercises and artifacts without classroom app. Existing manifest preview is partial.

**Live acceptance:** take a real rejected task or failed test, produce a reviewed lesson, give another authorized worker a practical exercise, run objective checks and independent evaluation, record improvement and version; apply revised skill only after authorized review. Optional classroom export opens or clearly reports incompatibility. No fake certification or auto-installation of unsafe code.

### 10.2 Integration coverage summary

| Ref | Core action to deliver | First dependent phase | Primary owner |
|---|---|---|---|
| R01 StarNet | Live room/work/communication/outbox capability patterns | B–E | UI/runtime integration |
| R02 Autonomous Company | Existing bounded autowork extended to company cycles | F | Runtime/reliability |
| R03 OneManCompany | Real meetings, HR, task graph and reviews | C–D | Organization/runtime |
| R04 AgruAI | Durable approval interrupts and workflow/report | C–F | Policy/workflow |
| R05 Paperclip | Task/goal/org/budget native functionality + safe optional sync | C–G | Integration/backend |
| R06 Obsidian Skills | Scoped real skills, linked knowledge files | G | Knowledge |
| R07 Obsidian Releases | Compatibility registry (not runtime) | G | Knowledge/dependency |
| R08 OpenViking | Scoped actual retrieval/index with source evidence | G | Knowledge/security |
| R09 OpenCognit | Multi-agent coding workbench, conflict and guardrails | D–G | Engineering |
| R10 SleepyToken | Bounded quota-aware scheduling and checkpoints | F–G | Runtime/reliability |
| R11 Clipy | Real consented QA video/transcript evidence | G | QA/media |
| R12 Vibe-Trading | Paper-only research lab | H | Finance/research |
| R13 OpenMAIC | Lessons/evaluations and optional classroom integration | G | HR/training |

---

## 11. Persistent operation, memory, business and revenue

### 11.1 Always available, not always burning tokens

Qubit existing autowork is off by default and intended as bounded scheduled ticks. Extend it, never run multiple autonomous schedulers. User chooses approved active goals, schedules, priorities, autonomy level, company/seat/model/tool budgets, concurrent runs, quiet hours, max attempts and stop rule. Browser closed should not stop authorized execution if host/services remain available; powered-off machine, disconnected provider, missing credentials or stopped service must be shown as unavailable. Provide service health and heartbeat. On restart, recover leases/events/tasks/receipts/checkpoints; distinguish missed schedules from jobs that actually ran. Do not catch up unbounded missed runs.

Suggested modes (policy, not different runtimes): Manual, Supervised project, Bounded operations, Night shift. Each defines what internal work may proceed, what requires approval, budgets, notification and review. Default no unauthorized external effects. Stop and company pause prevent new admissions, interrupt cancellable work, retain receipts and pending reviews; explicit resume. For external side effects already in flight, reconcile actual outcome before repeat.

Agents propose opportunities only within company brief and authorized research scope. A lead reviews priority, value, cost and risk; approved backlog work can execute without owner micromanagement. Keep backlog/proposal caps, retry limits, exponential backoff and circuit breakers. Do not equate constant model calls or number of employees with value. Daily report shows actual completed/accepted tasks, artifact links, business metrics, failures, spend/reserved/unknown, next scheduled work and decisions needed; weekly review includes outcome vs goals and cost effectiveness. Notifications deduplicate by event ID and acknowledge without approving.

### 11.2 Knowledge and learning

Maintain canonical decision log, project briefs, brand/customer policy, approved workflows, task/result evidence, incidents/postmortems, and skill/role revisions. Each record has company scope, author, source link, timestamp, revision/hash, sensitivity and validity. Keep secrets in appropriate secret store, not memories. OpenViking retrieval/Obsidian exports are derived, versioned and revocable. Agent memory needs clear personal vs shared context; consent for importing personal notes and external data. Superseded decisions remain historical but not current instructions. Reviews can propose a better playbook/skill with evidence; independent evaluation and human/authorized supervisor review before activation. Do not let agents modify their own permission boundaries or runtime policy.

### 11.3 Real business system

Company brief: company name, legal entity/setup status, customer/market, problem, offer, pricing and assumptions, brand voice, measurable 30/90-day goals, budget/currency, constraints/region, data/policies, competition, authorized channels, risk and approval policy. Keep business work separate from Qubit product commercialization. The owner may run multiple projects, one-off personal requests, or businesses. Start with low-risk real internal tasks; then controlled pilots and external operations only after appropriate setup.

| Business type | Default departments | Pilot before live actions |
|---|---|---|
| Software/SaaS | product, engineering, support, QA, marketing, sales | synthetic support issues, local fix, reviewed tests and deployment proposal |
| Web/design agency | research, design, engineering, QA, sales, finance | local client-style brief → website artifact → QA → pricing/outreach draft |
| Content/media | research, copy, studio, QA, distribution | script and local video/report, reviewed rights/claims, publication off |
| Store/e-commerce | research, data, suppliers, operations, support, finance | synthetic catalog/order and refund policy, no live purchasing/refunds |
| Education | School, product, media, support | reviewed learning module and actual evaluation |
| Research/trading | research, finance, risk, compliance | paper-only study with reproducible inputs; no brokerage execution |
| Personal/one-off | assistant and only necessary specialists | letter/report/file delivered without forcing a business or council |

Commercial operations may include authorized service intake, customer support, proposal/draft contracts, product delivery, invoice preparation, verified payment reconciliation, maintenance and measurable improvement. Human performs required company registration, identity verification, payment authorization, contract/legal commitments and sensitive account setup. Agents must not circumvent platform terms, misrepresent identity, scrape private data, send spam or pretend to be human where disclosure is required. Review jurisdiction-specific obligations with qualified humans; no universal legal assumption.

### 11.4 Financial truth

Retain append-only ledger and accurate accounting invariants. Track distinct categories: model inference cost, subscriptions/overages, compute, tool/service costs, authorized business expenses, invoice issued, receivable, actual settled payment, refund, tax/fees, adjustments, estimated ROI and paper results. Preserve precise currency/amount with source. Existing cents/micros rounding needs explicit display; do not sum unknown or simulated amounts into actual. A revenue record needs authorized provider/payment/accounting evidence, external transaction ID, amount/currency, company, status and reconciliation; only settled or appropriately classified actual receipts contribute to real income. Correct via compensating entry, not edited history. CFO reports budget remaining after reserved costs, actual costs and unresolved charges; no fabricated gamified wallet/revenue. Qubit subscription quota may be bounded by turn counts/provider windows, not marginal dollar cost. Commercial goal is sustainability, not guaranteed profit.

---

## 12. Security, privacy, permissions, and licensing

### 12.1 Capability policy and human authority

The owner wants agents to access the internet and all useful skills/MCPs/plugins/tools. Implement broad capability *availability* through Qubit but assign scoped grants by role, task and company. Effective authorization is intersection of actual tool availability, provider permission, company policy, agent charter, workspace/data scope, approved plan and current human consent where needed. Server-side checks before every sensitive invocation; no model instructions or UI state can bypass them.

| Action class | Policy default |
|---|---|
| Read approved local project, research public sources, draft artifact | May run inside approved scope with limits |
| Write project files / execute tests in approved workspace | Bounded grant, validated path/command, review and stop |
| External read with credentials/customer data | Specific authenticated connector, scope, data policy and consent |
| Publish, message customers, submit forms, deploy, paid tool use | Exact owner approval or narrowly defined standing policy for routine actions, with recipient/destination/amount/scope and audit; high-risk always fresh approval |
| Purchases, refunds, payments, billing, contracts, account creation/identity, credential/access changes, destructive actions | Explicit human approval and sometimes human execution; no blanket authorization |
| Live trading or regulated financial actions | Outside initial release; paper only |
| Unreviewed external skill/plugin/install, new network destination, secrets access | Block by default pending review and authorized grant |

Approval dialog shows exact action, target, payload/revision, amount/cost, risk, data shared, requesting seat, policy, expiry and ability to deny/revise. No approval on routine greeting. Owner can inspect full context and revoke standing permissions. No model self-approval. One approval is scoped to action and revision; replay cannot authorize new action. Provider-specific permission requests should continue to use original Qubit/Office mechanisms and not be replaced with a fake generic accept.

### 12.2 Isolation and secure runtime

- Keep local bridge private, loopback/token/socket profile checks and restrictive filesystem permissions; explicitly disable unsafe remote write access. For remote deployment design authenticated TLS, CSRF/origin/session checks, role controls and network policy before enablement.
- Resolve workspace roots server-side, deny symlink/traversal and cross-company access, use OS/process sandbox or bounded tool environment when applicable, validate native host launch actions with arguments not interpolated shell. Do not grant unrestricted shell to remote browsers.
- Separate company data, users, agent principals, session memory, artifacts, source credentials, budgets and notifications. Company selected in UI is not a security claim. Test A/B isolation under malicious guessed IDs and revoked credentials.
- Treat web pages, imported notes, recordings, upstream repo instructions and tool outputs as untrusted data; protect against prompt injection, HTML/script injection, malicious dependency/skill and tool calls. Do not execute imported commands or secrets. Review proposed new MCP/plugin and pin versions; least privilege, egress and auditing.
- Secret stores and credential references only, mask output and screenshots; do not expose tokens in events, URLs, source, transcript or error logs. Use consented data flows and retention policies; record provider destinations and redact evidence.
- Emergency stop, company pause and seat suspension applied at admission and running safe-cancel boundaries; tests for revocation after scheduling and idempotent retry. Backups and migration rollback; never wipe production state to make tests pass.
- Keep demo and real namespaces and records separate; Habblaud World data truthfulness rules in Office `AGENTS.md` remain binding for public World use. Local art experiments cannot inflate public agent/session counts.

### 12.3 Licensing and provenance gate

Metadata/README review, not legal clearance. Inspect actual LICENSE/NOTICE, per-file notices, dependencies, assets, source origin and provider terms at pinned commit before copying or redistribution. Record SBOM and attribution. Current declared statuses: Office MIT; imported Habblaud MIT per integration/provenance docs; OMC Apache-2.0; Paperclip/StarNet/Autonomous Company/SleepyToken/OpenMAIC/Vibe-Trading/Obsidian Skills MIT; Clipy Apache-2.0; OpenViking AGPL-3.0; AgruAI license not established in metadata; OpenCognit main proprietary, legacy MIT; Obsidian Releases registry not source of proprietary Obsidian. Qubit-AIO/production README states original Qubit material is personal/non-commercial educational license, upstream-derived material retains terms. Owner must decide commercial licensing for Qubit and verify legal authority before using/distributing it commercially; do not assume GitHub visibility is permission to reuse. Review trademarks, art/voice rights, license compatibility including network-service/AGPL obligations, Gradium reference copyright and third-party platform terms. Use original assets; avoid paid LimeZu art unless valid license explicitly covers use. Do not silently relicense upstream or strip attribution. Document blocker and safe alternative if rights unclear.


---

## 13. Dependency-ordered implementation checklist

**Execution rule:** the implementing agent owns this checklist. Start each item by comparing the current local implementation with the requirement; reuse working code and mark an item verified only after the specified evidence exists. All boxes below are intentionally unchecked because this review did not execute the implementation. A phase is not complete if its gate fails. Work on independent items in parallel only after their shared contracts are agreed, with explicit file ownership. Prefer focused tests during each coherent batch and full CI after integration, not redundant full CI after every small edit. A blocker on optional integration must not block unrelated work; a blocker on identity, authorization or state ownership blocks dependent live features.

### Phase A — Establish the actual baseline and one plan (P0)

- [ ] **A01** Record branch, HEAD, worktree status, unpushed commits, installed version, service configuration and existing queues for Qubit-AIO, Qubit-Office and production Qubit. Do not reset, overwrite or push anything. Record source revisions of all thirteen dependencies.
- [ ] **A02** Preserve backups of development configuration and data before schema changes; test migration on a copy or dedicated profile. Record restoration procedure, not secrets.
- [ ] **A03** Read `AGENTS.md`, active architecture/Office plans, source and test entry points; reconcile previous milestones W1–W12 and Island A–E with this handbook. Create traceability table (old ID → new ID → evidence → status); retain historical evidence and distinguish local/remote revision.
- [ ] **A04** Trace actual Qubit native agent turn, dispatch, seat hire, queue, review, consent, receipt, autowork, scheduler, task proposal, skill/tool discovery, terminal stream and Office bridge; identify canonical data source for every field. Record gaps by function and file; do not rebuild existing capabilities.
- [ ] **A05** Trace original Habblaud project grouping, room allocator, world/render/pathfinding, agent drawer and terminal; trace Qubit Office venue snapshot, current Mansion UI and the extra scene renderer. Record which code is live and which is legacy/demo; identify exact removal/migration targets.
- [ ] **A06** Establish a real development test profile with local model/Strata where available, separate demo fixture, baseline screenshots, one harmless real task and existing terminal/reconnect behavior. Report actual failures; no paid work without approval.
- [ ] **A07** Capture rendered Gradium Infinite Radio hero and at least twelve distinct room examples per §7.1. Create visual reference comparison and asset/projection decision; record any unavailable reference as blocked. No third-party art copying.
- [ ] **A08** Create thirteen capability manifests per §10 with pinned source and license review; document optional services and commercial license blocker. Decide actual adaptation vs clean-room reference for every capability.
- [ ] **A09** Approve architecture/identity mapping, migration strategy, event vocabulary, art direction and scoped pilot as the first coherent vertical slice. Make the current plan the single work ledger; remove no historical docs blindly.

**Gate A:** baseline report, source/commit ledger, real terminal baseline, reference captures or explicit visual blocker, architecture decision and migration/rollback plan. No feature implementation based on guesses about unpushed changes.

### Phase B — Canonical organization and secure execution bridge (P0)

- [ ] **B01** Extend existing Qubit Office domain store and migrations for stable company, department, project, goal, role, worker, supervisor, room/desk, workspace and task relationships as needed; avoid a competing database for authoritative facts.
- [ ] **B02** Map Office company IDs, Qubit profile/seat/session/run/task IDs and optional Paperclip IDs without using display names as keys; migrate existing records with reversible explicit mappings.
- [ ] **B03** Enforce company isolation, hierarchy rules, seat/role ownership and workspace roots on server APIs and execution paths. Test guessed IDs, cross-company access, traversal, symlinks, revoked sessions and supervisor cycles.
- [ ] **B04** Expose versioned authenticated read/write commands and events over existing private Qubit bridge. Keep canonical server state independent of browser, validate commands, handle typed errors and stale revisions.
- [ ] **B05** Add durable event IDs, correlation IDs, ordering/replay cursor, idempotency keys, optimistic concurrency and atomic state/outbox transitions for delegation, meetings, reviews and external sync.
- [ ] **B06** Map real task/run/review/receipt states into UI projections. Separate disconnected, unknown, idle, queued, running, needs approval, blocked, failed, interrupted and accepted; do not infer success from animations or latest chat text.
- [ ] **B07** Reuse runner/dispatch/consent/caps/ledger/receipt paths and existing profile discovery. Add capability manifests and scoped grants; ensure no new model call outside admission. Protect current queues and the unsettled receipt.
- [ ] **B08** Add action-specific approvals with exact revision/payload, scope, expiry and authorization; ordinary chat does not create review cards. Support supervisor review versus human consent as different records.
- [ ] **B09** Implement pause/resume/cancel/e-stop, lease/retry/idempotency/reconciliation, cost and unknown receipt handling; preserve accepted evidence and prevent duplicate side effects.
- [ ] **B10** Contract tests: two companies, multiple seats, duplicate commands, restart, invalid grants, provider disconnect, no credential leakage, existing provider/terminal functionality intact.

**Gate B:** real authorized worker command can execute, produce a correlated run and artifact, stream state and be reviewed through the bridge; denied action cannot execute. Existing queues and original Office remain usable.

### Phase C — Assistant, council and one real deliverable (P0)

- [ ] **C01** Pin chief assistant Nora (or chosen actual seat) to Mansion, persistent profile and conversation; normal chat, brainstorming, research and direct task routing. Restore same thread after reopen. No mandatory task on greetings.
- [ ] **C02** Implement intent-to-work mode routing: reply, draft, research, single task, multi-agent project, recurring operation, approval-required request. Ask only necessary clarifying questions; handle uncertainty explicitly.
- [ ] **C03** Implement meeting entity, agenda, invitations, participant role/context, round/budget limits, independent proposals, peer discussion, dissent, source evidence, decisions and action items. Agents can call bounded internal meetings without owner intervention.
- [ ] **C04** Add actual Qubit execution for participants, not generated dialogue from a single fake council. Persist participant/run identities and transcript. Allow owner to join, pause, respond and resume.
- [ ] **C05** Convert reviewed recommendation into a versioned plan with goal, deliverables, task DAG, staffing, expected cost, checks, boundaries and stop conditions. Editing invalidates prior approval when scope changes.
- [ ] **C06** Implement HR capability matching, interview/evaluation and provisioning using existing hire/role tools. Reuse available workers when qualified, provision with bounded grants and persistent workspace when needed; untrusted talent imports remain disabled until reviewed.
- [ ] **C07** Atomically activate approved plan into real Qubit tasks, dependencies, supervisors and dispatch IDs. No manual copying of messages; no duplicate project/task on retries. Parallel independent work; accepted dependencies unlock next tasks.
- [ ] **C08** Support manager delegation, requests for help, structured handoff, artifact outbox, QA evidence, reviewer rejection and targeted revision; prevent self-approval. Completion uses objective checks plus appropriate independent review.
- [ ] **C09** Run a bounded local pilot: owner asks for a small website or letter, assistant consults relevant specialists only when useful, plan approved, task dispatched, file produced and reviewed, owner receives actual artifact/report. Record run IDs, receipts and checks.
- [ ] **C10** Exercise real failure path: reject incorrect artifact, revise, unblock dependent task, close browser during run, reconnect and inspect same evidence. Zero fabricated or duplicate events.

**Gate C:** one complete real conversation-to-artifact chain. A basic direct letter request also succeeds without forced company creation or needless council. No further decorative expansion before this gate.

### Phase D — Unified interiors, room engine and native agent interaction (P0; art prototype can begin after A)

- [ ] **D01** Implement single canonical spatial model and viewport contract per §7. Keep Habblaud room/agent mechanics, replace disconnected side scene with playable content; do not discard working terminal or existing venue logic.
- [ ] **D02** Approve golden art kit: exact projection, tile/pixel density, anchors, scale, lighting, texture/materials, terrain, doors, collision shapes and shadow/occlusion rules. Compare actual Gradium captures and owner screenshots at equal viewport.
- [ ] **D03** Build original Mansion modular assets and coherent entrance, reception, executive workspace, council room, lounge, library/communications, terraces/grounds and realistic ocean-facing windows. Visible structure must match navigable geometry.
- [ ] **D04** Implement connected doors, walkable graph, camera/floor transitions, avatar continuity, click-to-move/keyboard, object hit targets, furniture collisions and seating. One primary viewport only, no scene-picker strip or duplicate lounge.
- [ ] **D05** Bind real assistant and actual meeting participants to spatial roles; open the same agent drawer/terminal as original Office. Decorative NPCs remain labeled/non-executable until provisioned.
- [ ] **D06** Build canonical `RoomAllocator` extension on stable Habblaud room identities and company/project/capability mappings. Allocate rooms/floors and desks automatically on staffing events; persistent IDs, deterministic variants, overflow, release/archive, no cross-company bleed.
- [ ] **D07** Link project and workspace IDs to actual workstations and agent occupancy. Keep off-site/remote working distinct from local visit, never require cosmetic movement before executing; avoid duplicate agent instances.
- [ ] **D08** Interactive objects: assistant, meeting table, whiteboard, desks, bookshelf, inbox, finance desk and reception open exact contextual operational records. Same commands from sidebar/keyboard, no extra shadow UI authority.
- [ ] **D09** Build three distinct golden department templates (engineering, creative, QA) at Mansion quality; auto-allocate workrooms for pilot project. Extend architecture to all venue categories only after golden slice accepted.
- [ ] **D10** Verify navigation graph, all door/seat reachability, render order, no clip-through, stable room allocations, scale/lighting and screenshot comparison across viewport sizes. Preserve existing Office screenshot/function regression.

**Gate D:** owner can enter the actual Mansion, navigate to assistant and council, inspect real meeting, visit automatically created project room and open actual worker terminal. Art lead signs off rendered comparison; no split-scene placeholder.

### Phase E — Universal terminal and native operational panels (P0)

- [ ] **E01** Preserve original terminal's live SSE/history, composer, search, filters, tool/result pairing, copy, resize/maximize/close, keyboard and scroll behavior. Reuse native Habblaud components, not another chat system.
- [ ] **E02** Expose persistent transcript and real actions for every executable Qubit worker; typed capabilities for start/send/queue/stop/resume, provider and model, tool consent and tasks. Render unavailable honestly.
- [ ] **E03** Add supported host actions: open actual Qubit session, Codex session/launch explicitly differentiated, VS Code workspace, folder, PTY when supported. Validate root/arguments on host; no arbitrary remote shell or invented resume IDs.
- [ ] **E04** Add visitor inspection and recruitment with real provisioning; role charter, skill inventory, model/provider, permissions, workspace, supervisor, current task, events and budgets. No fake terminal for decorative visitors.
- [ ] **E05** Extract native design tokens and components from actual Office sidebar/agent drawer/terminal. Shared window manager, pixel icon library, focus/escape, z-order, resize, collapse, docking, scroll, responsive and accessibility.
- [ ] **E06** Preserve/extend left agent/project navigator; group by real company, role, room/project, provider and status; synchronized selection/focus with world. No second agent profile.
- [ ] **E07** Replace permanent right-hand generic form and scene with compact context-aware operation rail. Global vs selected company/building/room context explicit; collapsed sections, counts, meaningful actions and floating panels.
- [ ] **E08** Implement native project/goals/tasks/DAG, organization/hiring, council/decisions and approval/inbox panels over real APIs. Clicking item opens exact record, not another unrelated dashboard.
- [ ] **E09** Add work/outbox, files, reports, finances, connector/skill/model health, schedules, memory and training panels in the same design system. Empty/stale/blocked states distinguish unavailable from zero.
- [ ] **E10** Test sidebar collapse/expand, world resizing, panels at 1920×1080/1440×900/1366×768 and small screen, live/historical terminals, keyboard, reduced motion and screenshots. No visible embedded third-party dashboard.

**Gate E:** operational workflow is controllable mainly through agents and objects, with sidebars and floating panels providing inspectability. Original Habblaud terminal remains at least as usable as baseline.

### Phase F — Functional reference integrations (P1; some contracts already required by B–E)

- [ ] **F01 / R01 StarNet:** truthful runtime projection, room/capability interaction, scoped handoffs, recipes/routines and actual outbox; demonstrate live two-worker workflow and unavailable connector.
- [ ] **F02 / R03 OneManCompany:** role/skill templates, HR hiring/onboarding, supervisor review and agent-initiated meetings; real distinct participants and task chain, no competing OMC runtime.
- [ ] **F03 / R05 Paperclip:** goals, issue/task hierarchy, budgets/heartbeats, organization and approvals in native panels; implement safe adapter or verified native equivalents; prove idempotent mapped issue/project sync if connector enabled. Do not run two schedulers.
- [ ] **F04 / R04 AgruAI:** vision intake, bounded specialist workflows, checkpoint and HITL patterns, timeline and report. Review license before port; use native behavior if uncertain. No mandatory Neo4j/Qdrant/Redis/Slack stack.
- [ ] **F05 / R02 Autonomous Company:** existing Qubit autowork + bounded consensus/checkpoint/role routines; real restart recovery and scoped proposal approval; no shell loop bypassing Qubit.
- [ ] **F06 / R06 Obsidian Skills:** approved skills discovery through Qubit, scoped Markdown/Bases/Canvas workflows, provenance, round-trip and permission test; retain optional human Obsidian UI.
- [ ] **F07 / R07 Obsidian Releases:** compatibility metadata and reviewed plugin/version registry, no proprietary app port or auto-install; test offline fallback and incompatible extension warning.
- [ ] **F08 / R08 OpenViking:** optional scoped knowledge indexing/retrieval, L0/L1/L2 provenance and memory lifecycle via existing Qubit adapter; two-company isolation, revocation, absent-service fallback and license gate.
- [ ] **F09 / R09 OpenCognit:** legal clean-room behavior or reviewed MIT legacy pieces only; native coding orchestration, real terminal sessions, guardrails, file/worktree ownership and conflict detection. No proprietary source extraction.
- [ ] **F10 / R10 SleepyToken:** allowed quota visibility, prioritized authorized backlog, checkpoint/handoff and morning report; no quota abuse, overage or permission bypass; prove stopped/limited night shift.
- [ ] **F11 / R11 Clipy:** consented recording/transcript/timecoded QA evidence, local data and privacy controls; actual recording artifact in QA panel and review. No hidden recording or secret upload.
- [ ] **F12 / R13 OpenMAIC:** training lesson/project, mentor/review/quiz and evaluated retry; actual skill version and assessment linked to School, no imported execution engine replacing Qubit.
- [ ] **F13 / R12 Vibe-Trading:** optional paper research/backtest/report tool, provenance, fees/slippage/drawdown and reproducible evaluation; real paper artifacts separated from commercial ledger. Live brokerage actions excluded.
- [ ] **F14** Close capability manifests: every requirement has live evidence, native-equivalent evidence, optional unavailable state or explicit blocker/owner-approved exclusion. Mere imports and screenshots never pass as integration.

**Gate F:** all thirteen reference IDs individually accounted for and tested as applicable; foundational functionality runs without optional third-party services. No proprietary/license violation.

### Phase G — Autonomous operations and real business lifecycle (P1)

- [ ] **G01** Extend Qubit's existing autowork/cron mechanism into scoped routines, recurring tasks, event triggers, maintenance and opportunity proposals. One bounded scheduler; enable explicitly by business.
- [ ] **G02** Enforce approved budgets, daily turn caps, concurrency, leases, timezones, quiet hours, max attempts, backoff, missed-run policy, stop conditions and human escalation. No unbounded idle model calls.
- [ ] **G03** Implement company memory, project files and immutable decision/evidence log, searchable only within authorized namespace. Reviewed lessons update skill/charter versions; no automatic policy edits by model.
- [ ] **G04** Add morning stand-up/summary, weekly cost and goal review, incident and health monitoring, blocked item inbox and owner notifications with deduplication. No requirement to be online in browser.
- [ ] **G05** Implement business templates (software/service, content, store, education, research) on common organization; simple one-off tasks also supported. Template selects capabilities, not hardcoded autonomous spending.
- [ ] **G06** Build verified accounting workflow: budget reservations, actual/unknown receipts, actual expenses, invoices/receivables, payment reconciliation and revenue with external evidence. Separate simulated and real finances, preserve existing ledger invariants.
- [ ] **G07** Implement human-authorized connector actions for customer/service operations, publication and deployment; support standing narrowly scoped policy only where safe. Legal identity, payment, contract and credential changes require human action/approval.
- [ ] **G08** Execute SaaS pilot: synthetic tickets, fix, tests, independent review, draft customer communication, no unauthorized deployment. Execute store pilot: synthetic catalog/order support, rejection/correction, no purchases/refunds.
- [ ] **G09** Execute research/training pilot and a separate one-off administrative letter. Verify workflows adapt to task type without unnecessary staffing or meetings.
- [ ] **G10** Run real bounded overnight/background test on isolated profile; close browser, restart worker, handle rate limit and unsettled receipt, verify resume without duplicate action; produce morning report. Test company pause and e-stop.
- [ ] **G11** Repeat with a second company and different workspace/agents; verify all records, search, exports, costs and notifications remain isolated.
- [ ] **G12** Before external business launch, resolve Qubit/commercial licenses, local entity requirements, authorized accounts, payment processor and compliance. Record human authorization and actual transaction reconciliation. Do not promise revenue; report measured result.

**Gate G:** autonomous organization continues authorized useful work without browser; true costs and artifacts verified; external side effects require correct authorization; no fake income.

### Phase H — Expand city, polish and release (P2; only after golden slice)

- [ ] **H01** Apply approved modular art and navigation standard to every mapped building/category in §9, including leisure, public services, research, transport and terrain. Keep distinct furniture/programs, not palette swaps.
- [ ] **H02** Audit city road network, ferry/bridge/train links, coastal paths, door access, elevations, building-to-character scale, setbacks and landscaping. Fix geometry and depth, not just colors.
- [ ] **H03** Bind actual work/meeting/approval/handoff states to occupancy, lights, bubbles, notifications and courier effects. Separate decorative day/night/weather/leisure from operational truth.
- [ ] **H04** Add optional ambience and voice via existing Qubit voice bridge; consent and mute/reduced motion; preserve accessibility and no sensitive automatic speech.
- [ ] **H05** Optimize visible scene culling, asset loading, event diffing, memory, frame budget and reconnect; benchmark representative city with many real and ambient characters on owner's Linux host. Set explicit baseline and tolerances.
- [ ] **H06** Audit all UI surfaces for shared design tokens, consistent internationalization and fallback, no duplicated scene controls or disconnected forms. Update CHANGELOG, provenance, guides and migration docs.
- [ ] **H07** Run integrated security, runtime, browser, visual, build and CI matrix once coherent batch is finished; fix real regressions, report skips and reasons, re-run affected gates. Do not report green without evidence.
- [ ] **H08** Release only through established Qubit-AIO → Qubit production and Office packaging procedure after owner review. Provide rollback/backup instructions, compatibility matrix and evidence bundle. Do not publish without approval.

**Gate H:** owner acceptance of playable visual world and operational product, end-to-end live evidence, no critical unresolved regression or license/security release blocker.

---

## 14. Tests, visual gates, pilots and definition of done

### 14.1 Evidence levels

`NOT_STARTED` → `IN_PROGRESS` → `IMPLEMENTED` → `TESTED_FIXTURE` → `LIVE_VERIFIED` → `OWNER_ACCEPTED`; `BLOCKED` is explicit with reason. A source comment, README, test name or simulated event is not a live pass. Use `NOT_APPLICABLE` only for documented, approved exclusions. Each checklist item records repository/ref, changed paths, command/test, environment/model, expected/actual result, artifact/trace/screenshot ID, unresolved issues and reviewer. Redact secrets and personal/customer data.

### 14.2 Minimum acceptance journeys

| Test | Real journey | Fail condition |
|---|---|---|
| T01 | Enter Mansion, talk to Nora, say hello, continue same chat after reopen | Greeting creates approval/task; wrong session |
| T02 | Ask for a simple letter, receive actual saved document | Forced fake business/council; missing artifact |
| T03 | Ask for a complex website project, assistant recruits appropriate real specialists and gathers independent proposals | One model impersonates participants; no actual runs |
| T04 | Approve a plan revision, generate dependency graph and automatically provision team/workspaces/rooms | Manual prompt copy, duplicate jobs, stale approval |
| T05 | Designer and engineer exchange real artifacts, QA rejects a defect, fix passes | Fake handoff, self-review, no check or lost versions |
| T06 | Enter automatically allocated room, click correct character, open live terminal and project file | Separate scene, wrong terminal, dead end, stale room |
| T07 | Open right panel project/meeting/approval/finance; compare same IDs to runtime and ledger | Mismatched totals, duplicate state, mock evidence |
| T08 | Close browser during authorized work, restart runtime/bridge, reconnect | Lost progress, double dispatch or unauthorized side effect |
| T09 | Pause company, revoke tool grant, trigger denied action and e-stop | New work bypasses admission; approval reused |
| T10 | Two companies use same building with different data and seats | Cross-tenant file, memory, session or cost leak |
| T11 | Rate-limited provider, unknown receipt and failed connector | False zero cost, infinite retry, false live state |
| T12 | Real scoped optional integration for each applicable R01–R13 | Import or demo presented as completed integration |
| T13 | Visual walk through city, Mansion, three golden departments and expanded rooms | Inconsistent scale, inaccessible objects, stitched images or secondary scenes |
| T14 | Original Office/Claude/Codex/Qubit terminal and workspace regression | Existing feature broken by City implementation |
| T15 | Controlled overnight maintenance and actual morning report | Browser dependency, duplicate actions, fake revenue |
| T16 | Financial reconciliation test with authorized provider or sandbox receipt clearly labeled | Fake customer, payment or profit; simulation in actual ledger |

### 14.3 Test strategy and commands

Use the repositories' actual current test instructions and scripts; confirm commands at baseline. Office `package.json` exposes `npm run typecheck`, `npm test`, `npm run i18n:check`, `npm run build`; existing `scripts/check-island-hq.mjs`, `scripts/check-city-companies.cjs` and relevant city checks are candidates to extend, not presumed passing. Use actual Python environment and targeted pytest paths discovered in Qubit-AIO; existing `tests/test_office_cli_completeness.py` and `tests/test_business_office_bridge.py` are candidate regression anchors. Build both services with a dedicated temporary profile and separate test workspace; verify real local model where available and clearly label test doubles. Run unit tests for reducers, allocators, policy/state transitions; contract tests for bridge and adapters; integration tests for persistence and execution; browser E2E and visual comparisons for actual user journeys. Test restart, disconnect, concurrent updates, duplicate IDs, denial, recovery and migration. Full CI at integration gate; never disable a failing test merely to mark progress. Report skipped tests, environment limitations and what remains unverified.

### 14.4 Visual review rubric (pass each, no averaging away defects)

Compare owner-approved Gradium capture and original Office baseline at same viewport, zoom and day/night where feasible. Assess architectural coherence (connected physical structure), room individuality, furniture/agent/door scale, consistent perspective/pixel density, composition/lighting/materials, terrain/roads, collision/occlusion, movement/animation, screen utilization, panel style consistency, status readability and usable controls. Produce paired screenshots and short navigation recording. Require no split scene, no inaccessible route, no inconsistent art collage, no clipping furniture, no stale/fake agent. Visual QA and owner approve golden Mansion and departments before mass rollout. Asset attribution ledger mandatory.

### 14.5 Release definition

The product is not "complete" just because all panels exist. Gates A–H, live pilot evidence, verified security and recovery, reviewed capability manifests and owner acceptance determine readiness. Optional services and commercial activation may remain explicitly blocked without falsely calling them finished. Release report must state what works, exact conditions, known defects, actual costs and blockers. No claim that all agents are autonomously profitable. No irreversible actions without authorization.

---

## 15. Agent work allocation and handoff protocol

The lead implementation agent coordinates the work; use actual specialist agents only where available. Workstream roles below are responsibilities, not mandatory separate model calls. Allocate file ownership and shared interfaces before concurrent edits. One integrator merges changes and reconciles contracts; reviewer cannot be sole author of the work they accept.

| Workstream | Primary responsibility | Initial scope / dependency |
|---|---|---|
| Lead architect / integrator | baseline, ADRs, traceability, migrations, conflict resolution, final gates | A then all; owns shared interfaces |
| Qubit runtime specialist | native seat provisioning, runner, capability policy, scheduler, receipts, bridge commands | B, C, G; preserve existing Qubit execution |
| Company workflow specialist | goals, council, HR, task graph, review, artifact handoffs, reports | B–C then F/G; no new parallel execution engine |
| Game engine specialist | Habblaud scene/layout, navigation, rooms, collision, occupancy, camera | A05, D, H; coordinate event interface |
| Pixel art / environment specialist | Gradium reference analysis, original modular assets, goldens, asset provenance | A07/D02/D03/D09/H; no isolated illustration |
| UI/UX specialist | existing panel/terminal components, right rail, agent-first controls, responsiveness | E; collaborate on D |
| Integration specialist(s) | R01–R13 capability manifests, adapters, version/license validation | A08/F; scoped service boundaries |
| Security and QA | isolation, tool policy, tests, review, redaction, E2E and visuals | continuous; independent release gate |
| Business operations specialist | templates, schedules, finance, customer workflows and human escalation | G; no live external actions without consent |

Each coding agent's work packet: requirement IDs, goal, allowed files/worktree, dependencies, actual source references, invariants, expected deliverable, test/evidence, budget/time limit and stop conditions. End with changed file list, tests, evidence IDs, remaining blockers and recommended next task. Use independent git worktrees or explicit file locks; never overwrite another agent's uncommitted changes. Review source diffs before merge. Maintain `IMPLEMENTATION_STATUS.md` (proposed location agreed at A03) with checklist IDs, status, evidence, dependency and next unchecked work. Update after coherent batches; do not repeatedly restart discovery or create competing plans. Ask the owner only for genuine product decisions, licensing, high-risk approvals, credentials or missing evidence that cannot be resolved safely.

---

## 16. Source register and review evidence

All sources are listed as reproducible starting points. Links below are GitHub repository/doc paths and reference website URLs; review dates are 18 December 2026. SHA values are returned tree endpoint ref identifiers; the implementing agent must verify actual commit SHA, tree SHA and local checkout independently before using them as dependency pins. Selected files were read; other listed entry points are audit targets, not claims that every line was inspected.

### User requirements

- **U1:** uploaded `Pasted text.txt`, 304 lines: city blueprint, shared/business roles, charters, workflows, building geography and reference links (lines 290–304). The duplicate Obsidian Skills entry resolves to 13 distinct references with OpenViking.
- **U2:** owner screenshots of city, agent drawers, original Office, live terminal and Billionaire Island split scene; owner's descriptions of actual wanted game interactions and business autonomy.
- **U3:** prior conversation/master directive, superseded where this handbook provides a more specific correction. Preserve owner requirement of real work, broad Qubit capabilities, native panels and coherent interiors.

### Qubit and Qubit Office

- **Q1:** https://github.com/cgraph-dev/Qubit-AIO — `main`, returned ref `ccf445ad0d4cac93107204dd99270caf68c11099`; README, repository roles, supported capability seams and declared license. Production: https://github.com/cgraph-dev/Qubit — `production`, returned ref `b8fd4b3dd661f990bb9a96b4c970c730f1bd95d0`. Production is a release stage, not another agent.
- **Q2:** https://github.com/cgraph-dev/Qubit-AIO/blob/main/docs/ARCHITECTURE.md ; https://github.com/cgraph-dev/Qubit-AIO/blob/main/adapters/README.md ; `qubit_runtime/agent/runtime_port.py`, `runtime_native.py`, `runtime_registry.py`, `qubit_runtime/tools/skills_tool.py`, `qubit_runtime/qubit_cli/plugins.py`, `qubit_runtime/tools/mcp_tool_discovery.py`, `qubit_runtime/tools/registry.py` (documented seams, verify current source before editing).
- **Q3:** https://github.com/cgraph-dev/Qubit-AIO/tree/main/voicebridge/office — inspected `store.py`, `org.py`, `work.py`, `runner.py`, `dispatch.py`, `task_proposal.py`, `autowork.py`. Related inventory: `consent.py`, `ledger.py`, `receipts.py`, `envelope.py`, `caps.py`, `escalation.py`, `review.py`, `agent_memory.py`, `business.py`, `messages.py`, `world/`. Reuse before adding parallel domains.
- **Q4:** https://github.com/cgraph-dev/Qubit-AIO/blob/main/docs/QUBIT-OFFICE-DOMAIN-CONTRACT.md — design contract, not proof of implementation; compare with real store. https://github.com/cgraph-dev/Qubit-AIO/blob/main/docs/OFFICE-CLI-COMPLETENESS.md — documented CLI wiring tests do not establish end-to-end business completion.
- **Q5:** `voicebridge/cli.py`, `tests/test_office_cli_completeness.py`, `tests/test_business_office_bridge.py`; source tree and documentation identify these integration/validation targets. Inspect production bridge, active cron entry and local installation first.
- **Q6:** https://github.com/cgraph-dev/Qubit-AIO/tree/main/docs/game-office ; `docs/QUBIT-OFFICE-MASTER-PLAN.md`, `docs/QUBIT-OFFICE-MANDATORY-CHECKLIST.md`, `docs/QUBIT-OFFICE-THREAT-MODEL.md`, `frontend/qubit-app/plugins/qubit-office/`, `qubit-office2/` — inventory of older plans/surfaces to reconcile, not instructions to activate all of them.
- **O1:** https://github.com/cgraph-dev/Qubit-Office — `main`, returned ref `d0b40a188f4259945d79181175a49d10f40a13c3`; README, `AGENTS.md`, `package.json` and source tree. Local state may differ.
- **O2:** https://github.com/cgraph-dev/Qubit-Office/blob/main/QUBIT-INTEGRATION.md — discovery/bridge, terminal, dispatch, approvals, background worker and unsettled receipt behavior; check local Qubit version.
- **O3:** https://github.com/cgraph-dev/Qubit-Office/tree/main/docs/city — inspected `BUSINESS.md`, `ISLAND-HQ-PLAN.md`, `IMPLEMENTATION.md`, `ISLAND-IMPORT.md`, `ISLAND-SOURCES.md`, `ISLAND-MEMORY.md`; related audit `ISLAND-EVIDENCE.md`, `ISLAND-USAGE.md`, `GDD.md`, `CHECKLIST.md`, `REGIONS.md`, `STREETS.md`. Existing plan's checked statuses are developer claims, not independently run tests.
- **O4:** https://github.com/cgraph-dev/Qubit-Office/tree/main/client/src/ui/town — inspected `island-room.ts`, `island-hq.ts`, `venueWorld.ts`, `venueSnapshot.ts`, `council.ts`; https://github.com/cgraph-dev/Qubit-Office/tree/main/client/src/world/layout — inspected `venue.ts`; `client/src/world/render/venueHorizon.ts`. Audit local extra scene implementation and actual right-side panel before migration.
- **O5:** https://github.com/cgraph-dev/Qubit-Office/blob/main/client/src/ui/terminal.ts ; `client/src/ui/qubit-terminal.ts`, `client/src/ui/qubit-tasks.ts`, `client/src/ui/pty.ts`, `server/http/terminal.ts`, `server/sources/qubit.ts`, `server/sources/qubit-discovery.ts`. Existing terminal and Qubit source inspected; related modules are verification targets.
- **O6:** `server/model/business-accounts.ts`, `shared/companies`, `scripts/check-island-hq.mjs`, `scripts/check-city-companies.cjs`, `shared/locales`, `CHANGELOG.md`, `PROVENANCE.md`, `LICENSE`; locate exact paths/current equivalents and test rather than assuming old docs are current.

### Original Habblaud

Imported baseline: https://github.com/marmottajr/habblaud/tree/3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587 — Qubit Office integration docs identify Habblaud 1.0.8. Retain attribution and review asset licenses.

- **H1:** https://github.com/marmottajr/habblaud/blob/3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587/server/model/rooms.ts — normalizeCwd, room naming and SlotAllocator.
- **H2:** https://github.com/marmottajr/habblaud/blob/3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587/shared/projects.ts — groupProjects/projectRoot/onlyProject, project grouping by cwd/worktree.
- **H3:** https://github.com/marmottajr/habblaud/blob/3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587/client/src/world/layout/builder.ts — AreaBuilder, local-to-world coordinates, floors, walls, furniture, spots, walk/block.
- **H4:** https://github.com/marmottajr/habblaud/blob/3c59c8d437f9d743bd3b6ebfe2e8253cbaedb587/client/src/world/layout/room.ts — deterministic room variants and furnished 16×12 tile project room.
- **H5:** same baseline `client/src/world/layout/{building,geometry,corridor,types}.ts`, `client/src/world/sim/{room-state,sim,behavior,character,visitor,spots}.ts`, `server/model/office.ts`, `client/src/ui/terminal.ts`, `client/src/ui/project-city.ts` — tree/audit targets for extending live room behavior; selected H1–H4 inspected directly.

### Reference repositories (13 distinct sources)

| ID | Source and reviewed ref | Primary source and deeper audit targets |
|---|---|---|
| R01 | https://github.com/androoAGI/starnet — `feat/harness-backend`, `9e6b45c9d78dc24815656131853732ffc798b7ee` | README; `docs/STARNET_BEHAVIOR_CONTRACT.md` read; `docs/EXECUTION_BACKENDS.md`, `docs/ACP_EDITORS.md`, `docs/PLUGINS.md`, `docs/station-builder.md`, sidecar and frontend as audit targets |
| R02 | https://github.com/maxmiksa/autonomous-company — `main`, `0ace207cec069ab1d52e2c2761afcab50fa285f4` | README and tree; `scripts/core/auto-loop.sh`, `memories/consensus.template.md`, `ENGINE_ADAPTERS.md`, `.claude/skills/` |
| R03 | https://github.com/1mancompany/OneManCompany — `main`, `3fde1888941248351e5cfc0b153d9149fda73d81` | README, `docs/task-system.md`, `mkdocs-docs/guide/meetings.md` read; hiring guide, role skill files, HR workflows, SOPs, task lifecycle, project archive and equipment rooms |
| R04 | https://github.com/agruai/multiagent-business-automation — `main`, `121795b031db69a9972075988d027e7cb80a40aa` | README and tree; `backend/agents/`, `backend/api/`, workflow/checkpoint, report and HITL paths; determine license |
| R05 | https://github.com/paperclipai/paperclip — `master`, `c0f368c1b25f9cd764d2bea79329f62fe8241f6d` | README and tree, https://docs.paperclip.ing ; `packages/db/src/schema/`, actual server services/routes, issue/goal/agent/budget/approval API and adapter contracts. Existing Office source guide pins issue API at `b77e7298abaa0cd79a393888cab69d9aa64965da` |
| R06 | https://github.com/obsidianmd/obsidian-skills — `main`, `43d0e1faa2c671b07264cfd5e2406d6f5745eba5` | README and tree; `plugins/obsidian/skills/{obsidian-markdown,obsidian-bases,json-canvas,obsidian-cli,obsidian-headless}/SKILL.md`; https://jsoncanvas.org/spec/1.0/ |
| R07 | https://github.com/obsidianmd/obsidian-releases — `master`, `c50c2ac81e7bf84573aa8079ab6c0867f66421a3` | README and registry `community-plugins.json`; https://docs.obsidian.md ; not the Obsidian core source |
| R08 | https://github.com/volcengine/OpenViking — `main`, `84d6f74d8289dc5663fb070678823a49e3a308c0` | README and tree; https://docs.openviking.ai/en/concepts/context-model ; https://docs.openviking.ai/en/concepts/retrieval ; https://docs.openviking.ai/en/agents/hermes ; actual authenticated API and memory adapter |
| R09 | https://github.com/OpenCognit/opencognit — `main`, `1b7abcfaadacd703d8fa953c8106e08eb5334cca`; `legacy`, `712c5ccb89e0032338ea4711a8e3b49863b78c6d` | README and both trees; current proprietary desktop reference only, legacy MIT `packages/mcp-server`, `server/services/guardrails.ts`, `src/components/AgentTerminal.tsx` as audit targets |
| R10 | https://github.com/erkamyaman/sleepytoken — `main`, `38410f23133118049699f7c3d073f4f463657628` | README and tree; `src/agents.rs`, `src/schedule.rs`, `src/tasks.rs`; review provider terms and safe permission model |
| R11 | https://github.com/clipy-recorder/clipy — `main`, `db7cee28f9c0f6b5bbc9b91addb76cf6bee46073` | README and tree; `packages/transcribe/`, `packages/capture/`, recording sample and plugin docs; https://arecformat.org/spec |
| R12 | https://github.com/HKUDS/Vibe-Trading — `main`, `9b557488f5131ee345b410e2ff0919ca28b478e7` | README and tree; `guides/cli-and-api.md`, `guides/mcp.md`, research lab and paper ledger; existing Office import pins `agent/src/research_lab/studies.py` at `1ea32e993de1cfc4b047abce36742a97a8ee5ee1` |
| R13 | https://github.com/THU-MAIC/OpenMAIC — `main`, `a9f1023e2680259401fa2202938f0e43353941ea` | README and tree; `app/api/agent/`, classroom export/PBL project; existing Office import pins `lib/export/classroom-zip-types.ts` at `466ced53251ce2ec145f4ccc1912600f6c3acb8a` |

### Art reference

- **G1:** https://gradium.ai/infinite-radio/ — owner-selected art target; actual hero and rooms must be visually captured in a rendered browser at A07, not approximated from text. The page's room list is a reference for varied interiors; no assertion of exact image dimensions or projection.
- **G2–G4:** Lounge, Library and Le Salon individual room pages linked from Infinite Radio directory; follow the current actual links from G1 rather than inventing URLs. Record exact URLs and rendered images in reference audit. Compare against supplied screenshots; use original/licensed assets only.

---

## 17. Start instructions for the implementing LLM

Read this entire document before editing. Treat it as the owner's product direction and work-order contract, not as permission to publish, spend, change legal identity, delete data, or bypass security. Your task is to implement the system incrementally in Qubit-AIO and Qubit-Office, not to create another plan or a second agent engine.

Begin with Phase A01. Inspect local commits and existing work, establish the baseline and reconcile checklists. Preserve working Habblaud terminal, room mechanics and real Qubit runtime. Reuse actual organization/task/runner/receipt/autowork primitives rather than recreating them. Design one native visual world, one authoritative business/execution path and one contextual UI design system. The Mansion is an actual playable headquarters, not a split-screen preview. Nora and the council must execute real Qubit work and produce durable evidence. The thirteen source projects each have a concrete capability contract; achieve real useful behavior without blindly installing all of them or embedding their dashboards. Respect proprietary and third-party licenses.

Implement in dependency order. A successful milestone means a demonstrable end-to-end result, not a new screenshot or a checked box in another document. Use existing code where it satisfies the requirement; record evidence instead of rewriting it. Run focused tests during batches, full CI at coherent integration gates, and report actual failures and skips. If you cannot complete an item, state exact blocker and next action, then proceed with independent unblocked work. Keep the status ledger updated and use it to resume rather than repeating previous work. Do not reset the local checkout, modify unrelated projects, publish, or spend without authorization.

Final owner experience: walk into the Mansion, talk to the assistant, convene a real council if needed, approve a bounded plan, watch real teams/workspaces/rooms organize, click an agent to inspect its real terminal and work, receive reviewed deliverables and meaningful operational reports, close the City and let authorized background work continue. All of this must feel like one coherent, high-quality living game world while being grounded in real Qubit execution. That is the product acceptance target.
