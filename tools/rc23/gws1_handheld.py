# SPDX-License-Identifier: MIT
"""RC2.3 C4: the handheld's real receive code (m17l_rtel + m17l_gws1, M17L_RC23_GWS1=1) as a host process, for the
SIMULATED return path tests. HOST only: it compiles tests/unit/m17l_gws1_cli.c with the host C compiler."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from m17link.bearer import encode_callsign

ROOT = Path(__file__).resolve().parents[2]
APPS = ROOT / "firmware" / "apps"
SRC = [ROOT / "tests" / "unit" / "m17l_gws1_cli.c", APPS / "m17l_gws1.c", APPS / "m17l_rtel.c", APPS / "m17l_d1.c",
       APPS / "m17l_dt1.c", APPS / "m17l_vd.c"]


def build(out_dir: Path) -> Path:
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        raise RuntimeError("no host C compiler")
    exe = Path(out_dir) / "m17l_gws1_cli"
    subprocess.run([cc, "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-DM17L_RC23=1", "-DM17L_D1=1",
                    "-DM17L_DT1=1", "-DM17L_RC23_GWS1=1", f"-I{APPS}", *map(str, SRC), "-o", str(exe)],
                   check=True, capture_output=True)
    return exe


def addr(callsign: str) -> str:
    return f"{encode_callsign(callsign):x}"


class Handheld:
    """Commands are queued and run in one process by ``run()`` (state lives for that run only: a new run is a
    handheld restart, RAM only, as on the radio)."""

    def __init__(self, exe: Path, own: str, peer: str):
        self.exe, self.lines = exe, [f"own {addr(own)}", f"peer {addr(peer)}"]

    def rx(self, src: str, dst: str, now_ms: int, raw: bytes) -> None:
        self.lines.append(f"rx {addr(src)} {addr(dst)} {now_ms} {raw.hex()}")

    def snap(self, now_ms: int) -> None:
        self.lines.append(f"snap {now_ms}")

    def run(self) -> list:
        out = subprocess.run([str(self.exe)], input="\n".join(self.lines) + "\n", text=True, capture_output=True,
                             check=True).stdout.splitlines()[2:]
        res = []
        for line in out:
            if line.startswith("gws1 "):
                t = line.split()
                res.append({t[i]: t[i + 1] for i in range(0, len(t), 2)})
            else:
                res.append(line)
        return res
