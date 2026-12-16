#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A: assemble the Preview 1 RC1 Windows evaluation package (a private, local folder and zip).

    python tools/phase27a/make_package.py [--out build/package] [--evidence FINAL_BUILD_EVIDENCE.json]
                                          [--image PATH/M17Link-Preview-1-RC1-<commit12>.bin] [--zip]

The RC1 image is identified by the final-build evidence (default: the newest docs/phase27a/data/final_build_*.json
that is not a kit check), never by the rehearsal matrix (docs/phase27a/data/rc1_matrix.json, kept as history).
With --image the image's SHA-256 and size must equal the evidence, or nothing is written (exit 1).

It copies, from this checkout, into M17Link-Preview-1-RC1/:
  README_FIRST_HE.md and the other Hebrew documents (docs/phase27a/package)
  diagnostics/   the read-only diagnostics tool with its Windows launchers (tools/device-diagnostics, no results,
                 no environment) and the SYNTHETIC example reports (docs/phase27a/diagnostics/examples)
  validation/    the Phase 27B checklist, offline form and plan
  screenshots/   the simulator gallery and the navigation map
  reports/       the Phase 27A reports and their data
  documentation/ the user guide and the hardware documents
  firmware/      FINAL_BUILD_EVIDENCE.json, VERIFY_RC1_IMAGE.bat and the private build instructions; the image ONLY
                 when --image names one that matches the evidence (it is never in git and never published)
  build-kit/     build_rc1.sh (WSL 2 / Linux: clone, pin, build, verify, export), its evidence and README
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

# איך לבנות את קושחת RC1 בעצמכם (פרטי, במחשב שלכם)

קובץ הקושחה **לא נמצא במאגר ולא מופץ**. בונים אותו מקומיט המקור הסופי והקבוע שרשום ב-`FINAL_BUILD_EVIDENCE.json`
(`source.commit`), ומשווים לטביעה שרשומה שם (`image.sha256`). ההוראות המלאות, צעד אחר צעד: `build-kit/README_BUILD_RC1_HE.md`.

בקצרה, ב-WSL2 (Ubuntu 24.04), מתוך תיקיית `build-kit` של החבילה:

```bash
sh build_rc1.sh --install-deps
```

הסקריפט משכפל את המאגר (ציבורי), עובר לקומיט הקבוע, מוריד את RadioFoundry ואת ה-toolchain בגרסאות הנעוצות (עם בדיקת
SHA-256), בונה, ומשווה טביעה, גודל, דגלי בנייה ותוצאות מחסנית לקובץ הראיה. **רק אם הכול תואם** הוא מעתיק את הקובץ אל
`C:\\M17Link\\RC1-<12 תווים של הקומיט>\\`. אחר כך אפשר להריץ שם `VERIFY_RC1_IMAGE.bat` לבדיקה חוזרת בווינדוס.

אם משהו לא תואם – לא משתמשים בקובץ. אין אפשרות "לקבל" טביעה אחרת.

הבנייה לא צורבת ולא מתחברת למכשיר. ההתקנה היא החלטה נפרדת שלכם, אחרי `PRE_INSTALL_CHECKLIST_HE.md`.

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


def default_evidence() -> pathlib.Path | None:
    found = sorted(p for p in (DOCS / "data").glob("final_build_*.json") if not p.name.endswith("_kit_check.json"))
    return found[-1] if found else None


def check_image(image: pathlib.Path, ev: dict) -> list[str]:
    """differences between an image file and the final-build evidence (empty: it matches)"""
    got_sha, got_n = sha(image), image.stat().st_size
    bad = []
    if got_sha != ev["image"]["sha256"]:
        bad.append(f"SHA-256 {got_sha} is not the evidence's {ev['image']['sha256']}")
    if got_n != ev["image"]["bytes"]:
        bad.append(f"{got_n} bytes, the evidence says {ev['image']['bytes']}")
    return bad


