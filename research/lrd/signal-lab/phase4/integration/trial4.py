# SPDX-License-Identifier: MIT
"""BUILD evidence against one exact firmware revision. Nothing is flashed, nothing outside the given work folder and phase4/results is written.

  M17LINK_FP31=<clean checkout of candidate 4> M17LINK_FW_WORK=<its build folder, all four profiles built> trial4.py <step>

  check      the checkout is the pinned revision and clean; the images built from it are the published ones                           -> candidate.json
  disabled   the research overlay is applied to the prepared tree and left switched off; the candidate's own script builds all four profiles again  -> disabled.json
  receive    the overlay switched on in m17link-dedicated: receive only, with and without the rest during HD DATA and the timing             -> receive.json
  remove     takes the overlay out of the tree again and proves that the tree is what it was
Phase 3's whole trial (receiver, sender, transaction) runs with phase3/integration/trial.py, unchanged: ../run.sh trial3"""
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
P3 = HERE.parents[1] / "phase3"
RES = HERE.parent / "results"
sys.path.insert(0, str(P3 / "native"))
PIN = "83e6afc93886c21ca086c97ae0d1b973089e3027"                                        # FP3.1 candidate 4
PUBLISHED = {                                                                           # docs/fp31/CANDIDATE_4_READINESS.md at 215a42b4; m17link-hd-ref is not published there
    "m17link-dedicated": "210b4403eeaf18e6514046808ddf3e8acd092a4f3704e7c7093a8c6adfc9e0fe",
    "m17link-fp3-full": "612b76f27b3d307e0c0e3950698e150b2ce665079c62b28f4b1eacdfa7ce11cf",
    "m17link-engineering": "94be9319e5532a4fb8fbaf59fac1957b36eb023aeea3e217d8b1ac54268041b2",
    "m17link-hd-ref": None}
SHARED = ("lrd_rx.c", "lrd_code.c", "lrd_msg.c", "lrd_link.c", "lrd50.h", "lrd_tables.h", "lrd_text_tables.h")          # phase 3's files as they are
OWN = ("lrd_port.c", "lrd_port.h", "lrd_run.c", "lrd_view.c")
PATCH = HERE / "lrd-receive-only.patch"
ON = {"receive": [], "receive, rests during HD DATA": ["REST"], "receive, with timing": ["TIMES"], "receive, rests, with timing": ["REST", "TIMES"]}
AIR = ("lrd_tx_open", "lrd_tx_tone", "lrd_svc_tx", "lrd_svc_send", "lrd_seal", "lrd_text_put", "lrd_listen", "lrd_wait", "lrd_link_send", "lrd_link_burst_over")   # what only a sender needs
FP31 = Path(os.environ.get("M17LINK_FP31", "."))
WORK = Path(os.environ.get("M17LINK_FW_WORK", "."))
TREE = WORK / "pr"
CROSS = f"{WORK}/toolchain/opt/csky-elf/bin/csky-elf-"


def sh(*a, **k):
    return subprocess.run(a, capture_output=True, text=True, check=True, **k).stdout


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def config_h():
    """The macros of phase 3's k9-tight-static, as a header"""
    import build as B
    B.tables()
    d = [x[2:].split("=", 1) for x in B.defs("k9-tight", 1)] + [["LRD_TURN", f"{B.par([(0, 0)]).turn}u"]]
    return "// SPDX-License-Identifier: MIT\n// written by trial4.py: the receiver k9-tight of phase 3 (native/build.py)\n" + "".join(f"#define {k} {v}\n" for k, v in d)


def files():
    return {f"core/lrd/{n}": (P3 / "native" / n).read_bytes() for n in SHARED} | {f"core/lrd/{n}": (HERE / n).read_bytes() for n in OWN} | {"core/lrd/lrd_config.h": config_h().encode()}


