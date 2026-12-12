#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Phase 5A research: worst-case static stack depth of codec entry points in a linked CK803S ELF.
# Frames come from each function's prologue in the disassembly (push list + "subi r14" / "subu r14, rX"), so
# library code (soft-float, libm) is included; where GCC's -fstack-usage (.su) gives a larger static figure for a
# compiled function, that figure is used. Calls are direct bsr/jbsr/jsri edges; an indirect call ("jsr rX") is
# reported, and resolved only through the --indirect map. This is a static estimate, not a measurement: the
# DM32 audio task stack must still be checked on the radio (high-water mark).
import argparse, collections, glob, os, re, subprocess, sys

def regcount(lst):
    n = 0
    for part in lst.split(","):
        part = part.strip()
        m = re.match(r"r(\d+)-r(\d+)$", part)
        n += (int(m.group(2)) - int(m.group(1)) + 1) if m else (1 if re.match(r"r\d+$", part) else 0)
    return n

def parse_elf(objdump, elf):
    out = subprocess.run([objdump, "-d", "--no-show-raw-insn", elf], capture_output=True, text=True, check=True).stdout
    frame, calls, indirect = {}, collections.defaultdict(set), collections.defaultdict(int)
    cur, consts, in_prologue = None, {}, 0
    for ln in out.splitlines():
        m = re.match(r"^[0-9a-f]+ <([^>]+)>:", ln)
        if m:
            cur = m.group(1); frame[cur] = 0; consts = {}; in_prologue = 12; continue
        if cur is None: continue
        m = re.match(r"^\s*[0-9a-f]+:\s+(\S+)\s+(.*)$", ln)
        if not m: continue
        op, args = m.group(1), m.group(2)
        if in_prologue > 0:
            in_prologue -= 1
            if op == "push": frame[cur] += 4 * regcount(args.split("//")[0])
            elif op in ("subi", "subi.16", "subi.32") and args.replace(" ", "").startswith("r14,r14,"):
                frame[cur] += int(args.split(",")[2].split("//")[0].strip(), 0)
            elif op in ("subi", "subi.16") and re.match(r"r14,\s*\d+", args):
                frame[cur] += int(args.split(",")[1].strip(), 0)
            elif op == "lrw" or op == "movi" or op == "movih":
                r = re.match(r"(r\d+),\s*(0x[0-9a-f]+|\d+)", args)
                if r: consts[r.group(1)] = int(r.group(2), 0) << (16 if op == "movih" else 0)
            elif op == "subu" and args.replace(" ", "").startswith("r14,r14,"):
                frame[cur] += consts.get(args.replace(" ", "").split(",")[2], 0)
        t = re.search(r"<([^>+]+)>", args)
        if op in ("bsr", "jbsr", "jsri", "bsr.32", "bsr.16") and t:
            calls[cur].add(t.group(1))
        elif op in ("jbr", "br", "br.32") and t and t.group(1) != cur and "+" not in args.split("<")[1]:
            calls[cur].add(t.group(1))          # tail call
        elif op == "jsr":
            indirect[cur] += 1
    return frame, calls, indirect

def parse_su(dirs):
    su = {}
    for d in dirs:
        for f in glob.glob(os.path.join(d, "*.su")):
            for ln in open(f):
                p = ln.rstrip("\n").split("\t")
                if len(p) >= 3:
                    fn = p[0].rsplit(":", 1)[-1]
                    su[fn] = max(su.get(fn, 0), int(p[1]))
                    if p[2] != "static": su[fn + "@kind"] = p[2]
    return su

def deepest(fn, frame, calls, memo, stack, unresolved):
    if fn in memo: return memo[fn]
    if fn in stack: return (0, [fn + " (recursion)"])
    stack.add(fn)
    best = (0, [])
    for c in sorted(calls.get(fn, ())):
        if c not in frame: unresolved.add(c); continue
        d = deepest(c, frame, calls, memo, stack, unresolved)
        if d[0] > best[0]: best = d
    stack.discard(fn)
    memo[fn] = (frame.get(fn, 0) + best[0], [fn] + best[1])
    return memo[fn]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--objdump", required=True)
    ap.add_argument("--indirect", action="append", default=[], help="caller=callee1,callee2")
    ap.add_argument("elf")
    ap.add_argument("roots", nargs="+")
    a = ap.parse_args()
    frame, calls, indirect = parse_elf(a.objdump, a.elf)
    su = parse_su([os.path.dirname(a.elf)])
    for fn in list(frame):
        if su.get(fn, 0) > frame[fn]: frame[fn] = su[fn]
    for spec in a.indirect:
        caller, callees = spec.split("=")
        calls[caller].update(callees.split(","))
    for r in a.roots:
        if r not in frame:
            print(f"{r}: not in image"); continue
        memo, unresolved = {}, set()
        depth, path = deepest(r, frame, calls, memo, set(), unresolved)
        reach = set(); todo = [r]
        while todo:
            f = todo.pop()
            if f in reach: continue
            reach.add(f); todo += [c for c in calls.get(f, ()) if c in frame]
        ind = sorted(f for f in reach if indirect.get(f))
        dyn = sorted(f for f in reach if su.get(f + "@kind", "static") != "static")
        print(f"{r}: {depth} B  via " + " > ".join(f"{p}({frame.get(p,0)})" for p in path))
        if ind: print(f"   indirect calls not followed in: {', '.join(ind)}")
        if dyn: print(f"   non-static frames (.su): {', '.join(dyn)}")
        if unresolved: print(f"   unresolved: {', '.join(sorted(unresolved))}")

if __name__ == "__main__":
    main()
