"""Canonical session ownership for Qubit Office seats."""

import hashlib
from typing import Any

SOURCE = "qubit-office"


def seat_session_id(seat: dict[str, Any]) -> str:
    identity = f"{seat['id']}:{seat['slug']}:{seat['created_at']}"
    return "office-" + hashlib.sha256(identity.encode()).hexdigest()[:32]


def open_for_turn(cfg: Any, seat: dict[str, Any]) -> str:
    from .. import chat_transport
    from .errors import OfficeError

    session_id = seat_session_id(seat)
    chat = chat_transport.store(cfg)
    model = str(seat.get("model") or "").strip()
    provider = str(seat.get("provider") or "").strip()
    pin = f"{provider}/{model}" if provider and model else model
    result = chat.create(
        str(seat.get("name") or seat["slug"]), session_id=session_id,
        source=SOURCE, model=pin or None,
    )
    if result.get("state") == "EXISTS":
        result = chat.meta_get(session_id)
    row = result.get("session") or {}
    if result.get("state") != "OK" or row.get("source") != SOURCE or row.get("archived"):
        raise OfficeError("OFFICE_SESSION_UNAVAILABLE", "The seat's Qubit session is unavailable")
    return session_id


def lookup(cfg: Any, agent_id: int) -> str | None:
    from .. import chat_transport
    from . import runner

    seat = runner._seat(cfg, agent_id)
    if seat["status"] == "terminated":
        return None
    session_id = seat_session_id(seat)
    result = chat_transport.store(cfg).meta_get(session_id)
    row = result.get("session") or {}
    if result.get("state") != "OK" or row.get("source") != SOURCE or row.get("archived"):
        return None
    return session_id
