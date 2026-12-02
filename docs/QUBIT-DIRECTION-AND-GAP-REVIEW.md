# Qubit direction and gap review — what it was meant to become, what exists, what is missing

**Status:** review, source inventory, and gap register. **Not a verdict.** Nothing here is
`VERIFIED`, `COMPLETE`, `M1`, `M2`, or a parity claim. Numbers are point-in-time and name the
instrument that produced them; re-run the instrument before acting on one.

**Date:** 2026-11-27 (session review).
**Scope:** the living docs, the recovered archived contracts, the current code tree, and the
session's own comparison/gap documents. The archives are history, not current authority; where
they still bind, `docs/DECISIONS.md` carries the ruling.

---

## 0. Session recap

- `/qubit-office2` (Agent Quest) and `/qubit-office3` (Voice Chat) were deleted with every
  registration, route, voice alias and attribution row. The `office23` spec was retired
  (commit `7c41ab8db`).
- `docs/QUBIT-OFFICE-VS-HABBLAD.md` was created and extended: Habblaud vs Qubit Office vs StarNet,
  the capability map, the cross-project matrix, and the first Qubit gap analysis
  (`600bf92b6`, `97f665b2a`, `a17640765`, `c524f6eb2`).
- During verification, `GET /plugin-apps/qubit-office/habblaud/LICENSE` was found to 404 because
  `_serve_plugin_app` appended `index.html` to extensionless notice files. It was fixed and pinned
  by `test_extensionless_licence_is_served_as_a_notice` (`275fbb02c`).
- A UI experiment that made the **bare Habblaud app** the default (removing the Qubit docks and
  buttons) was run and then **reverted**. The current `/qubit-office` again mounts the Qubit host
  shell with its seven office menu buttons. The experiment was wrong because the owner asked for a
  visual restore, not a removal of pages; the intended Office mounts Habblaud **and** the framed HUD
  inside the Qubit shell (see §1.3).
- Current worktree has two modified files from another session
  (`qubit_runtime/qubit_cli/mcp_config.py`, `qubit_runtime/tests/qubit_cli/test_mcp_config.py`);
  they are not part of this review.

---

## 1. What Qubit was meant to become

### 1.1 Identity

Qubit is a **personal AI agent** — an all-in-one assistant (coding agent, caretaker, teacher,
personal bot, business organizer) that absorbs other agents' capabilities and becomes more than any
one of them. It is not "a fork"; upstream lineage is provenance (`docs/IDENTITY.md`, ruling 1 in
`docs/DECISIONS.md`). Zero legacy brand on product surfaces, with legal attribution the exception
(`docs/BRAND.md`).

### 1.2 One product, one authority

`8TF_SOURCE_OF_TRUTH` (recovered from `git show eafb54e26^:docs/archive/2026-09-21/8TF_SOURCE_OF_TRUTH.md`)
defines the intended architecture:

```text
pinned Hermes source foundation + Qubit-owned fork
        -> Qubit rebrand
        -> Qubit VoiceBridge integration
        -> reviewed OpenClaw capability integration
        -> one Qubit broker, policy, audit, and emergency-stop authority
```

The acceptance rules are explicit: no worker that merely imitates Hermes JSON/CLI; the Hermes
source must be executable from the packaged Qubit tree; no mock identity; no OpenClaw feature
reported integrated while it remains external-only; and **no competing routers, memory stores,
schedulers, voice listeners, TTS paths, permission systems, audit stores or emergency stops**.
Dashboard, CLI and voice must use the same backend and the same policy decisions. The office
invariant `C3` repeats this: no second store, loop, memory, bus or message log
(`docs/game-office/95-CONTRACT.md`).

### 1.3 1:1 parity with three upstream apps

`docs/PARITY_PLAN.md` is the current parity directive:

- `joeynyc/hermes-hudui` → the **HUD**, framed **inside Qubit Office**
  (pin `be83208f48b7a1c67b7816837c8df71a61ef7edf`).
- `nesquena/hermes-webui` → the **Workbench** (pin `f328d3f8…`).
- `abundantbeing/hermes-browser-extension` → the **browser companion**
  (pin `a0fa4e82…`).

