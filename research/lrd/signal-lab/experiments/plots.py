#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""results/*.csv -> plots/*.png. Colours: a checked categorical order (blue, orange, aqua, yellow, magenta), one per receiver or scheme, the same everywhere."""
import matplotlib
import numpy as np
from common import ROOT, load
from lrd import units as U
from e14_summary import fit
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = ROOT / "plots"
INK, SOFT, GRID = "#191919", "#666666", "#e4e4e4"
COL = {"today": "#257de0", "stubborn": "#f47230", "L": "#00b894", "M": "#f2a600", "iq": "#ee7fac"}
NAME = {"today": "FP3.1, three tries", "stubborn": "FP3.1, repeating for 30 s", "L": "LRD-L, DM32 samples as they are", "M": "LRD-M, DM32 re-modulated", "iq": "LRD-M, IQ receiver"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": .8, "axes.axisbelow": True, "axes.titleweight": "bold", "axes.titlesize": 12, "axes.titlelocation": "left", "legend.frameon": False, "figure.facecolor": "white"})


def done(f, name, note):
    f.text(.01, .01, note, fontsize=8, color=SOFT)
    f.savefig(OUT / f"{name}.png", dpi=160)
    plt.close(f)
    print(f"plots/{name}.png")


def draw(ax, key, c, ok, n):
    c, ok, n = map(np.asarray, (c, ok, n))
    m, s = fit(c, ok, n)
    x = np.linspace(m - 5 / s, m + 7 / s, 200)
    ax.plot(x, 1 / (1 + np.exp(-s * (x - m))), color=COL[key], lw=2, label=NAME[key], solid_capstyle="round")
    lo, hi = np.array([U.wilson(int(k), int(t)) for k, t in zip(ok, n)]).T
    ax.vlines(c, lo, hi, color=COL[key], lw=1.2)
    ax.plot(c, ok / n, "o", ms=7, color=COL[key], mec="white", mew=1.5)
    return m


def get(f, **w):
    r = sorted((r for r in load(f) if all(r[k] == v for k, v in w.items())), key=lambda r: r["cn0_dbhz"])
    n = "trials" if "trials" in r[0] else "runs"
    return [x["cn0_dbhz"] for x in r], [round(x["confirmed"] * x[n]) for x in r], [x[n] for x in r]


def today(ax, message, dop):
    draw(ax, "today", *get("yardstick", message=message, tries=3.0, rayleigh_doppler_hz=dop))
    draw(ax, "stubborn", *get("yardstick", message=message, tries="until 30 s", rayleigh_doppler_hz=dop))


def shape(ax, lo=10, hi=50):
    ax.set(xlim=(lo, hi), ylim=(-.02, 1.05), xlabel="C/N0 at the receiver, dB-Hz")
    ax.set_yticks([0, .25, .5, .75, .9, 1], ["0", "25 %", "50 %", "75 %", "90 %", "100 %"])


def sensitivity():
    for name, title, msg, k in (("sensitivity_text", "100 Hebrew characters confirmed within 30 s, steady signal", "100 Hebrew characters, UTF-8", 448), ("sensitivity_position", "A position confirmed within 30 s, steady signal", "position, FP3.1 body", 96)):
        f, ax = plt.subplots(figsize=(9, 4.8))
        f.subplots_adjust(.09, .17, .98, .82)
        draw(ax, "iq", *get("exchange_sdr", plan="LRD-M 60 ms, 1 try", information_bits=k))
        draw(ax, "M", *get("final_text" if k > 96 else "final_position", plan="LRD-M radio, 60 ms", information_bits=k))
        draw(ax, "L", *get("final_fallback", plan="LRD-L, 1 try", information_bits=k, rayleigh_doppler_hz=0.))
        today(ax, msg, 0.)
        shape(ax)
        ax.set_ylabel("messages confirmed")
        f.suptitle(title, x=.02, y=.985, ha="left", fontsize=12, weight="bold")
        ax.legend(ncols=3, loc="lower left", bbox_to_anchor=(-.02, 1.0), fontsize=9)
        done(f, name, "Simulation. Bars: 95 % intervals. Lines: logistic fits. SNR in 12.5 kHz = C/N0 - 41 dB. FP3.1 from the fast model of its frames.")


def fading():
    f, axs = plt.subplots(1, 3, figsize=(12, 4.4), sharey=True)
    f.subplots_adjust(.06, .17, .99, .74, wspace=.08)
    for ax, d, t, src, plan in zip(axs, (0., 1., 10.), ("Steady", "Rayleigh, 1 Hz (walking)", "Rayleigh, 10 Hz (slow vehicle)"), ("final_text", "final_fading", "final_fading"), ("60 ms", "60 ms", "30 ms")):
        draw(ax, "M", *get(src, plan=f"LRD-M radio, {plan}", information_bits=448, rayleigh_doppler_hz=d))
        draw(ax, "L", *get("exchange_linear" if d == 1 else "final_fallback", plan="LRD-L, 1 try", information_bits=448, rayleigh_doppler_hz=d))
        today(ax, "100 Hebrew characters, UTF-8", d)
        shape(ax, 15, 60)
        ax.set_title(f"{t}\nLRD-M tones: {plan}", fontsize=10)
    axs[0].set_ylabel("messages confirmed")
    f.suptitle("100 Hebrew characters confirmed within 30 s, by channel", x=.02, y=.985, ha="left", fontsize=12, weight="bold")
    f.legend(*axs[0].get_legend_handles_labels(), ncols=4, loc="upper left", bbox_to_anchor=(.02, .94), fontsize=9)
    done(f, "sensitivity_fading", "Simulation. C/N0 is the mean over the fading. Doppler: 1 Hz = 2.5 km/h, 10 Hz = 25 km/h at 433 MHz.")


def attribution():
    r = [x for x in load("attribution") if x["task"] == "100 Hebrew characters" and "aside" not in x["step"]]
    f, ax = plt.subplots(figsize=(11, 4.4))
    f.subplots_adjust(.5, .16, .97, .9)
    y = np.arange(len(r))[::-1]
    v = [x["cn0_90_confirmed"] for x in r]
    bound = ["BOUND" in x["evidence"] for x in r]
    ax.barh(y, v, .5, color=["white" if b else COL["today"] for b in bound], edgecolor=COL["today"], lw=1.2)
    for a, b, x in zip(y, v, r):
        ax.text(b + .5, a, f"{b:.1f}", va="center")
    ax.set_yticks(y, [x["step"] for x in r], color=INK)
    ax.set(xlim=(0, 52), xlabel="C/N0 for 90 % confirmed, dB-Hz (less is better)")
    ax.grid(axis="y", visible=False)
    f.suptitle("Where the gain comes from: 100 Hebrew characters, steady signal", x=.02, y=.98, ha="left", fontsize=12, weight="bold")
    done(f, "attribution", "Simulation; the outlined bar is a bound that no receiver reaches. Each row replaces the one above it; rows 1 to 4 use today's waveform.")


def airtime():
    T = load("thresholds")
    Y = load("yardstick")
    f, ax = plt.subplots(figsize=(9, 5))
    f.subplots_adjust(.09, .15, .97, .84)
    pts = []
    for k, t, tt in (("today", "3 tries", 3.0), ("stubborn", "until 30 s", "until 30 s")):
        for w, lab in (("100 Hebrew characters, UTF-8", "text"), ("position, FP3.1 body", "position")):
            c = next(r["cn0_90"] for r in T if r["plan"] == f"FP3.1 HD DATA, {t}: {w}" and r["rayleigh_doppler_hz"] == 0)
            v = sorted((r["cn0_dbhz"], r["sender_airtime_mean_s"]) for r in Y if (r["message"], r["tries"], r["rayleigh_doppler_hz"]) == (w, tt, 0.))
            pts.append((k, np.interp(c, *zip(*v)), c, lab))
    for r in T:
        if r["source"] in ("final_text", "final_position", "final_other_sizes") or (r["source"] == "final_fallback" and r["rayleigh_doppler_hz"] == 0):
            q = [x for x in load(r["source"]) if x["plan"] == r["plan"] and x["information_bits"] == r["information_bits"] and x["rayleigh_doppler_hz"] == 0]
            a = np.interp(r["cn0_90"], [x["cn0_dbhz"] for x in q], [x["sender_airtime_mean_s"] for x in q])
            pts.append(("L" if "LRD-L" in r["plan"] else "M", a, r["cn0_90"], f"{int(r['information_bits'])} bits" + (", 30 ms" if "30 ms" in r["plan"] else "") + (", 2 tries" if "2 tries" in r["plan"] else "")))
    for k, x, y, lab in sorted(pts, key=lambda p: p[2]):
        ax.plot(x, y, "o", ms=9, color=COL[k], mec="white", mew=1.5, label=NAME[k] if NAME[k] not in [h.get_label() for h in ax.get_lines()] else "_")
        if k != "M" or lab in ("96 bits", "288 bits", "576 bits, 30 ms"):                      # the rest of LRD-M lies between these
            lift = {"text": .5, "position": -.5}.get(lab, 0)
            ax.annotate({"96 bits": "96 bits (position)", "448 bits": "448 bits (100 characters)"}.get(lab, lab), (x, y), (x + (-.5 if "2 tries" in lab else .5), y + lift), ha="right" if "2 tries" in lab else "left", va="center", fontsize=8.5, color=INK)
    ax.set(xlabel="time the sender transmits per message, s (energy = this x transmitter power)", ylabel="C/N0 for 90 % confirmed, dB-Hz", xlim=(-1, 34), ylim=(14, 48))
    f.suptitle("Airtime against reach, steady signal", x=.02, y=.985, ha="left", fontsize=12, weight="bold")
    ax.legend(ncols=2, loc="lower left", bbox_to_anchor=(-.02, 1.0), fontsize=9)
    done(f, "airtime", "Simulation. All points meet the 30 s deadline with the answer. Mean airtime at the level shown. LRD-M: 60 ms tones unless named.")


def waveforms():
    r = [x for x in load("waveforms") if x["levels"] == 4]
    f, ax = plt.subplots(figsize=(9, 4.6))
    f.subplots_adjust(.09, .17, .97, .84)
    for k, m, lab in (("iq", "iq", "IQ receiver"), ("M", "remod", "DM32, re-modulated"), ("L", "linear", "DM32, samples as they are")):
        best = {}
        for x in r:
            if x["receiver"] == m:
                best[x["symbol_rate"]] = min(best.get(x["symbol_rate"], 99), x["cn0_dbhz"])
        s = sorted(best)
        ax.plot(s, [best[v] for v in s], "-o", color=COL[k], lw=2, ms=8, mec="white", mew=1.5, label=lab)
    ax.set(xscale="log", xlabel="symbols per second (information: one bit per symbol)", ylabel="C/N0 for an ideal rate 1/2 code, dB-Hz")
    ax.set_xticks([12.5, 25, 50, 75, 150, 300, 600, 1200, 2400, 4800], ["12.5", "25", "50", "75", "150", "300", "600", "1200", "2400", "4800"])
    ax.minorticks_off()
    ax.legend(ncols=3, loc="lower left", bbox_to_anchor=(-.02, 1.0), fontsize=9)
    f.suptitle("Slowing 4FSK down: what each receiver gains", x=.02, y=.985, ha="left", fontsize=12, weight="bold")
    done(f, "waveforms", "Simulation, steady signal, timing given, best deviation of those tried for each point.")


def stress():
    for part, title in (("radio", "What the radio might do to LRD-M"), ("air", "What the air might do to LRD-M")):
        r = load(f"stress_{part}")
        c = list(dict.fromkeys(x["case"] for x in r))
        f, ax = plt.subplots(figsize=(9, .32 * len(c) + 1.7))
        h = .32 * len(c) + 1.7
        f.subplots_adjust(.42, .75 / h, .97, 1 - .75 / h)
        for m, col, o in (("text60", COL["today"], .13), ("text30", COL["stubborn"], -.13)):
            q = {x["case"]: x for x in r if x["mode"] == m}
            y = np.array([len(c) - 1 - i + o for i in range(len(c))])
            ax.hlines(y, [q[x]["lo95"] for x in c], [q[x]["hi95"] for x in c], color=col, lw=1.2)
            ax.plot([q[x]["decoded"] for x in c], y, "o", ms=7, color=col, mec="white", mew=1.2, label={"text60": "60 ms tones, 22.5 dB-Hz", "text30": "30 ms tones, 23.5 dB-Hz"}[m])
        ax.set_yticks(range(len(c)), c[::-1], fontsize=9, color=INK)
        ax.set(xlim=(-.03, 1.03), ylim=(-.6, len(c) - .4))
        ax.set_xticks([0, .25, .5, .75, 1], ["0", "25 %", "50 %", "75 %", "100 %"])
        ax.legend(ncols=2, loc="lower left", bbox_to_anchor=(-.02, 1.0), fontsize=9)
        f.suptitle(title + ": bursts decoded", x=.02, y=1 - .12 / h, ha="left", fontsize=12, weight="bold")
        done(f, f"stress_{part}", "Simulation, blind reception, about 3 dB (fading: 9 dB) above the 90 % level. Bars: 95 % intervals, 40 bursts each.")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    import sys
    P = dict(sensitivity=sensitivity, fading=fading, attribution=attribution, airtime=airtime, waveforms=waveforms, stress=stress)
    for p in sys.argv[1:] or P:
        P[p]()
