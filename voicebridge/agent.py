"""Qubit-native agent turns.

One task in, one reply out, through Qubit's own local model path — no
supervised external runtime, no second agent process, no second memory.
Timeout, cancellation (via the caller's estop probe), redaction, audit,
and typed receipts are enforced here so every caller (voice, schedules,
orchestrator, CLI task path) shares one execution contract.
"""
from __future__ import annotations

import logging
import re
import time
from threading import Event, Thread, Timer
from typing import Any, Callable, Dict, Optional

DEFAULT_TIMEOUT_S = 300.0
MAX_TEXT_CHARS = 8000
_NON_EVIDENCE_TOOLS = frozenset({"tool_search", "tool_describe", "todo"})


class AgentDenied(Exception):
    """Refused before execution (disabled or emergency stop)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _redact(text: str) -> str:
    from .redaction import redact_text

    return redact_text(text)


# ---------------------------------------------------------------------------
# Provider prompt-size rejection (typed, not a generic MODEL_ERROR)
# ---------------------------------------------------------------------------
#: Provider phrasings meaning "the INPUT overflows the window", lowercase. An
#: output-cap error ("max_tokens too large") is deliberately NOT here: the input
#: fits in that case and shrinking history would be the wrong repair.
_PROMPT_TOO_LONG_PHRASES = (
    "prompt too long", "prompt is too long", "input too long",
    "input is too long", "context length", "maximum context",
    "context window", "too many tokens", "prompt length", "reduce the length",
    "input token", "context_length_exceeded", "string too long",
)

#: Only unambiguous input-overflow numbers are candidates for "the limit".
_PROMPT_LIMIT_PATTERNS = (
    re.compile(r"(\d[\d,]{1,})\s*(?:characters?|chars?)\b", re.I),
    re.compile(r"(?:maximum|max|limit(?:ed)?(?:\s+to)?|of)\D{0,24}?"
               r"(\d[\d,]{2,})", re.I),
)

_CONTEXT_WINDOW_RE = re.compile(
    r"(\d[\d,]{2,})\s*tokens?\D{0,16}?(?:>|of|for)\D{0,16}?(\d[\d,]{2,})", re.I)


def _is_prompt_too_long(exc: Any) -> "Optional[Dict[str, Any]]":
    """Classify a provider rejection as "prompt too long".

    Returns ``None`` when the error is not an input-overflow rejection,
    otherwise ``{'limit': <int|None>, 'unit': 'chars'|'tokens', 'detail': str}``
    where ``limit`` is the ceiling the provider reported (``None`` when it
    quoted no parseable number). Never raises: a non-string, empty, or odd
    exception object classifies as "not too long".
    """
    if exc is None:
        return None
    if isinstance(exc, BaseException):
        raw = f"{type(exc).__name__}: {exc}"
        body = str(exc)
    else:
        raw = body = str(exc)
    low = raw.lower()
    if not any(p in low for p in _PROMPT_TOO_LONG_PHRASES):
        return None
    unit = "chars"
    limit: Optional[int] = None
    for pat in _PROMPT_LIMIT_PATTERNS:
        m = pat.search(body)
        if not m:
            continue
        try:
            limit = int(m.group(1).replace(",", ""))
        except (TypeError, ValueError):
            limit = None
            continue
        break  # the first parseable number is the ceiling
    if limit is None:
        # "N tokens > M" — the value AFTER the comparison is the window.
        m = _CONTEXT_WINDOW_RE.search(body)
        if m:
            try:
                limit = int(m.group(2).replace(",", ""))
                unit = "tokens"
            except (TypeError, ValueError):
                limit = None
    if "token" in low or "context" in low:
        # A context window is measured in tokens even when the message omits
        # the word ("exceeds the context window of this model").
        if not re.search(r"characters?|chars?\b", low):
            unit = "tokens"
    return {"limit": limit, "unit": unit,
            "detail": _redact(str(body or raw))[:300]}


#: The provider ceiling reported by the last recognised rejection, so the
#: operator-facing log can name it on the NEXT turn instead of only the one
#: that failed. Process-local and advisory: never a policy input.
_RECOGNISED_PROMPT_LIMIT: Dict[str, Any] = {}


def _prompt_ceiling_chars(cfg: Any) -> int:
    """Local ceiling (chars) for ONE user turn, or ``0`` for "no pre-empt".

    Reads ``agent.max_prompt_chars`` when the operator set it, else
    ``intent.local_llm.max_prompt_chars`` (the ceiling the local runner already
    enforces), else :data:`~voicebridge.config.DEFAULT_MAX_PROMPT_CHARS`.
    ``0``/negative disables the pre-empt (an operator who wants the provider to
    decide). Never raises — a malformed value falls back to the default.
    """
    try:
        from .config import DEFAULT_MAX_PROMPT_CHARS
    except Exception:  # noqa: BLE001 - default is safe
        DEFAULT_MAX_PROMPT_CHARS = 8000
    for section, key in (("agent", "max_prompt_chars"),
                         ("intent.local_llm", "max_prompt_chars")):
        # ``Config.get(section, key, default=)``: the section is ONE dotted
        # string, the key is the leaf. Passing every path element positionally
        # made the leaf land in the ``default`` slot and silently returned the
        # default — the bug this shape exists to avoid.
        try:
            raw = (cfg.get(section, key, default=None)
                   if cfg is not None else None)
        except Exception:  # noqa: BLE001 - try the next source
            raw = None
        if raw is None or str(raw).strip() == "":
            continue
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError):
            continue
        return value if value > 0 else 0
    return int(DEFAULT_MAX_PROMPT_CHARS)


def _prompt_too_long_outcome(*, session: str, limit: Optional[int],
                             unit: str, detail: str,
                             prompt_chars: int = 0,
                             ceiling_chars: int = 0,
                             prevented: bool = False
                             ) -> Dict[str, Any]:
    """The typed ``PROMPT_TOO_LONG`` failure every caller can act on.

    ``retryable`` is False: resending the same turn to the same model is what
    produced the rejection, so a retry loop can only fail identically. The
    ``limits`` block names what the provider said (when it said anything) and
    what voicebridge enforces locally, so the operator has the number to raise.
    """
    try:
        _audit("prompt_too_long", session=session, limit=limit, unit=unit,
               prompt_chars=prompt_chars, ceiling_chars=ceiling_chars,
               prevented=bool(prevented))
    except Exception:  # noqa: BLE001 - telemetry never masks the outcome
        pass
    numbers = [n for n in (prompt_chars, ceiling_chars) if n]
    fallback = ("the turn did not fit the provider's prompt ceiling; raise "
                "agent.max_prompt_chars / intent.local_llm.max_prompt_chars "
                "or shorten the conversation")
    return {
        "state": "FAILED",
        "code": "PROMPT_TOO_LONG",
        "retryable": False,
        "detail": detail or fallback,
        "session": session,
        "session_id": session,
        "limits": {
            "source": "local_preempt" if prevented else "provider",
            "limit": limit,
            "unit": unit,
            "prompt_chars": prompt_chars or None,
            "ceiling_chars": ceiling_chars or None,
            "config_key": "intent.local_llm.max_prompt_chars",
        },
        "prompt_chars": max(numbers) if numbers else None,
    }


def _audit(op: str, **fields: Any) -> None:
    from .logging_setup import log_event

    try:
        log_event(f"agent.{op}", **fields)
    except Exception:
        pass


def _agent_enabled(cfg: Any) -> bool:
    try:
        return bool(cfg.get("agent", "enabled", default=True))
    except Exception:
        return True


def _explicit_model(cfg: Any) -> str:
    """The operator's explicit ``agent.model`` override, or ``""``.

    Distinct from :func:`_model`, which falls back to the voicebridge resolver
    default (a local model). The vendored tool-capable worker must only adopt
    an override the operator actually set; otherwise the vendored config's own
    tool-capable ``model`` slot decides (matching /chat).
    """
    try:
        return str(cfg.get("agent", "model", default="") or "").strip() \
            if cfg is not None else ""
    except Exception:
        return ""


def _model(cfg: Any) -> str:
    """Legacy ``agent.model`` override, else the canonical resolver default.

    Never a hard-coded alias: when no explicit model is configured the one
    resolver answers which model is effective, so a replaced/selected default
    profile is honored (PV-02).
    """
    try:
        configured = (str(cfg.get("agent", "model", default="") or "").strip()
                      if cfg is not None else "")
        if configured:
            return configured
    except Exception:
        pass
    try:
        from .providers import resolver

        return resolver.resolve(cfg, role=resolver.DEFAULT_ROLE).model
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Canonical conversation id (single session/transcript authority)
# ---------------------------------------------------------------------------
#: Surface-local session ids that mean "the default voice/PTT conversation".
#: They are aliases of the canonical conversation id, so a desktop/voice turn
#: and a ``/qubit-chat`` turn on the default conversation read and write ONE
#: transcript. An explicit, non-alias id is never rewritten.
VOICE_SESSION_ALIASES = frozenset({"", "voice", "qubit:voice", "qubit-voice"})


def canonical_session_id(cfg: Any) -> str:
    """The canonical default conversation id for voice/PTT/chat surfaces.

    Configurable via ``agent.session_id``; when unset it is the dashboard chat
    default (:data:`voicebridge.chat_transport.DEFAULT_SESSION`), so the
    desktop/voice path and ``/qubit-chat`` converge on one conversation by
    default. Typed and total: a Config-less caller gets the default, never an
    exception.
    """
    try:
        configured = str(
            cfg.get("agent", "session_id", default="") or "").strip()
    except Exception:  # noqa: BLE001 - Config-less callers use the default
        configured = ""
    if configured:
        return configured[:80]
    try:
        from .chat_transport import DEFAULT_SESSION

        return DEFAULT_SESSION
    except Exception:  # noqa: BLE001 - never let the default raise
        return "dashboard-chat"


def resolve_session_id(cfg: Any, requested: Optional[str] = None, *,
                       surface: str = "voice") -> str:
    """Map a surface-local session id onto the canonical conversation id.

    * empty / a known voice-default alias -> :func:`canonical_session_id`
      (so the desktop/voice/PTT default converges with ``/qubit-chat``)
    * any other explicit id -> returned unchanged, so a caller that names a
      session keeps it exactly (explicit ids always win)

    The result is bounded to the store's 80-char session-id limit. ``surface``
    is accepted for audit/telemetry and future per-surface policy; it never
    changes an explicit id. Never raises.
    """
    req = str(requested or "").strip()
    if req in VOICE_SESSION_ALIASES:
        return canonical_session_id(cfg)
    return req[:80]


def _canonical_session_store(cfg: Any) -> Any:
    """The ONE canonical chat store for voice/worker turns.

    Returns exactly ``voicebridge.chat_transport.store(cfg)`` —
    :class:`~voicebridge.qubit_session_store.QubitSessionStore`, a strict
    adapter over the vendored ``qubit_state.SessionDB`` (``state.db``) — so a
    voice/orchestrator turn and a ``/qubit-chat``/terminal turn on the same
    session id read and write ONE transcript. Never a second store.

    Best-effort: an unavailable store is audited and the caller's turn result
    is unchanged (persistence must never fabricate or mask a turn).
    """
    try:
        from . import chat_transport

        return chat_transport.store(cfg)
    except Exception as exc:  # noqa: BLE001 - persist failure is non-fatal
        _audit("session_store_unavailable", error=str(exc)[:160])
        return None


def _persist_session_turn(store: Any, session: str, role: str, content: str,
                          *, model: Optional[str] = None, meta=None) -> None:
    """Append one turn to the canonical store (best-effort, never raises)."""
    if store is None or not str(content or "").strip():
        return
    try:
        store.ensure(session, model=model)
        store.append(session, role, content, model=model, **({"meta": meta} if meta else {}))
    except Exception as exc:  # noqa: BLE001 - persist failure is non-fatal
        _audit("session_persist_error", session=session, role=role,
               error=str(exc)[:160])


#: How many transcript rows are read to build/compact prior context. Larger
#: than the fed window so older turns can still contribute a deterministic
#: summary (matches ``chat_transport._CONTEXT_READ_LIMIT``).
_CONTEXT_READ_LIMIT = 200


def _session_context(store: Any, session_id: str, cfg: Any,
                     pending_text: str) -> "tuple[str, Dict[str, Any]]":
    """Bounded prior-transcript context from the canonical store.

    Uses the same :mod:`voicebridge.context_policy` as ``/qubit-chat`` so a
    voice/worker turn and a chat turn on the same canonical session see the
    same bounded history (fast window for a simple turn, deterministic summary
    of older turns, instructions always retained). ``pending_text`` is the
    in-flight turn: it is counted for window sizing but not rendered (the
    caller appends it). Best-effort: an unavailable store yields empty context
    and the turn still runs.
    """
    if store is None or not str(session_id or "").strip():
        return "", {}
    try:
        from . import context_policy as CTX

        msgs = store.messages(session_id, limit=_CONTEXT_READ_LIMIT).get(
            "messages", [])
        if not msgs:
            return "", {}
        decision_msgs = list(msgs)
        if pending_text:
            decision_msgs = decision_msgs + [
                {"role": "user", "content": pending_text}]
        decision = CTX.decide_context(cfg, decision_msgs)
        text, meta = CTX.build_context_prompt(msgs, decision)
        return text, meta
    except Exception as exc:  # noqa: BLE001 - context is additive, non-fatal
        _audit("session_context_error", session=session_id,
               error=str(exc)[:160])
        return "", {}


def _provider_receipt(res: Any, *, runtime: str, path: str) -> Dict[str, Any]:
    """Build a truthful receipt carrying the resolved provider/model/role.

    The resolved identity (PV-04) makes CLI/dashboard/voice receipts agree on
    which provider/model/role/profile actually produced the text.
    """
    receipt: Dict[str, Any] = {
        "runtime": runtime, "model": res.model, "path": path,
        "provider": res.provider, "identity": res.identity,
    }
    details = dict(getattr(res, "details", None) or {})
    for key in ("profile", "role", "source", "route", "locality",
                "reasoning_applied"):
        value = details.get(key)
        if value not in (None, ""):
            receipt[key] = value
    usage = getattr(res, "usage", None)
    if usage is not None:
        receipt["usage"] = {
            "provider": usage.provider, "model": usage.model,
            "identity": usage.identity,
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "latency_ms": usage.latency_ms,
            "cost_usd_est": usage.cost_usd_est,
            "fallback": usage.fallback,
            "fallback_reason": usage.fallback_reason,
        }
    return receipt


def turn(cfg: Any, text: str, *, session: str = "qubit",
         timeout_s: Optional[float] = None,
         estop_engaged: Optional[Callable[[], bool]] = None,
         model: Optional[str] = None, role: str = "chat",
         profile_id: Optional[str] = None,
         reasoning: Optional[str] = None) -> Dict[str, Any]:
    """Run one agent turn through the canonical provider gateway.

    Raises AgentDenied before execution on emergency stop / disabled
    agent. Model failure, timeout, and empty replies are typed
    ``ok=false`` results — never an exception, never fabricated text.

    The turn executes via :func:`voicebridge.providers.gateway.run_role`, so
    the resolved profile's role/locality/egress/budget policy applies and the
    local adapter stays behind the gateway. ``model``/``profile_id`` come from
    the canonical resolver when supplied; the receipt records the resolved
    provider/model/role identity that actually ran (PV-04).
    """
    check = estop_engaged or (lambda: False)
    if check():
        raise AgentDenied("EMERGENCY_STOP",
                          "emergency stop latched; agent turn refused")
    if not _agent_enabled(cfg):
        raise AgentDenied("AGENT_DISABLED",
                          "agent turns are off (agent.enabled=false)")
    clean = (text or "").strip()[:MAX_TEXT_CHARS]
    if not clean:
        return {"ok": False, "code": "MALFORMED",
                "error": "turn needs non-empty text", "session": session}
    try:
        from .local_llm import normalize_reasoning_level

        reasoning_level = normalize_reasoning_level(reasoning)
    except Exception as exc:
        return {"ok": False, "code": "REASONING_INVALID",
                "error": str(exc)[:200], "session": session}
    budget = timeout_s or DEFAULT_TIMEOUT_S
    started = time.monotonic()
    try:
        from .providers import gateway as _gateway

        res = _gateway.run_role(
            clean, cfg, role=role, profile_id=profile_id,
            model=str(model or "").strip() or _model(cfg),
            max_tokens=1024, timeout_s=min(budget, 300.0),
            local_mode="chat", should_stop=check, reasoning=reasoning_level)
    except Exception as exc:  # noqa: BLE001 - typed, redacted, no fabrication
        _audit("turn_error", session=session, error=str(exc)[:160])
        return {"ok": False, "code": "MODEL_ERROR",
                "error": _redact(str(exc))[:300], "session": session}
    elapsed_ms = int((time.monotonic() - started) * 1000)
    if check():
        return {"ok": False, "code": "CANCELLED",
                "error": "cancelled during execution", "session": session,
                "elapsed_ms": elapsed_ms}
    if not res.ok:
        if res.code in ("MODEL_UNAVAILABLE", "EMPTY_EMBEDDING") or (
                res.code == "PROVIDER_OUTAGE"
                and not str(res.message or "").strip()):
            _audit("turn_empty", session=session, elapsed_ms=elapsed_ms)
            return {"ok": False, "code": "MODEL_UNAVAILABLE",
                    "error": "local model returned no text; it may be "
                             "unreachable — nothing was fabricated",
                    "session": session, "elapsed_ms": elapsed_ms}
        _audit("turn_failed", session=session, code=res.code)
        return {"ok": False, "code": "MODEL_ERROR",
                "error": _redact(res.message or "model provider refused")[:300],
                "session": session, "elapsed_ms": elapsed_ms}
    reply = str(res.text or "")
    if not reply.strip():
        _audit("turn_empty", session=session, elapsed_ms=elapsed_ms)
        return {"ok": False, "code": "MODEL_UNAVAILABLE",
                "error": "local model returned no text; it may be "
                         "unreachable — nothing was fabricated",
                "session": session, "elapsed_ms": elapsed_ms}
    _audit("turn", session=session, elapsed_ms=elapsed_ms, ok=True)
    from .textutil import sanitize

    return {"ok": True, "reply": _redact(sanitize(reply.strip())),
            "session": session, "elapsed_ms": elapsed_ms,
            "receipt": _provider_receipt(
                res, runtime="qubit-native",
                path="voicebridge.agent.turn")}


def _vendor_tool_names(result: Any) -> "list[str]":
    """Tool names the vendored agent actually invoked, from its message log.

    Reads assistant ``tool_calls`` and ``role == "tool"`` rows so the turn
    receipt reports the real tools that ran (the same evidence
    ``chat_transport._worker_acted`` needs to accept a build). Order-stable,
    de-duplicated.
    """
    names: "list[str]" = []
    for msg in (result or {}).get("messages") or []:
        if not isinstance(msg, dict):
            continue
        if msg.get("role") == "tool" and msg.get("name"):
            names.append(str(msg["name"]))
        for call in msg.get("tool_calls") or []:
            try:
                fn = (call.get("function") or {}).get("name") or call.get("name")
            except AttributeError:
                fn = None
            if fn:
                names.append(str(fn))
    seen: "set[str]" = set()
    out: "list[str]" = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


class _ToolExecutionEvidence:
    """Track this turn's runtime outcomes without retaining tool input or output."""

    def __init__(self, progress_sink):
        self.progress_sink = progress_sink
        self.attempted = False
        self.succeeded = False

    def __call__(self, event, tool_name=None, *args, **kwargs):
        if tool_name and tool_name not in _NON_EVIDENCE_TOOLS:
            if event in ("tool.started", "tool.completed"):
                self.attempted = True
            if event == "tool.completed" and kwargs.get("is_error") is False:
                from agent.tool_result_classification import is_guardrail_refusal

                result = kwargs.get("result")
                if result is not None and not is_guardrail_refusal(result):
                    self.succeeded = True
        if self.progress_sink is not None:
            self.progress_sink(event, tool_name, *args, **kwargs)

    def receipt(self, result: dict) -> dict:
        # Argument validation and declined calls can appear in the live turn
        # without a tool.started event. Never use older turns as this turn's evidence.
        messages = result.get("messages")
        idx = result.get("current_turn_user_idx")
        if isinstance(messages, list) and type(idx) is int and 0 <= idx < len(messages):
            requests = _vendor_tool_names({"messages": messages[idx + 1:]})
            self.attempted |= bool(set(requests) - _NON_EVIDENCE_TOOLS)
        return {"attempted": self.attempted, "succeeded": self.succeeded}


