#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Vehicle-channel study of the real receivers (SYNTHETIC IQ, no RF). Separates three things, per scenario and CNR:
  frame LOSS        a voice frame the receiver did not deliver (concealed; known to the receiver)
  frame CORRUPTION  a voice frame delivered as trusted whose bytes differ from what was sent (M17 stream frames carry NO CRC)
  FALSE DELIVERY    a packet message accepted by the real decoder + SDK with different text than was sent (the packet CRC-16
                    and the VD CRC-16 are the guard; counted over `--packets` per cell)
Scenarios use UHF 435 MHz Doppler (fd = v/c * f): 30 km/h 12 Hz, 60 km/h 24 Hz, 120 km/h 48 Hz, 200 km/h 81 Hz, with short vehicle
delay spreads (1-20 us, far below the 208 us symbol and the 200 us ISI cliff documented in KNOWN_ISSUES 14) and Rayleigh/Rician fading.
   usage: SI_TREE=<composite> python tools/system_integration/vehicle_channel.py [--seeds N] [--packets N] > out.json"""
import argparse
import cmath
import json
import math
import os
import pathlib
import sys

R = pathlib.Path(__file__).resolve().parents[2]
TREE = pathlib.Path(os.environ.get("SI_TREE") or R)
for p in (TREE / "host/sdk/python", TREE / "sdr", TREE / "datavoice", TREE / "gateway/vgw"):
    sys.path.insert(0, str(p))
os.environ.setdefault("M17LINK_LIB", str(TREE / "build/core/libm17link.so"))
from m17link_dv import e2e  # noqa: E402
from m17link_sdr import channel, synth  # noqa: E402

RATE, OFF = e2e.RATE, e2e.OFFSET
SCEN = {
    # name: (doppler Hz, rician K dB or None, multipath [(delay s, gain)], cfo Hz)
    "static_awgn": (0.0, None, [], 0.0),
    "city_30kmh_rayleigh": (12.0, None, [(2e-6, 0.4 * cmath.exp(1j * 1.0))], 1500.0),
    "city_60kmh_rayleigh_2ray": (24.0, None, [(5e-6, 0.5 * cmath.exp(1j * 2.0))], -2000.0),
    "suburb_60kmh_rician10": (24.0, 10.0, [(3e-6, 0.3)], 1000.0),
    "highway_120kmh_rician6": (48.0, 6.0, [(8e-6, 0.4)], 2500.0),
    "highway_120kmh_rayleigh": (48.0, None, [(10e-6, 0.5 * cmath.exp(1j * 0.5))], -2500.0),
    "extreme_200kmh_rayleigh_hilly": (81.0, None, [(20e-6, 0.6 * cmath.exp(1j * 3.0))], 2500.0),
}


def imp_for(name, cnr):
    fd, k, mp, cfo = SCEN[name]
    return channel.Impairments(cnr_db=cnr, cfo_hz=cfo, multipath=list(mp), fading_hz=fd, rician_k_db=k)


def voice_cell(name, cnr, seeds, clip, mode=3200):
    sent = missing = wrong = calls = bad_calls = lost_calls = 0
    for s in range(1, seeds + 1):
        r = e2e.impaired(clip, mode, imp_for(name, cnr), seed=s)
        sent += r["sent"]; wrong += r["wrong"]; missing += r["missing"]; calls += 1
        bad_calls += 1 if r["wrong"] else 0
        lost_calls += 1 if r["streams"] == 0 else 0
    return {"frames": sent, "lost": missing, "corrupted_trusted": wrong, "calls": calls, "calls_with_a_wrong_frame": bad_calls,
            "calls_not_heard": lost_calls, "loss_pct": round(100 * missing / sent, 2),
            "corruption_ppm": round(1e6 * wrong / sent, 1)}


def packet_cell(name, cnr, n):
    sys.path.insert(0, str(R / "tools/system_integration"))
    from m17link_si import world
    world.setup_paths(str(TREE))
    from m17link_vgw.radio.modem import M17Modulator
    ok = wrong = lost = 0
    for s in range(1, n + 1):
        text = f"msg {s:03d} position ok"
        air = world.Air(seed=s)
        m = M17Modulator(RATE, OFF)
        frames, _ = air.hear(m.iq(m.packet_baseband("4X5DEF", "GW1TST", synth.sms_payload(text))), imp_for(name, cnr))
        texts = [f.text for f in frames if f.text is not None]
        ok += text in texts
        wrong += bool(texts) and text not in texts
        lost += not texts
    return {"packets": n, "delivered_ok": ok, "lost": lost, "false_delivery": wrong}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=4)
    ap.add_argument("--packets", type=int, default=8)
    ap.add_argument("--cnr", default="12,18,25")
    ap.add_argument("--no-packets", action="store_true")
    a = ap.parse_args()
    clip = e2e.clip_payloads(2.0)
    rows = []
    for name in SCEN:
        for cnr in [float(x) for x in a.cnr.split(",")]:
            row = {"scenario": name, "cnr_db": cnr, "doppler_hz": SCEN[name][0], "voice_3200": voice_cell(name, cnr, a.seeds, clip)}
            if not a.no_packets:
                row["packet"] = packet_cell(name, cnr, a.packets)
            rows.append(row)
            print(json.dumps(row), file=sys.stderr)
    print(json.dumps({"label": "SYNTHETIC", "carrier_mhz": 435, "rows": rows}, indent=1))


if __name__ == "__main__":
    main()
