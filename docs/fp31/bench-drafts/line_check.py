#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""DRAFT, not approved for use: see README.md. The host's half of the check of the cable (HW-G2) that Session 8 described.

The cable's transmit line (TXD) is also the radio's PTT line. The radio is the instrument: with TX inhibit on, a line held low shows a refusal on
its screen and nothing is sent. This program opens and closes the port the three ways our software does, and once, as the positive control, holds
TXD low for 200 ms. It sends no byte to the radio and reads none. It cannot see the screen: a person watches, and answers.

    py -3.12 line_check.py --port COM4 --radio A
"""
import argparse
import json
import sys
import time
from pathlib import Path

LOW_S = 0.2
TIMES = 20
REFUSAL = "Did the radio show a refusal"
PROMISES = (
    ("dummy load", "The antenna is off and a dummy load above the radio's highest power is on. Type 'dummy load': "),
    ("inhibit on", "TX inhibit is on and seen on the radio's screen. Type 'inhibit on': "),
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


def yes_no(ask, question):
    while True:
        a = ask(question + "? (yes/no): ").strip().lower()
        if a in ("yes", "no"):
            return a == "yes"


def run(a, serial, ask=input, say=print, sleep=time.sleep):
    rec = {"radio": a.radio, "port": a.port, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": [], "verdict": "NOT FINISHED",
           "note": "the opening states are what the computer commanded, not what the plug did; the radio's screen is the only measurement"}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"line-{a.radio}-{time.strftime('%Y%m%d-%H%M%S')}.json"

    def note(name, refused, good):
        rec["steps"].append({"step": name, "refusal_seen": refused, "as_wanted": refused == good})
        if refused != good:
            rec["verdict"] = "FAIL"
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
        return refused == good

    say("The port is not open yet. Film the radio's screen from here to the end.")
    for word, question in PROMISES:
        if ask(question).strip().lower() != word:
            raise Stop("not confirmed; the port was not opened")
    ask("Control 1. Cable NOT in the radio. Press PTT once, then press Enter. ")
    if not note("control by hand", yes_no(ask, REFUSAL), True):
        raise Stop("no refusal from the PTT key: TX inhibit does not work as thought. Do not connect the cable")
    ask("Switch the radio off, put the cable in the radio, leave its USB end out. Switch the radio on. Then put the USB end in, wait 10 s, press Enter. ")
    note("USB plugged in", yes_no(ask, REFUSAL), False)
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
    if not note("control by cable: TXD low for 200 ms", yes_no(ask, REFUSAL), True):
        raise Stop("the control by cable showed nothing: 'nothing happened' would prove nothing. This check cannot judge this cable")
    for name, open_port in three:
        say(f"\n{name}: {TIMES} times. Watch the screen.")
        for _ in range(TIMES):
            s = open_port()
            sleep(0.3)
            s.close()
            sleep(0.3)
        note(f"{name}, {TIMES} times", yes_no(ask, REFUSAL), False)
    s = three[0][1]()
    try:
        ask("The port is open. Switch the radio off and on, wait for its home screen, press Enter. ")
        note("radio switched on with the port open", yes_no(ask, REFUSAL), False)
    finally:
        s.close()
    ask("Pull the USB end out and put it back, 5 times, 3 s apart. Press Enter. ")
    note("USB pulled and put back, 5 times", yes_no(ask, REFUSAL), False)
    if rec["verdict"] != "FAIL":
        rec["verdict"] = "PASS SO FAR"
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    say(f"\n{rec['verdict']}. Still by hand: restart the PC with everything connected, let it sleep and wake, and watch the screen. One refusal is a fail."
        f"\nThis holds for this cable, this PC and this radio, with TX inhibit on. Report: {path}")
    return 1 if rec["verdict"] == "FAIL" else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--radio", required=True, choices=("A", "B"))
    ap.add_argument("--out", default="line-check")
    a = ap.parse_args(argv)
    try:
        import serial
        return run(a, serial)
    except Stop as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
