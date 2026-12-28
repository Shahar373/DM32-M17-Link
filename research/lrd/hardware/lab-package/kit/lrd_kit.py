#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""LRD laboratory kit for ONE DM-32UV: receive-only image, and the way back. Started without a command it only shows where things stand.

Nothing is written when it starts. A command that touches a radio opens the port named with --port, once, after a typed phrase.

  no radio:   status | verify | practice | bind --radio A [--earlier DIR] --copy DIR | rehearse | ready
  reads:      backup --radio A --pass 1|2 --port COM4
  WRITES:     install --radio A --port COM4        recover --radio A --port COM4 [--to own|fp31] [--copy DIR]
  image runs: first-boot --port COM4 | capture DIR --port COM4 [--hz N] [--mode quiet|window|continuous] [--seconds N] [--baud N] [--afc-off]
"""
import argparse
import contextlib
import json
import os
import shutil
import signal
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import flash as F  # noqa: E402
from flash import Stop  # noqa: E402

OK, REFUSED, USAGE, UNKNOWN, BAD = 0, 1, 2, 3, 4
FREE = 60 << 20                                  # two backups, the copy's list, the journal
MARKS = (b"lrd-rx-only", b"LRD LAB - RX ONLY")   # in the laboratory image, in no other


QUIET = []                                       # while a simulation runs: its lines, which must not be taken for orders


def say(t=""):
    if QUIET:
        QUIET[-1].append(t)
    else:
        print(t, flush=True)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def put(path, data):
    """Whole file or nothing."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(data if isinstance(data, bytes) else (json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".part", path)


def get(path):
    with open(path, "rb") as f:
        return f.read()


