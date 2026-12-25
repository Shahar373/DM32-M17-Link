# SPDX-License-Identifier: MIT
"""The gateway's side of the firmware updater (FP3.1, S1).

The gateway never flashes. A separate service on the Pi owns the radio's serial port while it updates; the gateway
passes an authenticated request to it through files in one local folder and shows what it publishes. Without the
updater package installed every call answers "not installed" and nothing else in the gateway changes."""
import os

SPOOL_ENV = "M17LINK_UPDATER_SPOOL"
DEFAULT_SPOOL = "/run/m17link/update"       # on tmpfs: no request survives a reboot


class NotInstalled(RuntimeError):
    pass


def client(spool=None):
    try:
        from m17link_updater.spool import Client
    except ImportError as e:
        raise NotInstalled("the m17link_updater package is not installed") from e
    return Client(spool or os.environ.get(SPOOL_ENV) or DEFAULT_SPOOL)
