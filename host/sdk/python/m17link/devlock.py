# SPDX-License-Identifier: MIT
"""Device ownership, shared by every M17Link process (Phase 16 IR-9): one process per receiver or serial port.

A lock is an flock() on <run_dir>/m17link-<key>.lock holding "<pid> <owner>". The kernel releases it when the owner
dies (even on SIGKILL or a power cut), so a stale file never blocks a restart. The same directory, key and owner
record are used by the Home Station worker, `m17link_sdr run --lock-dir` and the gateway's serial transport, so any
of them refuses a busy device with the same message, and the Home Station's discovery can name the owner.

Keys: key_for() — sdrconnect-<host>-<port>[-<serial|name>], soapy-<args>, the basename of a /dev path (the gateway's
serial port, e.g. ttyACM0), or the source name.

Default directory: $M17LINK_RUN_DIR, else /run/m17link when it may be written or made, else <tempdir>/m17link.
On Windows (no flock) the lock is a msvcrt byte lock on the same file: the same exclusion, the same message.
Phase 16.2 (K16): the file is opened in binary mode (O_BINARY on Windows, so the owner record is not rewritten with
CR LF), and tests/sdk/test_devlock_portable.py runs the same checks on Linux and on the Windows CI runner. Windows
releases a dead process's byte locks when the system closes its handles, which can take a moment: a restarted
process may retry (acquire(wait_s=...)).
"""
from __future__ import annotations

import os
import re
import tempfile
import time

_BINARY = getattr(os, "O_BINARY", 0)   # Windows: no newline translation in the owner record

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None
    import msvcrt


SHARED_RUN_DIR = "/run/m17link"   # also used by a user who may write it (a service group), so that all meet there


def default_run_dir() -> str:
    env = os.environ.get("M17LINK_RUN_DIR")
    if env:
        return env
    if os.name == "posix" and (os.access("/run", os.W_OK)
                               or os.path.isdir(SHARED_RUN_DIR) and os.access(SHARED_RUN_DIR, os.W_OK | os.X_OK)):
        return SHARED_RUN_DIR
    return os.path.join(tempfile.gettempdir(), "m17link")


def _lock(fd: int, shared: bool = False) -> None:
    if fcntl is not None:
        fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
    else:  # pragma: no cover - Windows: lock one byte past the owner record (msvcrt has no shared lock)
        os.lseek(fd, 4096, 0)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)


def _unlock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
    else:  # pragma: no cover
        os.lseek(fd, 4096, 0)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


def _read(fd: int) -> str:
    os.lseek(fd, 0, 0)
    return os.read(fd, 200).decode(errors="replace").strip()


def _write(fd: int, text: str) -> None:
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, 0)
    os.write(fd, text.encode())


def _is_at(fd: int, path: str) -> bool:
    """Is the open file still the one at ``path``?"""
    if os.name != "posix":      # Windows: an open file cannot be deleted
        return True
    try:
        a, b = os.fstat(fd), os.stat(path)
    except OSError:
        return False
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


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
    elif source.startswith("/dev/") or (os.path.isabs(source) or os.sep in source) and os.path.exists(source):
        k = os.path.basename(os.path.realpath(source))
    else:
        k = source
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", k)[:80]


def lock_path(run_dir: str, key: str) -> str:
    return os.path.join(run_dir, f"m17link-{key}.lock")


# the locks of this process, by lock file: what "ours already" is decided from. A file's record can be stale: a new
# holder has the lock a moment before it has written its own (S8-34)
_held: "dict[str, tuple[int, DeviceLock]]" = {}


def held_here(path: str) -> bool:
    pid, lock = _held.get(os.path.realpath(path), (0, None))
    return lock is not None and pid == os.getpid() and lock.fd is not None


class DeviceLock:
    def __init__(self, run_dir: str, key: str, owner: str):
        self.path = lock_path(run_dir, key)
        self.key, self.owner = key, owner
        self.fd: int | None = None

    def acquire(self, wait_s: float = 0.0) -> "DeviceLock":
        """Take the lock or raise DeviceBusy naming the holder. ``wait_s``: keep trying this long first (a
        restart right after the previous owner died; on Windows the release is not instantaneous)."""
        os.makedirs(os.path.dirname(self.path), mode=0o750, exist_ok=True)
        end = time.monotonic() + max(0.0, wait_s)
        while True:
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | _BINARY, 0o640)
            try:
                _lock(fd)
                if not _is_at(fd, self.path):        # deleted or replaced since it was opened: a lock on nothing
                    os.close(fd)
                    continue
                break
            except OSError:
                holder = ""
                try:
                    holder = _read(fd)
                except OSError:
                    pass
                os.close(fd)
                if time.monotonic() < end:
                    time.sleep(0.1)
                    continue
                raise DeviceBusy(f"{self.key} is already in use by {holder or 'another process'} ({self.path})") \
                    from None
        _write(fd, f"{os.getpid()} {self.owner}\n")
        self.fd = fd
        _held[os.path.realpath(self.path)] = (os.getpid(), self)
        return self

    def release(self) -> None:
        if self.fd is not None:
            key = os.path.realpath(self.path)
            if _held.get(key, (0, None))[1] is self:
                del _held[key]
            try:
                _unlock(self.fd)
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
        fd = os.open(path, os.O_RDONLY | _BINARY)
    except OSError:
        return None
    try:
        try:
            _lock(fd, shared=True)
        except OSError:
            txt = _read(fd)
            pid, _, owner = txt.partition(" ")
            return {"pid": int(pid) if pid.isdigit() else None, "owner": owner, "path": path}
        _unlock(fd)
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
