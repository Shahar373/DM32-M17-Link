#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Static RAM and flash accounting of a RadioFoundry / M17Link firmware build.

Reads the build's ELF (section headers and symbol table, parsed here with the standard library: no pyelftools) and
its GNU ld map (every input section with the object it came from, and every *fill*). The map is the accounting's
source of truth: input sections never overlap, so summing them cannot double count unions, aliases or several
symbols at one address. Symbols only name what the map attributes. Linker-defined symbols (no size) are ignored.

Totals are checked three ways and every disagreement is reported, never hidden:
  1. each output section: its size == its input sections + fills + gaps;
  2. RAM and FLASH used (as ld --print-memory-usage computes it: the highest end in the region less its origin,
     flash by load address) == the sum of the region's sections + the gaps between them;
  3. if csky-elf-size is found (--tools, or the pinned toolchain), its section sizes == the ELF's.

Usage:
  python3 tools/memory/analyze_firmware.py --build BUILD_DIR --output OUT_DIR [--label NAME]
      [--stack-report stack-check.txt] [--meta meta.json] [--tools /path/to/csky-elf-]

Writes OUT_DIR/analysis.json, OUT_DIR/*.csv, OUT_DIR/REPORT.md and OUT_DIR/report.html (self-contained).
"""
from __future__ import annotations

import argparse
import csv
import glob
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from collections import defaultdict

SCHEMA = 1

# --------------------------------------------------------------------------------------------------------------------
# ELF32 (little endian; C-SKY is LE) section headers and symbols
# --------------------------------------------------------------------------------------------------------------------
SHF_WRITE, SHF_ALLOC, SHF_EXEC = 1, 2, 4
SHT_NOBITS, SHT_SYMTAB = 8, 2
STT = {0: "NOTYPE", 1: "OBJECT", 2: "FUNC", 3: "SECTION", 4: "FILE"}
STB = {0: "LOCAL", 1: "GLOBAL", 2: "WEAK"}


def read_elf(path):
	with open(path, "rb") as f:
		data = f.read()
	if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
		raise SystemExit(f"{path}: not a little-endian ELF32 file")
	e_shoff, = struct.unpack_from("<I", data, 0x20)
	e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 0x2E)
	raw = []
	for i in range(e_shnum):
		raw.append(struct.unpack_from("<IIIIIIIIII", data, e_shoff + i * e_shentsize))
	shstr = raw[e_shstrndx]

	def cstr(off_tab, off):
		end = data.index(b"\0", off_tab + off)
		return data[off_tab + off:end].decode("latin-1")

	sections = []
	for i, (name, typ, flags, addr, off, size, link, info, align, entsize) in enumerate(raw):
		sections.append({"index": i, "name": cstr(shstr[4], name), "type": typ, "flags": flags, "addr": addr,
				 "offset": off, "size": size, "link": link, "align": align, "entsize": entsize})
	symbols = []
	for s in sections:
		if s["type"] != SHT_SYMTAB:
			continue
		strtab = sections[s["link"]]
		for j in range(s["size"] // 16):
			st_name, st_value, st_size, st_info, st_other, st_shndx = struct.unpack_from(
				"<IIIBBH", data, s["offset"] + j * 16)
			typ = STT.get(st_info & 0xF, str(st_info & 0xF))
			if typ in ("SECTION", "FILE") or st_shndx == 0 or st_shndx >= 0xFF00:
				continue
			symbols.append({"name": cstr(strtab["offset"], st_name), "addr": st_value, "size": st_size,
					"type": typ, "bind": STB.get(st_info >> 4, str(st_info >> 4)),
					"section": sections[st_shndx]["name"] if st_shndx < len(sections) else "?"})
	return sections, symbols


# --------------------------------------------------------------------------------------------------------------------
# GNU ld map
# --------------------------------------------------------------------------------------------------------------------
RE_REGION = re.compile(r"^(\S+)\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)(?:\s+(\S+))?\s*$")
RE_OUT = re.compile(r"^(\.[\w.]+|[A-Za-z_][\w.]*)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)(?:\s+load address 0x([0-9a-f]+))?\s*$")
RE_OUT_NAME = re.compile(r"^(\.[\w.]+)\s*$")
RE_OUT_CONT = re.compile(r"^\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)(?:\s+load address 0x([0-9a-f]+))?\s*$")
RE_IN = re.compile(r"^ (\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S.*)$")
RE_IN_NAME = re.compile(r"^ ([.\w][^\s]*|COMMON)\s*$")
RE_IN_CONT = re.compile(r"^\s{4,}0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S.*)$")
RE_FILL = re.compile(r"^ \*fill\*\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)")


def read_map(path, build_dir):
	with open(path, encoding="latin-1") as f:
		lines = f.read().splitlines()
	regions = {}
	i = 0
	while i < len(lines) and not lines[i].startswith("Memory Configuration"):
		i += 1
	i += 1
	while i < len(lines) and not lines[i].startswith("Linker script and memory map"):
		m = RE_REGION.match(lines[i])
		if m and m.group(1) not in ("Name", "*default*"):
			regions[m.group(1)] = {"origin": int(m.group(2), 16), "length": int(m.group(3), 16)}
		i += 1
	outs = []
	cur = None
	pend_out = pend_in = None
	prefix = build_dir.rstrip("/") + "/"
	reserve = None	# ". = (. + NAME)": the next *fill* is a block the linker script reserves (the IRQ stack), not padding
	rx_reserve = re.compile(r"^\s+0x[0-9a-f]+\s+\. = \(\. \+ (\w+)\)")
	for line in lines[i:]:
		mr = rx_reserve.match(line)
		if mr:
			reserve = mr.group(1)
			continue
		if pend_out is not None:
			m = RE_OUT_CONT.match(line)
			if m:
				cur = {"name": pend_out, "addr": int(m.group(1), 16), "size": int(m.group(2), 16),
				       "lma": int(m.group(3), 16) if m.group(3) else None, "inputs": [], "fills": 0}
				outs.append(cur)
			pend_out = None
			continue
		if pend_in is not None:
			m = RE_IN_CONT.match(line)
			pend_name = pend_in
			pend_in = None
			if m and cur is not None:
				_add_input(cur, pend_name, m.group(1), m.group(2), m.group(3), prefix)
				continue
		if line.startswith("/DISCARD/"):
			cur = None
			continue
		m = RE_OUT.match(line)
		if m and not line.startswith(" "):
			cur = {"name": m.group(1), "addr": int(m.group(2), 16), "size": int(m.group(3), 16),
			       "lma": int(m.group(4), 16) if m.group(4) else None, "inputs": [], "fills": 0}
			outs.append(cur)
			continue
		m = RE_OUT_NAME.match(line)
		if m and not line.startswith(" "):
			pend_out = m.group(1)
			continue
		if cur is None:
			continue
		m = RE_FILL.match(line)
		if m:
			if reserve:
				cur["inputs"].append({"name": reserve, "addr": int(m.group(1), 16), "size": int(m.group(2), 16),
						      "object": "<linker script>", "reserved": True})
				reserve = None
			else:
				cur["fills"] += int(m.group(2), 16)
			continue
		if line.strip() and not line.lstrip().startswith("0x"):
			reserve = None
		m = RE_IN.match(line)
		if m and not m.group(1).startswith("*"):
			_add_input(cur, m.group(1), m.group(2), m.group(3), m.group(4), prefix)
			continue
		m = RE_IN_NAME.match(line)
		if m:
			pend_in = m.group(1)
	return regions, outs


def _add_input(cur, name, addr, size, obj, prefix):
	size = int(size, 16)
	if size == 0:
		return
	obj = obj.strip()
	if obj.startswith(prefix):
		obj = obj[len(prefix):]
	# archives: keep the archive's file name and the member
	am = re.match(r".*/([^/]+\.a)\((.+)\)$", obj)
	if am:
		obj = f"{am.group(1)}({am.group(2)})"
	cur["inputs"].append({"name": name, "addr": int(addr, 16), "size": size, "object": obj})