The owner decision recorded in "Office mounting — decided, and already built" is literal: **the
Office page is the vendored Habblaud iframe; the HUD is framed from inside the Office dock** at
`/qubit-hud` (`frontend/qubit-app/plugins/qubit-office/game/ui/HudPanel.ts`). The F00–F17 vector
shell is the explicit `?shell=1` fallback (`docs/OFFICE-DOC-RECONCILIATION.md`). "1:1" means
**visual 1:1 literally** and **behavioural 1:1 as a contract** (routes, request/response shapes,
status codes, side effects), rewired onto Qubit's one authority; every upstream file is
`ported`, `rewired`, `declined` with a reason, or a gap. `docs/PARITY_LEDGER.json` is the
instrument; a route absence is a gap, not a neutral difference.

### 1.4 Capability, voice and authority contracts

The pre-reset contracts (recoverable read-only from
`git show eafb54e26^:docs/archive/2026-09-22-pre-reset/…`) are still the clearest statement of the
product promise:

- **Capability parity** (`QUBIT_CAPABILITY_PARITY_CONTRACT`): four dispositions only —
  `IMPLEMENTED`, `SAFE_EQUIVALENT`, `OPERATOR_ONLY`, `OPEN`; `OPEN` is the fail-closed default.
  A 200 route, a button, a catalog row, or a typed refusal alone is **not** completion. A refusal
  is `SAFE_EQUIVALENT` only when its allowed counterpart works end to end.
- **Voice actionability** (`QUBIT_VOICE_ACTIONABILITY_CONTRACT`): every capability must be
  commandable by voice through the same canonical operation as CLI and dashboard. The per-capability
  record is the unit; "the voice registry exists" is not evidence. STT/TTS/realtime are replaceable
  roles; changing a role must not change the canonical operation, confirmation, policy, e-stop or
  audit. The count of conforming capabilities is explicitly **UNKNOWN / NOT VERIFIED**.
- **Authority** (`QUBIT_AUTHORITY_MATRIX`): one canonical authority for agent/model dispatch, local
  actions, web, files, gateway, voice, CLI and `/chat` PTY; no shadow backend.
- **Page-by-page parity** (`QUBIT_PAGE_BY_PAGE_PARITY_EXECUTION_PLAN`): every page has a definition
  of done, not just a route.
- **Final verification** (`QUBIT_FINAL_VERIFICATION_AND_RELEASE_GATE`): eighteen gates — direct
  comparison, provenance manifests, capability inventory, CLI, dashboard, voice, `/chat`,
  `/qubit-chat`, model switching, STT/TTS/realtime, migration/rollback, packaging, security,
  branding, deterministic artifacts, full tests, Playwright controls, independent read-only
  verifier. `VERIFIED` is forbidden while any applicable gate is open.
- **Differential parity** (`docs/differential/INTERFACE.md`, purged; recover with
  `git show eafb54e26^:docs/differential/INTERFACE.md`): a frozen v1 interface with a
  normalizer allowlist, row/fixture schemas, result hashing, and fail-closed gates. The contract
  is an **open loss**; the fixture tree survives. Do not re-author the contract from memory.

### 1.5 The business OS (Qubit Corp)

`docs/game-office/` defines a real company staffed by real agents, rendered as a game:

- The owner is a shareholder outside the org; the tower **is** the org structure: floor = building
  level, department = business, room = team, desk = seat (`00-IDENTITY.md`).
- Product law: never assert unprovable state; money is real; every outbound action is attributable.
- The work loop requires a machine-checkable exit condition, a reviewer exactly one level above,
  a turn budget and an accept/reject path (`27-WORK-LOOP.md`, `95-CONTRACT.md` C17/C31).
- The economy is real: capital, inference cost, revenue, ledgers, envelopes, caps, runway
  (`45-ECONOMY.md`). The org has an intake pipeline (scrape → manager → director → CEO → owner)
  and five division kinds (`12-DEPARTMENT-CATALOG.md`).
- Autonomy is four independent axes — approval posture, runtime, filesystem scope and capability
  grants — not one "full access" switch (`58-AUTONOMY.md`).
- Evolution is baseline + ratchet, with a daily capped reflection (`60-EVOLUTION.md`).
- Milestones M0–M8 each have one observable behavioural proof; the ledger comes before the tower
  (`90-MILESTONES.md`).

### 1.6 Local-first and the steal list

