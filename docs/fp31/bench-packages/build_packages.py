# SPDX-License-Identifier: MIT
"""Builds the two bench packages. The same input gives the same bytes, on any system.

    build_packages.py --python ZIP --pyserial WHL --rf DIR --out DIR

--python    python.org's python-3.12.10-embed-amd64.zip      --pyserial  pyserial 3.5's wheel from PyPI
--rf        a RadioFoundry clone that has commit 56417e3e
Every input is compared with a pin. A firmware image or a dump is refused."""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
SOURCE = "83e6afc93886c21ca086c97ae0d1b973089e3027"
RF_COMMIT = "56417e3e"
WHEN = (2026, 12, 29, 0, 0, 0)
PINS = {
    "python": "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
    "pyserial": "c4451db6ba391ca6ca299fb3ec7bae67a5c55dde170964c7a14ceefec02f2cf0",
    "program/docs/fp31/bench-drafts/line_check.py": "5318795af5e8d79dddd5c8b9d0849524fef4234dfd881256f584410edfe3626d",
    "program/docs/fp31/bench-drafts/st02_read.py": "3c21f6b3f6ea837ab4e0c9037c823d5f30e6c05346e09dc4637becd4c79af306",
    "program/tools/fp3-kit/st02/st02.py": "fd7b9eda45c8b70eefb96148870d8f749e8e67341431c2aacdc86d07f20008aa",
    "program/RadioFoundry/tools/rfoundry_debug.py": "c2bab677cd07274370f7209a083f0123731b9f4fb9599ffe895e273c8a1913f0"}
NAMES = {"hwg2": "M17Link-FP31-HWG2-Cable-Check", "st02": "M17Link-FP31-ST02-Read"}
SAYS = {"hwg2": {"gate": "HW-G2, the cable's check, radio A only", "real_run": "opens the cable's port, sends no byte, holds TXD low once for 200 ms (a PTT press: only with TX inhibit and a dummy load)"},
        "st02": {"gate": "ST-02 by reading: idle, hd_selftest, soft_reset, radio A only", "real_run": "opens the cable's port, reads memory, restarts the radio once; writes no memory, flash or setting"}}
FIRMWARE_SIZES = {764152, 764240, 714160, 689124, 710828, 901120, 1 << 20, 16 << 20}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def pinned(name, data):
    if digest(data) != PINS[name]:
        sys.exit(f"{name} is not the pinned file: {digest(data)}")
    return data


def text(name, data):
    data = data.replace(b"\r\n", b"\n").removeprefix(b"\xef\xbb\xbf")
    if name.endswith((".bat", ".ps1")):
        data = data.replace(b"\n", b"\r\n")
    if name.endswith(".bat"):
        data.decode("ascii")
    return b"\xef\xbb\xbf" + data if name.endswith(".ps1") else data


