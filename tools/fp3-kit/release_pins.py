#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The common release manifest of FP3: which firmware, Gateway, host interface and kit belong together. Offline, reads git only.

    python tools/fp3-kit/release_pins.py                             what release_manifest.json still lacks, for each firmware kind
    python tools/fp3-kit/release_pins.py --compatible FW GW          may these two commits (or branches) work together
    python tools/fp3-kit/release_pins.py --kit-revision              the value for kit.content_sha256

The Gateway is a program on another computer. It is pinned beside the firmware and is not asked to be in the firmware's commit. What must
agree is what they say to each other: the computer's side of the interface (hddata/m17link_hd) that the Gateway carries is the one that
the firmware's commit was tested with, and the host contract has the pinned revision and text.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PINS = os.path.join(HERE, "release_manifest.json")
BRANCH = "integration/field-preview-3"
LIBRARY, GATEWAY = "hddata/m17link_hd", "gateway/vgw"
KIT_FILES = ("tools/fp2/kit/fp2_kit.py", "tools/fp3-kit/kit", "docs/fp3-kit/INSTALL_HE.md", "docs/fp3-kit/ROLLBACK_HE.md", "docs/fp3-kit/BACKUP_RADIO_B_HE.md",
             "docs/fp3-kit/ACCEPTANCE_WORKBOOK_EXTENDED_HE.xlsx")
FULL = r"[0-9a-f]{40}"


def load(path=PINS):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def git(repo, *a):
    p = subprocess.run(["git", "-C", str(repo)] + list(a), capture_output=True)
    return p.stdout.replace(b"\r\n", b"\n") if p.returncode == 0 else None


def tree(repo, commit, path):
    out = git(repo, "rev-parse", "--verify", "-q", f"{commit}:{path}")
    return out.decode().strip() if out else None


def holds(repo, commit, older):
    return git(repo, "merge-base", "--is-ancestor", older, commit) is not None


def interface(repo, commit, contract="docs/fp3/HOST_CONTRACT.md"):
    """what a commit says about the interface: contract revision and hash, HDRAW version"""
    text, raw = git(repo, "show", f"{commit}:{contract}"), git(repo, "show", f"{commit}:{LIBRARY}/rawif.py")
    rev = re.search(rb"Contract revision (\d+)", text or b"")
    ver = re.search(rb"^PORT, VERSION = \d+, (\d+)", raw or b"", re.M)
    return {"contract_revision": int(rev.group(1)) if rev else None, "contract_sha256": hashlib.sha256(text).hexdigest() if text else None, "hdraw_version": int(ver.group(1)) if ver else None}


def kit_revision(root=REPO):
    """one hash over the files the operator uses; line ends do not count. candidate.json and the pins are not in it, so they can name it"""
    lines = []
    for x in KIT_FILES:
        p = os.path.join(root, *x.split("/"))
        for f in [x] if os.path.isfile(p) else sorted(f"{x}/{n}" for n in os.listdir(p) if not n.startswith("__")):
            with open(os.path.join(root, *f.split("/")), "rb") as h:
                b = h.read()
            if not f.endswith(".xlsx"):
                b = b.replace(b"\r\n", b"\n")
            lines.append(f"{hashlib.sha256(b).hexdigest()}  {f}\n")
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def findings(r, cap):
    return {k: v for k, v in r["findings"].items() if cap in v["kinds"]}


def missing(r, cap):
    """what the manifest lacks before a real kit of this kind can be packed, as readable lines"""
    h, usb = r["host_interface"], r["host_interface"]["hd_live_usb"]
    out = [] if r["state"] == "PINNED" else [f"release_manifest.json is {r['state']}, not PINNED"]
    if r["integration"]["branch"] != BRANCH:
        out.append(f"the integration branch is {r['integration']['branch']}, not {BRANCH}")
    for name, v in (("integration.commit", r["integration"]["commit"]), ("gateway.commit", r["gateway"]["commit"])):
        if not re.fullmatch(FULL, v or ""):
            out.append(f"{name} is not set to a full commit ID")
    out += [f"{name} is not set" for name, v in (("gateway.branch", r["gateway"]["branch"]), ("gateway.version", r["gateway"]["version"]), ("host_interface.contract_revision", h["contract_revision"]),
            ("host_interface.contract_sha256", h["contract_sha256"]), ("host_interface.hdraw_version", h["hdraw_version"]), ("kit.content_sha256", r["kit"]["content_sha256"])) if not v]
    if cap == "bidirectional" and not (usb["state"] == "DEFINED" and usb["since_revision"] and usb["since_revision"] <= (h["contract_revision"] or 0)):
        out.append("HD LIVE over USB is not defined by the pinned host contract")
    for k, v in findings(r, cap).items():
        if not re.fullmatch(FULL, v["closed_in"] or ""):
            out.append(f"{k} is open ({v['in']}): {v['what']}")
        elif not v["evidence"]:
            out.append(f"{k} is said to be closed, but names no evidence")
    return out


