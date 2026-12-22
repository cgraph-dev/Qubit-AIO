# Third-Party Notices

Required attributions for upstream-derived material shipped in this repository.
Each record below carries its upstream repository, pinned commit, license, and
the local divergence. The historical per-record ledger `docs/UPSTREAM_REUSE.md`
was retired in `c67424f29`; references to its `R<n>` record ids below are
historical, and this file is the surviving attribution record.

## Inter and Rajdhani — dashboard webfonts

Inter by the Inter Project Authors and Rajdhani by Indian Type Foundry are
distributed under the SIL Open Font License 1.1. The dashboard ships unmodified
Google Fonts WOFF2 subsets. The original license texts, versioned subset URLs,
and SHA-256 digests are in `frontend/qubit-web/public/fonts-dashboard/`.

## CopilotKit — human-in-the-loop approval semantics

The durable approval store `voicebridge/approvals.py` adapts the tested state
machine from CopilotKit's `use-human-in-the-loop` hook
(MIT © Atai Barkai), reviewed at pinned commit
`e9387e04835545c45744b791aee7c9c03520be31`
(`packages/react-core/src/v2/hooks/use-human-in-the-loop.tsx` and its e2e test).

Adapted behavior: InProgress → Executing → Complete gating; `respond` exposed
only while Executing; settle-exactly-once; abort settles pending work as an
explicit outcome; renderer/listener cleanup.

Local divergence (documented in UPSTREAM_REUSE.md R2): records are durable and
restart-safe via an append-only journal; the upstream hook is in-memory.

MIT License text requirement: include the copyright notice and this permission
statement in distributions:

> Copyright (c) Atai Barkai
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

---

## AG-UI — event types and SSE encoding (Packet 2A)

The typed event contract `voicebridge/events/core.py` adapts AG-UI's
`sdks/python/ag_ui/core/events.py` and `ag_ui/encoder/encoder.py`
(MIT © 2025), reviewed at pinned commit
`821b8c227c6fe7b78de2c8259173dd7cbbdf181b`.

Adapted behavior: EventType strings verbatim for the subset the bridge emits;
snake_case→camelCase wire keys (`messageId`, `toolCallId`, `toolCallName`,
`parentMessageId`, `parentRunId`, `threadId`); central omission of optional
None fields on every serialization path; SSE frame `data: <json>\n\n` with
content type `text/event-stream`; conformance vectors mirrored one-to-one from
the pinned `test_encoder.py`.

Local divergence (documented in UPSTREAM_REUSE.md R1): stdlib-only dict-based
events with explicit fail-closed field specs instead of the pydantic SDK;
chunk/thinking/reasoning families omitted; `RUN_CANCELLED` added locally;
journal-only envelope fields (`seq`, `schema`, correlation IDs) stripped from
AG-UI wire output.

MIT License text requirement: include the copyright notice and this permission
statement in distributions:

> Copyright (c) 2025 AG UI Protocol Contributors
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

---

## OpenSandbox — isolation probe, env policy, and lifecycle semantics (Packet 3B)

The isolated runner `voicebridge/isolated.py` ADAPTS behavior from OpenSandbox
execd (Apache-2.0 © 2026 Alibaba Group Holding Ltd.), reviewed at pinned commit
`6b2023e9b7eb80a940d88e6ae05fcbc0eb0cf23f`:
`components/execd/pkg/isolation/probe.go` (startup Probe + bwrap version parse +
namespace smoke-test argv), `bwrap_linux.go` (findBwrap order, setuid detection),
`config.go` (clearenv + allowlist with secret-shaped deny), and
`specs/sandbox-lifecycle.yml` / `components/execd/pkg/runtime/isolated_session_lifecycle_test.go`
(lifecycle states, terminal reason codes, bounded idempotent stop, reap-on-failed-start).

Local divergence (documented in UPSTREAM_REUSE.md R3): Python stdlib port; no Go
execd/server, seccomp BPF, overlay commit/diff, or native gate FDs; a local
`starting` state and mandatory realpath/symlink-escape rejection are added;
workloads launch inside per-run user-systemd transient units instead of an execd daemon.

