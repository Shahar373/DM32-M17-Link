#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Collect the per-build results of tools/memory/build_matrix.sh into one matrix (JSON and CSV).

  python3 tools/memory/collect_matrix.py --matrix firmware/memory/matrix.tsv --dir firmware/_work/memory \\
      --output firmware/_work/memory/matrix.json [--csv matrix.csv]

Each row: identity (meta.json), resolved switches (config.txt), sizes and regions (analysis.json), static stack
margins (stack.txt), warnings and errors (build.log), and the deltas against B00 and against the row's own base
profile (an experiment on m17link-lean is compared with B18). Status: MEASURED, BUILD FAILED or UNAVAILABLE.
"""
import argparse
import csv
import json
import os
import re

BASE_ROW = {"m17link-integration": "B00", "m17link-lean": "B18", "m17link-lean-net": "B19"}
FIELDS = ["flash_text", "flash_rodata", "flash_ramfunc_load", "flash_data_load", "flash_used", "flash_free",
	  "ram_vectors", "ram_ramfunc", "ram_lo", "ram_data", "ram_bss", "ram_heap", "ram_used", "ram_free",
	  "modem_bss_used", "ram_padding", "flash_padding"]


def rows(matrix):
	for line in open(matrix):
		if line.startswith("#") or not line.strip():
			continue
		p = line.rstrip("\n").split("\t")
		yield {"id": p[0], "base": p[1], "extra": p[2], "kind": p[3], "description": p[4]}


def load(d, r):
	out = dict(r)
	meta = os.path.join(d, "meta.json")
	out["meta"] = json.load(open(meta)) if os.path.exists(meta) else {}
	cfg = os.path.join(d, "config.txt")
	if os.path.exists(cfg):
		kv = dict(l.strip().split("=", 1) for l in open(cfg) if re.match(r"^[A-Z0-9_]+=[yn]$", l.strip()))
		out["enabled"] = sorted(k for k, v in kv.items() if v == "y")
		out["disabled"] = sorted(k for k, v in kv.items() if v == "n")
	log = os.path.join(d, "build.log")
	text = open(log, errors="replace").read() if os.path.exists(log) else ""
	out["warnings"] = [l for l in text.splitlines() if "warning:" in l][:20]
	out["errors"] = [l for l in text.splitlines() if re.search(r"error[:\]]", l)][:20]
	an = os.path.join(d, "analysis.json")
	if r["kind"] == "none":
		out["status"] = "UNAVAILABLE"
	elif not os.path.exists(an):
		out["status"] = "BUILD FAILED" if text else "NOT TESTED"
	else:
		a = json.load(open(an))
		out["status"] = "MEASURED"
		out["sha256"] = a["sha256"]
		out["summary"] = {k: a["summary"].get(k) for k in FIELDS + ["flash_length", "ram_length", "flash_percent",
										  "ram_percent", "modem_bss_length"]}
		out["groups"] = a["groups"]
		out["stacks"] = a["stacks"]
		out["accounting_ok"] = a["accounting_ok"]
		out["discrepancies"] = a["discrepancies"]
	return out


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--matrix", required=True)
	ap.add_argument("--dir", required=True)
	ap.add_argument("--output", required=True)
	ap.add_argument("--csv")
	a = ap.parse_args()
	res = [load(os.path.join(a.dir, r["id"]), r) for r in rows(a.matrix)]
	by = {r["id"]: r for r in res}
	b00 = by.get("B00", {}).get("summary")
	for r in res:
		if "summary" not in r:
			continue
		for ref_name, ref in (("vs_b00", b00), ("vs_base", by.get(BASE_ROW.get(r["base"], "B00"), {}).get("summary"))):
			if ref:
				r[ref_name] = {k: (r["summary"][k] or 0) - (ref[k] or 0) for k in FIELDS}
		if r["stacks"]:
			r["least_stack"] = min(r["stacks"], key=lambda t: t["free"])
	b0 = by.get("B00", {}).get("enabled", [])
	for r in res:
		if "enabled" in r:
			r["turned_off"] = sorted(set(b0) - set(r["enabled"]))
			r["turned_on"] = sorted(set(r["enabled"]) - set(b0))
	json.dump({"rows": res}, open(a.output, "w"), indent=1)
	csvp = a.csv or os.path.splitext(a.output)[0] + ".csv"
	with open(csvp, "w", newline="") as f:
		w = csv.writer(f)
		w.writerow(["id", "kind", "status", "description", "flash_text", "flash_rodata", "flash_used", "flash_free",
			    "ram_data", "ram_bss", "ram_lo", "ram_used", "ram_free", "d_flash_b00", "d_ram_b00",
			    "d_flash_base", "d_ram_base", "least_stack_task", "least_stack_free", "turned_off", "warnings",
			    "sha256"])
		for r in res:
			s = r.get("summary", {})
			v0, vb = r.get("vs_b00", {}), r.get("vs_base", {})
			ls = r.get("least_stack", {})
			w.writerow([r["id"], r["kind"], r["status"], r["description"], s.get("flash_text"), s.get("flash_rodata"),
				    s.get("flash_used"), s.get("flash_free"), s.get("ram_data"), s.get("ram_bss"), s.get("ram_lo"),
				    s.get("ram_used"), s.get("ram_free"), v0.get("flash_used"), v0.get("ram_used"),
				    vb.get("flash_used"), vb.get("ram_used"), ls.get("task"), ls.get("free"),
				    " ".join(r.get("turned_off", [])), len(r.get("warnings", [])), r.get("sha256")])
	print(f"{len(res)} rows -> {a.output}, {csvp}")


if __name__ == "__main__":
	main()
