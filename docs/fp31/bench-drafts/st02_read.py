#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""DRAFT, not approved for use: see README.md. ST-02 without a single write: is the modem SRAM left alone? (S8-81)

tools/fp3-kit/st02/st02.py writes a pattern, and the firmware refuses every write from the cable. This version takes a copy right after power-on,
reads again several times during each part, and compares. What it cannot see: a write of the value that was there already, and a value that was
changed and put back between two readings. The report says how much of each range is zero, because there a write of zero is not seen.

    py -3.12 st02_read.py --radio A --image installed --port COM4 --merged FILE-MERGED-RADIO-A.bin --rf FOLDER-OF-RADIOFOUNDRY
    py -3.12 st02_read.py --radio A --image installed --report
"""
import argparse
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("st02", HERE.parents[2] / "tools/fp3-kit/st02/st02.py")
st02 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st02)              # its ranges, its parts, the check of the debug tool and of the running image
Stop = st02.Stop

IMAGES = {"installed": (764152, "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be"),
          "engineering": (714160, "94be9319e5532a4fb8fbaf59fac1957b36eb023aeea3e217d8b1ac54268041b2")}
CODEC_BUILD = "049"
FRESH_S = 180                               # the first copy has to be close to power-on
READINGS = 5                                # during each part
# name, from, to, does a change stop the session
RANGES = (("free range 1", *st02.FREE[0], True), ("free range 2", *st02.FREE[1], True), ("sector buffer", *st02.SECTOR, True),
          ("settings buffer", 0x180055A8, 0x180056A8, False), ("codec tables", *st02.CODEC, False))
PARTS = {k: v for k, v in st02.PARTS.items() if k not in ("hd_live_listen", "hd_data_listen")}
PARTS["hd_selftest"] = (True, "nothing", "M17 menu -> HD modes -> the HD self-test. Run it ten times. Select NO other mode and change nothing there: storing a\n"
                        "   choice goes through the sector buffer and would look like a stray write.")
SECTOR_ONLY = "only the sector buffer changed: a setting that was stored looks the same. Stop the work and send the report to the review. Do not repeat it until it passes"
NOW = ["idle", "hd_selftest", "soft_reset"]


class Ram:
    """The only memory access of this program. It has no way to write"""

    def __init__(self, link):
        self.link = link

    def read(self, lo, hi):
        out = bytearray()
        for n, addr in enumerate(range(lo, hi, 64)):
            if n % 32 == 0:
                self.link.mem_arm()         # a key for a minute; the radio asks for it for reads here too. It changes no memory
            out += b"".join(w.to_bytes(4, "little") for w in self.link.mem_read(addr, 4, min(64, hi - addr) // 4))
        return bytes(out)

    def copy(self):
        got = {name: self.read(lo, hi) for name, lo, hi, _ in RANGES}
        self.link.mem_disarm()
        return got


def compare(was, now):
    stop, note = [], []
    for name, lo, _, hard in RANGES:
        if was[name] != now[name]:
            (stop if hard else note).append(f"{name}: {st02.first_change(lo, was[name], now[name])}")
    return stop, note


def identify(link, a, say):
    size, digest = IMAGES[a.image]
    if a.app:
        who = {**bare(link, a.app, size, digest, say), "codec_bytes": "NOT compared: --app holds the application only"}
    else:
        who = merged(link, a, size, digest, say)
    if str(who.get("codec")) != CODEC_BUILD:
        raise Stop(f"the codec is {who.get('codec')}, not {CODEC_BUILD}: the ranges are not known to be right")
    uid = "-".join(f"{w:08X}" for w in link.chip()["uid"])
    if uid.replace("-", "").strip("0F") == "":
        raise Stop("the radio gives no serial number: the report could not say which radio it is")
    return {**who, "uid": uid, "radio": a.radio, "image": a.image}


def bare(link, path, size, digest, say):
    image = Path(path).read_bytes()
    if len(image) != size or hashlib.sha256(image).hexdigest() != digest:
        raise Stop(f"{Path(path).name} is not the application {digest[:8]}...")
    say("Comparing the radio's application with the file (one or two minutes)...")
    for off in range(0, size, 1000):
        piece = image[off:off + 1000]
        if link.read_mem(st02.APP_BASE + off, len(piece)) != piece:
            raise Stop(f"the radio does not run this file: they differ near byte {off}")
    v = link.version()
    return {"git": v.get("git"), "codec": v.get("codec"), "app_sha256": digest}


def merged(link, a, size, digest, say):
    if f"-MERGED-RADIO-{a.radio}" not in Path(a.merged).name:
        raise Stop(f"--merged has to be radio {a.radio}'s own merged file")
    st02.APP_BYTES, st02.APP_SHA256 = size, digest
    return {**st02.identify(link, a.merged, say), "codec_bytes": "compared"}


def verdict(folder, radio, image):
    best, uids, order = {}, set(), ["NOT RUN", "SHORT", "PASS", "FAIL"]
    for f in sorted(Path(folder).glob("st02-read-*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        who = r.get("radio") or {}
        if (who.get("radio"), who.get("image")) != (radio, image):
            continue                        # another radio's result, or another image's, proves nothing here
        uids.add(who["uid"])
        for name, (res, _) in r["parts"].items():
            if order.index(res) >= order.index(best.get(name, "NOT RUN")):
                best[name] = res
    if len(uids) > 1:
        raise Stop(f"reports from {len(uids)} different radios are marked {radio}: sort them out first")
    missing = [n for n, p in PARTS.items() if p[0] and best.get(n) != "PASS"]
    return ("FAIL" if "FAIL" in best.values() else "PARTIAL" if missing else "PASS"), best, missing


def show(a, say):
    word, best, missing = verdict(a.out, a.radio, a.image)
    say("")
    for name in PARTS:
        say(f"  {name:15s} {best.get(name, 'NOT RUN')}")
    say(f"\nST-02 by reading, radio {a.radio}, {a.image}: {word}" + (", not passed. Still needed: " + ", ".join(missing) if word == "PARTIAL" else ""))
    return {"PASS": 0, "FAIL": 1, "PARTIAL": 2}[word]


def part(name, link, reopen, was, a, ask, say, sleep, clock):
    """(result, reasons, link, the copy to go on from)"""
    _, needs, what = PARTS[name]
    say(f"\n== {name} (needs: {needs})\n   {what}")
    if name == "soft_reset":
        link.reboot(0, link.chip()["token"])
        link.close()
        before = clock()
        sleep(8)
        link = reopen()
        up = int(link.version()["uptime_ms"]) / 1000
        if up > clock() - before + 3:
            return "NOT RUN", [f"the radio did not restart: it has been on for {up:.0f} s"], link, was
        now = Ram(link).copy()
        # the codec's tables are copied again and the buffers start empty: only the free ranges are judged
        stop = [w for w in compare(was, now)[0] if w.startswith("free range")]
        return ("FAIL" if stop else "PASS"), stop, link, now
    if ask(f"Press Enter to start the {a.minutes} minutes, or type skip: ").strip().lower() == "skip":
        return "NOT RUN", ["skipped by the operator"], link, was
    notes, up, t = [], int(link.version()["uptime_ms"]) / 1000, clock()

    def frames():
        try:
            return int(link.view(["m17"]).get("m17v.rx_frames", "0"))
        except Exception:
            return None
    before = frames()
    for n in range(READINGS):
        sleep(a.minutes * 60 / READINGS)
        gone = clock() - t
        if abs(int(link.version()["uptime_ms"]) / 1000 - up - gone) > 5 + gone / 50:
            raise Stop("the radio restarted during the session: the copy means nothing now. Start again")
        now = Ram(link).copy()
        stop, note = compare(was, now)
        notes += [f"reading {n + 1}: {w}" for w in note]
        if stop:
            only = [SECTOR_ONLY] if all(w.startswith("sector") for w in stop) else []
            return "FAIL", [f"reading {n + 1}: {w}" for w in stop] + only + notes, link, now
        was = {**was, **{r[0]: now[r[0]] for r in RANGES if not r[3]}}
    if name in st02.M17_PARTS:
        after = frames()
        if before is None or after is None or after <= before:
            return "NOT RUN", ["the radio decoded no M17 voice frame: nothing was received"] + notes, link, was
    elif needs != "nothing" and ask("Did the radio really receive or send it the whole time? Type yes: ").strip().lower() != "yes":
        return "NOT RUN", ["the operator did not confirm the activity"] + notes, link, was
    if a.minutes < st02.MINUTES:
        return "SHORT", [f"ran {a.minutes} minutes, the plan asks for {st02.MINUTES}"] + notes, link, was
    return "PASS", notes, link, was


def run(a, open_link=None, ask=input, say=print, sleep=time.sleep, clock=time.monotonic):
    if a.report:
        return show(a, say)
    parts = a.parts.split(",") if a.parts else NOW
    bad = [p for p in parts if p not in PARTS]
    if bad:
        raise Stop("unknown part: " + ", ".join(bad) + ". Known: " + ", ".join(PARTS))
    if not a.port or bool(a.merged) == bool(a.app):
        raise Stop("--port and one of --merged and --app are needed")
    if open_link is None:
        tool = st02.debug_tool(a.rf)
        open_link = lambda: tool.DebugLink(a.port)
    say(f"Radio {a.radio}, dummy load on, battery full, TX inhibit ON. This reads the radio's memory and writes none of it. It restarts the radio once (soft_reset).")
    say("Change no setting and no channel and write nothing with the CPS during the whole session.")
    if ask("Switch the radio off and on now. When its home screen shows, type ST02: ").strip() != "ST02":
        raise Stop("not confirmed; nothing was done")
    link = open_link()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rec = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "method": "read and compare", "limit": "a write between power-on and the first copy is not seen", "radio": None, "parts": {}}
    path = out / f"st02-read-{a.radio}-{time.strftime('%Y%m%d-%H%M%S')}-{len(list(out.glob('st02-read-*.json'))):02d}.json"

    def save():
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    try:
        if int(link.version()["uptime_ms"]) > FRESH_S * 1000:
            raise Stop(f"the radio has been on for more than {FRESH_S // 60} minutes: what happened before the first copy would be missed")
        was = Ram(link).copy()              # first the copy, then the minutes of comparing the program flash
        rec["radio"] = identify(link, a, say)
        rec["zero_percent"] = {n: round(100 * was[n].count(0) / len(was[n])) for n, *_ in RANGES}
        rec["copy_sha256"] = {n: hashlib.sha256(was[n]).hexdigest() for n, *_ in RANGES}
        say("Share of zero bytes, where a write of zero is not seen: " + ", ".join(f"{n} {p} %" for n, p in rec["zero_percent"].items()))
        stop, _ = compare(was, Ram(link).copy())
        if stop:
            rec["parts"]["idle"] = ["FAIL", ["while the image was being checked: " + w for w in stop]]
            save()
            return show(a, say)
        for name in sorted(parts, key=lambda p: p == "soft_reset"):
            res, why, link, was = part(name, link, open_link, was, a, ask, say, sleep, clock)
            rec["parts"][name] = [res, why]
            save()
            say(f"   {name}: {res}" + "".join("\n     " + w for w in why))
            if res == "FAIL":
                break
    finally:
        try:
            link.mem_disarm()
            link.close()
        except Exception:
            pass
    say(f"\nReport: {path}")
    return show(a, say)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--radio", required=True, choices=("A", "B"))
    ap.add_argument("--image", required=True, choices=sorted(IMAGES))
    ap.add_argument("--port")
    ap.add_argument("--merged")
    ap.add_argument("--app", help="the bare application instead (engineering has no merged file). The codec's bytes are then not compared, only its number")
    ap.add_argument("--rf", default="RadioFoundry-m17")
    ap.add_argument("--out", default="st02-read")
    ap.add_argument("--parts", help="comma separated; default: " + ",".join(NOW))
    ap.add_argument("--minutes", type=int, default=st02.MINUTES)
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    try:
        return run(a)
    except Stop as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"STOP: {type(e).__name__}: {e}\nNothing is judged.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