# --------------------------------------------------------------------------------------------------------------------
# Classification (documented in docs/memory/RAM_ANALYSIS.md, "Subsystem rules")
# --------------------------------------------------------------------------------------------------------------------
GROUPS = ["M17", "DMR", "Analog FM", "Broadcast FM", "AM", "GPS", "Networking", "UI", "Hebrew", "Messenger",
	  "HostLink", "Audio", "Codec2", "RTOS", "Hardware drivers", "Diagnostics", "Band Scope", "Radio core",
	  "Storage", "C runtime", "Merged strings", "Other"]

# (regex on object path, group); first match wins. Symbol rules below override.
OBJ_RULES = [
	(r"m17link_apps/m17l_scope", "Band Scope"),
	(r"m17link_apps/m17l_(msgr|quick|qsync|store|rf_store|vd|vmsg|settings)", "Messenger"),
	(r"m17link_apps/m17l_(lq|lt)", "M17"),
	(r"m17link_apps/", "Messenger"),
	(r"m17link_codec/|third_party/c2fx|core/mbe/", "Codec2"),
	(r"core/m17link/(kiss|m17_tnc|m17link_port)", "HostLink"),
	(r"core/m17link/m17link_ui", "UI"),
	(r"core/m17link/", "M17"),
	(r"core/m17/|core/air/|radio_m17|m17_", "M17"),
	(r"core/ui/(m17h_|cjk_)", "Hebrew"),
	(r"core/ui/ui_svc_m17_msg|core/ui/ui_svc_data", "Messenger"),
	(r"core/ui/(ui_gps|ui_position|ui_svc_position|ui_satellite)", "GPS"),
	(r"core/ui/|core/input/|drivers/input/", "UI"),
	(r"core/net/|core/snmp/|hostlink_net|hostlink_ppp|ipGateway|core/dmr/udp", "Networking"),
	(r"core/hostlink/|core/cps/|uart\.o|link_uart", "HostLink"),
	(r"core/debuglink/|core/crash/|core/support/|watchdog|task_stack|crash_hrc|diag_", "Diagnostics"),
	(r"core/position/|drivers/gps/|gps_hrc|nmea", "GPS"),
	(r"bcast", "Broadcast FM"),
	(r"core/radio/(radio_am|am_)|_am\.o", "AM"),
	(r"core/radio/(radio_fm|fm_|subtone|dtmf|ctcss|dcs|tones|sigtone)|fm_rx_audio|core/fm/|drivers/rf/subaudio",
	 "Analog FM"),
	(r"core/dmr/|dmr_glue|dmr_rfburst|core/radio/roam|ambe|core/fec/", "DMR"),
	(r"audio_pcm|vocoder|core/radio/beep|core/audio/", "Audio"),
	(r"FreeRTOS|platform/hrc7000/freertos|core/app/app\.o", "RTOS"),
	(r"core/codeplug/|core/storage/|core/settings/|drivers/flash/|flash_spi", "Storage"),
	(r"core/radio/", "Radio core"),
	(r"libc\.a|libgcc\.a|libm\.a", "C runtime"),
	(r"platform/|drivers/|boards/", "Hardware drivers"),
]
SYM_RULES = [
	(r"^ucHeap$", "RTOS"),
	(r"^_Irq_Stack_Size$", "RTOS"),
	(r"^fb_words$|^row_hash$", "UI"),
	(r"scope", "Band Scope"),
	(r"^static_codec$", "Codec2"),
	# analog FM lives inside the radio state machine and the chip drivers, not in objects of its own: by symbol
	(r"^(fm_|hrc7000_fm_|fd6818_fm|hrc_fm_|dtmf_|ctcss_|dcs_|subaudio|sigtone|sig_tone|radio_squelch|squelch_|"
	 r"tone_|tones_|vox_)", "Analog FM"),
]