def _local_model_runtime(cfg: Any, model: str, *, selected_provider: Optional[str] = None) -> "Optional[Dict[str, Any]]":
    """Bind the selected local model to its own compatible endpoint.

    Only legacy Ollama profiles without an endpoint use Ollama discovery.
    Hosted models stay with the runtime's credential-aware provider resolver.
    """
    name = str(model or "").strip()
    if not name:
        return None
    try:
        from .chat_transport import resolve_route

        if selected_provider:
            from .providers.resolver import load_profiles
            profile_id = next((p.id for p in load_profiles(cfg)
                               if p.model == name and p.provider == selected_provider
                               and p.kind == "local" and "chat" in (p.roles or ["chat"])), None)
            routed = resolve_route(cfg, profile_id or name)
        else:
            routed = resolve_route(cfg, name)
        if not routed.get("ok") or str(routed.get("kind") or "") != "local":
            return None
        provider = str(routed.get("provider") or "ollama").strip() or "ollama"
        from .providers.resolver import get_profile

        profile = get_profile(cfg, routed["profile_id"])
        if not profile or not profile.enabled or profile.kind != "local":
            return None
        endpoint = profile.base_url.strip().rstrip("/")
        if endpoint:
            from urllib.parse import urlsplit
            from .local_models import _loopback_base

            address = urlsplit(endpoint)
            if (not _loopback_base(endpoint) or address.username is not None
                    or address.query or address.fragment or profile.key_ref):
                return None
            for suffix in ("/chat/completions", "/models", "/api/tags", "/api"):
                if endpoint.endswith(suffix):
                    endpoint = endpoint[:-len(suffix)]
                    break
            if not urlsplit(endpoint).path:
                endpoint += "/v1"
            return {
                "provider": provider,
                "base_url": endpoint,
                "api_key": "no-key-required",
                "api_mode": "chat_completions",
                "model": str(routed.get("model") or name),
            }
        if provider != "ollama":
            return None
        from . import qubit_runtime as _qr  # type: ignore

        _qr.use_qubit_home(cfg)
        _qr.ensure_path()
        from qubit_cli.models_local import (  # type: ignore
            _get_ollama_base_url as _ollama_base)
    except Exception:  # noqa: BLE001 - not a local pin: keep the vendored path
        return None
    try:
        base = str(_ollama_base() or "").strip().rstrip("/")
        for suffix in ("/api/tags", "/v1/models", "/api", "/v1"):
            if base.endswith(suffix):
                base = base[: -len(suffix)]
    except Exception:  # noqa: BLE001
        base = "http://127.0.0.1:11434"
    if base and "://" not in base:
        base = "http://" + base
    if not base:
        base = "http://127.0.0.1:11434"
    return {
        "provider": provider,
        "base_url": base + "/v1",
        "api_key": "no-key-required",
        "api_mode": "chat_completions",
        "model": str(routed.get("model") or name),
    }


