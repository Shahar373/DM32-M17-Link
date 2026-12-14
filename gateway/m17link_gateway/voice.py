# SPDX-License-Identifier: MIT
"""Voice messages in the gateway (docs/phase10/VOICE_MESSAGES.md): the service that encodes, stores, sends (as an APL
file transfer, through transfers.py) and receives voice messages. Codec2, the VMSG container, WAV and the synthetic test
audio are in the SDK (m17link.voice_msg), shared with Studio. Test audio is synthetic, never a recording of a person.
"""
from __future__ import annotations

import math  # noqa: F401
import os
import threading
import time

import numpy as np

from m17link.voice_msg import (DURATIONS, HDR_LEN, MAX_SECONDS, MODES, RATE, VERSION, Codec2, VoiceError,  # noqa: F401
                               airtime, pack, read_wav, synthetic_speech, unpack, write_wav)
from m17link.voice_msg import estimate as _estimate


# ---- service --------------------------------------------------------------------------------------------------------
class VoiceService:
    def __init__(self, core, transfers):
        self.core = core
        self.transfers = transfers
        self.codec = Codec2()
        self.dir = os.path.join(core.cfg.gateway.data_dir, "voice")
        os.makedirs(self.dir, mode=0o750, exist_ok=True)
        self._lock = threading.Lock()
        if transfers is not None:
            transfers.on_file(self._on_file)

    @property
    def available(self) -> bool:
        return self.codec.available

    def info(self) -> dict:
        d = {"available": self.available, "library": os.path.basename(self.codec.path) if self.codec.path else None,
             "problem": self.codec.problem, "modes": [], "container_version": VERSION, "durations_s": list(DURATIONS)}
        if self.available:
            for br in (3200, 1600):
                spf, bpf = self.codec.geometry(br)
                d["modes"].append(f"{br} ({bpf} B / {spf * 1000 // RATE} ms)")
        return d

    def estimate(self, bitrate: int, seconds: float) -> dict:
        return _estimate(self.codec, bitrate, seconds)

    def encode(self, pcm: np.ndarray, bitrate: int, synthetic: bool = False) -> tuple[bytes, dict]:
        if len(pcm) > (MAX_SECONDS + 0.5) * RATE:
            raise VoiceError("60 s at most")
        t0, c0 = time.perf_counter(), time.process_time()
        frames = self.codec.encode(pcm, bitrate)
        t1, c1 = time.perf_counter(), time.process_time()
        spf, bpf = self.codec.geometry(bitrate)
        blob = pack(frames, bitrate, bpf, spf, synthetic)
        return blob, {"encode_ms": round((t1 - t0) * 1000, 2), "encode_cpu_ms": round((c1 - c0) * 1000, 2),
                      "audio_s": round(len(pcm) / RATE, 3), "pcm_bytes": int(len(pcm) * 2),
                      "container_bytes": len(blob), "ratio": round(len(pcm) * 2 / len(blob), 1)}

    def decode(self, blob: bytes) -> tuple[np.ndarray, dict]:
        v = unpack(blob)
        t0 = time.perf_counter()
        pcm = self.codec.decode(v.pop("payload"), v["bitrate"])
        v["decode_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return pcm, v

    def create(self, pcm: np.ndarray, bitrate: int, to: str, actor: str, synthetic: bool = False) -> dict:
        from m17link.bearer import encode_callsign
        to = (to or "").strip().upper()
        try:
            encode_callsign(to)
        except Exception:  # noqa: BLE001
            raise VoiceError("not a valid M17 callsign") from None
        blob, stats = self.encode(pcm, bitrate, synthetic)
        meta = unpack(blob)
        from . import db as D
        vid = D.new_id()
        path = os.path.join(self.dir, f"{vid}.vmsg")
        _write_private(path, blob)
        tr = self.transfers.queue_send(to, blob, f"{vid[:12]}.vmsg", actor=actor, kind="voice")
        self.core.db.insert("voice_messages", {
            "id": vid, "transfer_id": tr["id"], "direction": "out", "peer": to, "codec": bitrate,
            "duration_ms": meta["duration_ms"], "frames": meta["frames"], "payload_bytes": meta["payload_len"],
            "container_bytes": len(blob), "crc32": meta["crc32"], "path": path, "created_at": D.utcnow(),
            "simulated": int(self.core.simulated)})
        self.core.db.audit(actor, "voice.create", vid, {"to": to, "codec": bitrate, "bytes": len(blob),
                                                         "synthetic": synthetic})
        out = {"id": vid, "transfer": tr, **stats, "duration_ms": meta["duration_ms"], "frames": meta["frames"],
               "crc32": meta["crc32"], "estimate": self.estimate(bitrate, meta["duration_ms"] / 1000)}
        return out

    def _on_file(self, tr: dict, data: bytes) -> bool:
        """An incoming file transfer: a .vmsg is checked and decoded here. Returns True when it was a voice message."""
        if not tr["name"].endswith(".vmsg"):
            return False
        from . import db as D
        vid = D.new_id()
        try:
            pcm, meta = self.decode(data)
        except VoiceError as e:
            self.core.db.system_event("warning", "voice", f"voice message from {tr['peer']} rejected: {e}")
            self.core.db.execute("UPDATE file_transfers SET detail = ? WHERE id = ?", (f"voice rejected: {e}", tr["id"]))
            return True
        path = os.path.join(self.dir, f"{vid}.vmsg")
        _write_private(path, data)
        self.core.db.insert("voice_messages", {
            "id": vid, "transfer_id": tr["id"], "direction": "in", "peer": tr["peer"], "codec": meta["bitrate"],
            "duration_ms": meta["duration_ms"], "frames": meta["frames"], "payload_bytes": meta["payload_len"],
            "container_bytes": len(data), "crc32": meta["crc32"], "path": path, "created_at": D.utcnow(),
            "simulated": int(self.core.simulated)})
        self.core.bus.publish("voice.received", {"id": vid, "peer": tr["peer"], "duration_ms": meta["duration_ms"],
                                                 "codec": meta["bitrate"], "simulated": self.core.simulated})
        return True

    def blob(self, vid: str) -> bytes:
        r = self.core.db.one("SELECT path FROM voice_messages WHERE id = ?", (vid,))
        if r is None or not r["path"]:
            raise KeyError(vid)
        with open(r["path"], "rb") as f:
            return f.read()

    def wav(self, vid: str) -> bytes:
        pcm, _ = self.decode(self.blob(vid))
        return write_wav(pcm)


def _write_private(path: str, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
