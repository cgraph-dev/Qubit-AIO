"""The dispatcher: hands out work, runs the turns, and routes it for review.

This is the loop that makes nine seats worth more than one. It does four things
per task, in this order, and stops at the first refusal:

```
pick an open task  →  claim it for a seat  →  spend one turn of the budget
                   →  run the turn  →  check the exit condition  →  review
```

Three properties that matter more than throughput:

* **A task is only `done` if its `exit_check` passes.** The check is a shell
  command supplied by whoever created the task, run against real state; the
  model's own reply is never the verdict (C17). If the check fails, the task
  stays open and the trail records it — no silent success.
* **Every turn is bounded twice.** By the seat's daily turn budget (the honest
  bound on a flat-rate provider, M5) and by the ledger's admission path. A seat
  that has spent its turns stops, and the dispatcher moves on rather than
  spinning.
* **A reviewer is a real turn with a machine-readable verdict.** The reply must
  carry `VERDICT: accept|reject` and, on reject, `NOTE: <what to change>`.
  A reply without a parseable verdict leaves the task in `review` and records
  that the reviewer did not decide — never an assumed accept.

`executor` is the same seam the runner uses: production passes nothing and the
seat's real turn runs against the provider; a test injects a stub so the whole
loop is provable without spending anything.
"""
from __future__ import annotations

import re
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from filelock import FileLock

from . import store
from . import work as W
from .errors import BAD_INPUT_CODE, BAD_STATE_CODE, NOT_FOUND_CODE, OfficeError
from .exit_check import run_exit_check

EXIT_CHECK_TIMEOUT_S = 120
MESSAGE_SCAN_LIMIT = 200
VERDICT_RE = re.compile(r"^\s*VERDICT:\s*(accept|reject)\s*$", re.I | re.M)
NOTE_RE = re.compile(r"^\s*NOTE:\s*(.+?)\s*$", re.I | re.M)


def shell_checker(command: str, *, cwd: Optional[str] = None,
                  timeout: int = EXIT_CHECK_TIMEOUT_S) -> Callable[[Dict[str, Any]], bool]:
    """Turn a task's `exit_check` into the runner's checker (C17).

    The command is the *creator's* — the owner writes it when opening the task —
    so this runs what the owner asked to be checked, not what the agent claims.
    It never reaches a shell: :mod:`voicebridge.office.exit_check` validates the
    small allowlisted grammar and runs each argument vector directly, so a
    prompt-injected proposal cannot turn a completion proof into code execution.
    """
    def _check(_result: Dict[str, Any]) -> bool:
        return run_exit_check(command, cwd=cwd, timeout=timeout)
    return _check


def _load(conn) -> Dict[int, int]:
    """How many open tasks each seat is already carrying, so work spreads."""
    rows = conn.execute(
        "SELECT assignee_id, COUNT(*) n FROM office_task"
        " WHERE status IN ('running','fixing','review') AND assignee_id IS NOT NULL"
        " GROUP BY assignee_id")
    return {int(r["assignee_id"]): int(r["n"]) for r in rows}


