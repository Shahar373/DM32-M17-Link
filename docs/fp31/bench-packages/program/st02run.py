# SPDX-License-Identifier: MIT
"""ST-02 by reading, for the owner's Windows computer. Around st02_read.py, which Session 8 reviewed and which is packed unchanged.

    st02run.py demo [good|stray|norestart]    a made-up radio; no serial library
    st02run.py preflight                      this computer and the owner's files; opens no port
    st02run.py real                           after the owner's approval only: idle, hd_selftest, soft_reset
    st02run.py result                         what the reports say so far; opens no port"""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as c

rd = c.load("st02_read", c.ROOT / "program/docs/fp31/bench-drafts/st02_read.py")
RF = c.ROOT / "program" / "RadioFoundry"
REAL, DEMO = c.ROOT / "reports" / "real", c.ROOT / "reports" / "demo"
PARTS = ("idle", "hd_selftest", "soft_reset")
NEEDS = ("the owner's written yes for THIS step, today",
         "the cable's check HW-G2 passed for radio A, with this cable, this PC and this USB socket",
         "a dummy load on the radio's antenna socket, above the radio's highest power",
         "TX inhibit switched on in the radio, and seen on its screen",
         "both memories read twice and equal, after the cable's check. Nothing changed in the radio since",
         "the installed FP3 program's file (b880de69...)",
         "radio A only, with its label, battery full. Radio B is not in the room",
         "a phone that films the radio's lamp: a red and green flash that nobody caused stops the work",
         "Studio, updater, CPS and every other program that uses the cable are closed")


def allowed(t, cmd, p):
    """the requests that ST-02 by reading is made of, and no other"""
    if cmd in (t.VERSION, t.READ_MEM, t.INFO_CHIP):
        return True
    if cmd == t.CHIP_REG:
        return len(p) > 1 and p[0] == t.CHIP_MEM and p[1] in (t.MEM_OP_READ, t.MEM_OP_ARM, t.MEM_OP_DISARM)
    return cmd == t.REBOOT and len(p) == 5 and p[0] == 0         # an ordinary restart


def link_class(tool):
    class ReadingLink(tool.DebugLink):
        """The pinned debug tool can do much more: write, press keys, transmit. Here everything but reading and one restart stops before the port"""

        def _exchange(self, cmd, payload, timeout):
            if not allowed(tool, cmd, bytes(payload)):
                raise c.Stop(f"command 0x{cmd:02X} is not part of this check; it was not sent")
            return super()._exchange(cmd, payload, timeout)
    return ReadingLink


ROWS = "Encoder, Decoder, Voice frames, Data and repeat"
LIMITS = (20, 20, 40, 40)


class SelfTest:
    """st02_read.py sees ten quiet minutes, not whether anybody ran the self-test (S8-88). So the operator is asked right after it"""

    def __init__(self, talk, folder):
        self.talk, self.folder, self.old, self.got = talk, Path(folder), set(Path(folder).glob("st02-read-*.json")), None

    def say(self, text=""):
        self.talk.say(text)
        if text.startswith("   hd_selftest: PASS"):
            self.got = self.questions()

    def questions(self):
        ask = self.talk.ask
        n = ask("\nHow many times did the HD self-test run to its end, so that all four rows showed a result again? A number: ").strip()
        rows = ask(f"In EVERY run, did all four rows show OK ({ROWS})? Type 'all ok', or write what was seen: ").strip()
        ms = ask(f"The highest time of each row in ms, four numbers, in this order: {ROWS}: ").strip()
        times = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", ms)]
        if len(times) != 4:                                 # 3,1 2,4 5,0 6,2
            times = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", ms)]
        runs = int(n) if n.isdecimal() else 0
        seen = "good" if rows.lower() == "all ok" and len(times) == 4 and all(0 < t <= m for t, m in zip(times, LIMITS)) else "not good"
        if runs == 0 and rows.lower() != "all ok":
            seen = "not run"
        return {"runs": runs, "rows": rows, "highest_ms": ms, "limits_ms": LIMITS, "seen": seen, "note": "the operator's words; no program saw the screen"}

    def keep(self):
        for f in set(self.folder.glob("st02-read-*.json")) - self.old:
            r = json.loads(f.read_text(encoding="utf-8"))
            if self.got and "hd_selftest" in r["parts"]:
                f.write_text(json.dumps({**r, "selftest": self.got}, indent=1), encoding="utf-8")


def selftest(folder, radio, image):
    """'good': ten good runs in one session that passed; 'not good': a session in which the radio showed something else; or why it does not count"""
    all_seen = []
    for f in Path(folder).glob("st02-read-*.json"):
        r = json.loads(f.read_text(encoding="utf-8"))
        who = r.get("radio") or {}
        if (who.get("radio"), who.get("image")) == (radio, image) and r["parts"].get("hd_selftest", [""])[0] == "PASS":
            s = r.get("selftest") or {}
            all_seen.append(s.get("seen", "no answer") if s.get("seen") != "good" or s["runs"] >= 10 else f"only {s['runs']} of 10 runs")
    return "not good" if "not good" in all_seen else "good" if "good" in all_seen else all_seen[-1] if all_seen else "not run"


