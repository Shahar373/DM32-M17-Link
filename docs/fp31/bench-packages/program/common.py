# SPDX-License-Identifier: MIT
"""Shared by the two bench packages: what stands between the owner's double-click and the two reviewed programs.

Nothing here opens a serial port. The names of ports come from the Windows registry. The serial library lies in its own folder
and is added to the search path by load_serial() alone, which only a real run calls, after approve()."""
import datetime
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

STAMP = "%Y-%m-%dT%H:%M:%S.%fZ"
DEVICE = re.compile(r"\s*(COM[0-9\u00b9\u00b2\u00b3]+|LPT[0-9\u00b9\u00b2\u00b3]+|CON|PRN|AUX|NUL|CONIN\$|CONOUT\$)\s*([.:].*)?$", re.I)
ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
RECOVERY = (764152, "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be")
PROGMEM, DATAFLASH, APP_AT = 1 << 20, 1 << 24, 0xC000
CAL_A, CAL_B, CAL_HEAD = 0x0B3000, 0x0A7000, bytes.fromhex("00400047ffffffff")
CABLE_STEPS = ["control by hand", "radio on, cable without power", "USB plugged in", "control by cable: TXD low for 200 ms",
               "SDK, Studio, gateway: DTR and RTS low before the port opens, 20 times", "flasher: pyserial's default, both raised, 20 times",
               "debug tool: pyserial's default by URL, both raised, 20 times", "radio switched on with the port open",
               "USB pulled and put back, 5 times", "the maker's CPS connects and reads", "PC asleep and awake", "PC restarted"]


