# SPDX-License-Identifier: MIT
"""The artifact manifest (fp31.artifact v1) and what makes an application image acceptable. An artifact is the application
only: no codec, no vendor code, nothing from one radio."""
import json
import re

from . import layout
from .errors import UpdateError

SCHEMA, VERSION = "fp31.artifact", 1
MAX_PACKAGE = 2 * layout.PROGMEM
LABELS = ("experimental", "candidate", "verified")
_HEX40, _HEX64 = re.compile(r"[0-9a-f]{40}\Z"), re.compile(r"[0-9a-f]{64}\Z")


def bad(detail):
    raise UpdateError("package_corrupt", detail)


def validate(man, app):
    """The manifest describes exactly these bytes, and they are an application image for this board."""
    if not isinstance(man, dict) or man.get("schema") != SCHEMA:
        bad("not an fp31.artifact manifest")
    if man.get("version") != VERSION:
        bad(f"manifest version {man.get('version')!r} is not {VERSION}")
    if not _HEX40.match(str(man.get("commit", ""))):
        bad("commit must be a full 40-digit commit id (a branch name is not an identity)")
    if not isinstance(man.get("profile"), str) or not man["profile"]:
        bad("no profile")
    info = man.get("application")
    if not isinstance(info, dict) or not _HEX64.match(str(info.get("sha256", ""))):
        bad("no application SHA-256")
    if len(app) != info.get("size") or layout.sha256(app) != info["sha256"]:
        raise UpdateError("integrity_mismatch", "the image is not the one the manifest names")
    if len(app) > layout.APP_REGION:
        bad("the image reaches into the codec slot: a merged image is never an artifact")
    if app[:4] != layout.RF_WORD:
        bad("not a RadioFoundry application image")
    comp = man.get("compatible")
    if not isinstance(comp, dict) or comp.get("board") != "dm32":
        bad("compatible.board is not dm32")
    for k in ("program_flash_jedec", "data_flash_jedec"):
        if not isinstance(comp.get(k), list) or not comp[k]:
            bad(f"compatible.{k} is missing")
    if not isinstance(comp.get("data_format"), str):
        bad("compatible.data_format is missing")
    if man.get("label") not in LABELS:
        bad("label must be one of " + ", ".join(LABELS))
    return man


def make(app, *, commit, profile, label="experimental", version=None, branch_requested=None, data_format="fp3",
         reproduced=False, built_by="", evidence=(), upstream=None, make_variables=None, toolchain=None, capabilities=None,
         program_flash_jedec=("c84014",), data_flash_jedec=("852018", "ef4018")):
    man = {"schema": SCHEMA, "version": VERSION, "commit": commit, "branch_requested": branch_requested, "profile": profile,
           "name": version or f"{profile}@{commit[:7]}", "label": label, "make_variables": make_variables, "upstream": upstream,
           "toolchain": toolchain, "application": {"sha256": layout.sha256(app), "size": len(app)},
           "capabilities": capabilities,
           "compatible": {"board": "dm32", "program_flash_jedec": list(program_flash_jedec),
                          "data_flash_jedec": list(data_flash_jedec), "data_format": data_format},
           "built_by": built_by, "reproduced": bool(reproduced), "evidence": list(evidence)}
    return validate(man, app)


def dumps(man):
    return (json.dumps(man, indent=1, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