`STEAL_LIST` and `VOICE_BRIDGE_SYSTEM` (2026-09-21 archive) define the local-first posture:
one resident, quantized 4B brain on the 8 GB GPU; AirLLM-style quantization; CopilotKit-style
streaming/HITL/self-learning; OpenSandbox-style isolation and credential vaulting; no whole
framework dropped in — extract the technique and implement it natively. `VOICE_BRIDGE_SYSTEM`
records what shipped (CLHF self-learning, 4B brain, capability broker) and what was partial
(isolated execution).

### 1.7 Release gates

`docs/PARITY_PLAN.md` Phase 4 is the independent verification phase; the pre-reset 18-gate release
gate remains the standard. A typed refusal, a catalog row, a route that renders, a seed/projection
record, or a green bounded suite is **not** `VERIFIED`.

---

## 2. What exists today (measured)

| Pillar | State | Instrument |
|---|---|---|
| Runtime | Hermes-derived agent core; tools, channels, cron, MCP, voice (PTT/wake/TTS), memory, approvals/e-stop, profiles, migration, plugins/skills, desktop app | code tree; `docs/STATUS.md` |
| Office page | Habblaud client iframe + Qubit host shell (7 injected Panels buttons) + framed `/qubit-hud`; F00–F17 shell on `?shell=1` | `game/entry.ts`, `OfficeAppShell.tsx`, live `/qubit-office` |
| Office backend | 20 `office_*` tables; ledger, envelopes, caps, org, work loop, task proposals, reviews, artifacts, autowork, characters, theme/FX, campus/tower plan, inside/outside world | `voicebridge/office/` |
| Office CLI | 84 subcommands, all wired (including confirm gates) | `docs/OFFICE-CLI-COMPLETENESS.md` |
| Business OS | Phase 0–7 gates PASS; phase 8 **BLOCKED**; finance/legal/CRM/marketing/people/trading modules implemented and tested; Etsy sandbox; trading paper/testnet only | `evidence/phase-*/manifest.json`, `voicebridge/business/` |
| Parity | HUD: 0 ported / 44 rewired / 151 missing; WebUI: 82 / 105 / 2288 (mostly tests; 98/104 backend live); extension: 365 / 105 / 684; totals 447 / 254 / 3123 | `docs/PARITY_LEDGER.json`, `docs/PARITY_STATUS.md` (2026-11-08) |
| Invariants | Audit found 4 BROKE; fix verification confirms #1/#2/#4 and #3 with an incomplete caller update; re-run the guards | `docs/OFFICE-INVARIANT-AUDIT.md`, `OFFICE-INVARIANT-FIX-VERIFICATION.md` |
| Security | Auth matrix, query-token scoping, traversal and SSE-vs-tower PASS; token injection still **unconditional in `_serve_qubit_index`**; live service binds `127.0.0.1` today | `docs/OFFICE-SURFACE-SECURITY-AUDIT.md`, live `ss -ltnp` |
| Release | No `VERIFIED`; phase 8 BLOCKED; full matrix out-of-scope so far; Windows out of scope | `docs/STATUS.md`, `evidence/phase-8/` |

---

## 3. What is missing or broken

### 3.1 The Office control surface (largest parity gap)

`PARITY_PLAN` says the HUD inside the Office is the **real port** of `hermes-hudui`. Today:

- **HUD:** 0 ported / 44 rewired / 151 missing (`PARITY_LEDGER`). It is a **3-file hand-written
  bundle** (3,638-line `qubit-hud.js`), not the upstream React app (46 frontend files, 9,624 lines).
  It mounts **19 GET** routes; upstream mounts **68** (38 GET, **31 POST**), including cron
  pause/resume/run, session cancel/message, plugin enable/disable/install/update, memory, cache
  clear, gateway restart, and 15 replay operations. The read half works; **the write half is the
  gap**.
- **Replay** (build/clip/fork/publish/export/redact/share-card) has no Qubit counterpart; it is a
  subsystem port, not a route row.
- **Office panels required by the UI contract** are incomplete: CRM, support, marketing,
  finance, contracts, HR, analytics, trading, Memory Room and deliveries have no page; the panel
  catalog advertises 21 panels, but 10 deep links use `?panel=…` that the shell does not parse,
  6 panels have no component, and finance/legal/people are not in the catalog at all.
- **Business modules are not user-reachable:** `finance.py`, `legal.py`, `crm.py`, `marketing.py`,
  `people.py`, `trading.py` have no production call site outside tests and `panel_inventory`
  metadata — no CLI family, HTTP route or page mounts them.