def _run_vendored_turn(agent, text: str, deadline: Optional[float], *,
                       history: Optional[list[dict[str, Any]]] = None,
                       cancel: Optional[Event] = None) -> Optional[dict]:
    """Interrupt on deadline or an Office stop and join before closing the runtime."""
    kwargs = {"conversation_history": history} if history else {}
    if deadline is None and cancel is None:
        return agent.run_conversation(text, **kwargs) or {}
    if cancel is not None and cancel.is_set():
        return {"interrupted": True, "_office_cancelled_before_call": True}
    timer = None
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        timer = Timer(remaining, lambda: agent.hard_interrupt(tool_reason="worker deadline"))
        timer.daemon = True
        timer.start()
    done = Event()
    watcher = None
    if cancel is not None:
        def watch_stop() -> None:
            while not done.is_set():
                if cancel.wait(0.1):
                    if not done.is_set():
                        agent.hard_interrupt(tool_reason="Office task stopped by operator")
                    return

        watcher = Thread(target=watch_stop, name="qubit-office-stop", daemon=True)
        watcher.start()
    try:
        result = agent.run_conversation(text, **kwargs) or {}
    finally:
        done.set()
        if timer is not None:
            timer.cancel()
            timer.join()
        if watcher is not None:
            watcher.join()
    return result if deadline is None or time.monotonic() < deadline else None


