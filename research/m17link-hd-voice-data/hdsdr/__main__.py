# SPDX-License-Identifier: MIT
"""Decode HD LIVE voice from an IQ recording or a synthetic file: python -m hdsdr FILE [--channel HZ] [--wav OUT.wav]. One JSON event a line.

Receive only, and in this phase from files only. The receiver takes any m17link_sdr IqSource (decode() below), so a live RSP1B needs no new code, but it is
not offered here: live reception belongs to the supervised hardware session (phase2/HARDWARE_VALIDATION.md)."""
from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "sdr"), str(Path(__file__).resolve().parents[1])]

from hdsdr import HdReceiver  # noqa: E402


def decode(source, channel_hz=None):
    """Any opened m17link_sdr IqSource -> events, each with the source's label (SYNTHETIC, REPLAY, LIVE)."""
    off = (channel_hz - source.centre_hz) if channel_hz is not None and source.centre_hz is not None else 0.0
    rx = HdReceiver(source.rate, off)
    while True:
        try:
            b = source.read()
        except EOFError:
            break
        if b is None:
            continue
        ev = []
        if b.retuned:
            ev, rx = rx.reset(), HdReceiver(source.rate, off)
        elif b.gap:
            ev = rx.reset()
        for e in ev + rx.feed(b.z):
            yield {**e, "source": source.label}
    for e in rx.close():
        yield {**e, "source": source.label}


def main():
    a = argparse.ArgumentParser(prog="hdsdr", description=__doc__.splitlines()[0])
    a.add_argument("file")
    a.add_argument("--rate", type=float)
    a.add_argument("--datatype")
    a.add_argument("--channel", type=float, help="Hz, for a recording that has its centre frequency")
    a.add_argument("--wav", help="write the decoded voice (needs tools/audio-lab/fp21/build.sh)")
    o = a.parse_args()
    from m17link_sdr.sources import FileSource
    src = FileSource(o.file, rate=o.rate, datatype=o.datatype)
    src.open()
    voice = []
    try:
        for e in decode(src, o.channel):
            if e["event"] == "voice":
                voice += e["frames"] or [None, None]
                e = {**e, "frames": e["frames"] and [f.hex() for f in e["frames"]]}
            print(json.dumps(e), flush=True)
    finally:
        src.close()
    if o.wav and voice:
        from hdlab.codecs import Mbe            # the codec only: the receiver itself shares nothing with hdlab
        with wave.open(o.wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(Mbe(4400).decode(voice).tobytes())


if __name__ == "__main__":
    main()