def three(folder, radio, image, talk):
    word, best, _ = rd.verdict(folder, radio, image)
    done = [p for p in PARTS if best.get(p) == "PASS"]
    shown = selftest(folder, radio, image)
    good = word != "FAIL" and len(done) == len(PARTS) and shown == "good"
    if best.get("hd_selftest") == "PASS":
        talk.say(f"\nThe self-test on the radio's screen, by the operator's answers: {shown}." + ("" if shown == "good" else " So hd_selftest does NOT count" + (", and it goes to review." if shown == "not good" else ".")))
    talk.say(f"\nThe three parts without a signal: {'ALL PASS' if good else 'FAIL' if word == 'FAIL' else 'NOT COMPLETE'}. "
             "The parts with a signal are not run here and stay open: PARTIAL above is right.")
    talk.say("This is no approval for an installation." if good else "FAIL stops everything: nothing is installed, nothing is repeated. The report goes to review." if word == "FAIL" else "")
    return 0 if good else 1 if word == "FAIL" else 2


class Sim:
    """A made-up radio behind the pinned debug tool's own frames"""
    IMAGE = bytes(range(256)) * 200

    def __init__(self, tool, kind):
        self.t, self.kind, self.now, self.up, self.out, self.armed, self.stray, self.asked = tool, kind, 0.0, 20.0, bytearray(), False, {}, []

    in_waiting = property(lambda self: len(self.out))

    def sleep(self, s):
        self.now += s
        self.up += s
        if self.kind == "stray" and self.now > 200:
            self.stray = {0x18003F00: 0x5A}

    def read(self, n=1):
        got, self.out = bytes(self.out[:n]), self.out[n:]
        return got

    def close(self):
        pass

    def write(self, f):
        import struct
        t, cmd, p = self.t, f[2], f[6:6 + (f[4] | f[5] << 8)]
        self.asked.append((cmd, bytes(p[:2])))
        ans = b"\x01"
        if cmd == t.VERSION:
            ans = b"\0" + f"features=DEBUGLINK\ngit=simulated\ncodec=049\nuptime_ms={int(self.up * 1000)}\n".encode()
        elif cmd == t.READ_MEM:
            addr, n = struct.unpack("<IH", p)
            ans = b"\0" + struct.pack("<I", addr) + self.IMAGE[addr - rd.st02.APP_BASE:][:n]
        elif cmd == t.INFO_CHIP:
            ans = b"\0" + struct.pack("<IH3IIBBHBB", 0, 0, 0xDE30, 0xDE31, 0xDE32, 0, 0, 0, 0, 0, 0) + bytes([t.CHIP_HRC7000])
        elif cmd == t.REBOOT:
            self.up, ans = self.up if self.kind == "norestart" else 0.0, b"\0"
        elif cmd == t.CHIP_REG and p[1] in (t.MEM_OP_ARM, t.MEM_OP_DISARM):
            self.armed, ans = p[1] == t.MEM_OP_ARM, b"\0"
        elif cmd == t.CHIP_REG and p[1] == t.MEM_OP_READ and self.armed:
            _, _, w, addr, n = struct.unpack("<BBBIB", p)
            ans = b"\0" + bytes(self.stray.get(a, a * 7 & 255) for a in range(addr, addr + w * n))
        self.out += t.frame(cmd | 0x80, f[3], ans)


def demo(kind="good", ask=None, say=None):
    if kind not in ("good", "stray", "norestart"):
        raise c.Stop("the demonstrations are: good, stray, norestart")
    folder = DEMO / f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}"
    talk = c.Talk(folder, "st02-demo", ask, say)
    talk.say("DEMONSTRATION. A made-up radio, no cable, no serial library. No result counts.\nThe two waits of ten minutes pass at once here.\n[DEMO] The made-up radio ran its self-test ten times. All four rows: OK 3.1 ms, OK 2.4 ms, OK 5.0 ms, OK 6.2 ms.")
    tool = rd.st02.debug_tool(RF)
    sim = Sim(tool, kind)
    rd.IMAGES["demo"] = (len(sim.IMAGE), hashlib.sha256(sim.IMAGE).hexdigest())
    image = folder / "made-up-program.dat"
    image.write_bytes(sim.IMAGE)
    a = argparse.Namespace(radio="DEMO", image="demo", report=False, parts=None, port="COM-DEMO", merged=None, app=str(image), rf=str(RF), out=str(folder), minutes=rd.st02.MINUTES)
    own = SelfTest(talk, folder)
    try:
        rd.run(a, open_link=lambda: link_class(tool)(s=sim), ask=talk.ask, say=own.say, sleep=sim.sleep, clock=lambda: sim.now)
    finally:
        own.keep()
    code = three(folder, "DEMO", "demo", talk)
    talk.say("END OF THE DEMONSTRATION.")
    return code