def classify(obj, sym):
	for rx, g in SYM_RULES:
		if sym and re.search(rx, sym):
			return g
	for rx, g in OBJ_RULES:
		if re.search(rx, obj):
			return g
	return "Other"


# Functional categories (the report's sections 4-17). Several may apply; each object is listed under each that fits
CATS = [
	("Task stacks", r"stack|^_Irq_Stack_Size$"),
	("Heap", r"^ucHeap$"),
	("Queue storage", r"(^|_)(q|queue|ring|rxq|txq|evq|fifo)(_|$|\d)|_q$|queue"),
	("Audio buffers", r"(spk|mic|pcm|audio|frame)"),
	("Network buffers", r"(ip|tcp|ppp|http|json|conns|packet|udp|snmp|mdns|tftp)"),
	("UI work areas", r"(fb_|row_hash|ui_|view|draw|menu|recent|picks)"),
]


def categories(obj, sym, group):
	cats = []
	text = sym or ""
	for name, rx in CATS:
		if re.search(rx, text, re.I):
			cats.append(name)
	if group == "GPS":
		cats.append("GPS resources")
	if group == "Codec2":
		cats.append("Codec2 resources")
	if group in ("M17", "DMR", "Messenger", "HostLink"):
		cats.append("Protocol state")
	if group == "Audio" and "Audio buffers" not in cats:
		cats.append("Audio buffers")
	if group == "Networking" and "Network buffers" not in cats:
		cats.append("Network buffers")
	if group in ("UI", "Hebrew") and "UI work areas" not in cats:
		cats.append("UI work areas")
	return cats


# --------------------------------------------------------------------------------------------------------------------
def region_of(addr, regions):
	for n, r in regions.items():
		if r["origin"] <= addr < r["origin"] + r["length"]:
			return n
	return None


def find_tools(arg):
	if arg:
		return arg
	here = os.path.dirname(os.path.abspath(__file__))
	cand = os.path.join(here, "..", "..", "firmware", "_work", "toolchain", "opt", "csky-elf", "bin", "csky-elf-")
	if os.path.exists(cand + "size"):
		return os.path.normpath(cand)
	w = shutil.which("csky-elf-size")
	return w[:-4] if w else None