def manifest(image: pathlib.Path | None, ev: dict, ev_path: pathlib.Path) -> dict:
    m = json.loads((DOCS / "data/rc1_matrix.json").read_text(encoding="utf-8"))
    d = next(c for c in m["configs"] if c["name"] == "D")
    out = {
        "package": NAME, "profile": "m17link-preview", "phase": "27A",
        "evidence": "BUILD (no hardware test)",
        "package_tools_commit": git("rev-parse", "HEAD"), "package_tools_dirty": bool(git("status", "--porcelain")),
        "rc1_source_commit": ev["source"]["commit"],
        "rc1_commit_time_utc": ev["source"]["commit_time_utc"],
        "final_build_evidence": "firmware/FINAL_BUILD_EVIDENCE.json",
        "final_build_evidence_sha256": sha(ev_path),
        "image_file_name": ev["image"]["file_name"],
        "image_bytes": ev["image"]["bytes"],
        "image_sha256_expected": ev["image"]["sha256"],
        "radiofoundry_commit": ev["upstream"]["radiofoundry_pr_sha"],
        "toolchain": ev["toolchain"]["gcc"], "make_vars": ev["build"]["make_vars"],
        "flash_used": ev["linked"]["flash_used"], "flash_total": FLASH_TOTAL,
        "ram_used": ev["linked"]["ram_used"], "ram_total": RAM_TOTAL,
        "audio_test_level": ev["features"]["audio_test_level"],
        "diagnostics_level": ev["features"]["diagnostics_level"],
        "stack_gate": ev["stack"]["gate"], "warnings": ev["warnings"],
        "image_included": image is not None,
        "flashing_tool_included": False,
        "public_release": False,
        "licence": ev.get("licence"),
        "rehearsal_matrix": {
            "file": "reports/data/rc1_matrix.json",
            "status": "historical rehearsal evidence, not the RC1 image's identity",
            "source_commit": m.get("source_commit"),
            "image_sha256": d["image_sha256"],
            "note": "measured on a local rehearsal commit that was never pushed; every commit has its own SHA-256",
        },
    }
    if image is not None:
        out["image_file"] = "firmware/" + ev["image"]["file_name"]
        out["image_sha256"] = sha(image)
        out["image_matches_evidence"] = not check_image(image, ev)
    return out


def build(out: pathlib.Path, image: pathlib.Path | None, ev_path: pathlib.Path) -> pathlib.Path:
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    if image is not None:
        bad = check_image(image, ev)
        if bad:
            raise SystemExit("the image does not match the final-build evidence; no package written:\n  "
                             + "\n  ".join(bad))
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
    kit = ROOT / "tools/phase27a/rc1_kit"
    for f in ("FINAL_BUILD_EVIDENCE.json",):
        copy(ev_path, pkg / "firmware" / f)
        copy(ev_path, pkg / "build-kit" / f)
    for f in ("build_rc1.sh", "README_BUILD_RC1_HE.md", "VERIFY_RC1_IMAGE.bat"):
        copy(kit / f, pkg / "build-kit" / f)
    copy(kit / "VERIFY_RC1_IMAGE.bat", pkg / "firmware/VERIFY_RC1_IMAGE.bat")
    if image is not None:
        copy(image, pkg / "firmware" / ev["image"]["file_name"])
    man = manifest(image, ev, ev_path)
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
    ap.add_argument("--image", help="an image you built yourself (kept private: the output folder is git-ignored); "
                                    "it must match the final-build evidence")
    ap.add_argument("--evidence", help="the final-build evidence (default: docs/phase27a/data/final_build_*.json)")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    image = pathlib.Path(a.image).resolve() if a.image else None
    if image is not None and not image.is_file():
        raise SystemExit(f"no image at {image}")
    ev_path = pathlib.Path(a.evidence).resolve() if a.evidence else default_evidence()
    if ev_path is None or not ev_path.is_file():
        raise SystemExit("no final-build evidence (docs/phase27a/data/final_build_*.json or --evidence)")
    out = pathlib.Path(a.out).resolve()
    pkg = build(out, image, ev_path)
    names = [p.name for p in pkg.rglob("*") if p.is_file()]
    assert not any(n.lower().endswith((".ps1",)) or "flash" in n.lower() and n.lower().endswith(".bat")
                   for n in names), "a flashing launcher must never be in the package"
    n = sum(1 for _ in pkg.rglob("*") if _.is_file())
    print(f"{pkg} ({n} files, image {'included, matches the evidence' if image else 'not included'}; "
          f"evidence {ev_path.name})")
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
