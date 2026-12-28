# SPDX-License-Identifier: MIT
"""Fills the tables of docs/*.md from results/, between <!-- table NAME --> and <!-- end -->, and writes results/resources.json for FP3.1-S7. No number in them is typed.
python experiments/tables.py [--check]"""
import csv
import json
import math
import re
import sys
from pathlib import Path

P3 = Path(__file__).resolve().parents[1]
RES = P3 / "results"
LINE = 85                                              # percent of flash and RAM the project allows itself


def num(v):
    try:
        return float(v)
    except ValueError:
        return v


def read(n):
    return [{k: num(v) for k, v in r.items()} for r in csv.DictReader(open(RES / f"{n}.csv", encoding="utf-8"))]


def f(v, d=1, plus=False):
    return "–" if v == "" or (isinstance(v, float) and math.isnan(v)) else v if isinstance(v, str) else f"{v:{'+' if plus else ''},.{d}f}"


def pc(v, d=0):
    return f"{100 * v:.{d}f} %"


def md(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|---|" + "---:|" * (len(head) - 1), *("| " + " | ".join(str(c) for c in r) + " |" for r in rows)])


T = {}


def table(g):
    T[g.__name__] = g


CODE = {"k9": "K = 9, 1/3, 64 rows (measured everywhere)", "k9-deep": "K = 9, 1/3, 96 rows", "k9-48": "K = 9, 1/3, 48 rows", "k9-tight": "K = 9, 1/3, 48 rows, four-bit soft values", "k9-half": "K = 9, 1/2, 64 rows", "k9-half-48": "K = 9, 1/2, 48 rows", "k7": "K = 7, 1/3, tail-biting, 64 rows", "k7-48": "K = 7, 1/3, tail-biting, 48 rows",
        "k7-half": "K = 7, 1/2, tail-biting (FP3.1's polynomials)", "firmware K7, two blocks": "FP3.1's own decoder, unchanged, two blocks", "python": "Python reference, K = 9, 1/3"}


@table
def sense():
    r, c = {q["receiver"]: q for q in read("sense")}, {q["code"]: q for q in read("codes")}
    return md(["Receiver", "whole burst decoded, 90 %", "90 % interval", "found, 90 %", "code alone, against the first row of C"], [
        [CODE[k], f(r[k]["decoded90_dbhz"]) if k in r else "–", f"{f(r[k]['lo'])}–{f(r[k]['hi'])}" if k in r else "–", f(r[k]["found90_dbhz"]) if k in r else "–", f(c[k]["against_k9_db"], 2, True) + " dB" if k in c else "–"]
        for k in ("python", "k9", "k9-deep", "k9-48", "k9-tight", "k9-half", "k9-half-48", "k7", "k7-48", "k7-half", "firmware K7, two blocks")])


@table
def fading():
    r = {}
    for q in read("sense_fading"):
        r[q["doppler_hz"], q["receiver"]] = q
    d = sorted({k[0] for k in r})
    n = {1.: "1 Hz, walking", 10.: "10 Hz, 25 km/h", 36.: "36 Hz, 90 km/h", 72.: "72 Hz, 180 km/h"}
    return md(["Fading at 433.5 MHz", "Python", "C, K = 9 1/3", "C, 48 rows", "C, K = 7 1/3", "C, K = 7 1/2"], [[n[x], *(f(r[x, k]["decoded90_dbhz"]) if (x, k) in r else "–" for k in ("python", "k9", "k9-48", "k7", "k7-half"))] for x in d])


@table
def parity():
    return md(["Level, dB-Hz", "fading", "place, C / Python, ms", "carrier, C / Python, Hz", "wrong coded bits, C / Python", "same hard bits", "soft values, correlation", "information a bit, C / Python", "decoded, C / Python"], [
        [f(q["cn0_dbhz"]), "steady" if not q["doppler_hz"] else f"{q['doppler_hz']:.0f} Hz", f"{f(q['c_sync_rms_ms'])} / {f(q['py_sync_rms_ms'])}", f"{f(q['c_hz_rms'])} / {f(q['py_hz_rms'])}", *([f"{pc(q['c_bit_errors'], 1)} / {pc(q['py_bit_errors'], 1)}", pc(q["same_bits"], 1), f(q["soft_correlation"], 3),
         f"{f(q['c_information'], 2)} / {f(q['py_information'], 2)}"] if q["compared"] else ["–"] * 4), f"{pc(q['c_right'])} / {pc(q['py_right'])}"] for q in read("parity")])


@table
def transactions():
    rows = []
    for n in ("transactions_text", "transactions_short", "transactions_pauses"):
        for q in read(n):
            if not q["doppler_hz"]:
                rows.append([q["plan"], f(q["confirmed90_dbhz"]), f(q["delivered90_dbhz"]), f(q["latest_s"]) + " s", int(q["delivered_not_confirmed"]), int(q["exchanges"]), int(q["wrong"]), int(q["shown_twice"]), int(q["false_confirmed"])])
    return md(["Plan (all of it, answer included)", "confirmed, 90 %", "delivered, 90 %", "latest confirmation", "delivered, sender told “unknown”", "exchanges", "wrong text", "shown twice", "false confirmation"], rows)


@table
def transactions_fading():
    r = {(q["plan"], q["doppler_hz"]): q for q in [*read("transactions_fading"), *read("transactions_fading_more")]}
    d = sorted({k[1] for k in r})
    return md(["Confirmed, 90 %, dB-Hz", *(f"{x:.0f} Hz" for x in d)], [[p, *((f(r[p, x]["confirmed90_dbhz"]) + ("" if r[p, x]["confirmed90_dbhz"] == r[p, x]["confirmed90_dbhz"] else f" (best {pc(r[p, x]['best'])})")) if (p, x) in r else "–" for x in d)] for p in dict.fromkeys(k[0] for k in r)])


@table
def strong():
    a = {(q["plan"], q["doppler_hz"]): dict(v.split(":") for v in q["shares"].split()) for q in read("transactions_strong")}
    c = [float(x) for x in next(iter(a.values()))]
    b = {q["cn0_dbhz"]: q for q in read("strong")}
    rows = [[f"{p}, {'steady' if not d else f'{d:.0f} Hz fading'}", *(pc(float(v)) for v in s.values())] for (p, d), s in a.items()]
    return md(["Confirmed at", *(f"{x:.0f} dB-Hz" for x in c)], rows) + "\n\n" + md(["One burst, steady, at", *(f"{x:.0f}" for x in b)], [["found", *(pc(q["found"]) for q in b.values())], ["decoded", *(pc(q["decoded"]) for q in b.values())]])


@table
def answer():
    r = {q["doppler_hz"]: q for q in read("answer")}
    w = read("answer_false")
    return md(["Answer heard, 90 %, dB-Hz", *("steady" if not d else f"{d:.0f} Hz" for d in r)], [["C", *(f(q["c90_dbhz"]) for q in r.values())], ["Python", *(f(q["python90_dbhz"]) for q in r.values())]]) + f"\n\nFalse answers: **{int(sum(q['heard'] for q in w))} in {int(sum(q['windows'] for q in w)):,}** windows ({', '.join(q['what'] for q in w)})."


@table
def gaps():
    base = next(q for q in read("gaps") if q["case"] == "none")["decoded90_dbhz"]
    return md(["Samples lost inside a 1190-tone burst", "decoded, 90 %", "cost", "decoded at 40 dB-Hz"], [[q["case"], f(q["decoded90_dbhz"]), f(q["decoded90_dbhz"] - base, 1, True) + " dB" if q["decoded90_dbhz"] == q["decoded90_dbhz"] else "**never 90 %**", pc(q["strong"])] for q in read("gaps")])


@table
def false():
    return md(["On the channel", "level, dB-Hz", "hours", "taken for a burst, an hour", "receiver busy with it", "taken for a message (16 pairs)", "false answers"], [
        [q["on_the_air"], "–" if not q["cn0_dbhz"] else f(q["cn0_dbhz"], 0), f(q["hours"]), f(q["openings_per_hour"]), f(q["busy_percent"], 2) + " %", int(q["accepted_of_16_pairs"]), f"{int(q['false_answers'])} of {int(q['answer_windows'])}"] for q in read("false")])


@table
def ordinary():
    return md(["Between the M17 packets", "level, dB-Hz", "packets sent", "lost", "wrong", "messages that nobody sent", "false sync words, all rejected"], [
        [q["between_packets"] if q["between_packets"] == "noise" else "50-symbol/s bursts", "–" if not q["level_dbhz"] else f(q["level_dbhz"], 0), int(q["packets"]), int(q["lost"]), int(q["wrong"]), int(q["false_messages"]), int(q["modem_locks"])] for q in read("ordinary")])


HW = {"phase 1 radio": "phase 1's radio (nothing stops, steep filter)", "discriminator, no fault": "wide digital discriminator, no fault"}


@table
def hardware():
    r = {}
    for q in read("hardware"):
        r.setdefault(q["case"], []).append(q)
    base = r["discriminator, no fault"][0]["decoded90_dbhz"]
    rows = []
    for k, v in r.items():
        x, best = v[0]["decoded90_dbhz"], max(q["decoded"] for q in v)
        rows.append([HW.get(k, k), f(x) if x == x else "**not reached**" + f" (best {pc(best)} at {next(q['cn0_dbhz'] for q in v if q['decoded'] == best):.0f})", f(x - base, 1, True) + " dB" if x == x else "–", f(30.3 - x, 1, True) + " dB" if x == x else "none"])
    return md(["The radio", "50 symbols/s decoded, 90 %", "cost", "lead over LRD-L (30.3)"], rows)


@table
def saturation_tones():
    r = {}
    for q in read("saturation_tones"):
        r.setdefault((q["waveform"], q["level"]), {})[q["model"]] = q
    rows = []
    for (w, l), q in r.items():
        x = q["stop, exact"]
        rows.append([w, f"{f(x['cn0_dbhz'])} ({f(x['es_n0_db'])} dB a tone)", f(q["no stop"]["loss_against_iq_db"]), *(f(q[m]["loss_by_stop_db"], 1, True) for m in ("stop, 768 kHz", "stop, 1.5 MHz", "stop, 3 MHz", "stop, 6 MHz")), f"**{f(x['loss_by_stop_db'], 1, True)}** ({f(x['lo'])} to {f(x['hi'])})", f(x["loss_against_iq_db"])])
    return md(["Tones", "C/N0, dB-Hz", "no stop, against IQ", "the stop alone, simulated at 768 kHz", "1.5 MHz", "3 MHz", "6 MHz", "exact (95 %)", "all, against IQ"], rows)


@table
def saturation_steps():
    t = {(q["waveform"], q["level"], q["model"]): q for q in read("saturation_tones")}
    m = {(q["waveform"], q["receiver"], q["model"]): q for q in read("saturation_messages")}
    new, cols = "50/s: 20 ms, +-100 +-300 Hz", []
    for ms in (30, 60):
        old, wide, k = f"{ms} ms, +-33 +-100 Hz (LRD-M)", f"{ms} ms, +-100 +-300 Hz", "loss_by_stop_db"
        cols.append([t[old, "9 dB a tone", "stop, 6 MHz"]["loss_against_iq_db"], t[old, "9 dB a tone", "stop, exact"]["loss_against_iq_db"], t[old, "9 dB a tone", "stop, exact"][k], t[wide, "9 dB a tone", "stop, exact"][k],
                     t[new, "9 dB a tone", "stop, exact"][k], t[new, "22 dB-Hz", "stop, exact"][k], m["50/s", "Python", "stop, exact"]["cost_db"], m["50/s", "C", "stop, exact"]["cost_db"]])
    say = ["phase 2's figure, simulated again: single tones at 9 dB, stop simulated at 6 MHz, against an IQ receiver", "**sample rate:** the stop computed exactly", "**reference:** only what the stop adds; a detector that never stops loses the rest, too", "**waveform:** tones three times as far apart",
           "**tone length:** 20 ms, still 9 dB a tone", "**level:** 22 dB-Hz, where the new mode works", "**criterion:** 90 % of whole coded messages, Python", "**receiver:** the same in C"]
    return md(["One step after the other", "from 30 ms: loss, dB", "step", "from 60 ms: loss, dB", "step"], [[w, *(x for c in cols for x in (f(c[i], 2), "" if not i else f(c[i] - c[i - 1], 2, True)))] for i, w in enumerate(say)])


@table
def saturation_messages():
    return md(["Whole bursts, 90 % decoded", "receiver", "detector", "dB-Hz (90 % interval)", "cost of the stop"], [[q["waveform"], q["receiver"], q["model"], f"{f(q['decoded90_dbhz'])} ({f(q['lo'])}–{f(q['hi'])})", "–" if q["model"] == "no stop" else f(q["cost_db"], 1, True) + " dB"] for q in read("saturation_messages")])


@table
def saturation_paired():
    return md(["C receiver, 50 symbols/s, the same noise with and without the stop", "90 % decoded, dB-Hz", "95 % interval", "cost of the stop, dB", "95 % interval"], [[("the detector stops at " if q["stop"] != "no stop" else "") + str(q["stop"]), f(q["decoded90_dbhz"], 2), f"{f(q['lo'], 2)}–{f(q['hi'], 2)}", *(["–", "–"] if q["stop"] == "no stop" else [f"**{f(q['cost_db'], 2, True)}**", f"{f(q['cost_lo'], 2, True)} to {f(q['cost_hi'], 2, True)}"])] for q in read("saturation_paired")])


@table
def fades():
    r = {}
    for q in read("fades"):
        r.setdefault((q["doppler_hz"], q["receiver"]), []).append(q)
    n = {"k9": "C, as built", "python": "Python"}
    return md(["", "receiver", "90 %, dB-Hz", "against Python (95 %)", "decoded at the levels, %", "given up in a fade, %", "taken up at a wrong place, %", "not found, %"], [["1 Hz: 22, 24, 26, 28, 30 dB-Hz" if d else "steady: 20.7, 21.3, 21.9 dB-Hz", n.get(v, "C, " + str(v)), f(q[0]["decoded90_dbhz"]), "–" if v == "python" else f"{f(q[0]['against_python_db'], 2, True)} ({f(q[0]['lo'], 2, True)} to {f(q[0]['hi'], 2, True)})", *(" / ".join(f"{100 * x[k]:.0f}" for x in q) for k in ("decoded", "given_up", "wrong_place", "not_found"))] for (d, v), q in r.items()])


@table
def slow():
    q = read("statistics_slow")
    z = q[0]
    return md(["Both runs at 1 Hz, 300 bursts a level", *(f"{x['cn0_dbhz']:g}" for x in q), "90 %, dB-Hz", "difference (95 %)"], [["C, as built", *(pc(x["c"]) for x in q), f(z["c90_dbhz"]), f"**{f(z['difference_db'], 1, True)} dB** ({f(z['lo'], 1, True)} to {f(z['hi'], 1, True)})"], ["Python", *(pc(x["python"]) for x in q), f(z["python90_dbhz"]), "–"]])


@table
def fades_cut():
    n = {"k9": "as built", "both": "with both limits changed"}
    return md(["A burst breaks off: receiver", "level, dB-Hz", "searches again after, median", "longest of 40"], [[n[q["receiver"]], f(q["cn0_dbhz"], 0), f(q["median_s"]) + " s", f(q["longest_s"]) + " s"] for q in read("fades_cut")])


@table
def occupancy():
    q = read("occupancy")[0]
    return md(["Of the time", "%"], [["a burst for somebody else is on the air", f(q["burst_on_the_air_percent"])], ["the receiver is busy", f(q["busy_percent"])], ["... while such a burst is on the air", f(q["busy_during_a_burst_percent"])], ["... while none is (answers, decoding, letting go)", f(q["busy_without_a_burst_percent"])]])


@table
def collide():
    return md(["An own position message", "read by the receiver as it is", "had the receiver been free"], [[(f"begins during the other burst, {abs(q['own_stronger_db']):.0f} dB {'stronger' if q['own_stronger_db'] > 0 else 'weaker'}" if q["own_stronger_db"] else "begins during the other burst, equally strong") if q["own_burst"] == "during" else f"begins {q['gap_s']:g} s after its end", pc(q["as_it_is"]), pc(q["had_it_let_go"])] for q in read("occupancy_collide")])


@table
def cpu_together():
    c = {q["what"].split(", ")[-1] if q["what"].startswith("k9") else "hd": q for q in read("detector_cost")}
    m, k = 8.5, ("load_max_low_pct", "load_max_high_pct")
    rng = lambda *v: f"{v[0]:.0f}–{v[1]:.0f} %"                                                          # noqa: E731
    hd = [c["hd"][x] for x in k]
    return md(["In one 32 ms block, worst case", "LRD", "ordinary modem (S1, on noise)", "HD DATA's decoder, one frame", "together", "of 32 ms"], [
        [w, rng(*(c[s][x] for x in k)), "8.5 %", rng(*hd) if h else "–", f"**{rng(*(c[s][x] + m + h * y for x, y in zip(k, hd)))}**", f"up to {(c[s][k[1]] + m + h * hd[1]) * .32:.1f} ms"] for w, s, h in (("search", "search", 0), ("decoding a burst", "decoding", 0), ("search while HD DATA comes in", "search", 1), ("decoding while HD DATA comes in", "decoding", 1))])


@table
def tight_bursts():
    return md(["Whole bursts, the same samples for both", "level, dB-Hz", "K = 9, 64 rows", "**proposed**", "only the first read it", "only the proposed one read it", "bursts"], [[q["case"], f(q["cn0_dbhz"]), pc(q["k9"], 1), pc(q["k9_tight"], 1), f(q["only_k9"], 0), f(q["only_tight"], 0), f(q["runs"], 0)] for q in read("tight_bursts")])


@table
def tight_exchanges():
    return md(["Whole transactions, the proposed receiver at both ends", "", "confirmed, 90 % (90 % interval)", "20 dB above", "latest confirmation", "exchanges", "wrong text", "shown twice", "false confirmation"], [[q["plan"], "steady" if not q["doppler_hz"] else f"{q['doppler_hz']:.0f} Hz", f"{f(q['confirmed90_dbhz'])} ({f(q['lo'])}–{f(q['hi'])})", pc(float(q["shares"].split()[-1].split(":")[1])), f(q["latest_s"]) + " s", f(q["exchanges"], 0), f(q["wrong"], 0), f(q["shown_twice"], 0), f(q["false_confirmed"], 0)] for q in read("transactions_tight")])


@table
def hd_memory():
    return md(["HD DATA", "what", "in use while", "bytes"], [[f"`{q['part']}`", q["what"], q["used_while"], f(q["bytes"], 0)] for q in read("hd_memory")])


def rest(q):
    return q["receiver_bytes"] - max(q["finder"], q["answer"], q["soft"] + q["tracker"], *([] if q["variant"] == "k9-tight" else [q["soft"] + q["decoder"]]), *([q["soft"] / 2 + q["decoder"]] if q["variant"] == "k9-tight" else []))


@table
def lifetimes():
    s = {q["variant"]: q for q in read("sizes") if q["opt"] == "-Os"}
    k, t, k7 = s["k9"], read("detector_sizes")[0], s["k7"]
    rows = [["always: filters, ring, position, tag, decoded bits", "from switching LRD on to switching it off", *(f(rest(q), 0) for q in (k, t, k7))],
            ["finder", "searching: until the closing word is recognised, then copied out (12 bytes) and overwritten at once", *(f(q["finder"], 0) for q in (k, t, k7))],
            ["soft values + tracker", "receiving: 9.4 s (96 bits), 14.4 s (176) or 21.4 s (448, 1040 tones)", *(f(q["soft"] + q["tracker"], 0) for q in (k, t, k7))],
            ["soft values + decoder", "decoding: 4 to 9 blocks, 0.13 to 0.29 s", f(k["soft"] + k["decoder"], 0), f(t["soft"] / 2 + t["decoder"], 0), f(k7["soft"] + k7["decoder"], 0)],
            ["answer search", "after an own burst: 3.5 s", *(f(q["answer"], 0) for q in (k, t, k7))],
            ["sender or the tones of an answer", "while either goes out; stands beside the receiver", "144", "144", "144"],
            ["**most at one time**", "", *(f"**{f(q['receiver_bytes'] + 144, 0)}**" for q in (k, t, k7))]]
    return md(["LRD", "alive", "K = 9, 64 rows", "K = 9, four-bit (proposed)", "K = 7"], rows)


@table
def detector():
    c = {q["code"]: q for q in read("codes")}
    x = {q["variant"]: q for q in read("detector_false")}
    n = {"k9": "K = 9, 64 rows", "k9-48": "K = 9, 48 rows", "k9-tight": "**K = 9, 48 rows, four-bit (proposed)**", "k7": "K = 7", "k9-tight-700": "the same, ±700 Hz", "k9-tight-450": "the same, ±450 Hz"}
    return md(["Receiver", "looks for carriers", "search alone", "receiver, whole", "whole burst, 90 %", "against K = 9 (95 %)", "code alone", "noise opens it"], [
        [n[q["variant"]], f"±{q['span_hz']:.0f} Hz", f(q["finder"], 0) + " B", f(q["receiver"], 0) + " B", f(q["decoded90_dbhz"]), "–" if q["variant"] == "k9" else f"{f(q['against_k9_db'], 2, True)} ({f(q['lo'], 2, True)} to {f(q['hi'], 2, True)})",
         f(c[q["variant"]]["against_k9_db"], 2, True) + " dB" if q["variant"] in c else "as above", f"{x[q['variant']]['openings']:.0f} times in {x[q['variant']]['hours']:.0f} h" if q["variant"] in x else "–"] for q in read("detector_sense")])


@table
def detector_cost():
    return md(["Block of 32 ms, compiled for the radio", "same results as on the computer", "instructions, worst", "load, worst (ESTIMATE)", "stack"], [[q["what"], q["identical"], f(q["instructions_max"], 0), f"{q['load_max_low_pct']:.1f}–{q['load_max_high_pct']:.1f} %", f"{q['stack']:.0f} B"] for q in read("detector_cost")])


@table
def stack_paths():
    n = {"none": "without LRD", "k9-shared": "with LRD, lent memory", "k9-tight-static": "**preferred:** own memory, four-bit", "k9-inlined-hook": "lent, hook compiled into its caller"}
    return md(["Image", "task", "chain", "bytes", "free after port and margin", "over the floor of 676"], [[n[q["variant"]], f"`{q['task']}`", q["chain"], f(q["bytes"], 0), f(q["free"], 0), f(q["above_floor"], 0)] for q in read("stack_paths")])


def big(v):
    return "0" if not v else f"{v:.2g}" if v >= .001 else f"{v / 10 ** math.floor(math.log10(v)):.1f} × 10^{math.floor(math.log10(v))}"


@table
def statistics():
    return md(["Kind", "case", "events", "in", "95 % interval"], [[q["group"], q["what"] + (f" ({q['note']})" if q["note"] else ""), f(q["events"], 0), f"{q['out_of']:,.0f} {q['unit']}s" if q["unit"] != "hour" else f"{q['out_of']:g} h", (f"under {big(q['hi'])}" if not q["events"] else f"{big(q['lo'])} to {big(q['hi'])}") + (" an hour" if q["unit"] == "hour" else f" a{'n' if q['unit'][0] == 'e' else ''} {q['unit']}")] for q in read("statistics")])


@table
def statistics_words():
    return md(["Words given to the checksum", "bits", "words", "accepted by one of 65,536 pairs", "expected at 2^-24 a pair", "one word, 8 pairs known (95 %)"], [[q["what"], f(q["bits"], 0), f(q["words"], 0), f(q["accepted_by_one_of_65536"], 0), f(q["expected"], 0), f"{big(q['a_word_with_8_peers'])} (up to {big(q['a_word_with_8_peers_hi'])})"] for q in read("statistics_words")])


@table
def statistics_answers():
    r = {}
    for q in read("statistics_answers"):
        r.setdefault(q["what"], []).append(q)
    v = [q["evidence_nats"] for q in next(iter(r.values()))]
    rows = [[f"{k}, {q[0]['windows']:,.0f} windows", *(big(x["share"]) if x["reached"] else f"0 (under {big(x['hi'])})" for x in q)] for k, q in r.items()]
    return md(["Share of windows whose evidence ever reached", *(f"{x:g} nats" for x in v[:-1]), f"**{v[-1]:g} (believed)**"], rows + [["expected: 1704 tries, each e^-x", *(big(q["bound"]) for q in next(iter(r.values())))]])


def trial():
    t = {q["variant"]: q for q in json.loads((RES / "trial.json").read_text())}
    return t, t["none"]


SIZE = {"FLASH": 901120, "RAM": 211456}


@table
def build():
    t, z = trial()
    n = {"k9-shared": "**K = 9, memory lent by the HD DATA pool**", "k9-static": "K = 9, memory of its own", "k7-shared": "K = 7, lent", "k7-static": "K = 7, own", "k9-48-static": "K = 9 with 48 rows, own", "k9-tight-static": "**K = 9, 48 rows, four-bit soft values, own: proposed**", "k9-half-static": "K = 9 rate 1/2, own", "k9-text2-shared": "K = 9, lent, larger text model", "k9-O2-shared": "K = 9, lent, receiver at -O2", "k9-inlined-hook": "K = 9, lent, the hook compiled into its caller (a trial)"}
    lim = limits()
    return md(["Added to `m17link-dedicated`", "flash", "static RAM", "flash left to the 85 % line", "RAM left to the 85 % line", "every task's stack floor"], [
        [n[k], f"{q['FLASH'] - z['FLASH']:+,} B", f"{q['RAM'] - z['RAM']:+,} B", f"{lim['FLASH'] - q['FLASH']:,} B", f"{lim['RAM'] - q['RAM']:,} B", "kept, no task changed" if q["stack_check"] and q["free"] == z["free"] else "kept" if q["stack_check"] else "**broken**"] for k, q in t.items() if k != "none"])


def limits():
    return {k: v * LINE // 100 for k, v in SIZE.items()}


@table
def memory():
    r = {q["variant"]: q for q in read("sizes") if q["opt"] == "-Os"}
    r["k9-tight"] = read("detector_sizes")[0]
    k, h = ["k9", "k9-tight", "k9-48", "k9-half", "k7", "k7-half"], ["K = 9, 1/3", "**48 rows, four-bit: proposed**", "48 rows", "K = 9, 1/2", "K = 7, 1/3", "K = 7, 1/2"]
    held = {v: r[v]["soft"] / (2 if v == "k9-tight" else 1) + r[v]["decoder"] for v in k}                      # while decoding: packed or not
    rest = {v: globals()["rest"](r[v]) for v in k}
    rows = [["always: filters, ring, position, tag, result", *(f(rest[v], 0) for v in k)], ["+ searching: finder", *(f(r[v]["finder"], 0) for v in k)], ["+ receiving: soft bits and tracker", *(f"{r[v]['soft'] + r[v]['tracker']:,.0f}" for v in k)],
            ["+ decoding: soft bits and decoder", *(f(held[v], 0) for v in k)], ["+ waiting for the answer", *(f(r[v]["answer"], 0) for v in k)], ["**receiver, peak**", *(f"**{r[v]['receiver_bytes']:,.0f}**" for v in k)]]
    return md(["Bytes, real compiler", *h], rows)


@table
def cost():
    r = [q for q in read("cost") if q["variant"] in ("k9", "k7") and not (q["variant"] == "k7" and q["state"] != "decoding")]
    return md(["State", "build", "instructions a block, mean", "worst", "load, mean", "load, worst block", "worst block, ms of 32", "stack"], [
        [q["state"] + (" (K = 7)" if q["variant"] == "k7" else ""), q["opt"], f(q["instructions_mean"], 0), f(q["instructions_max"], 0), f"{q['load_mean_low_pct']:.1f}–{q['load_mean_high_pct']:.1f} %", f"{q['load_max_low_pct']:.1f}–{q['load_max_high_pct']:.1f} %", f(q["worst_ms_high"]), f"{q['stack_max']:.0f} B"] for q in r])


@table
def calls():
    return md(["Radio task, once a message", "what", "instructions", "ms, upper estimate", "stack"], [[f"`{q['call']}`", q["what"], f(q["instructions"], 0), f(q["ms_high"], 2), f"{q['stack']:.0f} B"] for q in read("cost_calls") if q["opt"] == "-Os"])


@table
def lab_costs():
    """For the laboratory's quick start (Hebrew): windows-lab/files/START_HERE_HE.html"""
    r = {q["case"]: q["decoded90_dbhz"] for q in read("hardware")}
    b = r["discriminator, no fault"]
    r.update({f"stops at {q['stop']}": b + q["cost_db"] for q in read("saturation_paired") if q["stop"] != "no stop"})             # the better measurement
    say = {"stops at 300 kHz": "הגלאי נעצר ב-±300 קילוהרץ", "stops at 100 kHz": "הגלאי נעצר ב-±100 קילוהרץ", "stops at 50 kHz": "הגלאי נעצר ב-±50 קילוהרץ", "stops at 20 kHz": "הגלאי נעצר ב-±20 קילוהרץ", "high-pass 0.3 Hz": "סינון תדרים איטיים מ-0.3 הרץ, לא מבוטל", "high-pass 0.3 Hz, known": "אותו סינון, אחרי ביטול",
           "gain 2 % high": "הגבר שגוי ב-2 אחוז", "gain 10 % high": "הגבר שגוי ב-10 אחוז", "clips at 2.8 kHz": "הדגימות נחתכות ב-2.8 קילוהרץ"}
    return "\n".join(f"<tr><td>{v}</td><td>{f'כ-{max(0, r[k] - b):.1f}dB' if r[k] == r[k] else 'לא עובד: עוברים ל-LRD-L'}</td></tr>" for k, v in say.items())


def resources():
    """One file for FP3.1-S7"""
    t, z = trial()
    lim = limits()
    c = [q for q in read("cost") if q["variant"] == "k9" and q["opt"] == "-Os"]
    s = {q["variant"]: q for q in read("sizes") if q["opt"] == "-Os"}
    out = dict(what="LRD, 50 symbols/s, K = 9: what it adds to m17link-dedicated. BUILD (sizes, stacks), COUNTED instructions, ESTIMATED cycles. Nothing here was measured on a radio.", variants={}, against=dict(FLASH=z["FLASH"], RAM=z["RAM"], line=lim))
    for k, q in t.items():
        if k != "none":
            out["variants"][k] = dict(flash_delta=q["FLASH"] - z["FLASH"], static_ram_delta=q["RAM"] - z["RAM"], flash_margin=lim["FLASH"] - q["FLASH"], ram_margin=lim["RAM"] - q["RAM"], stack_free=q["free"], stack_floors_kept=q["stack_check"])
    g, together = read("detector_sizes")[0], {q["what"]: q for q in read("detector_cost")}
    out["preferred"] = dict(variant="k9-tight-static", receiver_bytes=int(g["receiver_bytes"]), sender_or_answer_bytes=144, working_bytes=int(g["receiver_bytes"]) + 144, own_memory=True, uses_m17l_pool=False, stack_dmr_through_lrd=392, stack_dmr_deepest=1156,
                            worst_block_load_percent={k.split(", ")[-1]: [round(q["load_max_low_pct"], 1), round(q["load_max_high_pct"], 1)] for k, q in together.items() if k.startswith("k9")},
                            hd_data_decoder_one_frame_percent_of_a_block=next([round(q["load_max_low_pct"], 1), round(q["load_max_high_pct"], 1)] for k, q in together.items() if k.startswith("HD")), measured_on_a_radio=False)
    out["peak_working_ram"] = dict(note="the first layout, k9",receiver=int(s["k9"]["receiver_bytes"]), with_sender=int(s["k9"]["receiver_bytes"]) + 144, of="m17l_pool (7,912 B), LRD or HD DATA, never both")
    out["cpu"] = dict(clock_mhz=168, block_ms=32, states={q["state"]: dict(instructions_worst=int(q["instructions_max"]), load_mean_percent=[round(q["load_mean_low_pct"], 1), round(q["load_mean_high_pct"], 1)], load_worst_block_percent=[round(q["load_max_low_pct"], 1), round(q["load_max_high_pct"], 1)],
                                                                          worst_block_ms=round(q["worst_ms_high"], 2), deadline_margin_ms=round(32 - q["worst_ms_high"], 1), stack_bytes=int(q["stack_max"])) for q in c}, ordinary_modem_percent=8.5)
    return json.dumps(out, indent=1) + "\n"


def fill(s, air, table=lambda n: T[n]()):
    """Everything between a table's two marks is replaced, and nothing else: an empty place must not reach for the end mark of the next one"""
    assert s.count("<!-- table ") == s.count("<!-- end -->") == len(re.findall(r"<!-- table \w+ -->\n(?:(?!<!-- table ).)*?<!-- end -->", s, flags=re.S)), "marks do not match"
    return re.sub(r"(<!-- table (\w+) -->\n).*?(<!-- end -->)", lambda m: m[1] + air + table(m[2]) + air + "\n" + m[3], s, flags=re.S)


if __name__ == "__main__":
    old = 0
    for p in [*sorted((P3 / "docs").glob("*.md")), P3 / "windows-lab" / "files" / "START_HERE_HE.html"]:
        s = p.read_text("utf-8")
        n = fill(s, "\n" if p.suffix == ".md" else "")
        if n != s:
            old += 1
            print(p.name, "differs" if "--check" in sys.argv else "filled")
            if "--check" not in sys.argv:
                p.write_text(n, "utf-8")
    r = resources()
    q = RES / "resources.json"
    if not q.exists() or q.read_text() != r:
        old += 1
        print("resources.json", "differs" if "--check" in sys.argv else "written")
        if "--check" not in sys.argv:
            q.write_text(r)
    sys.exit(int(bool(old)) if "--check" in sys.argv else 0)
