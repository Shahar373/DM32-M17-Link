# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Field-test session log: one directory per run with events.jsonl, messages.csv and summary.json.

No secrets: the configuration is written through Config.public() (the token file's path is not even included),
and nothing here ever sees the token. A LOCATION event is written without its coordinates unless ``store_positions`` is
set ([location] store_history, off by default: docs/fp31/LOCATION_POLICY.md). Every record carries the session's label (LIVE, REPLAY or SYNTHETIC).
"""
from __future__ import annotations

import csv
import datetime
import json
import os
import pathlib
import platform
import sys
import threading
import time
import uuid

from . import __version__

MSG_COLS = ["id", "label", "kind", "src", "dst", "can", "text", "t_decoded", "level_dbfs", "above_floor_db",
            "frequency_hz", "vd_id", "decode_latency_s", "payload_hex"]


class SessionLog:
    def __init__(self, root: str | os.PathLike, label: str, config_public: dict | None = None,
                 receiver: dict | None = None, store_positions: bool = False):
        self.store_positions = store_positions is True
        self.id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.label = label
        self.dir = pathlib.Path(root) / f"{self.id}-{label.lower()}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.t0 = time.time()
        self._lock = threading.Lock()
        self._ev = open(self.dir / "events.jsonl", "a", encoding="utf-8")
        self._msgs_f = open(self.dir / "messages.csv", "w", encoding="utf-8-sig", newline="")
        self._msgs = csv.DictWriter(self._msgs_f, fieldnames=MSG_COLS)
        self._msgs.writeheader()
        self.n_messages = 0
        self.event("SESSION_START", version=__version__, python=sys.version.split()[0],
                   platform=platform.platform(), config=config_public or {}, receiver=receiver or {})

    def event(self, name: str, **kw) -> None:
        if (name == "LOCATION" or name.startswith("HD_")) and not self.store_positions:   # an HD DATA object can be a position too
            from m17link.location_policy import withhold
            kw = withhold(kw)
        rec = {"t": round(time.time(), 3), "session": self.id, "label": self.label, "event": name, **kw}
        with self._lock:
            if self._ev.closed:
                return
            self._ev.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            self._ev.flush()

    def message(self, m) -> None:
        row = {"id": m.id, "label": m.label, "kind": m.kind, "src": m.src, "dst": m.dst, "can": m.can,
               "text": m.text, "t_decoded": datetime.datetime.fromtimestamp(m.t_wall).isoformat(timespec="milliseconds"),
               "level_dbfs": m.level_dbfs, "above_floor_db": m.above_floor_db, "frequency_hz": m.frequency_hz,
               "vd_id": m.vd_id, "decode_latency_s": round(m.t_wall - m.block_wall, 4), "payload_hex": m.payload_hex}
        with self._lock:
            self._msgs.writerow(row)
            self._msgs_f.flush()
            self.n_messages += 1
        self.event("MESSAGE_DECODED", msg_id=m.id, **{k: v for k, v in row.items() if k != "id"})

    def abandon(self) -> None:
        """Close the files without SESSION_END, as a crash or power loss leaves them (IR-6, Phase 16). For
        simulations and tests: a reader then sees an interrupted session. Idempotent; later events are dropped."""
        with self._lock:
            if not self._ev.closed:
                self._ev.close()
            if not self._msgs_f.closed:
                self._msgs_f.close()

    @property
    def closed(self) -> bool:
        return self._ev.closed

    def close(self, summary: dict) -> pathlib.Path:
        summary = {"session": self.id, "label": self.label, "duration_s": round(time.time() - self.t0, 1),
                   "messages": self.n_messages, **summary}
        self.event("SESSION_END", summary=summary)
        p = self.dir / "summary.json"
        p.write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        with self._lock:
            self._ev.close()
            self._msgs_f.close()
        return p
