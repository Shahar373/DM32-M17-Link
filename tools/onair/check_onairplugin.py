#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check an .onairplugin package, and optionally its installed copy, without OnAir.

The rules below are the ones OnAir 4.3.0 applies when it installs a package ("Install from file..."), written down
from its observed behaviour (core/src/plugin/manager.cpp, manifest.cpp, zip.cpp at tag v4.3.0, read for the rules
only; no OnAir code is used here):
  - the package is a zip with manifest.json at the top, or inside one top folder;
  - every name is a safe relative path (no leading /, no backslash, no colon, no . or .. parts, at most 4 levels);
  - manifest: id of a-z 0-9 and - _ . (starts with a letter or digit, at most 64), version like 1.2.3, kind mode,
    action, source or panel-lite, abi_version equal to the host's (1), minimum_onair a version, library names plain
    file names, known permissions, a mode plugin has 1-16 modes;
  - the library named for the platform is in the zip;
  - OnAir unpacks every file into <data folder>/plugins/<id>/ (Windows: %LOCALAPPDATA%\\OnAir\\plugins\\<id>, unless
    another data folder was chosen in OnAir's settings).
On top, M17Link's own expectations: the Windows DLL exports only onair_plugin_entry (checked when objdump exists),
libcodec2.dll travels with its LGPL licence, and the installed copy matches the package byte for byte.

    python check_onairplugin.py m17link-m17-0.2.0.onairplugin [--platform windows] [--installed DIR | --find-installed]

Exit 0: PASS. Exit 1: FAIL (each problem printed). This never starts OnAir and never touches a radio or an SDR.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile

HOST_ABI = 1
PERMISSIONS = {"network", "filesystem", "audio-out", "record", "spawn-process"}
KINDS = {"mode", "action", "source", "panel-lite"}


def safe_name(n: str) -> bool:
    if not n or len(n) > 200 or n[0] == "/" or "\\" in n or ":" in n or any(ord(c) < 32 for c in n):
        return False
    parts = n.split("/")
    if parts[-1] == "":            # a directory entry
        parts = parts[:-1]
    return 0 < len(parts) <= 4 and all(p not in ("", ".", "..") for p in parts)


def valid_id(s: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", s or ""))


def valid_version(s: str) -> bool:
    return bool(s) and len(s) <= 32 and s[0].isdigit() and bool(re.fullmatch(r"[0-9A-Za-z.+-]+", s))


def valid_file(s: str) -> bool:
    return bool(s) and len(s) <= 100 and s[0] != "." and ".." not in s and not re.search(r"[/\\:\x00-\x1f]", s)


def check_manifest(m: dict, problems: list) -> None:
    def bad(msg):
        problems.append("manifest: " + msg)
    if not valid_id(m.get("id", "")):
        bad('"id" must be 1-64 characters of a-z 0-9 - _ . starting with a letter or digit')
    if not valid_version(str(m.get("version", ""))):
        bad('"version" must look like 1.2.3')
    if m.get("kind") not in KINDS:
        bad('"kind" must be mode, action, source or panel-lite')
    if "abi_version" not in m:
        bad('missing "abi_version"')
    elif m["abi_version"] != HOST_ABI:
        bad(f'built for plugin ABI {m["abi_version"]}, OnAir 4.3.0 speaks ABI {HOST_ABI}')
    if m.get("minimum_onair") and not valid_version(m["minimum_onair"]):
        bad('"minimum_onair" must look like 0.2.7')
    hp = m.get("homepage", "")
    if hp and not hp.startswith(("https://", "http://")):
        bad('"homepage" must be an http(s) address')
    lib = m.get("library")
    names = [lib] if isinstance(lib, str) else list((lib or {}).values()) if isinstance(lib, dict) else None
    if names is None:
        bad('"library" must be a file name or an object with macos, linux and windows names')
    elif not all(valid_file(n) for n in names if n):
        bad('"library" must be plain file names')
    for p in m.get("permissions", []):
        if p not in PERMISSIONS:
            bad(f'unknown permission "{p}"')
    modes = m.get("modes", [])
    if m.get("kind") in ("mode", "source") and not modes:
        bad("a plugin of this kind needs at least one mode")
    if len(modes) > 16:
        bad("at most 16 modes")
    seen = set()
    for md in modes:
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", md.get("id", "")):
            bad(f'mode id "{md.get("id")}" must be 1-32 characters of a-z 0-9 - _')
        if md.get("id") in seen:
            bad(f'mode id "{md.get("id")}" is used twice')
        seen.add(md.get("id"))
        if not md.get("name") or len(md["name"]) > 60:
            bad(f'mode "{md.get("id")}" needs a "name" of at most 60 characters')
        for r in md.get("sample_rates", []):
            if not isinstance(r, (int, float)) or not 1000 <= r <= 1e9:
                bad('"sample_rates" must be numbers from 1000 to 1e9')


def library_for(m: dict, platform: str) -> str:
    lib = m.get("library")
    if isinstance(lib, str):
        return lib
    return (lib or {}).get({"windows": "windows", "linux": "linux", "macos": "macos"}[platform], "")


def exports(dll: bytes) -> list | None:
    """Exported names of a PE DLL (pure Python, enough for our own DLL); None if it cannot be read."""
    import struct
    try:
        pe = struct.unpack_from("<I", dll, 0x3C)[0]
        if dll[pe:pe + 4] != b"PE\0\0":
            return None
        nsec = struct.unpack_from("<H", dll, pe + 6)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", dll, opt)[0]
        dd = opt + (112 if magic == 0x20B else 96)
        exp_rva = struct.unpack_from("<I", dll, dd)[0]
        if not exp_rva:
            return []
        secs = opt + struct.unpack_from("<H", dll, pe + 20)[0]

        def off(rva):
            for i in range(nsec):
                va, sz, raw = struct.unpack_from("<III", dll, secs + 40 * i + 12)[0], \
                    struct.unpack_from("<I", dll, secs + 40 * i + 8)[0], struct.unpack_from("<I", dll, secs + 40 * i + 20)[0]
                if va <= rva < va + max(sz, 1):
                    return rva - va + raw
            raise ValueError
        e = off(exp_rva)
        n_names, names_rva = struct.unpack_from("<I", dll, e + 24)[0], struct.unpack_from("<I", dll, e + 32)[0]
        out = []
        for i in range(n_names):
            p = off(struct.unpack_from("<I", dll, off(names_rva) + 4 * i)[0])
            out.append(dll[p:dll.index(b"\0", p)].decode())
        return out
    except Exception:  # noqa: BLE001 - not a PE we can read
        return None


def default_installed(plugin_id: str) -> str:
    if os.name == "nt":
        base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "OnAir")
    else:
        base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "onair")
    if os.environ.get("DECT2_DATA_DIR"):
        base = os.environ["DECT2_DATA_DIR"]
    return os.path.join(base, "plugins", plugin_id)


