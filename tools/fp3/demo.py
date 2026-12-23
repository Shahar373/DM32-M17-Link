#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The FP3 HD laboratory from end to end, SIMULATION: no radio, no serial port, no network, nothing is transmitted.

One made-up channel carries, one after the other: a standard M17 packet, an HD voice call, one HD DATA object of every kind, a file that is cut off and
sent again, and an object for somebody else. Three receivers hear the same samples:
  the radio     the laboratory firmware's own C code (soft modem, M17, HD voice with IMBE, HD DATA, mailbox)
  the computer  the receive-only session of the Gateway and Studio, on the radio's raw frames
  the SDR       the SDR package's independent receiver

  firmware/scripts/build_profiles.sh --prepare && sh research/m17link-hd-voice-data/native/build.sh
  python tools/fp3/demo.py [--out DIR]        DIR gets demo.json and the voice call as a WAV file"""
import argparse
import json
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/fp3")]
import conftest  # noqa: E402,F401
import numpy as np  # noqa: E402


def main():
    from air import HD, M17, speech
    from hdlab import native as N
    from hdlab import pipe as P
    from m17link_hd import objects as O
    from m17link_sdr import hd
    from radio import signal
    from test_firmware_to_host import A, B, ME, YOU, Rig, message, objects
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path)
    a.add_argument("--cn0", type=float, default=55)
    a = a.parse_args()
    bits, _ = P.imbe(speech(3.0))
    objs = objects()
    cut = objs["file"]
    n = -(-len(cut.pack()) // 34)
    air = [("standard M17 packet", (P.m17(A, B, b"\x05standard M17\0", packet=True), M17)), ("HD voice call, 3 s", (N.burst(A, B, bits[:22 * 75]), HD))]
    air += [(f"HD DATA {k}", message(o, 20 + i)) for i, (k, o) in enumerate(objs.items()) if k != "file"]
    air += [("HD DATA file, first part only", message(cut, 40, keep=range(n // 2))), ("HD DATA file, the rest", message(cut, 40, keep=range(n // 2, n)))]
    import dataclasses
    air += [("HD DATA text for another station", dataclasses.replace(message(O.text("not for you"), 60), dst=0x777))]
    sdr = []
    mon = hd.HdMonitor(48000, 0, label="SYNTHETIC", on_event=sdr.append)
    rig, steps, pcm = Rig(), [], []
    run = rig.r.run
    rig.r.run = lambda x: (pcm.append(run(x)), pcm[-1])[1]
    seen = 0
    for i, (name, part) in enumerate(air):
        z = signal(part, cn0=a.cn0, seed=i)
        pcm.clear()
        k = len(sdr)
        rig.hear(P.tap(z))
        rig.quiet(1.5)
        mon.feed(z)
        mon.feed(np.zeros(48000, np.complex64))
        got = rig.s.received()
        mail = [O.unpack(o).kind_name for _, o in rig.r.mails()]
        steps.append({"on_the_air": name, "seconds": round(z.size / 48000, 1), "speaker": bool(np.any(np.concatenate(pcm))), "radio_messenger": mail,
                      "computer": [f"{g['kind']} from {g['from']}" for g in got[seen:]], "computer_receiving": len(rig.s.snapshot()["receiving"]),
                      "sdr": [e["event"] + (":" + e["state"] if e.get("state") else "") for e in sdr[k:]]})
        seen = len(got)
        print(f"{name:36} speaker={'yes' if steps[-1]['speaker'] else 'no ':3} radio={mail or '-'}  computer={steps[-1]['computer'] or '-'}"
              f"{' (part held)' if steps[-1]['computer_receiving'] else ''}  sdr={[x for x in steps[-1]['sdr'] if 'OBJECT' in x or 'CALL_END' in x] or '-'}")
        if a.out and name.startswith("HD voice"):
            a.out.mkdir(parents=True, exist_ok=True)
            with wave.open(str(a.out / "hd_voice_firmware.wav"), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", ""))
                w.writeframes(np.concatenate(pcm).astype("<i2").tobytes())
    want = {o.pack() for o in objs.values()}
    have = {rig.s.received_object(g["id"]).pack() for g in rig.s.received()}
    ok = want == have
    m17 = sum(e[0] == "m17_packet" for e in rig.r.events())
    stats = rig.r.data()
    rig.s.close()
    rig.r.done()
    print(f"computer: {len(have)} of {len(want)} objects, {'byte for byte the same' if ok else 'NOT THE SAME'}; standard M17 packets {m17}; radio's answers withheld "
          f"{stats['withheld']}; {ME} heard {YOU}. SIMULATION, nothing was transmitted")
    if a.out:
        (a.out / "demo.json").write_text(json.dumps({"label": "SIMULATION", "all_objects_same": ok, "m17_packets": m17, "radio": stats, "steps": steps}, indent=1, ensure_ascii=False) + "\n")
    return not (ok and m17 == 1)


if __name__ == "__main__":
    sys.exit(main())
