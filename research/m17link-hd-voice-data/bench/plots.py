#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""results/*.json -> docs/*.png. Every figure says SIMULATION or ESTIMATE in its title."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
HERE = Path(__file__).resolve().parents[1]
R = lambda n: json.loads((HERE / "results" / n).read_text())  # noqa: E731
BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"          # fixed order, validated for colour-blind readers
INK, SOFT, GRID = "#191919", "#666666", "#e7e7e7"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#c2c2c2", "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.grid": True, "grid.color": GRID,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.titlecolor": INK, "axes.titlesize": 11, "axes.titlelocation": "left", "legend.frameon": False,
                     "lines.linewidth": 2, "axes.axisbelow": True, "legend.labelcolor": INK, "text.color": INK})
MK = "osD^"


def save(fig, n):
    fig.tight_layout()
    fig.savefig(HERE / "docs" / n, dpi=150)
    plt.close(fig)


def lines(ax, series, log=True, fourth=YELLOW):
    for (name, x, y), c, m in zip(series, (BLUE, ORANGE, AQUA, fourth), MK):
        ax.plot(x, [v or np.nan for v in y] if log else y, color=c, marker=m, ms=5, label=name)
    if log:
        ax.set_yscale("log")
        ax.set_ylim(8e-4, 1.2)
    ax.set_xlabel("C/N0, dB-Hz")


