#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""ST-02 (step 1.5 of docs/fp3/TWO_RADIO_PLAN.md): is the modem SRAM left alone? For the operator's computer (Windows PowerShell 5.1, Python 3.12).

    py -3.12 st02.py --port COM4 --merged C:\\dm32-b\\fp3\\M17Link-FP3-TRX-5ea1b0d-MERGED-RADIO-B.bin
    py -3.12 st02.py --port COM4 --merged FILE --parts m17_3200_rx,m17_1600_rx
    py -3.12 st02.py --report                      the verdict from every session so far (no radio)

It talks to the radio through RadioFoundry's own debug tool (checked by SHA-256). It WRITES TO THE RADIO'S RAM, in two ranges that the firmware
does not use, and nothing else: no flash, no data flash, no setting, no key, no PTT. It restarts the radio once (part soft_reset). Nothing here
asks the radio to transmit. You operate the radio yourself; the program waits, then reads and compares.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

DEBUG_TOOL_SHA256 = "c2bab677cd07274370f7209a083f0123731b9f4fb9599ffe895e273c8a1913f0"     # tools/rfoundry_debug.py at 56417e3e, LF
APP_BASE = 0x0300C000
# The two ranges below are right for this application only (the accepted image of 5ea1b0d): no other is run
APP_BYTES = 764152
APP_SHA256 = "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be"
FREE = ((0x18003E38, 0x18004F90), (0x18007B50, 0x18007EF0))     # c: unused by codec, firmware and crash log
CODEC = (0x18000EA8, 0x18003E38)                                # b: the codec's tables (the vendor's: only their hash is kept)
SECTOR = (0x180057A8, 0x180067A8)                               # d: the sector buffer of every settings and codeplug write
MINUTES = 10

# name: (counts for the plan, needs, what the operator does)
PARTS = {
    "idle":           (True,  "nothing",   "Leave the radio on the home screen. Touch nothing."),
    "hd_selftest":    (True,  "nothing",   "M17 menu -> HD modes -> the HD self-test. Run it ten times."),
    "hd_live_listen": (False, "nothing",   "M17 menu -> HD modes: select HD LIVE and listen. There is no signal: this is not reception."),
    "hd_data_listen": (False, "nothing",   "M17 menu -> HD modes: select HD DATA and listen. There is no signal: this is not reception."),
    "soft_reset":     (True,  "nothing",   "Nothing. The program restarts the radio and reads the pattern again."),
    "fm_rx":          (True,  "a signal",  "Receive an FM transmission that is already on the air. Do not transmit."),
    "dmr_rx":         (True,  "a signal",  "Receive DMR voice that is already on the air. Do not transmit."),
    "m17_3200_rx":    (True,  "an M17 transmitter (its own approval)", "Receive standard M17, Codec 2 3200."),
    "m17_1600_rx":    (True,  "an M17 transmitter (its own approval)", "Receive standard M17, Codec 2 1600."),
    "hd_live_rx":     (True,  "a second HD transmitter (its own approval)", "Receive HD LIVE."),
    "hd_data_rx":     (True,  "a second HD transmitter (its own approval)", "Receive HD DATA."),
    "after_tx":       (False, "the transmit stage's approval", "Step h: the ten minutes of transmission that stage 2 or 3 approved, then stop."),
}
NOW = ["idle", "hd_selftest", "hd_live_listen", "hd_data_listen", "soft_reset"]
M17_PARTS = ("m17_3200_rx", "m17_1600_rx")


class Stop(Exception):
    pass


