"""Bind a runtime scope and the profile state derived from it.

The value types and the state slot live in ``qubit_scope`` (stdlib-only). This module is the one
place that turns a scope into profile state: the ``QUBIT_HOME`` override, the secret scope and
the terminal policy, installed as ONE change to the scope state so they cannot describe different
profiles. Code that needs another profile's state uses :func:`bind_profile_scope`, not the legacy
setters (``set_qubit_home_override``, ``set_secret_scope``, ``install_profile_terminal_scope``).
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional

from qubit_scope import (
    LOCAL_OWNER,
    LOCAL_TENANT,
    BoundSecrets,
    Fence,
    Scope,
    ScopeSwitchRefused,
    StateToken,
    TurnScope,
    carry,
    current_scope,
    current_state,
    push_state,
)
from qubit_cli.profile_env import is_process_home

__all__ = [
    "bind_profile_scope", "bind_state", "bind_terminal_policy", "bind_turn", "carry",
    "claim_fence", "legacy_switch", "owns_bound_scope", "scope_for_profile",
]


def _same_home(a: str | Path, b: str | Path) -> bool:
    from qubit_constants import qubit_home_key
    return qubit_home_key(a) == qubit_home_key(b)


def _identity(scope: Scope) -> tuple[Any, ...]:
    return scope.tenant, scope.agent, scope.actor, scope.owner, scope.can_administer


def _refuse_inside_hosted(what: str, *, unless: Scope | None = None) -> None:
    """Refuse inside a hosted scope, unless *unless* is the same tenant, agent, actor, owner and
    administration right (a turn of it): a hosted activity cannot change whom it acts for or what
    it may do."""
    current = current_scope()
    if current is None or current.is_local:
        return
    if unless is not None and _identity(unless) == _identity(current):
        return
    raise ScopeSwitchRefused(
        f"{what} inside a hosted scope (tenant={current.tenant!r}, agent={current.agent!r}); "
        "a hosted activity's agent is fixed by its signed inbound frame")


class _StateToken:
    """Undoes a bound runtime state: local contextvars plus the scope-state change."""

    __slots__ = ("_scope_token", "_locals", "_reset")

    def __init__(self, scope_token: StateToken, locals_: list[tuple[Any, Any]]) -> None:
        self._scope_token = scope_token
        self._locals = locals_
        self._reset = False

    def reset(self) -> None:
        if self._reset:
            return
        self._reset = True
        for reset, token in reversed(self._locals):
            reset(token)
        self._scope_token.reset()

    def __enter__(self) -> "_StateToken":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.reset()


def scope_for_profile(home: str | Path) -> Scope:
    """The scope a local activity for profile *home* runs under.

    Re-entering the bound profile returns the bound scope, so a turn's session, turn id and fence
    survive the nested profile binds the gateway makes inside a turn. The actor is the bound
    scope's, else the local owner (a local install has one person), and owns the agent. Raises
    :class:`~qubit_scope.ScopeSwitchRefused` inside a hosted scope."""
    _refuse_inside_hosted("a local profile bind")
    current = current_scope()
    if current is not None and _same_home(current.agent, home):
        return current
    return Scope(LOCAL_TENANT, str(home), current.actor if current is not None else LOCAL_OWNER)


def bind_state(
    scope: Scope,
    *,
    secrets: Optional[Mapping[str, str]] = None,
    hydrate_secrets: bool = True,
    stamp_home: bool = True,
    env_overlay: Optional[dict[str, str]] = None,
    home_override: bool = True,
    terminal: bool = True,
    terminal_policy: Any = None,
    defer_terminal: bool = False,
) -> _StateToken:
    """Bind *scope* and the profile state derived from its home as one change; return its token
    (``reset()`` or use it as a context manager).

    A hosted scope binds the scope with no home, secrets or terminal policy: its state lives
    behind the storage ports, not in a directory. For a local scope: the home override names the
    agent's home; the secret scope is *secrets*, or ``owner_secret_scope`` (the launch home's
    frozen env plus ``.env``, any other home's own files) with external sources hydrated first
    unless ``hydrate_secrets=False``, stamped with the home unless ``stamp_home=False``; the
    terminal policy is built from the profile's config over *env_overlay* (the refusal scope if
    it cannot be read), or *terminal_policy* when the caller already built it off the event loop.
    ``home_override=False`` / ``terminal=False`` keep that piece as currently bound.
    Every piece is computed before anything is installed, so a failure leaves nothing bound.
    """
    _refuse_inside_hosted("a bind of another scope", unless=scope)
    current = current_scope()
    if isinstance(current, TurnScope) and not current.is_local and not isinstance(scope, TurnScope):
        scope = current
    home = scope.home()
    if home is None:
        from qubit_constants import set_qubit_home_override
        from agent.secret_scope import set_secret_scope
        from tools.terminal_scope import set_terminal_scope
        local_tokens: list[tuple[Any, Any]] = [
            (set_qubit_home_override, set_qubit_home_override(None)),
            (set_secret_scope, set_secret_scope(None)),
            (set_terminal_scope, set_terminal_scope(None)),
        ]
        return _StateToken(push_state(scope=scope, home=None, secrets=None, terminal=None), local_tokens)

    from qubit_constants import get_qubit_home_override, reset_qubit_home_override, set_qubit_home_override
    from agent.secret_scope import reset_secret_scope, set_secret_scope
    from tools.terminal_scope import (
        TerminalPolicyRefusal,
        TerminalPolicyUnavailable,
        build_profile_terminal_scope,
        reset_terminal_scope,
        set_terminal_scope,
    )
    from tui_gateway.launch_profile_policy import owner_secret_scope

    target_home = Path(home)
    if secrets is None:
        home_token = set_qubit_home_override(str(target_home))
        try:
            if hydrate_secrets:
                from qubit_cli.env_loader import hydrate_profile_secret_sources
                hydrate_profile_secret_sources(target_home)
            secrets = owner_secret_scope(target_home)
        finally:
            reset_qubit_home_override(home_token)
    kept = current_state()
    bound_secrets = BoundSecrets(dict(secrets or {}), home if stamp_home else None)

    if terminal_policy is not None:
        policy = terminal_policy
    elif terminal:
        home_token = set_qubit_home_override(str(target_home))
        secret_token = set_secret_scope(bound_secrets.mapping, profile_home=bound_secrets.profile_home)
        try:
            try:
                policy = build_profile_terminal_scope(target_home, env_overlay=env_overlay)
            except TerminalPolicyUnavailable as exc:
                policy = TerminalPolicyRefusal(str(exc))
        finally:
            reset_secret_scope(secret_token)
            reset_qubit_home_override(home_token)
    else:
        policy = kept.terminal

    local_tokens: list[tuple[Any, Any]] = []
    if home_override:
        local_tokens.append((reset_qubit_home_override, set_qubit_home_override(str(target_home))))
        state_home = str(target_home)
    else:
        current_override = get_qubit_home_override()
        local_tokens.append((reset_qubit_home_override, set_qubit_home_override(current_override)))
        state_home = kept.home if kept.home is not None else current_override
    local_tokens.append((reset_secret_scope, set_secret_scope(bound_secrets.mapping, profile_home=bound_secrets.profile_home)))
    if terminal or terminal_policy is not None:
        local_tokens.append((reset_terminal_scope, set_terminal_scope(policy)))

    scope_token = push_state(scope=scope, home=state_home, secrets=bound_secrets, terminal=policy)
    return _StateToken(scope_token, local_tokens)


def _bind_whole_profile(
    scope: Scope, *, secrets: Optional[Mapping[str, str]] = None, hydrate_secrets: bool = True,
    env_overlay: Optional[dict[str, str]] = None, defer_terminal: bool = False,
) -> _StateToken:
    """Home, secrets and terminal policy for local *scope*, together. The process's own home keeps
    its launch semantics (environment over ``.env``, the frozen launch ``TERMINAL_*`` overlay,
    unstamped), so systemd / ``op run`` injection still resolves; any other home gets its own
    ``.env`` and sources only, stamped as routed. A caller's *env_overlay* replaces the default."""
    if is_process_home(Path(scope.agent)):  # the pinned launch identity, not a mirrored QUBIT_HOME
        from tui_gateway.launch_profile_policy import launch_secret_scope, launch_terminal_env
        return bind_state(scope, secrets=launch_secret_scope(Path(scope.agent)) if secrets is None else secrets,
                          stamp_home=False, env_overlay=launch_terminal_env() if env_overlay is None else env_overlay,
                          defer_terminal=defer_terminal)
    return bind_state(scope, secrets=secrets, hydrate_secrets=hydrate_secrets, env_overlay=env_overlay,
                      defer_terminal=defer_terminal)


