# SPDX-License-Identifier: MIT
"""BUILD and SIMULATION, not a pytest: does the kit accept the real image of a commit, and does it take it through its simulated procedure?
The records are private copies in the output folder: state BUILT, so the kit is UNVERIFIED and can never say GO. The kit is private: delete it.

    python real_image.py KIT_TREE FW_TREE CAND_TREE CLEAN_BUILD_DIR RADIOFOUNDRY OUT_DIR
CLEAN_BUILD_DIR is what FW_TREE/tools/fp3/clean_build.sh made for m17link-fp3-full; CAND_TREE holds firmware and Gateway together."""
import hashlib
import json
import pathlib
import subprocess
import sys

kit, fw, cand, cb, rf, out = (pathlib.Path(x).resolve() for x in sys.argv[1:7])
out.mkdir()
T, K, P = kit / "tools/fp3-kit", "bidirectional", "m17link-fp3-full"
sys.path.insert(0, str(T))
import release_pins as pins  # noqa: E402


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, check=True).stdout.strip()


F, G, C = git(fw, "rev-parse", "HEAD"), git(cand, "rev-parse", "HEAD^2"), git(cand, "rev-parse", "HEAD")
b = [cb / str(n) / f"pr/build/m17link-{P}" for n in (1, 2)]
img = (b[0] / "rfoundry_dm32.bin").read_bytes()
c = json.loads((T / "candidate.json").read_text(encoding="utf-8"))
c[K].update(state="BUILT", source_branch=pins.BRANCH, source_commit=F, profile=P, image_sha256=hashlib.sha256(img).hexdigest(), image_bytes=len(img))
c[K]["must_contain"]["bidirectional"] = F
r = pins.load()
ver = pins.re.search(rb'^__version__ = "([^"]+)"', pins.git(kit, "show", f"{G}:{pins.GATEWAY}/m17link_vgw/__init__.py"), pins.re.M).group(1).decode()
r.update(state="PINNED", integration={"branch": pins.BRANCH, "commit": C}, gateway={"branch": "local merge", "commit": G, "version": ver}, kit={"content_sha256": pins.kit_revision()})
r["host_interface"].update(pins.interface(kit, F))
for f in r["findings"].values():
    f.update(closed_in=F if f["in"] == "firmware" else G, evidence="review")
print("interface:", pins.interface(kit, F), "\nbelong together:", pins.compatible(kit, F, G) or "yes")
(out / "candidate.json").write_text(json.dumps(c)), (out / "pins.json").write_text(json.dumps(r))
(out / "ram.txt").write_text([x for x in (cb / "build1.log").read_text(errors="replace").splitlines() if x.strip().startswith("RAM:")][-1] + "\n")
gcc = next(cb.glob("1/toolchain/opt/csky-elf/bin/csky-elf-gcc"), None) or next(pathlib.Path(fw).glob("firmware/_work/toolchain/opt/csky-elf/bin/csky-elf-gcc"))
z = out / "UNVERIFIED.zip"
p = subprocess.run([sys.executable, T / "make_fp3_kit.py", K, "--candidate", out / "candidate.json", "--pins", out / "pins.json", "--source", fw, "--build1", b[0], "--build2", b[1],
                    "--lean-dir", cb / "1/pr/build/m17link-m17link-lean", "--stack1", cb / "stack.txt", "--build-log", out / "ram.txt", "--rf-repo", rf,
                    "--toolchain", subprocess.run([gcc, "--version"], capture_output=True, text=True).stdout.splitlines()[0], "--out", z], capture_output=True, text=True)
print((p.stdout + p.stderr)[-3000:])
if p.returncode:
    sys.exit("PACK FAILED")
p = subprocess.run([sys.executable, T / "simulate.py", z, out / "world", "--rf-repo", rf], capture_output=True, text=True)
print(p.stdout[-6000:], p.stderr[-1500:])
print("images:", sorted(x.name for x in (out / "world").rglob("*MERGED*.bin")))
z.unlink()
sys.exit(p.returncode)
