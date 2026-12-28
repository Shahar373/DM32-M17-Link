# SPDX-License-Identifier: MIT
"""Phase 2's laboratory as one small ZIP that needs nothing else from this repository. The same sources give the same bytes.
make_package.py [--check]   -> LRD-LAB.zip here, and the unpacked folder in _work/LRD-LAB (--check: is the committed ZIP what the sources give?)"""
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]                                          # research/lrd/signal-lab
VERSION = "3.0"
LRD = ("__init__", "detect", "exchange", "fec", "linear", "modem", "radio", "units")   # what lrdlab imports; fec.c stays out: numpy does it


def files():
    f = {p.relative_to(HERE / "files").as_posix(): p.read_bytes() for p in sorted((HERE / "files").rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    p2 = LAB / "phase2"
    for p in sorted((p2 / "lrdlab").iterdir()):
        if p.is_file():
            f[f"app/lrdlab/{p.name}"] = p.read_bytes()
    for n in LRD:
        f[f"src/lrd/{n}.py"] = (LAB / "src" / "lrd" / f"{n}.py").read_bytes()
    f["configs/dm32.json"] = (LAB / "configs" / "dm32.json").read_bytes()
    f["requirements.txt"] = (p2 / "requirements.txt").read_bytes()
    f["example-report-SYNTHETIC.html"] = (p2 / "examples" / "example-report-SYNTHETIC.html").read_bytes()
    for n in ("CAPTURE_FORMAT", "IQ_FORMATS", "DECISION_CRITERIA"):
        f[f"docs/{n}.md"] = (p2 / "docs" / f"{n}.md").read_bytes()
    f["docs/IQ_FORMATS.md"] = f["docs/IQ_FORMATS.md"].replace(rb'_work\venv\Scripts\python.exe -m lrdlab sdr', b"START_LAB.bat sdr")
    f["LICENSE.txt"] = (LAB.parents[2] / "LICENSE").read_bytes()
    for n in f:                                                # cmd.exe loses its place in long files with bare line feeds
        if n.endswith((".bat", ".txt")):
            f[n] = f[n].replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return f


def build(out):
    f = files()
    out.mkdir(parents=True)
    for n, b in f.items():
        (out / n).parent.mkdir(parents=True, exist_ok=True)
        (out / n).write_bytes(b)
    (out / "start_lab.sh").chmod(0o755)
    sys.path.insert(0, str(out / "app"))
    import lab
    with tempfile.TemporaryDirectory() as t:
        v = lab.verdicts(t)
    f["app/manifest.json"] = (json.dumps(dict(version=VERSION, files={n: hashlib.sha256(b).hexdigest() for n, b in sorted(f.items())}, expected=v), indent=1, sort_keys=True) + "\n").encode()
    (out / "app" / "manifest.json").write_bytes(f["app/manifest.json"])
    return f


def pack(f, path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in sorted(f):
            i = zipfile.ZipInfo("LRD-LAB/" + n, (2026, 1, 1, 0, 0, 0))
            i.external_attr = (0o755 if n.endswith(".sh") else 0o644) << 16
            i.compress_type, i.create_system = zipfile.ZIP_DEFLATED, 3
            z.writestr(i, f[n])


if __name__ == "__main__":
    out = HERE / "_work" / "LRD-LAB"
    shutil.rmtree(out, ignore_errors=True)
    f = build(out)
    if "--check" in sys.argv:
        with zipfile.ZipFile(HERE / "LRD-LAB.zip") as z:
            got = {n.removeprefix("LRD-LAB/"): z.read(n) for n in z.namelist()}
        d = sorted(n for n in f.keys() | got.keys() if f.get(n) != got.get(n))
        print("the ZIP is what the sources give" if not d else f"differs: {d}")
        sys.exit(int(bool(d)))
    pack(f, HERE / "LRD-LAB.zip")
    print(HERE / "LRD-LAB.zip", (HERE / "LRD-LAB.zip").stat().st_size, "bytes,", len(f), "files")
