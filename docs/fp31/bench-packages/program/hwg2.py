# SPDX-License-Identifier: MIT
"""HW-G2, the cable's check, for the owner's Windows computer. Around line_check.py, which Session 8 reviewed and which is packed unchanged.

    hwg2.py demo [good|flash|stuck]     a made-up radio; no serial library
    hwg2.py preflight                   this computer; opens no port
    hwg2.py real                        after the owner's approval only
    hwg2.py after-restart               the last question; opens no port"""
import argparse
import datetime
import json
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as c

lc = c.load("line_check", c.ROOT / "program/docs/fp31/bench-drafts/line_check.py")
REAL, DEMO = c.ROOT / "reports" / "real", c.ROOT / "reports" / "demo"
NEEDS = ("the owner's written yes for THIS step, today",
         "a dummy load on the radio's antenna socket, above the radio's highest power",
         "TX inhibit switched on in the radio, and seen on its screen",
         "radio A only, with its label. Radio B is not in the room",
         "the cable, the USB socket and the PC that will be used later too",
         "a phone that films the radio's lamp, with sound",
         "Studio, updater, CPS and every other program that uses the cable are closed")


def failed(folder, radio):
    """this run's report already says FAIL: the work stops there, not twenty openings later"""
    old = set(Path(folder).glob(f"line-{radio}-*.json"))

    def look(_=None):
        found = sorted(set(Path(folder).glob(f"line-{radio}-*.json")) - old)
        if found and json.loads(found[-1].read_text(encoding="utf-8"))["verdict"] == "FAIL":
            raise c.Stop("a step failed. " + WORK_STOPS)
    return look


WORK_STOPS = "The work stops here. Take the cable out of the radio, leave TX inhibit on, keep the film and the report"
NEXT = "\nEverything so far was as it should be. One step is left: restart the PC with everything connected, watch the lamp all the time, then start AFTER_PC_RESTART.bat."


def ending(talk):
    """line_check.py names the restart after every run, also after a FAIL (S8-87). Here its last words are said by this package"""
    return lambda t="": None if "Last step: restart the PC" in t else talk.say(t)


def verdict_of(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))["verdict"]
    except (OSError, ValueError, KeyError, TypeError):
        return "unreadable"


def earlier(talk):
    """what lies there from radio A's earlier runs. A FAIL is not repeated; an unfinished run has to be explained, and the answer stays"""
    for f in sorted(REAL.glob("line-A-*.json")):
        why = f.with_suffix(".why.txt")
        v = verdict_of(f)
        if v == "FAIL" or c.flash_noted(f):
            raise c.Stop(f"{f.name}: a check of radio A FAILED. It goes to review first; it is not repeated until it passes")
        if v == "PASS" or why.exists():
            continue
        talk.say(f"\nAn earlier run did not come to an end: {f.name}, {v}.")
        flash = talk.ask("Did the lamp flash or change by itself in it, when nothing should happen? (yes/no): ").strip().lower()
        if flash not in ("yes", "no"):
            raise c.Stop("no answer; no port was opened")
        text = talk.ask("Why was it stopped? One sentence: ").strip()
        if not text:
            raise c.Stop("no answer; no port was opened")
        why.write_text(("FLASH: " if flash == "yes" else "no flash: ") + text + "\n", encoding="utf-8")
        if flash == "yes":
            raise c.Stop(f"then that run counts as a FAIL. {WORK_STOPS}")


def guarded(serial, before):
    """the serial library as line_check.py uses it; sending a byte is not possible"""
    def refuse(*_):
        raise c.Stop("this check sends no byte")

    def wrap(make):
        def opener(*a, **k):
            before()
            s = make(*a, **k)
            s.write = refuse
            return s
        return opener
    return types.SimpleNamespace(Serial=wrap(serial.Serial), serial_for_url=wrap(serial.serial_for_url))


class Sim:
    """A made-up radio with TX inhibit on. bad: '' or the thing this cable does wrong"""

    def __init__(self, bad=""):
        self.bad, self.sign = bad, "none"
        sim = self

        class Port:
            def __init__(self, port=None, *a, **k):
                self.__dict__.update(port=port, dtr=True, rts=True)
                if port:
                    self.open()

            def open(self):
                if sim.bad == "flash" and self.dtr and self.rts:
                    sim.sign = "press"

            def close(self):
                pass

            def __setattr__(self, k, v):
                self.__dict__[k] = v
                if k == "break_condition" and v:
                    sim.sign = "press"
        self.serial = types.SimpleNamespace(Serial=Port, serial_for_url=Port)

    def before(self, question):
        if "Press PTT once" in question:
            self.sign = "press"
        if "leave its USB end out" in question and self.bad == "stuck":
            self.sign = "stuck"

    LAMP = {"press": "flashed red and green for half a second", "stuck": "changes red and green WITHOUT END", "none": "did nothing"}


