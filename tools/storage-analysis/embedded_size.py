#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 18A: standalone embedded feasibility of the m17s storage library (BUILD, not linked into firmware).

Cross-compiles research/storage/lib with the project's C-SKY toolchain and RadioFoundry's DM-32UV flags
(platform/hrc7000/platform.mk: -mcpu=ck803s -mlittle-endian -mno-high-registers -msoft-float; Makefile: -Os,
-ffunction-sections -fdata-sections -fno-common), then reports per object: text, read-only data, initialised data,
bss; the RAM size of the store's state for several sector counts; the worst stack depth of each public entry point
from GCC's call-graph output (-fcallgraph-info=su), with the callbacks the library calls through pointers resolved
by name; and the linked size of a small program that uses the API (with --gc-sections), against the same program
without it.

    python3 tools/storage-analysis/embedded_size.py --toolchain firmware/_work/toolchain/opt/csky-elf/bin \
        --out research/storage/results/embedded_size.json

Nothing is flashed. The library is never linked into a firmware image.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LIB = os.path.join(ROOT, "research", "storage", "lib")
CPU = ["-mcpu=ck803s", "-mlittle-endian", "-mno-high-registers", "-msoft-float"]
COMMON = CPU + ["-Os", "-std=gnu11", "-ffunction-sections", "-fdata-sections", "-fno-common", "-Wall", "-Wextra",
                "-DM17S_NO_CHECK"]

PROBE = r"""
#include "m17s.h"
#include "m17s_model.h"
char probe_m17s_t[sizeof(m17s_t)];
char probe_m17m_t[sizeof(m17m_t)];
char probe_m17m_msg_t[sizeof(m17m_msg_t)];
char probe_m17s_sec_t[sizeof(m17s_sec_t)];
"""

APP = r"""
#include <string.h>
#include "m17s.h"
#include "m17s_model.h"
static unsigned char flash[8 * 4096] __attribute__((used));
static int rd(void *c, uint32_t o, void *b, uint32_t n) { (void)c; memcpy(b, flash + o, n); return 0; }
static int pr(void *c, uint32_t o, const void *b, uint32_t n)
{ (void)c; for (uint32_t i = 0; i < n; i++) flash[o + i] &= ((const unsigned char *)b)[i]; return 0; }
static int er(void *c, uint32_t s) { (void)c; memset(flash + s * 4096u, 0xFF, 4096); return 0; }
static const m17s_dev_t dev = { 0, 4096, 8, 4, 256, rd, pr, er };
static unsigned char work[1024] __attribute__((aligned(4), used));
static m17s_t st __attribute__((used));
static m17m_t mdl __attribute__((used));
volatile int sink;
int main(void)
{
#ifdef USE_STORE
    m17s_cfg_t cfg = { 0 };
    cfg.work = work; cfg.work_size = sizeof(work);
    sink = m17s_mount(&st, &dev, &cfg);
    sink += m17m_open(&mdl, &st);
    m17m_msg_t m; memset(&m, 0, sizeof(m));
    sink += m17m_msg_add(&mdl, &m);
    sink += m17m_msg_get(&mdl, 1, &m);
    sink += m17m_msg_set_state(&mdl, 1, 2);
    sink += m17m_msg_del(&mdl, 1);
    uint32_t ids[8]; sink += m17m_msg_list(&mdl, 0, ids, 8);
    sink += m17m_set_u8(&mdl, 1, 1, 1);
    sink += m17m_get_u8(&mdl, 1, 1, 0);
    sink += m17m_quick_put(&mdl, 1, "x");
    sink += m17m_loc_consent(&mdl, 0);
    uint32_t v; sink += m17m_voice_begin(&mdl, &v);
#else
    sink = flash[sink & 7] + work[sink & 7] + (int)sizeof(dev) + (int)sizeof(st) * 0 + (int)sizeof(mdl) * 0;
#endif
    for (;;) { sink++; }
}
void _start(void) { main(); }
"""


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError("%s\n%s" % (" ".join(cmd), r.stderr))
    return r.stdout


