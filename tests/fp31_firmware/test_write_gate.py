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
    "M17LINK_APPS M17LINK_CPS_GATE M17LINK_KISS M17LINK_MENU M17LINK_NAV4 M17LINK_POSREP M17LINK_RC21 M17LINK_RC23 M17LINK_ROLE M17LINK_ROLE_AUTO M17LINK_TX_GUARD ").split())]
FIVE = 300_000
# The menus' stores that are not a job themselves, each called by one; and the stores outside the menus
MENU_HELPERS = {"air_conv_save"}
OTHER_STORES = {
    "core/aprs/aprs_ax25.c": {"write_codeplug"}, "core/ui/ui_svc_aprs.c": {"codeplug_job"},                 # one calls the other; posted
    "core/m17/m17_codeplug.c": {"m17_callsign_store", "m17_chan_store"},                                    # called by the menus' jobs
    "core/nxdn/nxdn_codeplug.c": {"nxdn_conv_save"}, "core/p25/p25_codeplug.c": {"p25_conv_save"},          # the same; not in FP3.1's images
    "core/m17link/m17link_prefs_kv.c": {"m17link_prefs_forget", "write_job"},                               # the radio's own preferences
}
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
    radio.so.c_ask()                        # opened again at once: the program's keys may still have waited for a busy screen (S7's F4)
    assert not radio.so.c_open()
    radio.wait(10_001)
    radio.key()
    radio.so.c_ask()                        # the page opened again by hand
    radio.key(hold=1)                       # ... while a program holds a key down
    assert not radio.so.c_open()
    assert radio.allow() and radio.gate().left == 300


def test_keys_that_waited_for_a_busy_screen(radio):             # S7's F4
    """Injected before the page came up and handled after it: the operator's own key came last in the scan, the program's OK in the queue."""
    radio.wait(60_000)
    radio.key(host=1)
    radio.key()
    radio.wait(9_000)
    radio.so.c_ask()
    assert not radio.so.c_open() and radio.gate().left == 0


def test_a_program_that_drives_the_menus_is_refused_too(radio):  # S7's F1
    """The debug link's KEY reaches every menu. The real storage_job_post: a program's edit is a single setting that needs the window."""
    for n in range(1, 8):
        assert radio.ch(n)
    radio.wait(500_000)      # the input guard's clock is the library's, not this radio's
    radio.key()
    assert radio.so.c_menu_delete(1, 0) == 1 and radio.gate().refused == 0             # the operator's own edit needs nothing
    before = radio.flash()
    radio.key(host=1)
    assert radio.so.c_menu_delete(2, 0) == -1 and radio.gate().refused == 1
    radio.key()                                                                         # the operator's key right after it: still the program's page
    assert radio.so.c_menu_delete(2, 0) == -1 and radio.flash() == before
    radio.key(hold=1)
    assert radio.so.c_menu_delete(2, 0) == -1 and radio.flash() == before
    assert radio.so.c_menu_delete(2, 1) == 1                                            # the radio's own preferences are no edit (CPS_GATE_OWN)
    radio.wait(10_001)
    radio.key()
    assert radio.so.c_menu_delete(3, 0) == 1
    assert radio.allow()
    radio.key(host=1)
    assert radio.so.c_menu_delete(4, 0) == 1 and radio.gate().wrote == 1                # the window lets a program in, and it is counted
    assert radio.cmd(bytes([BEGIN, 0]))[0] == 0 and radio.so.c_menu_delete(5, 0) == -1  # but not beside a session
    radio.so.c_close()
    radio.so.c_tick(radio.now)
    assert radio.so.c_menu_delete(5, 0) == -1