def parse_stack_report(path):
	"""tools/stack_check.py output ('  ui  ok  stack 2064  deepest 1476  free 392 (...)')."""
	if not path or not os.path.exists(path):
		return []
	out = []
	rx = re.compile(r"^\s{2}(\S+)\s+(\w+)\s+stack\s+(\d+)\s+deepest\s+(\d+)\s+free\s+(-?\d+)\s+\((.*)\)")
	with open(path) as f:
		for line in f:
			m = rx.match(line)
			if m:
				out.append({"task": m.group(1), "status": m.group(2), "stack": int(m.group(3)),
					    "deepest": int(m.group(4)), "free": int(m.group(5)), "where": m.group(6)})
	return out


def analyze(build, label=None, stack_report=None, meta=None, tools=None):
	elfs = sorted(glob.glob(os.path.join(build, "*.elf")))
	maps = sorted(glob.glob(os.path.join(build, "*.map")))
	if not elfs or not maps:
		raise SystemExit(f"{build}: no .elf or .map")
	elf, mapf = elfs[0], maps[0]
	sections, symbols = read_elf(elf)
	# the map names objects by the path make used (BUILD=...), relative to the tree's root
	map_text_head = open(mapf, encoding="latin-1").read()
	m = re.search(r"^LOAD (\S+)/core/", map_text_head, re.M) or re.search(r"^LOAD (\S+?)/[^/]+\.o$", map_text_head, re.M)
	build_prefix = m.group(1) if m else build
	regions, outs = read_map(mapf, build_prefix)
	discrepancies = []

	alloc = {s["name"]: s for s in sections if s["flags"] & SHF_ALLOC and s["size"] > 0}
	# 1. per output section
	osec = []
	merged_total = 0
	for o in outs:
		if o["name"] not in alloc:
			continue
		s = alloc[o["name"]]
		# SHF_MERGE input sections (.rodata.str1.*) are listed at their size before ld merged duplicate strings,
		# at addresses that overlap the next input. Clip each to where the next one starts (or the section ends):
		# the clipped bytes are what merging saved, reported, not counted
		o["inputs"].sort(key=lambda x: x["addr"])
		merged = 0
		for k, x in enumerate(o["inputs"]):
			lim = o["inputs"][k + 1]["addr"] if k + 1 < len(o["inputs"]) else o["addr"] + o["size"]
			if x["addr"] + x["size"] > lim:
				cut = x["addr"] + x["size"] - max(lim, x["addr"])
				x["merged_away"] = cut
				x["size"] -= cut
				merged += cut
		o["inputs"] = [x for x in o["inputs"] if x["size"] > 0]
		merged_total += merged
		inputs = sum(x["size"] for x in o["inputs"])
		# gaps the map shows neither as input nor as *fill* (alignment by ". = ALIGN")
		spans = sorted((x["addr"], x["size"]) for x in o["inputs"])
		gap = 0
		pos = o["addr"]
		for a, sz in spans:
			if a > pos:
				gap += a - pos
			pos = max(pos, a + sz)
		gap += max(0, o["addr"] + o["size"] - pos)
		nobits = s["type"] == SHT_NOBITS
		reg = region_of(o["addr"], regions)
		lreg = region_of(o["lma"], regions) if o["lma"] is not None else reg
		rec = {"name": o["name"], "vma": o["addr"], "lma": o["lma"] if o["lma"] is not None else o["addr"],
		       "size": o["size"], "elf_size": s["size"], "inputs": inputs, "fill_and_align": gap,
		       "region": reg, "load_region": lreg if not nobits else reg, "nobits": nobits, "merged_away": merged,
		       "kind": "code" if s["flags"] & SHF_EXEC else ("rw" if s["flags"] & SHF_WRITE else "ro")}
		if o["size"] != s["size"]:
			discrepancies.append(f"{o['name']}: map size {o['size']} != ELF size {s['size']}")
		if inputs + gap != o["size"]:
			discrepancies.append(f"{o['name']}: inputs {inputs} + gaps {gap} != {o['size']} (overlap in the map?)")
		osec.append(rec)
	for n in alloc:
		if n not in {o["name"] for o in osec}:
			discrepancies.append(f"{n}: allocated in the ELF but not found in the map")

	# 2. regions, as ld --print-memory-usage: highest end less origin (flash by load address)
	reg_use = {}
	for rn, r in regions.items():
		ends = []
		parts = 0
		for o in osec:
			if o["region"] == rn and not (o["load_region"] != rn and o["region"] != rn):
				ends.append(o["vma"] + o["size"])
				parts += o["size"]
			elif o["load_region"] == rn and not o["nobits"] and o["region"] != rn:
				ends.append(o["lma"] + o["size"])
				parts += o["size"]
		used = (max(ends) - r["origin"]) if ends else 0
		reg_use[rn] = {"origin": r["origin"], "length": r["length"], "used": used, "free": r["length"] - used,
			       "percent": round(100.0 * used / r["length"], 2) if r["length"] else 0,
			       "sections_sum": parts, "inter_section_gaps": used - parts}
	# a NOBITS section in a region whose content is only reserved (e.g. .ram_lo has a load address but no bytes)
	# counts in its VMA region only; that is handled above by the nobits test

	# 3. csky-elf-size cross-check
	tool = find_tools(tools)
	size_check = None
	if tool and os.path.exists(tool + "size"):
		try:
			txt = subprocess.run([tool + "size", "-A", elf], capture_output=True, text=True, check=True).stdout
			got = {}
			for line in txt.splitlines():
				p = line.split()
				if len(p) == 3 and p[1].isdigit():
					got[p[0]] = int(p[1])
			bad = [f"{n}: size(1) {got.get(n)} != ELF {alloc[n]['size']}" for n in alloc if got.get(n) != alloc[n]["size"]]
			size_check = {"tool": tool + "size", "ok": not bad, "mismatches": bad}
			discrepancies += bad
		except (OSError, subprocess.CalledProcessError) as e:
			size_check = {"tool": tool + "size", "ok": False, "error": str(e)}

	# objects: one per input section, named by the symbols inside it
	by_addr = defaultdict(list)
	for s in symbols:
		by_addr[s["addr"]].append(s)
	sym_sorted = sorted((s for s in symbols if s["size"] > 0), key=lambda s: s["addr"])
	import bisect
	sym_addrs = [s["addr"] for s in sym_sorted]
	objects = []
	osec_by_name = {o["name"]: o for o in osec}
	for o in outs:
		if o["name"] not in osec_by_name:
			continue
		rec = osec_by_name[o["name"]]
		for x in o["inputs"]:
			lo, hi = x["addr"], x["addr"] + x["size"]
			k = bisect.bisect_left(sym_addrs, lo)
			inside = []
			while k < len(sym_sorted) and sym_sorted[k]["addr"] < hi:
				inside.append(sym_sorted[k])
				k += 1
			# deduplicate aliases (same address and size): keep the global or first name, list the rest
			seen = {}
			for s in inside:
				key = (s["addr"], s["size"])
				if key in seen:
					seen[key]["aliases"].append(s["name"])
				else:
					seen[key] = {"name": s["name"], "addr": s["addr"], "size": s["size"], "type": s["type"],
						     "bind": s["bind"], "aliases": []}
			syms = sorted(seen.values(), key=lambda s: -s["size"])
			named = sum(s["size"] for s in syms)
			# an input section name like .bss.fb_words names its symbol even when the symbol table lacks a size
			secname = x["name"]
			short = re.sub(r"^\.(text|rodata|data|bss|ramfunc|ram_lo|modem_bss|sbss|sdata)\.", "", secname)
			primary = syms[0]["name"] if syms else (short if short != secname else "")
			if x.get("reserved"):
				primary = secname
			kind = rec["kind"]
			if rec["nobits"]:
				sub = "bss"
			elif kind == "code":
				sub = "text"
			elif kind == "ro":
				sub = "rodata"
			else:
				sub = "data"
			# ld merges every object's string literals (SHF_MERGE) into the first such input section: the
			# map can no longer tell which object a string came from, so they are a group of their own
			grp = "Merged strings" if re.search(r"\.str\d\.\d+$|\.str1\.", secname) else classify(x["object"], primary)
			objects.append({
				"section": o["name"], "input": secname, "object": x["object"], "addr": x["addr"],
				"size": x["size"], "symbol": primary, "symbols": [s["name"] for s in syms][:12],
				"n_symbols": len(syms),
				"unnamed_bytes": 0 if x.get("reserved") else (max(0, x["size"] - named) if syms else x["size"]),
				"type": syms[0]["type"] if syms else ("FUNC" if kind == "code" else "OBJECT"),
				"group": grp, "categories": categories(x["object"], primary, grp),
				"ram": rec["region"] == "RAM" or rec["region"] == "MODEM_BSS",
				"flash": rec["load_region"] == "FLASH" and not rec["nobits"],
				"region": rec["region"], "subsection": sub,
			})

	ram_regions = [r for r in ("RAM",) if r in reg_use]
	flash = reg_use.get("FLASH", {})
	ram = reg_use.get("RAM", {})
	# group totals (RAM in the RAM region; MODEM_BSS separately; flash by load)
	groups = {g: {"ram": 0, "modem_ram": 0, "flash": 0, "text": 0, "rodata": 0, "data": 0, "bss": 0} for g in GROUPS}
	for ob in objects:
		g = groups[ob["group"]]
		if ob["region"] == "RAM":
			g["ram"] += ob["size"]
		elif ob["region"] == "MODEM_BSS":
			g["modem_ram"] += ob["size"]
		if ob["flash"]:
			g["flash"] += ob["size"]
		g[ob["subsection"]] = g.get(ob["subsection"], 0) + ob["size"]
	# padding totals
	pad_ram = sum(o["fill_and_align"] for o in osec if o["region"] == "RAM") + ram.get("inter_section_gaps", 0)
	pad_flash = sum(o["fill_and_align"] for o in osec if o["load_region"] == "FLASH" and not o["nobits"]) + \
		flash.get("inter_section_gaps", 0)
	# reconciliation: groups + padding == region used
	ram_sum = sum(g["ram"] for g in groups.values()) + pad_ram
	flash_sum = sum(g["flash"] for g in groups.values()) + pad_flash
	if ram and ram_sum != ram["used"]:
		discrepancies.append(f"RAM: objects {ram_sum - pad_ram} + padding {pad_ram} = {ram_sum} != used {ram['used']}")
	if flash and flash_sum != flash["used"]:
		discrepancies.append(f"FLASH: objects {flash_sum - pad_flash} + padding {pad_flash} = {flash_sum} != used {flash['used']}")

	def secsum(names, field="size"):
		return sum(o[field] for o in osec if o["name"] in names)

	summary = {
		"flash_text": secsum([".text"]), "flash_rodata": secsum([".rodata"]),
		"flash_ramfunc_load": sum(o["size"] for o in osec if o["name"] == ".ramfunc"),
		"flash_data_load": sum(o["size"] for o in osec if o["name"] == ".data"),
		"flash_used": flash.get("used"), "flash_length": flash.get("length"), "flash_free": flash.get("free"),
		"flash_percent": flash.get("percent"),
		"ram_vectors": secsum([".vectors"]), "ram_ramfunc": secsum([".ramfunc"]), "ram_lo": secsum([".ram_lo"]),
		"ram_data": secsum([".data"]), "ram_bss": secsum([".bss"]), "ram_heap": secsum([".rtos_heap"]),
		"ram_used": ram.get("used"), "ram_length": ram.get("length"), "ram_free": ram.get("free"),
		"ram_percent": ram.get("percent"),
		"modem_bss_used": reg_use.get("MODEM_BSS", {}).get("used"),
		"modem_bss_length": reg_use.get("MODEM_BSS", {}).get("length"),
		"ram_padding": pad_ram, "flash_padding": pad_flash, "flash_strings_merged_away": merged_total,
		"ram_unattributed": sum(o["unnamed_bytes"] for o in objects if o["region"] == "RAM"),
		"flash_unattributed": sum(o["unnamed_bytes"] for o in objects if o["flash"]),
	}
	stacks = parse_stack_report(stack_report)
	binf = glob.glob(os.path.join(build, "*.bin"))
	sha = None
	if binf:
		import hashlib
		sha = hashlib.sha256(open(binf[0], "rb").read()).hexdigest()
	result = {"schema": SCHEMA, "label": label or os.path.basename(os.path.normpath(build)), "elf": elf, "map": mapf,
		  "sha256": sha, "meta": meta or {}, "regions": reg_use, "sections": osec, "summary": summary,
		  "groups": groups, "objects": objects, "stacks": stacks, "size_check": size_check,
		  "discrepancies": discrepancies, "accounting_ok": not discrepancies}
	return result


