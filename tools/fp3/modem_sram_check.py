#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Who uses the buffers in the DM-32's modem SRAM? BUILD (static analysis of the linked image and its objects; nothing runs on a radio).

Four questions for every buffer that .modem_bss holds:
  place      inside the board's own part, clear of the codec's tables, the modem's PCM buffers and the crash log
  alignment  on a four byte border
  owner      which tasks reach a function that names it; an interrupt handler, the audio task or a modem task must not
  sharing    more than one task: listed, because then the code around it has to order them
What it cannot answer (HARDWARE REQUIRED): whether the modem or the codec writes into that part while it works, and how fast it is.

  python tools/fp3/modem_sram_check.py --tree firmware/_work/pr --build build/m17link-m17link-fp3-hd-lab --profile m17link-fp3-hd-lab [--json out.json]"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Calls the checker resolves by the name of a structure's field alone, which would take a forbidden task to a buffer. Read by hand:
AUX = "aux->power: the auxiliary speaker of the MD-380 family; no DM-32 board file gives one"
READ = {**{f"core/radio/spk_aux.c:{n}": AUX for n in (32, 62, 73, 79)},
        "platform/hrc7000/dmr_rfburst.c:216": "board->off: burst_off in boards/dm32/radio_dm32.c, which touches the RF chips only",
        **{f"platform/hrc7000/vocoder.c:{n}": "enc, dec: the stock AMBE codec's own code, at an address read from its slot (stack_check_edges.txt: file ... "
           "@hrc_codec). The checker follows integers of the same name into the menus" for n in (168, 192)}}
FORBIDDEN = {"audio", "dmr", "dmrrf"}                                     # the audio path and the two tasks that serve the modem


def run(*a, **k):
    return subprocess.run([str(x) for x in a], capture_output=True, text=True, check=True, **k).stdout


