#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Numbers by formula, no waveforms: families of modulation on the same task, and what a receiver would cost a DM32.
-> results/families.csv, results/resources.csv. Everything here is an ANALYTICAL ESTIMATE or a bound unless the row says otherwise."""
import sys
import time
import numpy as np
from common import load, run, save
from lrd import exchange as E, fec as F, units as U

BITS, SECONDS = 448, 25.3


def bpsk(a):
    eb, name, seed = a
    r = np.random.default_rng([seed, int(eb * 10)])
    c = F.Conv(448, 1344, F.K9_3, True, crc=0) if name == "conv" else F.Polar(448, 1344, 8, 11)
    u = r.integers(0, 2, 448).astype(np.uint8)
    if name != "conv":
        u[-11:] = F.crc(u[:-11], 11)
    s = np.sqrt(U.lin(eb) * 448 / 1344)
    y = s * (1 - 2. * c.encode(u)) + r.normal(0, np.sqrt(.5), 1344)
    return eb, name, bool((c.decode(4 * s * y)[0] != u).any())


def families():
    t = time.time()
    acc = {}
    for eb, n, bad in run(bpsk, [(e, n, s) for n in ("conv", "polar") for e in np.arange(.5, 4.1, .5) for s in range(300)], 20):
        acc.setdefault(n, {}).setdefault(eb, []).append(not bad)
    coh = {n: U.threshold(list(v), [np.mean(x) for x in v.values()], .9) for n, v in acc.items()}
    o = {(int(r["tones"]), r["code_rate"]): r for r in load("orders") if r["channel"] == "steady" and r["decoding"] == "bit-wise"}
    c = {(r["code"], str(r["code_rate"])): r["ebn0_at_10pct"] for r in load("codes") if r["info_bits"] == 448 and r["channel"] == "steady"}
    real = c["conv K9 tb", "2/3"] - o[4, .667]["ebn0_db"] if (4, .667) in o else 1.2       # what a finite code costs over the ideal one
    up = U.db(BITS / SECONDS)
    rows = []

    def add(what, eb, evidence, dm32, verdict, why):
        rows.append(dict(family=what, ebn0_needed_db="" if eb is None else round(float(eb), 2), cn0_needed_iq_dbhz="" if eb is None else round(float(eb) + up, 1), evidence=evidence, dm32_transmitter=dm32, verdict=verdict, why=why))
    add("no scheme can do better (448 bits, 10 % loss, phase known)", U.finite_block_energy(448, .1) - U.db(448), "THEORETICAL BOUND", "-", "-", "exact converse of finite-length coding")
    add("coherent BPSK / MSK, rate 1/3 polar, list 8", coh["polar"], "IDEAL SIMULATION, phase given", "no: smallest deviation 100 Hz, h = 0.5 needs 133 symbols/s", "not now", "needs the carrier phase over seconds; oscillator phase noise, Doppler and the discriminator path unknown")
    add("coherent BPSK / MSK, rate 1/3 K = 9", coh["conv"], "IDEAL SIMULATION, phase given", "no, as above", "not now", "as above; about 4 dB are left here for a later study with IQ")
    for M, need in ((2, "yes"), (4, "yes"), (8, "only with dithered dibits, not in the contract"), (16, "only with dithered dibits, not in the contract"), (64, "only with dithered dibits, not in the contract")):
        r = o[M, .5]
        add(f"{M}-FSK, orthogonal, non-coherent, rate 1/2", r["ebn0_db"] + real, "IDEAL SIMULATION of soft bits + measured loss of the real code", need, {2: "fallback only", 4: "CHOSEN"}.get(M, "not now"),
            {2: "2 dB worse than four tones", 4: "exactly the four frequencies the radio has"}.get(M, "gain over four tones is small for bit-wise decoding, and the 16-tone trial (bursts_text.csv) gained nothing end to end"))
    add("GMSK / 2-FSK h = 0.5, non-coherent", o[2, .5]["ebn0_db"] + real + 3., "ANALYTICAL ESTIMATE", "no: deviation too small", "rejected", "tones closer than 1/T are not orthogonal without the phase: about 3 dB worse than wide 2-FSK")
    add("today's 4FSK, 4800 symbols/s, perfect adding of copies", None, "see yardstick_bound.csv", "yes", "rejected", "below the discriminator's threshold the information falls 2 dB per dB")
    add("chirps (LoRa-like), 128 to 4096 shifts", o[64, .5]["ebn0_db"] + real, "ANALYTICAL ESTIMATE: as good as orthogonal M-FSK of the same order, no better", "only dithered", "rejected", "same energy per bit as many tones, needs hundreds of frequencies; its strengths (cheap CFO search, wide band against multipath) are not needed at 200 Hz")
    add("FT8-like: 8-FSK 6.25 Bd, LDPC(174,91), 77 bits in 12.64 s", 13. + U.db(12.64 / 77), "PUBLISHED threshold (-21 dB in 2500 Hz, about 50 %), not reproduced here", "only dithered", "ideas taken", "per bit about as good as ours, but a 77-bit frame: 412 bits need six frames = 76 s")
    add("WSPR-like: 4-FSK 1.46 Bd, K = 32 r = 1/2, 50 bits in 110.6 s", 5. + U.db(110.6 / 50), "PUBLISHED threshold (about -29 dB in 2500 Hz), not reproduced here", "tone spacing 1.46 Hz: no", "rejected", "one frame is longer than the deadline")
    add("AFSK: tones inside today's FM audio", None, "ANALYTICAL ESTIMATE", "yes", "rejected", "at best 68 % of the power is in useful sidebands (-1.7 dB) even for an IQ receiver; behind the discriminator the threshold remains")
    save("families", rows, t, seeds="0..299")
    for r in rows:
        print(*list(r.values())[:3], r["dm32_transmitter"], r["verdict"], sep=" | ")


def resources():
    """Bytes and cycles, by counting. CK803S at 168 MHz, no floating point: 1 cycle per add or load, 2 per multiply; every figure x 1.5 for what was not counted."""
    F_, X = 168e6, 1.5
    rows = []

    def add(part, ram, flash, cps, note):
        rows.append(dict(part=part, ram_bytes=int(ram), flash_bytes=int(flash), cpu_percent_while_active=round(100 * cps * X / F_, 2), note=note))
    bins = {ms: int(2400 * ms / 1000 * 1.5) for ms in (60, 30)}
    add("samples to phase to unit vectors, down to 2.67 kHz", 512, 1500, 8000 * 40, "running sum, 1024-entry sine table shared with others, three-stage decimator")
    for ms in (60, 30):
        n = 2667 * ms / 1000 * 1.5
        fft = 5 * n * np.log2(n) * 2.5
        add(f"finding a burst, {ms} ms tones, +-1100 Hz", 24 * bins[ms] + 8 * n, 2500, 3 / (ms / 1000) * (fft + 25 * bins[ms] + 8 * bins[ms] * 6), "8 phases x 3 hops x bins accumulators of 8 bits; +-300 Hz (trimmed radios) needs a third")
    add("following the carrier and tone energies", 33 * 4 * 4 + 33 * 4, 1500, 17 * 4 * 2667 * 6, "68 sliding correlators at 2.67 kHz (30 ms) or 132 at half the rate needed (60 ms)")
    add("tag: 1024 sequences", 32 * 4, 700, 1024 * 32 * 6 / .5, "32 tones; sequences made from a small table on the fly")
    add("soft values, 8 bits, one message kept for adding", 576 * 3, 0, 0, "mother code of the longest format")
    s, T = 256, 576 + 144
    add("Viterbi K = 9, tail-biting, 8-bit input, 16-bit metrics", 2 * s * 2 + 96 * s / 8, 1500, T * s * 14 / .3, "decodes in 0.3 s; takes turns in memory with the burst finder")
    add("answer: sending", 80, 300, 0, "a tone sequence from a hash")
    add("answer: finding", 9 * bins[60], 400, 50 * 9 * bins[60] * 8, "9 start times x bins; shares memory with the burst finder")
    add("text model o2s and range coder", 200, 31321 + 1200, 0, "table measured (configs/text_o2s.tbl), code estimated")
    add("text model o1 instead", 200, 5365 + 1200, 0, "18 % more bits")
    add("polar code, list 8, N = 1024 (for comparison)", 8 * 1024 * 2 * 2 + 4096, 3000, 0, "does not fit")
    add("full-front search with stored spectra (for comparison)", 48 * 4 * 264, 2500, 0, "does not fit")
    ram = lambda *w: sum(r["ram_bytes"] for r in rows if r["part"].startswith(w))      # noqa: E731
    share = max(ram("finding a burst, 60"), ram("soft", "Viterbi"))                     # one try: nothing is kept between bursts, so the two take turns
    tot = share + ram("samples", "following", "tag", "text model o2s", "answer: sending")
    add("the same with two tries (soft values kept while searching)", tot + max(0, ram("finding a burst, 60") + ram("soft") - share), 0, 0, "over the 9.0 KB: needs +-800 Hz instead of +-1100 Hz")
    fl = sum(r["flash_bytes"] for r in rows if r["part"].startswith(("samples", "finding a burst, 60", "following", "tag", "Viterbi", "answer", "text model o2s"))) + 6000
    add("TOTAL, 60 ms formats", tot, fl, sum(r["cpu_percent_while_active"] for r in rows if r["part"].startswith(("samples", "finding a burst, 60", "following"))) * F_ / 100 / X, "with 6 KB for the exchange itself. Free in m17link-dedicated: 9.0 KB RAM, 76.9 KB flash (contract)")
    add("LRD-L, TOTAL", 1344 + 4096 + 800, 46000, 1536 * 2400 * 1.5, "searching: a ring of 1536 chips x 2 samples x 8 bits (3 KB), sign-only correlation; it takes turns with soft values and Viterbi")
    save("resources", rows)
    for r in rows:
        print(*list(r.values())[:4], sep=" | ")


if __name__ == "__main__":
    families() if "resources" not in sys.argv else None
    resources()