def main():
    v, c = R("voice_fer.json")["rows"], R("voice_channel.json")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    S = [("M17, Codec2 3200", "m17_3200"), ("HD, IMBE 4400, K=7", "imbe_uep_k7"), ("HD, IMBE, P25 block codes", "imbe_p25"), ("HD, MBE 2400, rate 1/3", "mbe2400_k7r4")]
    lines(ax[0], [(n, *zip(*[(r["cn0"], r["fer_protected"]) for r in v if r["scheme"] == k and r["rx"] == "dm32" and not r["doppler"]])) for n, k in S])
    ax[0].set_ylabel("40 ms frames with a wrong protected bit")
    ax[0].set_title("HD LIVE framing against M17 (SIMULATION)")
    ax[0].legend()
    lines(ax[1], [(n, *zip(*[(r["cn0"], r["stoi"]) for r in c["channel"] if r["scheme"] == k and not r["doppler"]])) for n, k in
                  [S[0], S[1], S[2], ("HD, AMR 4.75, K=7", "amr475_uep_k7")]], log=False, fourth=MAGENTA)
    ax[1].set_ylabel("STOI (16 clips, Hebrew and English)")
    ax[1].set_title("Intelligibility score on the same channel (SIMULATION)")
    ax[1].legend(loc="lower right")
    save(fig, "hd_live_fer.png")

    g = {r["name"]: r for r in R("wave_grid.json")["rows"]}
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for a, rx, t in ((ax[0], "sdr", "full-bandwidth receiver"), (ax[1], "dm32_12.5", "DM32 receive path (8 kHz tap)")):
        for (n, k), col, m in zip((("4FSK 4800", "4FSK 4800 dev 0.5Rs"), ("4FSK 7200", "4FSK 7200 dev 0.375Rs"), ("4FSK 9600", "4FSK 9600 dev 0.375Rs"), ("2FSK 4800", "2FSK 4800 h=1")),
                                  (BLUE, ORANGE, AQUA, YELLOW), MK):
            q = g[k]["rx"][rx]
            if "cn0" in q:
                a.plot(q["cn0"], [b or np.nan for b in q["ber"]], color=col, marker=m, ms=5, label=n)
            else:
                a.axhline(q["ber_noiseless"], color=col, label=f"{n} (floor {q['ber_noiseless'] * 100:.0f} %)")
        a.set_yscale("log")
        a.set_ylim(1e-5, 1)
        a.set_xlabel("C/N0, dB-Hz")
        a.set_title(f"Raw bit errors, {t} (SIMULATION)")
        a.legend(loc="lower left")
    ax[0].set_ylabel("bit error rate before coding")
    save(fig, "ber_waveforms.png")

    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    rs = [2400, 4800, 7200, 9600, 14400, 19200, 24000]
    for (n, k), col, m in zip((("4FSK, outer deviation 0.28 x rate", "4FSK {} dev 0.28Rs"), ("4FSK, 0.5 x rate (M17's ratio)", "4FSK {} dev 0.5Rs"), ("GFSK, h = 0.5", "GFSK {} h=0.5 BT 0.5"),
                               ("2FSK, h = 1", "2FSK {} h=1")), (BLUE, ORANGE, AQUA, YELLOW), MK):
        ax.plot(rs, [g[k.format(r)]["obw99_hz"] / 1000 for r in rs], color=col, marker=m, ms=5, label=n)
    for s in (6.25, 12.5, 20, 25):
        ax.axhline(s, color="#c2c2c2", lw=1, ls="--")
        ax.text(24300, s, f"{s:g} kHz spacing", va="bottom", ha="right", fontsize=8, color=SOFT)
    ax.set_xticks(rs)
    ax.set_xlabel("symbols per second")
    ax.set_ylabel("99 % occupied bandwidth, kHz")
    ax.set_title("Occupied bandwidth is not channel spacing (SIMULATION)")
    ax.legend()
    save(fig, "occupied_bandwidth.png")

    lb = [r for r in R("link_budget.json")["waveforms"] if r["range_km"] and r["reliable"]]
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    for rx, col, m, n in (("sdr", BLUE, "o", "full-bandwidth receiver (not a DM32)"), ("dm32_12.5", ORANGE, "s", "DM32 receive path")):
        q = [r for r in lb if r["receiver"] == rx and ("DM32" not in r["waveform"] or "chip pulse" in r["waveform"] or "twice" in r["waveform"])]
        ax.scatter([r["range_vs_m17_waveform"] for r in q], [r["info_bps"] / 1000 for r in q], s=42, color=col, marker=m, label=n, edgecolors="white", linewidths=1, zorder=3)
    for r in lb:
        if r["receiver"] == "sdr" and r["waveform"] in ("4FSK 9600 dev 0.5Rs", "4FSK 19200 dev 0.5Rs", "4FSK 24000 dev 0.5Rs"):
            ax.annotate(r["waveform"].split(" dev")[0], (r["range_vs_m17_waveform"], r["info_bps"] / 1000), xytext=(8, 0), textcoords="offset points", fontsize=8, va="center")
        if r["receiver"] == "dm32_12.5" and "chip pulse" in r["waveform"] and "4FSK" in r["waveform"]:
            ax.annotate("M17's waveform", (1, r["info_bps"] / 1000), xytext=(14, 12), textcoords="offset points", fontsize=8, arrowprops={"arrowstyle": "-", "color": SOFT})
    ax.set_xlabel("range relative to M17's waveform on a DM32 (fourth-power path loss)")
    ax.set_ylabel("information rate after rate 1/2 code, kbit/s")
    ax.set_title("Throughput against range at 10 % frame loss (ESTIMATE from simulation)")
    ax.legend()
    save(fig, "throughput_range.png")

    a = R("airtime.json")
    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    pts = (45, 46, 47, 48, 50)
    w = "IMBE 4400 10 s"
    row = {(r["mcs"], r["cn0"]): r for r in a["rows"] if r["what"] == w and not r["doppler"]}
    for (n, y), col, m in zip([(f"HD DATA MCS {k}", [row[k, p]["goodput_bps"] if row[k, p]["delivered"] >= .5 else np.nan for p in pts]) for k in (1, 2, 3)] +
                              [("M17 packets + APL (model)", [(a["m17_packet_apl"][w][str(p)] or {}).get("goodput_bps", 0) for p in pts])], (BLUE, ORANGE, AQUA, YELLOW), MK):
        ax.plot(pts, np.array(y, float) / 1000, color=col, marker=m, ms=5, label=n)
    ax.axhline(4.4, color="#c2c2c2", lw=1, ls="--")
    ax.text(45, 4.45, "4.4 kbit/s: as long as the recording", fontsize=8, color=SOFT)
    ax.set_xlabel("C/N0, dB-Hz")
    ax.set_ylabel("kbit/s until confirmed")
    ax.set_title("A 10 s IMBE voice message (5.5 kB), 150 ms turnaround (SIMULATION)")
    ax.legend()
    save(fig, "data_goodput.png")


main()
