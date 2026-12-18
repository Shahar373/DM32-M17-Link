# SPDX-License-Identifier: MIT
"""Paired comparison of two receivers over the same recorded trials (sweep ``trials.csv`` files).

    PYTHONPATH=sdr python -m m17link_sdr.compare sdr/results/sweeps [--a baseline --b modem] [--gate] [--out DIR]

Every sweep trial feeds the *same* signal (same seed) to each receiver, so the right test is a paired one: per trial
the outcome is (a_ok, b_ok); only discordant trials carry information. For each sweep point and for each sweep pooled
this reports the success rates with Wilson 95 % intervals, the discordant counts (a only / b only) and the exact
two-sided McNemar p value (binomial on the discordant trials). For sweeps whose parameter is ``cnr_db`` it also
interpolates the CNR at which each receiver reaches 50 % and 90 % success (linear in CNR between measured points;
``None`` when the curve does not cross).

It also breaks every failure down by mode: ``wrong_payload`` (a decode that does not match, the dangerous one),
``lsf_fail`` (header never decoded), ``crc_fail_only`` (frames reached FEC but did not pass CRC) and ``no_sync``
(nothing at all). These are counter values from the trial, so they say where a receiver loses the frame.

``--gate`` exits 1 if B is significantly worse than A (pooled exact McNemar p < ``--alpha``, B-only successes fewer
than A-only) in any sweep, or if B ever decodes a wrong payload. It is a regression gate, not a performance claim:
labels stay what the data were (SYNTHETIC for the sweep campaign).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import sys
from collections import defaultdict

LABEL = "SYNTHETIC"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar_exact(a_only: int, b_only: int) -> float:
    """Two-sided exact McNemar p value: binomial(n = discordant, 0.5)."""
    n = a_only + b_only
    if n == 0:
        return 1.0
    k = min(a_only, b_only)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2.0 ** n
    return min(1.0, 2.0 * tail)


def crossing(points: list[tuple[float, float]], target: float) -> float | None:
    """First x where the (x-sorted) success curve reaches ``target``; linear interpolation."""
    pts = sorted(points)
    if not pts:
        return None
    if pts[0][1] >= target:
        return pts[0][0] if pts[0][1] == target else None
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if y0 < target <= y1:
            return round(x0 + (target - y0) * (x1 - x0) / (y1 - y0), 2)
    return None


def _int(v) -> int:
    try:
        return int(float(v or 0))
    except ValueError:
        return 0


def failure_mode(r: dict) -> str:
    if _int(r.get("decoded_ok")):
        return "ok"
    if _int(r.get("wrong_payload")):
        return "wrong_payload"
    if _int(r.get("lsf_fail")):
        return "lsf_fail"
    if _int(r.get("crc_fail")):
        return "crc_fail_only"
    return "no_sync"


def _num(v: str):
    try:
        return float(v)
    except ValueError:
        return v


def load(path: pathlib.Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def compare_rows(rows: list[dict], a: str, b: str) -> dict:
    """Pair rows of receivers ``a`` and ``b`` by (value, trial, seed) and summarise one sweep."""
    by = defaultdict(dict)
    param = rows[0]["param"] if rows else ""
    for r in rows:
        if r["receiver"] in (a, b):
            by[(r["value"], r["trial"], r["seed"])][r["receiver"]] = r
    pts: dict[str, dict] = {}
    unpaired = 0
    for (val, _t, _s), d in by.items():
        if a not in d or b not in d:
            unpaired += 1
            continue
        p = pts.setdefault(val, {"value": _num(val), "n": 0, "a_ok": 0, "b_ok": 0, "a_only": 0, "b_only": 0,
                                 "a_wrong": 0, "b_wrong": 0,
                                 "a_modes": defaultdict(int), "b_modes": defaultdict(int)})
        ao, bo = bool(_int(d[a]["decoded_ok"])), bool(_int(d[b]["decoded_ok"]))
        p["n"] += 1
        p["a_ok"] += ao
        p["b_ok"] += bo
        p["a_only"] += ao and not bo
        p["b_only"] += bo and not ao
        p["a_wrong"] += _int(d[a]["wrong_payload"])
        p["b_wrong"] += _int(d[b]["wrong_payload"])
        p["a_modes"][failure_mode(d[a])] += 1
        p["b_modes"][failure_mode(d[b])] += 1
    out_pts = []
    for p in sorted(pts.values(), key=lambda q: (isinstance(q["value"], str), q["value"]
                                                 if not isinstance(q["value"], str) else 0, str(q["value"]))):
        n = p["n"]
        out_pts.append({
            "value": p["value"], "n": n,
            "a_success": p["a_ok"] / n, "a_ci95": [round(x, 3) for x in wilson(p["a_ok"], n)],
            "b_success": p["b_ok"] / n, "b_ci95": [round(x, 3) for x in wilson(p["b_ok"], n)],
            "a_only": p["a_only"], "b_only": p["b_only"], "p_mcnemar": float(f"{mcnemar_exact(p['a_only'], p['b_only']):.3g}"),
            "a_wrong_payload": p["a_wrong"], "b_wrong_payload": p["b_wrong"],
            "a_modes": dict(p["a_modes"]), "b_modes": dict(p["b_modes"])})
    ao = sum(p["a_only"] for p in out_pts)
    bo = sum(p["b_only"] for p in out_pts)
    res = {"param": param, "points": out_pts, "unpaired": unpaired,
           "pooled": {"n": sum(p["n"] for p in out_pts), "a_ok": sum(round(p["a_success"] * p["n"]) for p in out_pts),
                      "b_ok": sum(round(p["b_success"] * p["n"]) for p in out_pts), "a_only": ao, "b_only": bo,
                      "p_mcnemar": float(f"{mcnemar_exact(ao, bo):.3g}"),
                      "a_wrong_payload": sum(p["a_wrong_payload"] for p in out_pts),
                      "b_wrong_payload": sum(p["b_wrong_payload"] for p in out_pts)}}
    if param == "cnr_db" and all(not isinstance(p["value"], str) for p in out_pts):
        res["threshold_cnr_db"] = {
            who: {str(t): crossing([(p["value"], p[f"{who}_success"]) for p in out_pts], t) for t in (0.5, 0.9)}
            for who in ("a", "b")}
    return res


def verdict(pooled: dict, alpha: float) -> str:
    if pooled["b_wrong_payload"] > 0:
        return "FAIL_WRONG_PAYLOAD"
    if pooled["p_mcnemar"] < alpha:
        return "B_BETTER" if pooled["b_only"] > pooled["a_only"] else "B_WORSE"
    return "NO_SIGNIFICANT_DIFFERENCE"


def compare_dir(root: pathlib.Path, a: str, b: str, alpha: float = 0.01) -> dict:
    files = [root] if root.is_file() else sorted(root.glob("*/trials.csv"))
    out = {"label": LABEL, "a": a, "b": b, "alpha": alpha, "sweeps": {}}
    for f in files:
        rows = load(f)
        if not rows:
            continue
        recs = {r["receiver"] for r in rows}
        if a not in recs or b not in recs:
            continue
        s = compare_rows(rows, a, b)
        s["verdict"] = verdict(s["pooled"], alpha)
        out["sweeps"][rows[0]["sweep"]] = s
    return out


def to_markdown(res: dict) -> str:
    a, b = res["a"], res["b"]
    lines = [f"# Paired receiver comparison: {a} (A) vs {b} (B)", "",
             f"Label: **{res['label']}**. Exact McNemar on paired trials; alpha {res['alpha']}. Generated by "
             "`python -m m17link_sdr.compare`.", "",
             "| sweep | trials | A ok | B ok | A only | B only | p | B wrong payload | verdict |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for name, s in res["sweeps"].items():
        p = s["pooled"]
        lines.append(f"| {name} | {p['n']} | {p['a_ok']} | {p['b_ok']} | {p['a_only']} | {p['b_only']} | "
                     f"{p['p_mcnemar']:.3g} | {p['b_wrong_payload']} | {s['verdict']} |")
    th = [(n, s["threshold_cnr_db"]) for n, s in res["sweeps"].items() if "threshold_cnr_db" in s]
    if th:
        lines += ["", "## Threshold CNR (dB in 12.5 kHz, linear interpolation)", "",
                  "| sweep | A 50 % | B 50 % | A 90 % | B 90 % |", "|---|---:|---:|---:|---:|"]
        for n, t in th:
            lines.append(f"| {n} | {t['a']['0.5']} | {t['b']['0.5']} | {t['a']['0.9']} | {t['b']['0.9']} |")
    lines += ["", "## Failure modes per point (A / B)", "",
              "| sweep | value | n | A ok | B ok | A only | B only | p | A modes | B modes |",
              "|---|---|---:|---:|---:|---:|---:|---:|---|---|"]
    for name, s in res["sweeps"].items():
        for p in s["points"]:
            fm = lambda m: ", ".join(f"{k} {v}" for k, v in sorted(m.items()) if k != "ok") or "-"  # noqa: E731
            lines.append(f"| {name} | {p['value']} | {p['n']} | {round(p['a_success'] * p['n'])} | "
                         f"{round(p['b_success'] * p['n'])} | {p['a_only']} | {p['b_only']} | {p['p_mcnemar']:.3g} | "
                         f"{fm(p['a_modes'])} | {fm(p['b_modes'])} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m17link-compare", description=__doc__.split("\n\n")[0])
    ap.add_argument("path", nargs="?", default="sdr/results/sweeps", help="a trials.csv or a directory of sweeps")
    ap.add_argument("--a", default="baseline")
    ap.add_argument("--b", default="modem")
    ap.add_argument("--alpha", type=float, default=0.01)
    ap.add_argument("--gate", action="store_true", help="exit 1 if B is significantly worse or decodes a wrong payload")
    ap.add_argument("--out", help="write compare.json and COMPARE.md here")
    a = ap.parse_args(argv)
    res = compare_dir(pathlib.Path(a.path), a.a, a.b, a.alpha)
    if not res["sweeps"]:
        print(f"no paired trials of {a.a} and {a.b} under {a.path}", file=sys.stderr)
        return 2
    md = to_markdown(res)
    if a.out:
        o = pathlib.Path(a.out)
        o.mkdir(parents=True, exist_ok=True)
        (o / "compare.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        (o / "COMPARE.md").write_text(md, encoding="utf-8")
    print(md)
    bad = {n: s["verdict"] for n, s in res["sweeps"].items() if s["verdict"] in ("B_WORSE", "FAIL_WRONG_PAYLOAD")}
    if a.gate:
        print(json.dumps({"gate": "FAIL" if bad else "PASS", "failing": bad}))
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