- **Artifacts/OUTBOX:** `office_artifact` is written only by the explicit `qubit office attribute`
  call; there is no automatic capture, HTTP route or page. Habblaud has deliveries; StarNet has an
  OUTBOX.
- **Room Builder publish:** `business/room_builder.py` validates/publishes/rolls back, but there is
  no HTTP route and the shell passes no `onPublish`; the Studio is a local draft.
- **Transcript:** the agent drawer shows `office_event` history and a turn preview, not the
  canonical Qubit session/chat transcript; no deep link.
- **Dictation:** the compat route reports availability; POST writes are refused; there is no
  in-office dictation flow.
- **Terminal:** Qubit Chat has a PTY; the Office intentionally refuses raw PTY and offers no
  read-only view or deep link.
- **Remote office:** the dashboard is loopback/LAN + token; Habblaud's optional HTTPS + login is
  not present (owner decision).

### 3.2 The business OS is half-built

`OFFICE-GROWTH-REPORT` (2026-10-15) and `game-office/90-MILESTONES.md`:

- **M3 (first business, first real dollar)** — *scaffolding built, first real dollar NOT done*.
  There is no customer, order, invoice, checkout or payment-account concept; revenue is
  **ingested** (`record_revenue` with a source/external ref) but never generated. No storefront,
  webhook, or outbound sale path. M3 is **blocked on owner decisions**: first vertical, payment
  rail, legal entity (`99-HANDOFF.md`).
- **M5 (ratchet)** — the autonomous half is unbuilt: nothing generates proposals; every
  `TP.propose` call is a CLI verb. The org can execute work but cannot *notice* work for itself
  (`43-OPEN-ITEMS.md` A2). Memory is empty because the only `memory_written` writer is
  `autowork.tick`, which is **off by default and has never run**.
- **M7 (floorplan editor)** — the diegetic editor/capability registry is not built; the room
  builder is a local draft.
- **M8 (R&D intake floor)** — not built.
- **Capability grants:** every seat gets the terminal `platform="cli"` tool surface with no
  room/seat narrowing. A room is rendering, not a capability grant. The growth report calls this
  the single largest gap versus StarNet: *Qubit's office has more money machinery and less
  authority machinery*.
- **Envelope enforcement:** the audit says no live turn path calls `envelope.spend()`; the live
  turn gates on `receipts.admit` (caps/balance) only. "Above the envelope it is refused" has no
  live enforcer.
- **Broken invariants:** the audit found four BROKE — unmetered reversal can mint metered money;
  a bare `task-review` with no reviewer accepts; a running task can be silently re-claimed; and a
  small approved raise can unlock unlimited spend. The fix verification confirms #1/#2/#4 and
  #3 but records an incomplete caller update. Re-run `tests/test_office_invariants_audit.py` and
  the work-loop guards before trusting any of them.
- **Room layout:** `room_layout.py` is imported by tests only; work rooms can lack the manager's
  desk; geometry constants and the span limit are duplicated across modules; the cost-kind tuple is
  a literal in seven modules (`43-OPEN-ITEMS.md` A1/A3/A8). The layout is data but the geometry is
  code; "placing an object is a capability grant" is not enforced.
- **Docs:** the game-office README index omits 15 documents and carries stale counts; `FACE_H`,
  `ROOM_W/H`, the task-proposal header and the collision claims have drifted from the code
  (`43-OPEN-ITEMS.md` A4/A6/A7). The register itself warns that its prose statuses rot.

### 3.3 Parity (measured)

From `docs/PARITY_STATUS.md` (2026-11-08) and `docs/PARITY_LEDGER.json`:

- **HUD:** 209 upstream files vs 3; 0 ported / 44 rewired / 151 missing. The 44 "rewired" rows map
  onto one hand-written file. Read-only approximation, no mutation half, no React UI.
- **Workbench:** 2,552 upstream files; 82 ported / 105 rewired / 2,288 missing (1,971 are upstream
  tests; 273 assets). Of 104 backend files, **98 have a live counterpart**; the 296 upstream
  routes vs 7 native + 27 shim is the real gap (kanban 26, git 15, extensions 16, onboarding 7,
  MCP 5 have no shim row). The shim is dead at the unprefixed `/api/wb/*` mount.
- **Extension:** wire 26/26 PASS, loads-unpacked 7/7 PASS, context E2E PASS; 365 ported / 105
  rewired / 684 missing. The 28 "missing" backend files are physically present under
  `qubit_runtime/plugins/browser-companion/` — a ledger mapping defect, not lost code. 29 of 320
  frontend files are missing, and there is no live-loaded-browser evidence.

