# SPDX-License-Identifier: MIT
"""SIMULATION (a pty). A close that fails keeps the lock, also when close is called again (S8-35)."""
from __future__ import annotations

import os

import pytest

serial = pytest.importorskip("serial")
from m17link import devlock, portlock  # noqa: E402
from m17link.transport import SerialTransport, TransportError  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "posix", reason="a pty and flock")


@pytest.fixture
def cable():
    import pty
    import tty
    m, s = pty.openpty()
    tty.setraw(s)
    yield os.ttyname(s)
    os.close(m)
    os.close(s)


def make(kind, port, folder):
    if kind == "sdk":
        return SerialTransport(port)
    from m17link_gateway.radio import ExclusiveSerialTransport
    return ExclusiveSerialTransport(port, lock_dir=str(folder))


@pytest.mark.parametrize("kind", ["sdk", "gateway"])
def test_the_lock_stays_while_the_port_may_be_open(kind, cable, tmp_path, monkeypatch):
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", ())
    t = make(kind, cable, tmp_path)
    t.open()
    path = devlock.lock_path(str(tmp_path), portlock.port_key(cable))
    real = serial.Serial.close

    def fails(self):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(serial.Serial, "close", fails)
    for _ in range(3):
        with pytest.raises(OSError):
            t.close()
        assert devlock.holder(path), "the lock was given away while the port may be open"
    with pytest.raises(TransportError):
        t.open()                                  # not a second port over the one that did not close
    monkeypatch.setattr(serial.Serial, "close", real)
    t.close()                                     # a close that works releases
    assert devlock.holder(path) is None
    t.open()
    t.close()


@pytest.mark.parametrize("kind", ["sdk", "gateway"])
def test_a_close_that_failed_but_gave_the_number_back_is_not_repeated(kind, cable, tmp_path, monkeypatch):
    """Linux gives the descriptor back even when close() reports an error: the number may be another file's by then.
    (The kept case, a port that really stayed open, is the test above.)"""
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", ())
    t = make(kind, cable, tmp_path)
    t.open()
    path = devlock.lock_path(str(tmp_path), portlock.port_key(cable))
    number, real, other = t._s.fd, os.close, []

    def closes_and_complains(fd):
        real(fd)
        if fd == number and not other:
            other.append(os.open(str(tmp_path / "another"), os.O_CREAT | os.O_RDWR))
            raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "close", closes_and_complains)
    t.close()
    t.close()
    monkeypatch.setattr(os, "close", real)
    assert other == [number], "the test did not get the same number again"
    os.fstat(number)                                  # the other file is still open
    assert devlock.holder(path) is None               # and the port, which is closed, is free
    t.open()
    t.close()
    os.close(number)
