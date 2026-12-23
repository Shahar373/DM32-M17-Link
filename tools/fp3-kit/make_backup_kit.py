#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Pack the radio backup kit: read, back up and identify a DM-32UV now, before any FP3 firmware exists. Offline.

    python tools/fp3-kit/make_backup_kit.py --rf-repo RADIOFOUNDRY --out M17Link-Radio-Backup-Kit.zip

It is the FP3 kit's own runner without firmware: nothing in it can be written to a radio, and it needs no candidate. What it records
(backup, device.json) is what the FP3 kit asks for later. Of the maker's firmware it holds hashes only, no bytes.
"""
import argparse
import datetime
import io
import json
import os
import subprocess
import sys
import zipfile

import make_fp3_kit as mk

gen, ROOT_NAME = mk.gen, "M17Link-Radio-Backup-Kit"
NONE = "NO_FIRMWARE.txt"
SAYS = b"This kit holds no firmware. It reads, backs up and identifies a radio, and has nothing to install.\n"


def manifest(files, pin, stub, tools):
    full = mk.release("FIXTURE", json.loads(gen.rd(mk.CANDIDATE))["rx-only"], "rx-only")["runner"]
    keep = ("radios", "previous", "install_tools", "flash_chips", "stock_versions", "known_images", "kit_commit")
    rel = dict({k: full[k] for k in keep}, short="radio backup", tag="backup", backup_only=True, image=NONE, tool_files=tools)
    return {"kit": ROOT_NAME, "label": "NO FIRMWARE", "name": "M17Link radio backup kit", "release": rel, "image": {"file_name": NONE, "kind": "a note, not firmware", "sha256": gen.sha(SAYS), "bytes": len(SAYS)},
            "radiofoundry": {"commit": pin}, "stubtool_sha256": gen.sha(stub), "not_in_kit": ["firmware", "stock firmware or codec bytes", "backups or calibration", "a flashing or serial tool"],
            "files": [{"path": p, "bytes": len(d), "sha256": gen.sha(d)} for p, d in sorted(files.items())]}


def text(*p):
    return gen.rd(*p).replace(b"\r\n", b"\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rf-repo", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    pin = next(x.split("=")[1].split()[0] for x in text(mk.REPO, "firmware", "upstream.lock").decode().splitlines() if x.startswith("RF_PR_SHA="))
    files = {n: text(mk.HERE, "kit", n) for n in ("fp3_kit.py", "fp3_storage.py", "FP3.ps1", "FP3.bat")}
    files.update({"fp2_kit.py": text(mk.REPO, "tools", "fp2", "kit", "fp2_kit.py"), NONE: SAYS, "BACKUP_RADIO_B_HE.md": text(mk.DOCS, "BACKUP_RADIO_B_HE.md"),
                  "m17link/LICENSE": text(mk.REPO, "LICENSE"), "m17link/docs/hardware/dm32_identity.json": text(mk.REPO, "docs", "hardware", "dm32_identity.json")})
    rf = subprocess.run(["git", "-C", a.rf_repo, "archive", "--format=zip", pin] + list(gen.RF_PATHS), capture_output=True)
    if rf.returncode:
        gen.fail("--rf-repo does not hold RadioFoundry " + pin[:8])
    with zipfile.ZipFile(io.BytesIO(rf.stdout)) as z:
        files.update({f"radiofoundry/{i.filename}": z.read(i) for i in z.infolist() if not i.is_dir()})
    stub = gen.git("show", f"{pin}:stub/stubtool.py", cwd=a.rf_repo, binary=True).replace(b"\r\n", b"\n")
    bad = [p for p in files if p.lower().endswith((".bin", ".elf", ".hex", ".wav"))]
    if bad:
        gen.fail(f"unexpected binary files: {bad}")
    files["BUILD_MANIFEST.json"] = (json.dumps(manifest(files, pin, stub, mk.tool_files(a.rf_repo)), indent=1, ensure_ascii=False) + "\n").encode()
    files["SHA256SUMS.txt"] = "".join(f"{gen.sha(d)}  {p}\n" for p, d in sorted(files.items())).encode()
    when = datetime.datetime.fromtimestamp(int(gen.git("log", "-1", "--format=%ct")), datetime.timezone.utc).timetuple()[:6]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p, d in sorted(files.items()):
            zi = zipfile.ZipInfo(f"{ROOT_NAME}/{p}", date_time=when)
            zi.external_attr, zi.compress_type = 0o644 << 16, zipfile.ZIP_DEFLATED
            z.writestr(zi, d)
    print(f"{a.out}: {len(files)} files, no firmware, SHA-256 {gen.sha(gen.rd(a.out))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
