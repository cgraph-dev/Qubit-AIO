"""The one way to create a profile: ``provision_profile(ProfileCreateRequest) -> ProvisionResult``.

This module carries the create lock ported from the pinned upstream profile provisioner.
"""
from __future__ import annotations

import threading
import weakref


# ``create_profile`` stages in ``profiles/.<name>.staging-<pid>``, so two in-process creates of one
# name (two terminals creating through one gateway) shared and removed each other's staging dir: the
# loser failed with a raw OSError instead of "already exists". One lock per canonical name (other
# processes have their own pid); weak values, so a name's lock lives only while a create holds it.
_CREATE_LOCKS: weakref.WeakValueDictionary[str, threading.Lock] = weakref.WeakValueDictionary()
_CREATE_LOCKS_GUARD = threading.Lock()


def _create_lock(name: str) -> threading.Lock:
    from qubit_cli.profiles import normalize_profile_name
    try:
        key = normalize_profile_name(name)
    except ValueError:
        key = ""  # create_profile refuses it before staging anything
    with _CREATE_LOCKS_GUARD:
        lock = _CREATE_LOCKS.get(key)
        if lock is None:
            lock = _CREATE_LOCKS[key] = threading.Lock()
        return lock
