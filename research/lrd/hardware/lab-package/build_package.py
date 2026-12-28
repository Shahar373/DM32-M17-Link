#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Builds the laboratory package: one folder and one zip, byte for byte the same every time. Opens no port and downloads nothing.

    python3 build_package.py --image rfoundry_dm32.bin --flasher RADIOFOUNDRY_CLONE --pyserial pyserial-3.5-py2.py3-none-any.whl --out DIR
                             [--fp31-image app.bin]        only once RECOVERY_MANIFEST.json says FROZEN

The image comes from ../firmware-lab/build_lab.sh, the clone needs the pinned commit, the wheel is the one of `pip download pyserial==3.5`.
Every input is compared with manifests/BUILD_MANIFEST.json. The result holds firmware: private, never in the repository, CI or a release.
"""
import argparse
import hashlib
import html
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LRD = HERE.parent
DATE = (2026, 12, 28, 0, 0, 0)
sha = lambda b: hashlib.sha256(b).hexdigest()          # noqa: E731


def load(name, folder=HERE / "manifests"):
    return json.loads((folder / name).read_text("utf-8"))


def git(where, *a):
    r = subprocess.run(["git", "-C", str(where), *a], capture_output=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(a)} in {where}: {r.stderr.decode().strip()}")
    return r.stdout


def need(ok, text):
    if not ok:
        raise SystemExit("NOT BUILT: " + text)


def tree(folder):
    """One hash over names and contents of the files git knows below a folder."""
    names = sorted(git(folder, "ls-files", "-co", "--exclude-standard", ".").decode().split("\n")[:-1])
    return sha("".join(f"{sha((folder / n).read_bytes())}  {n}\n" for n in names if (folder / n).is_file()).encode())


# ------------------------------------------------------------------ the guide: Markdown as used in docs/, to one Hebrew page
def page(md, title):
    def inline(t):
        t = html.escape(t, False)
        t = re.sub(r"`([^`]+)`", r'<code dir="ltr">\1</code>', t)
        return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t))
    out, lines, i = [], [x for x in md.split("\n") if not re.match(r"<!--.*-->$|</?div", x)], 0
    while i < len(lines):
        x = lines[i]
        if x.startswith("```"):
            j = lines.index("```", i + 1)
            out.append(f'<pre dir="ltr">{html.escape(chr(10).join(lines[i + 1:j]))}</pre>')
            i = j
        elif m := re.match(r"(#+) (.*)", x):
            out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
        elif x.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            c = lambda r, t: "<tr>" + "".join(f"<{t}>{inline(v)}</{t}>" for v in r) + "</tr>"          # noqa: E731
            out.append("<table>" + c(rows[0], "th") + "".join(c(r, "td") for r in rows[2:]) + "</table>")
            continue
        elif m := re.match(r"(\d+\.|[-*]|- \[ \]) ", x):
            tag = "ol" if m[1][0].isdigit() else "ul"
            items = []
            while i < len(lines) and (n := re.match(r"(?:\d+\.|[-*]) (.*)", lines[i])):
                items.append(f"<li>{inline(n[1]).replace('[ ]', '☐')}</li>")
                i += 1
            start = f' start="{int(m[1][:-1])}"' if tag == "ol" else ""
            out.append(f"<{tag}{start}>{''.join(items)}</{tag}>")
            continue
        elif x.strip():
            out.append(f"<p>{inline(x)}</p>")
        i += 1
    css = ("body{font:17px/1.6 'Segoe UI',Arial,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;color:#1b1b1b;background:#fff}pre{background:#f2f2f2;padding:.7rem 1rem;overflow:auto;text-align:left}"
           "code{background:#f2f2f2;padding:0 .25rem;unicode-bidi:isolate}pre,code{font-family:Consolas,monospace;font-size:.92em}table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:.35rem .6rem;text-align:right;vertical-align:top}"
           "th{background:#eee}h1,h2{line-height:1.25}h2{margin-top:2.2rem;border-bottom:2px solid #c00;padding-bottom:.2rem}")
    return f'<!doctype html>\n<html lang="he" dir="rtl"><meta charset="utf-8"><title>{html.escape(title)}</title><style>{css}</style>\n' + "\n".join(out) + "\n</html>\n"


def collect(a):
    lab, rec, build = (load(n + "_MANIFEST.json") for n in ("LAB", "RECOVERY", "BUILD"))
    pin, files = load("flasher_pin.json"), {}
    img = Path(a.image).read_bytes()
    need(sha(img) == lab["image"]["sha256"] and len(img) == lab["image"]["bytes"], f"the image is {sha(img)}, LAB_MANIFEST.json names {lab['image']['sha256']}")
    need(tree(LRD / "firmware-lab") == build["laboratory_sources"]["tree_sha256"], f"firmware-lab is {tree(LRD / 'firmware-lab')}, not what BUILD_MANIFEST.json names: rebuild the image and the manifests")
    g = lab["gates"]["owner_flash_approval"]
    need(g["status"] != "DONE" or (g.get("image_sha256") == lab["image"]["sha256"] and g.get("radio") in lab["radios"] and g.get("words") and g.get("date")), "an approval needs radio, image_sha256, date and the owner's words")
    files["firmware/m17link-lrd-lab.bin"] = img

    t = rec["targets"]["fp31"]
    if t["status"] == "FROZEN":
        need(a.fp31_image, "RECOVERY_MANIFEST.json says FROZEN: --fp31-image is needed")
        b = Path(a.fp31_image).read_bytes()
        need(sha(b) == t["sha256"] and len(b) == t["bytes"] and t["sha256"] not in rec["refused_sha256"], "the FP3.1 image is not the frozen one")
        for c in t["must_contain"]:
            need(subprocess.run(["git", "-C", str(HERE), "merge-base", "--is-ancestor", c, t["commit"]]).returncode == 0, f"{t['commit']} does not contain {c}")
        files[t["file"]] = b
    else:
        need(not a.fp31_image, "an FP3.1 image is given, but nothing is frozen in RECOVERY_MANIFEST.json")

    for n, h in pin["files"].items():
        files["flasher/" + n] = b = git(a.flasher, "show", f"{pin['commit']}:{n}")
        need(sha(b) == h, f"flasher file {n} is not the pinned one")
    files["flasher/LICENSE"] = git(a.flasher, "show", f"{pin['commit']}:LICENSE")

    w = Path(a.pyserial).read_bytes()
    need(sha(w) == build["pyserial"]["wheel_sha256"], "this is not the pinned pyserial wheel")
    with zipfile.ZipFile(io.BytesIO(w)) as z:
        files.update({"python/" + n: z.read(n) for n in z.namelist() if n.startswith("serial/") and n.endswith(".py")})
        files["python/pyserial-METADATA.txt"] = next(z.read(n) for n in z.namelist() if n.endswith(".dist-info/METADATA"))
    files["python/pyserial-LICENSE.txt"] = (HERE / "docs" / "pyserial-LICENSE.txt").read_bytes()
    c = build["port_lease"]
    for n in c["files"]:
        files["python/m17link/" + n] = b = git(HERE, "show", f"{c['commit']}:host/sdk/python/m17link/{n}")
        need(sha(b) == c["files"][n], f"m17link/{n} is not the pinned one")
    files["LICENSE"] = git(HERE, "show", "HEAD:LICENSE")

    for p in ("lrd_kit.py", "flash.py", "simradio.py"):
        files[p] = (HERE / "kit" / p).read_bytes()
    for p in ("LRD.bat", "LRD.ps1"):
        b = (HERE / "kit" / p).read_bytes().replace(b"\r\n", b"\n")
        need(b.isascii(), f"{p} must be ASCII: PowerShell 5.1 reads it in the ANSI code page")
        files[p] = b.replace(b"\n", b"\r\n")
    for p in ("LAB_MANIFEST.json", "RECOVERY_MANIFEST.json", "BUILD_MANIFEST.json", "flasher_pin.json"):
        files["manifests/" + p] = (HERE / "manifests" / p).read_bytes()
    for p in ("lab-host/lrdhost.py", "capture-v1/lrdcap.py", "capture-v1/capture.schema.json", "capture-v1/SPEC.md"):
        files["capture/" + p] = (LRD / p).read_bytes()
    for p in ("OPERATOR_GUIDE_HE", "READINESS_HE"):
        files[p + ".html"] = page((HERE / "docs" / (p + ".md")).read_text("utf-8"), p).encode()
    for p in ("FAILURE_SCENARIOS.md", "INTERNALS.md"):
        files["docs/" + p] = (HERE / "docs" / p).read_bytes()
    files["SHA256SUMS"] = "".join(f"{sha(files[n])}  {n}\n" for n in sorted(files)).encode()
    return lab["name"], files


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for n in ("image", "flasher", "pyserial", "out"):
        p.add_argument("--" + n, required=True)
    p.add_argument("--fp31-image")
    a = p.parse_args(argv)
    name, files = collect(a)
    out = Path(a.out)
    need(not (out / name).exists(), f"{out / name} exists")
    need(not out.resolve().is_relative_to(LRD.parents[2].resolve()) or "_work" in out.parts, "the package holds firmware: not inside the repository")
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out / f"{name}.zip", "w", zipfile.ZIP_STORED) as z:
        for n in sorted(files):
            f = out / name / n
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(files[n])
            i = zipfile.ZipInfo(f"{name}/{n}", DATE)
            i.create_system, i.external_attr = 3, 0o100644 << 16
            z.writestr(i, files[n])
    b = (out / f"{name}.zip").read_bytes()
    print(f"{out / name}.zip\n  {len(files)} files, {len(b)} bytes, sha256 {sha(b)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