class Stop(Exception):
    pass


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def package_problems(root=None):
    root = Path(root or ROOT)
    listed, bad = set(), []
    try:
        lines = (root / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ["SHA256SUMS.txt is missing"]
    for line in lines:
        want, _, name = line.partition("  ")
        listed.add(name)
        p = root / name
        if not p.is_file():
            bad.append(f"missing: {name}")
        elif sha(p) != want:
            bad.append(f"changed: {name}")
    for p in root.rglob("*"):
        n = p.relative_to(root).as_posix()
        if p.is_file() and n not in listed and n != "SHA256SUMS.txt" and not n.startswith("reports/"):
            bad.append(f"not in the list: {n}")
    return bad if listed else ["SHA256SUMS.txt is empty"]


class Talk:
    """The conversation on the screen, and a copy of it in a text file. before() is called before every question, after() with its answer"""

    def __init__(self, folder, name, ask=None, say=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        self._ask, self._say, self.before, self.after = ask or input, say or print, None, None

    def note(self, text):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {text}\n")

    def say(self, text=""):
        self._say(text)
        self.note(text)

    def ask(self, question):
        if self.before:
            self.before(question)
        answer = self._ask(question)
        self.note(f"{question}>> {answer}")
        if self.after:
            self.after(question, answer)
        return answer


# ── what Windows knows about the cable, without opening it ──
def cables(root=None, ports=r"HARDWARE\DEVICEMAP\SERIALCOMM", usb=r"SYSTEM\CurrentControlSet\Enum\USB"):
    """{COM name} of every CH340 that is plugged in now. Reads the registry (other places: tests)"""
    if not WINDOWS:
        return set()
    import winreg as w
    root = root or w.HKEY_LOCAL_MACHINE

    def names(path, kind):
        """the subkeys or the values of a key; nothing for a key that is not there: a PC that never had such a device"""
        got = []
        try:
            with w.OpenKey(root, path) as k:
                while True:
                    got.append(w.EnumKey(k, len(got)) if kind == "keys" else str(w.EnumValue(k, len(got))[1]))
        except OSError:
            return got
    known = set()
    for dev in names(usb, "keys"):
        if dev.upper().startswith("VID_1A86"):
            for inst in names(rf"{usb}\{dev}", "keys"):
                try:
                    with w.OpenKey(root, rf"{usb}\{dev}\{inst}\Device Parameters") as k:
                        known.add(str(w.QueryValueEx(k, "PortName")[0]))
                except OSError:
                    pass
    return known & set(names(ports, "values"))


def seconds_since_start():
    import ctypes
    f = ctypes.windll.kernel32.GetTickCount64
    f.restype = ctypes.c_ulonglong
    return f() / 1000


# ── files ──
def typed_path(text):
    """a path typed, pasted or dropped on the window. A name that Windows takes for a device is refused before anything looks at it (S8-86)"""
    t = text.strip().strip('"').strip()
    parts = re.split(r"[\\/]", t)
    if re.match(r"[\\/]{2}[.?]([\\/]|$)|[\\/]\?\?[\\/]", t) or any(DEVICE.match(re.sub(r"^\s*[A-Za-z]:", "", p)) for p in parts):
        raise Stop("that is the name of a port or device, not of a file. It was not opened")
    return Path(t)


def when(text):
    """the kit's own time stamp, UTC"""
    return datetime.datetime.strptime(text, STAMP).replace(tzinfo=datetime.timezone.utc).timestamp()


def check_image(path):
    """'app' or 'merged'"""
    size, want = RECOVERY
    p = Path(path)
    if not p.is_file():
        raise Stop(f"no such file: {p}")
    with open(p, "rb") as f:
        head = f.read(size)
    if len(head) != size or hashlib.sha256(head).hexdigest() != want:
        raise Stop(f"{p.name} is not the installed FP3 program ({want[:8]}...)")
    if p.stat().st_size == size:
        return "app"
    if "-MERGED-RADIO-A" not in p.name:
        raise Stop(f"{p.name} holds the program and more, but is not radio A's own merged file")
    return "merged"


def flash_noted(report):
    """the owner said that the lamp flashed by itself in this run: it is a FAIL, whatever its verdict says (S8-91)"""
    why = Path(report).with_suffix(".why.txt")
    return why.exists() and not why.read_text(encoding="utf-8", errors="replace").startswith("no flash: ")


def check_cable_report(path):
    """radio A's finished, good HW-G2 report"""
    p = Path(path)
    try:
        r = json.loads(p.read_text(encoding="utf-8"))
        steps = [s["step"] for s in r["steps"]]
        good = all(s["as_wanted"] is True for s in r["steps"])
        head = (r["radio"], r["verdict"], r["port"], r["started"])
        good = good and r["finished"] is not None
        end = when(r["finished"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Stop(f"{p.name} is not a report of the cable's check ({type(e).__name__})")
    if head[:2] != ("A", "PASS") or steps != CABLE_STEPS or not good:
        raise Stop(f"the cable's report is for radio {head[0]} and says {head[1]}, {len(steps)} of {len(CABLE_STEPS)} steps: a full PASS for radio A is needed")
    for q in {p, *p.parent.glob("line-A-*.json")}:                # an old PASS beside something newer that is no PASS (S8-89)
        try:
            o = json.loads(q.read_text(encoding="utf-8"))
            other = (o["verdict"], o["started"])
        except (OSError, ValueError, KeyError, TypeError):
            other = ("unreadable", "9")
        if flash_noted(q):
            raise Stop(f"{q.name} has a note that the lamp flashed by itself. That is a FAIL and goes to review first")
        if other[0] == "FAIL" or (other[0] != "PASS" and other[1] > head[3]):
            raise Stop(f"beside this report lies {q.name}: {other[0]}. Both go to review first")
    return {"port": head[2], "finished": end, "sha256": sha(p)}


def read_record(d, what):
    """the FP3 kit's read.json of one read: (start, end), when it is about these files and radio A"""
    try:
        r = json.loads((d / what / "read.json").read_text(encoding="utf-8"))
        times, same = (when(r["started"]), when(r["finished"])), (r["radio"], r["what"]) == ("A", what)
        same = same and all(sha(d / what / n) == r["sha256"][n] for n in ("progmem.bin", "q128.bin"))
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Stop(f"backup: {what} has no right read.json ({type(e).__name__}). Make both reads with the FP3 kit")
    if not same:
        raise Stop(f"backup: the read.json in {what} is about another read, radio or file: a copied read is not a second read")
    return times


def check_backups(folder, after=None):
    """<folder>/read1 and read2 with progmem.bin, q128.bin and read.json, as the FP3 kit writes them"""
    d = Path(folder)
    d = d / "backup" if not (d / "read1").is_dir() and (d / "backup").is_dir() else d
    got = {}
    for name, size in (("progmem.bin", PROGMEM), ("q128.bin", DATAFLASH)):
        two = [d / "read1" / name, d / "read2" / name]
        for p in two:
            if not p.is_file():
                raise Stop(f"backup: {p} is missing")
            if p.stat().st_size != size:
                raise Stop(f"backup: {p} has {p.stat().st_size} bytes, not {size}")
        if os.path.samefile(*two):
            raise Stop(f"backup: the two files of {name} are one file")
        got[name] = sha(two[0])
        if sha(two[1]) != got[name]:
            raise Stop(f"backup: the two reads of {name} differ")
    one, two = read_record(d, "read1"), read_record(d, "read2")
    if two[0] < one[1]:
        raise Stop("backup: read2 did not start after read1 had ended: these are not two reads")
    if after and one[0] < after:
        raise Stop("backup: it is older than the cable's check. A fresh backup is needed")
    image = (d / "read1/progmem.bin").read_bytes()[APP_AT:APP_AT + RECOVERY[0]]
    if hashlib.sha256(image).hexdigest() != RECOVERY[1]:
        raise Stop("backup: the program in it is not the expected FP3 program")
    q = (d / "read1/q128.bin").read_bytes()
    pages = [a for a in range(0x1000, 0xC9000, 4096) if q[a + 4095] == 2]
    if pages != [CAL_A] or q[CAL_A:CAL_A + 8] != CAL_HEAD:
        raise Stop("backup: the calibration page is " + ("where radio B has it: this is not radio A" if pages == [CAL_B] else "not where radio A has it"))
    return got


# ── before a real run ──
def approve(talk, gate, needs, today=None):
    """raises Stop unless the package is whole and the owner typed the whole approval, today"""
    if not WINDOWS:
        raise Stop("for the owner's Windows computer only")
    bad = package_problems()
    if bad:
        raise Stop("this package is not whole, nothing is run: " + "; ".join(bad[:3]))
    talk.say(f"REAL RUN of {gate} on RADIO A (SHAHAR-1). Not a demonstration.\nThis package does not hold an approval. If the owner did not approve THIS step in writing, close this window.\n\nNeeded now:")
    for n in needs:
        talk.say("  - " + n)
    phrase = f"I APPROVE {gate} RADIO A {today or time.strftime('%Y-%m-%d')}"
    if talk.ask(f"\nTo go on, type exactly: {phrase}\n> ").strip() != phrase:
        raise Stop("no approval; no port was opened")


def load_serial():
    if "serial" not in sys.modules:
        sys.path.insert(0, str(ROOT / "program" / "serial-library"))
    import serial
    return serial


def table(talk, rows):
    """rows: (ok True/False/None, text). True when nothing is missing"""
    for ok, text in rows:
        talk.say(f"  [{'OK' if ok else 'info' if ok is None else 'MISSING'}] {text}")
    return all(ok is not False for ok, _ in rows)


def this_computer():
    bad = package_problems()
    rows = [(not bad, "the package is whole" if not bad else "the package: " + "; ".join(bad[:5])),
            (WINDOWS and sys.getwindowsversion().major >= 10, "Windows 10 or 11"),
            ("serial" not in sys.modules and not any("serial-library" in p for p in sys.path), "no serial library is loaded: this check cannot open a port")]
    seen = cables()
    rows.append((None, "CH340 cable plugged in now: " + (", ".join(sorted(seen)) or "none. Right for now: nothing is to be connected yet")))
    return rows


def tried(check, *args):
    try:
        return check(*args), None
    except (Stop, OSError) as e:
        return None, str(e)


def finish(main):
    try:
        code = main()
    except (Stop, KeyboardInterrupt) as e:
        print(f"\nSTOP: {e or 'stopped by the operator'}")
        code = 1
    except Exception as e:
        if type(e).__name__ != "Stop":
            print(f"\nSTOP: {type(e).__name__}: {e}\nNothing is judged.")
        else:
            print(f"\nSTOP: {e}")
        code = 1
    sys.exit(code)