def main():
    ap = argparse.ArgumentParser()
    for x in ("--python", "--pyserial", "--rf", "--out"):
        ap.add_argument(x, required=True, type=pathlib.Path)
    a = ap.parse_args()
    prep, drafts = HERE.parent / "windows-prep/package", HERE.parent / "bench-drafts"
    pinned("python", a.python.read_bytes()), pinned("pyserial", a.pyserial.read_bytes())
    common = {}
    with zipfile.ZipFile(a.python) as z:
        common |= {f"python/{n}": z.read(n) for n in z.namelist() if not n.endswith("/")}
    with zipfile.ZipFile(a.pyserial) as z:
        common |= {f"program/serial-library/{n}": z.read(n) for n in z.namelist() if n.startswith("serial/")}
    common |= {f"tools/{n}": text(n, (prep / "tools" / n).read_bytes()) for n in ("common.ps1", "check_package.ps1")}
    common["style.css"] = text("style.css", (prep / "guides/style.css").read_bytes())
    common["licenses/M17Link-LICENSE.txt"] = text("x", (REPO / "LICENSE").read_bytes())
    common["licenses/Python-LICENSE.txt"] = common["python/LICENSE.txt"]
    common["licenses/THIRD_PARTY.txt"] = text("x", (HERE / "THIRD_PARTY.txt").read_bytes())
    common["program/common.py"] = text("x", (HERE / "program/common.py").read_bytes())
    git = lambda p: subprocess.run(["git", "-C", str(a.rf), "show", f"{RF_COMMIT}:{p}"], capture_output=True, check=True).stdout
    own = {"hwg2": {"program/docs/fp31/bench-drafts/line_check.py": text("x", (drafts / "line_check.py").read_bytes()),
                    "program/hwg2.py": text("x", (HERE / "program/hwg2.py").read_bytes())},
           "st02": {"program/docs/fp31/bench-drafts/st02_read.py": text("x", (drafts / "st02_read.py").read_bytes()),
                    "program/tools/fp3-kit/st02/st02.py": text("x", (REPO / "tools/fp3-kit/st02/st02.py").read_bytes()),
                    "program/RadioFoundry/tools/rfoundry_debug.py": git("tools/rfoundry_debug.py"),
                    "licenses/RadioFoundry-LICENSE.txt": git("LICENSE"),
                    "program/st02run.py": text("x", (HERE / "program/st02run.py").read_bytes())}}
    a.out.mkdir(parents=True, exist_ok=True)
    for kind, name in NAMES.items():
        files = {**common, **own[kind]}
        for p in sorted((HERE / kind).rglob("*")):
            if p.is_file():
                files[p.relative_to(HERE / kind).as_posix()] = text(p.name, p.read_bytes())
        for n, b in files.items():
            if n in PINS:
                pinned(n, b)
            if len(b) in FIRMWARE_SIZES or n.lower().endswith((".bin", ".elf", ".hex", ".img", ".dfu")):
                sys.exit(f"looks like firmware or a dump, not packed: {n}")
        reviewed = {n: digest(b) for n, b in sorted(files.items()) if "bench-drafts/" in n or n.endswith(("/st02.py", "rfoundry_debug.py"))}
        manifest = {"schema": "m17link.fp31.bench-package", "version": 1, "candidate": 4, "source": SOURCE, **SAYS[kind],
                    "status": "NOT approved for use on any radio when it was built. Demonstration and preflight may be used",
                    "without_approval": "demonstration and preflight open no port and load no serial library",
                    "firmware_in_package": "none", "installs_firmware": False,
                    "reviewed_programs_unchanged": reviewed,
                    "python": {"from": "python.org, python-3.12.10-embed-amd64.zip", "sha256": PINS["python"]},
                    "pyserial": {"from": "PyPI, pyserial-3.5-py2.py3-none-any.whl", "sha256": PINS["pyserial"]},
                    "expected_program_in_the_radio": {"bytes": 764152, "sha256": "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be"},
                    "files": {n: {"bytes": len(b), "sha256": digest(b)} for n, b in sorted(files.items())}}
        files["MANIFEST.json"] = (json.dumps(manifest, indent=1, ensure_ascii=False) + "\n").encode()
        files["SHA256SUMS.txt"] = "".join(f"{digest(b)}  {n}\n" for n, b in sorted(files.items())).encode()
        out = a.out / f"{name}.zip"
        with zipfile.ZipFile(out, "w") as z:            # stored: the digest does not depend on the version of zlib
            for n, b in sorted(files.items()):
                i = zipfile.ZipInfo(f"{name}/{n}", WHEN)
                i.create_system, i.external_attr = 3, 0o644 << 16
                z.writestr(i, b)
        (a.out / f"{name}.zip.sha256").write_bytes(f"{digest(out.read_bytes())}  {out.name}\n".encode())
        print(f"{digest(out.read_bytes())}  {out.name}  {out.stat().st_size:,} bytes, {len(files)} files")


if __name__ == "__main__":
    main()
