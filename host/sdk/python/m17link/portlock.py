# SPDX-License-Identifier: MIT
"""Which lock directories a serial port is locked in, and this process's hold on them (contract C3, fp31.lease).

Programs on one computer may use different lock directories: the gateway service locks in /run/m17link, the Phase 10
gateway in its own, and a user who cannot write /run in a temporary folder. A program that no gateway manages therefore
locks in **all** of them. A directory that is there, or may be there, and in which we cannot lock counts as held. Only one
that certainly does not exist is left out: nothing on this computer uses it."""
from __future__ import annotations

import os
import re
import threading

from .devlock import DeviceBusy, DeviceLock, default_run_dir, holder, key_for, lock_path

GATEWAY_LOCK_DIRS = ("/run/m17link", "/var/lib/m17link-gateway/run")


class LockUnavailable(DeviceBusy):
    """A lock that is required cannot be had, for whatever reason."""


def present(directory: str) -> bool:
    """False only when the directory certainly does not exist. "May not look" is not "not there", and neither is a
    broken link on the way to it: somebody meant a directory there, and where it points may be only not mounted."""
    try:
        os.stat(directory)
    except FileNotFoundError:
        return _broken_link_on_the_way(directory)
    except OSError:
        return True
    return True


def _broken_link_on_the_way(directory: str) -> bool:
    p = os.path.abspath(directory)
    while True:
        if os.path.lexists(p):              # the deepest part that is there: a link here leads nowhere, or stat() had passed
            return os.path.islink(p)
        up = os.path.dirname(p)
        if up == p:
            return False
        p = up


def lock(directory: str, key: str, owner: str, wait_s: float = 0.0) -> DeviceLock:
    """DeviceLock, with every failure as LockUnavailable."""
    try:
        return DeviceLock(directory, key, owner).acquire(wait_s=wait_s)
    except DeviceBusy as e:
        raise LockUnavailable(str(e)) from None
    except OSError as e:
        raise LockUnavailable(f"cannot lock {key} in {directory}, so it counts as in use: {e}") from None


def known_dirs() -> list[str]:
    """This program's default directory and every gateway's directory that may exist here."""
    found = [default_run_dir()]
    if os.name == "posix":
        found += [d for d in GATEWAY_LOCK_DIRS if present(d)]
    out: dict[str, str] = {}
    for d in found:
        out.setdefault(os.path.realpath(d), d)          # one directory once: two locks on one file refuse each other
    return list(out.values())


def port_key(port: str) -> str:
    """``com5`` and ``\\\\.\\COM5`` are the cable ``COM5``."""
    m = re.fullmatch(r"(?:\\\\\.\\)?(com\d+)", str(port).strip(), re.IGNORECASE)
    return key_for(m.group(1).upper() if m else str(port).strip())


_mutex = threading.Lock()
_mine: dict[str, list] = {}           # lock file -> [DeviceLock, how many open ports of this process use it]


def take_port(port: str, owner: str = "m17link-sdk") -> list[str]:
    """Lock ``port`` in every known directory, all or none, before it is opened. -> what to give to :func:`give_port`.

    A lock that this process holds already (hold_port, a CPS lease, a diagnostic tool) is not taken a second time: the
    rule is one *process* per port. Raises LockUnavailable."""
    key, taken = port_key(port), []
    with _mutex:
        try:
            for d in known_dirs():
                path = os.path.realpath(lock_path(d, key))
                if path in _mine and _mine[path][0].fd is not None:
                    _mine[path][1] += 1
                    taken.append(path)
                    continue
                try:
                    _mine[path] = [lock(d, key, owner), 1]
                    taken.append(path)
                except LockUnavailable:
                    if (holder(path) or {}).get("pid") != os.getpid():
                        raise
        except BaseException:
            _give(taken)
            raise
    return taken


def give_port(taken: list[str]) -> None:
    with _mutex:
        _give(taken)


def _give(taken: list[str]) -> None:
    for path in reversed(taken):
        entry = _mine.get(path)
        if entry is None:
            continue
        entry[1] -= 1
        if entry[1] <= 0:
            del _mine[path]
            entry[0].release()
