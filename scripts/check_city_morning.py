"""Read-only W12 review. Keep transport checks separate from pilot acceptance."""
import json
import sys
from datetime import datetime
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def review(folder):
    events = [json.loads(row) for row in (folder / "events.jsonl").read_text().splitlines()]
    first = events[0]
    require(first["stage"] == "queued" and first["overnight"], "No overnight admission")
    profiles = first["profiles"]
    require(len(set(profiles)) == len(profiles) == 3, "Expected two pilots and one control")
    audits = [event for event in events if event["stage"] == "audit"]
    require(len({event["control"] for event in audits}) == 1, "Missing or changed control")
    settled = {}
    for audit in audits:
        require(settled.items() <= audit["settled"].items(), "Settled evidence changed")
        settled = audit["settled"]
    reviews = [event for event in events if event["stage"] == "review"]
    runs = set()
    for i, event in enumerate(reviews):
        require(i < 2 and profiles[i] == event["profile"], "Unexpected review")
        ids = set(event["runs"])
        require(len(ids) == len(event["runs"]) == 2 and ids.isdisjoint(runs), "Duplicate or missing run")
        require(event["settledCents"] == 0, "Unexpected charge")
        runs.update(ids)
    last = events[-1]
    result = dict(last=last["at"], audits=len(audits), runs=len(runs),
                  pilotChecks=[r["passed"] for r in reviews], window="pending")
    require(not any(e["stage"] == "failed" for e in events), "Runner reported failure")
    if not (folder / "report.json").exists():
        return result
    require(events == json.loads((folder / "report.json").read_text()), "Report differs from journal")
    require(last["stage"] == "overnight checks passed" and last["ongoing"] is False, "No final stop")
    require([e["profile"] for e in events if e["stage"] == "restart"] == profiles[:2], "Restart mismatch")
    require(set(settled) == {"0", "1"} and len(reviews) == 2, "Incomplete evidence")
    start, end = (datetime.fromisoformat(e["at"]) for e in (first, last))
    require(end >= datetime.fromisoformat(first["end"]) and end.date() > start.date()
            and last["elapsedHours"] >= 8 and (end-start).total_seconds() >= 28800, "Short window")
    return dict(result, window="passed", elapsedHours=last["elapsedHours"])


if __name__ == "__main__":
    try:
        summary = review(Path(sys.argv[1]))
    except (ValueError, KeyError, OSError, IndexError, TypeError) as error:
        print(json.dumps(dict(window="unverified", reason=str(error))))
        sys.exit(1)
    print(json.dumps(summary, indent=2))
    sys.exit(0 if summary["window"] == "passed" and all(summary["pilotChecks"]) else 1)