def files(talk, today_only=False):
    """asks for the owner's files; the rows of the table and what was found"""
    rows, got = [], {}
    talk.say("Drop each file or folder on this window, then press Enter. Enter alone: not there yet. The files are only read.\n")
    for key, question, check in (
            ("image", "1. The FP3 program's file (b880de69...), or radio A's own merged file: ", c.check_image),
            ("cable", "2. The report of the cable's check, reports\\real\\line-A-....json: ", c.check_cable_report),
            ("backup", "3. The folder of the fresh backups, with read1 and read2 in it: ", lambda p: c.check_backups(p, got["cable"][1]["finished"] if "cable" in got else None))):
        text = talk.ask(question)
        if not text.strip():
            rows.append((False, f"{key}: not there yet"))
            continue
        path, why = c.tried(c.typed_path, text)
        res, why = c.tried(check, path) if path else (None, why)
        rows.append((res is not None, f"{key}: {why or 'right'}"))
        if res is not None:
            got[key] = (path, res)
    if "backup" in got and "cable" not in got:
        rows[-1] = (False, "backup: whole and equal. Whether it is newer than the cable's check cannot be said without that report")
    return rows, got


def preflight(ask=None, say=None):
    talk = c.Talk(c.ROOT / "reports", "st02-preflight", ask, say)
    talk.say("PREFLIGHT of ST-02 by reading. Opens no port. Can be done now, with everything unplugged.\n")
    computer = c.table(talk, c.this_computer())
    rows, _ = files(talk)
    ok = c.table(talk, rows) and computer
    talk.say("\nWhat no program can check, for the day of the check:")
    for n in NEEDS:
        talk.say("  [ ] " + n)
    talk.say(f"\n{'Computer and files are ready.' if ok else 'NOT ready: see MISSING.'} This is no approval.\nReport: {talk.path}")
    return 0 if ok else 2


def real(ask=None, say=None, cables=c.cables):
    talk = c.Talk(REAL, "st02", ask, say)
    word, best, _ = rd.verdict(REAL, "A", "installed")
    if word == "FAIL":
        raise c.Stop("an earlier session of radio A FAILED. It goes to review first; it is not repeated until it passes")
    if selftest(REAL, "A", "installed") == "not good":
        raise c.Stop("an earlier self-test of radio A showed something else than OK. It goes to review first; it is not repeated until it passes")
    c.approve(talk, "ST-02-READ", NEEDS)
    rows, got = files(talk)
    if not c.table(talk, rows):
        raise c.Stop("something is missing; no port was opened")
    if talk.ask("Was anything changed in the radio since the backup: a channel, a setting, the CPS? Type 'nothing changed': ").strip().lower() != "nothing changed":
        raise c.Stop("then the backup is not fresh; no port was opened")
    port = got["cable"][1]["port"]
    talk.ask("Radio A switched off. Put the cable in the radio, then the USB end in the same USB socket as in the cable's check. Press Enter. ")
    seen = sorted(cables())
    if seen != [port]:
        raise c.Stop(f"the cable's check was made on {port}, Windows shows {', '.join(seen) or 'no cable'}. No port was opened")
    talk.note(f"st02_read.py {c.sha(rd.__file__)}; cable report {got['cable'][1]['sha256']}; backups {got['backup'][1]}")
    c.load_serial()
    tool = rd.st02.debug_tool(RF)
    path, kind = got["image"]
    a = argparse.Namespace(radio="A", image="installed", report=False, parts=None, port=port, merged=str(path) if kind == "merged" else None,
                           app=str(path) if kind == "app" else None, rf=str(RF), out=str(REAL), minutes=rd.st02.MINUTES)
    own = SelfTest(talk, REAL)
    try:
        rd.run(a, open_link=lambda: link_class(tool)(port), ask=talk.ask, say=own.say)
    finally:
        own.keep()
    code = three(REAL, "A", "installed", talk)
    talk.say(f"Take the cable out of the radio. Leave TX inhibit on.\nSend the newest files of {REAL} to the project. Do not publish them: they name the radio's serial number.")
    return code


def result(ask=None, say=None):
    talk = c.Talk(REAL, "st02-result", ask, say)
    rd.show(argparse.Namespace(radio="A", image="installed", out=str(REAL)), talk.say)
    return three(REAL, "A", "installed", talk)


def main(argv=None):
    a = (sys.argv[1:] if argv is None else argv) or ["preflight"]
    todo = {"demo": demo, "preflight": preflight, "real": real, "result": result}
    if a[0] not in todo or len(a) > (2 if a[0] == "demo" else 1):
        raise c.Stop("unknown command: " + " ".join(a))
    return todo[a[0]](*a[1:])


if __name__ == "__main__":
    c.finish(main)