def test_every_menu_store_goes_through_the_one_place():         # S7's F1
    """SOURCE: whatever the menus store into the codeplug runs as a storage job, and a refused edit leaves the two queues that try again."""
    store = re.compile(r"\b(?:codeplug_(?:set|delete|clear|copy|start_new|kv_write|kv_set|kv_remove|keys_store|keys_write|tag_write|tag_rewrite|tag_copy|base_copy)\w*|m17_chan_store|m17_callsign_store|zone_edit_apply|aprs_to_codeplug)\(")
    where = {}
    for f in sorted((TREE / "core").rglob("*.c")) + sorted((TREE / "m17link_apps").rglob("*.c")):
        rel = f.relative_to(TREE).as_posix()
        if rel.startswith(("core/codeplug/", "core/debuglink/", "core/cps/", "core/storage/")):
            continue            # the codeplug itself; the cable's own ways (the test above)
        fn = None
        for line in f.read_text().splitlines():
            m = re.match(r"^(?:static |bool |void |int )[^;=]*?\b(\w+)\([^;]*$", line)
            if m:
                fn = m.group(1)
            elif store.search(line):
                where.setdefault(rel, set()).add(fn)
    ui = where.pop("core/ui/ui_svc_storage.c")
    text = (TREE / "core/ui/ui_svc_storage.c").read_text()
    helpers = {n for n in ui if not n.endswith("_job")}
    assert helpers == MENU_HELPERS, helpers
    for n in ui - helpers:      # a job is only ever named to be posted
        uses = [x for x in (y.split("//")[0] for y in text.splitlines()) if re.search(rf"\b{n}\b", x) and not x.startswith("static void")]
        assert uses and all("_post(" in x or re.fullmatch(r"\s*(\w+, ?)*\w+,?", x) for x in uses), (n, uses)
    assert where == OTHER_STORES, where
    post = re.search(r"^bool storage_job_post\(.*?^}", (TREE / "core/storage/storage.c").read_text(), re.S | re.M).group(0)
    assert post.index("cps_gate_menu_ok()") < post.index("job_fn = fn")
    own = subprocess.run(["grep", "-rl", "--include=*.c", "CPS_GATE_OWN", TREE / "core", TREE / "m17link_apps"], capture_output=True, text=True).stdout.split()
    assert sorted(o.rsplit("/", 1)[1] for o in own) == ["m17link_prefs_kv.c", "storage.c"]
    refused = text[text.index("static bool cp_post("):text.index("const uint8_t n", text.index("static bool cp_post("))]
    assert "cp_drop()" in refused and "key_dirty = false" in text[text.index("static void key_reload(void)\n{"):][:200]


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


# ---- a write that fails, and sessions that did nothing ----

@pytest.mark.parametrize("which", [0, 1, 2])
@pytest.mark.parametrize("proto", ["fast", "stock"])
def test_a_block_that_cannot_be_written_is_not_completed(radio, proto, which):          # S7's F2
    """The flash fails under one block of three: whatever the program says afterwards, the radio says "cut off"."""
    ch = changed(radio)
    assert radio.allow()
    if proto == "fast":
        assert radio.cmd(bytes([BEGIN, 0]))[0] == 0
    answers = []
    for i, (a, d) in enumerate(new(ch)):
        if i == which:
            radio.so.c_bad(EE + a, 4096, 0)
        answers.append([radio.cmd(q)[0] for q in steps(a, d)][-1] == 0 if proto == "fast" else b"-" not in [radio.stock(q) for q in stock_steps(a, d)])
        radio.so.c_bad(0, 0, 0)
    assert answers == [i != which for i in range(3)]
    radio.cmd(bytes([COMMIT])) if proto == "fast" else radio.stock_end()
    assert radio.gate().last == CUT and not radio.gate().busy
    assert radio.allow() and fast(radio, new(ch)) and radio.gate().last == DONE and is_new(radio, ch) == (True,) * 3


def test_an_empty_session_after_a_single_setting_is_nothing(radio):                     # S7's F3
    assert radio.ch(1) and radio.allow()
    for i in range(50):             # single settings do not end the window, however many
        assert radio.cpkv(struct.pack("<BHH", 2, 0x0101, 0) + bytes([i])) == b"\0"
    assert radio.gate().wrote == 50 and radio.gate().left and radio.gate().last == NONE
    assert radio.cmd(bytes([BEGIN, 0]))[0] == 0 and radio.cmd(bytes([ABORT]))[0] == 0
    assert radio.gate().last == NOTHING and radio.gate().left == 0


def test_a_stock_session_closed_with_a_sector_pending_is_cut_off(radio):                # S7's F3
    ch = changed(radio)
    assert radio.allow() and b"-" not in stock(radio, new(ch)[:1]) + [radio.stock(q) for q in stock_steps(*new(ch)[1])[:4]]
    radio.stock_end()
    assert radio.gate().last == CUT and is_new(radio, ch) == (True, False, False)
    assert radio.allow() and b"-" not in stock(radio, new(ch))
    radio.stock_end()
    assert radio.gate().last == DONE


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
