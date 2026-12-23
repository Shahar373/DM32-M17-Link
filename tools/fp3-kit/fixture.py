# SPDX-License-Identifier: MIT
"""SYNTHETIC stand-in for the FP3 builds: random bytes with the words that the checks look for. It is not firmware and cannot start:
make_fp3_kit.py --fixture uses it, so that the tooling can be tried before the final firmware exists."""
import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SEED, SIZE = 3, 700_000


def source(t, profile, gen):
    """A throw-away commit on top of this repository's HEAD that gives the fixture's profile the stack floors of FP2.1. It is never
    pushed; its ID in the manifest exists nowhere else, as it should be for a build that never was."""
    src = os.path.join(t, "source")

    def git(*a, **env):
        subprocess.run(["git"] + list(a), check=True, capture_output=True, env=dict(os.environ, **env))
    git("clone", "-q", "--shared", "--no-checkout", str(ROOT), src)
    git("-C", src, "config", "core.autocrlf", "false")
    git("-C", src, "sparse-checkout", "set", "firmware", "tools/fwmatrix")
    git("-C", src, "checkout", "-q", "--detach", gen.git("rev-parse", "HEAD"))
    p = os.path.join(src, "firmware", "stack_floors.json")
    d = json.loads(gen.rd(p))
    d["floors"][profile] = d["floors"]["m17link-preview-rc2-fp21"]
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f)
    when = gen.git("log", "-1", "--format=%ct") + " +0000"
    git("-C", src, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qam", "FIXTURE: not firmware",
        GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    return src, d["floors"][profile]


def build(t, rel, gen, want):
    """the packer's arguments for a made-up pair of builds"""
    sys.path.insert(0, str(ROOT / "tests" / "preview"))
    import rc1_kit_fixtures as fx
    seed = SEED + (10 if want["can_transmit"] else 0)       # two kinds, two images
    src, floors = source(t, rel["profile"], gen)
    pin = next(x.split("=")[1].split()[0] for x in gen.rd(src, "firmware/upstream.lock").decode().splitlines() if x.startswith("RF_PR_SHA="))
    ident = f"{pin[:8]}-dirty  {gen.git('log', '-1', '--format=%ct', cwd=src)} fork Shahar373/DM32-M17-Link"
    for n, s, size in (("b1", seed, SIZE), ("b2", seed, SIZE), ("lean", SEED + 1, 180_000)):
        d = pathlib.Path(t) / n
        fx.build_dir(d, s, size, ident)
        if n == "lean":
            continue
        flags = {k: v for want, _ in rel["features"].values() for k, v in want.items()}
        (d / "flags").write_text((d / "flags").read_text(encoding="utf-8").strip() + f' -DM17LINK_PROFILE_NAME=\\"{rel["profile"]}\\" '
                                 + " ".join(f"-DCONFIG_{k}={v}" for k, v in flags.items()) + "\n", encoding="utf-8")
        m = d / "rfoundry_dm32.map"
        text = m.read_text(encoding="utf-8")
        if not want["can_transmit"]:        # the board's transmit entry as the locked image has it, and no guard for a menu that cannot send
            text = text.replace("0x29c build/synthetic/boards/dm32/radio_dm32.o", "0x4 build/synthetic/boards/dm32/radio_dm32.o").replace(" .text.m17link_tx_menu_hold\n", " .text.synthetic_0\n")
        m.write_text(text + "".join(f" .text.{s}\n                0x03014000       0x40 build/synthetic/x.o\n"
                                                             for _, syms in rel["features"].values() for s in syms), encoding="utf-8")
    stack, log = os.path.join(t, "stack.txt"), os.path.join(t, "build.log")
    with open(stack, "w", encoding="utf-8") as f:
        f.write("".join(f"  {k} ok   stack  9000  deepest  100  free  {v + 32}  (synthetic)\n" for k, v in floors.items()) + "stack check dm32: every task fits\n")
    with open(log, "w", encoding="utf-8") as f:
        f.write("             RAM:      170000 B     211456 B     80.4%\n")
    return ["--source", src, "--build1", os.path.join(t, "b1"), "--build2", os.path.join(t, "b2"), "--lean-dir", os.path.join(t, "lean"),
            "--stack1", stack, "--build-log", log, "--toolchain", "none: SYNTHETIC"]