def _worker_timeout(sid: str) -> dict:
    return {"state": "FAILED", "code": "WORKER_TIMEOUT",
            "detail": "Worker turn exceeded its time limit.", "session": sid,
            "session_id": sid}


def _run_vendored_session(cfg: Any, text: str, sid: str, *,
                          check: Callable[[], bool], store: Any,
                          quick: bool = False,
                          quick_image: str | list[str] | None = None,
                          on_thought: Optional[Callable[[str], None]] = None,
                          reasoning: Optional[str],
                          persist_user: bool = False,
                          event_sink: Optional[Callable[[str, dict], None]] = None,
                          progress_sink: Optional[Callable[..., None]] = None,
                          stream_delta: Optional[Callable[[Optional[str]], None]] = None,
                          session_model: Optional[str] = None,
                          session_provider: Optional[str] = None,
                          deadline: Optional[float] = None,
                          capture_tool_evidence: bool = False,
                          resume_history: bool = False,
                          cancel: Optional[Event] = None,
                          ) -> "Optional[Dict[str, Any]]":
    """Run one tool-capable agent turn through the vendored ``AIAgent``.

    This is the terminal /chat agent (``run_agent.AIAgent``): it resolves the
    same tool set (skills, plugins, MCP), sends the tool schema to the model,
    and executes tool calls. Owner directive docs/DECISIONS.md #26 requires the
    /qubit-chat Agent mode to retain full tools. Quick is a separate,
    local text-only Strata option selected by the operator.

    ``event_sink`` is the typed-progress bridge: the vendored ``AIAgent``
    already emits ``(name, payload)`` pairs through its ``event_callback``
    (``run_agent.py``), and a caller that owns the SSE hub forwards them as
    ``CUSTOM`` frames so ``/qubit-chat``'s work panel sees real todos and
    subagent activity. It is optional and purely additive — without it the
    vendored event hooks fall back to their no-op defaults.

    ``progress_sink`` is the *tool-progress* bridge and the one that actually
    carries the work-panel events: the vendored runtime fires
    ``tool_progress_callback`` with the child-agent lifecycle
    (``subagent.*``, relayed by ``tools/delegate_tool_progress``) and with the
    ``tool.completed`` result from which the todo snapshot is projected. It is
    wired into ``AIAgent(tool_progress_callback=...)``; see
    ``voicebridge/events/chat_progress.py``. Also optional and additive.


    Returns the ``run_session``-shaped outcome on a real run, or ``None`` when
    the vendored runtime is not importable (hermetic tests, an install that
    never vendored the fork). ``None`` lets the caller fall back to the planner
    path, so this is purely additive.

    The agent's own broker/policy/confirmation/e-stop chain governs each tool
    (the terminal path's authority), so this never invents a parallel grant:
    sensitive tools stay confirm-gated exactly as they are in /chat.
    """
    try:
        from . import qubit_runtime as _qr  # type: ignore

        _qr.use_qubit_home(cfg)
        _qr.ensure_path()
        from run_agent import AIAgent  # type: ignore
        from qubit_cli.config import load_config  # type: ignore
        from qubit_cli.oneshot import (  # type: ignore
            _resolve_model_and_provider)
        from qubit_cli.runtime_provider import (  # type: ignore
            resolve_runtime_with_fallback)
        from qubit_cli.tools_config import _get_platform_tools  # type: ignore
    except Exception as exc:  # noqa: BLE001 - no vendored runtime: use planner
        _audit("session_vendored_unavailable", session=sid,
               error=str(exc)[:160])
        return None
    if check():
        raise AgentDenied("EMERGENCY_STOP",
                          "emergency stop latched before the agent turn")
    vcfg = load_config()
    # Model selection: a session PIN (the operator's explicit pick for THIS
    # conversation) wins over the voicebridge ``agent.model`` override, which in
    # turn wins over the vendored config's ``model`` slot. The CLI resolver also
    # accepts the explicit provider from an Office seat.
    requested = str(session_model or "").strip() or _explicit_model(cfg) or ""
    runtime: Optional[Dict[str, Any]] = None
    model = requested
    if requested and session_provider in (None, "ollama", "strata", "vllm"):
        # Local pins must use the selected profile endpoint. The vendored provider resolver only knows the
        # configured GLOBAL provider, so handing it a bare local name routed
        # the turn to the global API under the wrong model — the exact bug this
        # fixes. Resolve the pin through the one voicebridge resolver first.
        runtime = _local_model_runtime(cfg, requested, selected_provider=session_provider)
        if runtime and session_provider and runtime.get("provider") != session_provider:
            runtime = None
    if runtime is not None:
        model = str(runtime.get("model") or requested)
    else:
        try:
            choice = _resolve_model_and_provider(
                vcfg, requested or None, session_provider)
        except Exception as exc:  # noqa: BLE001 - fail closed to planner path
            _audit("session_vendored_runtime_error", session=sid,
                   error=str(exc)[:160])
            return None
        model = str(getattr(choice, "model", "") or "")
        # Fast bail when the vendored config resolves no model at all (an
        # unconfigured/home-less runtime): there is no tool-capable agent to
        # run, so return None for the caller's legacy fallback instead of
        # paying the provider-resolution failure. A configured runtime always
        # names a model.
        if not str(getattr(choice, "provider", "") or "").strip() \
                and not model.strip():
            _audit("session_vendored_unconfigured", session=sid)
            return None
        try:
            runtime, fallback = resolve_runtime_with_fallback(
                vcfg, requested=str(getattr(choice, "provider", "") or ""),
                target_model=model or None)
            if fallback:
                model = str(fallback.get("model") or model)
            if session_provider:
                from qubit_cli.fallback_config import effective_runtime_provider

                runtime = {**runtime, "provider": effective_runtime_provider(None, runtime)}
        except Exception as exc:  # noqa: BLE001 - fail closed to planner path
            _audit("session_vendored_runtime_error", session=sid,
                   error=str(exc)[:160])
            return None
    try:
        toolsets = [] if quick else sorted(_get_platform_tools(vcfg, "cli"))
        # Name-level platform filtering cannot subtract a denied toolset from
        # composite defaults. Pass the denylist into canonical schema selection
        # as well, including deferred MCP discovery and delegated children.
        from agent.skill_utils import parse_config_string_list
        disabled_toolsets = parse_config_string_list(
            (vcfg.get("agent") or {}).get("disabled_toolsets"))
    except Exception as exc:  # noqa: BLE001 - never widen permissions on failure
        _audit("session_toolsets_error", session=sid, error=str(exc)[:160])
        return {"state": "FAILED", "code": "TOOLSET_CONFIG_ERROR",
                "detail": "could not resolve configured tool permissions",
                "session": sid, "session_id": sid}
    # The vendored runtime is resolvable, so the turn will really run: persist
    # the user row now (the caller that asked for ``persist_user`` owns neither
    # side). This keeps the transcript ordered user-then-assistant and leaves a
    # retryable user row even when the agent later fails.
    if quick and (runtime.get("provider") != "strata" or stream_delta is None):
        return {"state": "FAILED", "code": "QUICK_UNAVAILABLE", "detail": "Select local Strata or switch to Agent."}
    history = None
    if resume_history:
        try:
            history = store.conversation_history(sid)
        except Exception as exc:
            _audit("session_history_unavailable", session=sid, error=type(exc).__name__)
            return {"state": "FAILED", "code": "SESSION_HISTORY_UNAVAILABLE",
                    "detail": "Could not load the saved conversation.",
                    "session": sid, "session_id": sid}
    if persist_user:
        _persist_session_turn(store, sid, "user", text,
                              model=model or None)
    # MCP discovery is deliberately NOT a module-level side effect of
    # ``model_tools``: every entry point runs it at startup itself (cli.py,
    # tui_gateway/entry.py, gateway/run.py, acp_adapter/entry.py). This turn is
    # another such entry point. Without the call the AIAgent built below
    # snapshots its tool schema before the configured MCP servers register, so
    # /qubit-chat runs with zero ``mcp__*`` tools while /chat has them.
    # Idempotent (a no-op once this home's discovery thread has run) and
    # fail-open: a missing helper or a slow server never blocks past the bound.
    if not quick:
        try:
            from qubit_cli.mcp_startup import (  # type: ignore
                ensure_mcp_discovery_before_agent_build)
            ensure_mcp_discovery_before_agent_build(
                logger=logging.getLogger(__name__),
                thread_name="qubit-chat-mcp-discovery")
        except Exception:  # noqa: BLE001 - discovery is best-effort, never fatal
            logging.getLogger(__name__).debug(
                "MCP discovery readiness check failed before agent build",
                exc_info=True)
    started = time.monotonic()
    # Pre-empt a certainly-rejected call: the serialized prompt alone already
    # exceeds the local ceiling, so the provider would only be asked to reject
    # it again (billable, slow, and nothing learned). Cheap and safe: only the
    # user's own turn text is measured here — history replay the agent adds
    # later is invisible from this seam, so this is a floor, not a guarantee.
    # ``agent.max_prompt_chars`` / ``intent.local_llm.max_prompt_chars`` = 0
    # disables it.
    ceiling = _prompt_ceiling_chars(cfg)
    known = _RECOGNISED_PROMPT_LIMIT.get("limit")
    measured_ceiling = ceiling
    if isinstance(known, int) and known > 0 and str(
            _RECOGNISED_PROMPT_LIMIT.get("unit") or "") == "chars":
        measured_ceiling = min(ceiling, known) if ceiling else known
    if measured_ceiling and len(text) > measured_ceiling:
        return _prompt_too_long_outcome(
            session=sid, limit=None, unit="chars",
            detail=f"prevented locally: a {len(text)}-char turn exceeds the "
                   f"{measured_ceiling}-char prompt ceiling "
                   f"(agent.max_prompt_chars / "
                   f"intent.local_llm.max_prompt_chars); the provider would "
                   f"reject it, so nothing was sent. Shorten the turn or raise "
                   f"the ceiling.",
            prompt_chars=len(text), ceiling_chars=measured_ceiling,
            prevented=True)
    agent = None
    # Turn-time provider fallback (billing/rate-limit → next chain entry):
    # hand the vendored agent the same chain the terminal /chat uses, read
    # from the already-loaded vendored config. Fail-open None (today's
    # behavior) when the config names no chain, so an unconfigured install
    # is identical to before. Clearing ``fallback_providers`` in config
    # restores the old behavior with no code change.
    try:
        from qubit_cli.fallback_config import get_fallback_chain  # type: ignore
        _fb_chain = get_fallback_chain(vcfg) or None
    except Exception:  # noqa: BLE001 - chain is advisory, never fatal
        _fb_chain = None
    tool_evidence = _ToolExecutionEvidence(progress_sink) if capture_tool_evidence else None
    # A missing session preference used to bypass agent.reasoning_effort
    # and let the local template spend the entire window thinking.
    if (stream_delta is not None and runtime.get("provider") == "strata"
            and (model or "").lower().startswith("qwen4-") and reasoning is None):
        configured = (vcfg.get("agent") or {}).get("reasoning_effort")
        reasoning = str(configured or "none").strip().lower() or "none"

    first_text_ms = None

    def timed_delta(delta):
        nonlocal first_text_ms
        if first_text_ms is None and delta and delta.strip():
            first_text_ms = int((time.monotonic() - started) * 1000)
        return stream_delta(delta)

    try:
        if quick:
            from .quick_chat import QuickChat
            options = _strata_thinking_options(runtime, model, reasoning).get("request_overrides", {})
            agent = QuickChat(runtime, model, options, timed_delta, on_thought, quick_image)
        else:
            agent = AIAgent(
                api_key=runtime.get("api_key"),
                base_url=runtime.get("base_url"),
                provider=runtime.get("provider"),
                requested_provider=runtime.get("requested_provider"),
                api_mode=runtime.get("api_mode"),
                model=model or runtime.get("model"),
                enabled_toolsets=toolsets,
                disabled_toolsets=disabled_toolsets,
                quiet_mode=True,
                verbose_logging=False,
                platform="cli",
                session_id=sid,
                credential_pool=runtime.get("credential_pool"),
                fallback_model=_fb_chain,
                reasoning_config=_vendor_reasoning_config(reasoning),
                **_strata_thinking_options(runtime, model, reasoning),
                clarify_callback=_vendor_clarify_callback,
                event_callback=event_sink,
                tool_progress_callback=tool_evidence or progress_sink,
                # Real per-token streaming seam. The vendored agent fires this with
                # each increment as the model produces it, and with ``None`` at a
                # segment boundary (before tool lines). Without it a general turn
                # is only ever available as one finished string — which is exactly
                # why /qubit-chat and the workbench both showed one delta at the
                # end while claiming to stream. ``None`` keeps the old behavior.
                **({"reasoning_callback": on_thought} if on_thought and runtime.get("provider") == "strata" else {}),
                stream_delta_callback=timed_delta if stream_delta is not None else None,
            )
        from . import chat_speed
        metrics = chat_speed.snapshot(runtime) if stream_delta is not None else None
        result = _run_vendored_turn(agent, text, deadline, history=history, cancel=cancel)
        if result is None:
            return _worker_timeout(sid)
    except AgentDenied:
        raise
    except Exception as exc:  # noqa: BLE001 - typed, redacted, no fabrication
        if deadline is not None and time.monotonic() >= deadline:
            return _worker_timeout(sid)
        _audit("session_vendored_error", session=sid, error=str(exc)[:160])
        too_long = _is_prompt_too_long(exc)
        if too_long is not None:
            # A provider prompt-size rejection is its OWN outcome: retrying it
            # verbatim can only fail identically, and the operator needs the
            # number the provider quoted to raise the trim ceiling.
            _RECOGNISED_PROMPT_LIMIT.update(
                {"limit": too_long.get("limit"),
                 "unit": too_long.get("unit"),
                 "session": sid})
            logging.getLogger(__name__).warning(
                "provider rejected the prompt as too long "
                "(limit=%s %s); raise agent.max_prompt_chars / "
                "intent.local_llm.max_prompt_chars above the turn size",
                too_long.get("limit"), too_long.get("unit"))
            return _prompt_too_long_outcome(
                session=sid, limit=too_long.get("limit"),
                unit=str(too_long.get("unit") or "chars"),
                detail=str(too_long.get("detail") or ""),
                prompt_chars=len(text), ceiling_chars=ceiling)
        return {"state": "FAILED", "code": "MODEL_ERROR",
                "detail": _redact(str(exc))[:300], "session": sid,
                "session_id": sid}
    finally:
        if agent is not None:
            try:
                agent.close()
            except Exception:  # noqa: BLE001 - teardown is best-effort
                pass
    if check():
        raise AgentDenied("EMERGENCY_STOP",
                          "emergency stop latched mid-session")
    if deadline is not None and (result.get("failed") or result.get("interrupted")):
        return {"state": "FAILED", "code": "WORKER_ERROR",
                "detail": "The worker stopped before returning evidence.",
                "session": sid, "session_id": sid}
    reply = str(result.get("final_response") or "").strip()
    tool_names = _vendor_tool_names(result)
    model_used = str(result.get("model") or model or "")
    provider_used = str(result.get("provider") or runtime.get("provider") or "")
    # A provider may finish normally after the chat reader accepted Stop.
    # Never append that late answer to the transcript on refresh.
    if cancel is not None and cancel.is_set() and (stream_delta is not None or result.get("interrupted")):
        if result.get("_office_cancelled_before_call"):
            usage = {"cost_status": "actual", "cost_usd_est": 0.0,
                     "prompt_tokens": 0, "completion_tokens": 0}
        else:
            usage = _vendor_usage(agent, provider_used, model_used)
            if usage.get("cost_status") != "included":
                # The last interrupted request might never have reported usage.
                # Keep the observed amount without treating it as the final bill.
                usage["observed_cost_usd"] = usage.pop("cost_usd_est", None)
                usage["cost_status"] = "unknown"
        return {"state": "CANCELLED", "session": sid, "session_id": sid,
                "receipt": {"provider": provider_used, "model": model_used,
                            "tools": tool_names, "usage": usage}}
    if not reply:
        return {"state": "FAILED", "code": "MODEL_UNAVAILABLE",
                "detail": "agent returned no text; nothing was fabricated",
                "session": sid, "session_id": sid,
                "steps": len(tool_names),
                "tool_used": tool_names[0] if tool_names else "",
                "elapsed_ms": int((time.monotonic() - started) * 1000)}
    from .textutil import sanitize

    reply_out = _redact(sanitize(reply))
    usage = _vendor_usage(agent, provider_used, model_used)
    if first_text_ms is not None:
        usage["first_text_ms"] = first_text_ms
    if metrics:
        try:
            rate = chat_speed.decode_rate(metrics, chat_speed.snapshot(runtime), model_used, usage)
            if rate:
                usage["decode_tps"] = rate
        except Exception:  # Telemetry cannot fail a completed turn.
            pass
    elapsed = int((time.monotonic() - started) * 1000)
    _persist_session_turn(store, sid, "assistant", reply_out, model=model_used or None,
                          meta={"elapsed_ms": elapsed, "provider": provider_used, "model": model_used,
                                **{k: usage[k] for k in ("prompt_tokens", "context_tokens", "completion_tokens", "reasoning_tokens", "decode_tps", "first_text_ms") if k in usage}})
    _audit("session_vendored", session=sid, tools=len(tool_names),
           elapsed_ms=int((time.monotonic() - started) * 1000))
    receipt = {
        "runtime": "qubit-vendored-agent",
        "path": "voicebridge.agent.run_session",
        "provider": provider_used, "model": model_used,
        "tools": tool_names, "session_id": sid,
    }
    if tool_evidence is not None:
        receipt["tool_execution"] = tool_evidence.receipt(result)
        file_mutation_evidence = getattr(agent, "file_mutation_evidence", None)
        if callable(file_mutation_evidence):
            receipt["tool_execution"]["file_mutations"] = file_mutation_evidence(include_host_targets=True)
    # THE USAGE BLOCK THE OFFICE LEDGER NEEDS (D15/D16).
    #
    # `office.runner.run_turn` settles a turn's receipt from
    # `receipt["usage"]` only. With no usage block it cannot tell a genuinely
    # flat-rate subscription from a missing measurement, so it books the turn as
    # `unmetered` 0 cents — a real provider call recorded as free work, which
    # is exactly the arithmetic D15 refuses ("a real charge booked as free, and
    # an agent that then survives on money it already burned").
    #
    # The agent already computed this: every successful response is folded into
    # `session_*` counters by `agent/turn_usage.py`. They are read here, after
    # the agent is closed and out of the counters' reach, so the figures are
    # this turn's and immutable. A token count that is 0 because the provider
    # sent no usage is preserved as 0 — the provider's own figure — rather than
    # defaulted; `cost_usd_est` stays absent, because a token count is not a
    # price and guessing one would be a fabricated dollar.
    if quick:
        receipt.update(runtime="qubit-quick", path="voicebridge.quick_chat", tools=[])
        usage["identity"] = "qubit-quick"
    receipt["usage"] = usage
    return {"state": "OK", "reply": reply_out, "session": sid,
            "session_id": sid, "steps": len(tool_names) or 1,
            "tool_used": tool_names[0] if tool_names else "",
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "receipt": receipt}