def sections(tc, obj):
    out = run([os.path.join(tc, "csky-elf-size"), "-A", obj])
    s = {"text": 0, "rodata": 0, "data": 0, "bss": 0}
    for line in out.splitlines():
        p = line.split()
        if len(p) < 2 or not p[1].isdigit():
            continue
        name, size = p[0], int(p[1])
        for k in ("text", "rodata", "data", "bss"):
            if name == "." + k or name.startswith("." + k + "."):
                s[k] += size
    return s


def parse_ci(path):
    nodes, edges = {}, {}
    for line in open(path, encoding="utf-8"):
        m = re.match(r'node: \{ title: "([^"]+)" label: "([^"\\]+)(?:\\n[^"]*\\n(\d+) bytes)?', line)
        if m:
            name = m.group(1).split(":")[-1]
            nodes[name] = int(m.group(3)) if m.group(3) else 0
            continue
        m = re.match(r'edge: \{ sourcename: "([^"]+)" targetname: "([^"]+)"', line)
        if m:
            a, b = m.group(1).split(":")[-1], m.group(2).split(":")[-1]
            edges.setdefault(a, []).append(b)
    return nodes, edges


# Which callback a pointer call reaches depends on who passed it: the walker's caller (or the caller of walk_all),
# and, for the store's iterator, the model function that called m17s_iter (m17s.c, m17s_model.c)
WALK_CB = {"find": ["find_fn"], "find_older": ["older_fn"], "m17s_iter": ["iter_fn"], "gc_one": ["gc_copy"],
           "m17s_mount": ["mount_fn"], "dedupe": ["dd_fn"], "drop_orphans": ["meta_fn", "orphan_fn"],
           "m17s_check": ["chk_fn"]}
ITER_CB = {"max_id": ["max_cb"], "m17m_msg_add": ["oldest_cb"], "m17m_msg_list": ["list_cb"],
           "m17m_msg_count": ["count_cb"], "m17m_loc_count": ["count_cb"], "m17m_msg_migrate_all": ["mig_cb"],
           "alias_lookup": ["alias_cb"], "m17m_loc_consent": ["loc_cb"], "m17m_loc_add": ["loc_cb"],
           "m17m_held_count": ["held_dlv_cb", "held_msg_cb", "held_drop_cb"]}


def resolve_indirect(fn, path):
    if fn == "walk":
        for caller in reversed(path):
            if caller in WALK_CB:
                return WALK_CB[caller]
            if caller != "walk_all":
                break
        return []
    if fn == "iter_fn":
        for caller in reversed(path):
            if caller in ITER_CB:
                return ITER_CB[caller]
        return []
    return []   # the flash driver (rd, pr, erase): its stack is counted separately