def compatible(repo, fw, gw):
    """why these two do not belong together; empty: they do"""
    a, b = tree(repo, fw, LIBRARY), tree(repo, gw, LIBRARY)
    out = [f"{what} {c} has no {p}" for what, c, p, t in (("firmware", fw, LIBRARY, a), ("Gateway", gw, LIBRARY, b), ("Gateway", gw, GATEWAY, tree(repo, gw, GATEWAY))) if not t]
    if a and b and a != b:
        out.append(f"the Gateway carries another {LIBRARY} ({b[:10]}) than the firmware was tested with ({a[:10]})")
    return out


def disagree(r, c, cap, repo=REPO, root=REPO):
    """the pins against the commits themselves"""
    fw, gw, top, h = c["source_commit"], r["gateway"]["commit"], r["integration"]["commit"], r["host_interface"]
    gone = [f"{what} {x} is not in this clone: fetch it" for what, x in (("firmware", fw), ("Gateway", gw), ("integration", top)) if git(repo, "cat-file", "-e", f"{x}^{{commit}}") is None]
    if gone:
        return gone
    out = compatible(repo, fw, gw)
    if not holds(repo, top, fw):
        out.append(f"the firmware commit is not on {BRANCH} at {top[:10]}")
    now = interface(repo, fw if cap == "bidirectional" else top, h["contract_file"])
    out += [f"host_interface.{k} is {h[k]}, the commit has {v}" for k, v in now.items() if h[k] != v]
    ver = re.search(rb'^__version__ = "([^"]+)"', git(repo, "show", f"{gw}:{GATEWAY}/m17link_vgw/__init__.py") or b"", re.M)
    if not ver or ver.group(1).decode() != r["gateway"]["version"]:
        out.append(f"gateway.version is {r['gateway']['version']}, its commit has {ver.group(1).decode() if ver else 'none'}")
    for k, v in findings(r, cap).items():
        if not holds(repo, fw if v["in"] == "firmware" else gw, v["closed_in"]):
            out.append(f"{k} was closed in {v['closed_in'][:10]}, which the pinned {v['in']} does not contain")
    if kit_revision(root) != r["kit"]["content_sha256"]:
        out.append("kit.content_sha256 is not these kit files'")
    return out


def resolved(r, c, cap, state):
    """RELEASE_MANIFEST.json of a kit: everything that belongs together, for one firmware kind"""
    fixture = state == "FIXTURE"
    return {"release": r["release"], "state": state, "integration": r["integration"],
            "firmware": {"kind": cap, "profile": None if fixture else c["profile"], "commit": None if fixture else c["source_commit"], "image_sha256": None if fixture else c["image_sha256"],
                         "image_bytes": None if fixture else c["image_bytes"]},
            "gateway": r["gateway"], "host_interface": r["host_interface"], "kit": {"content_sha256": kit_revision()}, "findings": findings(r, cap),
            "approved_by_operator": None if fixture else c["approved_by_operator"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--compatible", nargs=2, metavar=("FW", "GW"))
    ap.add_argument("--kit-revision", action="store_true")
    a = ap.parse_args(argv)
    if a.kit_revision:
        print(kit_revision())
        return 0
    if a.compatible:
        fw, gw = a.compatible
        bad = compatible(REPO, fw, gw)
        print(f"firmware {fw}: {interface(REPO, fw)}\n" + ("\n".join("  - " + x for x in bad) if bad else "the two carry the same interface") + "\nRESULT: " + ("NOT COMPATIBLE" if bad else "COMPATIBLE BY CONTENT (no test was run)"))
        return 1 if bad else 0
    r, n = load(), 0
    for cap in ("rx-only", "bidirectional"):
        todo = missing(r, cap)
        n += len(todo)
        print(f"release_manifest.json, {cap}: {r['state']}" + "".join("\n  - " + x for x in todo))
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
