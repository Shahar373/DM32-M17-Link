# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""HOST: writing the codeplug from the cable needs the operator (overlay 3400, docs/fp31/s3/WRITE_GATE.md). The firmware's own gate, both transfer
protocols, CPKV and the input guard on a simulated flash. The numbers W-1 to W-6 are docs/fp31/CPS_ARCHITECTURE.md's."""
from __future__ import annotations

import ctypes
import re
import struct
import subprocess
import zlib

import pytest
import test_cps as t
from test_cps import EE, ROOT, TREE, changed, r_image, rc

if not (TREE / "core/cps/cps_gate.c").exists():
    pytest.skip("this tree has no write gate", allow_module_level=True)

FLAGS = ["GATE=1", *(f"CONFIG_{x}=1" for x in (
    "M17LINK_APPS M17LINK_CPS_GATE M17LINK_KISS M17LINK_MENU M17LINK_NAV4 M17LINK_POSREP M17LINK_RC21 M17LINK_RC23 M17LINK_ROLE M17LINK_TX_GUARD ").split())]
FIVE = 300_000
NONE, DONE, NOTHING, CUT, RESTART = range(5)
BEGIN, BLOCK, DATA, END, COMMIT, STATUS, ABORT = range(3, 10)
IDLE, OPEN, INBLOCK, COMMITTING, FINISHED, FAILED = range(6)
NOT_AUTHORIZED = b"\7\x0b"


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return t.build(tmp_path_factory.mktemp("gate") / "gate.so", *(f"-D{f}" for f in FLAGS), extra=("radio/m17link_tx_guard", "debuglink/debuglink_cpkv"))


class Radio(t.Radio):
    def __init__(self, so, staged=False):
        super().__init__(so, staged)
        self.so.c_clock(self.now)
        self.key()

    def key(self, host=0, hold=0):
        self.so.c_key(host, hold)

    def allow(self):
        self.key()
        self.so.c_ask()
        return bool(self.so.c_open())

    def gate(self):
        v = (ctypes.c_uint32 * 5)()
        self.so.c_gate(v)
        return type("Gate", (), dict(zip(("left", "wrote", "busy", "last", "refused"), v)))

    def wait(self, ms, tick=True):
        self.now += ms
        self.so.c_clock(self.now & 0xFFFFFFFF)
        if tick:
            self.so.c_tick(self.now & 0xFFFFFFFF)
            self.stock(b"")

    def stock(self, b):
        out = ctypes.create_string_buffer(40000)
        if b:
            self.now += 5
            self.so.c_clock(self.now & 0xFFFFFFFF)
        n = self.so.c_stock(bytes(b), len(b), out)
        return out.raw[:n]

    def stock_end(self):
        return self.stock(b"C\5")

    def cpkv(self, body):
        out = ctypes.create_string_buffer(1024)
        n = self.so.c_cpkv(bytes(body), len(body), out)
        return out.raw[:n]

    def state(self):
        return self.cmd(bytes([STATUS]))[1]


@pytest.fixture
def radio(lib):
    return Radio(lib)


@pytest.fixture
def staged(lib):
    return Radio(lib, staged=True)


