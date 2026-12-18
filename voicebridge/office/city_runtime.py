"""Read-only, profile-scoped City inventory. No prompts, task bodies or connection data."""
from typing import Any


def snapshot(cfg: Any, profile: str) -> dict[str, Any]:
    from .. import mcp_servers, plugin_runtime, skill_catalog
    from . import autowork, org, receipts, store

    staff = org.tree(cfg)["employees"]
    conn = store.connect(cfg)
    try:
        counts = dict(conn.execute(
            "SELECT assignee_id, COUNT(*) FROM office_task "
            "WHERE status='open' GROUP BY assignee_id"))
    finally:
        conn.close()
    driver = autowork.status(cfg)
    plugins = plugin_runtime.status(cfg)
    servers = []
    for row in mcp_servers.list_servers(cfg)["servers"]:
        name = row["name"]
        try:
            available = mcp_servers.invocation_status(cfg, name)["invocable"]
        except mcp_servers.McpServerError:
            available = False
        servers.append({"name": name, "enabled": bool(row.get("enabled")),
                        "invocable": available is True})
    fields = ("id", "slug", "seat_type", "supervisor_id", "status")
    return {
        "schema": "city-runtime/1", "profile": profile,
        "seats": [{**{k: row[k] for k in fields}, "open": counts.get(row["id"], 0)}
                  for row in staff],
        "unassigned": counts.get(None, 0), "unsettled": receipts.unsettled(cfg)["count"],
        "autowork": driver["enabled"], "dispatch": driver["dispatch"],
        "interval": driver["every_seconds"], "mcp": servers,
        "plugins": sorted(k for k, kind in plugins["handler_kinds"].items() if kind == "tool"),
        "external": plugins["external_runtime"], "stopped": plugins["estop"],
        "skills": sorted({r["skill_id"] for r in skill_catalog.merged_store_view(cfg)
                          if r.get("status") == "enabled"}),
    }