# --------------------------------------------------------------------------------------------------------------------
def top(objects, pred, n=100):
	return sorted((o for o in objects if pred(o)), key=lambda o: -o["size"])[:n]


def fmt(n):
	return f"{n:,}" if isinstance(n, int) else str(n)


def write_outputs(res, out):
	os.makedirs(out, exist_ok=True)
	with open(os.path.join(out, "analysis.json"), "w") as f:
		json.dump(res, f, indent=1)
	cols = ["section", "subsection", "region", "addr", "size", "symbol", "object", "group", "categories", "n_symbols",
		"unnamed_bytes", "input"]
	with open(os.path.join(out, "objects.csv"), "w", newline="") as f:
		w = csv.writer(f)
		w.writerow(cols)
		for o in sorted(res["objects"], key=lambda o: -o["size"]):
			w.writerow([o["section"], o["subsection"], o["region"], f"0x{o['addr']:08x}", o["size"], o["symbol"],
				    o["object"], o["group"], ";".join(o["categories"]), o["n_symbols"], o["unnamed_bytes"],
				    o["input"]])
	with open(os.path.join(out, "groups.csv"), "w", newline="") as f:
		w = csv.writer(f)
		w.writerow(["group", "ram", "modem_ram", "flash", "text", "rodata", "data", "bss"])
		for g, v in res["groups"].items():
			w.writerow([g, v["ram"], v["modem_ram"], v["flash"], v["text"], v["rodata"], v["data"], v["bss"]])
	with open(os.path.join(out, "sections.csv"), "w", newline="") as f:
		w = csv.writer(f)
		w.writerow(["section", "vma", "lma", "size", "region", "load_region", "inputs", "fill_and_align", "kind"])
		for s in res["sections"]:
			w.writerow([s["name"], f"0x{s['vma']:08x}", f"0x{s['lma']:08x}", s["size"], s["region"],
				    s["load_region"], s["inputs"], s["fill_and_align"], s["kind"]])
	with open(os.path.join(out, "REPORT.md"), "w") as f:
		f.write(markdown(res))
	with open(os.path.join(out, "report.html"), "w") as f:
		f.write(html_report(res))


