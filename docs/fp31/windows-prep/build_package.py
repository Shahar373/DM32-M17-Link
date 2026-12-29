# SPDX-License-Identifier: MIT
"""Put the FP3.1 preparation package together from the frozen candidate's own artifacts. Runs on the Windows runner (workflow.yml)
or anywhere for a look.

    build_package.py --studio DIR --updater-demo DIR --licenses DIR --out DIR [--run ID]

--studio        the unpacked artifact M17LinkStudio-windows-unsigned: Setup.exe, portable.zip. Compared with the pins below
--updater-demo  the folder PyInstaller made of updater-demo/updater_demo.py
Refuses to pack a firmware image, a dump or anything of the size of one."""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
NAME = "M17Link-FP31-C4-Windows-Prep"
SOURCE = "83e6afc93886c21ca086c97ae0d1b973089e3027"
PINS = {"M17LinkStudio-Setup.exe": "80d83421aaee517c81c2a35127e6c3c94b7ef1a78e51d1ce876928d59f2b6d49",
        "M17LinkStudio-portable.zip": "6908ad0e21c2c28c69080c662f0d57cfb3122842af1c138c2019d371863182dd"}
WHEN = (2026, 12, 29, 0, 0, 0)
FIRMWARE_SIZES = {764152, 764240, 714160, 689124, 710828, 901120, 1 << 20, 16 << 20}
IMAGES = {   # profile: bytes, SHA-256. In the manifest only
    "m17link-engineering": (714160, "94be9319e5532a4fb8fbaf59fac1957b36eb023aeea3e217d8b1ac54268041b2"),
    "m17link-dedicated": (689124, "210b4403eeaf18e6514046808ddf3e8acd092a4f3704e7c7093a8c6adfc9e0fe"),
    "m17link-fp3-full": (764240, "612b76f27b3d307e0c0e3950698e150b2ce665079c62b28f4b1eacdfa7ce11cf"),
    "m17link-fp3-base": (710828, "6f9357a06268cdd244db37ecf6f6394e9643d5529e4fcbc246d0033e286d3d37")}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def text(src, dst):
    """Launchers and scripts with Windows line ends; PowerShell 5.1 needs the mark to read Hebrew."""
    data = src.read_bytes().replace(b"\r\n", b"\n").removeprefix(b"\xef\xbb\xbf")
    if src.suffix in (".bat", ".ps1"):
        data = data.replace(b"\n", b"\r\n")
    if src.suffix == ".bat":
        data.decode("ascii")
    if src.suffix == ".ps1":
        data = b"\xef\xbb\xbf" + data
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)


def main():
    ap = argparse.ArgumentParser()
    for x in ("--studio", "--updater-demo", "--licenses", "--out"):
        ap.add_argument(x, required=True, type=pathlib.Path)
    ap.add_argument("--run", default="local build")
    a = ap.parse_args()
    root = a.out / NAME
    if root.exists():
        sys.exit(f"{root} exists: choose a new folder")
    for n, want in PINS.items():
        if sha(a.studio / n) != want:
            sys.exit(f"{n} is not the frozen candidate's file")
    root.mkdir(parents=True)
    for p in sorted((HERE / "package").rglob("*")):
        if p.is_file():
            text(p, root / p.relative_to(HERE / "package"))
    (root / "installer").mkdir()
    shutil.copyfile(a.studio / "M17LinkStudio-Setup.exe", root / "installer" / "M17LinkStudio-Setup.exe")
    with zipfile.ZipFile(a.studio / "M17LinkStudio-portable.zip") as z:
        if any(".." in n.split("/") or not n.startswith("M17LinkStudio/") for n in z.namelist()):
            sys.exit("unexpected names in the portable zip")
        z.extractall(root / "apps")
    shutil.copytree(a.updater_demo, root / "apps" / "UpdaterDemo")
    shutil.copytree(a.licenses, root / "licenses")
    files = sorted(p for p in root.rglob("*") if p.is_file())
    for p in files:
        if p.suffix.lower() in (".bin", ".elf", ".hex", ".img", ".dfu") or p.stat().st_size in FIRMWARE_SIZES:
            sys.exit(f"looks like firmware or a dump, not packed: {p}")
    manifest = {
        "schema": "m17link.fp31.windows-prep", "version": 1, "candidate": 4, "source": SOURCE,
        "status": "accepted as host candidate; NOT approved for installation on any radio",
        "physical_operations": "none in this package: no flashing, no serial port, no transmission",
        "package_run": a.run,
        "studio": {"from_run": 52393888367, "artifact": 18089694337, "signed": False, "sha256": PINS,
                   "note": "apps/M17LinkStudio is the unpacked portable zip; installer/ is the setup program"},
        "updater_demo": {"built_from": SOURCE, "kind": "SIMULATION", "serial_library": "not present"},
        "firmware_images_not_included": {k: {"bytes": v[0], "sha256": v[1]} for k, v in IMAGES.items()},
        "recovery_image_not_included": {
            "source": "5ea1b0df090e7ae4c049b717ee045ec7cbd926d8", "profile": "m17link-fp3-full", "bytes": 764152,
            "sha256": "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be"},
        "files": {str(p.relative_to(root)).replace(os.sep, "/"): {"bytes": p.stat().st_size, "sha256": sha(p)} for p in files}}
    (root / "MANIFEST.json").write_bytes((json.dumps(manifest, indent=1, ensure_ascii=False) + "\n").encode())
    names = sorted(str(p.relative_to(root)).replace(os.sep, "/") for p in root.rglob("*") if p.is_file())
    (root / "SHA256SUMS.txt").write_bytes("".join(f"{sha(root / n)}  {n}\n" for n in names).encode())
    out = a.out / f"{NAME}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in [*names, "SHA256SUMS.txt"]:
            i = zipfile.ZipInfo(f"{NAME}/{n}", WHEN)
            i.compress_type, i.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(i, (root / n).read_bytes())
    line = f"{sha(out)}  {out.name}\n"
    (a.out / f"{NAME}.zip.sha256").write_bytes(line.encode())
    print(f"{out.stat().st_size:,} bytes, {len(names) + 1} files\n{line}", end="")


if __name__ == "__main__":
    main()