def pick_worker(cfg: Any, *, task: Dict[str, Any],
                pool: Optional[List[int]] = None,
                extra_load: Optional[Dict[int, int]] = None) -> Optional[int]:
    """The least-loaded seat that may take this task.

    A `fixing` task goes back to the seat that has it: the fix instruction is
    addressed to whoever wrote the thing, and handing it to a fresh seat throws
    away the context that made the instruction meaningful.
    """
    conn = store.connect(cfg)
    try:
        store.migrate(conn)
        # Continuity: a task already owned by a seat goes back to that seat. A
        # fix instruction is addressed to whoever wrote the thing, and handing
        # in-progress work to a fresh seat throws away the context that made the
        # instruction meaningful.
        if task["status"] in ("fixing", "running") and \
                task["assignee_id"] is not None:
            return int(task["assignee_id"])
        load = _load(conn)
        if extra_load:
            # a preview must simulate the same spread a real run produces, or it
            # shows every task landing on the same seat and teaches the wrong
            # thing about the queue
            for key, value in extra_load.items():
                load[int(key)] = load.get(int(key), 0) + int(value)
        if pool:
            candidates = [int(a) for a in pool]
        else:
            # Leaf seats only. A seat that supervises somebody is a reviewer, and
            # a manager that also does the work is a manager reviewing its own
            # work — the one thing separation of duties exists to prevent (C31).
            dept = task["department_id"]
            sql = ("SELECT id FROM office_agent WHERE status='active'"
                   " AND seat_type IN ('worker','analyst','researcher','support',"
                   " 'scraper')"
                   " AND id NOT IN (SELECT supervisor_id FROM office_agent"
                   "                WHERE status='active'"
                   "                  AND supervisor_id IS NOT NULL)")
            args: List[Any] = []
            if dept is not None:
                sql += " AND (department_id=? OR department_id IS NULL)"
                args.append(int(dept))
            candidates = [int(r["id"]) for r in conn.execute(sql + " ORDER BY id",
                                                             args)]
        if not candidates:
            return None
        # stable: lowest load, then lowest id, so a run is reproducible
        candidates.sort(key=lambda a: (load.get(a, 0), a))
        return candidates[0]
    finally:
        conn.close()


def dispatch(cfg: Any, *, rounds: int = 1, pool: Optional[List[int]] = None,
             executor: Optional[Callable] = None,
             cwd: Optional[str] = None, model: Optional[str] = None,
             unmetered: bool = True, dry_run: bool = False,
             confirmed: bool = False,
             requested_by: str = "cli:owner", messages_only: bool = False,
             message_task_id: Optional[int] = None) -> Dict[str, Any]:
    """Run one bounded pass through the Qubit Office task queue."""
    from filelock import Timeout

    options = dict(rounds=rounds, pool=pool, executor=executor, cwd=cwd,
                   model=model, unmetered=unmetered, dry_run=dry_run,
                   confirmed=confirmed, requested_by=requested_by, messages_only=messages_only,
                   message_task_id=message_task_id)
    if dry_run:
        return _dispatch(cfg, **options)
    if not confirmed:
        raise OfficeError(store.CONFIRM_CODE, "office dispatch requires --confirm")
    lock_path = dispatch_lock_path(cfg)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(str(lock_path), timeout=0):
            return _dispatch(cfg, **options)
    except Timeout:
        return {"state": "BUSY", "results": [], "ran": 0}


def dispatch_lock_path(cfg: Any) -> Path:
    return store.db_path(cfg).with_suffix(".dispatch.lock")


def message_lock_path(cfg: Any, task_id: int) -> Path:
    return store.db_path(cfg).with_suffix(f".message-{task_id}.lock")


