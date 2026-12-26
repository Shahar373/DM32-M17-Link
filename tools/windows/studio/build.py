# SPDX-License-Identifier: MIT
"""Build the self-contained Studio folder (no Python needed on the target computer).

    python tools/windows/studio/build.py            # needs node and requirements.txt
Output: build/studio-dist/M17LinkStudio/ and, on Windows, build/studio-dist/M17LinkStudio-portable.zip.
Nothing is published or uploaded."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def run(cmd, cwd=ROOT):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> int:
    frontend = os.path.join(ROOT, "gateway", "frontend")
    npm, npx = shutil.which("npm"), shutil.which("npx")
    if not npm or not npx:
        print("node (npm, npx) was not found", file=sys.stderr)
        return 2
    if not os.path.isdir(os.path.join(frontend, "node_modules")):
        run([npm, "ci"], frontend)
    run([npx, "vite", "build", "--config", "src/features/cps/studio/vite.config.ts"], frontend)
    out = os.path.join(ROOT, "build", "studio-dist")
    paths = [os.path.join(ROOT, "studio"), os.path.join(ROOT, "host", "sdk", "python")]
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
         "--name", "M17LinkStudio", "--distpath", out,
         "--workpath", os.path.join(ROOT, "build", "studio-work"),
         "--specpath", os.path.join(ROOT, "build", "studio-work"),
         "--add-data", os.path.join(ROOT, "build", "studio-web") + os.pathsep + "studio-web",
         *[a for p in paths for a in ("--paths", p)],
         "--collect-submodules", "uvicorn", "--collect-submodules", "m17link.domain",
         *[a for m in ("PySide6", "numpy", "tkinter") for a in ("--exclude-module", m)],
         os.path.join(ROOT, "tools", "windows", "studio", "entry.py")])
    if sys.platform.startswith("win"):
        shutil.make_archive(os.path.join(out, "M17LinkStudio-portable"), "zip", out, "M17LinkStudio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
