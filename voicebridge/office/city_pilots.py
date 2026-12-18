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
TITLES = {
    "paper": "Paper research",
    "saas": "SaaS support triage",
    "store": "Store inventory review",
}
FILES = {"paper": "paper.md", "saas": "support.md", "store": "catalog.md"}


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


def paper_review():
    # Recorded observations, scaled by 10,000. For EUR 100, a tick is one US cent.
    tape = [
        ("2024-01-02", 10956),
        ("2024-01-03", 10919),
        ("2024-01-04", 10953),
        ("2024-01-05", 10921),
        ("2024-01-08", 10946),
        ("2024-01-09", 10940),
        ("2024-01-10", 10946),
        ("2024-01-11", 10987),
        ("2024-01-12", 10942),
        ("2024-01-15", 10945),
        ("2024-01-16", 10882),
        ("2024-01-17", 10877),
        ("2024-01-18", 10875),
        ("2024-01-19", 10887),
    ]
    source = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?startPeriod=2024-01-02&endPeriod=2024-01-19&format=csvdata"
    cash = peak = 20000
    entry = worst = fills = 0
    halted = False
    rows = []
    for i, (day, price) in enumerate(tape):
        # Decide before seeing today's mark. A signal fills at the next observation.
        prev = tape[i - 1][1] if i else None
        signal = "Observe · need two prior marks"
        if halted:
            signal = "Blocked · stop latched"
        elif entry:
            if prev <= entry - 40 or i == len(tape) - 1:
                halted = prev <= entry - 40
                signal = "Sell · " + (
                    "prior stop filled" if halted else "end of replay"
                )
                cash += price - 2
                entry = 0
                fills += 1
            else:
                signal = (
                    "Stop triggered · exit queued for next mark"
                    if price <= entry - 40
                    else "Hold · above stop"
                )
        elif 2 <= i < len(tape) - 1:
            prior_day, prior_price = tape[i - 2]
            comparison = f"{prior_day} {prior_price / 10000:.4f} to {tape[i - 1][0]} {prev / 10000:.4f}"
            if prev > prior_price:
                signal = "Buy · prior rise " + comparison
                entry = price + 1
                cash -= entry + 1
                fills += 1
            else:
                signal = "Wait · no prior rise " + comparison
        exposure = price if entry else 0
        equity = cash + exposure
        peak = max(peak, equity)
        worst = max(worst, peak - equity)
        fill = (
            price + 1
            if signal.startswith("Buy")
            else price - 1
            if signal.startswith("Sell")
            else 0
        )
        rows.append(
            dict(
                day=day,
                decision=signal,
                mark=f"{price / 10000:.4f}",
                fill=f"{fill / 10000:.4f}" if fill else "—",
                fee=int(bool(fill)),
                exposure=exposure,
                equity=equity,
                drawdown=peak - equity,
                stop=f"{(entry - 40) / 10000:.4f}"
                if entry
                else "latched"
                if halted
                else "flat",
                draft=f"USD cents · cash {cash} · exposure at mark {exposure} · equity {equity} · drawdown {peak - equity}",
            )
        )
    return dict(
        sources=[
            "ECB daily EUR/USD reference rates · recorded marks, not executable quotes",
            source,
            "Replay v3 · start USD 200 · buy EUR 100 after a rise, cap one lot. Exit after a 40-tick drop from fill or at end. Signals execute at next mark with one tick adverse slippage and one US cent fee.",
        ],
        rows=rows,
        metrics={
            "marks": len(rows),
            "fills": fills,
            "fee cents": fills,
            "slippage cents": fills,
            "paper P&L cents": cash - 20000,
            "max drawdown cents": worst,
        },
        tests=[
            "Signal on Jan 16 at 1.0882 (inclusive stop). Execution on Jan 17 at 1.0877 less one tick.",
            "Exposure is marked to market, not cost basis. Equity equals cash plus marked exposure.",
            "Entry debit 10922 + 1 cents. Exit credit 10876 - 1 cents. Net -48 cents. Peak equity 20064 to final 19952 cents.",
            "Prior marks only · next observation fills",
            "One lot maximum · final exposure zero",
            "Stop latches for remaining observations",
        ],
        unresolved=[
            "Review gap risk between the stop signal and the next recorded mark."
        ],
        boundary="Paper research only. No broker connection, live orders or commercial ledger entries. All amounts are simulated.",
        passed=halted
        and not entry
        and fills == 2
        and all(r["exposure"] == 0 for r in rows if r["stop"] == "latched"),
    )


