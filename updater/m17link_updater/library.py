# SPDX-License-Identifier: MIT
"""The verified local version library of one radio. What was *written and read back* and what is *known to work* are kept
apart. Images read from a radio or prepared for it are filed under that radio and their own SHA-256, so nothing is ever
overwritten and nothing of one radio is offered to another. Everything stays on this machine.

record["library"] = {"installed": entry, "previous": entry, "confirmed": entry}
entry = {image (SHA-256 of the whole application area), artifact (package SHA-256 or None), commit, profile, name, at,
         job_id, boot: confirmed|failed|unconfirmed, identity: verified|mismatch|unknown|not_applicable}  (C7)"""
import os
import time

from . import layout
from .errors import UpdateError


def _path(data_dir, record, image):
    return os.path.join(data_dir, "images", record["device_id"], image + ".app-region.bin")


def keep(data_dir, record, data):
    """File an application area of this radio. Returns its SHA-256, after the file was read back and found equal: a
    backup is not announced on the strength of a name (S8-50). A damaged file of that name is replaced."""
    sha = layout.sha256(data)
    p = _path(data_dir, record, sha)
    if _digest(p) != sha:
        layout.write_atomic(p, data)
        if _digest(p) != sha:
            raise UpdateError("integrity_mismatch", "the saved application image does not read back")
    return sha


def _digest(path):
    try:
        with open(path, "rb") as f:
            return layout.sha256(f.read())
    except OSError:
        return None


def seen(record, image):
    """Whether this computer has ever had this application area of this radio: written here, or saved before a write."""
    known = [e["image"] for e in of(record).values() if e]
    return image in known or (record.get("previous_app") or {}).get("sha256") == image


def read(data_dir, record, sha):
    try:
        with open(_path(data_dir, record, sha), "rb") as f:
            data = f.read()
    except OSError as e:
        raise UpdateError("no_recovery_image", str(e))
    if layout.sha256(data) != sha:
        raise UpdateError("integrity_mismatch", "a saved application image changed")
    return data


def of(record):
    return record.setdefault("library", {"installed": None, "previous": None, "confirmed": None})


def installed(record, image, *, man, artifact, job_id):
    """Written and read back. Says nothing about whether it works."""
    lib = of(record)
    new = {"image": image, "artifact": artifact, "commit": man and man["commit"], "profile": man and man["profile"],
           "name": man and man["name"], "at": time.time(), "job_id": job_id, "boot": "unconfirmed", "identity": "unknown"}
    if lib["installed"] and lib["installed"]["image"] != image:
        lib["previous"] = lib["installed"]
    lib["installed"] = new


def observed(record, boot, identity, image=...):
    """What became of ``image``, the one that was written (default: the installed one), after the restart. An installed entry
    that names another image (the record of the last write could not be saved) is credited with nothing (S1-15)."""
    entry = of(record)["installed"]
    if not entry or image is not ... and entry["image"] != image:
        return
    entry.update(boot=boot, identity=identity)
    if works(entry):
        of(record)["confirmed"] = dict(entry)
        record.pop("saved_unknown", None)       # there is a way back that was seen to work: the offer ends (S8-61)


def works(entry):
    return entry.get("boot") == "confirmed" and entry.get("identity") in ("verified", "not_applicable")


def recovery_image(record):
    """The SHA-256 of the last version that was seen to work, or None. What was there before a write is offered only under
    its own name ("before"): nobody saw it work (S8-44)."""
    confirmed = of(record)["confirmed"]
    return confirmed["image"] if confirmed else None