def worst(fn, nodes, edges, resolve, path=()):
    """Deepest stack below fn. A function may appear twice on a path (walk -> callback -> find -> walk); deeper
    repetition is cut, and reported."""
    if path.count(fn) >= 2:
        return 0, [fn + " (cycle cut)"]
    best, bestp = 0, []
    for callee in edges.get(fn, []):
        targets = resolve_indirect(fn, path) if callee == "__indirect_call" else [callee]
        for t in targets:
            if t not in nodes:
                continue
            d, p = worst(t, nodes, edges, resolve, path + (fn,))
            if d > best:
                best, bestp = d, p
    return nodes.get(fn, 0) + best, [fn] + bestp


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--toolchain", required=True, help="directory holding csky-elf-gcc")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "research", "storage", "results", "embedded_size.json"), help="JSON output")
    a = ap.parse_args()
    tc = os.path.abspath(a.toolchain)
    gcc = os.path.join(tc, "csky-elf-gcc")
    ver = run([gcc, "--version"]).splitlines()[0]
    res = {"schema": "m17s-embedded/1", "label": "BUILD (object level, standalone; not linked into firmware)",
           "compiler": ver, "flags": " ".join(COMMON), "objects": {}, "state_bytes": {}, "stack": {}}
    with tempfile.TemporaryDirectory() as td:
        for ns in (32, 64, 128):
            for f in ("m17s", "m17s_model"):
                o = os.path.join(td, "%s_%d.o" % (f, ns))
                run([gcc] + COMMON + ["-DM17S_MAX_SECTORS=%d" % ns, "-I", LIB, "-fcallgraph-info=su", "-c",
                                      os.path.join(LIB, f + ".c"), "-o", o], cwd=td)
                if ns == 64:
                    res["objects"][f] = sections(tc, o)
            pf = os.path.join(td, "probe.c")
            open(pf, "w").write(PROBE)
            po = os.path.join(td, "probe_%d.o" % ns)
            run([gcc] + COMMON + ["-DM17S_MAX_SECTORS=%d" % ns, "-I", LIB, "-c", pf, "-o", po])
            sizes = {}
            for line in run([os.path.join(tc, "csky-elf-nm"), "-S", po]).splitlines():
                p = line.split()
                if len(p) == 4 and p[3].startswith("probe_"):
                    sizes[p[3][6:]] = int(p[1], 16)
            res["state_bytes"]["max_sectors_%d" % ns] = sizes
        # stack, from the 64-sector build
        nodes, edges = {}, {}
        for f in ("m17s", "m17s_model"):
            ci = os.path.join(td, "%s_64.ci" % f)
            n, e = parse_ci(ci)
            nodes.update(n)
            for k, v in e.items():
                edges.setdefault(k, []).extend(v)
        resolve = None
        # device callbacks (rd, pr, erase_sec) are the driver's: counted separately
        for entry in ("m17s_mount", "m17s_put", "m17s_get", "m17s_del", "m17s_iter", "m17s_blob_append",
                      "m17s_blob_commit", "m17s_blob_read", "m17s_gc_step", "m17s_format", "m17m_open",
                      "m17m_msg_add", "m17m_msg_get", "m17m_msg_list", "m17m_msg_set_flags", "m17m_set_put",
                      "m17m_loc_consent", "m17m_msg_migrate_all", "m17m_alias_put", "m17m_held_count"):
            if entry in nodes:
                d, p = worst(entry, nodes, edges, resolve)
                res["stack"][entry] = {"bytes": d, "path": p}
        res["stack_note"] = ("worst path from -fcallgraph-info=su (static frames, -Os); a callback called through a "
                             "pointer is resolved from the caller that passed it (WALK_CB, ITER_CB in this script); "
                             "the flash driver's own stack (read/prog/erase through m17s_dev_t) comes on top")
        # linked delta
        try:
            src = os.path.join(td, "app.c")
            open(src, "w").write(APP)
            libs = [os.path.join(LIB, "m17s.c"), os.path.join(LIB, "m17s_model.c")]
            linked = {}
            for tag, extra in (("without", []), ("with", ["-DUSE_STORE"])):
                out = os.path.join(td, "app_%s.elf" % tag)
                run([gcc] + COMMON + ["-DM17S_MAX_SECTORS=32", "-I", LIB, "-flto", "-nostartfiles",
                                      "-Wl,--gc-sections", "-Wl,-e,_start"] + extra + [src] + libs +
                    ["-o", out, "-lc"])
                linked[tag] = sections(tc, out)
            res["linked_app"] = {
                "label": "BUILD (a small program, -flto --gc-sections, newlib memcpy/memset)",
                "uses": "mount, open, message add/get/state/delete/list, one setting, a quick reply, location "
                        "consent, voice begin; 8-sector device, 1 KB work buffer",
                "without_store": linked["without"], "with_store": linked["with"],
                "delta": {k: linked["with"][k] - linked["without"][k] for k in linked["with"]},
            }
        except RuntimeError as e:
            res["linked_app"] = {"error": str(e)[:400]}
    o = res["objects"]
    print("compiler:", ver)
    for f, s in o.items():
        print("%-12s text %6d  rodata %5d  data %4d  bss %4d" % (f, s["text"], s["rodata"], s["data"], s["bss"]))
    for k, v in res["state_bytes"].items():
        print("%-18s %s" % (k, v))
    for k, v in res["stack"].items():
        print("stack %-22s %5d B  %s" % (k, v["bytes"], " > ".join(v["path"][:8])))
    if "delta" in res.get("linked_app", {}):
        print("linked delta:", res["linked_app"]["delta"])
    else:
        print("linked app:", res.get("linked_app"))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
