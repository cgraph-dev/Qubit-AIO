# Qubit PARITY — the target, the instruments, the gaps

**Status:** method + pointer index. **Not a verdict, and not a completion claim.** Nothing here
asserts parity; parity is whatever the instruments below measure on the day you run them.

This file replaces the purged `docs/PARITY.md` (deleted in `c67424f29`). It states no counts of
its own — every number lives in the doc that measured it, next to the command that produced it.

## Two parity axes

| Axis | Target | Measured by |
|---|---|---|
| **Behavioral** — what a user can do | the local reference dashboard at `http://127.0.0.1:9119/?profile=default`, read-only, plus voice-commandability of every capability there | manual/scripted exercise against the live instance; **no single instrument** |
| **Code** — what the tree contains | upstream `088f657ecf77674c7b8e2ededf4e3576d82e042c` (frozen 2026-10-30) | `scripts/audit_sync_completeness.py`, wrapped by `scripts/frozen_target_progress.py` |

The behavioral directive and the code freeze are different questions with different answers. Do
not convert one into the other: a symbol can be present and the capability still unreachable, and
a capability can work with symbols still absent.

## The code axis

The pin has exactly one machine-readable home. If any document disagrees with it, the script wins:

```bash
grep -n 'FROZEN_REV' scripts/frozen_target_progress.py   # line 71
```

The instruments and their arguments:

```bash
python scripts/frozen_target_progress.py                                  # pin + overall progress
python scripts/audit_sync_completeness.py --rev 088f657ecf77674c7b8e2ededf4e3576d82e042c --show-symbols
```

Requirements and exclusions are `docs/FROZEN_TARGET.md` (read it before porting); the last
recorded gap list is `docs/FROZEN_TARGET_WORKLIST.md` — **stale**: it was measured on
2026-10-19 against the previous pin. Re-run the command for the current gap; the
2026-10-30 re-pin measured 1,968 production missing.

### Reading the numbers correctly

`docs/PARITY_VERIFICATION_2026-10-09.md` records the traps, and they still apply: both counting
instruments walk `.py` only (`audit_sync_completeness.py` filters `p.endswith(".py")`), and counts
must exclude `__pycache__`. Counts that ignore either rule are wrong by a large factor.

```bash
grep -n 'endswith(".py")' scripts/audit_sync_completeness.py   # line 545
```

Deliberate omissions are declared in `docs/FROZEN_TARGET.md` §"Declared exclusions" — a symbol
listed there is missing **on purpose** and must not be re-ported.

## Behavioral oracle and voice-coverage instruments

Three bounded, read-only instruments support the behavioral axis above; none
is a release verdict or a full proof of every behavior.

**Reference oracle comparison** (`scripts/parity_oracle_e2e.py`):

```bash
python scripts/parity_oracle_e2e.py --json
python scripts/parity_oracle_e2e.py --inventory /tmp/parity_inventory.json \
  --out /tmp/qubit_oracle_parity.json
```

It compares the live reference dashboard (default
`http://127.0.0.1:9119/?profile=default`, the read-only behavioral oracle under
`DECISIONS.md` ruling 6) with the live Qubit dashboard (default
`http://127.0.0.1:8890`) using loopback GET requests only. API probes map
`/api/...` to Qubit's canonical `/agent/api/...` authority; pages stay on the
same route. Reference GET routes can be added from a generated parity
inventory with `--inventory`. The harness refuses non-loopback targets and
off-loopback redirects, never writes to the reference, never reads or writes
`~/.hermes`, and never records tokens. If the reference is unavailable or
unhealthy it reports `BLOCKED` / `ORACLE_UNAVAILABLE` (exit 3) with the probe
commands to run rather than fabricating parity results. A reachable run
classifies each probe as `PARITY`, `MISSING`, `GATED`, `DIVERGED`,
`REFERENCE_NOT_OK`, or `QUBIT_ONLY`; `MISSING`/`GATED`/`DIVERGED` are open
comparison gaps.

The operator-owned reference install (`~/.hermes` plus its built dashboard) is
the standing oracle. If only an isolated local pinned source snapshot exists
(clean upstream checkout without `web_dist` or `node_modules`), a disposable
read-only probe copy can be run without touching `~/.hermes`, the snapshot, or
the live Qubit service: copy the source and a prebuilt web dist under a temp
directory, run `python -m hermes_cli.main dashboard --no-open --skip-build
--host 127.0.0.1 --port 9119` with `HOME`, `HERMES_HOME`, and `XDG_*` pointed
at temp dirs plus `HERMES_WEB_DIST` and a probe-only
`HERMES_DASHBOARD_SESSION_TOKEN`, pass the same token as
`QUBIT_PARITY_REF_TOKEN` to the harness, then terminate the process and remove
the temp state. It is a measurement probe, not a replacement operator service.
For a durable local probe, the same isolated snapshot can be kept under
`~/.local/share/qubit-reference-oracle/` and supervised by the user unit
`qubit-reference-oracle.service` on loopback `127.0.0.1:9119` (isolated
`HOME`/`HERMES_HOME`/`XDG_*` and a probe-only session token); it still does
not replace the standing `~/.hermes` reference install.

**Per-capability voice coverage** (`scripts/voice_inventory_coverage.py`):

```bash
python scripts/voice_inventory_coverage.py --out /tmp/voice_coverage.json
python scripts/voice_inventory_coverage.py --check
```

It resolves each parity row's canonical production `voice_intent` through
`voicebridge.voice_commands.resolve()` and reports `real` (bound backend),
`guard` (audited refusal/guidance), or `unresolved`, plus registry dead
backends. When the gitignored `docs/generated/parity_inventory.json` is absent
in a fresh worktree, it falls back to the live Qubit control catalog from
`scripts/parity_inventory.build_controls()` and marks `source_present: false`;
`--check` then validates the in-memory render without writing the repository.
The fallback covers Qubit controls only — reference route/CLI/tool rows require
the reference install and a generated inventory. `scripts/parity_inventory.py`
uses each Qubit catalog control's declared production entry example (or
`voice_guard` entry for Tier-2 ops) as its `voice_intent`, so working controls
are not misreported as unresolved. Coverage resolution runs with L1.5
disabled (independent of host config), and guards are classified from declared
refusal/guidance metadata as well as names (covering legacy `*_voice` refusals
and guidance-only entries).

**Live voice-commandability verification** (`scripts/voice_commandability_e2e.py`):

```bash
python scripts/voice_commandability_e2e.py --json
python scripts/voice_commandability_e2e.py --out /tmp/voice_commandability.json
```

Loopback GET-only: scrapes the Qubit `/chat` session token without recording
it, compares the live `/agent/api/ops` catalog with the local
`dashboard_ops.catalog()`, resolves every voice-capable row's canonical
production example through the deterministic voice registry, checks every
non-voice row has a typed `interface_reason` plus resolvable guard, and checks
`/agent/api/voice-edit/commands` advertises no blank or unverified examples.
It never exercises audio hardware, STT/TTS models, config, secrets, or
mutation execution; PASS is bounded catalog/resolution agreement, not a
release verdict.

## What parity does not mean

- Not "matches upstream HEAD" — upstream moves (~66 commits/day, measured at the re-freeze);
  post-freeze commits are out of scope until hermes is retired.
- Not "`VERIFIED`" — that verdict requires behavioral evidence, per `AGENTS.md`.
- Not "every symbol present" — the audit's job is to report the gap, not to be driven to zero by
  weakening it.
