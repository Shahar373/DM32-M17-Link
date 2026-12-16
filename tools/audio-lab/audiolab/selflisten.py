# SPDX-License-Identifier: MIT
"""Phase 22B self-listen simulator: the radio's "Audio Test" menu on the desktop (HOST / SIMULATION).

Drives the diagnostic engine (the C module m17l_adiag.c through its host shim when built, else the Python model)
block by block, exactly as the radio's audio task would, and renders the 240x320 screen from the engine's status.
The microphone is SYNTHETIC by default: generated speech through a bit-exact port of the radio's mic chain (gain
step, 120 Hz HPF, miclimit). The only other source is a recording the user already loaded into the lab by their own
action (a WAV file or a consented lab recording), used as the codec input as it is. This module never opens an audio
device, a serial port or a network connection; the browser decides whether to play the returned PCM.
"""
from __future__ import annotations

import base64
import threading
import time

import numpy as np

from . import adiag, corpus, rfdsp

BLOCK = adiag.BLOCK
POOLS = {"radio": 6144, "original": 8192, "lean": 16384, "none": 0}
VOICES = {"male": dict(f0=115, seed=31), "female": dict(f0=210, female=True, seed=32)}
MAX_TICK_BLOCKS = 50                 # at most 1 s of audio per request
SCREEN_OF = {"IDLE": "menu", "OFF": "menu", "MONITOR": "monitor", "RECORDING": "recording",
             "PROCESSING": "processing", "READY": "ready", "PLAYING": "playing", "ERROR": "error"}


class SelfListenError(ValueError):
    pass


def synthetic_source(voice: str = "male", level: str = "normal", step: int = 5, chain: str = "existing",
                     seconds: float = 12.0) -> tuple[np.ndarray, np.ndarray, dict]:
    if voice not in VOICES and voice != "silence":
        raise SelfListenError(f"unknown voice {voice!r}")
    if level not in rfdsp.RAW_LEVELS:
        raise SelfListenError(f"unknown level {level!r}")
    if chain not in rfdsp.CHAIN_IDS:
        raise SelfListenError(f"unknown chain {chain!r}")
    step = int(step)
    if not 0 <= step <= 10:
        raise SelfListenError("mic step must be 0..10")
    if voice == "silence":
        clean = np.zeros(int(seconds * 8000))
    else:
        clean = corpus.synth_speech(seconds, level_db=-20, **VOICES[voice])
    raw = rfdsp.synthetic_raw_mic(clean, rfdsp.RAW_LEVELS[level])
    pcm, _ = rfdsp.apply_chain(chain, raw, rfdsp.m17_gain_q8(step))
    return raw[: pcm.size], pcm, {"type": "synthetic", "voice": voice, "level": level, "step": step,
                                  "chain": chain, "gain_db": round(rfdsp.q8_db(rfdsp.m17_gain_q8(step)), 2),
                                  "label": "SYNTHETIC"}