### 3.4 Voice and authority

- The per-capability voice support record is **UNKNOWN / NOT VERIFIED**: the archived contract
  explicitly refuses to infer coverage from the existence of `voicebridge/voice_commands.py`.
- The Office panels, HUD panels, Workbench routes and business modules are not all proven
  voice-commandable through the same canonical operation as CLI/dashboard.
- One authority is the rule; the office `C3` invariant and the 8TF "no second store/loop/router"
  rule are the tests. The unreachable phase-5 modules, the duplicated geometry/cost constants and
  the room-builder local publish are places to re-check.

### 3.5 Security

- `OFFICE-SURFACE-SECURITY-AUDIT.md` found one **HIGH**: the session token leaks to non-loopback
  peers through `_serve_qubit_index`, which injects unconditionally; the A8 loopback-only fix holds
  on `/plugin-apps/…/*.html` only. The live service currently binds `127.0.0.1:8890`, so the live
  exposure is prevented **by the bind**, not by the injector. If `webui.allow_lan` is enabled, the
  leak returns; `voice.yaml` still carries `host: 0.0.0.0`.
- `S2` (blind-probe Referer exemption is over-broad and reads real agent data) and `S3`
  (query-token exception) remain MEDIUM/narrowed; the token is still reachable on loopback by
  design.
- `A9` (re-vendor reproducibility) is OPEN-characterized: the pin and blobs are present, but the
  on-disk build differs; a `--skip-build` re-vendor would publish a different artifact under the old
  commit's provenance.
- The mandatory checklist (`QUBIT-OFFICE-MANDATORY-CHECKLIST.md`) requires OWASP ASI01–10,
  identity/RBAC/ABAC/leases/revocation, MCP OAuth 2.1/PKCE/RFC 8707/audience/tool-definition hash,
  sandbox/egress, approvals, memory, WCAG 2.2 AA, observability/eval, durable recovery, privacy,
  scale and a release gate. Phase 8 evidence exists, but the release remains BLOCKED.

### 3.6 Verification and release

- Phase 0–7 PASS; **phase 8 BLOCKED** (`evidence/phase-8/manifest.json`,
  `release_status: READY_FOR_OWNER_DECISION`). No `VERIFIED`.
- The repo-wide matrix has not been a clean single pass; the bounded Office feature matrix passed
  on a frozen tree, which is not the repo-wide matrix (`docs/OPEN_THREADS.md`, phase 8 entries).
- The 18-gate release gate (comparison, provenance, inventory, CLI, dashboard, voice, `/chat`,
  `/qubit-chat`, model switching, STT/TTS/realtime, migration, packaging, security, branding,
  deterministic artifacts, full tests, Playwright controls, independent verifier) is not closed.
  Windows remains out of scope by ruling 11.
- The differential parity contract (`docs/differential/INTERFACE.md`) and its directory were purged;
  the fixture tree under `tests/fixtures/differential/` survives. Recover the contract read-only
  with `git show eafb54e26^:docs/differential/INTERFACE.md`; do not invent schema fields.

### 3.7 Docs and archives

- The docs index did not list `PARITY_PLAN.md`, `PARITY_STATUS.md` or `PARITY_LEDGER.md`, even
  though they are the current parity authority; this review added them. The game-office
  `README.md` still omits 15 of its own documents (`43-OPEN-ITEMS.md` A7).
- `OFFICE-DOC-RECONCILIATION.md` records 12 stale/false Office claims (default renderer, `?app`,
  module/subcommand/test counts, byte totals, `FACE_H`, `ROOM_W/H`, task-proposal header) and two
  red tests guarding the arrangement. `43-OPEN-ITEMS.md` records the rest.
- The pre-reset contracts and the 2026-09-21 archive are **historical only**; they are recoverable
  by content (`git show eafb54e26^:…`), not live paths. Do not re-create purged docs from memory.
- The owner amendments that set the staged gates and rulings were purged; `docs/DECISIONS.md`
  carries the standing text and the retrieval command.

### 3.8 Local-first / steal list

- Shipped: one local 4B brain, CLHF self-learning, capability broker, partial OpenSandbox-style
  isolation. Still open/partial: full isolated execution, realtime voice adapter, neural voice
  provider seam, the streaming/HITL UI refinements, and the "preload TTS while the model streams"
  latency work. These are improvements, not blockers to the business slice.