def _int_field(source: Any, name: str) -> Optional[int]:
    """A non-negative int off an agent counter, or ``None`` when unusable.

    ``None`` (absent) is deliberately distinct from ``0``: the seat's ledger
    treats a missing measurement and a measured zero differently, so a missing
    counter must not be flattened into a confident zero.
    """
    try:
        value = getattr(source, name, None)
    except Exception:                                   # noqa: BLE001
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return max(0, int(value))


def _vendor_usage(agent: Any, provider: str, model: str) -> Dict[str, Any]:
    """This turn's real token usage, in the office runner's shape.

    Read-only over the agent's own counters — no second meter, no estimate.
    """
    total = _int_field(agent, "session_total_tokens")
    if total is None:
        return {}
    usage: Dict[str, Any] = {
        "provider": provider, "model": model,
        "prompt_tokens": _int_field(agent, "session_prompt_tokens") or 0,
        "completion_tokens": _int_field(agent, "session_completion_tokens") or 0,
        "input_tokens": _int_field(agent, "session_input_tokens"),
        "output_tokens": _int_field(agent, "session_output_tokens"),
        "cache_read_tokens": _int_field(agent, "session_cache_read_tokens"),
        "cache_write_tokens": _int_field(agent, "session_cache_write_tokens"),
        "reasoning_tokens": _int_field(agent, "session_reasoning_tokens"),
        "api_calls": _int_field(agent, "session_api_calls") or 0,
        "identity": "qubit-vendored-agent",
    }
    # Tool loops add multiple prompts to the billing counters. Only the
    # final parent request occupies the current conversation window.
    last_prompt = _int_field(agent, "_last_prompt_size_tokens")
    if last_prompt or usage["api_calls"] > 1:
        usage["context_tokens"] = last_prompt or 0
    # THE COST, AND WHY IT IS NOT GUESSED
    # ---------------------------------
    # The agent's own session counters already carry a priced verdict from
    # `usage_pricing.estimate_usage_cost`, which knows the difference that
    # matters to a ledger:
    #
    #   "included"  — the route is flat-rate (subscription_included): the turn
    #                 really did cost nothing marginal, which is the ONLY case
    #                 `unmetered` means.
    #   "actual" /  — a measured price. Book it.
    #   "estimated"
    #   "unknown"   — a real call whose price cannot be established. That is
    #                 NOT unmetered, and must not be booked as one.
    #
    # `cost_usd_est` is emitted only for the first two, so the runner settles
    # from the provider's own figure rather than a token-count guess. For
    # "unknown" the block instead carries `cost_status`, which
    # `runner.run_turn` turns into UNKNOWN_SPEND — the honest outcome.
    status = str(getattr(agent, "session_cost_status", "") or "").strip().lower()
    price = getattr(agent, "session_estimated_cost_usd", None)
    # THE AGENT'S OWN VERDICT IS OFTEN ABSENT, AND ITS DEFAULT IS A LIE
    # -----------------------------------------------------------------
    # `run_agent.AIAgent` initialises `session_cost_status = "unknown"`
    # (run_agent.py:406) and NOTHING updates it on a normal turn — only the
    # delegate tool paths do (delegate_tool_results.py:388). So every ordinary
    # seat turn reported "unknown" even on a flat-rate route, `runner.run_turn`
    # turned that into UNKNOWN_SPEND, the receipt stayed open, and D15 then
    # refused admission for the WHOLE org until a human settled it by hand.
    # That is the loop that kept wedging the office.
    #
    # An unset/unknown verdict is therefore not evidence of unknown spend: it
    # is evidence of no verdict. Ask the pricing layer, which resolves the route
    # from the provider/model we actually ran and knows that
    # opencode-go/zen are `subscription_included`. Only a route that is neither
    # flat-rate nor priceable stays "unknown" — the honest case.
    if status not in ("included", "actual", "estimated"):
        try:
            from . import qubit_runtime as _qr

            _qr.ensure_path()
            from agent.usage_pricing import (  # type: ignore
                CanonicalUsage, estimate_usage_cost)

            base_url = ""
            try:
                base_url = str(getattr(agent, "base_url", "") or "")
            except Exception:  # noqa: BLE001 - advisory only
                base_url = ""
            cost = estimate_usage_cost(
                model or "", CanonicalUsage(
                    input_tokens=usage.get("prompt_tokens") or 0,
                    output_tokens=usage.get("completion_tokens") or 0),
                provider=provider or None, base_url=base_url or None)
            resolved = str(getattr(cost, "status", "") or "").lower()
            amount = getattr(cost, "amount_usd", None)
            if resolved in ("included", "actual", "estimated"):
                status = resolved
                if resolved != "included" and amount is not None:
                    price = float(amount)
        except Exception:  # noqa: BLE001 - a missing verdict stays unknown
            pass
    if status == "included":
        usage["cost_usd_est"] = 0.0
        usage["cost_status"] = "included"
    elif status in ("actual", "estimated"):
        usage["cost_usd_est"] = float(price or 0.0)
        usage["cost_status"] = status
    else:
        usage["cost_status"] = "unknown"
    return usage



