#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The whole FP2.1 lab-kit procedure for two radios, on files and simulated radios (SIMULATION; SYNTHETIC owner's files).

The owner's stock firmware and backups are private, so this makes stand-ins: a stock file with random "codec" windows and one
backup per radio. In a COPY of the kit it puts the stand-ins' SHA-256 where the real file's stand, and nothing else; then it runs
the kit's own commands in the order of INSTALL_HE.md. The firmware image, runner, preflight and codec tool are the kit's.

    python tests/preview/fp21_kit_world.py KIT.zip OUTDIR --upstream RF_56417e3e --install-upstream RF_a8941a69 --trunking DM32-Trunking
"""
import argparse
import hashlib
import importlib.util
import json
import pathlib
import random
import struct
import subprocess
import sys
import zipfile

APP, SLOT, PROGMEM, CAL = 0xC000, 0xE8000, 1 << 20, 0x0B3000
STOCK = "aff6b4dc09dcce45847173defba26e94157cc628af86826e21e5af227bdc52dd"
CODE, CODE_AT, CODE_LEN = "cd0820a18df0b53bf011907a02d5b649bfbccf030c3d0432f4e363077d67a2c0", 0x0C7914, 0x14600
TABLES, TABLES_AT, TABLES_LEN = "10684c33e3cc8238376e455fd96b1c15a863a864420dbbaa4589803c4eb0b0e1", 0x072E80, 12152


def sha(b):
    return hashlib.sha256(b).hexdigest()


class World:
    """an unpacked kit, two radios' files and what each radio's flash holds"""

    def __init__(self, kit_zip, out, upstream, install_upstream, trunking, own_tools=False, fp2_image=None):
        self.out, self.upstream, self.install_upstream, self.trunking = map(pathlib.Path, (out, upstream, install_upstream, trunking))
        self.out.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(kit_zip) as z:
            z.extractall(self.out)
            self.kit = self.out / z.namelist()[0].split("/")[0]
        r = random.Random(21)
        app = bytearray(b"\x2c\x11\x01\xc0" + r.randbytes(873708 - 4))
        app[CODE_AT - APP:CODE_AT - APP + 8] = struct.pack("<2I", 0x152514D8, 0x74C776CD)
        self._codec_words(app)
        self.stock = self.out / "stock.bin"
        self.stock.write_bytes(b"BFUV32-V2" + bytes(247) + app)
        new = {STOCK: sha(self.stock.read_bytes()), CODE: sha(app[CODE_AT - APP:CODE_AT - APP + CODE_LEN]), TABLES: sha(app[TABLES_AT - APP:TABLES_AT - APP + TABLES_LEN])}
        man_p = self.kit / "BUILD_MANIFEST.json"
        man = json.loads(man_p.read_text(encoding="utf-8"))
        prev_app = pathlib.Path(fp2_image).read_bytes() if fp2_image else b"\x80\xc0\x20\x70" + r.randbytes(man["release"]["previous"]["bytes"] - 4)     # stands for the FP2 image
        if fp2_image:                       # the real one, by the hash in the kit
            assert sha(prev_app) == man["release"]["previous"]["sha256"], "not the FP2 image that radio A holds"
        man["release"]["previous"]["sha256"] = sha(prev_app)
        if own_tools:                       # stand-ins for the install command's tools
            for key, p in (("stubtool_sha256", self.install_upstream / "stub/stubtool.py"), ("front_end_sha256", self.trunking / "tools/dm32-stubtool.py")):
                man["release"]["install_tools"][key] = sha(p.read_bytes().replace(b"\r\n", b"\n"))
        man_p.write_text(json.dumps(man), encoding="utf-8")
        for p in self.kit.rglob("*"):
            if p.suffix in (".py", ".json"):
                b = p.read_bytes()
                for old, n in new.items():
                    b = b.replace(old.encode(), n.encode())
                p.write_bytes(b)
        self.seal()
        self.radios = {}
        boot = r.randbytes(APP)             # the same maker's bootloader and firmware in both; the calibration differs
        for name in "AB":
            d = self.out / name
            page = bytes.fromhex("00400047FFFFFFFF") + r.randbytes(0xFF7) + b"\x02"
            pm = boot + bytes(app) + b"\xff" * (PROGMEM - APP - len(app))
            q = b"\xff" * CAL + page + b"\xff" * ((16 << 20) - CAL - 4096)
            files = {"read1/progmem.bin": pm, "read1/q128.bin": q, "read2/progmem.bin": pm, "read2/q128.bin": q, "cal_page.bin": page}
            for n, b in files.items():
                (d / "backup" / n).parent.mkdir(parents=True, exist_ok=True)
                (d / "backup" / n).write_bytes(b)
            (d / "backup/SHA256SUMS.txt").write_text("".join(f"{sha(b)}  {n}\n" for n, b in files.items()))
            (d / "app_from_dump.bin").write_bytes(pm[APP:])
            (d / "cal_now.bin").write_bytes(page)
            self.radios[name] = pm
        self.merged = self.out / "M17Link-FP2.1_codec.bin"
        self.previous = self.out / "M17Link-FP2_codec.bin"
        self.prev_app = prev_app

    def _codec_words(self, app):
        """the codec tool checks that each address its map lists is in the code: put the listed values there, public facts only"""
        spec = importlib.util.spec_from_file_location("kit_codecmap", self.kit / "radiofoundry/tools/rfoundry/rfoundry/codecmap.py")
        cm = importlib.util.module_from_spec(spec)
        sys.dont_write_bytecode = True
        spec.loader.exec_module(cm)
        m = next(m for m in cm.load_maps().values() if m["code"].get("sha256") == CODE)
        for r in m["self_refs"] + m["island_ptrs"]:
            assert r["kind"] == "word"
            struct.pack_into("<I", app, CODE_AT - APP + r["off"], r.get("value", r.get("target")))

    def seal(self):
        """the copy's own SHA256SUMS.txt, after the stand-in hashes went in"""
        sums = self.kit / "SHA256SUMS.txt"
        sums.write_text("".join(f"{sha(p.read_bytes())}  {p.relative_to(self.kit).as_posix()}\n" for p in sorted(self.kit.rglob("*"))
                                if p.is_file() and p != sums and "work" not in p.relative_to(self.kit).parts and "__pycache__" not in p.parts), encoding="utf-8")

    def run(self, *args):
        p = subprocess.run([sys.executable, "-I", str(self.kit / "fp2_kit.py")] + [str(a) for a in args], capture_output=True, encoding="utf-8", errors="replace")
        return p.returncode, p.stdout + p.stderr

    def merge(self):
        rc, out = self.run("merge", "--stock", self.stock, "--out", self.merged)
        if rc == 0:
            self.previous.write_bytes(self.prev_app + b"\xff" * (SLOT - APP - len(self.prev_app)) + self.merged.read_bytes()[SLOT - APP:])
        return rc, out

    def files(self, name, *what):
        """the options of one command, by what it takes"""
        other = "B" if name == "A" else "A"
        opts = {"backup": self.out / name / "backup", "other-backup": self.out / other / "backup", "stock": self.stock, "merged": self.merged,
                "restore": self.out / name / "app_from_dump.bin", "upstream": self.upstream, "install-upstream": self.install_upstream,
                "trunking-kit": self.trunking, "previous": self.previous if name == "A" else None, "cal": self.out / name / "cal_now.bin"}
        return ["--radio", name] + [x for w in ("backup", "other-backup") + what if opts[w] for x in ("--" + w, opts[w])]

    ALL = ("stock", "merged", "restore", "upstream", "install-upstream", "trunking-kit", "previous")

    def flash(self, name, image=None):
        """what this radio's program flash reads after `image` was written over what it holds; None: as it is"""
        pm = self.radios[name]
        if image is not None:
            b = image.read_bytes()
            end = -(-len(b) // 4096) * 4096
            pm = self.radios[name] = pm[:APP] + b + b"\xff" * (end - len(b)) + pm[APP + end:]
        p = self.out / name / "progmem_now.bin"
        p.write_bytes(pm)
        return p


def procedure(w, say=print):
    """INSTALL_HE.md and ROLLBACK_HE.md for both radios. Returns the number of steps without the expected result."""
    bad = 0

    def step(title, want, args, runner=None):
        nonlocal bad
        rc, out = runner() if runner else w.run(*args)
        last = [x for x in out.splitlines() if x.startswith("RESULT") and "release files only" not in x][-1:] or [out.strip()[-200:]]
        ok = rc == 0 and want in last[0]
        bad += not ok
        say(f"[{'PASS' if ok else 'FAIL'}] {title}: {last[0]} ({out.count('[PASS]')} checks)")
        if not ok:
            say(out)
        return out
    step("verify", "KIT PASS", ["verify"])
    step("app", "APP PASS", ["app"])
    step("merge", "MERGE WRITTEN", None, w.merge)
    w.flash("A", w.previous)                # radio A holds the release before; radio B holds the stock firmware
    for n in "BA":
        step(f"radio {n}: merged", "GO for the next preparation step", ["merged"] + w.files(n, "stock", "merged", "trunking-kit"))
        step(f"radio {n}: rollback files", "ROLLBACK FILES PASS", ["rollback"] + w.files(n, "stock", "restore"))
        step(f"radio {n}: rehearse", "REHEARSAL PASS", ["rehearse"] + w.files(n, "merged", "upstream", "install-upstream", "trunking-kit", "previous"))
        out = step(f"radio {n}: ready", "OFFLINE GO", ["ready"] + w.files(n, *w.ALL))
        assert "--write-app" not in out, "only 'connected' prints the install command"
        out = step(f"radio {n}: connected", "CONNECTED GO", ["connected", "--progmem", w.flash(n), "--port", "COM4"] + w.files(n, *w.ALL, "cal"))
        assert "--write-app" in out or bad
        before = w.radios[n]
        after = w.flash(n, w.merged)
        step(f"radio {n}: read-back after the install", "READBACK PASS", ["readback", "--readback", after] + w.files(n, "stock", "merged", "trunking-kit", "cal"))
        if n == "A":
            step("radio A: back to the release before (R2)", "RESTORE PASS", ["restored", "--to", "previous", "--readback", w.flash(n, w.previous)] + w.files(n, "stock", "previous", "cal"))
            assert w.radios[n] == before
        w.radios[n] = (w.out / n / "backup/read1/progmem.bin").read_bytes()
        step(f"radio {n}: back to stock (R1)", "RESTORE PASS", ["restored", "--readback", w.flash(n)] + w.files(n, "stock", "cal"))
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kit")
    ap.add_argument("out")
    for o in ("upstream", "install-upstream", "trunking"):
        ap.add_argument("--" + o, required=True)
    ap.add_argument("--fp2-image", help="rfoundry_dm32.bin of FP2 at 4720bd3 (default: a stand-in)")
    a = ap.parse_args()
    n = procedure(World(a.kit, a.out, a.upstream, a.install_upstream, a.trunking, fp2_image=a.fp2_image))
    print(f"\n{'FAILED: %d step(s)' % n if n else 'every step as expected'} (SIMULATION, SYNTHETIC owner's files; no radio)")
    sys.exit(n != 0)
