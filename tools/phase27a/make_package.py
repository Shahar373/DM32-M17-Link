#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A: assemble the Preview 1 RC1 Windows evaluation package (a private, local folder and zip).

    python tools/phase27a/make_package.py [--out build/package] [--image PATH/rfoundry_dm32.bin] [--zip]

It copies, from this checkout, into M17Link-Preview-1-RC1/:
  README_FIRST_HE.md and the other Hebrew documents (docs/phase27a/package)
  diagnostics/   the read-only diagnostics tool with its Windows launchers (tools/device-diagnostics, no results,
                 no environment) and the SYNTHETIC example reports (docs/phase27a/diagnostics/examples)
  validation/    the Phase 27B checklist, offline form and plan
  screenshots/   the simulator gallery and the navigation map
  reports/       the Phase 27A reports and their data
  documentation/ the user guide and the hardware documents
  firmware/      ONLY when --image names an image you built yourself, on your own PC (it is never in git and never
                 published): the image, its ELF's SHA-256 and the build record. Without --image the folder holds the
                 private build instructions alone
  BUILD_MANIFEST.json, SHA256SUMS.txt, checksums/SHA256SUMS.txt

There is no flashing launcher in the package, and this script writes nothing outside --out. Nothing is uploaded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
NAME = "M17Link-Preview-1-RC1"
DOCS = ROOT / "docs/phase27a"
FLASH_TOTAL, RAM_TOTAL = 901120, 211456
IGNORE = shutil.ignore_patterns("results", ".venv", "__pycache__", "*.pyc", "wheelhouse")

PRIVATE_BUILD = """<div dir="rtl">

# איך לבנות את הקושחה בעצמכם (פרטי, במחשב שלכם)

קובץ הקושחה **לא נמצא במאגר ולא מופץ**. בונים אותו מקוד המקור, מהקומיט שרשום ב-`BUILD_MANIFEST.json`, ומשווים
את הטביעה. שתי בניות נקיות נותנות את אותה טביעה בדיוק (docs/phase27a/REPRODUCIBILITY.md).

הבנייה רצה ב-Linux (או WSL2 בווינדוס):

```bash
git clone https://github.com/Shahar373/DM32-M17-Link.git && cd DM32-M17-Link
git checkout <matrix_source_commit מתוך BUILD_MANIFEST.json>
firmware/scripts/fetch_radiofoundry.sh
firmware/scripts/fetch_toolchain.sh
firmware/scripts/build_profiles.sh --prepare
firmware/scripts/build_profiles.sh m17link-preview
sha256sum firmware/_work/pr/build/m17link-m17link-preview/rfoundry_dm32.bin
```

הטביעה חייבת להיות זהה ל-`image_sha256_recorded` ב-`BUILD_MANIFEST.json`. אם לא – לא מתקינים.
(זמן הקומיט נכנס לזהות הבנייה, ולכן כל קומיט נותן טביעה אחרת: משווים רק לטביעה של אותו קומיט.
הטביעה של קומיט המיזוג הסופי ב-develop רשומה ב-`reports/REPRODUCIBILITY.md`.)
את החבילה עם הקובץ אפשר להרכיב: `python tools/phase27a/make_package.py --image <הנתיב> --zip`.

הבנייה לא צורבת ולא מתחברת למכשיר. ההתקנה היא החלטה נפרדת שלכם, לפי `docs/hardware/READINESS_KIT.md` §5.

</div>
"""


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(*a) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()


