# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SIMULATION: what a staged codeplug write leaves behind when it is interrupted (docs/fp31/s3/STAGING.md). The firmware's own transfer, journal and
start-up code on a simulated flash with the PROPOSED staging area; no image and no radio has one. ST-02 is not touched by any of this.

STAGED_ALL=1 cuts the power after every single programmed byte and erase instead of a spread of them. The last tests are the gaps: they pin what does
NOT hold, so that no document can claim it."""
from __future__ import annotations

import os
import struct
import zlib

import pytest
import test_write_gate as g
from test_cps import EE, rc
from test_write_gate import BEGIN, BLOCK, COMMIT, COMMITTING, DATA, END, FAILED, FINISHED, IDLE, Radio, fast, is_new, lib, new, steps  # noqa: F401

STAGE, SLOT = 0xFC0000, 4096
ALL = bool(os.environ.get("STAGED_ALL"))
REGIONS = ((EE, 0x20000), (STAGE, 0x40000))


@pytest.fixture
def r(lib):  # noqa: F811
    radio = Radio(lib, staged=True)
    radio.ch3 = g.changed(radio)
    radio.start = save(radio)
    return radio


def save(radio):
    return [(a, radio.flash(a, n)) for a, n in REGIONS]


def back(radio, state):
    for a, b in state:
        radio.poke(a, b)
    radio.so.c_boot(0)


def write(radio, marks=None):
    """One whole staged write; marks gets the flash units used after each step."""
    start = radio.so.c_units()
    assert radio.allow() or radio.so.c_is_cut()
    note = marks.append if marks is not None else lambda _: None
    radio.cmd(bytes([BEGIN, 1]))
    note(("begin", radio.so.c_units() - start))
    for k, b in enumerate(new(radio.ch3)):
        for q in steps(*b):
            radio.cmd(q)
        note((f"staged {k}", radio.so.c_units() - start))
    radio.cmd(bytes([COMMIT]))
    note(("record", radio.so.c_units() - start))
    for k in range(4):
        radio.so.c_tick(radio.now)
        note((f"applied {k}" if k < 3 else "record erased", radio.so.c_units() - start))
    return radio.so.c_units() - start


def cuts(marks, stride):
    """Every unit of the record and around each step's border; between them one in `stride`."""
    end, out, last = marks[-1][1], set(), 0
    for name, at in marks:
        out |= set(range(max(1, at - 3), min(end, at + 4) + 1)) | (set(range(last + 1, at + 1)) if at - last < 200 else set(range(last + 1, at + 1, 1 if ALL else stride)))
        last = at
    return sorted(c for c in out if 1 <= c <= end)


def committed(radio, applied=0):
    """A write that has its record, with `applied` blocks copied, as the flash is when the power goes."""
    back(radio, radio.start)
    assert radio.allow() and {x[0] for x in fast(radio, new(radio.ch3), 1)} == {0} and radio.state() == COMMITTING
    for _ in range(applied):
        radio.so.c_tick(radio.now)
    return save(radio)


OLD, NEW = (False,) * 3, (True,) * 3


# ---- holds: the power goes at any moment ----

def test_a_cut_at_any_moment_leaves_all_old_or_all_new(r):
    marks = []
    write(r, marks)
    assert is_new(r, r.ch3) == NEW
    record = dict(marks)["record"]
    seen, points = {}, cuts(marks, 23)
    for c in points:
        back(r, r.start)
        r.so.c_cut(c)
        write(r)
        r.so.c_boot(0)
        got = is_new(r, r.ch3)
        assert got in (OLD, NEW), c
        assert got == (NEW if c >= record else OLD) or abs(c - record) <= 1, (c, record)
        assert r.flash(STAGE, 4) == b"\xff" * 4, c              # nothing is left to do, and the area can be used again
        assert r.state() == IDLE and r.gate().left == 0
        step = next(n for n, at in marks if c <= at)
        seen.setdefault(step, [0, 0])[got == NEW] += 1
    print(len(points), "cuts of", marks[-1][1], "flash units:", {k: f"{o} old, {n} new" for k, (o, n) in seen.items()})
    assert set(seen) == {n for n, at in marks if n != "begin"}


