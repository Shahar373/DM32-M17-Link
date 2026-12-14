# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Bounded IQ recording to SigMF (ci16_le), for replay and regression (brief B6/B8).

Recording is never on by default and always has a limit: max_seconds (default 30 s at most 600 s) and a byte cap.
A recording made from SYNTHETIC IQ is marked m17link:synthetic, so a replay of it stays SYNTHETIC. A LIVE recording
replays as REPLAY: neither is ever forwarded to a real Telegram chat. Recordings are receive-only artefacts: nothing
in M17Link transmits them, and the metadata says so."""
from __future__ import annotations

import datetime
import json
import pathlib

import numpy as np

from . import __version__

MAX_SECONDS = 600.0
MAX_BYTES = 2 * 1024 ** 3


class IqRecorder:
    def __init__(self, path: str | pathlib.Path, rate: float, centre_hz: float | None, *, label: str,
                 max_seconds: float = 30.0, channel_hz: float | None = None, description: str = ""):
        if not 0 < max_seconds <= MAX_SECONDS:
            raise ValueError(f"max_seconds must be in (0, {MAX_SECONDS:.0f}]")
        p = pathlib.Path(path)
        if p.suffix in (".sigmf-meta", ".sigmf-data"):
            p = p.with_suffix("")
        self.base = p
        self.data_path = p.with_name(p.name + ".sigmf-data")
        self.meta_path = p.with_name(p.name + ".sigmf-meta")
        self.rate, self.centre_hz, self.label = float(rate), centre_hz, label
        self.limit = min(int(max_seconds * rate), MAX_BYTES // 4)
        self.samples = 0
        self.clipped = 0
        self.channel_hz, self.description = channel_hz, description
        self.t0 = datetime.datetime.now(datetime.timezone.utc)
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.data_path, "xb")          # never overwrites an existing recording
        self.done = False

    def write(self, z: np.ndarray) -> bool:
        """Append IQ (complex64, full scale 1). Returns False once the limit is reached (then it is closed)."""
        if self.done:
            return False
        z = z[: self.limit - self.samples]
        x = z.view(np.float32) * 32768.0
        self.clipped += int(np.count_nonzero(np.abs(x) > 32767))
        self.f.write(np.clip(np.round(x), -32768, 32767).astype("<i2").tobytes())
        self.samples += len(z)
        if self.samples >= self.limit:
            self.close()
            return False
        return True

    def close(self) -> pathlib.Path:
        if self.done:
            return self.meta_path
        self.done = True
        self.f.close()
        meta = {
            "global": {
                "core:datatype": "ci16_le", "core:sample_rate": self.rate, "core:version": "1.0.0",
                "core:recorder": f"M17Link SDR receiver {__version__}",
                "core:description": (self.description or f"{self.label} IQ recording") +
                                    ". Receive-only artefact: never to be transmitted.",
                "m17link:label": self.label, "m17link:synthetic": self.label == "SYNTHETIC",
                "m17link:channel_hz": self.channel_hz, "m17link:clipped_values": self.clipped,
                "m17link:level_units": "dBFS of int16 full scale (uncalibrated)",
            },
            "captures": [{"core:sample_start": 0, "core:datetime": self.t0.isoformat().replace("+00:00", "Z"),
                          **({"core:frequency": self.centre_hz} if self.centre_hz else {})}],
            "annotations": [],
        }
        self.meta_path.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
        return self.meta_path

    @property
    def seconds(self) -> float:
        return self.samples / self.rate