def markdown(res):
	s = res["summary"]
	L = [f"# Memory analysis: {res['label']}", ""]
	L.append(f"ELF `{res['elf']}`, SHA256 of the image `{res['sha256']}`.")
	L.append("")
	L.append(f"Accounting: **{'OK' if res['accounting_ok'] else 'DISCREPANCIES'}**" +
		 ("" if res["accounting_ok"] else ": " + "; ".join(res["discrepancies"])))
	if res["size_check"]:
		L.append(f"Cross-check with `{os.path.basename(res['size_check']['tool'])}`: "
			 f"{'agrees' if res['size_check'].get('ok') else 'DISAGREES'}.")
	L += ["", "| Region | Used | Length | Free | % |", "|---|---:|---:|---:|---:|"]
	for n, r in res["regions"].items():
		L.append(f"| {n} | {fmt(r['used'])} | {fmt(r['length'])} | {fmt(r['free'])} | {r['percent']} |")
	L += ["", "| Part | Bytes |", "|---|---:|"]
	for k in ("flash_text", "flash_rodata", "flash_ramfunc_load", "flash_data_load", "flash_padding", "ram_vectors",
		  "ram_ramfunc", "ram_lo", "ram_data", "ram_bss", "ram_heap", "ram_padding", "ram_unattributed",
		  "flash_unattributed"):
		L.append(f"| {k} | {fmt(s[k])} |")
	L += ["", "## By subsystem", "", "| Subsystem | RAM | Modem RAM | Flash | .text | .rodata |", "|---|---:|---:|---:|---:|---:|"]
	for g, v in sorted(res["groups"].items(), key=lambda kv: -kv[1]["ram"]):
		if v["ram"] or v["flash"] or v["modem_ram"]:
			L.append(f"| {g} | {fmt(v['ram'])} | {fmt(v['modem_ram'])} | {fmt(v['flash'])} | {fmt(v['text'])} | {fmt(v['rodata'])} |")
	objs = res["objects"]

	def table(title, rows, n=100):
		L.extend(["", f"## {title}", "", "| # | Bytes | Section | Symbol | Object | Subsystem |", "|---:|---:|---|---|---|---|"])
		for i, o in enumerate(rows[:n], 1):
			sym = o["symbol"] + (f" (+{o['n_symbols'] - 1})" if o["n_symbols"] > 1 else "")
			L.append(f"| {i} | {fmt(o['size'])} | {o['section']} | `{sym}` | {o['object']} | {o['group']} |")

	table("Top 100 RAM consumers", top(objs, lambda o: o["region"] == "RAM"))
	table("Top 100 flash consumers", top(objs, lambda o: o["flash"]))
	table("Largest functions", top(objs, lambda o: o["subsection"] == "text"), 40)
	table("Read-only tables", top(objs, lambda o: o["subsection"] == "rodata"), 40)
	table("Initialized writable data (.data)", top(objs, lambda o: o["section"] == ".data"), 40)
	table("Modem SRAM (.modem_bss)", top(objs, lambda o: o["region"] == "MODEM_BSS"), 40)
	for cat in ("Queue storage", "Protocol state", "Audio buffers", "Network buffers", "UI work areas",
		    "GPS resources", "Codec2 resources"):
		table(f"{cat} (RAM)", top(objs, lambda o, c=cat: o["region"] == "RAM" and c in o["categories"]), 25)
	if res["stacks"]:
		L += ["", "## Task stacks (static worst case, tools/stack_check.py)", "",
		      "| Task | Stack | Deepest | Free |", "|---|---:|---:|---:|"]
		for t in res["stacks"]:
			L.append(f"| {t['task']} | {t['stack']} | {t['deepest']} | {t['free']} |")
	return "\n".join(L) + "\n"


