# Qubit contributor guide

Start with `graft map` and `graft ask "<task>" --source` before opening code.
Read applicable directory rules. If this file is truncated, retrieve its missing
instructions before edits. Keep checks focused until implementation freezes.
Commit your own changes in small units. Update status every session.

## Project rules

Read the living set before Qubit work. Start with `docs/IDENTITY.md` and
`docs/README.md`. Check `docs/STATUS.md`, `docs/DECISIONS.md` and
`docs/ARCHITECTURE.md` for current evidence, owner rulings and code boundaries.
Use `docs/PARITY.md`, `docs/MIGRATION.md`, `docs/BRAND.md`, `docs/PLAN.md`,
`docs/EXECUTION_PLAN.md` and `docs/CHECKLIST.md` for contracts and sequence.
Update status every session. Verify cited paths with `test -f` and run
`python3 scripts/verify_doc_citations.py`.

Qubit is a personal AI agent. Apply the brand rules across product surfaces.
Everything working at http://127.0.0.1:9119/?profile=default must work in
Qubit and by voice. Typed refusals never satisfy a capability.

## Evidence and boundaries

- Regenerate relevant gap ledgers, manifests and inventories before reporting
  progress. Follow the OPERATOR_ONLY split and ruling 5 in the decisions.
  M1 and M2 are progress markers. Only VERIFIED is a release verdict.
  Never claim a milestone, CODE_READY, completion or parity without gate evidence.
- The purge at `c67424f29` retired the planning and pre-reset contracts.
  Mark missing records. Never recreate them from memory. Keep frozen data
  under `docs/archive/` untouched and outside active tests and generators.
  Recover the missing differential v1 interface read-only with
  `git show c67424f29^:docs/differential/INTERFACE.md`. Schema or frozen
  requirement changes need owner sign-off.
- Before audio changes read `config/voice.example.yaml` and
  `docs/VOICE-BRIDGE-AUDIT.md`. Leave output device fields empty and
  `speak_web_locally: false`. Historical audio and porting notes exist in Git.
- Before upstream reuse read `THIRD_PARTY_NOTICES.md` and the brand exceptions.
  Record repository, commit, path, license and modifications before implementation.
  Keep required notices. LICENSE covers original Qubit work only.
  If provenance or compatibility is unclear, stop with
  `BLOCKED — LICENSE REVIEW REQUIRED`.

## Implementation-first verification cadence

Finish implementation and inventory before expensive checks. Use focused
syntax, type or behavior checks for edited areas. Wait for the integration
lead's IMPLEMENTATION_COMPLETE before broad pytest, Vitest, Playwright,
differential, release, packaging or independent verification. Run the final
matrix once after freeze. Repair failures with focused checks before rerunning.
No release commit or push before independent verification passes.

## COMMIT-AS-YOU-GO (owner rule — every agent, no exceptions)

Commit each coherent unit before moving on. Commit unfinished edits as
`wip:` before ending the turn. This durability rule permits ordinary commits
before release verification. Keep other writers' work separate. If blocked by
a stopped writer, confirm stable hashes over time and commit their work with
attribution first. Never overwrite live edits. Give each parallel agent its own
worktree and require the same commit discipline in its assignment.

<!-- graft:start -->
## Graft — repo context graph

This repo is indexed in `graft/`: small linked markdown nodes that explain each
system and carry exact file:line spans, kept in sync with the code through git.

For ANY task here — understanding how something works, finding where code lives,
or scoping a change — get context from the graph before grepping or opening
source files. Re-ask freely (it's cheap) and reuse literal identifiers you
already have (symbol, error string, file name) as the query. New to this repo?
Run `graft map` first — a token-budgeted orientation (dir clusters, hubs,
hotspots), no LLM, no key.

- Run `graft ask "<your question>" --source` → ranked nodes with the relevant
  code spans inlined (each hit's ≤8-line crux by default; `--full` for whole
  definitions when the crux isn't enough). Match the tool to the task shape:
  for understanding or editing, the top node IS the answer — cite its
  `covers:` file:line spans and edit straight from `--source`. For
  exhaustive tasks ("every occurrence / every caller of this pattern"), ranked
  results are top-N, not complete — run `graft grep --fixed "<literal>"` instead
  (exhaustive over indexed files, grouped by enclosing symbol), falling back
  to raw `grep -rn` only for unindexed files.
- `graft skeleton <file>` → every definition's signature + span, ~10× cheaper
  than reading the file; use it to skim an API surface.
- `graft callers <symbol>` gives precomputed, exact edges — who calls this.
  Add `--direction out` for what it calls, or `--depth N` to walk
  transitively for the full blast radius. For structural questions, skip
  ranking and use this directly.
- Or browse: `graft/INDEX.md` lists every node; follow the links.
- Monorepos and folders of multiple repos rank fairly across sub-projects —
  hits carry `[scope/]` labels naming which one they're from. Narrow with
  `graft ask "<task>" --in <scope>/` once you know where you're working.

If a returned span is truncated ("+N more lines"), open the file at that exact
range before finalizing. Only open source files when a node genuinely lacks a
needed detail, and then at the exact file:line the node points to — never
re-read whole files.

After big code changes, refresh the graph with `graft build` (deterministic,
no API key, $0).
<!-- graft:end -->
