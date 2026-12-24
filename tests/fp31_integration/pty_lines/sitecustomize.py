# SPDX-License-Identifier: MIT
"""Loaded by the test's child processes only: a pseudo-terminal has no DTR and RTS lines, so setting them is not an error there.
Nothing else of pyserial changes: the port is opened, configured, read and written as a real one."""
import errno

try:
    from serial import serialposix
except ImportError:
    serialposix = None


def _quiet(f):
    def g(self):
        try:
            f(self)
        except OSError as e:
            if e.errno != errno.ENOTTY or not str(self.port).startswith("/dev/pts/"):
                raise
    return g


if serialposix:
    for _n in ("_update_dtr_state", "_update_rts_state"):
        setattr(serialposix.Serial, _n, _quiet(getattr(serialposix.Serial, _n)))