---

## 4. The Office design question, reconciled

There are three artefacts that look like "the Office UI"; they are not the same thing:

1. **The Office page** — the vendored **Habblaud iframe** plus the Qubit host shell/docks. This is the
   owner decision in `PARITY_PLAN` "Office mounting". The host shell is not removable UI: it carries
   the Agents/HUD/Approvals/War Room/Command Center/Timeline/Studio/Campus buttons.
2. **The HUD** — a **separate app framed inside the Office dock** at `/qubit-hud`. The target is the
   upstream `hermes-hudui` port (read **and write**), not the current read-only 19-panel bundle.
3. **The F00–F17 vector shell** — the old hand-built renderer, now the explicit `?shell=1` fallback.
   The game-office tower/FX/campus work lives here and in the backend; it is not the default
   renderer.

The failed experiment made (1) disappear and showed only the Habblaud iframe. That is why the pages
and buttons vanished. The correct "visual restore" is to keep (1) and (2), and only revert
**cosmetic** modifications if the owner wants the iframe's local 2Five/Sakuga art removed; that is a
clean re-vendor of the client, not a change to the Office shell.

---

## 5. What "better" looks like

The documents agree on a target that is narrower and more demanding than "more panels":

1. **One authority.** One broker, policy, audit, e-stop, session store, voice path and scheduler.
   No second backend next to the office, no second memory, no second event bus.
2. **Parity is measured.** The HUD (`/qubit-hud`), Workbench and extension are 1:1 in the ledger's
   terms; a route/control/file is ported, rewired with a reason, or a named gap. The HUD write half
   is the largest missing piece.
3. **One real business slice before more facade.** One department, one real agent lane, one real
   workflow, one real sale, restart/recovery with no lost work — then clone it. This is the
   research-gaps verdict and M3's proof; the tower is not the first build.
4. **Capability is a derived grant, not a tool list.** A room/object should grant capability; a
   delegated worker attenuates; a missing approval denies; authority is re-resolved per turn.
   (StarNet's model is the clean reference; Qubit's money side is already stronger.)
5. **Every capability is voice-actionable** through the same canonical operation as the CLI and
   dashboard, with typed refusals only when a working allowed counterpart exists.
6. **Local-first and fast.** One resident quantized brain, no whole-framework drops, streaming,
   self-learning, sandboxed execution.
7. **Verifiable.** The 18 gates and an independent verifier; `VERIFIED` is the only release verdict.

---

## 6. Priority order

1. **HUD write half and the `/qubit-hud` port** — the largest measured parity gap and the intended
   Office control surface. Start with the cheap cron/session mutations; treat replay as its own
   subsystem.
2. **One real business slice (M3)** — customer/order/invoice/checkout/payment or one real
   marketplace path, plus the owner decisions (vertical, payment rail, legal entity). Then the
   invariants and envelope enforcement on a live turn.
3. **Capability grants and autonomous work** — room/object → tool allowlist, monotonic attenuation,
   missing-approval denial, `autowork` on, memory writer, M5 ratchet.
4. **Office panels and surfaces** — the required UI-contract panels (CRM/support/marketing/finance/
   contracts/HR/analytics/trading/Memory Room/deliveries), `?panel=`, artifacts/OUTBOX, room-builder
   publish, transcript deep link, dictation, read-only terminal link.
5. **Workbench and extension gaps** — the 296-route seam, kanban/git/extensions/onboarding/MCP
   shim rows; extension ledger mapping and live-browser proof.
6. **Voice coverage and authority** — a per-capability voice record and a coverage count that is
   measured, not inferred.
7. **Security and docs** — bind/injector token containment (`_serve_qubit_index`), S2/S3, A9
   re-vendor, index/rot repairs, and the release gates.

---

## 7. Not verified here

- I did not re-run the full matrix, the parity ledger, the office suite, the invariant/security
  probes, the Playwright control sweep, or the phase gates. The numbers above are from the named
  documents and their instruments; re-run before acting.
- The archived contracts were recovered read-only from git; they are historical and binding only
  where `docs/DECISIONS.md` says so.
- The live service was checked only for the bind address and the loopback page; no LAN exposure
  test was performed.
- Windows remains out of scope (ruling 11). The UI experiment was reverted; the worktree is clean
  of it, with two unrelated modified files from another session.
