# SPDX-License-Identifier: MIT
"""Per-device limits (contract C9). No firmware limit is guessed: an unknown one is `None` and not enforced.

`DM32` holds the numbers Session 3 read from the pinned firmware source (docs/fp31/s3/data/cps_limits.json,
`m17link.cps_limits` v1). They are SOURCE evidence: no radio was asked. `load()` reads that file, or an
`fp31.limits` file. Capability bits are `m17link.kiss.CAP_*` positions (GET_INFO); unknown bits are ignored.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace

LIMIT_KEYS = ("channels_max", "zones_max", "zone_channels_max", "contacts_max", "talkgroups_max", "scan_lists_max",
              "scan_channels_max", "name_bytes_max")
# the names of the same limits in Session 3's file
_CPS_KEYS = {"channels": "channels_max", "zones": "zones_max", "channels_per_zone": "zone_channels_max",
             "contacts": "contacts_max", "name_bytes": "name_bytes_max"}


@dataclass(frozen=True)
class DeviceLimits:
    model: str = "DM-32UV"
    channels_max: int | None = None
    zones_max: int | None = None
    zone_channels_max: int | None = None
    contacts_max: int | None = None          # contacts and talkgroups together: the firmware has one table
    talkgroups_max: int | None = None
    scan_lists_max: int | None = None
    scan_channels_max: int | None = None
    name_bytes_max: int | None = None
    scan_lists_supported: bool | None = None
    m17_channels_max: int | None = None      # fewer when other settings use the same 4 KB area
    freq_step_hz: int | None = None
    power_vhf: tuple = ()                    # the firmware's labels, lowest first; empty: not known
    power_uhf: tuple = ()
    utf8_names: bool = False                 # True only when a firmware stores any UTF-8 name (none does today)
    source: str = "unverified"

    def legacy_zones(self) -> "DeviceLimits":
        """A radio whose codeplug still has the older zone records (`codeplug_zone_capacity`)."""
        return replace(self, zone_channels_max=LEGACY_ZONE_CHANNELS)

    def power_labels(self, freq_hz: int) -> tuple:
        return self.power_uhf if freq_hz >= 300_000_000 else self.power_vhf

    def unverified(self) -> list[str]:
        skip = set()
        if self.scan_lists_supported is False:
            skip |= {"scan_lists_max", "scan_channels_max"}
        if self.contacts_max is not None:
            skip.add("talkgroups_max")
        return [k for k in LIMIT_KEYS if getattr(self, k) is None and k not in skip]

    def to_dict(self) -> dict:
        return {"model": self.model, "source": self.source, "scan_lists_supported": self.scan_lists_supported,
                "power_vhf": list(self.power_vhf), "power_uhf": list(self.power_uhf), "utf8_names": self.utf8_names,
                "freq_step_hz": self.freq_step_hz, "m17_channels_max": self.m17_channels_max,
                **{k: getattr(self, k) for k in LIMIT_KEYS}}


LEGACY_ZONE_CHANNELS = 16

UNKNOWN = DeviceLimits()
DM32 = DeviceLimits(channels_max=1024, zones_max=68, zone_channels_max=80,   # 16 with the older zone records
                    contacts_max=1024, name_bytes_max=16, scan_lists_supported=False, freq_step_hz=10,
                    m17_channels_max=255,
                    power_vhf=("500mW", "1W", "2.5W", "5W", "9W"), power_uhf=("500mW", "1W", "2.5W", "5W", "8W"),
                    source="firmware source, m17link-fp3-full 5ea1b0d (S3 cps_limits v1); not read from a radio")


def load(text: str, base: DeviceLimits = UNKNOWN) -> DeviceLimits:
    d = json.loads(text)
    if d.get("format") == "m17link.cps_limits" and d.get("version") == 1:
        table = d.get("limits", {})
        vals = {ours: table[theirs]["value"] for theirs, ours in _CPS_KEYS.items() if theirs in table}
        if "supported" in d.get("scan_lists", {}):
            vals["scan_lists_supported"] = bool(d["scan_lists"]["supported"])
        if "step_hz" in d.get("frequencies", {}):
            vals["freq_step_hz"] = d["frequencies"]["step_hz"]
        if "max" in d.get("m17_channel", {}):
            vals["m17_channels_max"] = int(d["m17_channel"]["max"])
        for band, key in (("vhf", "power_vhf"), ("uhf", "power_uhf")):
            if isinstance(d.get("power_levels", {}).get(band), list):
                vals[key] = tuple(str(x) for x in d["power_levels"][band])
        return replace(base, model=d.get("device", base.model), source=str(d.get("evidence", "file")), **vals)
    if d.get("schema") != "fp31.limits" or d.get("version") != 1:
        raise ValueError("not a limits file of a known format and version")
    vals = {k: d[k] for k in LIMIT_KEYS if isinstance(d.get(k), int) and d[k] > 0}
    return replace(base, model=d.get("model", base.model), source=str(d.get("source", "file")), **vals)


def storable_name(name: str, utf8: bool = False) -> bool:
    """What the CPS offers as a device name: printable ASCII. The radio's check also passes 3-byte UTF-8, but the
    images have no letters for it (S3). Hebrew UTF-8 fails the check, and enough bad records make the radio hide
    the whole codeplug."""
    if utf8:
        return all(c >= " " and not "\ud800" <= c <= "\udfff" for c in name)
    return all(" " <= c <= "~" for c in name)


# link mode -> the GET_INFO capability bits it needs (all of them)
LINK_MODE_BITS = {"m17_3200": (5,), "m17_1600": (6,), "hd_data": (16, 17), "hd_live": (18, 19)}


def missing_bits(link_mode: str, bits: set[int]) -> list[int]:
    return [b for b in LINK_MODE_BITS.get(link_mode, ()) if b not in bits]