def _dispatch(cfg: Any, *, rounds: int, pool: Optional[List[int]],
              executor: Optional[Callable], cwd: Optional[str], model: Optional[str],
              unmetered: bool, dry_run: bool, confirmed: bool, requested_by: str,
              messages_only: bool, message_task_id: Optional[int]) -> Dict[str, Any]:
    """Run up to `rounds` worker turns across the open queue.

    `unmetered=True` by default: on a subscription-backed gateway a turn costs no
    marginal dollar, so recording it as one would manufacture phantom spend that
    later denies real work (D16). The dollar caps still apply if it is set false.

    A **preview** (`dry_run=True`) needs no `--confirm`: it reads the queue and
    each candidate's turn budget and writes nothing, so requiring confirmation
    for it would only mean the pass could be inspected by arming it blind — the
    exact opposite of what a preview is for.
    """
    if not confirmed and not dry_run:
        raise OfficeError(store.CONFIRM_CODE, "office dispatch requires --confirm")
    from . import runner as R

    if not dry_run and store.estop_engaged(cfg):
        return {"state": "HALTED", "results": [], "ran": 0}

    rounds = max(1, min(int(rounds), 200))
    results: List[Dict[str, Any]] = []
    after_task_id = 0
    bulk_messages = messages_only and message_task_id is None
    turns = 0
    skipped_seats: set[int] = set()
    sim_load: Dict[int, int] = {}   # dry-run only: who a preview would consume

    # A recurring message pass may inspect more rows than it is allowed to run.
    # The explicit-task and general dispatch modes keep their existing limits.
    for _ in range(MESSAGE_SCAN_LIMIT if bulk_messages else rounds):
        if bulk_messages and turns >= rounds:
            break
        conn = store.connect(cfg)
        try:
            store.migrate(conn)
            # `running` is included on purpose: a task whose turn was refused or
            # whose exit check failed is still in progress, and leaving it out
            # strands it forever — nothing would ever pick it up again.
            sql = ("SELECT office_task.*, (SELECT agent_id FROM office_message"
                   " WHERE task_id=office_task.id AND status='delivered' LIMIT 1) AS message_seat"
                   " FROM office_task WHERE status IN ('open','fixing','running')"
                   " AND NOT EXISTS (SELECT 1 FROM office_message"
                   " WHERE task_id=office_task.id AND (status!='delivered'"
                   " OR (office_task.turns_used=0 AND COALESCE(office_task.run_id,'')!='')))")
            args: list[int] = []
            if messages_only or message_task_id is not None:
                sql += " AND message_seat IS NOT NULL AND turns_used=0"
                if pool:
                    sql += " AND message_seat IN (%s)" % ",".join("?" * len(pool))
                    args.extend(pool)
            if message_task_id is not None:
                sql += " AND id=?"
                args.append(message_task_id)
            if skipped_seats:
                sql += " AND message_seat NOT IN (%s)" % ",".join("?" * len(skipped_seats))
                args.extend(skipped_seats)
            row = conn.execute(sql + " AND id>? ORDER BY id LIMIT 1", (*args, after_task_id)).fetchone()
        finally:
            conn.close()
        if row is None:
            break
        task = dict(row)
        after_task_id = int(task["id"])

        assigned_message = task.get("message_seat") is not None
        worker = task["message_seat"] if assigned_message else pick_worker(
            cfg, task=task, pool=pool, extra_load=sim_load,
        )
        if assigned_message and pool and worker not in pool:
            continue
        if worker is None:
            results.append({"task": task["id"], "state": "NO_SEAT",
                            "detail": "no active seat may take this task"})
            break

        # ---- verify before spending ------------------------------------------
        # Check the exit condition BEFORE the turn budget is touched. If the work
        # is already done — a previous attempt got there, or the owner finished it
        # by hand — then paying a model (or a turn) to rediscover that is the most
        # expensive possible way to read a file. This is the one place a task can
        # complete without spending anything, and it is the honest kind of free:
        # a check that passed, not a charge that was skipped.
        checker = None if assigned_message else shell_checker(task["exit_check"], cwd=cwd)
        if not dry_run and checker is not None and checker({}):
            try:
                W.claim(cfg, task["id"], agent_id=worker, confirmed=True,
                        requested_by=requested_by)
            except OfficeError as err:
                W._trail(cfg, task["id"], actor="office:dispatch",
                         kind="claim_failed",
                         body=f"{err.code}: {err.detail[:200]}")
                results.append({"task": task["id"], "state": "REFUSED",
                                "worker": worker, "code": err.code,
                                "detail": err.detail[:200]})
                continue
            W.record_turn(cfg, task["id"], outcome="satisfied",
                          payload={"prechecked": True, "turns_spent": 0})
            results.append({"task": task["id"], "state": "OK", "worker": worker,
                            "satisfied": True, "cents": 0, "turns_spent": 0,
                            "detail": ("the exit check already passed, so no turn "
                                       "was spent; the task went straight to "
                                       "review")})
            continue

        # The budget is checked *before* the claim, so a seat out of turns never
        # ends up holding work it cannot do — and a dry run only *reads* the
        # budget. A preview that consumed turns would make the preview the most
        # expensive way to find out what a run would do.
        # The budget is READ here and CONSUMED after a successful claim. Consuming
        # it first was a real bug: a claim that failed still cost the seat a turn,
        # so a seat could spend its whole day on tasks it never got.
        peek = W.turn_budget(cfg, agent_id=worker)
        used = int(peek["turns_used"]) + (sim_load.get(worker, 0) if bulk_messages else 0)
        exhausted = peek["turns_cap"] is not None and used >= int(peek["turns_cap"])
        if assigned_message and not exhausted:
            try:
                R.preflight(cfg, worker, audit_denial=not dry_run)
            except OfficeError as err:
                results.append({"task": task["id"], "state": "BLOCKED",
                                "worker": worker, "code": err.code, "detail": err.detail})
                if bulk_messages and not dry_run:
                    skipped_seats.add(worker)
                continue
        if dry_run:
            if exhausted:
                results.append({"task": task["id"], "state": "BUDGET_EXHAUSTED",
                                "code": "OFFICE_TURN_BUDGET_EXHAUSTED",
                                "detail": (f"seat #{worker} would be refused: "
                                           f"{used}/"
                                           f"{peek['turns_cap']} turns used")})
                if bulk_messages:
                    continue
                break
            turns += 1
            sim_load[int(worker)] = sim_load.get(int(worker), 0) + 1
            results.append({"task": task["id"], "state": "preview",
                            "worker": worker, "title": task["title"],
                            "exit_check": task["exit_check"],
                            "turns_used": used,
                            "turns_cap": peek["turns_cap"]})
            continue
        if exhausted:
            results.append({"task": task["id"], "state": "BUDGET_EXHAUSTED",
                            "code": "OFFICE_TURN_BUDGET_EXHAUSTED",
                            "detail": (f"seat #{worker} has used "
                                       f"{used}/{peek['turns_cap']} turns today")})
            if bulk_messages:
                skipped_seats.add(worker)
                continue
            break


        try:
            W.claim(cfg, task["id"], agent_id=worker, confirmed=True,
                    requested_by=requested_by)
        except OfficeError as err:
            # A task that cannot be claimed must not abort the run: the queue
            # behind it still deserves its turn. Record it and move on.
            W._trail(cfg, task["id"], actor="office:dispatch", kind="claim_failed",
                     body=f"{err.code}: {err.detail[:200]}")
            results.append({"task": task["id"], "state": "REFUSED",
                            "worker": worker, "code": err.code,
                            "detail": err.detail[:200]})
            continue

        budget = W.spend_turn(cfg, agent_id=worker)
        if not budget["allowed"]:            # cannot happen after the peek
            results.append({"task": task["id"], "state": "BUDGET_EXHAUSTED",
                            "code": budget["code"], "detail": budget["detail"]})
            if bulk_messages:
                skipped_seats.add(worker)
                continue
            break
        turns += 1

        brief = f"{task['title']}\n\n{task['brief']}"
        if checker is not None:
            brief += (f"\n\nCompletion is checked by running:\n  {task['exit_check']}\n"
                      "The work is not finished until that command succeeds.")
        if task["status"] == "fixing" and task["review_note"]:
            brief += ("\n\nThe reviewer sent this back with:\n"
                      f"  {task['review_note']}\nAddress exactly that.")

        with (FileLock(str(message_lock_path(cfg, task["id"])))
              if assigned_message else nullcontext()):
            try:
                run = R.run_turn(cfg, worker, brief, executor=executor,
                                 checker=checker, model=model,
                                 department_id=task["department_id"],
                                 unmetered=unmetered,
                                 message_task_id=task["id"] if assigned_message and not task["turns_used"] else None)
            except OfficeError as err:
                # The turn did not happen, so the task is not in progress: put it
                # back in the queue rather than leaving it claimed by a seat that
                # never ran it.
                W.record_turn(cfg, task["id"], outcome=f"refused:{err.code}")
                W.requeue(cfg, task["id"], reason=f"{err.code}: {err.detail[:200]}")
                results.append({"task": task["id"], "state": "REFUSED",
                                "worker": worker, "code": err.code,
                                "detail": err.detail[:200]})
                continue

            satisfied = bool(run.get("done"))
            cancelled = run.get("state") in ("CANCELLED", "CANCELLED_UNPRICED")
            needs_review = assigned_message and run.get("state") == "OK"
            outcome = ("cancelled" if cancelled else "review_required" if needs_review
                       else "satisfied" if satisfied else "not_satisfied")
            W.record_turn(cfg, task["id"], run_id=run.get("run_id", ""),
                          outcome=outcome,
                          payload={"cents": run.get("cents"),
                                   "state": run.get("state"),
                                   "turns_in_run": 1})
            results.append({
                "task": task["id"], "state": ("CANCELLED" if cancelled else "REVIEW" if needs_review
                                              else "OK" if satisfied else "INCOMPLETE"),
                "worker": worker, "run_id": run.get("run_id"),
                "run_state": run.get("state"), "satisfied": satisfied,
                "cents": run.get("cents"),
                "detail": ("the agent replied and the task needs human review" if needs_review
                           else "the exit check passed" if satisfied
                           else "completion was not verified"),
            })
    return {"state": "OK", "rounds": rounds, "results": results,
            "ran": len([r for r in results if r.get("state") in ("OK", "REVIEW")]),
            "unmetered": bool(unmetered)}