def test_a_second_and_a_third_cut_while_it_recovers(r):
    n = 0
    for applied in range(4):
        cut1 = committed(r, applied)
        start = r.so.c_units()
        back(r, cut1)
        total = r.so.c_units() - start
        assert is_new(r, r.ch3) == NEW
        for c in range(1, total + 1, 1 if ALL and applied == 1 else 97):
            for a, b in cut1:
                r.poke(a, b)
            r.so.c_cut(c)
            r.so.c_boot(4)                                      # the power is cut again while the start-up copies
            again = save(r)
            r.so.c_cut(max(1, c // 2))
            r.so.c_boot(4)
            r.so.c_boot(0)
            assert is_new(r, r.ch3) == NEW, (applied, c)
            assert r.flash(STAGE, 4) == b"\xff" * 4
            n += 1
        assert again
    print(n, "double cuts")


def test_a_host_that_goes_silent_at_any_request_changes_nothing(r):
    """After every request before COMMIT: the session ends by itself, all blocks are old, also after a restart; the area and the window are free."""
    seq = [bytes([BEGIN, 1]), *(q for b in new(r.ch3) for q in steps(*b))]
    for n in range(1, len(seq) + 1) if ALL else sorted({1, 2, 3, len(seq) - 1, len(seq), *(i + d for i, q in enumerate(seq) if q == bytes([END]) for d in (0, 1, 2)), *range(4, len(seq), 23)}):
        back(r, r.start)
        assert r.allow()
        for q in seq[:n]:
            assert r.cmd(q)[0] == 0
        r.wait(10_001)
        assert r.state() == IDLE and not r.gate().busy and r.gate().left == 0 and r.gate().last == g.NOTHING, n
        assert is_new(r, r.ch3) == OLD and r.so.c_buffer(1)
        r.so.c_buffer(0)
        r.so.c_boot(0)
        assert is_new(r, r.ch3) == OLD, n
    assert r.allow() and {x[0] for x in fast(r, new(r.ch3), 1)} == {0}


def test_the_host_can_tell_which_after_a_restart(r):
    """The last answer was lost: a new read decides, not a guess."""
    want = {}
    for name, state in (("old", r.start), ("new", None)):
        back(r, state) if state else (back(r, r.start), write(r))
        want[name] = r.read()[0]["digest"]
    marks = []
    back(r, r.start)
    write(r, marks)
    for c in (marks[1][1], dict(marks)["record"] - 5, dict(marks)["record"] + 5, dict(marks)["applied 1"]):
        back(r, r.start)
        r.so.c_cut(c)
        write(r)
        r.so.c_boot(0)
        assert r.read()[0]["digest"] == want["new" if c > dict(marks)["record"] else "old"]


# ---- holds: an incomplete or damaged staging area before anything was applied ----

def test_an_incomplete_or_damaged_record_is_never_applied(r):
    state = committed(r)
    n = 16 + 2 * 3 + 4
    rec = r.flash(STAGE, n)
    for i in range(n):
        for bad in (rec[:i] + bytes([rec[i] ^ 1]) + rec[i + 1:], rec[:i].ljust(n, b"\xff")):       # one bit wrong; written only so far
            if bad == rec:
                continue
            for a, b in state:
                r.poke(a, b)
            r.poke(STAGE, bad)
            r.so.c_boot(0)
            assert is_new(r, r.ch3) == OLD, i


def test_a_damaged_staged_block_is_never_applied(r):
    state = committed(r)
    for slot in range(3):
        for at in (0, 1, 2047, 4095):
            for a, b in state:
                r.poke(a, b)
            p = STAGE + SLOT * (slot + 1) + at
            r.poke(p, bytes([r.flash(p, 1)[0] ^ 0x10]))
            r.so.c_boot(0)
            assert is_new(r, r.ch3) == OLD


def test_blocks_that_are_damaged_on_the_way_are_refused(r):
    a, data = new(r.ch3)[0]
    assert r.allow() and r.cmd(bytes([BEGIN, 1]))[0] == 0
    q = steps(a, data)
    wrong = [bytes([DATA]) + q[5][1:9] + bytes([q[5][9] ^ 1]) + q[5][10:]]
    for x in q[:5] + wrong + q[6:-1]:
        assert r.cmd(x)[0] == 0
    assert r.cmd(q[-1]) == b"\7\7"                              # the block's CRC
    assert r.cmd(q[0])[0] == 0 and r.cmd(q[2]) == b"\7\x08"     # a missing piece
    assert r.cmd(q[-1]) == b"\7\x08"                            # ended too early
    assert r.cmd(bytes([COMMIT]))[0] == 0 and is_new(r, r.ch3) == OLD


@pytest.mark.parametrize("where,answer", [("slot", b"\7\x09"), ("record", b"\7\x09")])
def test_worn_staging_flash_changes_nothing(r, where, answer):
    r.so.c_bad(STAGE + (SLOT if where == "slot" else 0), 4096, 0)
    assert r.allow()
    out = fast(r, new(r.ch3), 1)
    assert answer in out and is_new(r, r.ch3) == OLD
    r.so.c_bad(0, 0, 0)
    r.so.c_boot(0)
    assert is_new(r, r.ch3) == OLD


# ---- a changed configuration ----

def test_a_patch_against_another_version_is_refused(r):
    a, old, data = r.ch3[0]
    assert r.ch(5, "By hand")                                   # the operator edits after the program has read
    assert r.allow() and r.cmd(bytes([BEGIN, 1]))[0] == 0
    s = steps(a, data)[0]
    assert r.cmd(s[:5] + b"\3" + s[6:] + struct.pack("<I", zlib.crc32(old))) == b"\7\x0a"
    assert r.get(5)[0] == b"By hand"


# ---- gaps: what does NOT hold today ----

def test_gap_an_edit_on_the_radio_is_overwritten_unseen(r):
    """Whole blocks carry no base, and COMMIT compares nothing: the newer edit on the radio is lost, and both sides report success."""
    assert r.allow()
    seq = [bytes([BEGIN, 1]), *(q for b in new(r.ch3) for q in steps(*b))]
    assert {r.cmd(q)[0] for q in seq} == {0}
    assert r.ch(5, "By hand") and r.get(5)[0] == b"By hand"
    assert r.cmd(bytes([COMMIT]))[0] == 0
    for _ in range(5):
        r.so.c_tick(r.now)
    assert r.state() == FINISHED and is_new(r, r.ch3) == NEW and (r.get(5) is None or r.get(5)[0] != b"By hand")


def test_gap_staging_that_is_damaged_after_the_copy_began_leaves_a_mixture(r):
    """The start-up checks all staged blocks before it copies again; one that went bad meanwhile ends the recovery half way."""
    state = committed(r, applied=1)
    for a, b in state:
        r.poke(a, b)
    p = STAGE + SLOT * 3 + 7
    r.poke(p, bytes([r.flash(p, 1)[0] ^ 1]))
    r.so.c_boot(0)
    assert is_new(r, r.ch3) == (True, False, False) and r.flash(STAGE, 4) == b"\xff" * 4       # and the record is gone


def test_gap_a_worn_codeplug_sector_leaves_a_mixture_until_it_can_be_written(r):
    r.so.c_bad(EE + 0x8000, 4096, 0)
    assert r.allow() and {x[0] for x in fast(r, new(r.ch3), 1)} == {0}
    for _ in range(5):
        r.so.c_tick(r.now)
    assert r.state() == FAILED and is_new(r, r.ch3)[0] and not is_new(r, r.ch3)[1]
    r.so.c_boot(0)
    assert is_new(r, r.ch3) != NEW                              # still: the start tries again and fails again
    r.so.c_bad(0, 0, 0)
    r.so.c_boot(0)
    assert is_new(r, r.ch3) == NEW


def test_gap_foreign_data_in_the_area_is_erased(r):
    """Reading back an unknown first word stops a write, as it should. But the start-up erases that sector, and a write erases slots without a look."""
    foreign = b"SOMEONE ELSE'S DATA".ljust(64, b"!")
    r.poke(STAGE, foreign)
    assert r.allow() and r.cmd(bytes([BEGIN, 1])) == b"\7\5" and r.flash(STAGE, 64) == foreign
    r.so.c_boot(0)
    assert r.flash(STAGE, 64) == b"\xff" * 64
    r.poke(STAGE + SLOT, foreign)
    assert r.allow() and {x[0] for x in fast(r, new(r.ch3)[:1], 1)} == {0}
    assert r.flash(STAGE + SLOT, 64) != foreign


def test_gap_a_firmware_without_the_area_does_not_finish_the_copy(r):
    for applied, want in ((1, (True, False, False)), (3, NEW), (0, OLD)):
        r.so.c_boot(5)
        state = committed(r, applied)
        for a, b in state:
            r.poke(a, b)
        r.so.c_boot(3)
        assert is_new(r, r.ch3) == want
    # and the first firmware, put back later, applies the old record over what was changed meanwhile
    assert r.ch(5, "By hand") and r.get(5)[0] == b"By hand"
    r.so.c_boot(5)
    assert is_new(r, r.ch3) == NEW and (r.get(5) is None or r.get(5)[0] != b"By hand")
