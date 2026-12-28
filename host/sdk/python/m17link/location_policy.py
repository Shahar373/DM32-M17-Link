# SPDX-License-Identifier: MIT
"""Who may see, keep, send and take away coordinates: four independent switches (``fp31.location-policy`` 1).

The coordinator's decision of 2026-12-26 on S8-22; the rules are in docs/fp31/LOCATION_POLICY.md. The switches are the
operator's. ``station_allows`` is a station's own switch: off, its positions are shown live and go nowhere else.

A switch that asks for consent is on only when it holds exactly ``True``: a missing, damaged or misspelled value is "no".
Nothing here deletes anything."""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, replace

SCHEMA, VERSION = "fp31.location-policy", 1
FILE = "location_policy.json"      # beside the database, not in it: a restored or copied database must not bring consent back
DISPLAY, STORE, SHARE, EXPORT = USES = ("local_display", "store_history", "external_sharing", "export_coordinates")

# what a program answers when a switch is off (HTTP 409 where the answer would be nothing but coordinates)
REFUSED = {DISPLAY: "location_display_off", STORE: "location_history_off", SHARE: "location_sharing_off", EXPORT: "location_export_off"}

# fields that hold a position, or that give one together with a known point (bearing and distance from the gateway)
_COORDINATE = re.compile(r"^(?:\w+_)?(?:lat|lon|lng|latitude|longitude|lat_deg|lon_deg|coordinates|bearing_deg|distance_m)$", re.I)


@dataclass(frozen=True)
class LocationPolicy:
    local_display: bool = True
    store_history: bool = False
    external_sharing: bool = False
    export_coordinates: bool = False

    @classmethod
    def read(cls, d) -> "LocationPolicy":
        """From a stored or received object. Only the display is on when nothing is said; every damaged value is off."""
        if not isinstance(d, dict):
            return cls() if d is None else cls(local_display=False)
        return cls(d.get(DISPLAY, True) is True, *(d.get(k) is True for k in USES[1:]))

    def allows(self, use: str, station_allows: bool = True) -> bool:
        if use not in USES:
            raise ValueError(f"unknown use {use!r}")
        return getattr(self, use) and (use == DISPLAY or station_allows is True)

    def change(self, **switches) -> "LocationPolicy":
        for k, v in switches.items():
            if k not in USES or not isinstance(v, bool):
                raise ValueError(f"{k}: one of {', '.join(USES)}, true or false")
        return replace(self, **switches)

    def restored(self, d) -> tuple["LocationPolicy", list[str]]:
        """After restoring a backup: it may only switch off. Second: what was on in the backup and needs a person's word."""
        old = LocationPolicy.read(d)
        return (LocationPolicy(*(getattr(self, k) and getattr(old, k) for k in USES)),
                [k for k in USES if getattr(old, k) and not getattr(self, k)])

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "version": VERSION, **asdict(self)}


def load(folder: str, default: LocationPolicy | None = None) -> LocationPolicy:
    """What a person decided here; ``default`` (the configuration's word) when nobody has. A file that cannot be read: all off."""
    try:
        with open(os.path.join(folder, FILE), encoding="utf-8") as f:
            return LocationPolicy.read(json.load(f) or [])
    except FileNotFoundError:
        return default or LocationPolicy()
    except (OSError, ValueError, RecursionError):          # RecursionError: nested without end
        return LocationPolicy(local_display=False)


def save(folder: str, policy: LocationPolicy) -> None:
    """Whole or not at all. Raises when it cannot be written: then the change did not happen."""
    fd, tmp = tempfile.mkstemp(prefix=FILE + ".", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(policy.to_dict(), f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o640)            # the receiver worker reads it too
        os.replace(tmp, os.path.join(folder, FILE))
    except BaseException:
        os.unlink(tmp)
        raise


def withhold(obj):
    """A copy of ``obj`` whose coordinates are ``None``. An object that lost one says ``position_withheld``, so that nobody
    takes it for "no position". Texts are not searched (the gateway's ``redact_location`` does that)."""
    if isinstance(obj, dict):
        # a yes or no is never a coordinate: the switch "export_coordinates" itself, "contains_coordinates"
        gone = {k for k, v in obj.items() if v is not None and not isinstance(v, bool) and _COORDINATE.match(str(k))}
        out = {k: None if k in gone else withhold(v) for k, v in obj.items()}
        if gone:
            out["position_withheld"] = True
        return out
    if isinstance(obj, (list, tuple)):
        return [withhold(v) for v in obj]
    return obj
