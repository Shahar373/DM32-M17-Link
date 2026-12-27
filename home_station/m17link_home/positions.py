# SPDX-License-Identifier: MIT
"""Positions between the receiver worker and the station when storing is off (docs/fp31/LOCATION_POLICY.md, S8-22).

The two are different processes, and the worker's session log is on disk. With storing off the log says that a report came, without its
coordinates; the position itself goes through the heartbeat file, and only when that file is in memory (/run on the Raspberry Pi). On any
other file system the position is not passed on at all: nothing on disk comes first."""
from __future__ import annotations

import os
import re
import time

from m17link.location_policy import LocationPolicy, load, withhold

KEEP = 50


def policy(cfg) -> LocationPolicy:
    """The switches of this station. Until a person decided: positions are shown if [integrations] station_map was switched on, as before."""
    return load(cfg.station.data_dir, LocationPolicy(local_display=cfg.integrations.station_map is True))


def in_memory(path: str, mounts: str = "/proc/self/mounts") -> bool:
    """Is this folder on a file system that lives in memory only? Unknown is no."""
    try:
        with open(mounts, encoding="utf-8") as f:
            rows = [ln.split()[1:3] for ln in f]
    except (OSError, ValueError):
        return False
    path, best = os.path.realpath(path) + "/", ("", "")
    for where, kind in rows:
        where = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), where).rstrip("/") + "/"
        if path.startswith(where) and len(where) >= len(best[0]):
            best = (where, kind)
    return best[1] in ("tmpfs", "ramfs")


class Gate:
    """Between a receiver and its session log."""

    def __init__(self, cfg):
        self.cfg, self.live = cfg, []

    def wrap(self, log):
        write = log.event

        def event(name, **kw):
            log.store_positions = keep = policy(self.cfg).store_history        # this station's switch decides, not the log's
            if name == "LOCATION" and not keep:
                self.live = [*self.live[1 - KEEP:], {"t": round(time.time(), 3), "session": log.id, "event": name, **kw}]
                kw = withhold(kw)
            return write(name, **kw)
        log.event = event
        return log

    def for_heartbeat(self) -> dict:
        folder = os.path.dirname(self.cfg.status_file())
        if not self.live:
            return {}
        return {"live_locations": self.live} if in_memory(folder) else {"live_locations_refused": f"{folder} is not in memory"}
