# SPDX-License-Identifier: MIT
"""Per-device limits (contract C9). No firmware limit is guessed: an unknown one is `None` and not enforced.

Session 3 publishes the firmware's numbers; `load()` reads them from an `fp31.limits` JSON file, so the change is
data, not code. Capability bits are `m17link.kiss.CAP_*` positions (GET_INFO); unknown bits are ignored.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace

LIMIT_KEYS = ("channels_max", "zones_max", "zone_channels_max", "contacts_max", "talkgroups_max", "scan_lists_max",
              "scan_channels_max", "name_bytes_max")


@dataclass(frozen=True)
class DeviceLimits:
    model: str = "DM-32UV"
    channels_max: int | None = None
    zones_max: int | None = None
    zone_channels_max: int | None = None
    contacts_max: int | None = None
    talkgroups_max: int | None = None
    scan_lists_max: int | None = None
    scan_channels_max: int | None = None
    name_bytes_max: int | None = None
    source: str = "unverified"

    def unverified(self) -> list[str]:
        return [k for k in LIMIT_KEYS if getattr(self, k) is None]

    def to_dict(self) -> dict:
        return {"model": self.model, "source": self.source, **{k: getattr(self, k) for k in LIMIT_KEYS}}


DM32 = DeviceLimits()


def load(text: str, base: DeviceLimits = DM32) -> DeviceLimits:
    d = json.loads(text)
    if d.get("schema") != "fp31.limits" or d.get("version") != 1:
        raise ValueError("not an fp31.limits version 1 file")
    vals = {k: d[k] for k in LIMIT_KEYS if isinstance(d.get(k), int) and d[k] > 0}
    return replace(base, model=d.get("model", base.model), source=str(d.get("source", "file")), **vals)


# link mode -> the GET_INFO capability bits it needs (all of them)
LINK_MODE_BITS = {"m17_3200": (5,), "m17_1600": (6,), "hd_data": (16, 17), "hd_live": (18, 19)}


def missing_bits(link_mode: str, bits: set[int]) -> list[int]:
    return [b for b in LINK_MODE_BITS.get(link_mode, ()) if b not in bits]
