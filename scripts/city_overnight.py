"""One bounded local qualification. Each gateway call starts a fresh worker."""

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
from zoneinfo import ZoneInfo


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def call(home, kind, **fields):
    env = dict(
        HOME=str(home),
        XDG_STATE_HOME=str(home / ".local/state"),
        QUBIT_HOME=str(home / ".qubit"),
        PATH=str(Path(sys.executable).parent) + ":/usr/bin:/bin",
        LANG="C.UTF-8",
    )
    run = subprocess.run(
        [sys.executable, "-I", "-m", "voicebridge.office.city_gateway"],
        env=env,
        cwd=home,
        input=json.dumps(dict(kind=kind, **fields)),
        timeout=1300 if kind == "drain" else 60,
        text=True,
        capture_output=True,
        check=True,
    )
    data = json.loads(run.stdout)
    check("errorCode" not in data, kind + " " + str(data.get("errorCode")))
    return data


def edit(home, state, kind, **fields):
    return call(home, kind, revision=state["revision"], key=str(uuid.uuid4()), **fields)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def run(root, overnight):
    os.umask(0o077)
    root.mkdir(parents=True, exist_ok=False)
    print(root, flush=True)
    zone = ZoneInfo("Europe/Bucharest")
    started = dt.datetime.now(zone)
    morning = dt.datetime.combine(
        started.date() + dt.timedelta(days=1), dt.time(7), zone
    )
    # Late starts must still span eight real hours, including a DST transition.
    minimum = started.timestamp() + 8 * 3600 + 300
    morning = dt.datetime.fromtimestamp(max(minimum, morning.timestamp()), zone)
    start = time.monotonic()

    def event(stage, **fields):
        record = dict(at=dt.datetime.now(zone).isoformat(), stage=stage, **fields)
        with (root / "events.jsonl").open("a") as out:
            print(json.dumps(record), file=out)

    def until(target):
        while time.time() < target:
            time.sleep(min(1800, max(0, target - time.time())))
            audit()

    def audit():
        check(
            control == digest(call(homes[2], "read")["board"]), "control queue changed"
        )
        check(not call(homes[2], "reports")["runs"], "control ran")
        for i, home in enumerate(homes):
            s = call(home, "read")
            report = call(home, "reports")
            check(len(s["tasks"]) == len(report["jobs"]) == 1, "unexpected task count")
            payload = json.dumps([s, report])
            if s.get("path"):
                path = (home / s["path"]).resolve()
                check(path.is_relative_to(home), "artifact outside profile")
                payload += path.read_text()
            check(
                markers[i] in payload
                and not any(m in payload for m in markers if m != markers[i]),
                "isolation",
            )
            if i in settled:
                check(
                    settled[i] == digest([s["board"], report["runs"], s["artifact"]]),
                    "changed after review",
                )
        event("audit", control=control, settled=settled)

    homes = [root / "mansion" / str(uuid.uuid4()) for _ in range(3)]
    markers = [uuid.uuid4().hex for _ in homes]
    settled = {}
    try:
        for i, home in enumerate(homes):
            home.mkdir(parents=True, mode=0o700)
            s = edit(
                home,
                call(home, "read"),
                "plan",
                text="Internal audit " + markers[i],
                pilot=["paper", "store", "saas"][i],
                hours=36,
            )
            approval = dict(
                revision=s["revision"], key=str(uuid.uuid4()), grant=s["grant"]
            )
            s = call(home, "approve", **approval)
            check(
                s["revision"] == call(home, "approve", **approval)["revision"],
                "approval replay",
            )
            if i < 2:
                s = edit(home, s, "pause")
                check(call(home, "drain")["status"] == "paused", "pause")
                s = edit(home, s, "stop")
                check(
                    call(home, "tick")["stopped"] and not call(home, "reports")["runs"],
                    "stop",
                )
                edit(home, s, "reset")
        control = digest(call(homes[2], "read")["board"])
        event(
            "queued",
            profiles=[h.name for h in homes],
            overnight=overnight,
            end=morning.isoformat() if overnight else None,
        )
        audit()
        runs = set()
        for i, home in enumerate(homes[:2]):
            if i and overnight:
                until(morning.timestamp() - 3 * 3600)
            s = edit(home, call(home, "read"), "resume")
            event("restart", profile=home.name, revision=s["revision"])
            for attempt in range(4):
                s = call(home, "drain")
                if not s.get("retryAt") or s["unsettled"]:
                    break
                time.sleep(max(0, min(s["retryAt"] - time.time() + 1, 190)))
            check(
                s["status"] == "review" and not s["unsettled"],
                "review or receipt pending",
            )
            report = call(home, "reports")
            ids = {r["run_id"] for r in report["runs"]}
            check(
                len(ids) == len(report["runs"]) == 2
                and not ids & runs
                and not report["unknown"]
                and not report["settled"],
                "receipts",
            )
            runs.update(ids)
            settled[i] = digest([s["board"], report["runs"], s["artifact"]])
            event(
                "review",
                profile=home.name,
                runs=sorted(ids),
                passed=s["passed"],
                settledCents=report["settled"],
            )
            call(home, "tick")
            call(home, "drain")
            audit()
        if overnight:
            until(morning.timestamp())
        for home in homes[:2]:
            call(home, "tick")
            call(home, "drain")
        audit()
        hours = (time.monotonic() - start) / 3600
        if overnight:
            check(
                hours >= 8 and dt.datetime.now(zone).date() > started.date(),
                "short window",
            )
        event(
            "overnight checks passed" if overnight else "short checks passed",
            elapsedHours=hours,
            ongoing=False,
        )
    except Exception as exc:
        event("failed", reason=str(exc)[:240])
        raise
    finally:
        (root / "report.json").write_text(
            json.dumps(
                [
                    json.loads(line)
                    for line in (root / "events.jsonl").read_text().splitlines()
                ],
                indent=2,
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--overnight", action="store_true")
    args = parser.parse_args()
    run(args.directory.absolute(), args.overnight)