def debug_tool(rf):
    path = Path(rf) / "tools" / "rfoundry_debug.py"
    if not path.is_file():
        raise Stop(f"{path} is not there: --rf is the folder of RadioFoundry at 56417e3e")
    got = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if got != DEBUG_TOOL_SHA256:
        raise Stop(f"{path} is not the checked version (SHA-256 {got})")
    spec = importlib.util.spec_from_file_location("rfoundry_debug", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Ram:
    """the only memory access of this program. A write outside FREE cannot be asked for"""

    def __init__(self, link):
        self.link = link

    def read(self, lo, hi):
        out = bytearray()
        for n, addr in enumerate(range(lo, hi, 64)):
            if n % 32 == 0:
                self.link.mem_arm()         # a read outside the radio's read windows needs the key; it lasts a minute
            words = self.link.mem_read(addr, 4, min(64, hi - addr) // 4)
            out += b"".join(w.to_bytes(4, "little") for w in words)
        return bytes(out)

    def fill(self):
        for lo, hi in FREE:
            for n, addr in enumerate(range(lo, hi, 4)):
                if n % 128 == 0:
                    self.link.mem_arm()
                self.link.mem_write(addr, pattern(addr))
        self.link.mem_disarm()


def pattern(addr):
    return ~addr & 0xFFFFFFFF


def expected(lo, hi):
    return b"".join(pattern(a).to_bytes(4, "little") for a in range(lo, hi, 4))


def first_change(lo, was, now):
    i = next(i for i, (a, b) in enumerate(zip(was, now)) if a != b)
    return f"0x{lo + i:08X}: {was[i]:02X} became {now[i]:02X}; {sum(a != b for a, b in zip(was, now))} bytes differ"


def identify(link, merged, say):
    v = link.version()
    if "DEBUGLINK" not in v.get("features", ""):
        raise Stop("the radio's firmware does not report the debug link")
    image = Path(merged).read_bytes()
    if "-MERGED-RADIO-" not in Path(merged).name or len(image) < APP_BYTES:
        raise Stop("--merged is the merged file that was flashed (M17Link-FP3-...-MERGED-RADIO-B.bin)")
    if hashlib.sha256(image[:APP_BYTES]).hexdigest() != APP_SHA256:
        raise Stop(f"{Path(merged).name} does not hold the application this program was made for ({APP_SHA256[:8]}...). Nothing was written to the radio")
    say(f"Comparing the radio's program flash with {Path(merged).name} (one or two minutes)...")
    for off in range(0, len(image), 1000):
        piece = image[off:off + 1000]
        if link.read_mem(APP_BASE + off, len(piece)) != piece:
            raise Stop(f"the radio does not run this file: they differ near byte {off}. Nothing was written to the radio")
    say("The radio runs this file.")
    return {"git": v.get("git"), "codec": v.get("codec"), "merged_sha256": hashlib.sha256(image).hexdigest()}


class Session:
    def __init__(self, link, reopen, ask, say, sleep, clock, minutes):
        self.link, self.reopen, self.ask, self.say, self.sleep, self.clock, self.minutes = link, reopen, ask, say, sleep, clock, minutes
        self.ram = Ram(link)

    def uptime(self):
        return int(self.link.version()["uptime_ms"]) / 1000

    def mark(self):
        self.seen = (self.uptime(), self.clock())

    def same_power_cycle(self):
        up, now = self.seen
        return abs((self.uptime() - up) - (self.clock() - now)) < 5 + (self.clock() - now) / 50

    def baseline(self):
        self.say("Reading the codec's tables, then filling the two free ranges with the pattern...")
        self.codec = self.ram.read(*CODEC)
        self.ram.fill()
        for lo, hi in FREE:
            now = self.ram.read(lo, hi)
            if now != expected(lo, hi):
                raise Stop(f"the pattern did not read back: {first_change(lo, expected(lo, hi), now)}")
        self.sector = self.ram.read(*SECTOR)
        self.mark()

    def compare(self):
        """the changes since the baseline: (byte in c or d: stop) and (byte in b: noted)"""
        stop, note = [], []
        for name, lo, hi, was in [("free range", lo, hi, expected(lo, hi)) for lo, hi in FREE] + [("sector buffer", *SECTOR, self.sector)]:
            now = self.ram.read(lo, hi)
            if now != was:
                stop.append(f"{name}: {first_change(lo, was, now)}")
        now = self.ram.read(*CODEC)
        if now != self.codec:
            note.append(f"codec tables: {first_change(CODEC[0], self.codec, now)}")
        return stop, note

    def frames(self):
        try:
            return int(self.link.view(["m17"]).get("m17v.rx_frames", "0"))
        except Exception:
            return None

    def part(self, name):
        _, needs, what = PARTS[name]
        self.say(f"\n== {name} (needs: {needs})\n   {what}")
        if name == "soft_reset":
            chip = self.link.chip()
            self.link.reboot(0, chip["token"])
            self.link.close()
            self.sleep(8)
            self.link = self.reopen()
            self.ram = Ram(self.link)
            # only c: the codec's tables are copied again and the sector buffer starts empty
            stop = [f"free range after the restart: {first_change(lo, expected(lo, hi), got)}"
                    for lo, hi in FREE for got in [self.ram.read(lo, hi)] if got != expected(lo, hi)]
            return ("FAIL" if stop else "PASS"), stop
        answer = self.ask(f"Press Enter to start the {self.minutes} minutes, or type skip: ").strip().lower()
        if answer == "skip":
            return "NOT RUN", ["skipped by the operator"]
        before = self.frames()
        self.sleep(self.minutes * 60)
        if not self.same_power_cycle():
            raise Stop("the radio restarted during the session (or the clocks disagree): the pattern means nothing now. Start again")
        stop, note = self.compare()
        self.mark()
        if stop:
            return "FAIL", stop + note
        if name in M17_PARTS:
            after = self.frames()
            if before is None or after is None or after <= before:
                return "NOT RUN", ["the radio decoded no M17 voice frame: nothing was received"] + note
        elif PARTS[name][1] != "nothing":
            if self.ask("Did the radio really receive or send it the whole time? Type yes: ").strip().lower() != "yes":
                return "NOT RUN", ["the operator did not confirm the activity"] + note
        if self.minutes < MINUTES:
            return "SHORT", [f"ran {self.minutes} minutes, the plan asks for {MINUTES}"] + note
        return "PASS", note


def verdict(folder):
    best = {}
    order = ["NOT RUN", "SHORT", "PASS", "FAIL"]
    for f in sorted(Path(folder).glob("st02-*.json")):
        for name, (res, _) in json.loads(f.read_text(encoding="utf-8"))["parts"].items():
            if order.index(res) >= order.index(best.get(name, "NOT RUN")):
                best[name] = res
        if json.loads(f.read_text(encoding="utf-8")).get("failed"):
            best["session"] = "FAIL"
    missing = [n for n, p in PARTS.items() if p[0] and best.get(n) != "PASS"]
    word = "FAIL" if "FAIL" in best.values() else "PARTIAL" if missing else "PASS"
    return word, best, missing


def show(folder, say):
    word, best, missing = verdict(folder)
    say("")
    for name, p in PARTS.items():
        say(f"  {name:15s} {best.get(name, 'NOT RUN'):8s} {'' if p[0] else '(extra)'}")
    if word == "FAIL":
        say("\nST-02: FAIL. Stop: no more setting or CPS writes on this radio. Keep the folder and send the newest report.")
    elif word == "PARTIAL":
        say("\nST-02: PARTIAL, not passed. Still needed: " + ", ".join(missing))
    else:
        say("\nST-02: PASS without transmission. Step h (after transmission) belongs to the approved transmit stages.")
    return 0 if word == "PASS" else 2 if word == "PARTIAL" else 1


def run(a, open_link=None, ask=input, say=print, sleep=time.sleep, clock=time.monotonic):
    if a.report:
        return show(a.out, say)
    parts = a.parts.split(",") if a.parts else NOW
    bad = [p for p in parts if p not in PARTS]
    if bad:
        raise Stop("unknown part: " + ", ".join(bad) + ". Known: " + ", ".join(PARTS))
    if not a.port or not a.merged:
        raise Stop("--port and --merged are needed")
    if open_link is None:
        tool = debug_tool(a.rf)
        open_link = lambda: tool.DebugLink(a.port)
    say("Radio B, dummy load on, battery full, TX inhibit ON (check it before you go on). This writes to the radio's RAM and restarts it once (soft_reset). It asks for no transmission.")
    say("Change no setting and no channel and write nothing with the CPS during the whole session.")
    if ask("Type ST02 to start: ").strip() != "ST02":
        raise Stop("not confirmed; nothing was done")
    link = open_link()
    s = Session(link, open_link, ask, say, sleep, clock, a.minutes)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rec = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "port": a.port, "parts": {}, "failed": False}
    path = out / f"st02-{time.strftime('%Y%m%d-%H%M%S')}-{len(list(out.glob('st02-*.json'))):02d}.json"

    def save():
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    try:
        rec["radio"] = identify(link, a.merged, say)
        s.baseline()
        # the restart wipes the baseline, so it is always the last part of a session
        for name in sorted(parts, key=lambda p: p == "soft_reset"):
            res, why = s.part(name)
            rec["parts"][name] = [res, why]
            save()
            say(f"   {name}: {res}" + "".join("\n     " + w for w in why))
            if res == "FAIL":
                rec["failed"] = True
                save()
                break
    finally:
        try:
            s.link.mem_disarm()
            s.link.close()
        except Exception:
            pass
        say("\nNow switch the radio off and on: the pattern stays in its RAM over a restart.")
    say(f"\nReport: {path}")
    return show(out, say)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--merged")
    ap.add_argument("--rf", default=r"C:\dm32-b\RadioFoundry-m17")
    ap.add_argument("--out", default=r"C:\dm32-b\fp3\st02")
    ap.add_argument("--parts", help="comma separated; default: " + ",".join(NOW))
    ap.add_argument("--minutes", type=int, default=MINUTES)
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    try:
        return run(a)
    except Stop as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1
    except Exception as e:     # the debug tool's own errors: no answer, a refusal
        print(f"STOP: {type(e).__name__}: {e}\nNothing is judged. Switch the radio off and on before the next session.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
