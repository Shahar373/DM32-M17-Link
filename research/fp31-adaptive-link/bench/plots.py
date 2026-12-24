#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Figures of the README from the CSV files -> docs/img/*.png"""
import csv, json, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alink  # noqa: E402
R, OUT = alink.HERE / "results", alink.HERE / "docs" / "img"
BLUE, ORANGE, AQUA, INK, SOFT = "#257de0", "#f47230", "#00b894", "#191919", "#666666"
plt.rcParams.update({"font.size": 10, "font.family": "DejaVu Sans", "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.edgecolor": "#c2c2c2",
                     "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#e7e7e7", "grid.linewidth": .8, "axes.axisbelow": True, "savefig.dpi": 160})


def read(n):
    with open(R / n) as f:
        return list(csv.DictReader(f))


def done(fig, ax, name, title, sub):
    ax.set_title(title + "\n", loc="left", fontsize=12, fontweight="bold", color=INK)
    ax.text(0, 1.02, sub, transform=ax.transAxes, fontsize=9, color=SOFT)
    fig.tight_layout()
    fig.savefig(OUT / name)
    plt.close(fig)


def thresholds():
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    for key, rule, c, m, lab in (("c16x2", "follow", AQUA, "o", "Codec2 1600, outer symbols"), ("mbe24r3", "follow", ORANGE, "s", "MBE 2400, strong code"), ("hd", "fp3", BLUE, "D", "HD LIVE (IMBE 4400)"), ("std", "fp3", "#9c9c9c", "^", "Standard (Codec2 3200)")):
        r = sorted((float(x["cn0_dbhz"]), 100 * float(x["right"])) for x in read("phy_static.csv") if x["format"] == key and x["rule"] == rule and float(x["cn0_dbhz"]) <= 50)
        ax.plot(*zip(*r), color=c, marker=m, ms=6, lw=2, mec="white", mew=1, label=lab)
    ax.axhline(90, color=SOFT, lw=1.5, ls=(0, (6, 4)))
    ax.text(48.1, 85.5, "usable limit 90 %", color=SOFT, fontsize=8.5)
    ax.set(xlabel="C/N0, dB-Hz", ylabel="voice frames exactly right, %", ylim=(0, 102))
    ax.legend(frameon=False, loc="lower right", fontsize=9)
    done(fig, ax, "thresholds.png", "The long-range frames win 1.8 to 3 dB over HD", "SIMULATION: steady signal in noise through the radio's own modem and framer")


def system():
    S = {(r["scenario"], r["algorithm"]): r for r in read("system.csv")}
    names = list(dict.fromkeys(k[0] for k in S))[::-1]
    fig, ax = plt.subplots(figsize=(8.4, 8.6))
    for a, c, m, dy, lab in (("fixed HD", BLUE, "D", .0, "fixed HD"), ("fixed long range", ORANGE, "s", .16, "fixed long range (MBE 2400)"), ("B directional", AQUA, "o", -.16, "adaptive, each direction its own")):
        ax.plot([100 * float(S[n, a]["usable"]) for n in names], [i + dy for i in range(len(names))], ls="", marker=m, ms=7.5, color=c, mec="white", mew=1, label=lab)
    ax.set_yticks(range(len(names)), names)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="y", visible=False)
    ax.set(xlabel="talk time with usable frames, mean of both directions, %", xlim=(-2, 102), ylim=(-.7, len(names) - .3))
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(.4, -.07), ncol=3, fontsize=9)
    done(fig, ax, "system.png", "Adaptation ends where a fixed long-range mode already is", "SIMULATION: 40 x 10 minutes a scenario, same channels for all. Not intelligibility")


def value():
    v = read("codec_value.csv")
    x = [float(r["value_of_long_range_speech"]) for r in v]
    fig, ax = plt.subplots(figsize=(7.6, 3.9))
    for q, c, m, lab in (("scenarios_5pct_worse", BLUE, "o", "adaptive more than 5 % worse"), ("scenarios_10pct_better", ORANGE, "s", "adaptive at least 10 % better")):
        ax.plot(x, [int(r[q]) for r in v], color=c, marker=m, ms=6, lw=2, mec="white", mew=1, label=lab)
    ax.set(xlabel="worth of a second of long-range speech, HD = 1", ylabel="scenarios of 23", ylim=(-.5, 20), yticks=range(0, 21, 5))
    ax.legend(frameon=False, fontsize=9)
    done(fig, ax, "codec_value.png", "No worth of the codec makes the controller pay", "SIMULATION: adaptive B against the better of fixed HD and fixed long range")


def text():
    d = read("data_frames.csv")
    fer = {(r["frame"], r["cn0"]): 1 - r["fer"] for r in json.loads((alink.HD / "results" / "data_fer.json").read_text())["rows"] if r["doppler"] == 0}
    fig, ax = plt.subplots(figsize=(7.6, 4.2))
    for n, c, m in ((8, AQUA, "o"), (4, ORANGE, "s")):
        ax.plot(*zip(*[(float(r["cn0_dbhz"]), 100 * float(r["text_12_frames"])) for r in d if r["copies"] == str(n)]), color=c, marker=m, ms=6, lw=2, mec="white", mew=1, label=f"robust data, {n} copies, {.12 + .48 * n:.1f} s")
    r = sorted((c, 100 * p * fer["mcs1", c] ** 5) for (k, c), p in fer.items() if k == "header_x2" and c <= 48)
    ax.plot(*zip(*r), color=BLUE, marker="D", ms=6, lw=2, mec="white", mew=1, label="FP3 HD DATA, one try, 0.3 s")
    ax.set(xlabel="C/N0, dB-Hz", ylabel="80-byte texts delivered, %", ylim=(0, 102))
    ax.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(.5, -.16), ncol=3)
    done(fig, ax, "text.png", "Slow text reaches 4.5 to 6 dB further than one FP3 try", "SIMULATION: steady signal; 60 messages a point; lock position given to the receiver")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for f in (thresholds, system, value, text):
        f()
