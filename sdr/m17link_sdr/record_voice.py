# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""``python -m m17link_sdr record-voice``: record received M17 voice calls to WAV files. Receive only, no gateway.

Only calls from the source callsigns named with ``--src`` are written (record your own, authorised test
transmissions). The WAV is Codec 2's own PCM rate, 8 kHz mono 16 bit. Missing frames are filled in place so the
timing stays; how many is printed. A callsign is not authentication."""
from __future__ import annotations

import pathlib
import time
import wave

from . import sources
from .voice import VoiceAssembler

RATE = 8000


def add_arguments(p) -> None:
    p.add_argument("--src", action="append", required=True, metavar="CALL",
                   help="record only calls from this callsign (repeatable)")
    p.add_argument("--dst", action="append", default=[], metavar="CALL", help="only calls to this destination")
    p.add_argument("--can", action="append", type=int, default=[], help="only this channel access number")
    p.add_argument("--source", choices=["soapy", "file"], default="soapy")
    p.add_argument("--args", default="driver=sdrplay", help="SoapySDR device (default: driver=sdrplay)")
    p.add_argument("--file", help="with --source file: a SigMF / cf32 recording")
    p.add_argument("--frequency", type=float, help="the M17 channel in Hz (required with --source soapy)")
    p.add_argument("--rate", type=float, default=250_000.0)
    p.add_argument("--lo-offset", type=float, default=50_000.0)
    p.add_argument("--out", default=".", help="folder for the WAV files")
    p.add_argument("--count", type=int, default=1, help="stop after this many calls (0: until --seconds)")
    p.add_argument("--seconds", type=float, default=120.0, help="stop after this long (default 120)")
    p.add_argument("--max-call", type=float, default=120.0, help="longest single recording in seconds")
    p.add_argument("--lock-dir", help="device lock directory (as for `run`)")


def write_wav(path: pathlib.Path, pcm) -> None:
    with open(path, "xb") as fh, wave.open(fh, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.astype("<i2").tobytes())


def run(a, *, source=None) -> int:
    from m17link import voice_msg

    from .modem_rx import ModemReceiver
    c2 = voice_msg.Codec2()
    if not c2.available:
        print(f"Codec 2 is not available: {c2.problem}")
        return 2
    if a.source == "soapy" and not a.frequency:
        print("--frequency is required with --source soapy")
        return 2
    if a.source == "file" and not a.file:
        print("--file is required with --source file")
        return 2
    want_src = {s.upper() for s in a.src}
    want_dst = {s.upper() for s in a.dst}
    out = pathlib.Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    saved: list[pathlib.Path] = []

    def on_start(s):
        print(f"call start: {s.src} -> {s.dst} (Codec 2 {s.mode}, CAN {s.can})", flush=True)

    def on_stream(s):
        st = s.stats()
        if s.src.upper() not in want_src or (want_dst and s.dst.upper() not in want_dst) \
                or (a.can and s.can not in a.can):
            print(f"call end: {s.src} -> {s.dst} not recorded (filtered)", flush=True)
            return
        bits, _ = s.codec_bytes("repeat_then_mute")
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(s.started_wall))
        path = out / f"{stamp}-{s.src.replace('/', '_')}-{len(saved) + 1}.wav"
        pcm = c2.decode(bits, s.mode)
        write_wav(path, pcm)
        saved.append(path)
        print(f"call end ({st['end_reason']}): {path}  {len(pcm) / RATE:.2f} s at {RATE} Hz; frames ok "
              f"{st['frames_ok']}, missing {st['frames_missing']}, untrusted {st['frames_untrusted']}, "
              f"end heard: {st['eos_seen']}", flush=True)

    lock = None
    if source is None:
        if a.source == "soapy":
            from m17link.devlock import DeviceBusy, DeviceLock, default_run_dir, key_for
            try:
                lock = DeviceLock(a.lock_dir or default_run_dir(), key_for("soapy", args=a.args),
                                  "m17link_sdr record-voice").acquire()
            except (DeviceBusy, OSError) as e:
                print(f"DEVICE_BUSY: {e}")
                return 3
            source = sources.SoapySource(a.args, rate=a.rate, centre_hz=a.frequency - a.lo_offset)
        else:
            source = sources.FileSource(a.file, realtime=False)
    try:
        try:
            source.open()
        except sources.SourceError as e:
            print(f"{e.status}: {e}")
            return 3
        rx = None
        asm = VoiceAssembler(on_stream=on_stream, on_start=on_start, max_s=a.max_call,
                             clock=lambda: rx.n_out / rx.rate)
        rx = ModemReceiver(source.rate, a.lo_offset, label=source.label, on_event=asm.event)
        print(f"listening ({source.label}), Ctrl+C to stop", flush=True)
        end = time.time() + a.seconds
        try:
            while time.time() < end and not (a.count and len(saved) >= a.count):
                b = source.read(timeout=1.0)
                if b is None:
                    continue
                if b.gap or b.retuned:
                    rx.discontinuity("gap")
                rx.feed(b.z)
                asm.poll()
        except (EOFError, KeyboardInterrupt):
            pass
        rx.flush()
        asm.flush()
        rx.close()
        info = source.info()
        print(f"stopped: {len(saved)} WAV file(s); IQ samples {info['samples']}, overflows {info['overflows']}, "
              f"gaps {info['gaps']}")
        return 0 if saved else 1
    finally:
        source.close()
        if lock is not None:
            lock.release()
