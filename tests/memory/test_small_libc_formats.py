# SPDX-License-Identifier: MIT
"""FP3 resource study: CONFIG_M17LINK_SMALL_LIBC replaces newlib's snprintf with one that knows only integers and strings
(firmware/rf_tree/core/m17link/m17link_libc.c). An unknown conversion prints "%?", so no source of ours that calls snprintf
may hold one. With a built firmware tree the RadioFoundry sources that the image links are read as well. HOST only."""
import os
import re

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TREE = os.environ.get("M17LINK_FW_TREE", os.path.join(ROOT, "firmware", "_work", "pr"))
LITERAL = re.compile(r'"((?:[^"\\]|\\.)*)"')
CONVERSION = re.compile(r"%([-+ #0]*)(\*|\d*)(?:\.(?:\*|\d*))?(hh|h|ll|l|z|j|t|L)?(.?)")


def unsupported(text: str) -> list:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for lit in LITERAL.findall(line):
            for m in CONVERSION.finditer(lit):
                flags, width, length, conv = m.groups()
                if conv not in tuple("diuxXcs%") or set(flags) - set("-0") or width == "*" or length in ("ll", "j", "t", "L"):
                    out.append((n, m.group(0)))
    return out


def _callers(top: str) -> list:
    found = []
    for d, _, names in os.walk(top):
        for name in names:
            if name.endswith(".c") and name != "m17link_libc.c":
                p = os.path.join(d, name)
                with open(p, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                if re.search(r"\bsnprintf\s*\(", text):
                    found.append((p, text))
    return found


def test_the_scan_finds_what_the_small_snprintf_lacks():
    assert not unsupported(r'"%d %-4u %08lX %.*s %c %zu %hhu%%"')
    for bad in ("%f", "%lld", "%p", "%+d", "%#x", "%*d", "%"):
        assert unsupported(f'"{bad}"'), bad


@pytest.mark.parametrize("folder", ["firmware/rf_tree", "firmware/apps"])
def test_our_sources_use_only_known_conversions(folder):
    top = os.path.join(ROOT, folder)
    for path, text in _callers(top):
        if os.path.relpath(path, top).startswith("tests"):      # host programs, with the computer's own C library
            continue
        assert not unsupported(text), path


@pytest.mark.parametrize("profile", ["m17link-fp3-base", "m17link-fp3-hd-lab", "m17link-fp3-full"])
def test_the_linked_radiofoundry_sources_use_only_known_conversions(profile):
    build = os.path.join(TREE, "build", "m17link-" + profile)
    if not os.path.isdir(build):
        pytest.skip(f"{profile} is not built here")
    seen = 0
    for path, text in _callers(TREE):
        rel = os.path.relpath(path, TREE)
        if rel.startswith(("tests", "third_party", "build")) or not os.path.exists(os.path.join(build, rel[:-2] + ".o")):
            continue
        with open(os.path.join(build, rel[:-2] + ".o"), "rb") as f:
            if b"\0snprintf\0" not in f.read():      # not called with this profile's switches
                continue
        seen += 1
        assert not unsupported(text), rel
    assert seen
