# Qubit — one-page status

**Status:** plain-language summary. Not a verdict. Detail lives in
`docs/QUBIT-DIRECTION-AND-GAP-REVIEW.md` and `docs/QUBIT-OFFICE-VS-HABBLAD.md`.

## What works

- [x] The core agent: models, tools, MCP, channels, cron, memory, approvals, e-stop.
- [x] Voice in/out (push-to-talk, wake word, TTS) and the chat/terminal surfaces.
- [x] The office page: Habblaud renderer + the Qubit host shell + its menu buttons.
- [x] The office backend: ledger, envelopes, caps, org/seat records, work loop, tasks,
      artifacts, characters, theme, campus/outside projection.
- [x] Basic panels: Agents, HUD (read-only), Approvals, War Room, Command Center, Timeline,
      Studio, Campus, Character Studio, Seat Model, Etsy connect.
- [x] The live service is loopback-only, and the auth/traversal/SSE checks pass.

## What does not work, or is missing

- [ ] **HUD cannot control.** It watches 19 things; the original does 68, including 31 actions
      (pause a job, cancel a session, install a plugin, restart the gateway, replay).
- [ ] **The business cannot earn.** No customer, order, invoice, checkout or payment. It only
      records money if something outside Qubit sold something.
- [ ] **The org cannot work alone.** M5 ratchet, M7 floorplan editor and M8 intake are unbuilt;
      `autowork` is off, so memory never fills; the budget envelope is not enforced on a live turn.
- [ ] **Safety rules are broken.** A tiny approved budget can be used for unlimited spending; a
      task can be reviewed with no real reviewer; a running task can be re-claimed; reversing an
      unmetered ledger row can create money. Re-run the guards.
- [ ] **Rooms do not grant anything.** Every agent gets every tool; there is no per-room or
      per-seat limit.
- [ ] **Panels are listed but do not open.** CRM, finance, legal, people, marketing, trading and
      deliveries have no screen; 10 `?panel=` links are ignored; 6 catalogued panels have no code.
- [ ] **Missing surfaces:** artifacts/OUTBOX browser, room-builder publish, a link to the real
      chat transcript, in-office dictation, a safe terminal view.
- [ ] **Voice coverage is unknown.** Nobody has counted which capabilities are actually
      voice-commandable.
- [ ] **Security is latent-bad.** The token injector is still unconditional; if you expose the
      dashboard to the network, the token can leak.
- [ ] **Release is not done.** Phase 8 is BLOCKED, there is no `VERIFIED`, and there is no clean
      full-suite pass.
- [ ] **Docs lie in places.** Some counts and “done” claims are stale or contradict the code.

## Fix order

1. [ ] Make the HUD actually do the 31 missing actions.
2. [ ] Make **one real sale** work: one product, one customer, one payment, one receipt.
3. [ ] Add per-room/per-seat permissions, fix the four broken safety rules, and turn `autowork` on.
4. [ ] Open the missing panels and add artifacts/OUTBOX, room-builder publish, transcript link,
       dictation and a safe terminal view.
5. [ ] Close the Workbench and extension parity gaps.
6. [ ] Measure and close voice coverage.
7. [ ] Fix the token leak, repair the docs, and run the full release gates.

## One line

**It looks like an office; it is not yet a company.** Make the control panel real, then make one
real dollar, then fill the rooms.

## Where the detail lives

- `docs/QUBIT-DIRECTION-AND-GAP-REVIEW.md` — intended product, archived contracts, full gap list.
- `docs/QUBIT-OFFICE-VS-HABBLAD.md` — Office vs Habblaud vs StarNet, capability map, gaps.
- `docs/PARITY_LEDGER.json` + `docs/PARITY_STATUS.md` — the measured parity numbers.
- `docs/game-office/43-OPEN-ITEMS.md` — the live Office open register.
