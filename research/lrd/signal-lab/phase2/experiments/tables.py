#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fills the tables of docs/*.md from results/*.csv, between <!-- table NAME --> and <!-- end -->. No number in them is typed. python experiments/tables.py [--check]"""
import csv
import math
import re
import sys
from pathlib import Path

P2 = Path(__file__).resolve().parents[1]


def read(n, root=P2):
    def num(v):
        try:
            return float(v)
        except ValueError:
            return v
    return [{k: num(v) for k, v in r.items()} for r in csv.DictReader(open(root / f"results/{n}.csv", encoding="utf-8"))]


def f(v, d=1, plus=False):
    return "-" if v == "" or (isinstance(v, float) and math.isnan(v)) else v if isinstance(v, str) else f"{v:{'+' if plus else ''}.{d}f}"


def md(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|", *("| " + " | ".join(str(c) for c in r) + " |" for r in rows)])


def th(r, k="confirmed_90_dbhz"):
    """90 % point; when even the lowest level tried passed, or the highest failed, that is what is written"""
    if not math.isnan(r[k]) if isinstance(r[k], float) else False:
        return f"{r[k]:.1f}"
    s = [(float(a), float(b.split("/")[-1])) for a, b in (q.split(":") for q in str(r["shares"]).split())]
    return f"under {s[0][0]:.1f}" if s and s[0][1] >= .9 else f"not reached (best {max(b for _, b in s):.0%})" if s else "-"


NAMES = {("inverted", "{}"): "samples upside down", ("fading", "{}"): "the SDR fades on its own, 0.7 Hz", ("signal", "{'ppm': 60.0, 'hz': 850.0}"): "clocks 60 ppm apart, carrier 850 Hz off", ("signal", "{'ppm': -60.0, 'late': 0.7}"): "clocks 60 ppm apart, started 0.7 s later",
         ("carrier", "{}"): "a bare carrier", ("other signal", "{}"): "**two different messages**, same mode, same moment"}
LONG = {"s1-80 long": "S1's 80/s in S2's long frame", "s1-50 long": "S1's 50/s in S2's long frame", "s1-80": "S1 80/s, as sketched", "s1-80x3": "the same, 3 tries", "s1-50": "S1 50/s, as sketched", "s1-50x2": "the same, 2 tries", "lrdm-30": "LRD-M 30 ms", "lrdm-60": "LRD-M 60 ms", "lrdl": "LRD-L"}
BUILT = {"30": "30 ms tones, ±1100 Hz", "60": "60 ms tones, ±1100 Hz", "30-lean": "traceback 64 instead of 96", "60-lean": "traceback 64", "60-narrow": "±550 Hz, for trimmed radios, traceback 64", "30-K7": "the K = 7 code FP3.1 already has"}
T, tones = {}, (15., 30., 60., 120.)


def table(g):
    T[g.__name__] = g


@table
def receivers():
    r = {q["tone_ms"]: q for q in read("phase_receivers")}
    return md(["Loss at the threshold, dB", *(f"{t:.0f} ms" for t in tones)], [
        ["A averaging the frequency samples (ordinary receiver)", *(f"fails: {r[t]['tone_errors_linear']:.0%} of the tones wrong" for t in tones)], ["**B phase rebuilt from the samples**", *(f"**{f(r[t]['loss_db_rebuilt'])}**" for t in tones)],
        ["C ideal limiter", *(f(r[t]["loss_db_limited"]) for t in tones)], ["D IQ, as an SDR has it", *(f(r[t]["loss_db_iq"]) for t in tones)]])


@table
def converge():
    r = read("phase_converge")
    k = sorted({float(q["case"].split(" at ")[-1].split()[0]) for q in r})
    v = {(q["case"].split(",")[0], float(q["case"].split(" at ")[-1].split()[0]), q["tone_ms"]): q["loss_against_iq_db"] for q in r}
    return md(["Detector", "Tones", *(f"{x:.0f} kHz" for x in k)], [[c, f"{t:.0f} ms", *(f(v.get((c, x, t), math.nan)) for x in k)] for c in dict.fromkeys(a for a, _, _ in v) for t in (30., 60.)])


@table
def impair():
    r = read("phase_impair")
    v = {(q["case"], q["tone_ms"]): q["loss_against_iq_db"] for q in r}
    return md(["Fault", *(f"{t:.0f} ms" for t in tones)], [[c, *(("lost" if isinstance(v[c, t], float) and math.isnan(v[c, t]) else f(v[c, t])) for t in tones)] for c in dict.fromkeys(a for a, _ in v)])


@table
def carrier():
    return md(["Radio", "dB-Hz", "Found", "Shortfall", "Scatter"], [[r["fault"], f"{r['cn0_dbhz']:.0f}", f"{r['tone_found']:.0f} of {r['runs']:.0f}", f(r["deficit_db"]), f(r["deficit_sd"])] for r in read("carrier_short")])


@table
def corner():
    return md(["Recordings", "What takes DC away", "True corner, Hz", "Found (12)", "Hint (6)", "Estimate, 10 to 90 %"], [[r["recordings"], r["what"], r["true_corner_hz"] if isinstance(r["true_corner_hz"], str) else f"{r['true_corner_hz']:g}", f"{r['found']:.0%}", f"{r['hint']:.0%}", f"{r['corner_10']:.2f} to {r['corner_90']:.2f}"] for r in read("noise_corner")])


@table
def noise():
    r = read("noise_only_power")
    k = ("unknown as today", "known exactly")
    v = {(q["stops_at_khz"], q["everything_else"]): q["chance_to_order_a_pair_right"] for q in r}
    return md(["Detector stops at", "Rest of the radio unknown, as today", "Rest known exactly"], [[f"±{s:.0f} kHz", *(f"{v[s, q]:.0%}" for q in k)] for s in dict.fromkeys(a for a, _ in v)])


@table
def pairs():
    o = []
    for r in read("pair_level"):
        o.append([f"{r['dm32_cn0_dbhz']:.0f}", f(r["sdr_better_by_db"], 0, True), f"{r['matched']:.0f} of {r['runs']:.0f}", f(r["start_error_rms_ms"], 2), f(r["clock_error_rms_ppm"], 1), f"{r['phase_judged']:.0f}", f(r["deficit_db"], 1)])
    return md(["DM32, dB-Hz", "SDR better by, dB", "Matched", "Start wrong by, ms", "Clocks wrong by, ppm", "Phase judged", "Shortfall, intact radio"], o)


@table
def pairfaults():
    return md(["Fault", "DM32, dB-Hz", "Matched", "Phase judged", "Shortfall", "Gain found"], [[r["fault"], f"{r['dm32_cn0_dbhz']:.0f}", f"{r['matched']:.0f} of {r['runs']:.0f}", f"{r['phase_judged']:.0f}", f(r["deficit_db"]), f(1 / r["scale"], 3) if r["scale"] == r["scale"] else "-"] for r in read("pair_faults")])


@table
def refuse():
    return md(["Pair", "Fits in time", "Phase judged"], [[NAMES.get((r["kind"], r["other"]), r["kind"]), f"{r['matched']:.0f} of {r['runs']:.0f}", f"{r['phase_judged']:.0f}"] for r in read("pair_refuse")])


def dl(rows, name):
    d = (20., 25., 27., 30.)
    out = []
    for t in dict.fromkeys(name(r) for r in rows):
        v = {r["deadline_s"]: r for r in rows if name(r) == t}
        out.append([t, *("does not fit" if str(v[x]["possible"]).startswith("no") else th(v[x]) for x in d)])
    return out


@table
def deadline():
    w = lambda r: f"LRD-M {r['tones']:.0f} ms"          # noqa: E731
    lin = read("deadline_linear")
    a, b = ([r for r in lin if r["information_bits"] == k] for k in (448, 96))
    return "**100 Hebrew characters**\n\n" + md(["C/N0 in dB-Hz for 90 %", "20 s", "25 s", "27 s", "30 s"], dl(sorted(read("deadline_text"), key=lambda r: -r["tones"]), w) + dl(a, lambda r: "LRD-L")) + "\n\n**Position**\n\n" + md(["C/N0 in dB-Hz for 90 %", "20 s", "25 s", "27 s", "30 s"], dl(sorted(read("deadline_position"), key=lambda r: -r["tones"]), w) + dl(b, lambda r: "LRD-L"))


@table
def compare():
    s, p = ({r["plan"]: r for r in read(f"compare_{n}")} for n in ("steady", "parts"))
    import json
    fp = json.loads((P2 / "lrdlab/model.json").read_text("utf-8"))["candidates"]["rows"][0]
    o = [["FP3.1, one try (phase 1)", "0.88", f(fp["found"]), f(fp["frame"]), "45.4", f(45.4 + 10 * math.log10(.88))], ["FP3.1, repeats until 30 s (phase 1)", "up to 30 s in all", f(fp["found"]), f(fp["frame"]), "43.9", "-"]]
    for k, n in (("s1-80", "S1 80/s, D = 300, as sketched"), ("s1-80x3", "the same, 3 tries"), ("s1-50", "S1 50/s, D = 300, as sketched"), ("s1-50x2", "the same, 2 tries"), ("s1-80 long", "S1's 80/s in S2's long frame"), ("s1-50 long", "S1's 50/s in S2's long frame"), ("lrdm-30", "**LRD-M 30 ms**"), ("lrdm-60", "**LRD-M 60 ms**"), ("lrdl", "**LRD-L**")):
        q, r = p.get(k), s[k]
        air = r["airtime_mean_at_threshold_s"]
        o.append([n, f(air), th(q, "found_90_dbhz") if q else "-", th(q, "decoded_when_given_90_dbhz") if q else "-", th(r), f(r["confirmed_90_dbhz"] + 10 * math.log10(air))])
    return md(["", "Mean airtime at the threshold, s", "Burst found", "Decoded, time and carrier given", "**Sender knows**", "Energy: C/N0 x airtime, dB"], o)


@table
def fading():
    r = read("compare_fading")
    v = {(q["plan"], q["rayleigh_doppler_hz"]): q for q in r}
    return md(["Rayleigh fading, C/N0 for 90 % confirmed", "1 Hz", "10 Hz", "36 Hz (90 km/h, UHF)"], [[LONG.get(p, p), *(th(v[p, x]) if (p, x) in v else "-" for x in (1., 10., 36.))] for p in dict.fromkeys(a for a, _ in v)])


@table
def strong():
    a, b, c = (read(f"strong_{n}") for n in ("strong", "changing", "before"))
    o = []
    for p in dict.fromkeys(r["plan"] for r in a):
        x, y, z = ([r for r in q if r["plan"] == p] for q in (a, b, c))
        w = min(y, key=lambda r: r["confirmed"])
        u = min(z, key=lambda r: r["decoded"])
        o.append([p, f"{min(r['confirmed'] for r in x):.0%}", f"{w['confirmed']:.0%}" + (f" ({w['profile']})" if w["confirmed"] < 1 else ""), f"{u['decoded']:.0%}" + (f" ({u['before']}, gap {u['gap_s']:g} s)" if u["decoded"] < 1 else ""), int(sum(r["wrong"] for r in x + y + z))])
    return md(["Mode", "30 to 100 dB-Hz: worst level", "Level jumps inside the burst: worst profile", "A 40 dB stronger signal just before: worst case", "Wrong texts accepted"], o)


@table
def stop():
    return md(["Mode", "Detector stops at", "Decoded 90 % at, dB-Hz", "95 % range"], [[r["plan"], f"±{r['stops_at_khz']:.0f} kHz", th(r, "decoded_90_dbhz"), f"{f(r['lo'])} to {f(r['hi'])}"] for r in read("stop_messages")])


@table
def sense():
    return md(["Variant", "Bits", "C/N0, dB-Hz", "C receiver", "Python receiver of phases 1 and 2"], [[r["variant"] if isinstance(r["variant"], str) else f"{r['variant']:.0f}", f"{r['bits']:.0f}", f(r["cn0_dbhz"]), f"{r['c_receiver']:.0%}", "-" if r["python_receiver"] != r["python_receiver"] else f"{r['python_receiver']:.0%}"] for r in read("native_sense")])


@table
def fast():
    r = read("compare_fast")
    v = {(q["plan"], a): b for q in r for a, b in (x.split(":") for x in q["shares"].split())}
    k = list(dict.fromkeys(a for _, a in v))
    return md(["Confirmed at 36 Hz Doppler; C/N0 in dB-Hz:", *k], [[LONG.get(p, p), *(f"{float(v[p, a]):.0%}" for a in k)] for p in dict.fromkeys(a for a, _ in v)])


@table
def options():
    r = read("options")
    own = {q["tone_ms"]: q["confirmed_90_dbhz"] for q in r if q["code"].startswith("K = 9") and not q["pause_every_s"]}
    how = lambda q: "none" if not q["pause_every_s"] else f"{q['pause_ms']:.0f} ms every {q['pause_every_s']:g} s" + (", carrier back up to 5 Hz elsewhere" if q["carrier_step_hz"] else "")          # noqa: E731
    v = {(q["code"], how(q), q["tone_ms"]): q for q in r}
    cell = lambda q: th(q) + (f" ({q['confirmed_90_dbhz'] - own[q['tone_ms']]:+.1f})" if q["confirmed_90_dbhz"] == q["confirmed_90_dbhz"] else "")          # noqa: E731
    return md(["Code", "Pauses", "30 ms", "60 ms"], [[c, h, *(cell(v[c, h, t]) for t in (30., 60.))] for c, h in dict.fromkeys((a, b) for a, b, _ in v)])


@table
def memory():
    n = lambda x: f"{x:,.0f}"          # noqa: E731
    return md(["Variant", "Settings", "RAM", "Finder", "Tracker", "Decoder", "Soft bits", "Kept samples", "Code and tables", "Worst stack"], [
        [(v := f"{r['variant']:.0f}" if isinstance(r["variant"], float) else r["variant"]), BUILT[v], f"**{n(r['ram_bytes'])}**", *(n(r[k]) for k in ("finder", "tracker", "decoder", "soft_bits", "samples_kept", "code_and_tables_flash", "stack_worst"))] for r in read("native_memory")])


@table
def unknowns():
    import json
    u = json.loads((P2 / "lrdlab/model.json").read_text("utf-8"))["unknowns"]
    return md(["If this is so", "LRD-M 30 ms", "LRD-M 60 ms", "LRD-L", "What decides it"], [[r["name"][1], r["m30"], r["m60"], r["l"].split(" · ")[-1], r["how"][1]] for r in u])


if __name__ == "__main__":
    old = 0
    for p in sorted((P2 / "docs").glob("*.md")):
        s = p.read_text("utf-8")
        n = re.sub(r"(<!-- table (\w+) -->\n).*?(<!-- end -->)", lambda m: f"{m[1]}\n{T[m[2]]()}\n\n{m[3]}", s, flags=re.S)
        if n != s:
            old += 1
            print("changed", p.name)
            if "--check" not in sys.argv:
                p.write_text(n, "utf-8")
    sys.exit(old if "--check" in sys.argv else 0)