class Kit:
    """The files of the package, checked, and the owner's work folder. sim: a SimRadio instead of a port; only then are the gates skipped."""

    def __init__(self, root=HERE, work=None, ask=input, sim=None, lab=None):
        self.root, self.ask, self.sim, self.writing = root, ask, sim, False      # writing: from the first erase until "done" is on the disk
        self.work = work or os.environ.get("LRD_WORK") or os.path.join(os.path.dirname(root), "lrd-lab-work")
        m = lambda n: F.load_json(os.path.join(root, "manifests", n + "_MANIFEST.json"))   # noqa: E731
        self.lab, self.rec = lab or m("LAB"), m("RECOVERY")
        self.tool = F.Tool(os.path.join(root, "flasher"), F.load_json(os.path.join(root, "manifests", "flasher_pin.json")))

    def path(self, *a):
        return os.path.join(self.work, *a)

    # ---- the package itself
    def problems(self):
        bad, listed = [], {}
        try:
            for ln in get(os.path.join(self.root, "SHA256SUMS")).decode().splitlines():
                h, n = ln.split("  ", 1)
                listed[n] = h
        except (OSError, ValueError):
            return ["SHA256SUMS is missing or damaged"]
        for n, h in listed.items():
            p = os.path.join(self.root, *n.split("/"))
            if not os.path.isfile(p):
                bad.append(f"missing: {n}")
            elif F.sha(get(p)) != h:
                bad.append(f"changed: {n}")
        for d, _, names in os.walk(self.root):
            for n in names:
                rel = os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                if rel not in listed and rel != "SHA256SUMS" and n.lower().endswith(F.CODE + (".bin", ".bat", ".ps1", ".json")):
                    bad.append(f"not of this package: {rel}")
        bad += self.tool.problems()
        if not bad:
            try:
                self.image()
                self.target_note("fp31")
            except Stop as e:
                bad.append(str(e))
        return bad

    def image(self):
        """The laboratory image: the one file of the manifest, and nothing that can be chosen."""
        i = self.lab["image"]
        b = get(os.path.join(self.root, *i["file"].split("/")))
        if F.sha(b) != i["sha256"] or len(b) != i["bytes"] or b[:4] != F.RF_WORD:
            raise Stop("WRONG_IMAGE", "the laboratory image is not the one in LAB_MANIFEST.json")
        if any(m not in b for m in MARKS) or b"DM-32UV\0" not in b or len(b) > F.SLOT - F.APP:
            raise Stop("WRONG_IMAGE", "the file does not carry the laboratory's marks, or is not for the DM-32UV")
        if i["sha256"] in self.rec["refused_sha256"] or i["sha256"] == self.rec["targets"]["fp31"].get("sha256"):
            raise Stop("WRONG_IMAGE", "laboratory and recovery image are the same file")
        return b

    def target_note(self, to):
        """Why a recovery target cannot be used, or None."""
        t = self.rec["targets"][to]
        if t["status"] not in ("OWN_BACKUP", "FROZEN"):
            return f"{to}: {t['status']}. {t['why']}"
        if to == "fp31":
            b = get(os.path.join(self.root, *t["file"].split("/")))
            if F.sha(b) != t["sha256"] or len(b) != t["bytes"] or b[:4] != F.RF_WORD or len(b) > F.SLOT - F.APP:
                raise Stop("WRONG_IMAGE", "the FP3.1 recovery image is not the one in RECOVERY_MANIFEST.json")
            if t["sha256"] in self.rec["refused_sha256"]:
                raise Stop("WRONG_IMAGE", "this FP3.1 image was superseded")
            if any(m in b for m in MARKS):
                raise Stop("WRONG_IMAGE", "the recovery image carries the laboratory's marks")
        return None

    def open_gates(self):
        """What people still have to decide. The owner's word names the radio and the image; it is written when the package is built."""
        out = [f"{k}: {g['status']} - {g['what']}" for k, g in self.lab["gates"].items() if g["status"] != "DONE"]
        a = self.lab["gates"]["owner_flash_approval"]
        if a["status"] == "DONE" and (a.get("image_sha256") != self.lab["image"]["sha256"] or a.get("radio") not in self.lab["radios"]):
            out.append("owner_flash_approval: names another image or no radio")
        return out

    # ---- the owner's records
    def bound(self, label=None, needed=True):
        p = self.path("radio.json")
        if not os.path.isfile(p):
            if needed:
                raise Stop("NOT_BOUND", "no radio is bound yet: two backups, then bind")
            return None
        try:
            b = F.load_json(p)
            b["radio"], b["sha256"]["progmem"], b["sha256"]["q128"], b["copy"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            if not needed:
                return None
            raise Stop("RECORDS_DAMAGED", f"{p} cannot be read ({type(e).__name__})")
        if label and b["radio"] != label:
            raise Stop("WRONG_RADIO", f"this work folder belongs to radio {b['radio']}. The kit serves one radio; {label} is refused")
        return b

    def known(self, label):
        return {**self.lab["radios"][label], "label": label, "program_flash_jedec": self.lab["program_flash_jedec"]}

    def backup(self, d):
        """One backup, checked against its own record -> {"progmem", "q128", "crc", "record"}"""
        out = {"crc": {}}
        try:
            out["record"] = rec = F.load_json(os.path.join(d, "read.json"))
            for m, size in F.SIZE.items():
                b = get(os.path.join(d, m + ".bin"))
                if len(b) != size or F.sha(b) != rec["sha256"][m]:
                    raise Stop("BACKUP_DAMAGED", f"{d}: {m}.bin is not what was read")
                out[m], out["crc"][m] = b, F.crcs(b)
            rec["radio"], rec["ids"], rec["session"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Stop("BACKUP_DAMAGED", f"{d} cannot be used ({type(e).__name__}: {e})")
        return out

    def bound_backup(self, d):
        """The same, and it must be the reading this work folder was bound to."""
        b = self.backup(d)
        if b["record"]["sha256"] != self.bound()["sha256"]:
            raise Stop("BACKUP_NOT_BOUND", f"{d} is another reading than the one that was bound: bind again (with a new, empty --copy folder), then rehearse")
        return b

    def copies(self):
        return [self.path("backup1"), self.path("backup2")] + [os.path.join(self.bound()["copy"], n) for n in ("backup1", "backup2")]

    def any_backup(self, label, folder=None):
        """For the way back: the first of the bound copies that is whole. folder: one more, named by the owner; it need not be the bound reading,
        for the radio itself is compared with its bootloader and calibration before anything is written."""
        b = self.bound(label, needed=not folder)
        why = []
        for fn, d in [(self.bound_backup, d) for d in (self.copies() if b else [])] + [(self.backup, os.path.join(folder, n)) for n in ("backup1", "backup2") if folder]:
            try:
                x = fn(d)
                if x["record"]["radio"] != label:
                    raise Stop("WRONG_RADIO", f"{d} is a backup of radio {x['record']['radio']}")
                if why:
                    say(f"  taking {d}")
                return x
            except Stop as e:
                why.append(e)
                say(f"  not usable: {e}")
        raise Stop("BACKUP_DAMAGED", "none of the copies of the backup can be used. If there is another one: --copy DIR, the folder that holds backup1 and backup2")

    def target(self, to, backup):
        """The recovery image from 0xC000 to the end, with this radio's own codec, and its hash"""
        why = self.target_note(to)
        if why:
            raise Stop("NO_TARGET", why)
        if to == "own":
            img = backup["progmem"][F.APP:]
            if any(m in img for m in MARKS):
                raise Stop("WRONG_IMAGE", "the backup holds the laboratory image: it is no way back")
        else:
            app = get(os.path.join(self.root, *self.rec["targets"]["fp31"]["file"].split("/")))
            img = app + b"\xff" * (F.SLOT - F.APP - len(app)) + backup["progmem"][F.SLOT:]
        return img, F.sha(img)

    def journal(self, event, **kw):
        os.makedirs(self.work, exist_ok=True)
        with open(self.path("journal.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": now(), "event": event, **kw}) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def history(self):
        """Events in order; a line cut short by a power failure is an event of its own."""
        out = []
        if os.path.isfile(self.path("journal.jsonl")):
            for ln in get(self.path("journal.jsonl")).decode("utf-8", "replace").splitlines():
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    out.append({"at": "?", "event": "damaged_line"})
        return out

    def state(self):
        """What the radio holds as far as the records say: own | lab | unknown"""
        s = "own"
        for e in self.history():
            s = {"install_begin": "unknown", "recover_begin": "unknown", "install_done": "lab", "recover_done": "own", "damaged_line": "unknown"}.get(e["event"], s)
        return s

    # ---- one power-on
    @contextlib.contextmanager
    def session(self, port, phrase, what):
        """Ask, take the port, open it, wait for the radio. The port is never opened before the phrase is typed."""
        if not self.sim and os.environ.get("LRD_NO_HARDWARE"):
            raise Stop("NO_HARDWARE", "LRD_NO_HARDWARE is set: real ports stay closed")
        say(f"\n{what}\nPort: {port}. The radio must be OFF now, with the programming cable and a dummy load connected. Nobody touches PTT.")
        if self.ask(f"Type exactly  {phrase}  to go on, anything else to stop: ").strip() != phrase:
            raise Stop("STOPPED", "the phrase was not typed: the port was not opened")
        with contextlib.ExitStack() as st:
            if self.sim:
                p = self.sim.port(port)
            else:
                sys.path.insert(0, os.path.join(self.root, "python"))
                import serial
                from m17link.lease import hold_port
                try:
                    lease = hold_port(port, "diagnostics", "lrd-lab-kit")
                    lease.__enter__()
                    st.push(lease)                                     # enter_context() needs Python 3.11
                    p = self.tool.modules()[0].open_port(serial, port)
                    if os.name == "posix":
                        p.exclusive = True
                except (OSError, RuntimeError, ValueError) as e:       # also DeviceBusy, LockUnavailable, SerialException
                    raise Stop("PORT", f"{port}: {e}")
            st.callback(close, p)
            s = F.Session(self.tool, p, log=lambda t: say("   " + t))
            awake(True)
            try:
                say(">>> Switch the radio ON now.")
                s.start()
                yield s
            finally:
                awake(False)
                say(">>> Switch the radio OFF.")


def close(p):
    """A port that is gone cannot be closed: no reason to lose the result."""
    try:
        p.close()
    except Exception as e:
        say(f"  closing the port: {type(e).__name__}: {e}")


def awake(on):
    """Windows does not go to sleep in the middle."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


@contextlib.contextmanager
def no_break():
    """While flash is being written Ctrl+C only says so."""
    say("WRITING. Do not touch the cable, the radio or this window.")
    try:
        old = signal.signal(signal.SIGINT, lambda *a: say("Not now: the radio is being written."))
    except ValueError:                               # not the main thread
        old = None
    try:
        yield
    finally:
        if old is not None:
            signal.signal(signal.SIGINT, old)


class Bar:
    def __init__(self):
        self.last = -1

    def __call__(self, what, x, n):
        p = 100 * x // n
        if p // 10 != self.last:
            self.last = p // 10
            say(f"   {what}: {p} %")


# ------------------------------------------------------------------ commands that need no radio
def cmd_verify(k, a):
    bad = k.problems()
    for b in bad:
        say("  " + b)
    say(f"PACKAGE {'FAIL' if bad else 'PASS'} - {k.lab['name']}, image sha256 {k.lab['image']['sha256']}")
    if not bad:
        say(f"Recovery to the radio's own firmware: from its backup. To FP3.1: {k.target_note('fp31') or 'ready'}")
    return REFUSED if bad else OK


def cmd_bind(k, a):
    old = k.bound(needed=False)
    if old and old["radio"] != a.radio:
        raise Stop("WRONG_RADIO", f"this work folder belongs to radio {old['radio']}")
    if k.state() != "own":
        raise Stop("REFUSED", "the radio was written since the backup: no new binding now")
    known, one, two = k.known(a.radio), k.backup(k.path("backup1")), k.backup(k.path("backup2"))
    if {one["record"]["radio"], two["record"]["radio"]} != {a.radio}:
        raise Stop("WRONG_RADIO", f"these are not backups of radio {a.radio}")
    for m in F.SIZE:
        if one[m] != two[m]:
            d = [i for i, (x, y) in enumerate(zip(one["crc"][m], two["crc"][m])) if x != y]
            raise Stop("BACKUPS_DIFFER", f"{m} at {F.spans(d)}. Was the radio switched on in between? Make both again")
        if one["record"]["ids"] != {"progmem": known["program_flash_jedec"], "q128": known["data_flash_jedec"]} or two["record"]["ids"] != one["record"]["ids"]:
            raise Stop("WRONG_RADIO", f"the chips {one['record']['ids']} are not those of radio {a.radio}")
    if one["record"]["session"] == two["record"]["session"]:
        raise Stop("BACKUPS_SAME", "both folders come from one reading")
    pm, q = one["progmem"], one["q128"]
    pages, c = F.cal_pages(q), known["calibration_address"]
    if pages != [c] or q[c:c + 8] != F.CAL_HEADER:
        raise Stop("WRONG_RADIO", f"calibration page at {[hex(x) for x in pages]}, radio {a.radio} has it at {c:#x}")
    if any(m in pm for m in MARKS):
        raise Stop("REFUSED", "the backup holds the laboratory image: it is no way back")
    e = k.lab["expected_installed"]
    if pm[F.APP:F.APP + 4] != F.RF_WORD or F.sha(pm[F.APP:F.APP + e["bytes"]]) != e["sha256"]:
        raise Stop("UNEXPECTED_FIRMWARE", f"the radio does not hold {e['name']} ({e['sha256'][:16]}). The package was prepared for that one")
    if k.tool.modules()[1].parse_slot(pm[F.SLOT:]) is None:
        raise Stop("NO_CODEC", "the codec slot does not hold a codec")
    if a.earlier:
        p = [os.path.join(a.earlier, n) for n in ("cal_page.bin", os.path.join("read1", "progmem.bin"))]
        try:
            cal, boot = get(p[0]), get(p[1])[:F.APP]
        except OSError as x:
            raise Stop("EARLIER", f"the earlier backup cannot be read: {x}")
        if cal != q[c:c + F.SECTOR] or boot != pm[:F.APP]:
            raise Stop("WRONG_RADIO", "calibration or bootloader is not the one in the earlier backup of this radio")
    if not a.copy:
        raise Stop("NO_COPY", "--copy DIR is needed: a second copy on another disk")
    dst = os.path.abspath(a.copy)
    if not k.sim and same_disk(dst, k.work):
        raise Stop("NO_COPY", "the copy must be on another disk")
    for n in ("backup1", "backup2"):
        os.makedirs(os.path.join(dst, n), exist_ok=True)
        for f in ("read.json", "progmem.bin", "q128.bin"):
            src, to = k.path(n, f), os.path.join(dst, n, f)
            if os.path.exists(to) and F.sha(get(to)) != F.sha(get(src)):
                raise Stop("NO_COPY", f"{to} exists and is another file: choose an empty folder")
            shutil.copyfile(src, to)
        k.backup(os.path.join(dst, n))
    put(k.path("radio.json"), {
        "radio": a.radio, "bound": now(), "simulation": bool(k.sim), "sha256": one["record"]["sha256"], "calibration_sha256": F.sha(q[c:c + F.SECTOR]),
        "bootloader_sha256": F.sha(pm[:F.APP]), "codec_slot_sha256": F.sha(pm[F.SLOT:]), "installed": e["name"], "compared_with_earlier_backup": bool(a.earlier), "copy": dst})
    say(f"BIND PASS - radio {a.radio}: two equal readings, chips, calibration page, bootloader, codec, {e['name']}; copy checked in {dst}")
    if not a.earlier:
        say("  Not compared with an earlier backup (--earlier). Do it if there is one.")
    return OK


def same_disk(a, b):
    while not os.path.exists(a):
        if os.path.dirname(a) == a:
            raise Stop("NO_COPY", f"{a} is not there: is the disk connected?")
        a = os.path.dirname(a)
    os.makedirs(b, exist_ok=True)
    return os.stat(a).st_dev == os.stat(b).st_dev


def checks(k):
    """[(name, None or what is wrong)]: everything that can be known without the radio"""
    out = []

    def item(name, fn):
        try:
            out.append((name, fn() or None))
        except (Stop, OSError, KeyError, ValueError, TypeError) as e:
            out.append((name, str(e) or type(e).__name__))
    item("package unchanged", lambda: "; ".join(k.problems()[:3]))
    item("Python 3.9 or later", lambda: "" if sys.version_info >= (3, 9) else sys.version)
    item("disk space", lambda: "" if shutil.disk_usage(k.work if os.path.isdir(k.work) else k.root).free > FREE else "under 60 MB free")
    item("one radio bound", lambda: k.bound() and "")
    item("both backups are the ones that were bound", lambda: [k.bound_backup(d) for d in k.copies()[:2]] and "")
    item("both in the second copy too", lambda: [k.bound_backup(d) for d in k.copies()[2:]] and "")
    item("way back to the own firmware", lambda: k.target("own", k.bound_backup(k.path("backup1"))) and "")

    def rehearsed():
        r = F.load_json(k.path("rehearsal.json"))
        same = r["image"] == k.lab["image"]["sha256"] and r["backup"] == k.bound()["sha256"] and r["passed"]
        return "" if same else "for another image or backup"
    item("rehearsed on a simulated radio", rehearsed)
    item("radio holds its own firmware (records)", lambda: "" if k.state() == "own" else f"the records say: {k.state()}")

    def approved():
        r, b = k.lab["gates"]["owner_flash_approval"].get("radio"), k.bound()["radio"]
        return "" if r == b else f"the approval names radio {r}, this folder is radio {b}"
    if not k.sim:
        for g in k.open_gates():
            out.append(("gate", g))
        if not k.open_gates():
            item("approval is for this radio", approved)
    return out


def cmd_ready(k, a):
    bad = 0
    for name, why in checks(k):
        bad += bool(why)
        say(f"  {'OPEN' if why else 'ok  '}  {name}" + (f": {why}" if why else ""))
    say("READY - the owner may start `install`" if not bad else f"NOT READY - {bad} open")
    return REFUSED if bad else OK


def cmd_status(k, a):
    b, bad = k.bound(needed=False), k.problems()
    say(f"{k.lab['name']} - image {k.lab['image']['sha256'][:16]}\nWork folder: {k.work}\nRadio: {b['radio'] if b else 'none bound'}. Records say it holds: {k.state()}")
    for e in k.history()[-5:]:
        say(f"  {e['at']}  {e['event']}")
    s = k.state()
    if bad:
        say("PACKAGE FAIL: " + "; ".join(bad[:3]) + "\nNEXT: unpack the package again; no other command runs.")
        return REFUSED
    if s == "unknown":
        say("NEXT: do not switch the radio on in the normal way. Run `recover`.")
    elif s == "lab":
        say("NEXT: first-boot, capture; at the end `recover`.")
    else:
        for name, why in checks(k):
            if why:
                say(f"NEXT: {name}: {why}")
                break
        else:
            say("NEXT: `install`, when the owner decides to.")
    return OK


# ------------------------------------------------------------------ commands with a radio
def cmd_backup(k, a):
    k.bound(a.radio, needed=False)
    known, d = k.known(a.radio), k.path(f"backup{a.pass_}")
    if os.path.exists(d):
        raise Stop("REFUSED", f"{d} exists. Rename or move it first; a backup is never written over")
    if k.state() != "own":
        raise Stop("REFUSED", "the radio was written since the last backup: this would not be a backup of its own firmware")
    say("Reading only. 17 MB at 115200 baud: up to about 26 minutes, less where the memory is empty.")
    out, bar = {}, Bar()
    with k.session(a.port, f"READ {a.radio}", f"BACKUP {a.pass_} of radio {a.radio}: nothing is written.") as s:
        ids = s.ids()
        if ids != {"progmem": known["program_flash_jedec"], "q128": known["data_flash_jedec"]}:
            raise Stop("WRONG_RADIO", f"chips {ids}: not radio {a.radio}")
        for m in F.SIZE:
            out[m] = s.read(m, lambda x, n, m=m: bar(m, x, n))
    if F.cal_pages(out["q128"]) != [known["calibration_address"]]:
        raise Stop("WRONG_RADIO", f"the calibration page is not where radio {a.radio} has it")
    tmp = d + ".incomplete"
    shutil.rmtree(tmp, ignore_errors=True)
    for m, b in out.items():
        put(os.path.join(tmp, m + ".bin"), b)
    put(os.path.join(tmp, "read.json"), {"radio": a.radio, "at": now(), "session": os.urandom(8).hex(), "ids": ids, "simulation": bool(k.sim),
                                         "sha256": {m: F.sha(b) for m, b in out.items()}})
    os.rename(tmp, d)
    k.backup(d)
    say(f"BACKUP {a.pass_} DONE - {d}\nPrivate: it holds the radio's codec, channels and calibration. Never send or publish it.")
    say("Do not switch the radio on in the normal way before the installation, or its memory changes and the backup is out of date.")
    return OK


def report(diff):
    if diff["q128"]:
        say(f"  data memory differs from the backup in {len(diff['q128'])} sectors: {F.spans(diff['q128'])}")
    if diff["progmem"]:
        say(f"  program memory differs from the backup in {len(diff['progmem'])} sectors: {F.spans(diff['progmem'])}")


def write(k, s, verb, image, want, data_before):
    """Journal, write, and compare the whole radio. want: CRCs of the whole program flash afterwards."""
    s.check(image)
    bar = Bar()
    with no_break():                                 # from before "begin" until after "done": a Ctrl+C never falls between the radio and its record
        k.journal(f"{verb}_begin", image=F.sha(image))
        k.writing = True
        n, kept = s.write_app(image, lambda i, n: bar("writing", i, n))
        have = s.crcs("progmem")
        bad = [i for i, (x, y) in enumerate(zip(have, want)) if x != y]
        data = [i for i, (x, y) in enumerate(zip(s.crcs("q128"), data_before)) if x != y]
        if bad or data:
            k.journal(f"{verb}_mismatch", program=len(bad), data=len(data))
            raise Stop("READBACK", f"after writing, program memory differs at {F.spans(bad) or '-'}, data memory at {F.spans(data) or '-'}", True)
        k.journal(f"{verb}_done", image=F.sha(image), sectors=n)
        k.writing = False
    say(f"  {n} sectors written, {kept} were right already. All 1 MB of program memory as planned, all 16 MB of data memory unchanged.")


def cmd_install(k, a):
    k.bound(a.radio)
    bad = [f"{n}: {w}" for n, w in checks(k) if w]
    if bad:
        for b in bad:
            say("  OPEN  " + b)
        raise Stop("NOT_READY", f"{len(bad)} open: nothing was opened or written")
    img, b, known, bar = k.image(), k.bound_backup(k.path("backup1")), k.known(a.radio), Bar()
    pad = img + b"\xff" * (-len(img) % F.SECTOR)
    want = F.crcs(b["progmem"][:F.APP] + pad + b["progmem"][F.APP + len(pad):])
    with k.session(a.port, f"INSTALL LAB {a.radio} {k.lab['image']['sha256'][:8]}",
                   f"INSTALL the receive-only laboratory image on radio {a.radio}. THIS WRITES THE RADIO.") as s:
        diff = F.examine(s, b, known, bar)
        report(diff)
        if diff["progmem"] or diff["q128"]:
            raise Stop("BACKUP_OUTDATED", "the radio is not exactly as in the backup. Nothing was written. Make both backups again, then bind and rehearse")
        say("  This is the radio of the backup, and it is exactly as it was.")
        write(k, s, "install", img, want, b["crc"]["q128"])
    say("INSTALL PASS. Next: switch off, remove the cable, switch on. The display must show a red strip LRD LAB - RX ONLY. Then `first-boot`.")
    return OK


def cmd_recover(k, a):
    written = ("install_begin", "recover_begin", "damaged_line")
    if not any(e["event"] in written for e in k.history()) and not a.no_install_record:
        k.bound(a.radio)
        raise Stop("REFUSED", "the records show no installation, so there is nothing to undo. If the records were lost: --no-install-record")
    try:
        b = k.any_backup(a.radio, a.copy and os.path.abspath(a.copy))
    except Stop as e:
        if e.code in ("NOT_BOUND", "RECORDS_DAMAGED"):
            raise Stop(e.code, e.text + f". The way back needs only the backup: --copy DIR, the folder that holds backup1 and backup2 ({k.work}, or the second copy)")
        raise
    img, h = k.target(a.to, b)
    want, known, bar = F.crcs(b["progmem"][:F.APP] + img), k.known(a.radio), Bar()
    cal = a.calibration_changed
    with k.session(a.port, f"RESTORE {a.radio} {h[:8]}" + (" CALIBRATION CHANGED" if cal else ""),
                   f"RECOVERY of radio {a.radio} to {k.rec['targets'][a.to]['name']}. THIS WRITES THE RADIO." +
                   (" You say that its calibration page is no longer as in the backup. It stays as it is." if cal else "")) as s:
        diff = F.examine(s, b, known, bar, cal)
        report(diff)
        write(k, s, "recover", img, want, b["now"]["q128"])
        same = not diff["q128"]
    say("RECOVERY PASS - " + ("the whole radio is byte for byte as in the backup." if same and a.to == "own" else
                              "program memory as planned." + ("" if same else " The data memory already differed from the backup before; it was not touched.")))
    say("Now switch off, remove the cable, switch on, and go through the list `after recovery` in the guide.")
    return OK


def lab_tool():
    sys.path[:0] = [os.path.join(HERE, "python"), os.path.join(HERE, "capture", "lab-host")]
    import lrdhost
    return lrdhost


def running(k, a, argv):
    if k.state() != "lab":
        raise Stop("REFUSED", "the records do not say that the laboratory image is installed")
    if os.environ.get("LRD_NO_HARDWARE"):
        raise Stop("NO_HARDWARE", "LRD_NO_HARDWARE is set: real ports stay closed")
    say(f"This opens {a.port} while the radio runs. The line is also PTT: dummy load or receive antenna, and watch the red strip.")
    if k.ask("Type exactly  OPEN  to go on: ").strip() != "OPEN":
        raise Stop("STOPPED", "the port was not opened")
    return lab_tool().main([*argv, "--port", a.port, "--sdk", os.path.join(HERE, "python"), "--owner-approved-hardware"])


def cmd_capture(k, a):
    opt = [x for o in ("hz", "seconds", "baud", "mode") if getattr(a, o) for x in ("--" + o, getattr(a, o))]
    return running(k, a, ["capture", os.path.abspath(a.folder), *opt, *(["--afc-off"] if a.afc_off else [])])


# ------------------------------------------------------------------ simulation
@contextlib.contextmanager
def simulated(k, images, label, work, expected=None):
    """A kit whose radio is made up, and whose typed answers come from here."""
    import simradio as R
    known = k.known(label)
    lab = json.loads(json.dumps(k.lab))
    if expected:
        lab["expected_installed"] = expected
    r = R.SimRadio(k.tool, images, {"progmem": known["program_flash_jedec"], "q128": known["data_flash_jedec"]})
    s = Kit(k.root, work, sim=r, lab=lab)
    s.tool, s.ask = k.tool, lambda q: q.split("  ")[1]      # one loaded tool: the made-up clock stands in it
    QUIET.append([])
    try:
        yield s, r
        QUIET.pop()
    except BaseException:
        lines = QUIET.pop()
        say("\n".join("[SIMULATION] " + x for t in lines[-40:] for x in t.split("\n")))
        raise


def step(k, *argv, want=OK, code=None):
    try:
        got, why = parse(argv).run(k), None
    except Stop as e:
        got, why = result(e), e.code
        say(f"  {e}")
    if got != want or (code and why != code):
        raise Stop("REHEARSAL", f"{' '.join(argv)}: result {got} {why or ''}, wanted {want} {code or ''}")


def exercise(sim, r, label, others):
    """Install and come back, then every way it can be cut short; at the end the radio must be byte for byte what it was."""
    import simradio as R
    start, log = dict(r.images), []

    def back(name):
        r.fault = None
        step(sim, "recover", "--radio", label, "--port", "SIM")
        if r.images != start:
            raise Stop("REHEARSAL", f"{name}: the radio is not as it was")
        log.append(name)
    go = ("install", "--radio", label, "--port", "SIM")
    step(sim, *go)
    i, w = sim.image(), r.images["progmem"]
    if w[F.APP:F.APP + len(i)] != i or w[:F.APP] != start["progmem"][:F.APP] or w[F.SLOT:] != start["progmem"][F.SLOT:] or r.images["q128"] != start["q128"]:
        raise Stop("REHEARSAL", "the image is not where it belongs, or something else changed")
    back("install, recover")
    n = (len(i) + F.SECTOR - 1) // F.SECTOR
    for mode, at in (("power", 1), ("torn", n // 2), ("unplugged", 2), ("silent", n)):
        r.fault = (R.WRITE_OP, at, mode)
        step(sim, *go, want=UNKNOWN)
        back(f"install cut at sector {at} of {n} ({mode}), recover")
    r.fault = None
    step(sim, *go)
    for mode, at in (("torn", 3), ("power", 5)):
        r.fault = (R.WRITE_OP, at, mode)
        step(sim, "recover", "--radio", label, "--port", "SIM", want=UNKNOWN)
    back("recovery itself cut twice, recover again")
    r.images = dict(others)
    step(sim, *go, want=REFUSED, code="WRONG_RADIO")
    if r.images != others:
        raise Stop("REHEARSAL", "the other radio was written")
    r.images = dict(start)
    log.append("another radio on the cable: refused, not written")
    return log


def cmd_rehearse(k, a):
    b, image = k.bound(), k.lab["image"]["sha256"]
    own = k.bound_backup(k.path("backup1"))
    k.bound_backup(k.path("backup2"))
    images = {m: own[m] for m in F.SIZE}
    c = k.known(b["radio"])["calibration_address"]
    q = bytearray(images["q128"])
    q[c + 100] ^= 1
    other = {**images, "q128": bytes(q)}
    say("SIMULATION with this radio's own memory. No port is opened, no radio is needed.")
    with tempfile.TemporaryDirectory() as t, simulated(k, images, b["radio"], os.path.join(t, "work")) as (sim, r):
        for n in ("backup1", "backup2"):
            shutil.copytree(k.path(n), sim.path(n))
            shutil.copytree(k.path(n), os.path.join(t, n))
        put(sim.path("radio.json"), {**b, "copy": t})
        put(sim.path("rehearsal.json"), {"image": image, "backup": b["sha256"], "passed": True})
        log = exercise(sim, r, b["radio"], other)
    put(k.path("rehearsal.json"), {"at": now(), "image": image, "backup": b["sha256"], "passed": True, "simulation": True, "steps": log})
    say("\nREHEARSAL PASS (SIMULATION, not a proof for the real radio)\n  " + "\n  ".join(log))
    return OK


def cmd_practice(k, a):
    """The whole way with a made-up radio, from the first backup on."""
    import simradio as R
    bad = k.problems()
    if bad:
        raise Stop("PACKAGE", "; ".join(bad[:3]))
    known, e = k.known(a.radio), k.lab["expected_installed"]
    say("SIMULATION with a made-up radio. No port is opened, no radio is needed.")
    images, others = R.fixture(known, 1), R.fixture(known, 2)
    expect = {"name": "a SYNTHETIC firmware", "bytes": e["bytes"], "sha256": F.sha(images["progmem"][F.APP:F.APP + e["bytes"]])}
    with tempfile.TemporaryDirectory() as t, simulated(k, images, a.radio, os.path.join(t, "work"), expect) as (sim, r):
        for p in ("1", "2"):
            step(sim, "backup", "--radio", a.radio, "--pass", p, "--port", "SIM")
        step(sim, "bind", "--radio", a.radio, "--copy", os.path.join(t, "copy"))
        step(sim, "ready", want=REFUSED)
        step(sim, "rehearse")
        step(sim, "ready")
        log = exercise(sim, r, a.radio, others)
    say("\nPRACTICE PASS (SIMULATION with made-up contents, no radio, no port)\n  " + "\n  ".join(log))
    return OK


# ------------------------------------------------------------------ command line
def result(e):
    return UNKNOWN if e.written is None else BAD if e.written else REFUSED


class Args(argparse.Namespace):
    def run(self, k):
        if self.cmd not in ("verify", "status", "practice"):
            bad = k.problems()
            if bad:
                raise Stop("PACKAGE", "this package was changed: " + "; ".join(bad[:3]))
        return self.fn(k, self)


def parse(argv):
    p = argparse.ArgumentParser(prog="LRD.bat", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    p.add_argument("--work", help="folder of backups and records (default: lrd-lab-work beside the package)")
    s = p.add_subparsers(dest="cmd")
    p.set_defaults(cmd="status", fn=cmd_status)

    def cmd(name, fn, radio=False, port=False):
        c = s.add_parser(name, allow_abbrev=False)
        c.set_defaults(fn=fn, cmd=name)
        if radio:
            c.add_argument("--radio", choices=("A", "B"), required=True)
        if port:
            c.add_argument("--port", required=True)
        return c
    for n, f in (("status", cmd_status), ("verify", cmd_verify), ("rehearse", cmd_rehearse), ("ready", cmd_ready)):
        cmd(n, f)
    cmd("practice", cmd_practice).add_argument("--radio", choices=("A", "B"), default="A")
    cmd("backup", cmd_backup, True, True).add_argument("--pass", dest="pass_", choices=("1", "2"), required=True)
    c = cmd("bind", cmd_bind, True)
    c.add_argument("--earlier")
    c.add_argument("--copy")
    cmd("install", cmd_install, True, True)
    c = cmd("recover", cmd_recover, True, True)
    c.add_argument("--to", choices=("own", "fp31"), default="own")
    c.add_argument("--copy")
    c.add_argument("--no-install-record", action="store_true")
    c.add_argument("--calibration-changed", action="store_true")
    cmd("first-boot", lambda k, a: running(k, a, ["info"]), port=True)
    c = cmd("capture", cmd_capture, port=True)
    c.add_argument("folder")
    for o in ("hz", "seconds", "baud", "mode"):
        c.add_argument("--" + o)
    c.add_argument("--afc-off", action="store_true")
    return p.parse_args(argv, Args())


ADVICE = "Switch the radio off. Do NOT switch it on in the normal way. Run `recover`"


def outcome(k, r):
    """What the operator reads last. It goes by the records too: a refused command does not make a half-written radio whole."""
    try:
        s = k.state() if k else "own"
    except OSError:
        s = "unknown"
    if r == BAD:
        return BAD, f"WRITTEN BUT NOT RIGHT. {ADVICE}; twice wrong: stop and ask."
    if r == UNKNOWN:
        return UNKNOWN, f"WRITE INTERRUPTED. {ADVICE}."
    if s == "unknown":
        return UNKNOWN, f"This command wrote nothing, BUT THE RADIO IS NOT WHOLE: an earlier write did not finish. {ADVICE}."
    return REFUSED, "NOTHING WAS WRITTEN." + (" The radio still holds the laboratory image." if s == "lab" else "")


def main(argv=None, **kw):
    a, k = parse(argv), None
    try:
        try:
            k = Kit(work=a.work, **kw)
        except (OSError, ValueError, KeyError) as e:
            raise Stop("PACKAGE", f"the package is not complete: {e}")
        return a.run(k)
    except Stop as e:
        say(f"\n{e}")
        r, text = outcome(k, result(e))
    except KeyboardInterrupt:
        say("\nStopped with Ctrl+C.")
        r, text = outcome(k, REFUSED)
    except Exception as e:                                   # a full disk, a lost work folder, a fault of the kit
        say(f"\nUNEXPECTED: {type(e).__name__}: {e}")
        r, text = outcome(k, UNKNOWN if k and k.writing else REFUSED)
    say(text)
    return r


if __name__ == "__main__":
    sys.exit(main())