def imported(kind, records):
    if (
        kind not in ("saas", "store")
        or not isinstance(records, list)
        or not 1 <= len(records) <= 10
        or len(json.dumps(records)) > 6000
    ):
        raise ValueError("invalid_records")
    rows = []
    seen = set()
    issues = []
    for r in records:
        if not isinstance(r, dict):
            raise ValueError("invalid_record")

        def field(name):
            value = r.get(name)
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 500:
                raise ValueError("invalid_field")
            return value.strip()

        key = field("id" if kind == "saas" else "sku")
        if key in seen:
            raise ValueError("duplicate_record")
        seen.add(key)
        if kind == "saas":
            priority = field("priority")
            issue = field("issue")
            rows.append(
                dict(
                    ids=[key],
                    priority=priority,
                    endpoint=field("endpoint"),
                    issue=issue,
                    status="Open · reproduction unverified",
                    draft="Thanks for reporting "
                    + key
                    + ". Could you confirm the steps and environment so we can reproduce the issue?",
                )
            )
            issues.append(key + " · verify before replying")
        else:
            stock, reserved, supplier = (
                r.get("stock"),
                r.get("reserved"),
                r.get("supplier"),
            )
            if any(
                type(n) is not int or not 0 <= n <= 100000000
                for n in [stock, reserved] + ([] if supplier is None else [supplier])
            ):
                raise ValueError("invalid_count")
            available = max(0, stock - reserved)
            draft = (
                f"In stock · {available} available"
                if available
                else "Pause orders · no units available"
            )
            if reserved > stock or supplier is None or not available:
                issues.append(key + " · check reservations and supplier availability")
            rows.append(
                dict(
                    sku=key,
                    item=field("item"),
                    listing=field("listing"),
                    stock=stock,
                    reserved=reserved,
                    supplier=supplier,
                    available=available,
                    draft=draft,
                )
            )
    result = dict(
        kind=kind,
        imported=True,
        rows=rows,
        sources=["Owner import · unverified snapshot"],
        metrics={"records": len(rows), "open checks": len(issues)},
        tests=["Validated fields and unique identifiers"],
        unresolved=issues,
        boundary="Workspace data · internal draft only. External actions require separate authorization.",
        passed=True,
    )
    result["fingerprint"] = hashlib.sha256(
        json.dumps(result, sort_keys=True).encode()
    ).hexdigest()
    return result


def evidence(kind):
    if kind not in TITLES:
        raise ValueError("invalid_pilot")
    result = {"saas": support, "store": store_review, "paper": paper_review}[kind]()
    result["kind"] = kind
    result["fingerprint"] = hashlib.sha256(
        json.dumps(result, sort_keys=True).encode()
    ).hexdigest()
    return result


def render(result, memo):
    lines = [
        "# " + TITLES[result["kind"]],
        "Owner import · internal review only"
        if result.get("imported")
        else "Recorded marks · simulated fills"
        if result["kind"] == "paper"
        else "Synthetic records · internal review only",
        result["boundary"],
        "## Sources",
        *result["sources"],
        "## Drafts",
    ]
    for row in result["rows"]:
        if "day" in row:
            lines.extend(
                [
                    f"### {row['day']} · {row['decision']}",
                    f"Mark {row['mark']} · fill {row['fill']} · fee {row['fee']}¢ · stop {row['stop']}",
                ]
            )
        elif "ids" in row:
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