def _strata_thinking_options(runtime: Dict[str, Any], model: str,
                             reasoning: Optional[str]) -> Dict[str, Any]:
    """Translate dashboard levels to Strata's Qwen4 chat template per turn."""
    if runtime.get("provider") != "strata" or not (model or "").lower().startswith("qwen4-"):
        return {}
    levels = {"none": None, "minimal": "low", "low": "low", "medium": "high",
              "high": "high", "max": "xhigh", "xhigh": "xhigh", "ultra": "xhigh"}
    if reasoning not in levels:
        return {}
    effort = levels[reasoning]
    template: Dict[str, Any] = {"enable_thinking": effort is not None}
    if effort:
        template["reasoning_effort"] = effort
    return {"request_overrides": {"extra_body": {"chat_template_kwargs": template}}}


def _vendor_reasoning_config(reasoning: Optional[str]) -> Any:
    """Map the /qubit-chat reasoning selector onto the vendored config.

    ``None``/invalid degrades to the configured default (never raises), matching
    the /chat path so a resumed-session preference cannot brick a worker turn.
    """
    try:
        from qubit_constants import (parse_reasoning_effort,
                                     resolve_reasoning_config)  # type: ignore

        if reasoning is not None and str(reasoning).strip():
            parsed = parse_reasoning_effort(str(reasoning))
            if parsed is not None:
                return parsed
        return resolve_reasoning_config({}, "")
    except Exception:  # noqa: BLE001 - preference is advisory
        return None