Apache License 2.0 requirement: include the license text and copyright notice in
distributions (full text at https://www.apache.org/licenses/LICENSE-2.0):

> Copyright 2026 Alibaba Group Holding Ltd.
>
> Licensed under the Apache License, Version 2.0 (the "License"); you may not
> use this file except in compliance with the License. You may obtain a copy of
> the License at http://www.apache.org/licenses/LICENSE-2.0
>
> Unless required by applicable law or agreed to in writing, software distributed
> under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
> CONDITIONS OF ANY KIND, either express or implied. See the License for the
> specific language governing permissions and limitations under the License.

## HarnessRouter — harness console styles and structure

The `/harness-router` console (`frontend/qubit-web/src/styles/upstream/harness.css`
plus the matching JSX structure in `frontend/qubit-web/src/pages/HarnessRouterPage.tsx`)
ports selectors verbatim from HarnessRouter/harnessrouter (Apache-2.0),
reviewed at pinned commit `f3192445c82da533fe83b125917efb8c3947aef0` (2026-10-02):
the Agent harnesses console in `ui/src/app/v2.css` (`hx-*` panel/header/index-table
rules, `ak-*` sheet/dialog rules) and the skeleton shimmer in `ui/src/app/revamp.css`
(`.sk`). Color/font tokens are remapped to the Qubit theme and upstream product
marks are not carried over. No upstream backend code is used — all data flows
over the existing Qubit family bridge.

Apache License 2.0 requirement: include the license text and copyright notice in
distributions (full text at https://www.apache.org/licenses/LICENSE-2.0):

> Copyright (c) 2026 HarnessRouter
>
> Licensed under the Apache License, Version 2.0 (the "License"); you may not
> use this file except in compliance with the License. You may obtain a copy of
> the License at http://www.apache.org/licenses/LICENSE-2.0
>
> Unless required by applicable law or agreed to in writing, software distributed
> under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
> CONDITIONS OF ANY KIND, either express or implied. See the License for the
> specific language governing permissions and limitations under the License.

## OpenClaw — console styles and structure (workboard, sessions, cron, devices, debug, skills)

The non-Hermes overlay pages (`frontend/qubit-web/src/styles/upstream/workboard.css`,
`upstream-sessions.css`, `upstream-cron.css`, `upstream-devices.css`, `upstream-chrome.css`,
`upstream-compat.css`, plus matching JSX structure in the Task Inbox, Board Admin,
Session Ops, Nodes, Devices, Scheduler, Taskflows, Worktrees, Checkpoints, Memory
Backends, Canvas, MCP Calls, and Skills Review pages) port selectors from
openclaw/openclaw (MIT), reviewed at pinned commit
`7ff3b3be3713751de356800167d67ce752ad0d04` (2026-10-02):
`extensions/workboard/browser/{pages/workboard,widgets,styles}`,
`ui/src/pages/{sessions,devices,cron,worktrees,config,debug,skill-workshop,skills}`,
`ui/src/styles`, `extensions/{memory-lancedb,memory-wiki,active-memory,canvas}`,
`docs/automation`. Color/font tokens are remapped to the Qubit theme and upstream
product marks are not carried over. No upstream backend code is used — all data flows
over the existing Qubit bridges.

MIT License text requirement (copyright notice retained):

> Copyright (c) 2026 OpenClaw Foundation
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.

## OpenMuse — mobile-chat UX patterns (bot + webchat)

The `/qubit-bot` and `/webchat` pages (`frontend/qubit-web/src/styles/upstream/botchat.css`
plus matching JSX structure) adapt chat UX patterns from CopilotKit/openmuse (MIT),
reviewed at pinned commit `9ec439fbaa878197d9d44c2aa982cca55676dd68` (2026-10-02):
`apps/mobile/src/{chat,threads,agent-ui,assistant-response,conversation-queue,conversation-run,screens,ui}`.
No verbatim upstream code is shipped (reimplemented for web in the Qubit theme);
all turns run over the existing Qubit chat/SSE transport.

MIT License text requirement (copyright notice retained):

> Copyright (c) 2026 OpenMuse contributors
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.

## OpenMuse — Goals, Monitors and Ideas domain (agent surfaces)

The Qubit agent surfaces `Goals`, `Monitors` (page watches) and `Ideas` port the
domain model and service behaviour of CopilotKit/openmuse (MIT) at pinned commit
`b06caad7005ac5b6d2b451752a3794a6ae1759c1` (2026-10-04):

- `packages/domain/src/agent.ts` — the `Goal` (line 57), `Monitor` (line 66) and
  `Idea` (line 82) interfaces, their zod input schemas (`monitorInputSchema`,
  `goalInputSchema`), and the `AgentTask["kind"]` enum that includes `monitor`
  and `finance`.
- `apps/server/src/engine/routes.ts` — the `POST /goals`, `POST /goals/:id`,
  `POST /monitors`, `POST /monitors/:id/control`, `POST /ideas/refresh` and
  `POST /ideas/:id` route shapes.
- `apps/server/src/engine/service.ts` — the observable behaviour of
  `createGoal`/`updateGoal` (incl. pause-cascades-to-linked-tasks),
  `createMonitor`/`controlMonitor` (incl. URL safety rejection and the stopped
  monitor restart rule), and `refreshIdeas`/`decideIdea` (idempotent derivation,
  stable-hash ids, retire-obsolete, compare-and-swap on status).

No verbatim upstream code is shipped. Field names, defaults, validation bounds,
state transitions and error semantics are reproduced so the surfaces behave 1:1;
the storage is Qubit's own (existing stores, no new daemons). Where upstream
derives ideas from a mail store Qubit does not have, the derivation reads Qubit's
real stores instead — same rules and evidence shape, no fabricated rows.

MIT License text requirement (copyright notice retained):

> Copyright (c) 2026 OpenMuse contributors
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.

## Optional local skill snapshots

The repository-local `skills/` folder contains third-party instruction and
reference snapshots only; it is not imported by the runtime. Attribution,
exact commits, selected source paths, and license evidence are maintained in
`skills/SOURCES.md`. The included sources are Anthropic frontend-design
(Apache-2.0), the selected Vercel skills (MIT metadata), UI/UX Pro Max (MIT),
Bencium Controlled UX Designer (MIT), and AccessLint’s selected skills (MIT
declared in its plugin manifest). Retain the upstream terms when sharing these
files. Vercel Web Design Guidelines and the unidentified “Kyosaki” skill were
not included because their exact licensing/source is unresolved.

---

## GENOME — semantic-memory contract (Packet 8M)

The optional semantic-memory adapter `voicebridge/memory/semantic.py` +
`voicebridge/memory/journal.py` ADAPT the tested journal/temporal/explain
contracts from GENOME (Apache-2.0 © 2026 Northtek (FrostByte Digital LLC)),
reviewed at pinned commit `ea76cf924b2382499a158b8c7ad8a815913c962f`:
`genome/journal.py` (append/replay/verify), `genome/memory/temporal.py`
(bi-temporal fact windows, believer-aware invalidation, origin-bound
authority), and `genome/explain.py` (stored-data-only recall explanations).

Adapted behavior: hash-chained append-only journal with monotonic seq and
torn-tail recovery; replay + chain verification; `valid_from`-inclusive /
`valid_until`-exclusive temporal windows with point-in-time recall; believer-
aware invalidation; low-trust facts cannot close higher-trust facts.

Local divergence (documented in docs/UPSTREAM_REUSE.md R23): stdlib-only; no
numpy/sentence-transformers/scikit-learn/rank-bm25/PyTorch; no MCP or FastAPI
server; no graph/entity/postgres layers; journal is written after a successful
mutation (not write-ahead); snapshot hashing excludes wall-clock fields; the
opt-in embedding provider reuses the existing Ollama `nomic-embed-text`
endpoint (no new model artifact). Repairs (2026-09-05): the durable dedup
identity is scope-qualified (`mkey = scope\x00<content>`) so identical facts
store independently per scope; mutation methods enforce origin-bound authority
via a `requested_by` source-trust gate; secrets are rejected at every write
boundary and redacted from history/recall/explain diagnostics; corrupt or
newer runtime state is a typed degraded/newer result, never silently reset.
Rejection #2 repairs (2026-09-05): raw external-origin (web/tool/model/
observed) content is never stored or surfaced — it becomes a bounded
non-recoverable reference; the persisted runtime-state configuration is fully
validated on load and write; state writes surface file-fsync/rename/
directory-fsync failures as typed errors instead of swallowing them.
Rejection #3 repairs (2026-09-05): correct() errors never echo caller text;
belief entity/fact_type are bounded single-token identifiers so prose cannot
be smuggled through them; the embedding provider URL is loopback-only (plain
http to 127.0.0.1/::1/localhost); durability failures at every persistence
boundary surface as typed errors with the previous state preserved.
Rejection #4 repairs (2026-09-05): parent-directory creation failures are typed
SemanticStateError; directory-fsync failure after rename is reported as
durability-UNCERTAIN with an explicit recovery/rollback contract (never
claimed preserved or durable); unknown fields are rejected on write and load.
Concurrency (2026-09-05): write_semantic_state is serialized across processes
by a sidecar flock and writes through per-process unique temp files, so
concurrent writers can never produce partial/corrupt/duplicate state (proved by
a real multi-process test with recovery afterward).

The GENOME NOTICE file, preserved verbatim:

> GENOME
> Copyright 2026 Northtek (FrostByte Digital LLC)
>
> This product includes software developed by Northtek (FrostByte Digital LLC).
>
> Licensed under the Apache License, Version 2.0. See the LICENSE file for details.
> Contact: info@northtek.io

Apache License 2.0 requirement: include the license text and copyright notice
in distributions (full text at https://www.apache.org/licenses/LICENSE-2.0):

> Licensed under the Apache License, Version 2.0 (the "License"); you may not
> use this file except in compliance with the License. You may obtain a copy of
> the License at http://www.apache.org/licenses/LICENSE-2.0
>
> Unless required by applicable law or agreed to in writing, software distributed
> under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
> CONDITIONS OF ANY KIND, either express or implied. See the License for the
> specific language governing permissions and limitations under the License.

---

## Ghost — computer-use capability contract (Packet 8N)

`voicebridge/ghost.py` adapts the typed capability/HTTP contract and browser-
role isolation idea from the Ghost computer-use layer for AI agents
(MIT © 2026 Northtek), reviewed at pinned commit
`00811dfb6fe62415c9dc7cc054a88c6fcf237288`
(`crates/ghost-http/src/main.rs`, `crates/ghost-core/src/system/clipboard.rs`,
`crates/ghost-core/src/capture/screen.rs`, `crates/ghost-browser/src/cdp.rs`,
`crates/ghost-core/src/focus.rs`, `crates/ghost-core/src/input/*`).

Adapted behavior: typed desktop-discovery / launch / window-anchoring /
browser-tab-inspection / click / type / scroll / clipboard / screenshot
capability surface; loopback-only CDP; typed outcome states; verify-then-report
receipts; adapter health states; emergency stop.

Local divergence (documented in UPSTREAM_REUSE.md R24): the adapter is Python
over the existing 8F ActionBroker/ActionGate/ActionRunner; all capabilities are
disabled by default; no Ghost subprocess/HTTP server is launched by this
packet; coordinate-only scripts, foreground input, clipboard reads,
browser/CDP control and account/credential operations are high-impact
capabilities requiring fresh exact-hash confirmation; the shell capability is
hard-disabled (`GHOST_SHELL=off`) by default.

MIT License text requirement: include the copyright notice and this permission
statement in distributions:

> Copyright (c) 2026 Northtek
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

---

## mcp-comet — research-only adapter contract (Packet 8N)

`voicebridge/ghost.py`'s `CometResearchAdapter` wraps the typed research-mode
contract of the mcp-comet MCP server connecting to the Perplexity Comet
browser (MIT © 2025), reviewed at pinned commit
`6f10c86b0991ce95d9f41d972429888a111b86d5`
(`src/comet-ai.ts`, `src/cdp-client.ts`, `src/types.ts`).

Adapted behavior: research-mode-only selection; bounded query submission;
source/page-content extraction bounded and redacted as untrusted evidence;
typed unavailable/disabled states; provider disclosure.

Local divergence (documented in UPSTREAM_REUSE.md R25): the local adapter is a
Python contract boundary over the existing broker; it is disabled by default;
`computer` mode and write-capable tools are disabled until Packet 8O; no Node/
TypeScript runtime, no unauthenticated remote MCP mount, and no live connect
happen in this packet.

MIT License text requirement: include the copyright notice and this permission
statement in distributions:

> Copyright (c) 2025
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

---

## Praxis — verified skill memory contract (Packet 8P)

The optional verified-skill-memory store package `voicebridge/verified_skills/`
(`__init__`, `_models`, `_persist`, `_lifecycle`, `_recall`, `_transfer`,
composed `store`; each file <300 lines; shared `voicebridge/state_journal.py`)
ADAPTS the verified-before-remember lifecycle, negative ("known failure")
records, budgeted top-K recall, deduplication/reinforce, and retention tiers
from Praxis (MIT © 2026 Kristian Baer / Northtek), reviewed at pinned commit
`a84d486c900aa1b438b75cc2e881bfc2013af84c`
(`src/skill.ts`, `src/verify.ts`, `src/negative.ts`, `src/retrieve.ts`,
`src/dedup.ts`, `src/utility.ts`, `src/store.ts`, and their tests).

Adapted behavior: `quarantined → verified` only after an owner-gated
acceptance check passes (fail-closed: no/weak/vacuous test → quarantined,
assertion failure → refuted); first-class negative skills with evidence;
top-K recall under a token budget with a separate negatives slot; verified
near-duplicate reinforces while a quarantined duplicate suppresses without
inflating utility; utility-weighted hot/warm/cold tiers; reinforce-failure
re-checks then quarantines; deterministic hash-chain journal.

Local divergence (documented in docs/UPSTREAM_REUSE.md R26): stdlib-only
Python store; no MCP server, Node runtime, or worker_threads sandbox; no
model-proposed code is ever executed (the acceptance verdict is an explicit
operator/owner decision — there is no self-verification path); task text is
stored as a bounded redacted label plus a content hash, never raw model/page
text; verified skills are advisory recipes and the existing MemoryStore
remains the authoritative fact store.

MIT License text requirement: include the copyright notice and this permission
statement in distributions:

> Copyright (c) 2026 Kristian Baer / Northtek
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

---

## Evolve — offline experiment comparison contract (Packet 8P)

The optional controlled-evaluation store package `voicebridge/experiments/`
(`__init__`, `_stats`, `_models`, `_persist`, `_run`, `_promote`, `_transfer`,
composed `store`; each file <300 lines; shared `voicebridge/state_journal.py`)
ADAPTS the pure statistical comparison and promotion guardrails from Evolve
(Apache-2.0 © 2026 Kristian Baer / Northtek), reviewed at pinned commit
`36404a7ac75080370b5157977e3bbe73979c9527`
(`evolve-core/src/promotion.rs`, `evolve-core/src/agent_config.rs`,
`evolve-storage/migrations/0001_init.sql`, and their tests).

Adapted behavior: per-session signals clamped to [0,1] with explicit=5x
implicit weighting; empty → neutral 0.5; wins/losses binarized at 0.5;
Beta(1+wins,1+losses) Monte Carlo posterior; NeedMoreData below 20 sessions
per arm; Promote only at posterior ≥ 0.95, else Hold; deterministic under a
fixed seed.

Local divergence (documented in docs/UPSTREAM_REUSE.md R27): stdlib-only
Python; no Rust CLI, adapter, HTTP proxy, dashboard, or traffic-roll routing;
no mutation from live sessions; no implicit regex feedback; a promoted
experiment is a stored decision record only and applying it remains a manual,
separately authorized operation. The upstream repo ships no NOTICE file, so
Apache-2.0 §4(d) imposes no separate NOTICE carry-forward beyond this record.

Apache License 2.0 requirement: include the license text and copyright notice
in distributions (full text at https://www.apache.org/licenses/LICENSE-2.0):

> Licensed under the Apache License, Version 2.0 (the "License"); you may not
> use this file except in compliance with the License. You may obtain a copy of
> the License at http://www.apache.org/licenses/LICENSE-2.0
>
> Unless required by applicable law or agreed to in writing, software distributed
> under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
> CONDITIONS OF ANY KIND, either express or implied. See the License for the
> specific language governing permissions and limitations under the License.

## Hermes agent — retired vendoring (native replacements shipped)

Qubit previously shipped two verbatim files from NousResearch/hermes-agent
(MIT © 2025 Nous Research), reviewed at pinned commit
`2237be355906fbe6065ce1815711eee52b2d646e` (tag `v2026.9.7`):

- `voicebridge/upstream/hermes_ansi_strip.py` ← `tools/ansi_strip.py`
- `voicebridge/upstream/hermes_sqlite_util.py` ← `hermes_cli/sqlite_util.py`

These files have been REMOVED and replaced by independent Qubit
implementations (`voicebridge/textutil.py`, `voicebridge/sqlstore.py`)
with differential tests against the pinned oracle plus adversarial
tests. The MIT attribution is
retained here and in `voicebridge/upstream/ATTRIBUTION.md` as the
legally required provenance record for the retired vendoring.

MIT License text requirement (retained provenance record):

> Copyright (c) 2025 Nous Research
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## Hermes agent dashboard — vendored baseline (owner amendment 2026-09-11)

`frontend/qubit-web/` (191 files from upstream `web/`) plus
`frontend/qubit-shared/` (18 files from upstream `qubit-shared`) is a
source-level Qubit rebrand of NousResearch/hermes-agent (MIT © 2025 Nous
Research) at pinned commit `2237be355906fbe6065ce1815711eee52b2d646e` (tag
`v2026.9.7`), authorized by the owner amendment of 2026-09-11 and recorded in
the historical provenance ledger (R35) with per-file upstream/local hashes,
patch reasons, and affected regression tests in
`docs/generated/HERMES_SOURCE_COMPARISON.json` (unchanged files remain byte-identical;
rebranded files carry an explicit patch record). Qubit integration, branding,
and OpenClaw additions live in `frontend/qubit-app/` (overlay) and
`voicebridge/qubit_compat.py`; no vendored file is edited without a recorded
patch entry.
`LICENSE` (Qubit school-project terms) does not apply to these paths.

MIT License text requirement (vendored dashboard provenance record):

> Copyright (c) 2025 Nous Research
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## Hermes agent latest parity ports — uploads, report export, Linear preview (MIT)

Ported or adapted from NousResearch/hermes-agent (MIT © 2025 Nous Research) at
commit `89d051cef4283d8006fb52186e751282c05f9d42`:

- `skills/productivity/microsoft-office/scripts/report_md.py` and
  `report_export.py` → `voicebridge/office_report_export/report_md.py` and
  `report_export.py` (verbatim helper scripts, including their MIT headers).
- `hermes_cli/linear_issue_preview.py` →
  `voicebridge/linear_issue_preview.py` (adapted Qubit home constant names, a
  local plain-text excerpt helper replacing the GitHub PR preview import,
  User-Agent naming, and explicit HTTP error response closing; cache, budget and
  credential-ladder behavior preserved).
- `hermes_cli/web_routers/uploads.py`, `files.py` (chat media handler),
  `report_export.py`, and `linear.py` route semantics →
  `voicebridge/chat_uploads.py`, `voicebridge/compat_report_export.py`,
  `voicebridge/qubit_compat.py`, and `voicebridge/qubit_compat_routes.py`
  (adapted to Qubit's profile homes, multipart parser, approved project-root
  confinement, typed response envelopes and OpenAPI compat route table).

MIT License text requirement (retained provenance record):

## Hermes agent — saved gateway connections (latest-Hermes parity)

Ported from NousResearch/hermes-agent (MIT © 2025 Nous Research) at commit
`89d051cef4283d8006fb52186e751282c05f9d42`:

- `qubit_runtime/qubit_cli/gateway_connections.py` ← `hermes_cli/gateway_connections.py`
- `qubit_runtime/qubit_cli/gateway_connections_normalize.py` ← `hermes_cli/gateway_connections_normalize.py`
- `qubit_runtime/qubit_cli/gateway_connections_oauth.py` ← `hermes_cli/gateway_connections_oauth.py`
- `qubit_runtime/qubit_cli/gateway_connections_probe.py` ← `hermes_cli/gateway_connections_probe.py`
- `qubit_runtime/qubit_cli/gateway_connections_reach.py` ← `hermes_cli/gateway_connections_reach.py`
- `qubit_runtime/qubit_cli/gateway_connections_ssh.py` ← `hermes_cli/gateway_connections_ssh.py`
- `qubit_runtime/qubit_cli/gateway_connections_ssh_programs.py` ← `hermes_cli/gateway_connections_ssh_programs.py`
- `qubit_runtime/qubit_cli/gateway_connections_ssh_remote.py` ← `hermes_cli/gateway_connections_ssh_remote.py`
- `qubit_runtime/qubit_cli/gateway_connections_ssh_transport.py` ← `hermes_cli/gateway_connections_ssh_transport.py`
- `qubit_runtime/qubit_cli/oauth_callback_page.py` ← `hermes_cli/oauth_callback_page.py`
- `tests/fixtures/gateway_connections/normalize_cases.json` ← the shared normalizer fixture

Local adaptations: imports renamed to `qubit_cli` / `qubit_constants` /
`qubit_platform`; `utils.atomic_rename` replaced by the runtime-local
`qubit_cli.gateway_connections_publish` helper; Hermes Cloud machine-pass
integration omitted because Qubit has no cloud-agent runtime; OAuth callback
URL completion restricted to http(s) loopback redirects on the callback path;
callback page copy and imagery branded for Qubit; `validate_connection` added
so the dashboard can validate before staging confirmation.

MIT License text requirement: see the retained MIT notice below:

## Hermes agent — Team Gateway relay link helpers (MIT)

`qubit_runtime/gateway/relay/link.py` and
`qubit_runtime/gateway/relay/http_diagnostics.py` are adapted from
NousResearch/hermes-agent (MIT © 2025 Nous Research), reviewed at pinned
commit `89d051cef4283d8006fb52186e751282c05f9d42`:

- `gateway/relay/link.py` → `qubit_runtime/gateway/relay/link.py`
- `gateway/relay/http_diagnostics.py` → `qubit_runtime/gateway/relay/http_diagnostics.py`

Local adaptation: module/import names use Qubit's rebranded runtime
(`qubit_cli`, `qubit_constants`), the bearer-bearing HTTP client uses Qubit's
`open_credentialed_url` with an explicit TLS-or-loopback guard before any
credential leaves the process, and the dashboard routes live in Qubit's
canonical compat table (`voicebridge/qubit_compat.py`) calling the gateway's
`relay-link` control verb (wired in `qubit_runtime/gateway/run_bootstrap.py`).
External Team Gateway responses are never fabricated: a missing gateway or
unprovisioned relay returns typed 503/409 refusals.

MIT License text requirement (retained provenance record):
> Copyright (c) 2025 Nous Research
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## Hermes agent — runtime scope, dotenv parser and transfer-pause dependencies (MIT)

Ported or adapted from NousResearch/hermes-agent (MIT © 2025 Nous Research) at
commit `89d051cef4283d8006fb52186e751282c05f9d42`:

- `hermes_cli/dotenv_parser.py` → `qubit_runtime/qubit_cli/dotenv_parser.py`
- `hermes_cli/env_loader.py` (`_dotenv_rewrite`, `dotenv_text_for_load`) →
  `qubit_runtime/qubit_cli/env_loader.py`
- `hermes_cli/profile_env.py` → `qubit_runtime/qubit_cli/profile_env.py`
- `hermes_scope.py` → `qubit_runtime/qubit_scope.py`
- `agent/runtime_scope.py` → `qubit_runtime/agent/runtime_scope.py`
- `hermes_cli/profiles_initialization.py` (`is_profile_staging`,
  `publish_staging`, consent/config reset helpers, `prepare_imported_tree`,
  `_drop_env_hook_opt_in`) → `qubit_runtime/qubit_cli/profiles_initialization.py`
- `hermes_cli/profile_provision.py` (`_create_lock`) →
  `qubit_runtime/qubit_cli/profile_provision.py`
- `hermes_cli/backup_keep_host/messaging.py` →
  `qubit_runtime/qubit_cli/backup_keep_host/messaging.py`
- `hermes_cli/backup_keep_host/undo.py` →
  `qubit_runtime/qubit_cli/backup_keep_host/undo.py`
- `hermes_cli/backup_keep_host/policy.py` (constants, `merge_config`,
  `merge_auth`, `kept_summary`, `_pausable`, `_pause_store`,
  `paused_jobs_copy`, `routine_stores`, `write_paused_routines`) →
  `qubit_runtime/qubit_cli/backup_keep_host/policy.py`
- `cron/jobs.py` (`skip_missed` pause/resume markers and stale-error
  accounting) → `qubit_runtime/cron/jobs.py`
- `hermes_cli/config_backend.py` (`drop_other_access`) →
  `qubit_runtime/qubit_cli/config_backend.py`
- `hermes_cli/home_data_layout.py` (`PROXY_TOKEN_FILE`, `HOME_ENV_FILES`,
  `is_proxy_token_path`) → `qubit_runtime/qubit_cli/home_data_layout.py`
- `hermes_cli/profiles_config.py` (`_strip_update_installs`) →
  `qubit_runtime/qubit_cli/profiles_config.py`
- `gateway/config.py` (`platform_value`) →
  `qubit_runtime/gateway/config.py`

Local adaptations: `hermes_cli`→`qubit_cli`, `hermes_constants`→
`qubit_constants`, `hermes_yaml`→`qubit_yaml`, `hermes_scope`→`qubit_scope`,
and `hermes_platform`→`qubit_platform`; runtime scope binding uses Qubit's
context-local home/secret/terminal scope helpers; the runtime scope module
omits the newer hosted `Profile` facade whose storage/config-store modules
are not present in this tree; the profile provision port carries the shared
create lock; the backup keep-host policy carries the pause/merge helpers used
by profile transfer without the newer full import-record/service-manager
restore path. Qubit host env prefixes include `QUBIT_`.

MIT License text requirement: see the retained MIT notice for NousResearch/hermes-agent above.

## OpenJarvis skill source resolvers — Apache-2.0

Adapted from [open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis)
at commit `05839014127772bd077ba9ba2a2393a007f63ac6` (Apache License 2.0;
the upstream `LICENSE` carries the full text and copyright).

- Reference sources: `src/openjarvis/skills/sources/base.py`, `hermes.py`,
  `openclaw.py` — clone/pull cache, skill walk, frontmatter preview, commit
  pin, stale-cache refresh fallback, OpenClaw `_meta.json` sidecar.
- Local adaptation: `qubit_runtime/tools/skills_hub_git_sources.py` and
  `qubit_runtime/tests/tools/test_skills_hub_git_sources.py`. Qubit's hub
  (auth, cache, trust, SSRF guards, bundle validation, installer) is not
  replaced; only the resolver semantics were ported.
- Test scenarios adapted from OpenJarvis `0583901`, Apache-2.0:
  `tests/skills/test_sources.py` and `tests/skills/test_source_refresh_fallback.py`.
  Only the resolver-level scenarios that Qubit implements are reproduced
  (layout walk, frontmatter preview, commit pin, stale-cache fallback and
  warning lifecycle); the importer, trust-gate, telemetry and CLI-display
  tests were not ported because those layers are Qubit's own.

## OpenJarvis out-of-process engine adapter — Apache-2.0

The optional `openjarvis` RuntimePort backend
(`qubit_runtime/agent/runtime_openjarvis.py`) drives
[open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis) at commit
`05839014127772bd077ba9ba2a2393a007f63ac6` (Apache License 2.0; the upstream
`LICENSE` carries the full text and copyright). **No OpenJarvis source is
copied or imported into the Qubit process**; the adapter spawns the pinned
`jarvis ask --json` CLI and maps its result onto Qubit's port events.

- Reference interface: `src/openjarvis/cli/ask.py` (`ask` options and JSON
  result shape), `src/openjarvis/evals/backends/external/{hermes_agent.py,
  openclaw.py,_subprocess_runner.py}` (the out-of-process, pinned-commit,
  "foreign code never imports into this process" pattern).
- Local adaptation: `qubit_runtime/agent/runtime_openjarvis.py` plus
  `qubit_runtime/tests/runtime/test_runtime_openjarvis.py`. Qubit owns session
  state and renders system/history into the CLI prompt; OpenJarvis keeps its own
  `OPENJARVIS_HOME`, isolated under Qubit's home.
- Test scenarios adapted from OpenJarvis `0583901`, Apache-2.0:
  `tests/evals/comparison/test_subprocess_runner.py`,
  `tests/evals/comparison/test_third_party.py`,
  `tests/cli/test_ask_e2e.py` and `tests/cli/test_ask_agent.py`. Only the
  scenarios that apply to the Qubit adapter are reproduced (timeout/crash/
  malformed output, commit-pin mismatch, model/tools/agent options, usage and
  tool-result shape); the energy sampler, eval telemetry propagation and
  OpenClaw `payloads` runner are not ported because Qubit does not implement
  those layers.

## OpenJarvis morning-digest prompt/policy — Apache-2.0

The `morning_digest` recipe's synthesis prompt and section policy
(`qubit_runtime/recipes/morning_digest.py`) adapts the "ONLY facts from the
data", "never invent personal context", per-section guide wording and
word-limit brevity rule from [open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis)
at commit `05839014127772bd077ba9ba2a2393a007f63ac6` (Apache License 2.0;
the upstream `LICENSE` carries the full text and copyright).

- Reference sources: `src/openjarvis/agents/morning_digest.py`
  (`_SECTION_PROMPTS`, `_build_system_prompt`) and
  `src/openjarvis/tools/digest_collect.py` (section ordering/format only).
- Local adaptation: `qubit_runtime/recipes/morning_digest.py`,
  `qubit_runtime/recipes/runner.py`, and `qubit_runtime/tests/recipes/`.
  **No OpenJarvis code is vendored or imported.** Qubit's deterministic
  collectors, independent degradation, typed unavailable reasons, CLI, voice
  and cron wiring are original.
- Deliberate divergence: OpenJarvis asks the model to silently omit absent
  sources; Qubit reports each missing connector/credential as a typed
  `unavailable` section so a gap is never hidden.
- The brief's schedule → preparation → urgent-mail ordering also follows the
  Qubit-bundled `google-workspace` skill's `references/daily-brief.md`
  (procedure only, no code copied).

## OpenJarvis research-loop policy — Apache-2.0

The `deep_research` recipe's bounded-retrieval and citation policy
(`qubit_runtime/recipes/deep_research.py`) adapts the research-loop ideas from
[open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis) at commit
`05839014127772bd077ba9ba2a2393a007f63ac6` (Apache License 2.0; the upstream
`LICENSE` carries the full text and copyright).

- Reference sources: `src/openjarvis/agents/research_loop.py`
  (`SYSTEM_PROMPT` citation rules, `max_iterations` tool budget,
  `build_sources_for_client` source cap and `renumber_citations`
  first-appearance renumbering) and `src/openjarvis/agents/deep_research.py`
  (force-synthesis wording after the turn budget).
- Local adaptation: `qubit_runtime/recipes/deep_research.py` plus
  `qubit_runtime/tests/recipes/test_deep_research.py`. **No OpenJarvis code is
  vendored or imported.** Qubit assigns citation numbers deterministically
  from the search results (first-appearance order, de-duplicated), bounds the
  search to 8 results and extraction to 5 pages, and uses Qubit's existing
  `web_search` / `web_extract` tools. The model only writes the brief.
- Deliberate divergence: OpenJarvis runs a planner-executor loop over a
  personal knowledge corpus with `search`/`clarify` tool calls. Qubit's recipe
  is a single deterministic retrieval frame; iterative multi-hop refinement
  remains the native agent's job (it can call `web_search`/`web_extract`
  repeatedly). Unread sources and fetch failures are reported as explicit
  facts and typed section gaps instead of being silently omitted.

## OpenJarvis Google Contacts connector field mapping — Apache-2.0

The read-only Google Contacts connector
(`qubit_runtime/connectors/google_contacts.py`) adapts the People API field
mapping and contact-shape constants from
[open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis) at commit
`05839014127772bd077ba9ba2a2393a007f63ac6` (Apache License 2.0; the upstream
`LICENSE` carries the full text and copyright).

- Reference sources: `src/openjarvis/connectors/gcontacts.py`
  (`_gcontacts_api_list` People API endpoint/fields, `_format_contact` name/
  email/phone/organization mapping, `contacts_find`/`contacts_get_info` tool
  intent) and `tests/connectors/test_gcontacts.py` (field-mapping scenarios).
- Local adaptation: `qubit_runtime/connectors/google_contacts.py`,
  `qubit_runtime/tools/google_contacts_tool.py`, and
  `qubit_runtime/tests/connectors/`. **No OpenJarvis code is vendored or
  imported**; OpenJarvis is not a Qubit dependency. Qubit's credential path,
  scope preflight, pagination bounds, typed refusals, redaction and registry
  integration are original.
- Deliberate divergences: Qubit reads the existing Google Workspace
  `google_token.json` and refreshes it through google-auth (no second OAuth
  flow, token store, or `~/.openjarvis` path); query search uses the People API
  `people:searchContacts` endpoint rather than client-side filtering; the
  connector is read-only and returns bound results, where OpenJarvis also runs
  a bulk document-sync pipeline.

## OpenJarvis trace schema and eval metric names — Apache-2.0

The opt-in local trace store (`qubit_runtime/traces/`) and the offline eval
bench (`qubit_runtime/evals/bench/`) adapt the *field set and reporting shape*
of [open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis) at commit
`05839014127772bd077ba9ba2a2393a007f63ac6` (Apache License 2.0; the upstream
`LICENSE` carries the full text and copyright). **No OpenJarvis source is
vendored, imported, or required at runtime.**

- Reference sources: `src/openjarvis/traces/store.py` (interaction trace
  columns: id, engine, model, query/result, timestamps, token totals, latency,
  metadata), `src/openjarvis/evals/core/types.py` (`EvalResult`/`RunSummary`
  metric names for accuracy, latency, prompt/completion tokens, cost, energy
  and estimated FLOPs), and `src/openjarvis/cli/eval_cmd.py` /
  `cli/optimize_cmd.py` (CLI vocabulary only).
- Local adaptation: `qubit_runtime/traces/` and
  `qubit_runtime/evals/bench/` plus their tests. Qubit's SQLite schema and
  migration/versioning, write-time redaction and length bounds, opt-in
  config/env gate, typed errors, retention/prune semantics, offline JSONL
  adapter and JSON/summary renderer are original.
- Deliberate divergences: Qubit stores only bounded, redacted excerpts and no
  message bodies, raw tool arguments/results or credentials; unknown
  energy/FLOPs/cost stay `null` and the bench reports them as `unavailable`
  rather than `0`; the eval bench makes no model calls and opens no network
  connection. The upstream DSPy-style optimization loop
  (`src/openjarvis/learning/optimize/`) is **not ported and not run** in this
  slice — `qubit evals run` states optimization as unavailable.

## OpenJarvis prompt-variant optimizer idea — Apache-2.0

The offline prompt-variant selector (`qubit_runtime/evals/optimize/`, exposed as
`qubit optimize variants`) adapts the *idea and CLI vocabulary* of scoring
candidate prompt variants against labeled examples from
[open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis) at commit
`05839014127772bd077ba9ba2a2393a007f63ac6` (Apache License 2.0; the upstream
`LICENSE` carries the full text and copyright). **No OpenJarvis source is
vendored, imported, or required at runtime, and DSPy is not a dependency.**

- Reference sources: `src/openjarvis/cli/optimize_cmd.py` (command vocabulary
  only) and `src/openjarvis/learning/optimize/` (the concept of comparing
  candidate prompt variants on scored examples).
- Local adaptation: `qubit_runtime/evals/optimize/` plus
  `qubit_runtime/tests/evals/test_variant_optimizer.py`. Qubit's variant
  validation and bounds, dataset/trace adapters, optional label sidecar for
  trace ids, deterministic prompt-to-variant matching, exact/contains/callable
  scorers, Wilson confidence intervals, refusal codes, and JSON/text reports
  are original.
- Deliberate divergences: this is **offline selection, not an optimization
  run**. It never generates or rewrites a prompt, never calls a model, never
  opens a network connection, and never invents a winner: it refuses when no
  labels exist or fewer than two variants have the minimum labeled samples. The
  upstream DSPy-style loop (prompt proposal, model calls, iterative search) is
  **not ported and not run**; `qubit evals run` continues to report
  optimization as unavailable.

## HermesTV — QubitTV web launcher concept (MIT)

Qubit's QubitTV page adapts the *service list and launcher UI concept* of
[asimons81/hermestv](https://github.com/asimons81/hermestv), reviewed at pinned
commit `fbd445b381ff5f371bf46bdc96a7d79362d9510f` (2026-10-25, MIT,
`Copyright (c) 2025 Nous Research`; the upstream `LICENSE` carries the full
text). **The dashboard launcher vendors no HermesTV source; the native desktop
player port is recorded below.**

- Reference source: `plugin-source/` — `desktop/src/plugin.jsx` (the service
  grid: YouTube, YouTube TV, Netflix, Prime Video, Disney+, Hulu, HBO Max,
  Apple TV+, Peacock, Paramount+), `plugin.yaml` (the `hermestv` plugin
  manifest) and `__init__.py` (the session-scoped `hermestv_*` tool set).
- Local adaptation: a web launcher in the Qubit dashboard that presents the
  same service list as links/tiles. Qubit's page, routing, styling and any
  state are original.
- Not vendored by the dashboard launcher: the native desktop player is a
  separate Qubit Desktop port (recorded below). The dashboard page itself is a
  web launcher only and does not claim native or DRM playback.
- Native-DRM limitation: the upstream preview only validates ordinary eligible
  YouTube playback; signed-in DRM services (Netflix, HBO Max, Apple TV+,
  Peacock) are untested upstream and require the native player/CDM. Qubit ships
  the native player but not the Widevine CDM, so the dashboard launcher treats
  them as web links only and the desktop pane says protected playback is
  unavailable. Neither surface claims in-page, native, or DRM playback.

### Native desktop player (same pin)

The Qubit Desktop native player adapts these upstream files at the same pin
(`fbd445b381ff5f371bf46bdc96a7d79362d9510f`):

- Renderer: `apps/desktop/src/sdk/desktop-media.tsx`,
  `src/lib/player-contract.ts`, `player-context-contract.ts`,
  `player-services.ts`, `player-operation-decoder.ts`,
  `player-agent-bridge.ts`, `tool-media-renderers.ts` and their focused tests.
- Electron: `electron/player/{manager,manager-state,desktop-host,policy,runtime,
  context-capabilities,float-guest-bounds,service-scope}.ts`,
  `platform-hyprland.cjs`, `electron/player-ipc.ts`,
  `electron/player-media-jobs.ts`, `electron/player-native-copy.ts`,
  `public/qubit-tv-worker.py`, the preload player bridge and main-process
  lifecycle wiring.
- Python: `qubit_cli/plugin_desktop.py`, `PluginContext.desktop`,
  `gateway/local_player.py`, `tui_gateway/player_agent.py`, the
  `player.agent.request` contract, the agent callback, and the local-viewer
  lease wiring.
- Plugin: the QubitTV desktop pane and its seven `qubit_tv_*` tools, adapted
  from `plugin-source/` (`desktop/src/plugin.jsx`, `plugin.yaml`,
  `__init__.py`) and rebranded.

Local changes: package specifiers use `@qubit/shared` / `@qubit/plugin-sdk`;
user-facing strings say QubitTV rather than HermesTV; IPC channels are
`qubit:player:*`; the plugin door is gated on the `media.player` capability;
and the private bridge is read through `window.hermesDesktop?.player` with
feature detection. The security model is preserved: session-scoped context
tokens, navigation generation, validated operations, owner-window binding, and
no model-controlled session id.

DRM limitation: the port keeps the upstream CDM readiness probe, but the
shipped Electron 40.10.2 runtime has no Widevine `components` API (upstream
pins Electron 44). The player returns the typed `unsupported` state and the
QubitTV pane shows an explicit "protected playback (Widevine/CDM) is
unavailable" message. Ordinary eligible YouTube playback is the only playback
the upstream preview validates; signed-in DRM services (Netflix, HBO Max,
Apple TV+, Peacock, and the other protected services) are not claimed.

MIT License text requirement: include the copyright notice and this permission
statement in distributions:

> Copyright (c) 2025 Nous Research
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## mattpocock/skills — portable workflow skills (MIT)

Twenty-two Qubit skills are ports of the workflow documents in
[mattpocock/skills](https://github.com/mattpocock/skills) (MIT,
`Copyright (c) 2026 Matt Pocock`), reviewed at pinned commit
`4ae2317ddb22b046e26455e4f9c9b3aaaf62212d` (2026-10-31, "software-factory:
glossary skill for designing a factory (#1316)"). Upstream paths are
`skills/engineering/<name>/`, `skills/productivity/<name>/` and `skills/misc/<name>/`.

Ported skills with their local names and locations:

- From `skills/engineering/`: `ask-matt`, `codebase-design`, `code-review`,
  `diagnosing-bugs`, `domain-modeling`, `grill-with-docs`, `implement`,
  `implement-spec`, `improve-codebase-architecture`, `pr`, `prototype` →
  `skills/software-development/<name>/` at the same names.
- From `skills/productivity/`: `grilling`, `grill-me`, `handoff`, `teach`,
  `to-questionnaire`, `wait-what`, `writing-for-agents` →
  `skills/productivity/<name>/` at the same names.
- From `skills/misc/`: `git-guardrails-claude-code` → `skills/devops/git-guardrails/`
  (renamed), `migrate-to-shoehorn`, `scaffold-exercises`, `setup-pre-commit` →
  `skills/devops/<name>/` at the same names.

Supporting files carried across as `references/` and `scripts/`:
`ask-matt/PHASE-BOUNDARIES.md`, `codebase-design/{DEEPENING,DESIGN-IT-TWICE}.md`,
`diagnosing-bugs/scripts/hitl-loop.template.sh`,
`domain-modeling/{GLOSSARY-FORMAT,ADR-FORMAT}.md`,
`git-guardrails-claude-code/scripts/block-dangerous-git.sh`,
`improve-codebase-architecture/HTML-REPORT.md`, `pr/CREDITS.md`,
`prototype/{LOGIC,UI}.md`,
`teach/{MISSION-FORMAT,RESOURCES-FORMAT,LEARNING-RECORD-FORMAT}.md`,
and `writing-for-agents/SKILL-MECHANICS.md`.

Local changes (the substance — the workflow advice and reference material — is
preserved):

- **Format conversion.** Upstream's `disable-model-invocation: true` has no Qubit
  equivalent and is removed; Qubit has no user-only skill visibility, so those
  skills carry a normal description. Frontmatter gains `version`, `author`,
  `license`, `platforms`, and `metadata.qubit.{tags, category, related_skills}`,
  and every description is rewritten to Qubit's 60-character trigger form.
- **Invocation.** Upstream's "call the Skill tool with <name>" is replaced with
  `skill_view(name="<name>")` (and `file_path=` for supporting files), so a skill
  reaches another through Qubit's actual loader.
- **Rebrand.** No upstream product, vendor, or competitor names appear in skill
  text; `git-guardrails` is retargeted from a foreign tool gate to Qubit's
  `hooks.pre_tool_call` shell hook (exit code 2 blocks, `fail_closed` supported)
  and renamed accordingly.
- **Trimmed routing.** `ask-matt` routes only among the skills that exist in this
  port; upstream skills not ported (`tdd`, `to-spec`, `to-tickets`, `triage`,
  `wayfinder`, `retro`, `wizard`, `research`, `setup-matt-pocock-skills`) are
  named as absent rather than linked.
- **Third-party credit inside the port.** The `pr` skill's Summary visual menu is
  itself adapted upstream from Dex Horthy's `show-me` skill
  ([humanlayer/skills](https://github.com/humanlayer/skills)); that attribution is
  reproduced in `pr/references/CREDITS.md` and travels with this record.
- Body structure follows Qubit's section order (`When to Use`, `Prerequisites`,
  `How to Run`, `Quick Reference`, `Procedure`, `Pitfalls`, `Verification`), with
  shell utilities replaced by native tool names in prose.

Not ported: upstream's `skills/deprecated/` and `skills/in-progress/` trees —
retired and unfinished upstream work respectively, which would ship dead advice.
Also not ported among the finished engineering set: `tdd`, `to-spec`, `to-tickets`,
`triage`, `wayfinder`, `retro`, `wizard`, `research`, and
`setup-matt-pocock-skills`, which are outside this port's scope.

MIT License text requirement: include the copyright notice and this permission
statement in distributions:

> Copyright (c) 2026 Matt Pocock
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## Habblaud — Qubit Office vendored client (MIT)

Qubit Office includes a modified build of the Habblaud client, vendored at
`frontend/qubit-app/plugins/qubit-office/habblaud/` and served from
`/plugin-apps/qubit-office/habblaud/`.

- Upstream repository: https://github.com/marmottajr/habblaud
- Upstream commit: `4ccce2537472fe5a8d432f06974494d2e778ff15` (v0.11.0)
- Local source commit carrying Qubit changes:
  `3303cc16545a585f43bec1a78b94c86f6f9f91a3`
- Licence: MIT
- Copyright (c) 2026 Márcio Junior

The full MIT text ships beside the vendored tree at
`frontend/qubit-app/plugins/qubit-office/habblaud/LICENSE` and in
`PROVENANCE.json`. Qubit modifications are additive: the theme floor-surface
provider plus the Qubit Office document/PWA labels and the English locale pin,
applied by `scripts/vendor_habblaud.py`; the copyright holder is unchanged.
The upstream server, Claude Code mod and Docker setup are not vendored.

## LimeZu — purchased office art (office UI upgrade)

Owner-purchased pixel-art packs held outside the repository at
`the owner's local download (2026-11-09)` (not vendored wholesale; only chosen
files/slices would be added, each with its licence recorded here). Owner
ruling 14 in `docs/DECISIONS.md` permits in-game use with credit.

| Pack | File | sha256 | Licence |
|---|---|---|---|
| Modern Interiors (full) | `moderninteriors-win.zip` | `095a8bc7ea5e7e121003db562187892081c0ca2ff58af35e4df94a63948546a4` | Commercial/non-commercial use; **resale/redistribution prohibited**; credit required |
| Modern Interiors RPG Maker | `Modern_Interiors_RPG_Maker_Version.zip` | `b1f18ecd99f99435782ca33c3de56391d5b70ad5d6ffd4ae04153f82565ffbe1` | Same as full pack |
| Modern Interiors Free v2.2 | `Modern_Interiors_Free_v2.2.zip` (+ byte-identical `(1)`) | `1e38aae8896ec14764a5484a6d6a90a5026c233560ee97865dc8751053fba7f0` | **Non-commercial only**; not used in the product |
| Serene Village revamped v1.9 | `Serene_Village_revamped_v1.9.zip` | `22f5b68d950fd8eeafe65690daa1723c74b68ccbc3db7240c3bd4935915e9041` | CC-BY 4.0 (publisher page; no licence file in archive) |
| Modern User Interface (full) | `modernuserinterface-win.zip` | `d0c07a24d63296b2973246aec042b941c43c17f6a4dc918fa6692973f1a1fe12` | Commercial/non-commercial use **except NFT minting**; **resale/redistribution prohibited**; credit required |
| Character Generator 2.0 (tool) | `Character Generator 2.0 Linux Build.zip`, `Character Generator 2.0 Setup.exe` | `d1d27147db929e4ab7ee563cabc50290c0ba494f0c465504da9588653a2348a9`, `02a368bfa70e0f0e0b36f1757cdf02b85ca2d74fe01b404f8ad81129706e3075` | No licence in archive; art is paid LimeZu content — not redistributable |
| Portrait Generator 1.5.0 (tool) | `Portrait_Generator_1.5.0_Linux_Build.zip`, `Portrait_Generator_Setup.exe` | `88023e668b38117fc1a11eeb5ee48b6ebee648f5dd92669a981c7f19d4d3d037`, `7590c0a8b566510281590587bd5143bd8430039794849b6c12d59957ae9c8855` | No licence file in archive; art is LimeZu's paid content — not redistributed |

Upstream author and credit line: **LimeZu — https://limezu.itch.io**
(Modern Interiors: https://limezu.itch.io/moderninteriors; Serene Village:
https://limezu.itch.io/serenevillagerevamped).

Modern Interiors `LICENSE.txt` (quoted verbatim from the purchased archive):

```text
MODERN INTERIORS FULL VERSION LICENSE
-
YOU CAN:
-Edit and use the asset in any commercial  or non commercial project
-Use the asset in any commercial  or non commercial project
-
YOU CAN'T:
- Resell or distribute the asset to others
- Edit and resell the asset to others
-
- Credits required (limezu.itch.io)
```

Modern User Interface `LICENSE.txt` (quoted verbatim from the purchased archive):

```text
MODERN USER INTERFACE LICENSE
-
YOU CAN:
-Edit and use the asset in any commercial or non commercial project, expect NFT minting
-Use the asset in any commercial  or non commercial project, except NFT minting
-
YOU CAN'T:
- Resell or distribute the asset to others
- Edit and resell the asset to others
-
- Credits required
```

Modern Interiors Free v2.2 `Modern tiles_Free/LICENSE.txt` (quoted verbatim):

```text
FREE VERSION LICENSE:

CAN:
YOU CAN USE THE ASSET IN NON COMMERCIAL PROJECTS
YOU CAN EDIT THE SPRITES AND USE THEM IN NON COMMERCIAL PROJECTS

CAN'T:
YOU CAN'T USE THE ASSET IN COMMERCIAL PROJECTS
YOU CAN'T EDIT THE SPRITES AND USE THEM IN COMMERCIAL PROJECTS
YOU CAN'T EDIT AND RESELL THE SPRITES
```

Licence clarification recorded from the publisher's page and comment history: the
paid packs (Modern Interiors, Modern User Interface, and the character/portrait
generators) are governed by LimeZu's **own paid-art licence, not a Creative
Commons licence**. That licence permits commercial and non-commercial use and
requires credit to the artist, and it expressly forbids reselling or
redistributing the assets. Credit is required even for the paid version, and the
artist asks for it **somewhere persistent** ("maybe in the Credits menu or at
the end of your game"), not a tooltip. The free pack is non-commercial-only and
is not used. Credit line: `LimeZu — https://limezu.itch.io`.

Serene Village is the only CC-BY pack: it carries **no licence file in the
archive**, and the publisher page states `Asset license: Creative Commons
Attribution v4.0 International` (CC-BY 4.0, not CC-BY-SA). Serene Village is
**not used** by the committed Office v1 theme; the optional extended local pack
(`office_theme_build.py --assets`, category `outside`) may include it, in which
case any surface that ships it must carry the TASL in
`docs/ATTRIBUTION-OFFICE.md`. Any redistributed Serene Village material
requires attribution, a link to the licence, and an indication of changes.

Local divergence: none yet — no pack file has been added to the tree.


### How Qubit uses the LimeZu art (redistribution posture)

Qubit does **not** commit the purchased `.zip` packs, the extracted part sheets, or
the generated portrait/body atlases. The repository ships a **theme recipe**
(`theme.recipe.json`: colour tokens, per-agent part indices, template version,
credit/licence) plus the builder that materialises a local pack from the owner's
purchase. Sharing a theme shares the recipe; each person builds against their own
copy. This follows the upstream generator fork's explicit rule ("Never
redistribute. Every user must buy their own copy") and LimeZu's licence
("you can't resell or distribute the asset to others"). In-game use is allowed.

The two generator applications are **tools only and are not shipped, modified
or redistributed**: Character Generator 2.0 (Gray Matter Studios /
Legendaryswordsman2, GPLv3 upstream; art is LimeZu's official character
generator included with the complete pack) and Portrait Generator 1.5.0 (Gray
Matter Studios; no licence file in the archive; art is LimeZu). They are read
in memory as art sources. The Modern User Interface pack supplies the sampled
palette and the portrait fallback pieces; it is not shipped either. The
Character Generator archive is the body-side build input; the full Modern
Interiors archive is recorded here for provenance but is not read by the v1
build. The build slices, positions and composites pixels; it does not train or
generate art, and no art is minted as an NFT.

## pixelfx — Qubit voice orb (`ghost` theme)

**Upstream:** https://github.com/patch-gg/pixelfx
**Pin:** `044e12a45dc9cc312cec50ee606dfc98afe5adc2`
**Licence:** MIT — Copyright (c) 2026 Patch; Copyright (c) 2026 Hugo Duprez

The Qubit voice orb's `ghost` theme (`QUBIT_ORB_STYLE=ghost`) renders the upstream
sheet-ghost effect. The vendored source lives at `qubit_runtime/vendor/pixelfx/`
(`src/core/`, `src/fx/critters/ghost.js` and the helpers it imports) and is
**unmodified**. Nothing was reimplemented: `qubit_runtime/vendor/pixelfx/export_ghost.mjs`
runs the real effect through the repo's own `Painter`/`composite` pipeline and
serialises every frame of its loop to `ghost_atlas.bin`, which
`voicebridge/orb/ghost_atlas.py` loads and blits.

Upstream notices carried forward unchanged:

- `src/core/sim.js` and the effects that say so at the top of their file adapt
  Sprite Fusion's open-source pixel art VFX
  (https://www.spritefusion.com/pixel-art-vfx), Copyright (c) 2026 Hugo Duprez,
  MIT License.
- `src/core/act.js` adapts how Hollow Crown plays its skills, from
  https://github.com/rehan-remade/hollow-crown, Copyright (c) 2026 rehan-remade,
  MIT License.
- The Patch Pixel font in upstream `gallery/fonts` is NOT covered by the MIT
  licence and is **not vendored** into Qubit.

## Sakuga VFX — UI effect engine and controls (MIT)

**Upstream:** https://github.com/finktheartist/sakuga-vfx
**Pin:** `c3dabb173928a3ad2372183103caf2e6f50953d0` (2026-11-15)
**Licence:** MIT — Copyright (c) 2026 Justin Finkelman
**Live gallery:** https://sakuga-vfx.vercel.app/gallery/

Qubit vendors the shared engine `core.js` and every component script
(`button`, `toggle`, `slider`, `checkbox`, `radio`, `input`, `tabs`, `progress`,
`rating`, `toast`, `tooltip`) **byte-identical**. Copies ship at
`frontend/qubit-web/public/sakuga-vfx/`, `qubit_runtime/apps/desktop/public/sakuga-vfx/`
and, for the in-canvas office overlay, inside the vendored Habblaud client.
`VENDOR.json` records every file hash; `scripts/check_sakuga_vendor.py` is the
drift gate. Do not edit a vendored file: change the upstream checkout and
re-vendor, recording the local change.

What Qubit added (not upstream):

- `frontend/qubit-shared/src/sakuga/` (mirrored to
  `qubit_runtime/apps/shared/src/sakuga/` by `scripts/sync_sakuga_shared.py`):
  a typed loader, React wrappers that preserve the upstream look/motion and the
  original `--sk-*` palette, the `emitFx`/`qubit:fx` effect bus, shadow-DOM test
  helpers, and `SakugaSelect` — Qubit-owned UI composed from the upstream input
  and radio because Sakuga ships no select.
- Product event mappings, the office in-canvas overlay, and the Electron
  integration are Qubit code, not upstream drawing changes.

Upstream states that the manga sound-effect lettering and the toggle's 43
frames were generated with GPT Image (through Higgsfield) for this project;
that statement is carried forward here. The palette is deliberately the
upstream one (white, lavender `#b8b3ff`, violet `#5a4fd8`, pink `#ff5fa8`, ink
`#1d1a4a`); Qubit does not recolor it.

Local divergence: the loader serves the files as plain scripts and lazy-loads
each component; the wrappers set no drawing code. Upstream ships eleven control
files although its README calls them twelve.

The upstream workflow skill (`skills/sakuga-vfx/`: `SKILL.md`, `core.js`,
`starter.html`, `look.mjs`) is installed at `.opencode/skills/sakuga-vfx/`
(MIT, same pin). It is the authoring guide for new Sakuga controls; the
runtime copies remain the ones gated by `check_sakuga_vendor.py`.


## pyjson5 — OpenClaw configuration reader

Qubit embeds the pure-Python JSON5 reader from
[Dirk Pranke's pyjson5 v0.14.0](https://github.com/dpranke/pyjson5/tree/66429118dcebb1dda7a2ddb3e87f661b904c7f96)
at commit `66429118dcebb1dda7a2ddb3e87f661b904c7f96`. The upstream files are
`json5/__init__.py`, `json5/lib.py`, `json5/parser.py`, and `json5/version.py`.
Qubit copies those files under `qubit_runtime/qubit_cli/_vendor/json5/` and
changes the package imports to relative imports. Original notices and the
Apache License 2.0 are included in that directory. No upstream CLI,
benchmarks, build dependencies, or tests ship with this reader.

## JetBrains Mono Medium for the dashboard

Qubit includes the unchanged JetBrains Mono Medium WOFF2 from the
[JetBrains Mono v2.304 tag](https://github.com/JetBrains/JetBrainsMono/tree/cd5227bd1f61dff3bbd6c814ceaf7ffd95e947d9)
at commit `cd5227bd1f61dff3bbd6c814ceaf7ffd95e947d9`. The upstream binary
`fonts/webfonts/JetBrainsMono-Medium.woff2` is included under
`frontend/qubit-web/public/fonts-terminal/` with the upstream SIL Open Font
License 1.1 and copyright notice in `OFL-JetBrainsMono.txt`. The 500 weight
lets the default dashboard theme retain its fonts with local assets.

## Dashboard arcade controls

The dashboard ships these MIT scripts by Justin Finkelman (2026) in
`frontend/qubit-web/public/manga-ui/arcade/`. The full license ships alongside them in
`NOTICE.txt`. The scripts are unmodified. Local `controls.js` handles layout,
motion preferences and events while the application owns native input.

- https://github.com/finktheartist/aura-clash-ui at `5097316240b75a64fe9958ef4700c2f141d59bc3`, `aura-clash.js` renamed to `aura.js`.
- https://github.com/finktheartist/sakuga-vfx at `7528b254aad27dbb60273ad37961457139da6680`, `button/button.js` and `select/select.js`.

## Desktop integration and upstream CI

- https://github.com/lymvista/DeskDive at 34faa2074a81c32d6c8fcd74bb1b57bcab453415, MIT option. See vendor/desktop/DeskDive-MIT and DeskDive-NOTICE. Port the inclusive pixel mapping in src/desktop/geometry.rs to Python for local capture regions.
- https://github.com/saadkamal/opensky at 8ffbe2c883efc585fba64ecfbaec617b4bfb1991, MIT. See vendor/desktop/Opensky-MIT. Adapt app/linux.js single-output Hyprland capture and app/commands.js browser launch mapping to Python using fixed local Qubit destinations.
  Linux setup overlay uses app/main.js, app/setup.js, app/setup.html and app/setup.css at that revision. Qubit adds local service checks and setup styling in a separate runtime copy with upstream LICENSE retained.
- Both .github/workflows/ci.yml files supply the jobs in desktop-upstreams.yml. Use pinned source checkouts and Qubit triggers, with no release or deployment credentials. The upstream test trees execute in CI and are not distributed in the runtime.