@contextmanager
def bind_profile_scope(home: str | Path, *, hydrate_secrets: bool = True) -> Iterator[Scope]:
    """Run a body for local profile *home*: home, secrets and terminal policy bound together.

    The replacement for calling the legacy setters directly. A turn inside it is marked with
    :func:`bind_turn`. Refuses inside a hosted scope."""
    scope = scope_for_profile(home)
    with _bind_whole_profile(scope, hydrate_secrets=hydrate_secrets):
        yield scope


def claim_fence(row: Mapping[str, Any]) -> Fence:
    """The fence of a claimed ``session_admissions`` row: the owner epoch and runtime generation
    the claim stamped on it."""
    return Fence(row["owner_epoch"], row["generation"])


@contextmanager
def bind_turn(session_id: str, turn_id: str, fence: Fence) -> Iterator[Scope | None]:
    """Mark the body as one turn of the bound scope, claimed under *fence*: the scope becomes a
    :class:`~qubit_scope.TurnScope` with the same tenant, agent, actor, owner and administration
    right; nothing else changes. With no scope bound (a single-profile gateway keeps its ambient
    scope) this binds nothing."""
    current = current_scope()
    if current is None:
        yield None
        return
    turn = current.for_turn(session_id, turn_id, fence)
    with push_state(scope=turn):
        yield turn


