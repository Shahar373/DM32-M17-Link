#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""DRAFT, not approved for use: see README.md. The host's half of the check of the cable (HW-G2) that Session 8 described.

The cable's transmit line (TXD) is also the radio's PTT line. The radio is the instrument: with TX inhibit on, a line held low makes it say
no: its lamp flashes red and green for 0.6 s, however short the press was, and nothing is sent. The words on the
screen stand only while the line is low, so they are not the sign to watch (S8-83). A tone comes with it only if "TX denied tone" is on. Leave that setting as it is: changing it writes the channel data (S8-85). This program opens and closes the port the three ways our software does, and once, as the positive control, holds
TXD low for 200 ms. It sends no byte to the radio and reads none. It cannot see the lamp: a person watches, films and answers. Windows only.

    py -3.12 line_check.py --port COM4 --radio A
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

LOW_S = 0.2
TIMES = 20
SIGN = "What did the radio do"
SIGNS = """The two signs, on the lamp, not on the screen. A tone may come with a press; without a tone the lamp counts:
  press   the lamp flashes red and green for about half a second, or one short tone. Once is enough
  stuck   the lamp changes red and green WITHOUT END: the line has been low since power-on
  none    neither"""
PROMISES = (
    ("dummy load", "The antenna is off and a dummy load above the radio's highest power is on. Type 'dummy load': "),
    ("inhibit on", "TX inhibit is on and seen on the radio's screen. Type 'inhibit on': "),
    ("lamp filmed", "The camera films the radio's LAMP and records sound. No setting is changed for this check, the tone neither. Type 'lamp filmed': "),
    ("approved", "The owner approved this check, today, for this radio. Type 'approved': "),
)


class Stop(Exception):
    pass


def ways(serial, port):
    """how our programs open the port: (name, function)"""
    def low():                                              # the SDK and the gateway
        s = serial.Serial(None, 115200, timeout=0, rtscts=False, dsrdtr=False)
        s.dtr = False
        s.rts = False
        s.port = port
        s.open()
        return s
    return (("SDK, Studio, gateway: DTR and RTS low before the port opens", low),
            ("flasher: pyserial's default, both raised", lambda: serial.Serial(port, 115200, timeout=0.1)),
            ("debug tool: pyserial's default by URL, both raised", lambda: serial.serial_for_url(port, 115200, timeout=0.02)))


def sign(ask):
    while True:
        a = ask(SIGN + "? (press/stuck/none): ").strip().lower()
        if a in ("press", "stuck", "none"):
            return a


def run(a, serial, ask=input, say=print, sleep=time.sleep):
    rec = {"radio": a.radio, "port": a.port, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": [], "verdict": "NOT FINISHED",
           "note": "the opening states are what the computer commanded, not what the plug did; the radio's lamp, with the tone if it is on, is the only measurement"}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"line-{a.radio}-{time.strftime('%Y%m%d-%H%M%S')}.json"

    def save():
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")

    def quiet(name):
        """a step in which nothing may happen"""
        got = sign(ask)
        rec["steps"].append({"step": name, "sign": got, "as_wanted": got == "none"})
        if got != "none":
            rec["verdict"] = "FAIL"
        save()

    def control(name, otherwise):
        """a step in which the press has to be seen: without it nothing can be judged"""
        got = sign(ask)
        rec["steps"].append({"step": name, "sign": got, "as_wanted": got == "press"})
        if got != "press":
            rec["verdict"] = "FAIL" if rec["verdict"] == "FAIL" else "CANNOT JUDGE"
        save()
        if got != "press":
            raise Stop(otherwise)

    say("The port is not open yet. Film the radio's lamp, with sound, from here to the end.\n" + SIGNS)
    for word, question in PROMISES:
        if ask(question).strip().lower() != word:
            raise Stop("not confirmed; the port was not opened")
    ask("Control 1. Cable NOT in the radio. Press PTT once, then press Enter. ")
    control("control by hand", "no refusal from the PTT key: TX inhibit does not work as thought, or the sign cannot be seen. Do not connect the cable")
    rec["tone_heard_in_control_by_hand"] = ask("Was there a tone too? (yes/no) ").strip().lower() == "yes"
    save()
    ask("Switch the radio off, put the cable in the radio, leave its USB end out. Switch the radio on, wait 10 s, press Enter. ")
    quiet("radio on, cable without power")
    ask("Put the USB end in, wait 10 s, press Enter. ")
    quiet("USB plugged in")
    three = ways(serial, a.port)
    s = three[0][1]()
    try:
        sleep(1)
        s.break_condition = True                            # TXD low: what a pressed PTT looks like
        try:
            sleep(LOW_S)
        finally:
            s.break_condition = False
        sleep(1)
    finally:
        s.close()
    control("control by cable: TXD low for 200 ms", "the control by cable showed no press: 'nothing happened' would prove nothing. This check cannot judge this cable")
    for name, open_port in three:
        say(f"\n{name}: {TIMES} times. Watch the lamp.")
        for _ in range(TIMES):
            s = open_port()
            sleep(0.3)
            s.close()
            sleep(0.3)
        quiet(f"{name}, {TIMES} times")
    s = three[0][1]()
    try:
        ask("The port is open. Switch the radio off and on, wait for its home screen, press Enter. ")
        quiet("radio switched on with the port open")
    finally:
        s.close()
    ask("Pull the USB end out and put it back, 5 times, 3 s apart. Press Enter. ")
    quiet("USB pulled and put back, 5 times")
    ask("Open the maker's CPS, let it connect and READ the radio, close it. Write nothing. Press Enter. ")
    quiet("the maker's CPS connects and reads")
    ask("Let the PC sleep with everything connected, wake it after a minute. Press Enter. ")
    quiet("PC asleep and awake")
    if rec["verdict"] != "FAIL":
        rec["verdict"] = "RESTART MISSING"
    save()
    say(f"\n{rec['verdict']}. Last step: restart the PC with everything connected and watch the lamp all the time. Then:\n"
        f"  py -3.12 line_check.py --radio {a.radio} --after-restart \"{path}\"")
    return 1 if rec["verdict"] == "FAIL" else 2


def after_restart(a, ask=input, say=print):
    """opens no port"""
    path = Path(a.after_restart)
    rec = json.loads(path.read_text(encoding="utf-8"))
    if rec["radio"] != a.radio or rec["verdict"] != "RESTART MISSING":
        raise Stop(f"this report is for radio {rec['radio']} and says {rec['verdict']}")
    say(SIGNS)
    got = sign(ask)
    rec["steps"].append({"step": "PC restarted", "sign": got, "as_wanted": got == "none"})
    rec["verdict"] = "PASS" if got == "none" else "FAIL"
    path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    say(f"{rec['verdict']}, for this cable, this PC and this radio, with TX inhibit on. Not for the gateway. A flash that nobody caused, in any later step, stops the work.")
    return 0 if got == "none" else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--radio", required=True, choices=("A", "B"))
    ap.add_argument("--out", default="line-check")
    ap.add_argument("--after-restart", metavar="REPORT", help="the last question, after the PC was restarted. Opens no port")
    a = ap.parse_args(argv)
    try:
        if os.name != "nt":
            raise Stop("for the owner's Windows computer only: on Linux another program could hold the same port")
        if a.after_restart:
            return after_restart(a)
        if not a.port:
            raise Stop("--port is needed")
        import serial
        return run(a, serial)
    except Stop as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