def _vendor_clarify_callback(question: str, choices=None,
                             multi_select: bool = False) -> str:
    """Headless clarify: no user at the console, so pick and continue.

    Mirrors the vendored one-shot callback — a worker turn must never stall on
    interactive input.
    """
    if choices:
        what = "subset" if multi_select else "option"
        return (f"[headless worker: no user available. Pick the best {what} "
                f"from {choices} using your own judgment and continue.]")
    return ("[headless worker: no user available. Make the most reasonable "
            "assumption you can and continue.]")


def run_session(cfg: Any, task_text: str, *, session: str,
                execute_tool: Optional[Callable[[str, Dict[str, Any]],
                                                Any]] = None,
                max_steps: int = 4,
                timeout_s: Optional[float] = None,
                estop_engaged: Optional[Callable[[], bool]] = None,
                cancelled: Optional[Callable[[], bool]] = None,
                progress_sink: Optional[Callable[..., None]] = None,
                model: Optional[str] = None,
                capture_tool_evidence: bool = False
                ) -> Dict[str, Any]:
    """Run a bounded multi-step worker session natively.

    Prefers the vendored tool-capable ``AIAgent`` (the terminal /chat agent:
    full tool schema — skills, plugins, MCP) so a /qubit-chat build turn runs
    real tools, per docs/DECISIONS.md #26. When the vendored runtime is not
    importable it falls back to the planner path: plan once, and when the
    planner yields a tool proposal and an ``execute_tool`` backend is provided,
    run exactly that tool through the caller's broker path and summarize the
    observation with the model. Every step honors the emergency stop and the
    caller's cancellation flag; sensitive tool work stays behind the caller's
    own approval pipeline (this function never confirms anything itself).

    Session continuity: the session id is mapped through
    :func:`resolve_session_id` (an empty/voice-default alias converges on the
    canonical conversation, an explicit id is kept verbatim), the prior
    transcript is folded into the prompt through the canonical store and
    :mod:`voicebridge.context_policy`, and both turns are persisted back to
    that same store. A voice/PTT turn therefore continues a ``/qubit-chat``
    conversation and vice versa.
    """
    check = estop_engaged or (lambda: False)
    stop = cancelled or (lambda: False)
    budget = timeout_s or DEFAULT_TIMEOUT_S
    deadline = time.monotonic() + timeout_s if timeout_s is not None else None
    clean = (task_text or "").strip()[:MAX_TEXT_CHARS]
    # Canonical session id: an empty/voice-default alias maps to the one
    # canonical conversation; an explicit id is preserved exactly.
    sid = resolve_session_id(cfg, session)
    # Honor the session's persisted reasoning preference (the /qubit-chat
    # selector): a voice/PTT/worker turn must apply the same output budget the
    # text turn does. Unreadable/invalid preference degrades to None so a
    # corrupt value can never brick a voice turn (per-request callers still win
    # on agent.turn).
    try:
        from .chat_transport import session_reasoning

        reasoning = session_reasoning(cfg, sid)
    except Exception:  # noqa: BLE001 - preference is advisory
        reasoning = None
    if not clean:
        return {"state": "FAILED", "code": "MALFORMED",
                "detail": "session needs non-empty task text",
                "session": sid}
    if check():
        raise AgentDenied("EMERGENCY_STOP",
                          "emergency stop latched; session refused")
    if not _agent_enabled(cfg):
        raise AgentDenied("AGENT_DISABLED",
                          "agent sessions are off (agent.enabled=false)")
    # Single session/store authority (voice contract section 3): a voice /
    # orchestrator worker turn reads and writes the SAME canonical transcript
    # ``/qubit-chat``/terminal/CLI use, so the same session id is continuous
    # across surfaces. Both reads and writes are additive and non-fatal: a
    # store failure is audited and the session still returns its typed result.
    store = _canonical_session_store(cfg)
    prior_context, context_meta = _session_context(store, sid, cfg, clean)
    _persist_session_turn(store, sid, "user", clean,
                          model=_model(cfg) or None)
    started = time.monotonic()
    # Owner directive docs/DECISIONS.md #26: a /qubit-chat agent_task turn must
    # run the SAME tool-capable agent the terminal /chat path uses, not a
    # planner shim. The vendored AIAgent sends the full tool schema (skills,
    # plugins, MCP) and actually calls tools; the planner below is the
    # fallback for environments without the vendored runtime.
    # Model selection: the caller may pass the session's pin explicitly
    # (``launch_task(model=...)``); otherwise read it from the session store so
    # a voice/orchestrator turn on a pinned ``/qubit-chat`` session runs the
    # same model the panel shows. A missing/unreadable store leaves it ``None``
    # and the worker keeps its default resolution.
    if not (model or "").strip():
        try:
            from .chat_transport import _pinned_session_model

            model = _pinned_session_model(cfg, sid)
        except Exception:  # noqa: BLE001 - a preference, never fatal
            model = None
    vendored = _run_vendored_session(cfg, clean, sid, check=check,
                                     store=store, reasoning=reasoning,
                                     progress_sink=progress_sink,
                                     session_model=model, deadline=deadline,
                                     capture_tool_evidence=capture_tool_evidence)
    if vendored is not None:
        vendored.setdefault("session_id", sid)
        return vendored
    steps = 0
    tool_used = ""
    observation = ""
    try:
        from .planner import plan as _plan

        proposal = _plan(clean, cfg=cfg)
    except Exception as exc:
        _audit("session_plan_error", session=sid,
               error=str(exc)[:160])
        proposal = None
    if deadline is not None and time.monotonic() >= deadline:
        return _worker_timeout(sid)
    if proposal is not None and execute_tool is not None \
            and not check() and not stop():
        steps += 1
        tool_used = str(proposal.tool)
        try:
            raw = execute_tool(proposal.tool, dict(proposal.arguments))
            observation = _redact(
                raw if isinstance(raw, str) else str(raw))[:4000]
        except Exception as exc:
            observation = f"tool {tool_used} failed: {exc}"[:500]
            _audit("session_tool_error", session=sid, tool=tool_used,
                   error=str(exc)[:160])
    if check():
        raise AgentDenied("EMERGENCY_STOP",
                          "emergency stop latched mid-session")
    if stop():
        return {"state": "CANCELLED", "code": "CANCELLED",
                "detail": "session cancelled", "session": sid,
                "steps": steps, "tool_used": tool_used}
    # Fold bounded prior context from the canonical transcript so a voice/PTT
    # turn continues the same conversation a ``/qubit-chat`` turn wrote.
    prompt = clean
    if prior_context:
        prompt = f"Recent conversation:\n{prior_context}\n\nUser: {clean}"
    if observation:
        prompt = (f"{prompt}\n\n---\nTool `{tool_used}` returned:\n"
                  f"{observation}\n---\nSummarize what was done directly "
                  "and concisely.")
    try:
        from .providers import gateway as _gateway

        remaining = budget if deadline is None else deadline - time.monotonic()
        if remaining <= 0:
            return _worker_timeout(sid)
        res = _gateway.run_role(
            prompt, cfg, role="chat", model=_model(cfg),
            max_tokens=1024, timeout_s=min(remaining, 300.0),
            local_mode="chat", should_stop=check, reasoning=reasoning)
    except Exception as exc:  # noqa: BLE001 - typed, redacted
        if deadline is not None and time.monotonic() >= deadline:
            return _worker_timeout(sid)
        too_long = _is_prompt_too_long(exc)
        if too_long is not None:
            _RECOGNISED_PROMPT_LIMIT.update(
                {"limit": too_long.get("limit"),
                 "unit": too_long.get("unit"), "session": sid})
            return _prompt_too_long_outcome(
                session=sid, limit=too_long.get("limit"),
                unit=str(too_long.get("unit") or "chars"),
                detail=str(too_long.get("detail") or ""),
                prompt_chars=len(prompt),
                ceiling_chars=_prompt_ceiling_chars(cfg))
        return {"state": "FAILED", "code": "MODEL_ERROR",
                "detail": _redact(str(exc))[:300], "session": sid,
                "steps": steps, "tool_used": tool_used}
    if deadline is not None and time.monotonic() >= deadline:
        return _worker_timeout(sid)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    if not res.ok:
        if res.code in ("MODEL_UNAVAILABLE", "EMPTY_EMBEDDING") or (
                res.code == "PROVIDER_OUTAGE"
                and not str(res.message or "").strip()):
            return {"state": "FAILED", "code": "MODEL_UNAVAILABLE",
                    "detail": "local model returned no text; nothing was "
                              "fabricated",
                    "session": sid, "steps": steps,
                    "tool_used": tool_used, "elapsed_ms": elapsed_ms}
        return {"state": "FAILED", "code": "MODEL_ERROR",
                "detail": _redact(res.message or "model provider refused")[:300],
                "session": sid, "steps": steps,
                "tool_used": tool_used, "elapsed_ms": elapsed_ms}
    reply = str(res.text or "")
    if not reply.strip():
        return {"state": "FAILED", "code": "MODEL_UNAVAILABLE",
                "detail": "local model returned no text; nothing was "
                          "fabricated",
                "session": sid, "steps": steps, "tool_used": tool_used,
                "elapsed_ms": elapsed_ms}
    _audit("session", session=sid, steps=steps, tool=tool_used,
           elapsed_ms=elapsed_ms)
    from .textutil import sanitize

    reply_out = _redact(sanitize(reply.strip()))
    _persist_session_turn(store, sid, "assistant", reply_out,
                          model=_model(cfg) or None)
    receipt = _provider_receipt(res, runtime="qubit-native",
                               path="voicebridge.agent.run_session")
    receipt.setdefault("session_id", sid)
    if context_meta:
        receipt["context"] = dict(context_meta)
    return {"state": "OK", "reply": reply_out,
            "session": sid, "session_id": sid, "steps": steps,
            "tool_used": tool_used,
            "elapsed_ms": elapsed_ms,
            "receipt": receipt}