def legacy_switch(
    home: str | Path | None, *, secrets: Optional[Mapping[str, str]] = None,
    env_overlay: Optional[dict[str, str]] = None,
) -> _StateToken | None:
    """What a legacy setter does with a scope bound. ``home=None`` means the process home.

    Returns ``None`` to pass through: no scope is bound, or the call names the bound profile.
    Otherwise, on a local install, binds the whole scope for *home* (keeping the actor) and
    returns its token; the caller's *secrets* win when it passed some, else the profile's own are
    built, not hydrated (a legacy caller that needs external sources hydrates them itself, as it
    always did). In a hosted scope it raises :class:`~qubit_scope.ScopeSwitchRefused`."""
    current = current_scope()
    if current is None:
        return None
    _refuse_inside_hosted("a legacy profile setter tried to switch profiles")
    from qubit_constants import get_process_qubit_home
    target = home if home is not None else get_process_qubit_home()
    if _same_home(current.agent, target):
        return None
    return _bind_whole_profile(Scope(LOCAL_TENANT, str(target), current.actor), secrets=secrets,
                               hydrate_secrets=False, env_overlay=env_overlay, defer_terminal=True)


def owns_bound_scope(home: str | Path | None) -> bool:
    """Whether *home* is the bound local scope's agent (a raw terminal policy's declared owner)."""
    current = current_scope()
    return current is not None and current.is_local and home is not None and _same_home(current.agent, home)


def bind_terminal_policy(policy: Mapping[str, str], *, profile_home: str | Path | None) -> _StateToken:
    """Run under *policy*, a terminal policy owned by *profile_home* (a session's frozen policy, or one
    built from a profile's config); returns its token. With no scope bound it just installs the
    policy. Inside a bound scope the policy must belong to the bound agent: anything else raises
    :class:`~qubit_scope.ScopeSwitchRefused`, since the scope's home and secrets would stay behind
    with another profile's backend. To run under another profile's policy, bind that profile."""
    current = current_scope()
    if current is not None and not owns_bound_scope(profile_home):
        raise ScopeSwitchRefused(
            f"a terminal policy inside scope (tenant={current.tenant!r}, agent={current.agent!r}) "
            f"must belong to that agent, got profile_home={profile_home!r}")
    from tools.terminal_scope import reset_terminal_scope, set_terminal_scope
    mapping = dict(policy)
    token = set_terminal_scope(mapping)
    scope_token = push_state(terminal=mapping)
    return _StateToken(scope_token, [(reset_terminal_scope, token)])