def steps(a, data):
    """The requests that write one block."""
    s = b"\xF0" + b"\xFF" * ((rc.BLOCK - 15) // 255) + bytes([(rc.BLOCK - 15) % 255]) + data
    return [bytes([BLOCK]) + struct.pack("<IBHI", a, 1, len(s), zlib.crc32(data)), *(bytes([DATA]) + struct.pack("<H", i) + s[i:i + 61] for i in range(0, len(s), 61)), bytes([END])]


def stock_steps(a, data):
    return [b"X\1" + ((EE + a) // 4096).to_bytes(3, "big"), *(b"X\2" + struct.pack(">IH", EE + a + i, 512) + data[i:i + 512] for i in range(0, 4096, 512)), b"X\3"]


def fast(radio, blocks, mode=0):
    out = [radio.cmd(bytes([BEGIN, mode]))]
    for a, d in blocks:
        out += [radio.cmd(q) for q in steps(a, d)]
    return out + [radio.cmd(bytes([COMMIT]))]


def stock(radio, blocks):
    return [radio.stock(q) for a, d in blocks for q in stock_steps(a, d)]


def new(ch):
    return [(a, n) for a, _, n in ch]


def is_new(radio, ch):
    return tuple(radio.flash(EE + a, 4096) == n for a, _, n in ch)


# ---- closed: nothing on the cable writes, everything reads ----

def test_nothing_is_written_while_it_is_closed(radio):          # W-1, W-5
    ch = changed(radio)
    before, units = radio.flash(), radio.so.c_units()
    assert set(fast(radio, new(ch))) == {NOT_AUTHORIZED, b"\7\6"}                       # no session: BEGIN says why
    assert radio.cmd(bytes([BEGIN, 1])) == NOT_AUTHORIZED
    assert set(stock(radio, new(ch))) == {b"-"}
    assert radio.cpkv(struct.pack("<BHH", 2, 0x0101, 0) + b"abc") == NOT_AUTHORIZED and radio.cpkv(struct.pack("<BH", 3, 0x0101)) == NOT_AUTHORIZED
    assert radio.flash() == before and radio.so.c_units() == units
    assert radio.gate().refused > 0 and radio.gate().last == NONE


def test_reading_never_needs_it(radio):
    t.full(radio)
    d, r = radio.read()
    assert len(d["channels"]) == 15 and radio.gate().left == 0
    assert rc.Reader(radio.exchange).info()["writable"]
    got = radio.stock(b"R\1" + struct.pack(">IH", EE + 0x3780, 256))
    assert got[:3] == b"R\1\0" and got[3:] == radio.flash(EE + 0x3780, 256)
    assert radio.cpkv(struct.pack("<BHH", 1, 0x7777, 0)) != NOT_AUTHORIZED
    n = radio.gate().refused
    radio.read()
    assert radio.gate().refused == n


# ---- only the radio's own keys open it ----

def test_injected_keys_do_not_open_it(radio):                   # W-2
    radio.key()
    radio.so.c_ask()
    radio.key(host=1)
    assert not radio.so.c_open() and radio.gate().left == 0
    radio.key()                             # the program moved the highlight, the operator's OK follows: still no
    assert not radio.so.c_open()
    radio.so.c_ask()                        # the page opened again by hand
    radio.key(hold=1)                       # ... while a program holds a key down
    assert not radio.so.c_open()
    assert radio.allow() and radio.gate().left == 300


def test_the_cable_and_the_role_do_not_open_it():
    """Only the page calls cps_gate_open, and the gate knows neither a role nor a session."""
    calls = subprocess.run(["grep", "-rlw", "--include=*.c", "cps_gate_open", TREE / "core", TREE / "m17link_apps", TREE / "boards"], capture_output=True, text=True).stdout.split()
    assert sorted(c.rsplit("/", 1)[1] for c in calls) == ["cps_gate.c", "m17link_gate_ui.c"]
    assert set(re.findall(r'#include "([^"]+)"', (TREE / "core/cps/cps_gate.c").read_text())) == {"cps/cps_gate.h", "hal_time.h", "radio/m17link_tx_guard.h"}


def test_every_cable_write_of_the_codeplug_is_covered():        # W-1, W-3
    """Who stores into the codeplug, and that each caller the cable reaches asks first. A new one fails here."""
    found = {}
    for d in ("core/debuglink", "core/hostlink", "core/cps", "core/m17link"):
        for f in sorted((TREE / d).glob("*.c")):
            n = len(re.findall(r"\b(?:codeplug_kv_(?:set|remove|write|commit)|codeplug_keys_store|codeplug_(?:set|delete|clear|reset|move|copy)_\w+|m17_chan_store|m17_callsign_store|board\.flash->(?:write|erase))\(",
                               f.read_text()))
            if n:
                found[f.name] = n
    gated = {"cps_fast.c", "cps_openfw.c", "debuglink_cpkv.c", "debuglink_view_radio.c", "debuglink_dmr_data.c"}
    by_hand = {"m17link_prefs_kv.c"}        # the radio's own preferences, written by its own service
    ui = {n for n in found if n.endswith("_ui.c") or n in ("m17link_rc23.c",)}
    assert set(found) - ui == gated | by_hand, found
    for n in gated:
        assert "cps_gate_ok(" in next(TREE.glob(f"core/*/{n}")).read_text()


# ---- time ----

@pytest.mark.parametrize("start", [1000, 2**32 - 1000, 2**32 - FIVE, 2**32 - 1])
def test_five_minutes_and_no_more(lib, start):
    radio = Radio(lib)
    radio.now = start
    radio.so.c_clock(radio.now & 0xFFFFFFFF)
    assert radio.allow() and radio.gate().left == 300
    radio.wait(FIVE - 1)
    assert radio.gate().left == 1
    assert radio.allow() and radio.gate().left == 1             # asking again does not make it longer
    radio.wait(1)
    assert radio.gate().left == 0
    radio.wait(2**32 - FIVE - 10)                               # and it does not come back when the clock wraps
    assert radio.gate().left == 0


def test_a_restart_closes_it(radio):
    """RAM only: the gate's own state is one static structure, and nothing in it is stored."""
    units = radio.so.c_units()
    assert radio.allow() and radio.gate().left and radio.so.c_units() == units
    radio.so.c_boot(0)
    assert radio.gate().left == 0 and radio.cmd(bytes([BEGIN, 0])) == NOT_AUTHORIZED
    src = (TREE / "core/cps/cps_gate.c").read_text()
    assert "settings" not in src and "codeplug_kv" not in src and "board.flash" not in src
    assert re.search(r"static struct \{[^}]*\} volatile g;", src)          # no initializer: zero at every start, which is closed


def test_the_window_serves_one_session(radio):
    ch = changed(radio)
    assert radio.allow()
    assert {r[0] for r in fast(radio, new(ch)[:1])} == {0} and is_new(radio, ch) == (True, False, False)
    g = radio.gate()
    assert (g.left, g.wrote, g.busy, g.last) == (0, 1, 0, DONE)
    assert radio.cmd(bytes([BEGIN, 0])) == NOT_AUTHORIZED
    assert radio.allow() and b"-" not in stock(radio, new(ch)[1:2])
    assert radio.gate().busy and radio.gate().left
    radio.stock(b"C\0")
    assert radio.stock_end() == b"-" and radio.gate().left == 0 and radio.gate().last == DONE
    assert set(stock(radio, new(ch)[2:])) == {b"-"} and is_new(radio, ch) == (True, True, False)


def test_a_session_keeps_the_other_protocols_out(radio):
    ch = changed(radio)
    assert radio.allow() and radio.cmd(bytes([BEGIN, 0]))[0] == 0
    assert radio.stock(stock_steps(*new(ch)[1])[0]) == b"-" and radio.cpkv(struct.pack("<BHH", 2, 0x0101, 0) + b"abc") == NOT_AUTHORIZED
    assert radio.gate().busy and radio.gate().left              # the refusal did not end the first one
    for q in steps(*new(ch)[0]):
        assert radio.cmd(q)[0] == 0


def test_single_settings_inside_the_window(radio):
    assert radio.ch(1)
    assert radio.allow()
    assert radio.cpkv(struct.pack("<BHH", 2, 0x0101, 0) + b"\1") == b"\0" and radio.gate().wrote == 1 and radio.gate().left
    radio.so.c_close()
    assert radio.cpkv(struct.pack("<BHH", 2, 0x0101, 0) + b"\2") == NOT_AUTHORIZED


# ---- it closes in the middle: by the operator or by the clock ----

@pytest.mark.parametrize("how", ["cancel", "clock"])
@pytest.mark.parametrize("mode", [0, 1])
def test_it_closes_at_any_request_of_a_fast_write(lib, how, mode):
    """After every request of a three-block write: no later block goes in, blocks are whole, and each side is told."""
    radio = Radio(lib, staged=True)
    ch = changed(radio)
    before = radio.flash()
    seq = [bytes([BEGIN, mode]), *(q for b in new(ch) for q in steps(*b)), bytes([COMMIT])]
    ends = [i for i, q in enumerate(seq) if q == bytes([END])]
    points = sorted({0, 1, 2, len(seq) - 2, *ends, *(e + 1 for e in ends), *(e - 1 for e in ends), *range(5, len(seq) - 1, 41)})
    for at in (p for p in points if p < len(seq) - 1):
        radio.poke(0, before)
        radio.so.c_boot(0)
        assert radio.allow()
        for q in seq[:at + 1]:
            assert radio.cmd(q)[0] == 0
        done = sum(e <= at for e in ends) if mode == 0 else 0
        if how == "cancel":
            radio.so.c_close()
        else:
            radio.now += FIVE
        rest = [radio.cmd(q) for q in seq[at + 1:]]
        assert set(rest) == {NOT_AUTHORIZED}, at
        assert is_new(radio, ch) == (True,) * done + (False,) * (3 - done)
        assert radio.state() == IDLE and radio.cmd(bytes([STATUS]))[7] == 11
        g = radio.gate()
        assert (g.left, g.busy, g.wrote) == (0, 0, done) and (g.last == CUT if done else g.last != DONE)
        assert radio.so.c_buffer(1)                             # the shared buffer is free again
        radio.so.c_buffer(0)
        if mode:
            radio.so.c_boot(0)
            assert is_new(radio, ch) == (False,) * 3            # staged blocks without a commit are nothing
        radio.allow() and fast(radio, new(ch)) and radio.gate()  # a repeat mends it
        assert is_new(radio, ch) == (True,) * 3 and radio.gate().last == DONE


@pytest.mark.parametrize("how", ["cancel", "clock"])
def test_it_closes_at_any_request_of_a_stock_write(radio, how):
    ch = changed(radio)
    before = radio.flash()
    seq = [q for b in new(ch) for q in stock_steps(*b)]
    ends = [i for i, q in enumerate(seq) if q == b"X\3"]
    for at in range(len(seq) - 1):
        radio.poke(0, before)
        radio.so.c_boot(0)
        assert radio.allow()
        assert b"-" not in [radio.stock(q) for q in seq[:at + 1]]
        done = sum(e <= at for e in ends)
        if how == "cancel":
            radio.so.c_close()
            radio.stock(b"")
        else:
            radio.wait(FIVE)
        assert set(radio.stock(q) for q in seq[at + 1:]) == {b"-"}
        g = radio.gate()
        assert is_new(radio, ch) == (True,) * done + (False,) * (3 - done) and (g.left, g.busy, g.wrote) == (0, 0, done)
        assert g.last == CUT if done else g.last != DONE
        assert radio.so.c_buffer(1)
        radio.so.c_buffer(0)


@pytest.mark.parametrize("how", ["cancel", "clock"])
def test_a_commit_that_has_begun_runs_to_its_end(staged, how):
    """Stopping between two copied sectors would be the mixture the staging area is there to avoid."""
    ch = changed(staged)
    assert staged.allow() and {r[0] for r in fast(staged, new(ch), 1)} == {0} and staged.state() == COMMITTING
    staged.so.c_tick(staged.now)
    staged.so.c_close() if how == "cancel" else staged.wait(FIVE, tick=False)
    g = staged.gate()
    assert g.left == 0 and g.busy and not staged.allow()        # finishing; no new window meanwhile
    for _ in range(6):
        staged.so.c_tick(staged.now)
    assert staged.state() == FINISHED and is_new(staged, ch) == (True,) * 3 and staged.gate().last == DONE and not staged.gate().busy


# ---- the program goes away ----

def test_a_silent_program(radio):
    ch = changed(radio)
    assert radio.allow()
    for q in [bytes([BEGIN, 0]), *steps(*new(ch)[0]), steps(*new(ch)[1])[0]]:
        assert radio.cmd(q)[0] == 0
    radio.wait(10_001)
    g = radio.gate()
    assert (g.left, g.busy, g.last, g.wrote) == (0, 0, CUT, 1)
    assert radio.cmd(steps(*new(ch)[1])[1]) == b"\7\6"          # its session timed out: not the operator's doing
    assert radio.allow() and b"-" not in stock(radio, new(ch)[1:2])
    radio.wait(10_001)
    assert radio.gate().last == CUT and radio.gate().left == 0


def test_a_warning_stays_until_a_write_completes(radio):
    ch = changed(radio)
    assert radio.allow()
    fast(radio, new(ch)[:1])[-1]
    assert radio.allow() and radio.cmd(bytes([BEGIN, 0]))[0] == 0 and [radio.cmd(q)[0] for q in steps(*new(ch)[1])][-1] == 0 and radio.cmd(bytes([ABORT]))[0] == 0
    assert radio.gate().last == CUT
    assert radio.allow() and radio.cmd(bytes([BEGIN, 0]))[0] == 0 and radio.cmd(bytes([ABORT]))[0] == 0 and radio.gate().last == CUT   # wrote nothing
    assert radio.allow() and fast(radio, new(ch)) and radio.gate().last == DONE


def test_a_staged_copy_that_fails_is_finished_at_the_next_start(staged):
    ch = changed(staged)
    assert staged.allow() and {r[0] for r in fast(staged, new(ch), 1)} == {0}
    staged.so.c_bad(EE + 0x8000, 4096, 0)
    for _ in range(5):
        staged.so.c_tick(staged.now)
    assert staged.state() == FAILED and staged.gate().last == RESTART and staged.gate().left == 0
    staged.so.c_bad(0, 0, 0)
    assert staged.allow() and staged.cmd(bytes([BEGIN, 1])) == b"\7\5"                 # the record waits: no second staged write over it
    staged.so.c_boot(0)
    assert is_new(staged, ch) == (True,) * 3


def test_a_stock_session_ends_even_when_the_link_has_left_its_protocol(radio):
    """hostlink.c feeds the stock engine only in its own mode; every pass runs cps_fast_tick."""
    first = stock_steps(*new(changed(radio))[0])[0]
    for close in (lambda: radio.so.c_close(), lambda: None):
        assert radio.allow() and radio.stock(b"X\1" + b"\0\0\0") == b"-"              # taken, then refused: not a codeplug sector
        assert radio.stock(first) != b"-" and radio.gate().busy
        close()
        radio.now += 10_001
        radio.so.c_clock(radio.now)
        radio.so.c_tick(radio.now)                                                      # and never cps_feed again
        assert not radio.gate().busy and radio.so.c_buffer(1)
        radio.so.c_buffer(0)