def run_agent_turn(cfg: Any, text: str, *, session: str,
                   quick: bool = False,
                   quick_image: str | list[str] | None = None,
                   on_thought: Optional[Callable[[str], None]] = None,
                   reasoning: Optional[str] = None,
                   estop_engaged: Optional[Callable[[], bool]] = None,
                   event_sink: Optional[Callable[[str, dict], None]] = None,
                   progress_sink: Optional[Callable[..., None]] = None,
                   stream_delta: Optional[Callable[[Optional[str]], None]] = None,
                   model: Optional[str] = None,
                   provider: Optional[str] = None,
                   resume_history: bool = False,
                   cancel: Optional[Event] = None,
                   ) -> "Optional[Dict[str, Any]]":
    """Run one general turn through the tool-capable vendored agent.

    Owner directive docs/DECISIONS.md #26: a ``/qubit-chat`` turn that falls
    through to the model must run the SAME ``run_agent.AIAgent`` the ``/chat``
    terminal drives — the model receives the full tool schema (skills, plugins,
    MCP) and can call tools — never a bare ``providers.gateway`` text call.
    This is the seam :mod:`voicebridge.chat_transport` uses for general turns;
    the deterministic fast paths (slash/facts/affirmatives/local/registry/web/
    build task) keep their own branches and never reach here.

    Returns the ``run_session``-shaped outcome (``state``/``reply``/``code``/
    ``receipt``) on a real run, or ``None`` when no tool-capable vendored
    runtime/model is available (no vendored import, no configured model) so the
    caller can fall back to the legacy model path verbatim. The user row and
    the assistant reply are persisted here via the vendored ``persist_user``
    hook; the caller owns neither when this returns a dict.

    The agent's own broker/policy/confirmation/e-stop chain governs each tool
    (the terminal path's authority), so sensitive tools stay confirm-gated
    exactly as in /chat; ``estop_engaged`` is honored before and after the run.
    """
    check = estop_engaged or (lambda: False)
    if check():
        raise AgentDenied("EMERGENCY_STOP",
                          "emergency stop latched; agent turn refused")
    if not _agent_enabled(cfg):
        raise AgentDenied("AGENT_DISABLED",
                          "agent turns are off (agent.enabled=false)")
    clean = (text or "").strip()[:MAX_TEXT_CHARS]
    if not clean:
        return None
    sid = resolve_session_id(cfg, session)
    if reasoning is None:
        try:
            from .chat_transport import session_reasoning

            reasoning = session_reasoning(cfg, sid)
        except Exception:  # noqa: BLE001 - preference is advisory
            reasoning = None
    store = _canonical_session_store(cfg)
    # The session's stored model is the operator's explicit pick for THIS
    # conversation (the ``/qubit-chat`` panel write). Pass it through so the
    # worker actually runs the pinned model instead of the global default.
    session_model: Optional[str] = None
    pinned_provider = None
    try:
        from .chat_transport import _session_pick

        session_model, pinned_provider = _session_pick(cfg, sid)
    except Exception:  # noqa: BLE001 - a preference, never fatal
        session_model = None
    # A caller-supplied model (an Office seat's own provider/model pick) is the
    # most specific request there is, so it outranks the session pin. The pin
    # is a preference for a conversation; the arguments select the turn's route.
    model_arg = str(model or "").strip()
    provider_arg = str(provider or "").strip().lower() if model_arg else ""
    if model_arg:
        session_model = model_arg
    result = _run_vendored_session(cfg, clean, sid, check=check, store=store,
                                 reasoning=reasoning, quick=quick, quick_image=quick_image, persist_user=True, on_thought=on_thought,
                                 event_sink=event_sink,
                                 progress_sink=progress_sink,
                                 stream_delta=stream_delta,
                                 session_model=session_model,
                                 session_provider=(provider_arg or None) if model_arg else pinned_provider,
                                 resume_history=resume_history, cancel=cancel)
    if result is None and pinned_provider and not model_arg:
        return {"state": "FAILED", "code": "MODEL_UNAVAILABLE",
                "detail": "Could not start the selected provider. Check its credentials or switch models."}
    return result


def refuse_estop() -> Dict[str, Any]:
    """Typed refusal while the emergency stop is latched."""
    return {"state": "ESTOP", "code": "AGENT_ESTOP",
            "detail": "emergency stop latched; reset it before running "
                      "agent turns",
            "owner": "qubit-policy",
            "rollback": "nothing started; nothing to roll back"}