def copy(src: pathlib.Path, dst: pathlib.Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, ignore=IGNORE, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


def manifest(image: pathlib.Path | None) -> dict:
    m = json.loads((DOCS / "data/rc1_matrix.json").read_text(encoding="utf-8"))
    d = next(c for c in m["configs"] if c["name"] == "D")
    out = {
        "package": NAME, "profile": "m17link-preview", "phase": "27A",
        "evidence": "BUILD (no hardware test)",
        "source_commit": git("rev-parse", "HEAD"), "source_dirty": bool(git("status", "--porcelain")),
        "matrix_source_commit": m.get("source_commit"), "radiofoundry_commit": m.get("radiofoundry_commit"),
        "toolchain": d.get("toolchain"), "make_vars": d.get("make_vars"),
        "flash_used": d["flash_used"], "flash_total": FLASH_TOTAL, "ram_used": d["ram_used"], "ram_total": RAM_TOTAL,
        "image_sha256_recorded": d["image_sha256"],
        "audio_test_level": d["audio_test_level"], "diagnostics_level": d["diag_level"],
        "stack_gate": d["stack_gate"], "warnings": d["warnings"],
        "image_included": image is not None,
        "flashing_tool_included": False,
        "public_release": False,
    }
    if image is not None:
        out["image_file"] = "firmware/" + image.name
        out["image_sha256"] = sha(image)
        out["image_matches_recorded"] = out["image_sha256"] == d["image_sha256"]
    return out


def build(out: pathlib.Path, image: pathlib.Path | None) -> pathlib.Path:
    pkg = out / NAME
    if pkg.exists():
        shutil.rmtree(pkg)
    pkg.mkdir(parents=True)
    for p in sorted((DOCS / "package").glob("*_HE.md")):
        if p.name != "VALIDATION_CHECKLIST_HE.md":
            copy(p, pkg / p.name)
    copy(ROOT / "tools/device-diagnostics", pkg / "diagnostics/device-diagnostics")
    copy(DOCS / "diagnostics/examples", pkg / "diagnostics/examples")
    copy(DOCS / "package/VALIDATION_CHECKLIST_HE.md", pkg / "validation/VALIDATION_CHECKLIST_HE.md")
    copy(DOCS / "package/validation_form.html", pkg / "validation/validation_form.html")
    copy(DOCS / "HARDWARE_VALIDATION_PLAN.md", pkg / "validation/HARDWARE_VALIDATION_PLAN.md")
    copy(DOCS / "gallery", pkg / "screenshots")
    for p in sorted(DOCS.glob("*.md")) + [DOCS / "PREVIEW_RC1_DASHBOARD.html"]:
        if p.is_file() and p.name not in ("USER_GUIDE_HE.md", "HARDWARE_VALIDATION_PLAN.md"):
            copy(p, pkg / "reports" / p.name)
    for p in sorted((DOCS / "data").glob("*.json")):
        copy(p, pkg / "reports/data" / p.name)
    copy(DOCS / "USER_GUIDE_HE.md", pkg / "documentation/USER_GUIDE_HE.md")
    for rel in ("docs/hardware/RECOVERY.md", "docs/hardware/READINESS_KIT.md", "docs/hardware/dm32_identity.json",
                "docs/release/HARDWARE_COMPATIBILITY.md", "docs/spec/hardware-dm32.md"):
        if (ROOT / rel).is_file():
            copy(ROOT / rel, pkg / "documentation" / pathlib.Path(rel).name)
    (pkg / "firmware").mkdir()
    (pkg / "firmware/HOW_TO_BUILD_PRIVATELY.md").write_text(PRIVATE_BUILD, encoding="utf-8")
    if image is not None:
        copy(image, pkg / "firmware" / image.name)
    man = manifest(image)
    (pkg / "BUILD_MANIFEST.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    files = sorted(p for p in pkg.rglob("*") if p.is_file())
    sums = "".join(f"{sha(p)}  {p.relative_to(pkg).as_posix()}\n" for p in files)
    (pkg / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    (pkg / "checksums").mkdir()
    (pkg / "checksums/SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    return pkg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(ROOT / "build/package"))
    ap.add_argument("--image", help="an image you built yourself (kept private: the output folder is git-ignored)")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    image = pathlib.Path(a.image).resolve() if a.image else None
    if image is not None and not image.is_file():
        raise SystemExit(f"no image at {image}")
    out = pathlib.Path(a.out).resolve()
    pkg = build(out, image)
    names = [p.name for p in pkg.rglob("*") if p.is_file()]
    assert not any(n.lower().endswith((".ps1",)) or "flash" in n.lower() and n.lower().endswith(".bat")
                   for n in names), "a flashing launcher must never be in the package"
    n = sum(1 for _ in pkg.rglob("*") if _.is_file())
    print(f"{pkg} ({n} files, image {'included' if image else 'not included'})")
    if a.zip:
        z = out / f"{NAME}.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            for p in sorted(pkg.rglob("*")):
                if p.is_file():
                    f.write(p, p.relative_to(out).as_posix())
        print(f"{z} sha256 {sha(z)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