def reach(tree, build, profile, tc):
    """{"file.c:function": names of the tasks that reach it, "irq" for interrupt handlers}, from RadioFoundry's own stack checker."""
    src = (tree / "tools/stack_check.py").read_text()
    hook = "    label = args.label or"
    assert src.count(hook) == 1
    src = src.replace(hook, '''    import json as _j
    _o, _g = {}, {}
    for _t, _n, *_r in tasks:
        an.reachable(_t)
        _seen, _todo = {_t}, [_t]
        while _todo:
            _x = _todo.pop()
            for _d, _l in an.calls(_x):
                # Known type of the structure, and nothing of that type stores this function in the field: a guess by the field's name
                _k = an.model.call_site(_l)[0] if (_x, _l) in an.cache else []
                if str(_l).startswith('platform/hrc7000/vocoder.c:') or (_x, _l) in an.approx or (_k and all(_q[0] == "m" for _q in _k) and all(_d not in an.model.targets(_q) for _q in _k)):
                    _g.setdefault(_n, []).append([_l, sorted({str(graph.funcs[_f].file).split("/")[-1] + ":" + graph.funcs[_f].name for _f in an.reachable(_d) if _f in graph.funcs})])
                elif _d not in _seen:
                    _seen.add(_d)
                    _todo.append(_d)
        for _f in _seen:
            if _f in graph.funcs:
                _o.setdefault(str(graph.funcs[_f].file).split("/")[-1] + ":" + graph.funcs[_f].name, []).append(_n)
    print("REACH " + _j.dumps([_o, _g]))
''' + hook)
    v = run(ROOT / "firmware/scripts/build_profiles.sh", "--vars", profile).split()
    # The build's own time stamp, not HEAD's: with another one even a dry run of make removes the objects that carry it
    stamp = re.search(r"\b(1\d{9})\b", (tree / build / "version").read_text())[1]
    v = [f"RFOUNDRY_GIT_TIME={stamp}" if x.startswith("RFOUNDRY_GIT_TIME=") else x for x in v]
    cmd = run("make", "-n", "-C", tree, "--no-print-directory", "BOARD=dm32", f"BUILD={build}", f"CSKY_GCC_DIR={tc}/", *v, "stack-check")
    cmd = cmd[cmd.index("python3 tools/stack_check.py"):]
    tmp = tree / build / "reach_check.py"
    tmp.write_text(src)
    out = subprocess.run(["bash", "-c", cmd.replace("python3 tools/stack_check.py", f"python3 {tmp}", 1)], cwd=tree, capture_output=True, text=True)
    tmp.unlink()
    line = next((x for x in out.stdout.splitlines() if x.startswith("REACH ")), None)
    assert line, out.stdout[-2000:] + out.stderr[-2000:]
    return json.loads(line[6:])


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--tree", type=Path, default=ROOT / "firmware/_work/pr")
    a.add_argument("--build", required=True)
    a.add_argument("--profile", required=True)
    a.add_argument("--json")
    a = a.parse_args()
    tc = ROOT / "firmware/_work/toolchain/opt/csky-elf/bin"
    a.tree = a.tree.resolve()
    elf = a.tree / a.build / "rfoundry_dm32.elf"
    syms = [x.split() for x in run(tc / "csky-elf-nm", "-n", "-S", elf).splitlines()]
    at = {x[-1]: int(x[0], 16) for x in syms}
    lo, hi = at["__modem_bss_start"], at["__modem_bss_end"]
    ok = at["__modem_bss_lo"] <= lo and hi <= at["__modem_bss_hi"] and lo >= at["__codec_tab_hi"] and lo >= at["__modem_pcm_end"] and hi <= at["__modem_crash_lo"]
    bufs = [(x[3], int(x[0], 16), int(x[1], 16)) for x in syms if len(x) == 4 and lo <= int(x[0], 16) < hi]
    tasks, guessed = reach(a.tree, a.build, a.profile, tc)
    # Relocations against .modem_bss, section by section (one function each): the functions that name a buffer
    named = {}
    for line in open(elf.with_suffix(".map")):
        m = re.match(r"\s+\.modem_bss\s+0x(\w+)\s+0x(\w+)\s+(\S+\.o)$", line)
        if not m:
            continue
        base, obj = int(m[1], 16), a.tree / m[3]
        local = [(x.split()[-1], int(x.split()[0], 16), int(x.split()[1], 16)) for x in run(tc / "csky-elf-nm", "-S", obj).splitlines() if len(x.split()) == 4 and x.split()[2] in "bBdD"]
        inbss = {n for n, *_ in local if any(n == b[0] and base <= b[1] < base + int(m[2], 16) for b in bufs)}
        sec, src = None, Path(m[3]).stem + ".c:"
        for r in run(tc / "csky-elf-objdump", "-r", obj).splitlines():
            if r.startswith("RELOCATION RECORDS"):
                sec = r[r.index("[") + 1:-2]
            elif sec and sec.startswith((".text", ".ramfunc")) and (q := re.search(r"(\S+?)(?:\+0x(\w+))?$", r)):
                off = int(q[2] or "0", 16)
                hit = {q[1]} & inbss if q[1] != ".modem_bss" else {b[0] for b in bufs if b[1] <= base + off < b[1] + max(b[2], 1)}
                for h in hit:
                    named.setdefault(h, set()).add(src + sec.split(".")[2])
    rows, bad = [], 0 if ok else 1
    for n, addr, size in bufs:
        fn = sorted(named.get(n, ()))
        who = sorted({t for f in fn for t in tasks.get(f, ())})
        wrong = sorted(set(who) & (FORBIDDEN | {"irq"}))
        by_name = sorted({t + " at " + ":".join(loc.split(":")[:2]) for t in sorted(FORBIDDEN | {"irq"}) for loc, to in guessed.get(t, ()) if set(to) & set(fn)})
        unread = [x for x in by_name if x.split(" at ")[1] not in READ]
        bad += bool(wrong) + bool(unread) + addr % 4 + (not fn)
        rows.append({"buffer": n, "address": hex(addr), "bytes": size, "aligned": addr % 4 == 0, "functions": fn, "tasks": who, "forbidden": wrong, "by_field_name_only": by_name})
        print(f"{n:28} {size:5} B  {'aligned' if addr % 4 == 0 else 'NOT ALIGNED':8} {','.join(who) or 'no task':28} {'FORBIDDEN: ' + ','.join(wrong) if wrong else ''} {'' if fn else 'NOBODY NAMES IT'}{'by field name only: ' + '; '.join(by_name) if by_name else ''}{' NOT READ' if unread else ''}")
    used, part = hi - lo, at["__modem_bss_hi"] - at["__modem_bss_lo"]
    print(f"{len(bufs)} buffers, {used} of {part} B ({100 * used / part:.1f} %), place {'right' if ok else 'WRONG'}, {bad} problem(s)")
    if a.json:
        Path(a.json).write_text(json.dumps({"label": "BUILD", "profile": a.profile, "bytes": used, "of": part, "place_right": ok, "problems": bad, "read_by_hand": READ, "buffers": rows}, indent=1) + "\n")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
