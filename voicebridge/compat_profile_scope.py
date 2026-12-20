"""Profile home resolution and request-scoped secret/QUBIT_HOME context for compat routes.

Compat handlers run synchronously inside the dashboard listener. This module
gives the newer parity routes one place to resolve a requested ``profile`` to its
home, then run file I/O and secret reads under that profile's ``QUBIT_HOME`` and
secret scope without falling back to the launch profile's ambient environment.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional


class ProfileScopeError(Exception):
    """A typed profile-resolution refusal (400 invalid name, 404 missing profile)."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def profile_name(query: Optional[Dict[str, Any]] = None,
                 body: Optional[Dict[str, Any]] = None) -> str:
    """The requested profile string from query first, then body."""
    q = query or {}
    b = body or {}
    raw = q.get("profile")
    if raw is None or str(raw).strip() == "":
        raw = b.get("profile")
    return str(raw or "").strip()


def is_current_profile(profile: str) -> bool:
    requested = str(profile or "").strip()
    return not requested or requested.lower() == "current"


def resolve_profile_home(cfg: Any, profile: str) -> Path:
    """Resolve *profile* to its Qubit home; current/omitted -> the process home.

    Named profiles go through the vendored profile registry (same 400 invalid
    name / 404 missing profile mapping as the dashboard), optionally under
    ``cfg``'s runtime home when the listener has not published ``QUBIT_HOME``.
    """
    requested = str(profile or "").strip()
    if is_current_profile(requested):
        from qubit_constants import get_qubit_home

        return Path(get_qubit_home())
    try:
        from qubit_cli.web_server_profiles import _resolve_profile_dir
        from qubit_constants import assert_named_profile_home_live
    except Exception as exc:  # pragma: no cover - vendored runtime must import
        raise ProfileScopeError(503, "RUNTIME_UNAVAILABLE", str(exc)) from exc
    try:
        home = Path(_resolve_profile_dir(requested)).resolve()
        assert_named_profile_home_live(home)
    except Exception as exc:
        status = int(getattr(exc, "status_code", 0) or 0)
        detail = str(getattr(exc, "detail", "") or exc)
        if status in (400, 404):
            code = "PROFILE_INVALID" if status == 400 else "PROFILE_NOT_FOUND"
            raise ProfileScopeError(status, code, detail) from exc
        if isinstance(exc, FileNotFoundError):
            raise ProfileScopeError(404, "PROFILE_NOT_FOUND", detail) from exc
        raise ProfileScopeError(500, "PROFILE_LOOKUP_FAILED", detail) from exc
    return home


@contextmanager
def profile_scope(home: Path) -> Iterator[Path]:
    """Bind QUBIT_HOME and the profile's secret scope for this request."""
    from agent.secret_scope import (
        build_profile_secret_scope,
        reset_secret_scope,
        set_secret_scope,
    )
    from qubit_constants import reset_qubit_home_override, set_qubit_home_override

    home = Path(home)
    home_token = set_qubit_home_override(str(home))
    secret_token = None
    try:
        try:
            secrets = build_profile_secret_scope(home)
        except Exception:
            secrets = {}
        secret_token = set_secret_scope(secrets, profile_home=str(home))
        yield home
    finally:
        if secret_token is not None:
            reset_secret_scope(secret_token)
        reset_qubit_home_override(home_token)


def scope_for(cfg: Any, profile: str) -> tuple[Optional[ProfileScopeError], Optional[Path]]:
    """Resolve *profile*; return ``(error, home)`` for a sync handler's guard."""
    try:
        return None, resolve_profile_home(cfg, profile)
    except ProfileScopeError as exc:
        return exc, None
