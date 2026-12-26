# SPDX-License-Identifier: MIT
"""Serial port leases, contract ``fp31.lease`` v1 (docs/fp31/SHARED_CONTRACTS.md, C3).

The truth about who has a port is the :class:`m17link.devlock.DeviceLock` file lock. This module adds the sidecar
``m17link-<key>.lease.json`` that describes the holder (information only, it may be stale) and :func:`hold_port`, the way
a program that is not the gateway (updater, CPS, Studio, a diagnostic tool) takes a port: lock first, open afterwards.

A lease is never stolen, and no timeout lets a second program open a held port. To take the radio from a running gateway,
ask it first (``POST /api/v1/radio/lease/release``), then use :func:`hold_port` with the ``lock_dir``, ``extra_lock_dirs`` and ``generation``
that it answered, and call ``POST /api/v1/radio/lease/resume`` when the port has been released again.
"""
from __future__ import annotations

import contextlib
import json
import os
import time

from .devlock import default_run_dir, key_for
from .portlock import LockUnavailable, known_dirs, lock, present

SCHEMA, VERSION = "fp31.lease", 1
OWNERS = ("gateway", "updater", "cps", "studio", "diagnostics", "manual")


def sidecar_path(run_dir: str, key: str) -> str:
    return os.path.join(run_dir, f"m17link-{key}.lease.json")


def write_sidecar(run_dir: str, key: str, owner: str, purpose: str, *, yieldable: bool = False, generation: int = 0) -> None:
    """Describe the holder. Call it only while holding the lock. A failure to write is not an error: the lock is what counts."""
    if owner not in OWNERS:
        raise ValueError(f"unknown lease owner {owner!r}")
    d = {"schema": SCHEMA, "version": VERSION, "key": key, "owner": owner, "pid": os.getpid(),
         "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "purpose": str(purpose)[:100],
         "yieldable": bool(yieldable), "generation": int(generation)}
    path = sidecar_path(run_dir, key)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def read_sidecar(run_dir: str, key: str) -> dict | None:
    """The description, or None when there is none, it cannot be read, or it is of a newer major version."""
    try:
        with open(sidecar_path(run_dir, key), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("schema") != SCHEMA or not isinstance(d.get("version"), int) or d["version"] > VERSION:
        return None
    return d


def remove_sidecar(run_dir: str, key: str) -> None:
    with contextlib.suppress(OSError):
        os.remove(sidecar_path(run_dir, key))


@contextlib.contextmanager
def hold_port(port: str, owner: str, purpose: str, *, run_dir: str | None = None, generation: int = 0, wait_s: float = 2.0,
              yieldable: bool = False, extra_lock_dirs: "tuple[str, ...] | list[str]" = ()):
    """Lock ``port`` for ``owner`` for the length of the block (open the port inside it and close it before leaving).

    ``run_dir`` and ``extra_lock_dirs``: for a managed hand-over, exactly what the gateway answered, unfiltered. Without
    ``run_dir`` the port is locked in every known directory (m17link.portlock). All locks or none: a required directory
    that is missing, closed to us or held is an error, never skipped.

    Yields the first lock; its ``fds`` are the descriptors of all of them, for ``subprocess``'s ``pass_fds``: should
    this process be killed, the locks stay as long as such a client lives. Leaving the block releases them for it too.

    Raises :class:`m17link.devlock.DeviceBusy`, naming the holder, when another program has it. ``wait_s`` covers the
    moment in which a gateway looks at the lock. The kernel releases the lock if the process dies."""
    if owner not in OWNERS:
        raise ValueError(f"unknown lease owner {owner!r}")
    if any(not d for d in extra_lock_dirs):
        raise LockUnavailable("an empty lock directory was named")
    directory = run_dir or default_run_dir()
    # no run_dir: nobody manages this hand-over, so every gateway's directory on this computer is locked too
    named = list(extra_lock_dirs) if run_dir else [*(d for d in known_dirs() if d != directory), *extra_lock_dirs]
    # a directory that a gateway named is that gateway's: one that is not there is not created and locked in as if it were
    others = [d for d in extra_lock_dirs if os.path.realpath(d) != os.path.realpath(directory)]
    missing = [d for d in ([directory] if generation else []) + others if not present(d)]
    if missing:
        raise LockUnavailable(f"a required lock directory does not exist: {', '.join(missing)}")
    key = key_for(port)
    name = f"m17link-{owner}"
    held = [lock(directory, key, name, wait_s)]
    try:
        seen = {os.path.realpath(directory)}                # two locks on one file from one process would refuse each other
        for d in named:
            if os.path.realpath(d) not in seen:
                seen.add(os.path.realpath(d))
                held.append(lock(d, key, name, wait_s))
        write_sidecar(directory, key, owner, purpose, yieldable=yieldable, generation=generation)
        # every lock's descriptor: a client process started with pass_fds=lock.fds keeps them all while it lives
        held[0].fds = tuple(x.fd for x in held)
        yield held[0]
    finally:
        remove_sidecar(directory, key)
        for x in reversed(held):
            with contextlib.suppress(OSError):
                x.release()
