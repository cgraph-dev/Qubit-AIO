"""The office stream: Qubit's tower payload -> the vendored client's snapshot.

THE GAP THIS CLOSES
-------------------
The vendored office client (`frontend/qubit-app/plugins/qubit-office/habblaud/`)
was written against a server that streams SSE from `/api/stream`, sending
`snapshot` and `feed` events. Qubit serves exactly one office route —
`GET /api/office/tower`, a read-only snapshot of the office store.

So this module is a TRANSLATION, not a new source of truth: it renders the tower
payload into the `OfficeSnapshot` shape the client's store expects, and streams
it. Nothing here invents an agent, a room or an event — every field comes from
the tower report, and a field the tower does not carry is omitted rather than
defaulted (the client has its own unknown-handling and a fabricated `0` would
render as a confident zero).

WHAT THIS MODULE DOES NOT DO
----------------------------
It does not own the write half. The snapshot only advertises the capabilities
the compat layer really binds (`meta.terminal`/`meta.messages`) and marks each
agent `canMessage` because the message route is real. Permission decisions
settle the shared approval journal and messages become real office tasks in
`voicebridge/qubit_compat.py` + `voicebridge/office/messages.py`; raw PTY stays
a typed refusal. Nothing in this translation invents an agent, a room or a
delivery state.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional

#: How long one SSE connection is held open before the client is asked to
#: reconnect. The client already reconnects, so this is a ceiling on a single
#: response, not a poll interval.
STREAM_MAX_SECONDS = 300

#: How often a fresh snapshot is sent. The tower report is a fold over the
#: office store, so this is the resolution of "live" and should stay modest.
SNAPSHOT_INTERVAL_SECONDS = 2.0

#: `office.fx` accepts exactly two states: the overlay on, or off. Default on.
FX_MODES = ("sakuga", "off")
DEFAULT_FX_MODE = "sakuga"

#: The snapshot's FX window. It is a presentation projection of the tower's
#: OWN activity rows; the newest few are enough for the client to play new
#: cues (it de-duplicates by `fx_event_id`). Sending the whole feed would let
#: a 100-event burst animate at once.
FX_SNAPSHOT_LIMIT = 12


def fx_mode_for(cfg: Any) -> str:
    """Resolve ``office.fx`` (env ``QUBIT_OFFICE_FX`` wins) to ``sakuga|off``.

    An absent key is the documented default (``sakuga``), not an error. Any
    unrecognised value also defaults to ``sakuga`` so a typo cannot silently
    disable a presentation layer the owner expects to see.
    """
    env = os.environ.get("QUBIT_OFFICE_FX")
    if env is not None and str(env).strip():
        return "sakuga" if str(env).strip().lower() != "off" else "off"
    raw: Any = None
    if isinstance(cfg, Mapping):
        office = cfg.get("office")
        if isinstance(office, Mapping):
            raw = office.get("fx")
    else:
        getter = getattr(cfg, "get", None)
        if callable(getter):
            try:
                raw = getter("office", "fx", default=DEFAULT_FX_MODE)
            except Exception:  # noqa: BLE001 - a foreign config shape is not fatal
                raw = None
    value = str(raw or DEFAULT_FX_MODE).strip().lower()
    return "sakuga" if value != "off" else "off"


def _epoch(stamp: Any) -> float:
    """Best-effort epoch seconds for a mixed office/BOS timestamp."""
    if isinstance(stamp, (int, float)):
        return float(stamp)
    text = str(stamp or "").strip()
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        pass
    try:
        from datetime import datetime, timezone
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0.0


def business_fx_events(cfg: Any, *, limit: int = FX_SNAPSHOT_LIMIT
                       ) -> List[Dict[str, Any]]:
    """Recent committed Business OS events, shaped for :func:`_fx_events`.

    A READ-ONLY projection of the append-only ``bos_event`` log. It never
    creates a tenant or a database: no store file means no events, more than
    one tenant is ambiguous and is skipped rather than guessed, and any read
    failure degrades to an empty list. Only presentation fields are returned.
    """
    if cfg is None:
        return []
    try:
        from .business.store import BusinessStore
        store = BusinessStore.from_config(cfg)
        if not store.path.is_file():
            return []
        with store.read() as conn:
            tenants = [str(row[0]) for row in conn.execute(
                "SELECT tenant_id FROM bos_tenant LIMIT 2")]
            if len(tenants) != 1:
                return []
            rows = conn.execute(
                "SELECT event_id, type, payload_json, occurred_at"
                " FROM bos_event WHERE tenant_id=?"
                " ORDER BY occurred_at DESC, event_id DESC LIMIT ?",
                (tenants[0], max(1, min(int(limit), FX_SNAPSHOT_LIMIT))),
            ).fetchall()
        out: List[Dict[str, Any]] = []
        for row in rows:
            try:
                payload = json.loads(row["payload_json"] or "{}")
            except (TypeError, ValueError):
                payload = {}
            out.append({
                "event_id": row["event_id"],
                "type": row["type"],
                "payload": payload if isinstance(payload, Mapping) else {},
                "occurred_at": row["occurred_at"],
            })
        return out
    except Exception:  # noqa: BLE001 - a projection read must not break the office
        return []


def _fx_events(tower: Dict[str, Any], fx_mode: str,
               business_events: Optional[Iterable[Any]] = None
               ) -> List[Dict[str, Any]]:
    """The bounded FX projection of the tower's real activity rows.

    The tower feeds ``activity`` newest-first from ``office_event``; the
    optional ``business_events`` are recent committed ``bos_event`` rows from
    :func:`business_fx_events`. FX is a presentation projection of those
    committed rows only: an empty feed is an empty list, and an unknown kind is
    dropped (never invented). Nothing is mutated and the result is
    deterministic for the same rows.
    """
    if fx_mode == "off":
        return []
    from .office import fx as OFX

    activity = [row for row in (tower.get("activity") or [])
                if isinstance(row, Mapping)]
    # Attach the seat's REAL room (from the tower's own characters) so the
    # client can fall back to the room centre when an agent anchor is off
    # screen. A character with no declared room stays room-less; nothing is
    # invented.
    room_by_agent: Dict[str, str] = {}
    for character in tower.get("characters") or []:
        if not isinstance(character, Mapping):
            continue
        pos = character.get("position") or {}
        if not isinstance(pos, Mapping):
            continue
        floor = pos.get("floor")
        room = pos.get("room_id")
        if floor is not None and room is not None:
            room_by_agent[str(character.get("agent_id"))] = f"f{floor}r{room}"
    rows: List[Dict[str, Any]] = []
    for row in activity:
        copy = dict(row)
        if not copy.get("room_id") and copy.get("agent_id") is not None:
            room_id = room_by_agent.get(str(copy["agent_id"]))
            if room_id:
                copy["room_id"] = room_id
        rows.append(copy)

    ordered = list(reversed(rows))  # oldest -> newest for stable chronology
    projected: List[tuple[float, int, Dict[str, Any]]] = []
    for index, event in enumerate(OFX.map_office_events(ordered)):
        projected.append((0.0, index, event.to_dict()))
    # Restore the real office row times (map_office_events drops them).
    timestamps = {str(row.get("id")): _epoch(row.get("ts")) for row in ordered}
    projected = [
        (timestamps.get(str(item[2].get("event_id")), 0.0), item[1], item[2])
        for item in projected
    ]

    bos_rows = [dict(row) for row in (business_events or [])
                if isinstance(row, Mapping)]
    for index, event in enumerate(OFX.map_events(list(reversed(bos_rows)))):
        projected.append((0.0, 1000 + index, event.to_dict()))
    # Restore BOS occurred_at for ordering.
    bos_times = {
        str(row.get("event_id")): _epoch(row.get("occurred_at"))
        for row in bos_rows
    }
    projected = [
        (bos_times.get(str(item[2].get("event_id")), item[0]), item[1], item[2])
        for item in projected
    ]

    projected.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in projected[-FX_SNAPSHOT_LIMIT:]]



def _cents(value: Any) -> Optional[int]:
    """Coerce a money field, PRESERVING null.

    null is not zero: the tower reports an unknown fold as null, and rendering
    that as 0 reads as "spent nothing", which is a different and confident claim.
    """
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _ms(value: Any, now: Any) -> Optional[int]:
    """A seconds-since-event value as epoch MILLISECONDS, PRESERVING null.

    Two different time encodings reach this function and both are handled,
    because getting it wrong silently shifts a timestamp by a factor of 1000:

      * an AGE in seconds (`last_event.age_s`) -> converted through the
        payload's own `now`, so the client's age arithmetic measures against
        the tower's clock rather than whenever the page happened to load.
      * a `now`-relative value that is already an age -> same conversion.

    An ABSOLUTE epoch-seconds stamp (an activity row's `ts`) must NOT come here
    — use `_epoch_ms` for that, since this would subtract `now` from it and
    produce a nonsense negative.

    null in, null out: the tower omits a timestamp when it has no event row,
    and a fabricated `now` would claim "this just happened" for an agent we
    know nothing about.
    """
    if value is None:
        return None
    try:
        base = float(now) if now is not None else time.time()
        return int((base - float(value)) * 1000)
    except (TypeError, ValueError):
        return None


def _epoch_ms(value: Any) -> int:
    """An ABSOLUTE epoch-seconds stamp as epoch milliseconds.

    The tower's activity `ts` is epoch seconds (e.g. 1791861986.937), NOT an
    age — so it must not go through `_ms`, which would subtract `now` from it.

    A row with no timestamp gets 0 rather than null: the client's `Activity.at`
    is a required `number` and it stamps `<time datetime=...>` from it, so null
    throws inside its own render path. 0 is the honest "epoch, i.e. unknown"
    here — unlike money, where 0 is a *different claim* and must stay null.
    """
    if value is None:
        return 0
    try:
        return int(float(value) * 1000)
    except (TypeError, ValueError):
        return 0


def room_id_for(room: Dict[str, Any], floor_number: int) -> str:
    """A stable room id.

    The client keys rooms by STRING id and uses it for the agent->room join, so
    it must be stable across snapshots or every poll looks like the whole office
    moved. The tower's room id is a per-floor integer, so the floor is folded in.
    """
    return f"f{floor_number}r{room.get('id')}"


def scope_tower(tower: Dict[str, Any], scope: str) -> Dict[str, Any]:
    """Narrow the tower report to one live floor, or return it unchanged.

    ``scope`` is ``live:<number>`` from the office document's ``?floor=``. The
    renderer flattens every floor into one building, so without this a floor
    picker could only highlight rooms while all agents stayed on screen. The
    filter keeps only that floor's rooms and the characters whose real position
    names it; an unknown floor leaves the report untouched rather than showing
    an empty building. No room or character is moved: an agent on another floor
    is omitted, never parked somewhere else.
    """
    raw = str(scope or "").strip()
    if not raw.startswith("live:"):
        return tower
    try:
        number = int(raw.split(":", 1)[1])
    except (TypeError, ValueError):
        return tower
    floorplan = tower.get("floorplan") or {}
    floors = [
        floor for floor in (floorplan.get("floors") or [])
        if int(floor.get("number", -1)) == number
    ]
    if not floors:
        return tower
    characters = [
        ch for ch in (tower.get("characters") or [])
        if int(((ch.get("position") or {}).get("floor", -1))) == number
    ]
    scoped = dict(tower)
    scoped["floorplan"] = {**floorplan, "floors": floors}
    scoped["characters"] = characters
    return scoped


def template_tower(floor_id: str,
                   now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Render one shipped template floor as a renderer tower, with no agents.

    The five-floor directory is a plan, not a drawing. This turns one plan floor
    into the same shape the vendored renderer consumes, so an unstaffed floor
    is still a real room scene (rooms and furniture) instead of a text grid.
    It deliberately emits an empty character list: a template has no occupant,
    and inventing one to make the floor look busy would be a lie.
    """
    try:
        from .office.world import tower_plan as TP
        payload = TP.tower_payload(TP.build_tower_plan(), floor=floor_id)
    except Exception:  # noqa: BLE001 - a bad floor is a fallback, not a 500
        return None
    floors = payload.get("floors") or []
    if not floors:
        return None
    floor = floors[0]
    try:
        number = int(floor.get("index", 1))
    except (TypeError, ValueError):
        number = 1
    rooms = []
    for room in floor.get("rooms") or []:
        rid = room.get("room_id")
        if not rid:
            continue
        rooms.append({
            "id": rid,
            "slug": room.get("name") or rid,
            "kind": room.get("kind") or "work",
            "seats": [],
        })
    if not rooms:
        return None
    return {
        "now": now if now is not None else time.time(),
        "floorplan": {"floors": [{"number": number, "rooms": rooms}]},
        "characters": [],
        "hud": {},
    }


def to_snapshot(tower: Dict[str, Any], revision: int,
                start_time: float, *,
                fx_mode: str = DEFAULT_FX_MODE,
                business_events: Optional[Iterable[Any]] = None,
                include_unassigned: bool = False,
                ) -> Dict[str, Any]:
    """Render the tower payload into the client's `OfficeSnapshot`.

    Every field is either taken from the tower or omitted. There is no default
    for a value the tower did not carry.
    """
    floorplan = tower.get("floorplan") or {}
    floors = floorplan.get("floors") or []
    characters = tower.get("characters") or []
    hud = tower.get("hud") or {}
    now = tower.get("now")

    # ---- rooms: one per room the floorplan declares ----------------------
    rooms: List[Dict[str, Any]] = []
    seen_rooms: set[str] = set()
    for floor in floors:
        number = floor.get("number", 0)
        for room in floor.get("rooms") or []:
            rid = room_id_for(room, number)
            if rid in seen_rooms:
                continue
            seen_rooms.add(rid)
            rooms.append({
                "id": rid,
                "name": room.get("slug") or room.get("kind") or rid,
                "path": "",                      # the tower carries no cwd
                "slot": len(rooms),
                # A seed from the room id, so colours and decoration are stable
                # for a given room rather than reshuffling every poll.
                "seed": abs(hash(rid)) % 100000,
                "createdAt": int((now or time.time()) * 1000),
            })

    # ---- agents: one per character, joined to its room -------------------
    agents: List[Dict[str, Any]] = []
    for ch in characters:
        pos = ch.get("position") or {}
        floor_number = pos.get("floor")
        room_id = None
        if floor_number is not None and pos.get("room_id") is not None:
            candidate = f"f{floor_number}r{pos.get('room_id')}"
            if candidate in seen_rooms:
                room_id = candidate
        if room_id is None:
            if not include_unassigned:
                # The embedded office draws only positions declared by the tower.
                continue
            room_id = "unassigned"
            if room_id not in seen_rooms:
                seen_rooms.add(room_id)
                rooms.append({
                    "id": room_id, "name": "Unassigned Qubit agents", "path": "",
                    "slot": len(rooms), "seed": 0,
                    "createdAt": int((now or start_time) * 1000),
                })
        agent_id = str(ch.get("agent_id"))
        # ---- the fields the client's AgentInfo declares as REQUIRED --------
        # The client is not defensive about these: `payTasks` iterates
        # `e.tasks`, and a pane reads `info.status` / `info.at`. Omitting them
        # threw "Cannot read properties of undefined" inside the vendored
        # bundle's own render path, which surfaced as console errors while the
        # frame still said "Connected" — a silent half-failure.
        #
        # Each value is still DERIVED, not invented:
        #   tasks    -- one per open task the tower attributes to this agent;
        #               no task rows means an empty array (honest: "no tasks"),
        #               never a synthesised placeholder task.
        #   status   -- the tower's animation vocabulary, which is what the art
        #               already maps; the client treats an unknown status as
        #               idle, so passing it through is exact rather than lossy.
        #   startedAt / lastEventAt / statusSince -- the tower's own clock, so
        #               the client's age arithmetic measures against the payload
        #               rather than the browser clock.
        #   stats    -- zeroed counters. A counter with no data IS zero (unlike
        #               money, where a missing value must stay null because 0
        #               means something different). `subagents` is the one
        #               honest count available.
        #   seed     -- derived from the agent id so a character's appearance is
        #               stable across polls, exactly as rooms already do.
        # `at` IS A PLACE, NOT A TIME. On a character, `at` is a location name
        # ("desk") and the only real timestamp is `last_event.age_s`. The first
        # version of this passed `ch["at"]` through the seconds->ms converter,
        # where float("desk") threw, the except returned None, and every agent
        # silently got a null clock. Derive from `last_event.age_s` instead.
        last_event = ch.get("last_event") or {}
        at_ms = _ms(last_event.get("age_s"), now)
        open_tasks = [
            t for t in (ch.get("tasks") or [])
            if isinstance(t, dict) and t.get("status") != "completed"
        ]
        tasks = [
            {
                "id": str(t.get("id") or t.get("slug") or f"{agent_id}-{i}"),
                "title": str(t.get("title") or t.get("slug") or t.get("id") or ""),
                "status": str(t.get("status") or "pending"),
                **({"activeForm": t["active_form"]} if t.get("active_form") else {}),
            }
            for i, t in enumerate(open_tasks)
        ]
        subagents = sum(
            1 for other in characters
            if str(other.get("supervisor_id")) == agent_id
            and other.get("supervisor_id") is not None
        )
        agents.append({
            "id": agent_id,
            "kind": "main",
            "roomId": room_id,
            "name": ch.get("display_name") or ch.get("slug") or agent_id,
            "look": "f" if (ch.get("agent_id") or 0) % 2 == 0 else "m",
            "role": ch.get("seat_type") or "agent",
            "sessionId": agent_id,
            "account": "qubit",
            # Habblaud AgentInfo's status is the activity vocabulary; it is
            # distinct from `at` (the physical place string).
            "status": ch.get("animation"),
            # The tower's activity vocabulary, passed through unmodified.
            "activity": ch.get("animation"),
            "state": ch.get("animation"),
            # required by the client's type
            "tasks": tasks,
            "seed": (int(ch["seed"]) if isinstance(ch.get("seed"), int)
                     else abs(hash(agent_id)) % 100000),
            **({"parts": dict(ch["parts"])}
               if isinstance(ch.get("parts"), dict) else {}),
            **({"custom": True} if ch.get("custom") else {}),
            "startedAt": at_ms,
            "lastEventAt": at_ms,
            "statusSince": at_ms,
            # Which body the renderer should use. Absent means Habblaud.
            "bodyStyle": ch.get("body_style") or "habblaud",
            # The raw age, in seconds, of this agent's most recent event, or
            # null when the agent has NEVER produced one. Sent alongside the
            # derived `lastEventAt` because the two disagree in a way that
            # matters to the reader:
            #
            #   * `lastEventAt: null` means "no event row at all" -- an agent
            #     that has never run. The client renders that as an absurd age
            #     because it does `now - undefined`; the flag below lets a
            #     future client render "no activity yet" instead.
            #   * `lastEventAgeS: <seconds>` means "ran, then went quiet", which
            #     after ACTIVE_WINDOW_S is ALSO reported as `idle` by the tower.
            #     Without this the two states are indistinguishable on screen:
            #     an agent that ran ten minutes ago looks exactly like one that
            #     has never run, which reads as "the office is dead".
            "lastEventAgeS": (float(last_event["age_s"])
                              if last_event.get("age_s") is not None else None),
            "hasHistory": last_event.get("age_s") is not None,
            "stats": {
                "toolCalls": 0,
                "tokensIn": 0,
                "tokensOut": 0,
                "subagents": subagents,
            },
            "recent": [],
            "stalled": bool(ch.get("stalled")),
            "walking": bool(ch.get("walking")),
            "facing": ch.get("facing"),
            "at": ch.get("at"),
            "supervisorId": (str(ch.get("supervisor_id"))
                             if ch.get("supervisor_id") is not None else None),
            "departmentId": ch.get("department_id"),
            # The message pane gates on this per-agent flag. It is TRUE because
            # the message route is really bound (`voicebridge.office.messages`):
            # a send becomes a claimed task for this seat. It is not a claim of
            # an upstream Claude session.
            "canMessage": True,
        })

    return {
        "rev": revision,
        # The tower's own clock, so the client's age arithmetic is measured
        # against the payload rather than against the browser's clock.
        "serverTime": int((now or time.time()) * 1000),
        "rooms": rooms,
        "agents": agents,
        "accounts": [],
        # Presentation-only effects projected from the tower's real
        # `office_event` rows. `off` is an empty list; the client keeps its
        # existing rendering either way.
        "fx": _fx_events(tower, fx_mode, business_events),
        "meta": {
            # demo=false is the honest answer: this is a real office store.
            "demo": False,
            "sources": [],
            "startedAt": int(start_time * 1000),
            "version": "qubit-office",
            # `terminal` here is the client's gate for the permission-decision
            # and room-rename controls, NOT a claim that Qubit exposes a raw
            # PTY (the `/api/access` `terminal` flag stays false, and every PTY
            # route is still a typed refusal). Both write controls are really
            # bound: a permission decision settles the shared approval journal
            # and a room rename writes the office store.
            "terminal": True,
            # The message pane is bound to the real owner->seat delivery store
            # (`voicebridge.office.messages`); a send becomes a claimed task.
            "messages": True,
        },
        # NOT part of the client's type, carried because the office's own HUD
        # reads them and a reader should be able to see the fold it is looking
        # at. The client ignores unknown keys.
        "qubit": {
            "hud": {
                "headcount": hud.get("headcount"),
                "revenue_cents": _cents(hud.get("revenue_cents")),
                "cost_cents": _cents(hud.get("cost_cents")),
                "net_cents": _cents(hud.get("net_cents")),
                "runway_days": hud.get("runway_days"),
                "runway_is_derived": hud.get("runway_is_derived"),
            },
            "read_only": tower.get("read_only"),
            "schema": tower.get("schema"),
        },
    }


def to_feed(tower: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The tower's activity rows as the client's `FeedItem`s.

    `activity` IS AN OBJECT, NOT A STRING. The client's feed row reads
    `item.activity.at` to stamp the row's `<time datetime=...>` and
    `item.activity.kind`/`icon` to pick its glyph. Emitting the bare text (the
    first version of this function did) threw "Cannot read properties of
    undefined (reading 'at')" inside the vendored bundle's own `updateRow` and
    aborted every other row on the feed — so an honest-looking string was a
    worse failure than a missing row.

    Fields the tower does not carry are OMITTED rather than defaulted, on the
    same rule the rest of this module follows: `icon` is absent from the tower,
    so the client falls back to its own per-kind glyph instead of being handed
    an invented emoji.
    """
    characters = tower.get("characters") or []
    rooms = {
        room_id_for(room, floor.get("number", 0)): (room.get("slug") or "")
        for floor in ((tower.get("floorplan") or {}).get("floors") or [])
        for room in (floor.get("rooms") or [])
    }
    by_agent = {str(c.get("agent_id")): c for c in characters}

    out: List[Dict[str, Any]] = []
    # The SSE endpoint re-sends the current snapshot on every poll. Habblaud
    # treats a `feed` event as new rows, not as a replacement, so include only
    # a bounded recent window here; the client itself deduplicates by id.
    for row in (tower.get("activity") or [])[:40]:
        agent_id = (str(row.get("agent_id"))
                    if row.get("agent_id") is not None else None)
        character = by_agent.get(agent_id or "") or {}
        pos = character.get("position") or {}
        room_id = None
        if pos.get("floor") is not None and pos.get("room_id") is not None:
            candidate = f"f{pos.get('floor')}r{pos.get('room_id')}"
            if candidate in rooms:
                room_id = candidate
        at_ms = _epoch_ms(row.get("ts"))
        activity = {
            "id": str(row.get("id")),
            # the tower's kind vocabulary is the client's ActivityKind
            "kind": row.get("kind") or "other",
            # `icon` deliberately absent — see the docstring
            # The tower's text is already human-readable; passing it through is
            # more honest than re-deriving a sentence from the kind.
            "text": row.get("text") or "",
            "at": at_ms,
        }
        out.append({
            "id": str(row.get("id")),
            "agentId": agent_id,
            "roomId": room_id,
            "agentName": character.get("slug") or agent_id or "",
            "roomName": rooms.get(room_id or "", ""),
            "activity": activity,
            # kept for the office's own readers; the client ignores unknown keys
            "ts": at_ms,
            "kind": row.get("kind"),
            "text": row.get("text"),
            # D28's visible class, passed through from the tower's activity row
            # (which now reads it off office_event). The client ignores keys it
            # does not know, so this is additive; it is the surface an event was
            # written for, and until now nothing downstream could see it.
            "visible": row.get("visible"),
        })
    return out


def sse(event: str, payload: Any) -> bytes:
    """One SSE frame.

    `json.dumps` never emits a bare newline inside a JSON string, so a single
    `data:` line is safe here and keeps the parser simple.
    """
    return (f"event: {event}\ndata: {json.dumps(payload)}\n\n").encode("utf-8")


#: The toast levels the vendored client's `push()` understands. It looks up an
#: auto-dismiss duration as `$C[e.level]` and arms a timer only when the result
#: is a finite number; a `level` outside this set (or absent) sets NO timer, so
#: the toast never dismisses. This is the client's own vocabulary, taken from
#: its bundle (`$C={info:5e3,success:6e3,warn:9e3,alert:1/0}`), not invented here.
NOTICE_LEVELS = frozenset({"info", "success", "warn", "alert"})


def notice(text: str, *, level: str = "info", kind: str = "",
           at_ms: Optional[int] = None) -> Dict[str, Any]:
    """A `notice` frame in the shape the vendored client actually consumes.

    THE DEFECT THIS CLOSES
    ----------------------
    The only server-side `notice` was `{"kind": "error", "text": ...}`. The
    client's toast handler reads `e.level` (to pick an auto-dismiss lifetime),
    `e.text` (the body) and `e.at` (the dedup clock):

        push(e){ ... key = `${e.level}|${e.agentId ?? ""}|${e.text}`;
        n = this.toasts.find(n => n.key === key && e.at - n.notice.at < QC);
        ... this.arm(r, $C[e.level]) }

    `arm(e, t)` sets a `setTimeout` only when `Number.isFinite(t)`. The emitted
    frame had no `level`, so `$C[undefined]` was `undefined`, no timer was armed,
    and the error toast -- the one that says the office store could not be read
    -- was **immortal**: it never dismissed itself.

    `at` also matters for the dedup window (`e.at - n.notice.at`): absent, that
    subtraction is `NaN`, so the "already showing, bump it" branch never fires
    and identical notices stack instead of collapsing to a repeat counter.

    Both fields are now always present. `level` is coerced into the client's
    vocabulary rather than passed through raw, so an unknown level cannot
    silently produce an immortal toast again. `kind` is kept for Qubit-side
    readers and the client ignores unknown keys.
    """
    lvl = level if level in NOTICE_LEVELS else "info"
    out: Dict[str, Any] = {
        "kind": kind or lvl,
        "level": lvl,
        "text": text,
        "at": int(time.time() * 1000) if at_ms is None else int(at_ms),
    }
    return out


def stream_frames(tower: Dict[str, Any], revision: int, start_time: float,
                  retry_ms: int = 2000, *,
                  fx_mode: str = DEFAULT_FX_MODE,
                  business_events: Optional[Iterable[Any]] = None
                  ) -> Iterable[bytes]:
    """The opening frames of a stream: the retry hint, then a snapshot + feed.

    One snapshot per connection is what the client's `snapshot` handler expects;
    a fresh connection re-reads the tower, so the caller passes the CURRENT
    report each time rather than caching one.
    """
    yield f"retry: {retry_ms}\n\n".encode("utf-8")
    yield sse("snapshot", to_snapshot(tower, revision, start_time,
                                      fx_mode=fx_mode,
                                      business_events=business_events))
    feed = to_feed(tower)
    if feed:
        yield sse("feed", feed)