def lab_source(samples: np.ndarray, name: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """A recording the user loaded into the lab (8 kHz float), used as the codec input as it is."""
    x = np.clip(np.round(np.asarray(samples, dtype=np.float64) * 32767), -32768, 32767).astype(np.int16)
    n = x.size // BLOCK * BLOCK
    if n < BLOCK:
        raise SelfListenError("the loaded recording is shorter than one 20 ms block")
    x = x[:n]
    return x, x.copy(), {"type": "lab", "name": name, "label": "HOST (user-loaded recording, used as codec input)"}


class SelfListen:
    """One simulated radio. Not thread-safe by itself: the server holds .lock around every call."""

    def __init__(self):
        self.lock = threading.Lock()
        self.eng = None
        self.engine_name = ""
        self.pool = 0
        self.codec_ok = True
        self.raw = self.pcm = None
        self.source: dict = {}
        self.cursor = 0
        self.view = None                 # "levels" | "diagnostics" | None (follow the engine state)
        self.sel = 0
        self.t = time.time()

    # ---------------------------------------------------------------- set-up
    def configure(self, *, engine: str = "auto", pool: str | int = "radio", codec_ok: bool = True,
                  source: dict | None = None, lab_audio=None) -> dict:
        if isinstance(pool, str):
            if pool not in POOLS:
                raise SelfListenError(f"unknown pool {pool!r}")
            pool = POOLS[pool]
        pool = int(pool)
        if not 0 <= pool <= 1 << 20:
            raise SelfListenError("pool must be 0..1 MiB")
        src = source or {"type": "synthetic"}
        if src.get("type") == "lab":
            if lab_audio is None:
                raise SelfListenError("load a recording in the lab first")
            raw, pcm, info = lab_source(lab_audio.samples, lab_audio.name)
        else:
            raw, pcm, info = synthetic_source(src.get("voice", "male"), src.get("level", "normal"),
                                              src.get("step", 5), src.get("chain", "existing"))
        self.close()
        self.eng = adiag.make_engine(engine)
        self.engine_name = self.eng.engine
        self.pool, self.codec_ok = pool, bool(codec_ok)
        self.raw, self.pcm, self.source, self.cursor = raw, pcm, info, 0
        self.eng.init(pool or None, self.codec_ok)
        self.view, self.sel = None, 0
        return self.snapshot()

    def close(self):
        if self.eng is not None:
            self.eng.exit()
        self.eng = None

    def _need(self):
        if self.eng is None:
            raise SelfListenError("start the simulator first")

    # ---------------------------------------------------------------- keypad-level actions
    def action(self, name: str, **kw) -> dict:
        self._need()
        e = self.eng
        self.view = None
        if name == "monitor":
            e.monitor_start()
        elif name == "record":
            kind = kw.get("kind", "3200")
            if kind not in adiag.KINDS:
                raise SelfListenError(f"unknown test {kind!r}")
            e.record_start(int(kw.get("max_ms", 0)), kind)
        elif name == "stop":
            st = e.status().state
            if st == "RECORDING":
                e.record_stop()
            elif st in ("MONITOR", "PLAYING"):
                e.cancel()
        elif name == "cancel":
            e.cancel()
        elif name == "play":
            what = kw.get("what", "3200")
            if what not in adiag.PLAY:
                raise SelfListenError(f"unknown playback {what!r}")
            e.play_start(what)
        elif name in ("levels", "diagnostics"):
            self.view = name
        elif name == "exit":
            e.exit()
            e.init(self.pool or None, self.codec_ok)
        else:
            raise SelfListenError(f"unknown action {name!r}")
        return self.snapshot()

    def tick(self, blocks: int = 5) -> tuple[dict, bytes]:
        """Advance the engine by up to `blocks` 20 ms blocks; returns the snapshot and any played PCM (int16 LE)."""
        self._need()
        blocks = max(1, min(MAX_TICK_BLOCKS, int(blocks)))
        e = self.eng
        out = []
        for _ in range(blocks):
            st = e.status().state
            if st in ("MONITOR", "RECORDING"):
                if self.cursor + BLOCK > self.pcm.size:
                    self.cursor = 0                       # the synthetic talker keeps talking
                i = self.cursor
                e.mic_block(self.raw[i:i + BLOCK], self.pcm[i:i + BLOCK])
                self.cursor += BLOCK
            elif st == "PROCESSING":
                e.process_step()
            elif st == "PLAYING":
                r, b = e.play_block()
                if r > 0:
                    out.append(np.asarray(b, dtype=np.int16))
            else:
                break
        pcm = np.concatenate(out).astype("<i2").tobytes() if out else b""
        return self.snapshot(), pcm

    # ---------------------------------------------------------------- view
    def snapshot(self) -> dict:
        self._need()
        st = self.eng.status()
        d = st.as_dict()
        screen = self.view or SCREEN_OF.get(st.state, "menu")
        kw: dict = {}
        if screen in ("menu", "ready"):
            kw["sel"] = self.sel
        if screen == "ready":
            kw["plays"] = list(adiag.KIND_PLAYS[adiag.KINDS[st.kind]])
        if screen == "diagnostics":
            kw["diag"] = self.diag()
        return {"status": d, "screen": screen, "screen_kw": kw, "engine": self.engine_name, "pool": self.pool,
                "source": self.source, "capacity_ms": self.diag()["capacity_ms"],
                "evidence": "SIMULATION (HOST)"}

    def diag(self) -> dict:
        return {"pool": self.pool, "ctx": 408,
                "capacity_ms": {k: adiag.capacity_ms(self.pool, k) for k in ("original", "3200", "1600",
                                                                               "compare")},
                "engine": self.engine_name}

    def screen_png(self, lang: str = "en") -> bytes:
        from . import radioscreen
        s = self.snapshot()
        return radioscreen.render(s["screen"], lang, s["status"], **s["screen_kw"])


def screen_data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
