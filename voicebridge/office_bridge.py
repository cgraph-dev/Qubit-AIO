"""Private API for the standalone Qubit Office connection."""

import hashlib
import ipaddress
import os
import re
import secrets
import time
from typing import Any, Callable
from urllib.parse import parse_qs, unquote

PREFIX = "/api/office/v1/"
TOKEN_HEADER = "X-Qubit-Office-Token"
_CHAT_SOURCES = frozenset({"dashboard", "tui", "cli", "gui", "web", "webchat"})
_AGENT_ROUTE = re.compile(r"agents/(?P<id>[0-9]+)(?:/(?P<action>model|message|session|transcript|tasks|preview|hire))?")
_CHAT_ROUTE = re.compile(r"chats/(?P<id>[a-zA-Z0-9._:-]{1,80})/(?P<action>model|transcript)")


def listener_profile(cfg: Any) -> str | None:
    from . import qubit_runtime

    qubit_runtime.ensure_path()
    from qubit_constants import profile_name_for_home

    return profile_name_for_home(qubit_runtime.runtime_home_for_cfg(cfg))


def failure(status: int, code: str) -> tuple[int, dict[str, Any]]:
    return status, {"ok": False, "code": code}


def dispatch(cfg: Any, *, peer: str, origin: str, token: str,
         path: str, query: str, method: str = "GET",
         body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    try:
        local = ipaddress.ip_address(peer).is_loopback
    except ValueError:
        local = False
    if not local or origin:
        return failure(403, "OFFICE_BRIDGE_LOCAL_ONLY")
    secret = os.environ.get("QUBIT_OFFICE_BRIDGE_TOKEN", "")
    if len(secret) < 32:
        return failure(503, "OFFICE_BRIDGE_UNCONFIGURED")
    if not secrets.compare_digest(secret.encode(), token.encode()):
        return failure(401, "OFFICE_BRIDGE_UNAUTHORIZED")

    profile = listener_profile(cfg)
    if profile is None:
        return failure(503, "OFFICE_BRIDGE_PROFILE_UNAVAILABLE")
    return dispatch_profile(cfg, profile, path=path, query=query, method=method, body=body)


# Stable across reconnects. A resident becomes a worker only through org.hire.
_RESIDENTS = (
    "Mika", "Theo", "Nadia", "Ravi", "Iris", "Mateo", "Yuna", "Felix",
    "Amara", "Luca", "Noor", "Emil", "Ada", "Ken", "Ruby", "Omar",
    "Nina", "Uma", "Jade", "Otis", "Sana", "Remy", "Cleo", "Ida",
    "Ben", "Maya", "Hugo", "Lina", "Ivan", "Eden", "Zane", "Aya",
    "June", "Nico", "Lea", "Ren", "Ola", "Milo", "Esme", "Arlo",
    "Dara", "Kira", "Rosa", "Finn", "Mina", "Elio", "Alma", "Gus",
    "Vera",
    "Pia", "Kai", "Jo", "Luis", "Bea", "Sam", "Nia", "Tara", "Marc", "Owen",
    "Zoe", "Andrei", "Liv", "Gabi", "Anya", "Drew", "Lily", "Dina", "Ari", "Eva", "Ezra",
    "Levi", "Mai", "Jules", "Eli",
    "Rhea", "Alba", "Max", "Luna", "Nova", "Rio", "Leo", "Skye",
    "Belle", "Alexis",
)


def _hire_resident(cfg: Any, supervisor: int, body: Any) -> tuple[int, dict[str, Any]]:
    from .office import org, runner
    from .office.errors import OfficeError
    from .redaction import redact_text

    if (not isinstance(body, dict) or set(body) != {"resident", "confirmed"}
            or body["confirmed"] is not True or body["resident"] not in _RESIDENTS):
        return failure(400, "OFFICE_INVALID_HIRE")
    name = body["resident"]
    try:
        manager = runner._seat(cfg, supervisor)
        if manager["status"] != "active":
            return failure(409, "OFFICE_SUPERVISOR_INACTIVE")
        worker = org.hire(cfg, "city-" + name.lower(), name=name,
                          supervisor_id=supervisor, confirmed=True,
                          requested_by="office:city")
    except OfficeError as error:
        return (404 if error.code == "OFFICE_NOT_FOUND" else 409), {
            "ok": False, "code": error.code, "detail": redact_text(error.detail)[:300],
        }
    return 201, {"ok": True, "id": worker["id"]}


def dispatch_profile(cfg: Any, profile: str, *, path: str, query: str, method: str,
                     body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    """Handle a request after the loopback token or private socket verifies it."""
    requested = parse_qs(query, keep_blank_values=True)
    if requested.get("profile", [profile]) != [profile]:
        return failure(403, "OFFICE_BRIDGE_WRONG_PROFILE")

    route = path.removeprefix(PREFIX).rstrip("/")
    if route == "city-project":
        # Only the dedicated, owner-authenticated local transport can bind a
        # City profile. A workspace in a request can never select a database.
        from .office.city_project import Profile, dispatch as city_command
        if not isinstance(cfg, Profile) or profile != cfg.key:
            return failure(403, "OFFICE_BRIDGE_WRONG_PROFILE")
        if method != "POST" or not isinstance(body, dict) or body.get("version") != 1:
            return failure(400, "OFFICE_BRIDGE_INVALID_COMMAND")
        return 200, city_command(cfg, body)
    agent = _AGENT_ROUTE.fullmatch(route)
    chat = _CHAT_ROUTE.fullmatch(unquote(route))
    if agent and agent["action"] == "hire":
        if method != "POST":
            return failure(405, "OFFICE_BRIDGE_METHOD_NOT_ALLOWED")
        return _hire_resident(cfg, int(agent["id"]), body)
    if agent and agent["action"] == "tasks" and method in ("GET", "POST"):
        change = (body or {}) if method == "POST" else None
        return _seat_tasks(cfg, profile, int(agent["id"]), change)
    if chat and chat["action"] == "model" and method in ("GET", "POST"):
        change = (body or {}) if method == "POST" else None
        return _chat_model(cfg, profile, chat["id"], change)
    if method == "POST":
        if agent and agent["action"] == "model":
            return _set_model(cfg, profile, agent["id"], body or {})
        if agent and agent["action"] == "message":
            return _send_message(cfg, profile, agent["id"], body or {})
        return failure(405, "OFFICE_BRIDGE_METHOD_NOT_ALLOWED")
    if method != "GET":
        return failure(405, "OFFICE_BRIDGE_METHOD_NOT_ALLOWED")
    if route == "city-runtime":
        from .office.city_runtime import snapshot
        return 200, snapshot(cfg, profile)
    if route in ("health", "status"):
        return 200, {"ok": True, "schema": "qubit-office/1", "profile": profile}

    from . import office_stream, qubit_compat

    if route == "tower":
        return qubit_compat.h_office_tower(cfg, {}, {}, {})
    if route == "snapshot":
        status, tower = qubit_compat.h_office_tower(cfg, {}, {}, {})
        if status != 200:
            return failure(status, "OFFICE_BRIDGE_TOWER_UNAVAILABLE")
        snap = office_stream.to_snapshot(tower, 0, time.time(), include_unassigned=True)
        residents = {"city-" + name.lower(): name for name in _RESIDENTS}
        by_id = {str(ch.get("agent_id")): residents.get(ch.get("slug"))
                 for ch in tower.get("characters") or []}
        for agent_row in snap["agents"]:
            resident = by_id.get(agent_row["id"])
            if resident:
                agent_row["cityResident"] = resident
        return 200, {
            "ok": True, "profile": profile, "rooms": snap["rooms"], "agents": snap["agents"],
            "sessions": _chat_sessions(cfg),
        }
    if chat and chat["action"] == "transcript":
        if not any(row["id"] == chat["id"] for row in _chat_sessions(cfg)):
            return failure(404, "OFFICE_BRIDGE_CHAT_NOT_FOUND")
        return _transcript(cfg, chat["id"])
    if agent and agent["action"] == "preview":
        from .office import desk

        return 200, {"ok": True, "text": desk.preview(cfg, int(agent["id"]))}
    if agent and agent["action"] in ("session", "transcript"):
        from .office import sessions
        from .office.errors import OfficeError

        try:
            session_id = sessions.lookup(cfg, int(agent["id"]))
        except OfficeError as error:
            if error.code == "OFFICE_NOT_FOUND":
                return failure(404, "OFFICE_BRIDGE_AGENT_NOT_FOUND")
            raise
        if agent["action"] == "transcript":
            return _transcript(cfg, session_id)
        return 200, {"ok": True, "profile": profile, "session_id": session_id}
    if agent and agent["action"] != "message":
        handler = (qubit_compat.h_office_habblaud_agent_model if agent["action"] == "model"
                   else qubit_compat.h_office_habblaud_agent)
        return handler(cfg, {}, {}, {"id": agent["id"]})
    return failure(404, "OFFICE_BRIDGE_NOT_FOUND")


def _chat_sessions(cfg: Any) -> list[dict[str, Any]]:
    """Project recent interactive sessions without including transcript text."""
    from . import chat_transport

    listing = chat_transport.store(cfg).list(limit=100)
    cutoff = time.time() - 24 * 60 * 60
    return [
        {
            "id": row["id"], "source": row["source"], "model": row["model"],
            "started_at": row["started_at"], "last_active": row["last_active"],
            "tool_call_count": row["tool_call_count"],
            "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
        }
        for row in listing["sessions"]
        if row.get("last_active", 0) >= cutoff and row.get("source") in _CHAT_SOURCES
        and row.get("message_count", 0) > 0 and not str(row.get("id", "")).startswith("office-")
    ][:24]


def _transcript(cfg: Any, session_id: str | None) -> tuple[int, dict[str, Any]]:
    from . import chat_transport, qubit_compat

    if session_id is None:
        return 200, {"ok": True, "messages": [], "truncated": False}
    store = chat_transport.store(cfg)
    metadata = store.meta_get(session_id)
    session = metadata.get("session") or {}
    if metadata.get("state") != "OK" or session.get("archived"):
        return failure(404, "OFFICE_BRIDGE_CHAT_NOT_FOUND")
    limit = 100
    page = store.messages(session_id, limit=limit + 1, latest=True)
    if page.get("state") != "OK":
        return failure(404, "OFFICE_BRIDGE_CHAT_NOT_FOUND")
    messages = [
        {"id": row["meta"]["id"], "role": row["role"], "timestamp": row["timestamp"],
         "text": qubit_compat._redact(row["content"][:16384])[:8192]}
        for row in page["messages"][-limit:]
        if row["role"] in ("user", "assistant") and row["content"].strip()
    ]
    return 200, {"ok": True, "messages": messages, "truncated": len(page["messages"]) > limit}


def _chat_model(cfg: Any, profile: str, session_id: str,
                body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    from . import qubit_compat

    if not any(row["id"] == session_id for row in _chat_sessions(cfg)):
        return failure(404, "OFFICE_BRIDGE_CHAT_NOT_FOUND")
    params = {"id": session_id}
    if body is None:
        status, current = qubit_compat._chat_terminal_model_status(cfg, {}, params)
        if status != 200:
            return status, current
        status, options = qubit_compat.h_model_options(cfg, {"refresh": "0"}, {}, {})
        if status != 200:
            return failure(status, "OFFICE_BRIDGE_MODELS_UNAVAILABLE")
        session = current["session"]
        return 200, {
            "ok": True, "target": "chat", "model": session.get("model") or "",
            "provider": session.get("provider") or "", "inherits": False,
            "providers": qubit_compat._strip_provider_secret_fields(options).get("providers") or [],
            "terminal_model_request": current["terminal_model_request"],
        }

    provider, model = body.get("provider"), body.get("model")
    if (not isinstance(provider, str) or not provider.strip() or len(provider) > 128
            or not isinstance(model, str) or not model.strip() or len(model) > 256):
        return failure(400, "OFFICE_MODEL_INVALID")
    selection = {"provider": provider.strip(), "model": model.strip(),
                 "confirm_expensive_model": body.get("confirm_expensive_model") is True}
    return _confirm(
        cfg, body, "office.bridge.chat_model", "Change this Qubit chat's model on its next turn",
        {"id": session_id, "profile": profile, **selection},
        lambda: qubit_compat._patch_chat_session(cfg, {**selection, "terminal_next_turn": True}, params),
    )


def _set_model(cfg: Any, profile: str, agent_id: str,
               body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    provider, model = body.get("provider"), body.get("model")
    if not isinstance(provider, str) or not isinstance(model, str):
        return 400, {"ok": False, "code": "OFFICE_MODEL_INVALID"}
    provider, model = provider.strip(), model.strip()
    if bool(provider) != bool(model) or len(provider) > 128 or len(model) > 256:
        return 400, {"ok": False, "code": "OFFICE_MODEL_INVALID"}

    payload = {"id": agent_id, "profile": profile, "provider": provider, "model": model}
    return _confirm(cfg, body, "office.bridge.model", "Change this Qubit agent's model",
                    payload, lambda: apply_model(cfg, payload))


def _seat_tasks(cfg: Any, profile: str, agent_id: int,
                body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    from .office import desk, work
    from .office.errors import OfficeError

    try:
        if body is None:
            return 200, {"ok": True, "tasks": desk.messages(cfg, agent_id),
                         "receipts": desk.unsettled_receipts(cfg),
                         "tool_approvals": desk.approvals(cfg, agent_id)}
        if body.get("action") == "tool-approval":
            task_id, request_id, decision = (body.get(key) for key in ("task_id", "request_id", "decision"))
            if (type(task_id) is not int or not isinstance(request_id, str)
                    or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", request_id)
                    or decision not in ("once", "deny")):
                return failure(400, "OFFICE_TOOL_APPROVAL_INVALID")
            return _confirm(
                cfg, body, "office.bridge.task", f"Resolve tool approval for Office task #{task_id}",
                {"profile": profile, "id": agent_id, "action": "tool-approval",
                 "task_id": task_id, "request_id": request_id, "decision": decision},
                lambda: desk.decide_approval(cfg, agent_id, task_id, request_id, decision),
            )
        if body.get("action") == "settle":
            run_id, cents = body.get("run_id"), body.get("cents")
            method = body.get("attested_as", "entered")
            if (not isinstance(run_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", run_id)
                    or type(cents) is not int or not 0 <= cents <= 2**53 - 1
                    or method not in ("entered", "limit")):
                return failure(400, "OFFICE_RECEIPT_INVALID")
            return _confirm(
                cfg, body, "office.bridge.task", f"Record {cents} USD cents ({method}) for Office receipt {run_id}",
                {"profile": profile, "id": agent_id, "action": "settle", "run_id": run_id,
                 "cents": cents, "attested_as": method},
                lambda: desk.settle_receipt(cfg, run_id, cents, method),
            )
        task_id, action = body.get("task_id"), body.get("action")
        if type(task_id) is not int or action not in ("run", "stop", "accept", "reject"):
            return failure(400, "OFFICE_TASK_INVALID")
        row = next(iter(desk.messages(cfg, agent_id, task_id=task_id)), None)
        if row is None:
            return failure(404, "OFFICE_TASK_NOT_FOUND")
        if action == "stop" and not row["active"]:
            return failure(409, "OFFICE_TASK_NOT_ACTIVE")
        if action in ("accept", "reject") and (row["status"] != "review" or row["reviewer_id"] is not None):
            return failure(409, "OFFICE_TASK_NOT_OWNER_REVIEW")
        note = body.get("note", "")
        if not isinstance(note, str) or len(note) > 4000 or (action == "reject" and not note.strip()):
            return failure(400, "OFFICE_TASK_NOTE_INVALID")

        def apply() -> tuple[int, dict[str, Any]]:
            if action == "run":
                return desk.start(cfg, agent_id, task_id)
            if action == "stop":
                return desk.stop(cfg, agent_id, task_id)
            result = work.review(
                cfg, task_id, verdict=action, note=note.strip(), confirmed=True,
                requested_by="dashboard:office",
            )
            return 200, {"ok": True, "status": result["status"]}

        return _confirm(
            cfg, body, "office.bridge.task", f"{action.capitalize()} Qubit Office task #{task_id}",
            {"profile": profile, "id": agent_id, "task_id": task_id, "action": action,
             "note_digest": hashlib.sha256(note.strip().encode()).hexdigest()}, apply,
        )
    except OfficeError as error:
        from .redaction import redact_text

        return (404 if error.code == "OFFICE_NOT_FOUND" else 409), {
            "ok": False, "code": error.code, "detail": redact_text(error.detail)[:300],
        }


def _send_message(cfg: Any, profile: str, agent_id: str,
                  body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    from .qubit_compat import h_office_habblaud_message_send

    text = body.get("text")
    run = body.get("run", False)
    if not isinstance(run, bool) or not isinstance(text, str) or not text.strip() or len(text) > 4000:
        return 400, {"ok": False, "code": "OFFICE_MESSAGE_INVALID"}
    text = text.strip()
    payload = {"id": agent_id, "profile": profile,
               "text_digest": hashlib.sha256(text.encode()).hexdigest()}
    if run:
        payload["run"] = True

    def apply() -> tuple[int, dict[str, Any]]:
        status, message = h_office_habblaud_message_send(cfg, {}, {"agentId": agent_id, "text": text}, {})
        if not run or not message.get("ok"):
            return status, message

        from .office import desk

        # Delivery is already durable. Report a launch refusal as a queued
        # task so the composer clears the draft and keeps the existing task ID.
        try:
            launch_status, launch = desk.start(cfg, int(agent_id), int(message["taskId"]))
        except Exception:
            desk.log.exception("Could not start delivered Office task %s", message.get("taskId"))
            launch_status = 500
            launch = {}
        return status, {**message, "runState": "scheduled" if launch_status == 202 else "queued",
                        **({"runDetail": launch["detail"]} if launch.get("detail") else {})}

    return _confirm(
        cfg, body, "office.bridge.message",
        "Send and run this Qubit Office task" if run else "Deliver this task to the Qubit agent",
        payload, apply,
    )


def _confirm(cfg: Any, body: dict[str, Any], action: str, detail: str,
             payload: dict[str, Any], apply: Callable[[], tuple[int, dict[str, Any]]]
             ) -> tuple[int, dict[str, Any]]:
    from . import dashboard_ops, qubit_compat

    approval_id = body.get("confirmation_id", "")
    if not isinstance(approval_id, str) or len(approval_id) > 128:
        return 400, {"ok": False, "code": "OFFICE_APPROVAL_INVALID"}
    approval_id = approval_id.strip()
    if approval_id:
        approval = dashboard_ops._journal(cfg).get(approval_id)
        if (approval is None or approval.state != "in_progress"
                or approval.capability != f"qubit.{action}"
                or (approval.meta or {}).get("payload") != payload):
            return 409, {"ok": False, "code": "OFFICE_APPROVAL_MISMATCH"}
    guard = qubit_compat._compat_confirm(
        cfg, action, detail,
        body={"confirmation_id": approval_id}, payload=payload, match_payload=True,
    )
    if guard is not None:
        return guard

    applied = False
    try:
        status, response = apply()
        applied = 200 <= status < 300 and response.get("ok") is True
        return status, response
    finally:
        dashboard_ops.finish_local_approval(cfg, approval_id, applied=applied)


def apply_model(cfg: Any, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    from .qubit_compat import h_office_habblaud_agent_model_set

    if payload.get("profile") != listener_profile(cfg):
        return 403, {"ok": False, "code": "OFFICE_BRIDGE_WRONG_PROFILE"}
    return h_office_habblaud_agent_model_set(
        cfg, {}, {"provider": payload["provider"], "model": payload["model"]},
        {"id": payload["id"]},
    )
