"""A proposal is a claim about the world, and the claim must still hold.

The tick raises a proposal standing on a task ("Advance task #N"), and the level
above may only act on it at the next cadence — or, if the queue is busy, hours
later. Nothing used to re-read that premise at approval, so a proposal written
while #2 was in flight became a fresh task after #2 had been accepted: one
finished task collected 982 open rows titled "Advance task #2", every one of
them a turn spent re-reporting a state that no longer existed.

Two rules are pinned here, and they are the two halves of the same defect:

* approval re-reads the premise (``task_proposal.approve``) and refuses when it
  has expired, naming ``OFFICE_PROPOSAL_STALE_TARGET``;
* the tick (a) does not wake a seat to advance a task that is in review — that
  row belongs to the reviewer — and (b) records an expired proposal as rejected
  with its reason instead of re-judging it every cadence forever.

Hermetic: tmp XDG state only, no provider call, no network.
"""
from __future__ import annotations

import pytest


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _org(cfg):
    """A CEO above one manager above one worker — the chain C31 needs."""
    from voicebridge.office import org as O

    ceo = O.hire(cfg, "ceo", seat_type="ceo", confirmed=True)["id"]
    mgr = O.hire(cfg, "mgr", seat_type="manager",
                 supervisor_id=ceo, confirmed=True)["id"]
    wk = O.hire(cfg, "wk", seat_type="worker",
                supervisor_id=mgr, confirmed=True)["id"]
    return {"ceo": ceo, "mgr": mgr, "wk": wk}


def test_approving_a_proposal_that_advances_a_closed_task_is_refused(
        tmp_path, monkeypatch):
    """The exact loop: proposed while #N was live, approved after #N landed."""
    from voicebridge.office import task_proposal as P, work as W
    from voicebridge.office.errors import OfficeError

    cfg = _cfg(tmp_path, monkeypatch)
    ids = _org(cfg)

    tid = W.create(cfg, "the real work", exit_check="true", confirmed=True)["id"]
    pid = P.propose(cfg, ids["wk"], f"Advance task #{tid}: the real work",
                    exit_check="true",
                    rationale=f"continue task #{tid} toward completion")["id"]

    # ... and the target lands before the level above gets to it.
    W.abandon(cfg, tid, reason="the work is done; the row is not needed",
              by_agent=ids["mgr"], confirmed=True)

    with pytest.raises(OfficeError) as exc:
        P.approve(cfg, pid, approver_id=ids["mgr"], confirmed=True)
    assert exc.value.code == "OFFICE_PROPOSAL_STALE_TARGET"
    assert f"already abandoned" in exc.value.detail

    # refused means refused: no task minted, the proposal is still pending so
    # the level above can dispose of it explicitly (the tick does, see below).
    still = P.proposals(cfg)["proposals"][0]
    assert still["status"] == "proposed"
    assert W.tasks(cfg)["count"] == 1, "a phantom task was created"


def test_approving_a_proposal_that_advances_a_live_task_still_works(
        tmp_path, monkeypatch):
    """The guard must not block the case the tick exists for."""
    from voicebridge.office import task_proposal as P, work as W

    cfg = _cfg(tmp_path, monkeypatch)
    ids = _org(cfg)

    tid = W.create(cfg, "work in flight", exit_check="true", confirmed=True)["id"]
    pid = P.propose(cfg, ids["wk"], f"Advance task #{tid}: work in flight",
                    exit_check="true",
                    rationale=f"continue task #{tid} toward completion")["id"]

    out = P.approve(cfg, pid, approver_id=ids["mgr"], confirmed=True)
    assert out["task_id"] and out["task_id"] != tid
    assert W.tasks(cfg)["count"] == 2


def test_a_seat_is_not_woken_to_advance_a_task_in_review(tmp_path, monkeypatch):
    """`review` is the reviewer's row; the assignee's turn is already over."""
    from voicebridge.office import autowork as A, work as W

    cfg = _cfg(tmp_path, monkeypatch)
    ids = _org(cfg)

    tid = W.create(cfg, "handed up", exit_check="true", confirmed=True)["id"]
    W.claim(cfg, tid, agent_id=ids["wk"], confirmed=True)
    W.record_turn(cfg, tid, outcome="satisfied", artifact="a.txt")

    assert W.tasks(cfg, status="review")["count"] == 1, "precondition"
    assert A._assigned_task(cfg, agent_id=ids["wk"]) is None


def test_an_expired_proposal_is_closed_even_when_nobody_can_fund_a_turn(
        tmp_path, monkeypatch):
    """The premise is not a funding question: an unfunded approver must not
    shelter a dead proposal forever, and must not sit on its author's cap."""
    from voicebridge.office import autowork as A, task_proposal as P, work as W

    cfg = _cfg(tmp_path, monkeypatch)
    ids = _org(cfg)                     # deliberately NO capital anywhere

    tid = W.create(cfg, "already done", exit_check="true", confirmed=True)["id"]
    pid = P.propose(cfg, ids["wk"], f"Advance task #{tid}: already done",
                    exit_check="true",
                    rationale=f"continue task #{tid} toward completion")["id"]
    W.abandon(cfg, tid, reason="finished", by_agent=ids["mgr"], confirmed=True)

    out = A._approve_pending(cfg, limit=1)
    assert [x["proposal_id"] for x in out["left"]] == [], (
        "an expired proposal was parked behind the envelope gate")
    entry = [d for d in out["declined"] if d["proposal_id"] == pid][0]
    assert entry["closed"] is True
    assert P.pending(cfg, ids["wk"])["seat_pending"] == 0, (
        "the author is still charged a pending slot for a dead idea")



def test_the_tick_records_an_expired_proposal_instead_of_retrying_it(
        tmp_path, monkeypatch):
    """A decline held only in a return value is a retry loop with extra steps."""
    from voicebridge.office import autowork as A, ledger, task_proposal as P, work as W

    cfg = _cfg(tmp_path, monkeypatch)
    ids = _org(cfg)
    # the approver must be able to afford the turn, or the tick never reaches
    # the approval it is meant to refuse (it would leave the proposal in `left`)
    ledger.record(cfg, "revenue", 10_000, agent_id=ids["mgr"])

    tid = W.create(cfg, "already done", exit_check="true", confirmed=True)["id"]
    pid = P.propose(cfg, ids["wk"], f"Advance task #{tid}: already done",
                    exit_check="true",
                    rationale=f"continue task #{tid} toward completion")["id"]
    W.abandon(cfg, tid, reason="finished", by_agent=ids["mgr"], confirmed=True)

    out = A._approve_pending(cfg, limit=1)
    assert out["approved"] == []
    entry = [d for d in out["declined"] if d["proposal_id"] == pid][0]
    assert entry["code"] == "OFFICE_PROPOSAL_STALE_TARGET"
    assert entry["closed"] is True
    assert P.proposals(cfg)["count"] == 0, "it is no longer pending"
    rejected = P.proposals(cfg, status="rejected")["proposals"][0]
    assert rejected["approver_id"] == ids["mgr"]
    assert "expired" in rejected["reason"]

    # and the next tick has nothing left to re-judge
    again = A._approve_pending(cfg, limit=1)
    assert again["declined"] == [] and again["approved"] == []
