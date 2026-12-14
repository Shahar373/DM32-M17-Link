#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check relative links in the repository's Markdown files (Phase 16I). Offline: web links are not fetched.

A link to a file or folder must exist; a link with an #anchor into a Markdown file must name one of its headings
(GitHub's slug rules, simplified). Exit 1 and list the broken links.

  python tools/repo/check_links.py [--include docs README.md ...] [--anchors]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SKIP = {".git", "node_modules", "_work", "build", ".venv", "vendor", "third_party", "__pycache__", "external"}
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|!\[[^\]]*\]\(([^)\s]+)\)")
CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)


def slug(h: str) -> str:
    h = re.sub(r"[`*_~]|<[^>]+>", "", h.strip().lower())
    h = re.sub(r"[^\w\- ֐-׿]", "", h)
    return h.replace(" ", "-")


def anchors(path: str, cache: dict) -> set:
    if path not in cache:
        out = set()
        try:
            text = open(path, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            text = ""
        seen: dict = {}
        for m in re.finditer(r"^#{1,6}\s+(.+?)\s*#*$", CODE.sub("", text), re.M):
            s = slug(m.group(1))
            n = seen.get(s, 0)
            seen[s] = n + 1
            out.add(s if n == 0 else f"{s}-{n}")
        out |= set(re.findall(r'<a\s+(?:name|id)="([^"]+)"', text))
        cache[path] = out
    return cache[path]


def files(include: list[str]):
    for inc in include:
        p = os.path.join(ROOT, inc)
        if os.path.isfile(p):
            yield p
            continue
        for d, dirs, names in os.walk(p):
            dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith(".")]
            for n in names:
                if n.endswith(".md"):
                    yield os.path.join(d, n)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--include", nargs="*", default=["."])
    ap.add_argument("--anchors", action="store_true", help="also check #anchors into Markdown files")
    a = ap.parse_args()
    bad, n, cache = [], 0, {}
    for f in files(a.include):
        text = CODE.sub("", open(f, encoding="utf-8", errors="replace").read())
        for m in LINK.finditer(text):
            url = m.group(1) or m.group(2)
            if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I) or url.startswith("//"):
                continue
            n += 1
            target, _, frag = url.partition("#")
            dest = os.path.normpath(os.path.join(os.path.dirname(f), target)) if target else f
            if target and not os.path.exists(dest):
                bad.append(f"{os.path.relpath(f, ROOT)}: {url} (missing)")
            elif a.anchors and frag and dest.endswith(".md") and slug(frag) not in anchors(dest, cache) \
                    and frag not in anchors(dest, cache):
                bad.append(f"{os.path.relpath(f, ROOT)}: {url} (no such heading)")
    for b in bad:
        print(b)
    print(f"{n} relative links checked, {len(bad)} broken")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
