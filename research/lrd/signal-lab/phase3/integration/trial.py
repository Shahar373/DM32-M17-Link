# SPDX-License-Identifier: MIT
"""BUILD TRIAL, nothing else: the LRD prototype compiled and linked into a throw-away COPY of the prepared firmware tree, to measure flash, RAM and stacks with the real
compiler, flags and link time optimisation. It writes no radio and changes nothing outside --out. The images it makes must not be flashed.

  M17LINK_FW_WORK=<work of firmware/scripts/build_profiles.sh m17link-dedicated, already built> python3 trial.py --log <its log> --out <empty folder> [--profile m17link-dedicated] [variant ...]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
P3 = HERE.parent
sys.path.insert(0, str(P3 / "native"))
VARIANTS = {                                                                            # name: (code variant, memory, more macros)
    "none": None,
    "k9-shared": ("k9", "shared", []), "k9-static": ("k9", "static", []),
    "k7-shared": ("k7", "shared", []), "k7-static": ("k7", "static", []),
    "k9-48-static": ("k9-48", "static", []), "k9-half-static": ("k9-half", "static", []),
    "k9-tight-static": ("k9-tight", "static", []),
    "k9-text2-shared": ("k9", "shared", ["order2"]), "k9-O2-shared": ("k9", "shared", ["O2"]),
    "k9-inlined-hook": ("k9", "shared", ["inline"])}                                    # what must not be done: the hook inside the caller's frame


def edit(path, pairs):
    s = path.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (path.name, a, s.count(a))
        s = s.replace(a, b)
    path.write_text(s)


def patch(tree):
    """The three places a real port would touch, too"""
    d = tree / "core" / "lrd"
    d.mkdir()
    for f in ("lrd_rx.c", "lrd_code.c", "lrd_msg.c", "lrd_link.c", "lrd50.h", "lrd_tables.h", "lrd_text_tables.h"):
        shutil.copy(P3 / "native" / f, d)
    for f in ("lrd_svc.c", "lrd_svc.h", "lrd_trial.c"):
        shutil.copy(HERE / f, d)
    edit(tree / "Makefile", [("CORE_DIRS += core/m17\n", "CORE_DIRS += core/m17\nifeq ($(CONFIG_M17LINK_LRD),y)\nCORE_DIRS += core/lrd\nendif\n"),
                             ("HOT_SRC := ", "HOT_SRC := $(LRD_HOT) ")])
    edit(tree / "config/features.mk", [("FEATURE_DEFS += $(if $(filter y,$(CONFIG_M17LINK_HD_DATA)),-DM17L_HD=1)", "FEATURE_DEFS += $(if $(filter y,$(CONFIG_M17LINK_HD_DATA)),-DM17L_HD=1)\nFEATURE_DEFS += $(if $(filter y,$(CONFIG_M17LINK_LRD)),-DCONFIG_M17LINK_LRD=1 $(LRD_DEFS))")])
    edit(tree / "m17link_apps/m17l_pool.h", [("M17L_POOL_HD_TEST = 3 }", "M17L_POOL_HD_TEST = 3, M17L_POOL_LRD = 4 }")])
    edit(tree / "drivers/modem/hrc7000/hrc7000_air.c", [
        ('#include "hrc7000_air.h"\n', '#include "hrc7000_air.h"\n#if CONFIG_M17LINK_LRD\n#include "../../../core/lrd/lrd_svc.h"\n#endif\n'),
        # a function of its own: the caller's frame, on top of which the modem's deepest calls stand, stays as it is
        ("static void rx_samples(hrc7000_air_t *a)\n", "#if CONFIG_M17LINK_LRD\n#ifndef LRD_HOOK\n#define LRD_HOOK __attribute__((noinline))\n#endif\nstatic LRD_HOOK void lrd_samples(hrc7000_air_t *a)\n{\n	const uint32_t t = a->tail;\n\n	lrd_svc_samples(&a->buf->ring[t % HRC7000_AIR_RING], HALF, a->gap_half[(t / HALF) % 2u], sample_time(a, t));\n}\n#endif\n\nstatic void rx_samples(hrc7000_air_t *a)\n"),
        ("		a->st.modem_us += now(a) - t0;\n", "#if CONFIG_M17LINK_LRD\n		lrd_samples(a);\n#endif\n		a->st.modem_us += now(a) - t0;\n"),
        ("		a->ev_tail = a->ev_head;\n	}\n	unlock(a);\n}\n\nvoid hrc7000_air_rx_restart", "		a->ev_tail = a->ev_head;\n#if CONFIG_M17LINK_LRD\n		lrd_svc_closed();\n#endif\n	}\n	unlock(a);\n}\n\nvoid hrc7000_air_rx_restart")])
    edit(tree / "core/radio/radio_m17.c", [("bool radio_m17_poll(radio_m17_view_t *v)\n{\n	radio_m17_view_t n;\n", "#if CONFIG_M17LINK_LRD\nvoid lrd_trial_poll(uint32_t now);\n#endif\nbool radio_m17_poll(radio_m17_view_t *v)\n{\n	radio_m17_view_t n;\n\n#if CONFIG_M17LINK_LRD\n	lrd_trial_poll(hal_millis());\n#endif\n")])


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--log", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--profile", default="m17link-dedicated")
    a.add_argument("variants", nargs="*")
    a = a.parse_args()
    import build as B
    work, out = Path(os.environ["M17LINK_FW_WORK"]).resolve(), Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cross = f"{work}/toolchain/opt/csky-elf/bin/csky-elf-"
    line = re.search(rf"^=== {a.profile}: make (.+)$", Path(a.log).read_text(), re.M)[1].split()
    B.tables()
    rows = []
    for v in a.variants or list(VARIANTS):
        t0, tree = time.time(), out / v
        if not tree.exists():
            shutil.copytree(work / "pr", tree, symlinks=True, ignore=shutil.ignore_patterns("build", ".git"))
            (tree / "build").mkdir()
            if VARIANTS[v]:
                patch(tree)
        q = VARIANTS[v]
        args = [f"BUILD=build/{v}", f"CROSS={cross}"]
        if q:
            d = B.defs(q[0], 2 if "order2" in q[2] else 1) + [f"-DLRD_TURN={B.par([(0, 0)]).turn}u"] + (["-DLRD_STATIC"] if q[1] == "static" else []) + (["-DLRD_HOOK="] if "inline" in q[2] else [])
            args += ["CONFIG_M17LINK_LRD=y", "LRD_DEFS=" + " ".join(f"'{x}'" for x in d)] + (["LRD_HOT=core/lrd/lrd_rx.c"] if "O2" in q[2] else [])
        # a copy is no checkout: the version text is given, the same for all
        cmd = ["make", "-j4", *line, *args]
        r = subprocess.run(cmd, cwd=tree, capture_output=True, text=True)
        (out / f"{v}.log").write_text(" ".join(cmd) + "\n" + r.stdout + r.stderr)
        if r.returncode:
            sys.exit(f"{v}: build failed, see {out / v}.log\n" + "\n".join((r.stdout + r.stderr).split("\n")[-25:]))
        elf = next((tree / f"build/{v}").glob("*.elf"))
        z = subprocess.run([cross + "size", "-A", str(elf)], capture_output=True, text=True).stdout
        use = {m[1]: int(m[2]) for m in re.finditer(r"^\s+(FLASH|RAM):\s+(\d+) B", r.stdout, re.M)}
        nm = subprocess.run([cross + "nm", "-S", str(elf)], capture_output=True, text=True).stdout
        k = subprocess.run([*cmd, "stack-check"], cwd=tree, capture_output=True, text=True)
        (out / f"{v}.stack.txt").write_text(k.stdout + k.stderr)
        free = {m[1]: int(m[2]) for m in re.finditer(r"^\s+(\S+)\s+(?:ok|FAIL\w*|over\w*)\s+stack\s+\d+\s+deepest\s+\d+\s+free\s+(-?\d+)", k.stdout, re.M)}
        rows.append(dict(variant=v, **use, stack_check="every task fits" in k.stdout, free=free, seconds=round(time.time() - t0), sections={m[1]: int(m[2]) for m in re.finditer(r"^(\.\S+)\s+(\d+)\s", z, re.M) if m[1][:6] != ".debug"},
                         symbols={p[3]: int(p[1], 16) for p in (x.split() for x in nm.split("\n")) if len(p) == 4 and re.search(r"lrd|TEXT_|LNI0|^SIN|EXPN|BRANCH", p[3])}))
        print(v, use, "stack ok" if rows[-1]["stack_check"] else "STACK FAILS", {t: free.get(t) for t in ("dmr", "radio", "ui", "host")}, flush=True)
    (out / "trial.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