def adjudicate(cfg: Any, *, rounds: int = 1, executor: Optional[Callable] = None,
               model: Optional[str] = None, unmetered: bool = True,
               dry_run: bool = False, confirmed: bool = False,
               requested_by: str = "cli:owner") -> Dict[str, Any]:
    """Give each task in `review` to its reviewer as one real turn.

    The reviewer must answer with a parseable verdict. An unparseable reply is
    recorded as *no decision* and the task stays in review — the alternative,
    treating silence as acceptance, is how nine agents produce a green board and
    nothing that works.

    A **preview** (`dry_run=True`) needs no `--confirm` and, unlike the work
    pass, it must not consume a turn either: the reviewer's budget is READ, not
    spent. Spending it was a real defect — a preview of the review queue charged
    the reviewer for a review it never performed, and turns are the scarcest
    thing a seat has.
    """
    if not confirmed and not dry_run:
        raise OfficeError(store.CONFIRM_CODE, "office adjudicate requires --confirm")
    from . import runner as R

    rounds = max(1, min(int(rounds), 200))
    results: List[Dict[str, Any]] = []
    # `seen` prevents the bug this loop already had once: the query returns the
    # OLDEST task in `review`, so a task that cannot be judged (its reviewer is
    # unfunded, or gave no verdict) is picked again every round and the run never
    # reaches the tasks behind it. `dispatch` grew this list for the same reason.
    # A task that does not leave `review` this round is not retried in this run.
    seen: List[int] = []
    for _ in range(rounds):
        conn = store.connect(cfg)
        try:
            store.migrate(conn)
            sql = ("SELECT office_task.*, EXISTS (SELECT 1 FROM office_agent"
                   " WHERE id=office_task.assignee_id AND seat_type='ceo'"
                   " AND supervisor_id IS NULL) AS owner_review"
                   " FROM office_task WHERE status='review'")
            if seen:            # `NOT IN (NULL)` is NULL, so it excludes EVERY row
                sql += " AND id NOT IN (%s)" % ",".join("?" * len(seen))
            row = conn.execute(sql + " ORDER BY id LIMIT 1",
                               tuple(seen)).fetchone()
        finally:
            conn.close()
        if row is None:
            break
        task = dict(row)
        seen.append(int(task["id"]))
        reviewer = task["reviewer_id"]
        if reviewer is None:
            results.append({"task": task["id"],
                            "state": "OWNER_REVIEW" if task["owner_review"] else "NO_REVIEWER"})
            continue

        if dry_run:
            # READ the budget, never spend it: a preview must not charge the
            # reviewer for a review that never happened.
            peek = W.turn_budget(cfg, agent_id=int(reviewer))
            if peek["turns_cap"] is not None and \
                    int(peek["turns_used"]) >= int(peek["turns_cap"]):
                results.append({"task": task["id"], "state": "BUDGET_EXHAUSTED",
                                "detail": (f"seat #{reviewer} would be refused: "
                                           f"{peek['turns_used']}/"
                                           f"{peek['turns_cap']} turns used")})
                break
            results.append({"task": task["id"], "state": "preview",
                            "reviewer": reviewer})
            continue

        budget = W.spend_turn(cfg, agent_id=int(reviewer))
        if not budget["allowed"]:
            results.append({"task": task["id"], "state": "BUDGET_EXHAUSTED",
                            "detail": budget["detail"]})
            break

        brief = (
            f"You are reviewing task #{task['id']}: {task['title']}\n\n"
            f"The work claims to satisfy this exit condition:\n"
            f"  {task['exit_check']}\n\n"
            f"Its artifact: {task['artifact'] or '(none recorded)'}\n\n"
            f"Reply with exactly two lines:\n"
            f"  VERDICT: accept    (or)    VERDICT: reject\n"
            f"  NOTE: <if reject, the specific change required; if accept, why it "
            f"meets the condition>")
        # A review turn is a real turn and goes through the SAME admission gate as
        # a work turn, so it can be refused for the same reasons (an unfunded
        # reviewer, D1). Without this catch the refusal escaped `adjudicate` as a
        # raw OfficeError and aborted every remaining round -- the first
        # unfunded reviewer would take the whole adjudication down with it,
        # including tasks whose reviewers were perfectly solvent. `dispatch`
        # already handles this at its own `run_turn` call; this matches it.
        #
        # The task is deliberately LEFT IN `review` (not requeued): a review that
        # could not run has not been rejected, and moving it back to `open` would
        # throw away the work waiting to be judged. It stays until its reviewer
        # can afford to judge it.
        try:
            run = R.run_turn(cfg, int(reviewer), brief, executor=executor,
                             model=model, unmetered=unmetered)
        except OfficeError as err:
            W._trail(cfg, task["id"], actor=f"seat:{reviewer}",
                     kind="review_refused",
                     body=f"{err.code}: {err.detail[:200]}")
            results.append({"task": task["id"], "state": "REFUSED",
                            "reviewer": int(reviewer), "code": err.code,
                            "detail": err.detail[:200]})
            continue
        reply = str(run.get("reply") or "")
        verdict = VERDICT_RE.search(reply)
        note = NOTE_RE.search(reply)
        if verdict is None:
            W._trail(cfg, task["id"], actor=f"seat:{reviewer}",
                     kind="no_verdict",
                     body="the reviewer gave no parseable verdict; the task "
                          "stays in review")
            results.append({"task": task["id"], "state": "NO_VERDICT",
                            "reviewer": int(reviewer),
                            "detail": "the reply carried no `VERDICT:` line, so "
                                      "nothing was accepted"})
            continue
        decision = verdict.group(1).lower()
        W.review(cfg, task["id"],
                 verdict="accept" if decision == "accept" else "reject",
                 note=(note.group(1) if note else ""), by_agent=int(reviewer),
                 confirmed=True, requested_by=requested_by)
        results.append({"task": task["id"], "state": "OK", "verdict": decision,
                        "reviewer": int(reviewer),
                        "note": note.group(1) if note else ""})
    return {"state": "OK", "rounds": rounds, "results": results}
