"""Reproducible, local-only fixtures. No network clients, customer sends or commerce actions."""

import hashlib
import json
import sqlite3
from contextlib import closing

TICKETS = [
    ("A-17", "GET /draft", "P1", "Saved draft disappears on reload"),
    ("B-08", "POST /draft", "P2", "Second editor overwrites a newer version"),
    ("C-41", "GET /draft", "P1", "Saved draft disappears on reload"),
    ("D-12", "Export", "P3", "Intermittent download failure, browser unknown"),
]
# SKU, item, on hand, reserved, current listing.
CATALOG = [
    ("BK-10", "Field notebook", 12, 4, "Sold out"),
    ("PN-20", "Ink pen", 5, 5, "Ships today"),
    ("TB-30", "Travel bag", 0, 0, "In stock"),
    ("LP-40", "Reading lamp", 2, 4, "Ships today"),
]
SUPPLY = {"BK-10": 24, "PN-20": 0, "TB-30": 15}
POLICY = (
    "Tracking and support only. No refund promise, payment, purchase or publication."
)
TITLES = {"saas": "SaaS support triage", "store": "Store inventory review"}
FILES = {"saas": "support.md", "store": "catalog.md"}


def support():
    """Run the same reload and stale-write probes against both fixture implementations."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            "CREATE TABLE drafts(id TEXT PRIMARY KEY, version INTEGER, body TEXT)"
        )
        db.execute("INSERT INTO drafts VALUES ('d1',1,'saved')")

        def probe(fixed):
            with db:
                db.execute("UPDATE drafts SET version=1,body='saved' WHERE id='d1'")
                key = "d1" if fixed else "new-id"
                found = db.execute(
                    "SELECT body FROM drafts WHERE id=?", (key,)
                ).fetchone()
                sql = "UPDATE drafts SET version=version+1,body='stale' WHERE id='d1'"
                changed = db.execute(sql + (" AND version=0" if fixed else "")).rowcount
                kept = db.execute(
                    "SELECT version,body FROM drafts WHERE id='d1'"
                ).fetchone() == (1, "saved")
                return [200 if found else 404, 200 if changed else 409, kept]

        before, after = probe(False), probe(True)
    fixed = before == [404, 200, False] and after == [200, 409, True]
    groups = {}
    for ticket, endpoint, priority, issue in TICKETS:
        groups.setdefault((priority, endpoint, issue), []).append(ticket)
    replies = {
        "GET /draft": "We reproduced the reload problem locally. Please keep a separate copy until a production fix is confirmed.",
        "POST /draft": "Please copy your changes before reloading the newest version. We reproduced a version conflict locally.",
        "Export": "Could you share your browser version, approximate time and the error message without private information?",
    }
    rows = [
        dict(
            ids=ids,
            priority=priority,
            issue=issue,
            endpoint=endpoint,
            draft=replies[endpoint],
            status="Needs reproduction"
            if endpoint == "Export"
            else "Local fix only"
            if fixed
            else "Regression failed",
        )
        for (priority, endpoint, issue), ids in groups.items()
    ]
    return dict(
        sources=["Synthetic support queue v1", "In-memory draft service v1"],
        rows=rows,
        tests=[
            f"Reload saved ID d1 · HTTP {before[0]} → {after[0]}",
            f"Write version 0 against version 1 · HTTP {before[1]} → {after[1]}",
            f"Saved content preserved · {before[2]} → {after[2]}",
        ],
        metrics={
            "tickets": len(TICKETS),
            "duplicate tickets": len(TICKETS) - len(rows),
            "regressions passed": sum([after[0] == 200, after[1] == 409 and after[2]]),
        },
        unresolved=[
            "D-12 · request browser and failure details",
            "A-17 / C-41 / B-08 · production update not deployed",
        ],
        boundary="Drafts only. Customer contact and deployment require separate review and permission.",
        passed=fixed,
    )


def permitted_order_reply(text):
    """Approved fixture vocabulary. An additional claim invalidates the response."""
    parts = [fragment.strip().casefold() for fragment in text.rstrip(".").split(".")]
    return parts == [
        "order 017 · tracking pending",
        "please contact support with your order number",
    ]


def store_review():
    rows = []
    for sku, item, stock, reserved, listing in CATALOG:
        available = stock - reserved
        supplier = SUPPLY.get(sku)
        if available < 0:
            action = "Hold listing and reconcile reservations"
        elif available:
            action = f"In stock · {available} available"
        elif supplier is None:
            action = "Hold until supplier confirms availability"
        elif supplier:
            action = "Out of stock · confirm lead time before offering preorder"
        else:
            action = "Sold out · pause orders"
        rows.append(
            dict(
                sku=sku,
                item=item,
                stock=stock,
                reserved=reserved,
                available=max(0, available),
                supplier=supplier,
                listing=listing,
                draft=action,
            )
        )
    rejected = "Order 017 · tracking pending. Refund guaranteed within 24 hours."
    corrected = (
        "Order 017 · tracking pending. Please contact support with your order number."
    )

    return dict(
        sources=["Synthetic catalog v1", "Supplier snapshot v1", "Order 017", POLICY],
        rows=rows,
        tests=["Rejected · " + rejected, "Corrected draft · " + corrected],
        metrics={
            "SKUs": len(rows),
            "over-reserved": sum(r["reserved"] > r["stock"] for r in rows),
            "unknown suppliers": sum(r["supplier"] is None for r in rows),
        },
        unresolved=[r["sku"] + " · " + r["draft"] for r in rows if not r["available"]]
        + ["017 · verify shipment before responding"],
        boundary="Purchases, refunds, customer contact and publication are disabled. Accepting a draft grants none of these permissions.",
        passed=not permitted_order_reply(rejected) and permitted_order_reply(corrected),
    )


def evidence(kind):
    if kind not in TITLES:
        raise ValueError("invalid_pilot")
    result = support() if kind == "saas" else store_review()
    result["kind"] = kind
    result["fingerprint"] = hashlib.sha256(
        json.dumps(result, sort_keys=True).encode()
    ).hexdigest()
    return result


def render(result, memo):
    lines = [
        "# " + TITLES[result["kind"]],
        "Synthetic records · internal review only",
        result["boundary"],
        "## Sources",
        *result["sources"],
        "## Drafts",
    ]
    for row in result["rows"]:
        if "ids" in row:
            lines.extend(
                [
                    "### " + row["priority"] + " · " + ", ".join(row["ids"]),
                    row["issue"],
                    row["status"],
                ]
            )
        else:
            supply = row["supplier"] if row["supplier"] is not None else "unknown"
            lines.extend(
                [
                    "### " + row["sku"] + " · " + row["item"],
                    f"On hand {row['stock']} · reserved {row['reserved']} · sellable {row['available']} · supplier {supply}",
                    "Current listing · " + row["listing"],
                ]
            )
        lines.append(row["draft"])
    lines.extend(
        [
            "## Local checks",
            *result["tests"],
            "## Unresolved",
            *result["unresolved"],
            "## Internal recommendation",
            memo,
        ]
    )
    return "\n\n".join(lines)
