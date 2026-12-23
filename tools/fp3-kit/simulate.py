#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The whole FP3 procedure for two radios, on made-up radios (SIMULATION; SYNTHETIC firmware, codec and calibration). No port is opened.

The kit's own commands run in the order of INSTALL_HE.md and ROLLBACK_HE.md. Reads and writes go through RadioFoundry's own tool, at the
revision of the install command, on its own simulated radio. DM32-Trunking's front end is private, so a stand-in takes its place here;
'rehearse' on the owner's computer uses the real one. In a COPY of the kit the stand-ins' SHA-256 take the place of the real files'.

    python tools/fp3-kit/simulate.py KIT.zip NEW_FOLDER --rf-repo RADIOFOUNDRY [--radio-b nrf-049|nrfb-050]
"""
import argparse
import hashlib
import importlib.util
import json
import pathlib
import random
import re
import struct
import subprocess
import sys
import zipfile

APP, SLOT, PROGMEM, DATA = 0xC000, 0xE8000, 1 << 20, 16 << 20
CODEC_SIG = (0x152514D8, 0x74C776CD)
KINDS = {"nrf-049": {"cal": 0x0B3000, "chip": "852018", "text": b"DM32.NRF.01.049"}, "nrfb-050": {"cal": 0x0B1000, "chip": "684018", "text": b"DM32.NRFB.01.050"}}
RADIO_B = {"cal": 0x0A7000, "chip": "ef4018"}      # HARDWARE, 2026-12-23: the owner's radio B has DM32.NRF.01.049 too, with this chip and this page
FRONT = '''"""STAND-IN for DM32-Trunking's front end (SIMULATION): it allows the first write over the maker's firmware"""
import importlib.util, sys
def install(st, out=print):
    real = st.Radio.write_image
    st.Radio.write_image = lambda self, image, progress=None, replace_stage=False: real(self, image, progress=progress, replace_stage=True)
if __name__ == "__main__":
    i = sys.argv.index("--upstream")
    sys.path.insert(0, sys.argv[i + 1] + "/stub")
    spec = importlib.util.spec_from_file_location("stubtool", sys.argv[i + 1] + "/stub/stubtool.py")
    st = sys.modules["stubtool"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(st)
    install(st)
    sys.exit(st.main(sys.argv[1:i] + sys.argv[i + 2:]))
'''
# goes into the copy of RadioFoundry's tool: the "port" is its own simulated radio, holding the files in <root>/on_cable
CABLE = '''
import atexit, json as _json, types as _types
_cable = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "on_cable")
_ids = _json.load(open(os.path.join(_cable, "chips.json")))
sys.modules["serial"] = _types.ModuleType("serial")
C7_BOARDS["dm32"]["names"] += ("SYNTHETIC RadioFoundry 56417e3e",)      # a real tool refuses the fixture: it carries no radio's name
def open_port(serial, path):
    print("SIMULATED: switch the radio on")         # not flushed, as in the real tool. 'wait' holds the tool here until somebody has seen it
    for _ in range(300):
        if not os.path.exists(os.path.join(_cable, "wait")):
            break
        time.sleep(0.1)
    images = {m: open(os.path.join(_cable, m + ".bin"), "rb").read() for m in ("progmem", "q128")}
    univ = stub_univ_image()
    fake = FakeRadio(dict(images), stub_len=(len(univ) + BLOCK - 1) // BLOCK * BLOCK)
    fake.univ = {"run": 0x30000, "end": univ_layout(univ)[1], "board": 0, "flags": 0, "honor": True}
    fake.write_op = True
    def keep():
        for m, b in fake.images.items():
            if bytes(b) != images[m]:
                open(os.path.join(_cable, m + ".bin"), "wb").write(b)
    atexit.register(keep)
    return fake
'''


def sha(b):
    return hashlib.sha256(b).hexdigest()


class World:
    """a copy of the kit, two folders like the owner's, and what each radio's two flashes hold"""

    def __init__(self, kit_zip, out, rf, b="nrf-049", second=None):
        """second: the kit of the other firmware kind; use() changes between them"""
        self.out = pathlib.Path(out).resolve()
        self.out.mkdir(parents=True)
        self.kits = []
        for x in (kit_zip, second):
            if x:
                with zipfile.ZipFile(x) as z:
                    z.extractall(self.out)
                    self.kits.append(self.out / z.namelist()[0].split("/")[0])
        self.kit = self.kits[0]
        self.r = random.Random(3)
        sys.dont_write_bytecode = True
        path, mods = list(sys.path), {k: v for k, v in sys.modules.items() if k == "codecmap" or k.split(".")[0] in ("rfoundry", "rfoundryboards")}
        for k in mods:                      # another kit's, from an earlier World
            del sys.modules[k]
        sys.path[:] = [x for x in path if "radiofoundry" not in x]
        spec = importlib.util.spec_from_file_location("codec_tool", self.kit / "radiofoundry/tools/hrc7000_codec.py")
        self.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tool)
        self.new = {}                       # the real file's SHA-256 (or a constant) -> the stand-in's
        self.tables = self.r.randbytes(12152)
        apps = {k: self.app(k) for k in KINDS}
        stock = b"BFUV32-V2" + bytes(247) + apps["nrf-049"]
        man = json.loads((self.kit / "BUILD_MANIFEST.json").read_text(encoding="utf-8"))
        rel = man["release"]
        self.new[next(h for h, p in self.tool.PROFILES.items() if p["name"] == "DM32.01.01.049 NRF build")] = sha(stock)
        prev = b"\x80\xc0\x20\x70" + self.r.randbytes(rel["previous"]["bytes"] - 4)          # stands for FP2's application
        self.new[rel["previous"]["sha256"]] = sha(prev)
        real = self.git(rf, rel["install_tools"]["stubtool_commit"] + ":stub/stubtool.py")
        self.pinned = self.git(rf, man["radiofoundry"]["commit"] + ":stub/stubtool.py")
        assert sha(real) == rel["install_tools"]["stubtool_sha256"] and sha(self.pinned) == man["stubtool_sha256"], "not the pinned tools"
        t = real.decode()
        a, main = 'bytes([0xC8, 0x40, 0x14 if mem == "progmem" else self.data_code])', 'if __name__ == "__main__":'
        assert t.count(a) == 1 and t.count(main) == 1
        self.sim_tool = t.replace(a, 'bytes.fromhex(_ids[mem])').replace(main, CABLE + "\n\n" + main).encode()
        self.new[rel["install_tools"]["stubtool_sha256"]], self.new[rel["install_tools"]["front_end_sha256"]] = sha(self.sim_tool), sha(FRONT.encode())
        self.new["TABLES_HEAD_CRC = 0x11475389"] = "TABLES_HEAD_CRC = 0x%08X" % __import__("zlib").crc32(self.tables[:64])
        for self.kit in reversed(self.kits):
            self.substitute()
        boot, self.kinds = self.r.randbytes(APP), {"A": "nrf-049", "B": b}
        for name, kind in self.kinds.items():
            self.radio(name, kind, boot, apps[kind], rf)
        for name, kind in self.kinds.items():
            if kind == "nrf-049":
                (self.root(name) / "stock").mkdir()
                (self.root(name) / "stock/DM32_NRF_049_20251017.bin").write_bytes(stock)
        # radio A holds FP2 now: that release's application with radio A's own codec
        p = next(p for p in self.tool.PROFILES.values() if p["name"] == "DM32.01.01.049 NRF build")
        code = apps["nrf-049"][p["code"][0] - 0x0300C000:][:p["code"][1]]
        self.fp2 = prev + b"\xff" * (SLOT - APP - len(prev)) + self.tool.slot_bytes(p, code, self.tables, self.maps(code))
        (self.root("A") / "m17link").mkdir()
        (self.root("A") / "m17link/M17Link-FP2_codec.bin").write_bytes(self.fp2)

    @staticmethod
    def git(rf, what):
        return subprocess.run(["git", "-C", str(rf), "show", what], capture_output=True, check=True).stdout.replace(b"\r\n", b"\n")

    def maps(self, code):
        maps = json.loads(json.dumps(self.tool.codecmap.load_maps()), object_pairs_hook=dict)
        for m in maps.values():
            m["code"]["sha256"] = self.new.get(m["code"].get("sha256"), m["code"].get("sha256"))
        return maps

    def app(self, kind):
        """a made-up application of the maker's: its first word, version text, and random bytes where the codec is"""
        text = {"nrf-049": "DM32.01.01.049 NRF build", "nrfb-050": "DM32.NRFB.01.050 program flash"}[kind]
        p = next(p for p in self.tool.PROFILES.values() if p["name"] == text)
        app = bytearray(b"\x2c\x11\x01\xc0" + self.r.randbytes(873708 - 4))
        app[0x400:0x400 + len(KINDS[kind]["text"]) + 1] = KINDS[kind]["text"] + b"\0"
        code = bytearray(struct.pack("<2I", *CODEC_SIG) + self.r.randbytes(p["code"][1] - 8))
        m = next(m for m in self.tool.codecmap.load_maps().values() if m["code"].get("sha256") == p["code_sha256"])
        for x in m["self_refs"] + m["island_ptrs"]:
            struct.pack_into("<I", code, x["off"], x.get("value", x.get("target")))
        for key, data in (("code", code), ("tables", self.tables)):
            at = p[key][0] - 0x0300C000
            app[at:at + len(data)] = data
        self.new[p["code_sha256"]], self.new[p["tables_sha256"]] = sha(bytes(code)), sha(self.tables)
        return bytes(app)

    def substitute(self):
        for p in self.kit.rglob("*"):
            if p.suffix in (".py", ".json"):
                b = p.read_bytes()
                for old, new in self.new.items():
                    b = b.replace(old.encode(), new.encode())
                p.write_bytes(b)
        self.seal()

    def seal(self):
        s = self.kit / "SHA256SUMS.txt"
        s.write_text("".join(f"{sha(p.read_bytes())}  {p.relative_to(self.kit).as_posix()}\n" for p in sorted(self.kit.rglob("*"))
                             if p.is_file() and p != s and p.relative_to(self.kit).parts[0] != "work" and "__pycache__" not in p.parts), encoding="utf-8", newline="\n")

    def use(self, n):
        self.kit = self.kits[n]

    def root(self, name):
        return self.out / {"A": "dm32", "B": "dm32-b"}[name]

    def radio(self, name, kind, boot, app, rf):
        d, k = self.root(name), dict(KINDS[kind], **RADIO_B if (name, kind) == ("B", "nrf-049") else {})
        page = bytes.fromhex("00400047FFFFFFFF") + self.r.randbytes(0xFF7) + b"\x02"
        q = b"\xff" * k["cal"] + page + b"\xff" * (DATA - k["cal"] - 4096)
        q = q[:0x700000] + self.r.randbytes(0x2000) + q[0x702000:]      # something of the owner's
        for n, b in {"SIMULATED_RADIO.txt": b"a made-up radio of tools/fp3-kit/simulate.py\n", "on_cable/progmem.bin": boot + app + b"\xff" * (PROGMEM - APP - len(app)), "on_cable/q128.bin": q,
                     "on_cable/chips.json": json.dumps({"progmem": "c84014", "q128": k["chip"]}).encode(), "RadioFoundry/stub/stubtool.py": self.sim_tool,
                     "RadioFoundry-m17/stub/stubtool.py": self.pinned, "DM32-Trunking/tools/dm32-stubtool.py": FRONT.encode(),
                     "DM32-Trunking/hardware/install-kit/Restore-Dm32Stock.ps1": b"# stand-in\n"}.items():
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_bytes(b)
        for top, commit in (("RadioFoundry", "a8941a69a2bf0f6846bae4a0739b6e55ff9772f4"), ("RadioFoundry-m17", "56417e3ea1660122d5911e94bd4f761efbc46b74")):
            z = subprocess.run(["git", "-C", str(rf), "archive", "--format=zip", commit, "stub", "tools/rfoundry/rfoundry", "boards/dm32"], capture_output=True)
            assert z.returncode == 0, z.stderr.decode()
            with zipfile.ZipFile(__import__("io").BytesIO(z.stdout)) as f:
                for i in f.infolist():
                    if not i.is_dir() and i.filename != "stub/stubtool.py":
                        f.extract(i, d / top)

    # ---- acting on it
    def run(self, cmd, name=None, *more, stdin=""):
        args = [sys.executable, "-X", "utf8", str(self.kit / "fp3_kit.py"), cmd]
        if name:
            args += ["--radio", name, "--root", str(self.root(name)), "--other-root", str(self.root("B" if name == "A" else "A"))]
        p = subprocess.run(args + [str(x) for x in more], input=stdin.encode(), capture_output=True)
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace").replace("\r\n", "\n")

    def read(self, name, what, *more):
        return self.run("read", name, "--what", what, "--port", "COM9", "--run", *more, stdin=f"READ {name}\n")

    def write(self, name, image):
        """the install or restore command itself, on the simulated radio"""
        r = self.root(name)
        p = subprocess.run([sys.executable, "-X", "utf8", str(r / "DM32-Trunking/tools/dm32-stubtool.py"), "--upstream", str(r / "RadioFoundry"), "COM9", "--board", "dm32",
                            "--slow-cable", "--baud", "off", "--write-app", str(image)], capture_output=True)
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")

    def flash(self, name, mem="progmem"):
        return self.root(name) / "on_cable" / (mem + ".bin")

    def put(self, name, image):
        """set up a state: this image over what the radio holds, without a tool"""
        p = self.flash(name)
        b, end = p.read_bytes(), APP + -(-len(image) // 4096) * 4096
        p.write_bytes(b[:APP] + image + b"\xff" * (end - APP - len(image)) + b[end:])

    def merged(self, name):
        rel = json.loads((self.kit / "BUILD_MANIFEST.json").read_text(encoding="utf-8"))["release"]
        return self.root(name) / "fp3" / rel["merged"].replace("{radio}", name)


def procedure(w, say=print, radios="BA"):
    """Both radios from the first read to the way back. Returns the number of steps without the expected result."""
    bad = 0

    def step(title, want, rc_out, code=0):
        nonlocal bad
        rc, out = rc_out
        last = ([x for x in out.splitlines() if x.startswith("RESULT") and "release files only" not in x] or [out.strip()[-300:]])[-1]
        ok = rc == code and want in out
        bad += not ok
        say(f"[{'PASS' if ok else 'FAIL'}] {title}: {last} ({out.count('[PASS]')} checks)")
        if not ok:
            say(out)
        return ok
    sim = "SIMULATION PASS"
    step("kit", "KIT PASS", w.run("verify"))
    step("application image", "APP PASS", w.run("app"))
    for n in "AB":                          # radio A's backup is an old one, from before FP2 went on
        for what in ("read1", "read2"):
            step(f"radio {n}: {what}", "READ DONE", w.read(n, what))
        if n == "A":
            for what in ("read1", "read2"):
                (w.root(n) / "backup" / what / "read.json").unlink()
            step("radio A: identify", "IDENTIFIED", w.run("identify", n))
            w.put("A", w.fp2)
    ok = step("radio B: identify", "IDENTIFIED", w.run("identify", "B"))
    if w.kinds["B"] == "nrfb-050":          # known to RadioFoundry, not approved for FP3: everything but the install
        step("radio B: prepare", sim, w.run("prepare", "B"))
        step("radio B: rehearse", sim, w.run("rehearse", "B"))
        step("radio B: ready is refused", "FP3 is NOT approved for DM32.NRFB.01.050", w.run("ready", "B"), 1)
        return bad
    if not ok:
        return bad
    for n in radios:
        step(f"radio {n}: prepare", sim, w.run("prepare", n))
        step(f"radio {n}: rehearse", sim, w.run("rehearse", n))
        step(f"radio {n}: ready", sim, w.run("ready", n))
        full = ["--data-flash"] if n == "B" else []
        step(f"radio {n}: read now", "READ DONE", w.read(n, "now", *full))
        step(f"radio {n}: connected", sim, w.run("connected", n))
        step(f"radio {n}: SIMULATED install", "verified by CRC", w.write(n, w.merged(n)))
        step(f"radio {n}: read after", "READ DONE", w.read(n, "after", *full))
        step(f"radio {n}: read-back check", sim, w.run("readback", n))
        if len(w.kits) > 1:                 # the other firmware kind over this one, and back to this one
            first = w.merged(n)
            w.use(1)
            step(f"radio {n}, other kind: prepare", sim, w.run("prepare", n))
            step(f"radio {n}, other kind: read now", "READ DONE", w.read(n, "now"))
            step(f"radio {n}, other kind: connected knows what it holds", f"exactly {first.name}: the way back to it is ready", w.run("connected", n))
            step(f"radio {n}, other kind: SIMULATED install", "verified by CRC", w.write(n, w.merged(n)))
            step(f"radio {n}, other kind: read after", "READ DONE", w.read(n, "after"))
            step(f"radio {n}, other kind: read-back check", sim, w.run("readback", n))
            step(f"radio {n}: SIMULATED return to the first kind (R4)", "verified by CRC", w.write(n, first))
            step(f"radio {n}: read", "READ DONE", w.read(n, "restored"))
            step(f"radio {n}: the first kind is back", sim, w.run("restored", n, "--to", "fp3", "--file", first))
            w.use(0)
        if n == "A":
            step("radio A: SIMULATED return to FP2 (R2)", "verified by CRC", w.write(n, w.root(n) / "m17link/M17Link-FP2_codec.bin"))
            step("radio A: read", "READ DONE", w.read(n, "restored"))
            step("radio A: FP2 is back", sim, w.run("restored", n, "--to", "previous"))
        step(f"radio {n}: SIMULATED return to stock (R1)", "verified by CRC", w.write(n, w.root(n) / "fw/app_from_dump.bin"))
        step(f"radio {n}: read", "READ DONE", w.read(n, "restored"))
        step(f"radio {n}: stock is back", sim, w.run("restored", n))
    return bad


def backup_only(w, say=print):
    """The radio backup kit: radio B from the first read to its identity, with no firmware anywhere. Radio A's old backup is there already."""
    bad = 0

    def step(title, want, rc_out, code=0):
        nonlocal bad
        ok = rc_out[0] == code and want in rc_out[1] and "--write-app" not in rc_out[1]
        bad += not ok
        say(f"[{'PASS' if ok else 'FAIL'}] {title}: {want}" + ("" if ok else "\n" + rc_out[1]))
    for what in ("read1", "read2"):
        assert w.read("A", what)[0] == 0
    step("kit", "KIT PASS - it holds no firmware", w.run("verify"))
    for what in ("read1", "read2"):
        step(f"radio B: {what}", "READ DONE", w.read("B", what))
    step("radio B: backup", "BACKUP PASS - radio B. It says nothing", w.run("backup", "B"))
    copy = w.out / "another disk"
    __import__("shutil").copytree(w.root("B") / "backup", copy)
    step("radio B: the copy", "BACKUP PASS - radio B, and its copy", w.run("backup", "B", "--copy", copy))
    step("radio B: identify", {"nrf-049": "DM32.NRF.01.049", "nrfb-050": "NOT ACCEPTED for FP3 yet"}[w.kinds["B"]], w.run("identify", "B"))
    if w.kinds["B"] == "nrf-049":
        step("radio B: prerequisites", "PREREQUISITES PASS - radio B, DM32.NRF.01.049, calibration at 0x0A7000", w.run("prereq", "B"))
    for cmd in ("prepare", "ready", "connected"):
        step(f"{cmd} is refused", "it holds no firmware", w.run(cmd, "B"), 1)
    step("a read for an install is refused", "it holds no firmware", w.read("B", "now"), 1)
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kit")
    ap.add_argument("out")
    ap.add_argument("--rf-repo", required=True)
    ap.add_argument("--radio-b", choices=sorted(KINDS), default="nrf-049", help="what the new radio turns out to be")
    ap.add_argument("--second", help="kit of the other firmware kind: installed over the first one, and back")
    ap.add_argument("--radios", choices=("BA", "B", "A"), default="BA")
    a = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="backslashreplace")
    w = World(a.kit, a.out, a.rf_repo, a.radio_b, a.second)
    n = backup_only(w) if (w.kit / "NO_FIRMWARE.txt").exists() else procedure(w, radios=a.radios)
    print(f"\n{'FAILED: %d step(s)' % n if n else 'every step as expected'} (SIMULATION, SYNTHETIC files; no radio)")
    sys.exit(n != 0)
