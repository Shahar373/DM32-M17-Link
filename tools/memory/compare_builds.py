#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compare two firmware builds' memory use (output of analyze_firmware.py, or build directories analyzed on the fly).

  python3 tools/memory/compare_builds.py --baseline BASE --candidate CAND [--output DIR] [--top 60]

BASE and CAND are each an analysis directory (with analysis.json), an analysis.json file, or a build directory (with
the .elf and .map). Objects are matched by (output section, object file, symbol); a static that moved between
.bss and .ram_lo counts as changed, not as one removal and one addition. Writes compare.json and COMPARE.md when
--output is given, and prints the summary.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_firmware as af  # noqa: E402


def load(path):
	if os.path.isdir(path) and os.path.exists(os.path.join(path, "analysis.json")):
		path = os.path.join(path, "analysis.json")
	if path.endswith(".json"):
		with open(path) as f:
			return json.load(f)
	return af.analyze(path)


def key(o):
	region = "RAM" if o["region"] in ("RAM",) else ("MODEM" if o["region"] == "MODEM_BSS" else "FLASH")
	return (region, o["object"], o["symbol"] or o["input"])


def compare(a, b, top=60):
	def index(r):
		d = defaultdict(int)
		for o in r["objects"]:
			if o["region"] == "RAM" or o["region"] == "MODEM_BSS":
				d[key(o)] += o["size"]
			if o["flash"]:
				d[("FLASH", o["object"], o["symbol"] or o["input"])] += o["size"]
		return d
	ia, ib = index(a), index(b)
	diffs = []
	for k in set(ia) | set(ib):
		d = ib.get(k, 0) - ia.get(k, 0)
		if d:
			diffs.append({"region": k[0], "object": k[1], "symbol": k[2], "baseline": ia.get(k, 0),
				      "candidate": ib.get(k, 0), "delta": d,
				      "status": "removed" if k not in ib else ("added" if k not in ia else "changed")})
	sa, sb = a["summary"], b["summary"]
	fields = ["flash_used", "flash_text", "flash_rodata", "flash_ramfunc_load", "flash_data_load", "flash_free",
		  "ram_used", "ram_vectors", "ram_ramfunc", "ram_lo", "ram_data", "ram_bss", "ram_heap", "ram_free",
		  "ram_padding", "flash_padding", "modem_bss_used"]
	summary = {f: {"baseline": sa.get(f), "candidate": sb.get(f),
		       "delta": (sb.get(f) or 0) - (sa.get(f) or 0)} for f in fields}
	groups = {}
	for g in sorted(set(a["groups"]) | set(b["groups"])):
		ga, gb = a["groups"].get(g, {}), b["groups"].get(g, {})
		groups[g] = {f: (gb.get(f, 0) - ga.get(f, 0)) for f in ("ram", "modem_ram", "flash")}
	# stacks: per task free bytes
	st = {}
	for t in a.get("stacks", []):
		st[t["task"]] = {"baseline_free": t["free"], "candidate_free": None}
	for t in b.get("stacks", []):
		st.setdefault(t["task"], {"baseline_free": None})["candidate_free"] = t["free"]
	# the per-object deltas must add up to the totals (padding aside): a check, not a correction
	ram_obj = sum(d["delta"] for d in diffs if d["region"] == "RAM")
	flash_obj = sum(d["delta"] for d in diffs if d["region"] == "FLASH")
	check = {"ram_objects_delta": ram_obj, "ram_padding_delta": summary["ram_padding"]["delta"],
		 "ram_total_delta": summary["ram_used"]["delta"],
		 "ram_ok": ram_obj + summary["ram_padding"]["delta"] == summary["ram_used"]["delta"],
		 "flash_objects_delta": flash_obj, "flash_padding_delta": summary["flash_padding"]["delta"],
		 "flash_total_delta": summary["flash_used"]["delta"],
		 "flash_ok": flash_obj + summary["flash_padding"]["delta"] == summary["flash_used"]["delta"]}
	return {"baseline": a["label"], "candidate": b["label"], "baseline_sha256": a.get("sha256"),
		"candidate_sha256": b.get("sha256"), "summary": summary, "groups": groups, "stacks": st, "check": check,
		"ram_diffs": sorted((d for d in diffs if d["region"] != "FLASH"), key=lambda d: d["delta"])[:top * 4],
		"flash_diffs": sorted((d for d in diffs if d["region"] == "FLASH"), key=lambda d: d["delta"])[:top * 4],
		"top": top}


def markdown(c):
	L = [f"# {c['candidate']} compared with {c['baseline']}", "",
	     "| Measure | Baseline | Candidate | Delta |", "|---|---:|---:|---:|"]
	for f, v in c["summary"].items():
		L.append(f"| {f} | {af.fmt(v['baseline'])} | {af.fmt(v['candidate'])} | {v['delta']:+,} |")
	ck = c["check"]
	L += ["", f"Reconciliation: RAM objects {ck['ram_objects_delta']:+,} + padding {ck['ram_padding_delta']:+,} = "
	      f"{ck['ram_total_delta']:+,} ({'OK' if ck['ram_ok'] else 'MISMATCH'}); flash objects "
	      f"{ck['flash_objects_delta']:+,} + padding {ck['flash_padding_delta']:+,} = {ck['flash_total_delta']:+,} "
	      f"({'OK' if ck['flash_ok'] else 'MISMATCH'})."]
	L += ["", "## By subsystem", "", "| Subsystem | RAM | Modem RAM | Flash |", "|---|---:|---:|---:|"]
	for g, v in sorted(c["groups"].items(), key=lambda kv: kv[1]["ram"]):
		if any(v.values()):
			L.append(f"| {g} | {v['ram']:+,} | {v['modem_ram']:+,} | {v['flash']:+,} |")
	if c["stacks"]:
		L += ["", "## Static stack margin (free bytes)", "", "| Task | Baseline | Candidate |", "|---|---:|---:|"]
		for t, v in c["stacks"].items():
			L.append(f"| {t} | {v.get('baseline_free')} | {v.get('candidate_free')} |")
	for title, rows in (("RAM changes", c["ram_diffs"]), ("Flash changes", c["flash_diffs"])):
		L += ["", f"## {title} (largest first)", "", "| Delta | Status | Symbol | Object |", "|---:|---|---|---|"]
		for d in sorted(rows, key=lambda d: -abs(d["delta"]))[:c["top"]]:
			L.append(f"| {d['delta']:+,} | {d['status']} | `{d['symbol']}` | {d['object']} |")
	return "\n".join(L) + "\n"


def main(argv=None):
	ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
	ap.add_argument("--baseline", required=True)
	ap.add_argument("--candidate", required=True)
	ap.add_argument("--output")
	ap.add_argument("--top", type=int, default=60)
	a = ap.parse_args(argv)
	c = compare(load(a.baseline), load(a.candidate), a.top)
	if a.output:
		os.makedirs(a.output, exist_ok=True)
		json.dump(c, open(os.path.join(a.output, "compare.json"), "w"), indent=1)
		open(os.path.join(a.output, "COMPARE.md"), "w").write(markdown(c))
	s = c["summary"]
	print(f"{c['candidate']} vs {c['baseline']}: FLASH {s['flash_used']['delta']:+,} B, RAM {s['ram_used']['delta']:+,} B "
	      f"(reconciled: RAM {'OK' if c['check']['ram_ok'] else 'MISMATCH'}, flash {'OK' if c['check']['flash_ok'] else 'MISMATCH'})")
	return 0 if c["check"]["ram_ok"] and c["check"]["flash_ok"] else 1


if __name__ == "__main__":
	sys.exit(main())
