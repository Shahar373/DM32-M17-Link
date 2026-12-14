# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Diagnostics ZIP for a support request (Phase 12.4, EXPORT_DIAGNOSTICS.bat). Read only: it changes no setting,
talks to no radio and to no Telegram server, and leaves the operator's configuration and bot as they are.

Always left out: the Telegram token (the file is never opened), the chat ID, the allow-lists and every other private
setting (only their shape: counts and on/off), user names in paths. Left out unless asked for: raw IQ recordings
(--include-iq) and the text of received messages (--include-messages). MANIFEST.json in the ZIP lists what is in it
and what was left out, and why."""
from __future__ import annotations

import datetime
import io
import json
import os
import pathlib
import platform
import re
import sys
import zipfile

from . import __version__

TOKEN_RE = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{25,}\b")
MESSAGE_KEYS = {"text", "payload_hex", "body", "data"}
PRIVATE_KEYS = {"chat_id", "token", "token_file", "allowed_sources", "allowed_destinations"}


def _home_scrub(s: str) -> str:
    home = str(pathlib.Path.home())
    s = s.replace(home, "~")
    for k in ("USERNAME", "USER"):
        u = os.environ.get(k)
        if u and len(u) > 2:
            s = re.sub(rf"(?i)\b{re.escape(u)}\b", "<user>", s)
    return s


def scrub_text(s: str) -> str:
    return _home_scrub(TOKEN_RE.sub("<token removed>", s))


def scrub_obj(o, include_messages: bool):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if k in PRIVATE_KEYS:
                out[k] = (f"({len(v)} entries)" if isinstance(v, (list, tuple)) else "(set)" if v else "(not set)")
            elif k in MESSAGE_KEYS and not include_messages:
                out[k] = f"(left out: {len(str(v))} characters)" if v not in (None, "") else v
            else:
                out[k] = scrub_obj(v, include_messages)
        return out
    if isinstance(o, list):
        return [scrub_obj(v, include_messages) for v in o]
    if isinstance(o, str):
        return scrub_text(o)
    return o


def config_shape(cfg) -> dict:
    """The configuration without anything private: the receiver settings, and only the shape of the rest."""
    p = cfg.public()
    return scrub_obj({"receiver": p["receiver"], "filters": p["filters"],
                      "telegram": {"enabled": p["telegram"]["enabled"], "format": p["telegram"].get("format"),
                                   "queue_max": p["telegram"]["queue_max"],
                                   "chat_id": p["telegram"]["chat_id"], "token_file": p["telegram"]["token_file"]},
                      "logs": {"dir": "(set)" if p["logs"]["dir"] else "(default)"}}, False)


def export(out: str | os.PathLike, cfg=None, sessions_root: str | os.PathLike | None = None, *, last: int = 5,
           include_messages: bool = False, include_iq: bool = False, check_report: dict | None = None) -> dict:
    out = pathlib.Path(out)
    if out.suffix.lower() != ".zip":
        out = out / ("m17link-diagnostics-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + ".zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    man = {"made_by": f"m17link_sdr {__version__} export-diagnostics", "label": "DIAGNOSTICS",
           "created": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "included": [], "left_out": [
               "Telegram token (the token file is never opened)", "Telegram chat ID", "allow-lists (counts only)",
               "user names and home folder in paths"]}
    if not include_messages:
        man["left_out"].append("text and payload of received messages (--include-messages to add them)")
    if not include_iq:
        man["left_out"].append("raw IQ recordings (--include-iq to add them)")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name: str, data: str | bytes):
            z.writestr(name, data)
            man["included"].append(name)
        put("system.json", json.dumps({"python": sys.version.split()[0], "platform": platform.platform(),
                                       "machine": platform.machine(), "m17link_sdr": __version__}, indent=1))
        if cfg is not None:
            put("config_shape.json", json.dumps(config_shape(cfg), indent=1, ensure_ascii=False))
        if check_report is not None:
            put("check.json", json.dumps(scrub_obj(check_report, include_messages), indent=1, ensure_ascii=False,
                                         default=str))
        root = pathlib.Path(sessions_root) if sessions_root else None
        if root and root.is_dir():
            dirs = sorted((d for d in root.iterdir() if d.is_dir()), key=lambda d: d.name)[-last:]
            for d in dirs:
                for f in ("summary.json", "events.jsonl"):
                    p = d / f
                    if not p.exists():
                        continue
                    if f.endswith(".jsonl"):
                        lines = []
                        for ln in p.read_text("utf-8", errors="replace").splitlines():
                            try:
                                lines.append(json.dumps(scrub_obj(json.loads(ln), include_messages),
                                                        ensure_ascii=False))
                            except ValueError:
                                lines.append(scrub_text(ln)[:500])
                        put(f"sessions/{d.name}/{f}", "\n".join(lines) + "\n")
                    else:
                        try:
                            data = json.dumps(scrub_obj(json.loads(p.read_text("utf-8")), include_messages),
                                              indent=1, ensure_ascii=False)
                        except ValueError:
                            data = scrub_text(p.read_text("utf-8", errors="replace"))
                        put(f"sessions/{d.name}/{f}", data)
                if include_messages and (d / "messages.csv").exists():
                    put(f"sessions/{d.name}/messages.csv", scrub_text((d / "messages.csv").read_text("utf-8-sig")))
                if include_iq:
                    for p in sorted(d.glob("*.sigmf-*")):
                        z.write(p, f"sessions/{d.name}/{p.name}")
                        man["included"].append(f"sessions/{d.name}/{p.name}")
        man_bytes = json.dumps(man, indent=1, ensure_ascii=False)
        z.writestr("MANIFEST.json", man_bytes)
    return {"zip": str(out), "files": len(man["included"]) + 1, "left_out": man["left_out"]}


def secrets_in_zip(path: str | os.PathLike, secrets: list[str]) -> list[str]:
    """Which of these strings occur anywhere in the ZIP (a self-check, used by the tests)."""
    hits = []
    with zipfile.ZipFile(path) as z:
        blob = b"".join(z.read(n) for n in z.namelist())
    for s in secrets:
        if s and s.encode("utf-8") in blob:
            hits.append(s)
    return hits


__all__ = ["export", "scrub_obj", "scrub_text", "config_shape", "secrets_in_zip", "io"]