def tree_state():
    """Every source file of the prepared tree -> hash; build folders and git's own left out"""
    h = hashlib.sha256()
    for p in sorted(TREE.rglob("*")):
        r = p.relative_to(TREE)
        if p.is_file() and r.parts[0] not in ("build", ".git") and "__pycache__" not in r.parts and "out" not in r.parts:
            h.update(f"{r}\0{sha(p)}\n".encode())
    return h.hexdigest()


def apply():
    if (TREE / "core/lrd").exists():
        remove()
    before = tree_state()
    subprocess.run(["patch", "-p1", "--no-backup-if-mismatch", "-i", str(PATCH)], cwd=TREE, check=True, stdout=subprocess.DEVNULL)
    for n, b in files().items():
        (TREE / n).parent.mkdir(exist_ok=True)
        (TREE / n).write_bytes(b)
    (WORK / "before-lrd.txt").write_text(before)


def remove():
    subprocess.run(["patch", "-R", "-p1", "--no-backup-if-mismatch", "-i", str(PATCH)], cwd=TREE, check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree(TREE / "core/lrd")
    assert tree_state() == (WORK / "before-lrd.txt").read_text(), "the tree is not what it was"
    print("the overlay is out; the tree is what it was")


def image(p):
    d = TREE / "build" / f"m17link-{p}"                                               # the script puts "m17link-" before the profile's own name
    e = next(d.glob("*.elf"))
    return dict(sha256=sha(d / "rfoundry_dm32.bin"), elf=str(e))


def sizes(log):
    return {m[1].lower(): int(m[2]) for m in re.finditer(r"^\s+(FLASH|RAM):\s+(\d+) B", log, re.M)}


def check():
    assert sh("git", "rev-parse", "HEAD", cwd=FP31).strip() == PIN and not sh("git", "status", "--porcelain", cwd=FP31).strip(), "not the pinned, clean checkout"
    rows = []
    for p, want in PUBLISHED.items():
        log, i = (TREE / "build" / f"m17link-{p}.log").read_text(), image(p)
        rows.append(dict(profile=p, **sizes(log), sha256=i["sha256"], published=want, equal=None if want is None else want == i["sha256"]))
        print(rows[-1])
    assert all(r["equal"] is not False for r in rows)
    (RES / "candidate.json").write_text(json.dumps(dict(label="BUILD", revision=PIN, commit_time=int(sh("git", "log", "-1", "--format=%ct", cwd=FP31)), upstream=(FP31 / "firmware/upstream.lock").read_text().strip().split("\n"),
                                                        compiler=sh(CROSS + "gcc", "--version").split("\n")[0], profiles=rows), indent=1) + "\n")


def patched_checkout(to):
    """A copy of the candidate's checkout with the overlay's changes to files the project owns (firmware/rf_tree): the build script copies those over the tree
    before every build, so a change made only in the tree would silently be gone and "switched off" would prove nothing for it"""
    shutil.copytree(FP31, to, ignore=shutil.ignore_patterns(".git", "_work"))
    parts, own = re.split(r"(?m)^(?=diff |--- a/)", PATCH.read_text()), []
    for x in parts:
        m = re.search(r"^\+\+\+ b/(\S+)", x, re.M)
        if m and (to / "firmware/rf_tree" / m[1]).exists():
            own.append(m[1])
            subprocess.run(["patch", "-p1", "--no-backup-if-mismatch"], cwd=to / "firmware/rf_tree", input=x, text=True, check=True, stdout=subprocess.DEVNULL)
    return own


def disabled():
    old = {r["profile"]: r["sha256"] for r in json.loads((RES / "candidate.json").read_text())["profiles"]}
    apply()
    want, copy, rows = tree_state(), WORK / "checkout-with-overlay", []
    shutil.rmtree(copy, ignore_errors=True)
    own = patched_checkout(copy)
    stamp = sh("git", "log", "-1", "--format=%ct", cwd=FP31).strip()                    # the copy has no history: the same commit time, given by hand
    for p in PUBLISHED:
        shutil.rmtree(TREE / "build" / f"m17link-{p}")                                  # nothing left over: every object is made again from the patched tree
        t0 = time.time()
        r = subprocess.run(["firmware/scripts/build_profiles.sh", p], cwd=copy, env={**os.environ, "M17LINK_FW_WORK": str(WORK), "M17LINK_FW_TREE": str(TREE), "M17LINK_FW_TIME": stamp}, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
        assert tree_state() == want, "the build script undid a part of the overlay: this image proves nothing"
        rows.append(dict(profile=p, before=old[p], with_overlay_off=image(p)["sha256"], equal=old[p] == image(p)["sha256"], seconds=round(time.time() - t0)))
        print(rows[-1], flush=True)
    (RES / "disabled.json").write_text(json.dumps(dict(label="BUILD", revision=PIN, patch_sha256=sha(PATCH), overlay_present_after_every_build=True, changed_in_rf_tree=own, files={n: hashlib.sha256(b).hexdigest() for n, b in files().items()}, profiles=rows), indent=1) + "\n")
    shutil.rmtree(copy)
    assert all(r["equal"] for r in rows)


def receive():
    apply()
    line = re.search(r"^=== m17link-dedicated: make (.+)$", (WORK / "dedicated.log").read_text(), re.M)[1].split()
    rows = []
    for name, more in {"none": None, **ON}.items():
        d = "lrd-" + re.sub(r"\W+", "-", name)
        cmd = ["make", "-j4", *line, f"BUILD=build/{d}", f"CROSS={CROSS}", *([] if more is None else ["CONFIG_M17LINK_LRD_RX=y", *(f"CONFIG_M17LINK_LRD_{x}=y" for x in more)])]
        r = subprocess.run(cmd, cwd=TREE, capture_output=True, text=True)
        (WORK / f"{d}.log").write_text(" ".join(cmd) + "\n" + r.stdout + r.stderr)
        assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
        elf = next((TREE / "build" / d).glob("*.elf"))
        k = subprocess.run([*cmd, "stack-check"], cwd=TREE, capture_output=True, text=True)
        free = {m[1]: int(m[2]) for m in re.finditer(r"^\s+(\S+)\s+(?:ok|FAIL\w*|over\w*)\s+stack\s+\d+\s+deepest\s+\d+\s+free\s+(-?\d+)", k.stdout, re.M)}
        nm = [x.split() for x in sh(CROSS + "nm", "-S", str(elf)).split("\n")]
        sym = {p[3]: (int(p[0], 16), int(p[1], 16), p[2]) for p in nm if len(p) == 4}
        ours = {n: v for n, v in sym.items() if re.search(r"^lrd|^TEXT_|LNI0|^SIN$|EXPN|BRANCH|^PAR$", n.split(".")[0])}
        warn = [x for x in r.stderr.split("\n") if "warning" in x and "core/lrd" in x]
        rows.append(dict(variant=name, **sizes(r.stdout), sha256=sha(TREE / "build" / d / "rfoundry_dm32.bin"), stack_check="every task fits" in k.stdout, free=free, warnings=warn, sender_symbols=[a for a in AIR if any(n.split(".")[0] == a for n in sym)],
                         symbols={n: v[1] for n, v in sorted(ours.items())}))
        ram = [(n, a, z) for n, (a, z, t) in sym.items() if t in "bBdD" and z > 3000 and 0 < z < 3700 and more is not None]
        rows[-1]["receiver_memory"] = [dict(symbol=n, address=hex(a), bytes=z, aligned_to=a & -a) for n, a, z in ram]
        print(name, sizes(r.stdout), rows[-1]["stack_check"], {t: free.get(t) for t in ("dmr", "radio", "ui", "host")}, rows[-1]["sender_symbols"], rows[-1]["receiver_memory"], warn, flush=True)
    (RES / "receive.json").write_text(json.dumps(dict(label="BUILD", revision=PIN, profile="m17link-dedicated", builds=rows), indent=1) + "\n")


if __name__ == "__main__":
    dict(check=check, disabled=disabled, receive=receive, remove=remove, apply=apply)[sys.argv[1]]()