HTML_CSS = """
body{background:#0d1117;color:#c9d1d9;font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;margin:24px}
h1,h2{color:#e6edf3}h2{border-bottom:1px solid #30363d;padding-bottom:4px;margin-top:28px}
table{border-collapse:collapse;margin:8px 0;font-size:13px}th,td{border:1px solid #30363d;padding:3px 8px}
th{background:#161b22;cursor:pointer}td.n{text-align:right;font-variant-numeric:tabular-nums}
.ok{color:#3fb950}.bad{color:#f85149}.bar{background:#1f6feb;height:10px;display:inline-block}
input{background:#161b22;color:#c9d1d9;border:1px solid #30363d;padding:4px}code{color:#79c0ff}
"""


def html_report(res):
	s = res["summary"]
	data = json.dumps({"objects": [{k: o[k] for k in ("section", "size", "symbol", "object", "group", "region",
							      "subsection")} for o in res["objects"]],
			   "groups": res["groups"]}).replace("</", "<\\/")
	rows = "".join(f"<tr><td>{html.escape(n)}</td><td class=n>{fmt(r['used'])}</td><td class=n>{fmt(r['length'])}"
		       f"</td><td class=n>{fmt(r['free'])}</td><td class=n>{r['percent']}</td></tr>"
		       for n, r in res["regions"].items())
	acc = "<span class=ok>OK</span>" if res["accounting_ok"] else \
		"<span class=bad>DISCREPANCIES: " + html.escape("; ".join(res["discrepancies"])) + "</span>"
	return f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>Memory: {html.escape(res['label'])}</title>
