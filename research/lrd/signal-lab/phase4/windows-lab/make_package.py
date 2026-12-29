# SPDX-License-Identifier: MIT
"""Phase 3's laboratory (its files as they are, taken from phase3/ and never written there) and the reader of the time counters. The same sources give the same bytes.
make_package.py [--check]   -> LRD-LAB-4.zip and LRD-LAB-4.zip.sha256 here, the unpacked folder in _work/LRD-LAB (--check: writes neither; is the committed ZIP what the sources give?)"""
import hashlib
import importlib.util
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
P4, P3 = HERE.parent, HERE.parents[1] / "phase3"
NAME = "LRD-LAB-4.zip"
_s = importlib.util.spec_from_file_location("package3", P3 / "windows-lab/make_package.py")
M = importlib.util.module_from_spec(_s)
_s.loader.exec_module(M)
M.VERSION = "4.0"
_files = M.files

PROVENANCE = """LRD-LAB 4.0
===========
Software only. It holds no firmware image, opens no radio and no SDR, and sends nothing.

What                          From (paths in the repository DM32-M17-Link, folder research/lrd/signal-lab)
The laboratory                phase2/lrdlab, src/lrd, configs, and phase3/windows-lab/files, as frozen with phase 3 (1ee6e93)
app/lrd_times.py              phase4/experiments/lrd_times.py
CHECK_LOAD.bat, this text     phase4/windows-lab

Firmware that phase 4 was built against: FP3.1 candidate 4, 83e6afc93886c21ca086c97ae0d1b973089e3027
Hardware contract: S1, revision 1.3 (b4627bf5)

Is it the right file? In PowerShell:   Get-FileHash LRD-LAB-4.zip
and compare with LRD-LAB-4.zip.sha256 beside it in the repository. Inside, app/manifest.json holds a checksum of every file; START_LAB.bat check compares them.
Making it again:   python phase4/windows-lab/make_package.py     gives the same bytes (numpy and scipy needed; phase 3's sources must be there).
"""


def reply(blocks, modem, lrd):
    """A made-up text of the radio: so many blocks searched, us each"""
    h = [0] * 32
    h[(modem + lrd) // 1000] = blocks
    return (f"lrd.blocks={blocks},0,0,0\nlrd.bursts=0,0,0,0\nlrd.off_us=1,2,2\nlrd.search_us={blocks},{blocks * lrd},{lrd}\nlrd.data_us=0,0,0\nlrd.decode_us=0,0,0\n"
            f"lrd.both_us={blocks * (modem + lrd) + 2},{modem + lrd}\nlrd.hist={','.join(map(str, [h[0] + 1, *h[1:]]))}\n").encode()


def files():
    f = _files()
    f["app/lrd_times.py"] = (P4 / "experiments/lrd_times.py").read_bytes()
    text = {"CHECK_LOAD.bat": (HERE / "files/CHECK_LOAD.bat").read_bytes(), "docs/TIMING_FORM.txt": (HERE / "files/TIMING_FORM.txt").read_bytes(), "PROVENANCE.txt": PROVENANCE.encode(),
            "docs/load-example-SYNTHETIC-before.txt": reply(1000, 3000, 3000), "docs/load-example-SYNTHETIC-after.txt": reply(20000, 3000, 3000)}
    f.update({n: b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") for n, b in text.items()})
    he = f["START_HERE_HE.html"].decode()

    def put(a, b):
        nonlocal he
        assert he.count(a) == 1, a
        he = he.replace(a, b)
    put("אומרת מה הקובץ ואם המעבדה יכולה להשתמש בו</td></tr>\n", "אומרת מה הקובץ ואם המעבדה יכולה להשתמש בו</td></tr>\n<tr><td><code>CHECK_LOAD.bat before.txt after.txt</code></td><td>מחשבת מתוך שני קובצי טקסט כמה המעבד של המכשיר היה עסוק. בלי קבצים היא מציגה דוגמה מלאכותית. "
        "קבצים אמיתיים עוד לא קיימים: <a href=\"docs/TIMING_FORM.txt\">docs/TIMING_FORM.txt</a></td></tr>\n")
    put("<h2>אם משהו לא עובד</h2>", "<h2>איזו גרסה זו</h2>\n<p>LRD-LAB 4.0. המקורות, הגרסאות ודרך הבדיקה כתובים ב-<a href=\"PROVENANCE.txt\">PROVENANCE.txt</a>. החבילה לא מכילה קושחה.</p>\n\n<h2>אם משהו לא עובד</h2>")
    f["START_HERE_HE.html"] = he.encode()
    return f


M.files = files

if __name__ == "__main__":
    out = HERE / "_work" / "LRD-LAB"
    shutil.rmtree(out, ignore_errors=True)
    f = M.build(out)
    if "--check" in sys.argv:
        with zipfile.ZipFile(HERE / NAME) as z:
            got = {n.removeprefix("LRD-LAB/"): z.read(n) for n in z.namelist()}
        d = sorted(n for n in f.keys() | got.keys() if f.get(n) != got.get(n))
        if (HERE / f"{NAME}.sha256").read_text().split()[0] != hashlib.sha256((HERE / NAME).read_bytes()).hexdigest():
            d.append(f"{NAME}.sha256")
        print("the ZIP is what the sources give" if not d else f"differs: {d}")
        sys.exit(int(bool(d)))
    M.pack(f, HERE / NAME)
    h = hashlib.sha256((HERE / NAME).read_bytes()).hexdigest()
    (HERE / f"{NAME}.sha256").write_text(f"{h}  {NAME}\n")
    print(HERE / NAME, (HERE / NAME).stat().st_size, "bytes,", len(f), "files, SHA-256", h)
