# SPDX-License-Identifier: MIT
"""Builds the storage-safety harnesses from the reviewed tree's own sources. The firmware's static data goes into sections of
its own (fwdata, fwbss), so that a simulated restart can give the firmware fresh RAM. HOST"""
import subprocess

DEFS = ["-DCONFIG_M17LINK_FP21=1", "-DCONFIG_M17LINK_RC23=1", "-DCONFIG_M17LINK_APPS=1", "-DCONFIG_M17LINK_POSREP=1",
        "-DCONFIG_M17LINK_MENU=1", "-DCONFIG_M17LINK=1"]
CORE = ["codeplug/codeplug", "codeplug/codeplug_kv", "codeplug/codeplug_tag", "codeplug/codeplug_records", "codeplug/zone_edit",
        "codeplug/zone_shift", "codeplug/zone_settle", "codeplug/m17link_chguard", "storage/storage", "settings/settings",
        "cps/cps_openfw", "m17link/m17link_prefs_kv"]
APPS = ["settings", "rcfg", "store", "msgr", "vd", "quick", "lt"]


def build(fw, src, out, extra=()):
    """fw: a RadioFoundry tree with the overlays applied; src: harness .c; out: a temporary directory"""
    flags = ["-std=gnu99", "-O1", "-w", "-fno-common", "-fsanitize=undefined", "-fno-sanitize-recover=undefined", *DEFS, *extra,
             f"-I{fw}/core", f"-I{fw}/hal", f"-I{fw}/drivers", f"-I{fw}/m17link_apps", f"-I{src.parent}"]
    objs = []
    for p in [fw / "core" / f"{c}.c" for c in CORE] + [fw / "m17link_apps" / f"m17l_{a}.c" for a in APPS]:
        o = out / (p.stem + ".o")
        subprocess.run(["gcc", *flags, "-c", str(p), "-o", str(o)], check=True)
        subprocess.run(["objcopy", "--set-section-flags", ".bss=contents,alloc,load,data", "--rename-section", ".bss=fwbss",
                        "--rename-section", ".data=fwdata", str(o)], check=True)
        objs.append(str(o))
    exe = out / src.stem
    subprocess.run(["gcc", *flags, "-o", str(exe), str(src), *objs], check=True)
    return exe


def build_fuzz(fw, src, out):
    """The application layer (m17link_apps) with the FP2.1 options, without the radio glue"""
    flags = ["-std=gnu99", "-O1", "-w", "-fsanitize=undefined", "-fno-sanitize-recover=undefined", *DEFS, "-DM17L_APPS_POSREP=1", "-DM17L_RC23=1",
             "-DM17L_D1=1", "-DM17L_DT1=1", "-DM17L_RC23_TX=1", "-DM17L_RC23_GWS1=1", "-DM17L_RC21=1", "-DM17L_RELIABLE=1",
             f"-I{fw}/m17link_apps", f"-I{fw}/core", f"-I{fw}/hal"]
    srcs = [str(p) for p in sorted((fw / "m17link_apps").glob("m17l_*.c")) if "glue" not in p.name and p.name != "m17l_rf_store.c"]
    exe = out / src.stem
    subprocess.run(["gcc", *flags, "-o", str(exe), str(src), *srcs, "-lm"], check=True)
    return exe