<style>{HTML_CSS}</style></head><body>
<h1>Memory analysis: {html.escape(res['label'])}</h1>
<p>Image SHA256 <code>{res['sha256']}</code>. Accounting: {acc}. All numbers MEASURED from the ELF and the linker map.</p>
<table><tr><th>Region</th><th>Used</th><th>Length</th><th>Free</th><th>%</th></tr>{rows}</table>
<h2>Subsystems</h2><div id=g></div>
<h2>Objects</h2><p>Filter <input id=f placeholder="symbol, object or subsystem"> region
<select id=r><option value="">any</option><option>RAM</option><option>FLASH</option><option>MODEM_BSS</option></select></p>
<div id=t></div>
<script>
const D={data};
function esc(s){{return String(s).replace(/[&<>]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;'}}[c]))}}
const gs=Object.entries(D.groups).filter(e=>e[1].ram||e[1].flash).sort((a,b)=>b[1].ram-a[1].ram);
const mx=Math.max(...gs.map(e=>Math.max(e[1].ram,e[1].flash)));
document.getElementById('g').innerHTML='<table><tr><th>Subsystem</th><th>RAM</th><th></th><th>Flash</th><th></th></tr>'+
 gs.map(e=>`<tr><td>${{esc(e[0])}}</td><td class=n>${{e[1].ram.toLocaleString()}}</td><td><span class=bar style="width:${{300*e[1].ram/mx}}px"></span></td><td class=n>${{e[1].flash.toLocaleString()}}</td><td><span class=bar style="background:#8957e5;width:${{300*e[1].flash/mx}}px"></span></td></tr>`).join('')+'</table>';
function draw(){{const f=document.getElementById('f').value.toLowerCase(),r=document.getElementById('r').value;
 const rows=D.objects.filter(o=>(!r||(r==='FLASH'?o.subsection!=='bss'&&o.region!=='RAM'||o.section==='.data'||o.section==='.ramfunc':o.region===r))&&(!f||(o.symbol+' '+o.object+' '+o.group).toLowerCase().includes(f))).sort((a,b)=>b.size-a.size).slice(0,300);
 document.getElementById('t').innerHTML='<table><tr><th>Bytes</th><th>Section</th><th>Symbol</th><th>Object</th><th>Subsystem</th></tr>'+rows.map(o=>`<tr><td class=n>${{o.size.toLocaleString()}}</td><td>${{esc(o.section)}}</td><td><code>${{esc(o.symbol)}}</code></td><td>${{esc(o.object)}}</td><td>${{esc(o.group)}}</td></tr>`).join('')+'</table>';}}
document.getElementById('f').oninput=draw;document.getElementById('r').onchange=draw;draw();
</script></body></html>"""


def main(argv=None):
	ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
	ap.add_argument("--build", required=True, help="build directory with the .elf, .map and .bin")
	ap.add_argument("--output", required=True)
	ap.add_argument("--label")
	ap.add_argument("--stack-report", help="saved output of make stack-check")
	ap.add_argument("--meta", help="JSON file with the build's identity (commit, flags, command)")
	ap.add_argument("--tools", help="toolchain prefix, e.g. /opt/csky-elf/bin/csky-elf-")
	ap.add_argument("--quiet", action="store_true")
	a = ap.parse_args(argv)
	meta = json.load(open(a.meta)) if a.meta else None
	res = analyze(a.build, a.label, a.stack_report, meta, a.tools)
	write_outputs(res, a.output)
	if not a.quiet:
		s = res["summary"]
		print(f"{res['label']}: FLASH {s['flash_used']:,} / {s['flash_length']:,} ({s['flash_percent']} %), "
		      f"RAM {s['ram_used']:,} / {s['ram_length']:,} ({s['ram_percent']} %), "
		      f"accounting {'OK' if res['accounting_ok'] else 'DISCREPANCIES'}")
		for d in res["discrepancies"]:
			print("  discrepancy:", d)
	return 0 if res["accounting_ok"] else 1


if __name__ == "__main__":
	sys.exit(main())
