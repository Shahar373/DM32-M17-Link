# SPDX-License-Identifier: MIT
"""Device ownership: one process per physical receiver or serial port.

A lock is an flock() on <run_dir>/m17link-<key>.lock holding "<pid> <owner>". The kernel releases it when the owner
dies (even on SIGKILL or a power cut), so a stale file never blocks a restart. The gateway's serial lock
(gateway/m17link_gateway/radio.py) uses the same naming, m17link-<basename of the port>.lock, so the discovery
command can name the owner of a DM32 port too.
"""
from __future__ import annotations

import fcntl
import os
import re


class DeviceBusy(RuntimeError):
    pass


def key_for(source: str, *, host: str = "", port: int = 0, args: str = "", serial: str = "", name: str = "") -> str:
    """A stable key for the physical receiver a configuration would open."""
    if source == "sdrconnect":
        k = f"sdrconnect-{host or '127.0.0.1'}-{port or 5454}"
        if serial or name:
            k += f"-{serial or name}"
    elif source in ("soapy", "pluto"):
        k = f"soapy-{args or source}"
    elif source.startswith("/dev/"):
        k = os.path.basename(os.path.realpath(source))
    else:
        k = source
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", k)[:80]


def lock_path(run_dir: str, key: str) -> str:
    return os.path.join(run_dir, f"m17link-{key}.lock")


class DeviceLock:
    def __init__(self, run_dir: str, key: str, owner: str):
        self.path = lock_path(run_dir, key)
        self.key, self.owner = key, owner
        self.fd: int | None = None

    def acquire(self) -> "DeviceLock":
        os.makedirs(os.path.dirname(self.path), mode=0o750, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o640)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            holder = ""
            try:
                holder = os.pread(fd, 200, 0).decode(errors="replace").strip()
            except OSError:
                pass
            os.close(fd)
            raise DeviceBusy(f"{self.key} is already in use by {holder or 'another process'} ({self.path})") from None
        os.ftruncate(fd, 0)
        os.pwrite(fd, f"{os.getpid()} {self.owner}\n".encode(), 0)
        self.fd = fd
        return self

    def release(self) -> None:
        if self.fd is not None:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            finally:
                os.close(self.fd)
                self.fd = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


def holder(path: str) -> dict | None:
    """Who holds a lock file, read only: None when nobody does (the file may still exist)."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            txt = os.pread(fd, 200, 0).decode(errors="replace").strip()
            pid, _, owner = txt.partition(" ")
            return {"pid": int(pid) if pid.isdigit() else None, "owner": owner, "path": path}
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


def held_locks(run_dirs: list[str]) -> list[dict]:
    out = []
    for d in run_dirs:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            if n.startswith("m17link-") and n.endswith(".lock"):
                h = holder(os.path.join(d, n))
                if h:
                    h["key"] = n[len("m17link-"):-len(".lock")]
                    out.append(h)
    return out
