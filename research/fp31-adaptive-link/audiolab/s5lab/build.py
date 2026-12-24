# SPDX-License-Identifier: MIT
"""Fetch the pinned codec sources (each file checked by SHA-256) and compile them on this computer. Nothing fetched or built is distributed."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import urllib.request

from . import LAB, ROOT, home

MANIFEST = json.loads((LAB / "sources.json").read_text(encoding="utf-8"))
EXT = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")


def library(group):
    return home() / "codecs" / f"lab_{group}{EXT}"


def stamp():
    """Changes whenever a source, the shim or the pinned commits do."""
    h = hashlib.sha256((LAB / "sources.json").read_bytes() + (LAB / "native" / "shim.c").read_bytes())
    for f in MANIFEST["repo_files"]:
        h.update((ROOT / f).read_bytes())
    return h.hexdigest()


def compiler():
    """The command that compiles C here, or None. On Windows: the compiler that pip installed (ziglang)."""
    zig = [sys.executable, "-m", "ziglang", "cc"] if importlib.util.find_spec("ziglang") else None
    if sys.platform == "win32":
        return zig
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    return [cc] if cc else zig


def fetch(group, say=print):
    src, g = home() / "src" / group, MANIFEST["groups"][group]
    for f, want in g["files"].items():
        p = src / f
        if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == want:
            continue
        url = f"{g['raw']}/{g['commit']}/{f}"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "audio-lab"}), timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != want:
            raise RuntimeError(f"{url}: not the pinned file (SHA-256)")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    say(f"  {group}: {len(g['files'])} source files at {g['commit'][:12]}, SHA-256 checked")
    return src


def compile_group(group, cc):
    g, src, work = MANIFEST["groups"][group], home() / "src" / group, home() / "codecs"
    work.mkdir(parents=True, exist_ok=True)
    extra = [str(ROOT / f) for f in MANIFEST["repo_files"] if f.endswith(".c")] if group == "c2" else []
    inc = [f"-I{d}" for d in g["include"]] + ([f"-I{(ROOT / MANIFEST['repo_files'][0]).parent}"] if group == "c2" else [])
    out = library(group)
    tmp = out.with_name("new_" + out.name)
    cmd = [*cc, "-shared", "-O2", "-std=gnu99", "-w", "-fno-sanitize=undefined" if "ziglang" in cc else "-fvisibility=hidden", *g["flags"], *inc, "-o", str(tmp),
           str(LAB / "native" / "shim.c"), *[f for f in g["files"] if f.endswith(".c")], *extra]
    if sys.platform != "win32":
        cmd += ["-fPIC", "-lm"]
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(home() / "zig"), ZIG_LOCAL_CACHE_DIR=str(home() / "zig"))
    r = subprocess.run(cmd, cwd=src, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"{group}: the compiler failed: {r.stderr[-600:]}")
    os.replace(tmp, out)


def ensure(say=print, force=False):
    """Build what is missing. -> {group: error text}; an error leaves that group's codecs unavailable, never replaced by something else."""
    errors, mark = {}, home() / "codecs" / "built.json"
    try:
        have = json.loads(mark.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = {}
    cc = compiler()
    for group in MANIFEST["groups"]:
        if not force and have.get(group) == stamp() and library(group).exists():
            continue
        try:
            if cc is None:
                raise RuntimeError("no C compiler here (pip install ziglang)")
            fetch(group, say)
            compile_group(group, cc)
            have[group] = stamp()
        except Exception as e:      # noqa: BLE001  the reason is shown to the user
            have.pop(group, None)
            library(group).unlink(missing_ok=True)
            errors[group] = str(e)
            say(f"  {group}: {e}")
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(json.dumps(have), encoding="utf-8")
    return errors