def demo(kind="good", ask=None, say=None):
    if kind not in ("good", "flash", "stuck"):
        raise c.Stop("the demonstrations are: good, flash, stuck")
    folder = DEMO / f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}"
    talk = c.Talk(folder, "hwg2-demo", ask, say)
    talk.say("DEMONSTRATION. A made-up radio, no cable, no serial library. No result counts.\nThe made-up lamp is described in lines that begin with [DEMO]. Answer as you would with the real radio.\n"
             "In the real run you have a dummy load, TX inhibit and a camera. Here, type the words as if you had.")
    sim = Sim("" if kind == "good" else kind)
    stop = failed(folder, "DEMO")

    def before(q):
        stop()
        sim.before(q)
        if lc.SIGN in q:
            talk.say(f"[DEMO] The made-up radio's lamp {sim.LAMP[sim.sign]}.")

    def after(q, answer):
        answer = answer.strip().lower()
        if lc.SIGN in q and answer in sim.LAMP:
            if answer != sim.sign:
                talk.say(f"[DEMO] The lamp's sign was '{sim.sign}', you answered '{answer}'. In the real run the report would now be wrong.")
            sim.sign = "none"
    talk.before, talk.after = before, after
    a = argparse.Namespace(radio="DEMO", port="COM-DEMO", out=str(folder))
    code = lc.run(a, guarded(sim.serial, stop), ask=talk.ask, say=ending(talk), sleep=lambda s: None)
    if code != 2:
        raise c.Stop("FAIL in the last step. " + WORK_STOPS)
    talk.say(NEXT)
    a.after_restart = str(sorted(folder.glob("line-DEMO-*.json"))[-1])
    talk.say("\n[DEMO] Here it goes on at once.")
    code = lc.after_restart(a, ask=talk.ask, say=talk.say)
    talk.say("END OF THE DEMONSTRATION.")
    return code


def preflight():
    talk = c.Talk(c.ROOT / "reports", "hwg2-preflight")
    talk.say("PREFLIGHT of HW-G2. Opens no port. Can be done now, with everything unplugged.\n")
    ok = c.table(talk, c.this_computer())
    talk.say("\nWhat no program can check, for the day of the check:")
    for n in NEEDS:
        talk.say("  [ ] " + n)
    talk.say(f"\n{'This computer is ready.' if ok else 'NOT ready: see MISSING.'} This is no approval.\nReport: {talk.path}")
    return 0 if ok else 2


def pick_port(talk, cables=c.cables):
    talk.ask("Put ONLY the USB end of the cable in the PC. The other end stays free, NOT in the radio. Wait 5 s, press Enter. ")
    got = sorted(cables())
    if len(got) != 1:
        raise c.Stop(f"exactly one CH340 cable has to be there, Windows shows {len(got)}: {', '.join(got) or 'none'}")
    if talk.ask(f"Windows calls it {got[0]}. The port was not opened. Type {got[0]} to use it: ").strip().upper() != got[0].upper():
        raise c.Stop("not confirmed; no port was opened")
    talk.ask("Take the USB end out again. Use the same USB socket every time from now on. Press Enter. ")
    if got[0] in cables():
        raise c.Stop(f"{got[0]} is still there: another cable than the one in your hand")
    return got[0]


def real(ask=None, say=None):
    talk = c.Talk(REAL, "hwg2", ask, say)
    c.approve(talk, "HW-G2", NEEDS)
    earlier(talk)
    port = pick_port(talk)
    talk.note("line_check.py " + c.sha(lc.__file__))
    serial = c.load_serial()
    stop = failed(REAL, "A")
    talk.before = stop
    a = argparse.Namespace(radio="A", port=port, out=str(REAL))
    code = lc.run(a, guarded(serial, stop), ask=talk.ask, say=ending(talk))
    if code != 2:
        raise c.Stop("FAIL in the last step. " + WORK_STOPS)
    talk.say(NEXT)
    return code


def after_restart(ask=None, say=None):
    talk = c.Talk(REAL, "hwg2-restart", ask, say)
    found = sorted(REAL.glob("line-A-*.json"))
    if not found:
        raise c.Stop("there is no report of a check yet")
    if any(verdict_of(f) == "FAIL" or c.flash_noted(f) for f in found):
        raise c.Stop(f"a check of radio A FAILED, or its lamp flashed by itself. {WORK_STOPS}")
    if c.seconds_since_start() > time.time() - found[-1].stat().st_mtime:
        raise c.Stop("this PC was not restarted since the check. Use Restart, not Shut down")
    code = lc.after_restart(argparse.Namespace(radio="A", after_restart=str(found[-1])), ask=talk.ask, say=talk.say)
    rec = json.loads(found[-1].read_text(encoding="utf-8"))
    rec["finished"] = datetime.datetime.now(datetime.timezone.utc).strftime(c.STAMP)       # a backup that counts was started after this
    found[-1].write_text(json.dumps(rec, indent=1), encoding="utf-8")
    talk.say(f"Report: {found[-1]}\nSend the whole folder to the project before any other step, unfinished reports too. Do not publish it.")
    return code


def main(argv=None):
    a = (sys.argv[1:] if argv is None else argv) or ["preflight"]
    todo = {"demo": demo, "preflight": preflight, "real": real, "after-restart": after_restart}
    if a[0] not in todo or len(a) > (2 if a[0] == "demo" else 1):
        raise c.Stop("unknown command: " + " ".join(a))
    return todo[a[0]](*a[1:])


if __name__ == "__main__":
    c.finish(main)
