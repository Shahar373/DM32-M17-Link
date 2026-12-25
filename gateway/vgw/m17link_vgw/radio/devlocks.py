# SPDX-License-Identifier: MIT
"""Device ownership for the vehicle gateway (KNOWN_ISSUES K17).

The repository's programs share one lock convention (m17link/devlock.py): an flock() on <dir>/m17link-<key>.lock that
names its holder. The vehicle gateway takes, before it opens a radio:

* the shared directory ($M17LINK_RUN_DIR, the unit sets /run/m17link), used by the SDR receiver and the Home Station;
* every directory in ``radio.extra_lock_dirs`` that exists. The default is the Phase 10 gateway's own lock directory
  (/var/lib/m17link-gateway/run: Phase 10 locks its serial port there, not in /run/m17link), so the two gateways
  installed side by side cannot open the same DM32 serial port. Only a directory that certainly does not exist is
  skipped (Phase 10 not installed); one that we cannot look into or write is reported, not skipped.

The DM32 serial transport (reused from Phase 10) already locks its port in the shared directory itself, so for the
DM32 only the extra directories are taken here (two flocks on one file from one process would block each other).

The kernel releases a lock when its holder dies, so a stale file never blocks a restart.
"""
from __future__ import annotations

import logging
import os
from urllib.parse import urlparse

from ..config import Config

PHASE10_LOCK_DIR = "/var/lib/m17link-gateway/run"
log = logging.getLogger("m17link_vgw")
_reported: set[str] = set()                 # absent folders already logged: wanted() is asked again and again


def shared_dir(cfg: Config) -> str:
    try:
        from m17link.devlock import default_run_dir
    except ImportError:  # pragma: no cover - the SDK is always installed with the gateway
        return os.environ.get("M17LINK_RUN_DIR") or os.path.join(cfg.gateway.data_dir, "run")
    return default_run_dir()


def _pluto_key(uri: str) -> str:
    from m17link.devlock import key_for
    return key_for("pluto", args=uri or "pluto")


def _rx_key(cfg: Config, monitor: bool = False) -> str | None:
    from m17link.devlock import key_for
    s = cfg.radio.rsp1b if cfg.radio.backend == "rsp1b" or monitor else cfg.radio.split_sdr
    if s.rx_source == "sdrconnect":
        u = urlparse(s.rx_args if "://" in s.rx_args else f"ws://{s.rx_args or '127.0.0.1:5454'}")
        return key_for("sdrconnect", host=u.hostname or "127.0.0.1", port=u.port or 5454)
    if s.rx_source == "soapy":
        return key_for("soapy", args=s.rx_args)
    return None                                       # file / synthetic: no device


def wanted(cfg: Config, monitor: bool = False) -> list[tuple[str, str]]:
    """(directory, key) pairs the configured backend must hold before it opens anything."""
    from m17link.devlock import key_for
    from m17link.portlock import present
    r = cfg.radio
    extra = [d for d in r.extra_lock_dirs if d and present(d)]
    for d in r.extra_lock_dirs:
        if d and d not in extra and d not in _reported:
            _reported.add(d)
            log.warning("lock folder %s does not exist, so the port is not locked there", d)
    if r.backend == "dm32" and not monitor:
        return [(d, key_for(r.dm32.port)) for d in extra
                if os.path.realpath(d) != os.path.realpath(r.dm32.lock_dir or shared_dir(cfg))]
    keys: list[str] = []
    if r.backend == "pluto":
        keys = [_pluto_key(r.pluto.uri)]
    elif r.backend == "split_sdr":
        keys = [k for k in (_rx_key(cfg), _pluto_key(r.pluto.uri)) if k]
    elif r.backend == "rsp1b" or monitor:
        keys = [k for k in (_rx_key(cfg, monitor),) if k]      # the same key as `m17link_sdr run`: never both at once
    dirs = [shared_dir(cfg)] + [d for d in extra if os.path.realpath(d) != os.path.realpath(shared_dir(cfg))]
    return [(d, k) for d in dirs for k in keys]


class Claim:
    """All locks or none: ``take()`` returns "" on success or the reason (the holder) on failure."""

    def __init__(self, cfg: Config, owner: str = "m17link-vgw", monitor: bool = False):
        self.cfg, self.owner, self.monitor = cfg, owner, monitor
        self.held: list = []

    def take(self) -> str:
        from m17link.devlock import DeviceBusy, DeviceLock
        if self.held:
            return ""
        for d, k in wanted(self.cfg, self.monitor):
            try:
                self.held.append(DeviceLock(d, k, self.owner).acquire())
            except (DeviceBusy, OSError) as e:
                self.release()
                return str(e)
        return ""

    def release(self) -> None:
        held, self.held = self.held, []
        for lk in held:
            try:
                lk.release()
            except OSError:
                pass

    def to_dict(self) -> dict:
        return {"held": [lk.path for lk in self.held]}