def check(pkg: str, platform: str, installed: str | None, find_installed: bool) -> list:
    problems: list = []
    try:
        z = zipfile.ZipFile(pkg)
    except (OSError, zipfile.BadZipFile) as e:
        return [f"not a readable zip: {e}"]
    names = [i.filename for i in z.infolist()]
    for n in names:
        if not safe_name(n):
            problems.append(f"unsafe file name in the zip: {n!r}")
    prefix = ""
    if "manifest.json" not in names:
        tops = [n for n in names if n.count("/") == 1 and n.endswith("/manifest.json")]
        if not tops:
            return problems + ["the package has no manifest.json"]
        prefix = tops[0][: -len("manifest.json")]
    try:
        m = json.loads(z.read(prefix + "manifest.json"))
    except ValueError as e:
        return problems + [f"manifest.json is not valid JSON ({e})"]
    check_manifest(m, problems)
    lib = library_for(m, platform)
    files = {n[len(prefix):]: z.read(n) for n in names if n.startswith(prefix) and not n.endswith("/")}
    if lib not in files:
        problems.append(f"no library for {platform} ({lib or 'none named in the manifest'})")
    if platform == "windows" and lib in files:
        ex = exports(files[lib])
        if ex is None:
            problems.append(f"{lib} is not a readable PE DLL")
        elif ex != ["onair_plugin_entry"]:
            problems.append(f"{lib} must export only onair_plugin_entry, it exports {ex}")
    if "libcodec2.dll" in files:
        if "CODEC2_COPYING.txt" not in files:
            problems.append("libcodec2.dll is bundled without its LGPL licence (CODEC2_COPYING.txt)")
        ex = exports(files["libcodec2.dll"]) or []
        if "codec2_decode" not in ex:
            problems.append("the bundled libcodec2.dll lacks codec2_decode")
    elif platform == "windows":
        problems.append("note: no libcodec2.dll in the package: the plugin will decode M17 but play no voice")
    if find_installed and not installed:
        installed = default_installed(m.get("id", ""))
    if installed:
        if not os.path.isdir(installed):
            problems.append(f"not installed: {installed} does not exist (OnAir > Plugins > Install from file...)")
        else:
            for rel, data in files.items():
                p = os.path.join(installed, *rel.split("/"))
                if not os.path.isfile(p):
                    problems.append(f"installed copy lacks {rel}")
                elif hashlib.sha256(open(p, "rb").read()).digest() != hashlib.sha256(data).digest():
                    problems.append(f"installed {rel} differs from the package (an older version?)")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("package")
    ap.add_argument("--platform", choices=["windows", "linux", "macos"],
                    default="windows" if os.name == "nt" else "linux")
    ap.add_argument("--installed", help="the installed plugin folder to compare with the package")
    ap.add_argument("--find-installed", action="store_true",
                    help="compare with OnAir's default plugin folder for this user")
    a = ap.parse_args(argv)
    problems = check(a.package, a.platform, a.installed, a.find_installed)
    hard = [p for p in problems if not p.startswith("note:")]
    for p in problems:
        print(("NOTE  " if p.startswith("note:") else "FAIL  ") + p.removeprefix("note: "))
    print(("PASS" if not hard else "FAIL") + f"  {os.path.basename(a.package)} ({a.platform})")
    return 0 if not hard else 1


if __name__ == "__main__":
    sys.exit(main())
