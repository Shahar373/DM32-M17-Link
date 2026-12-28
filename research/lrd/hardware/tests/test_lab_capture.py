# SPDX-License-Identifier: MIT
"""The laboratory capture, end to end on this computer: the firmware's own ring, lock and command code (compiled here) behind a
simulated cable, read by the host tool, written and checked as LRD-CAPTURE-V1. HOST and SIMULATION, never a radio."""
import ctypes
import json
import re
import struct
import sys
from pathlib import Path

import pytest

HW = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HW / "lab-host"), str(HW / "capture-v1")]
import lrdcap  # noqa: E402
import lrdhost  # noqa: E402
import simradio  # noqa: E402
from lrdhost import Assembler, Block, Lab, LabError  # noqa: E402

LAB = HW / "firmware-lab"


@pytest.fixture(scope="session")
def lib(tmp_path_factory):
    return simradio.build(tmp_path_factory.mktemp("lab"))


def counter(k):
    return [((k * 256 + i) * 40503 & 0xFFFF) - 32768 for i in range(256)]


def cut(values):
    return lambda k: (list(values[k * 256:k * 256 + 256]) + [0] * 256)[:256]


def grab(lib, source=counter, mode="quiet", baud=115200, seconds=None, **kw):
    radio = simradio.SimRadio(source, lib=lib, **kw)
    r = lrdhost.capture(Lab(radio), mode=mode, baud=baud, seconds=seconds, source="host_test", capture_id="t")
    assert not [f for f in lrdcap.check_meta(r.meta, r.raw) if f[0].startswith("E_")]
    assert radio.locks() == [0, 0, 0]
    return r, radio


def halves(source, numbers):
    return b"".join(lrdcap.to_bytes(source(k)) for k in numbers)


# ---------------------------------------------------------------- what goes in comes out
@pytest.mark.parametrize("mode,baud,seconds,n", [
    ("quiet", 115200, None, 159), ("window", 115200, None, None), ("continuous", 230400, 12, 375), ("continuous", 250000, 12, 375),
    ("continuous", 375000, 12, 375), ("continuous", 750000, 12, 375), ("quiet", 750000, 1, 32), ("quiet", 250000, None, 159)])
def test_every_sample_once_in_order(lib, mode, baud, seconds, n):
    r, radio = grab(lib, mode=mode, baud=baud, seconds=seconds)
    n = n or lrdhost.plan(baud)["window_halves"]
    assert r.raw == halves(counter, range(n))
    assert r.meta["discontinuities"] == [] and r.meta["dropped_samples"] == 0 and r.meta["overrun_count"] == 0
    assert radio.g("sim_baud").value == 115200 and radio.g("sim_tap", ctypes.c_int).value == 0      # left as it was found


def random_values():
    g = lrdcap.Rng(7)
    return [(g.u64() & 0xFFFF) - 32768 for _ in range(256 * 40)]


@pytest.mark.parametrize("name,values", [
    ("limits", [32767, -32768] * (128 * 40)), ("all low", [-32768] * 256 * 40), ("all high", [32767] * 256 * 40),
    ("random", random_values()), ("clicks", list(lrdcap.noise_clicks(256 * 40, 5)))])
def test_values_are_untouched(lib, name, values, tmp_path):
    r, _ = grab(lib, cut(values), seconds=40 * 0.032)
    assert list(lrdcap.from_bytes(r.raw)) == list(values[:256 * 40])
    o = r.meta["extensions"]["lrd_lab"]["observed"]
    assert (o["min"], o["max"]) == (min(values), max(values)) and o["at_plus_32767"] == values.count(32767)
    lrdcap.write(tmp_path / "t", r.raw, r.meta)
    assert lrdcap.validate(tmp_path / "t") == []
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(json.loads((tmp_path / "t" / "capture.json").read_text()), json.loads((HW / "capture-v1" / "capture.schema.json").read_text()))


# ---------------------------------------------------------------- the cable's faults lose nothing
def flip(at):
    return lambda n, f: f[:at % len(f)] + bytes((f[at % len(f)] ^ 0x40,)) + f[at % len(f) + 1:]


@pytest.mark.parametrize("name,damage", [
    ("a bit", lambda n, f: flip(n * 37)(n, f) if n % 7 == 5 else f), ("a frame", lambda n, f: b"" if n % 9 == 6 else f),
    ("a tail", lambda n, f: f[:100] if n % 11 == 8 else f), ("a header", lambda n, f: f[3:] if n % 13 == 9 else f),
    ("the last of a burst", lambda n, f: b"" if len(f) > 500 and f[17] == 0 and n % 3 == 0 else f),
    ("the first of a burst", lambda n, f: b"" if len(f) > 500 and f[17] == 7 and n % 4 == 0 else f)])
def test_damage_is_asked_for_again(lib, name, damage):
    r, _ = grab(lib, damage=damage)
    assert r.raw == halves(counter, range(159)) and r.meta["discontinuities"] == []
    assert r.link["retries"] > 0


@pytest.mark.parametrize("kw", [{"read_chunk": 37}, {"read_chunk": 1}, {"write_chunk": 3}, {"write_chunk": 1}, {"adapter_s": 0.001}, {"adapter_s": 0.02}])
def test_partial_reads_short_writes_and_slow_adapters(lib, kw):
    seconds = 1 if kw.get("read_chunk") == 1 else None
    r, _ = grab(lib, mode="window", seconds=seconds, **kw)
    n = 32 if seconds else lrdhost.plan(115200)["window_halves"]
    assert r.raw == halves(counter, range(n)) and r.meta["discontinuities"] == []
    assert ("write_chunk" not in kw) or r.link["short_writes"] > 0


# ---------------------------------------------------------------- real losses are said, with their size
def expect(meta, gaps):
    assert [(d["sample_index"], d["missing_samples"], d["reason"]) for d in meta["discontinuities"]] == gaps


def test_a_full_ring_is_an_overrun_of_known_size(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    lab = Lab(radio)
    lab.set_baud(750000)
    lab.start(0)
    for _ in range(4):
        radio.sleep(50.1 * 0.032)
        lab.info()                          # or the rate would fall back              # 41 more than the ring holds
    asm = Assembler()
    for _ in range(40):
        for b in lab.read(asm.next or 0) or ():
            asm.add(b)
    numbers = [struct.unpack_from("<h", asm.raw, 512 * i)[0] for i in range(asm.blocks)]
    lost = asm.gaps[0]["missing_samples"] // 256
    assert asm.gaps == [{"sample_index": 159 * 256, "missing_samples": lost * 256, "reason": "overrun"}] and lost >= 41
    assert numbers == [counter(k)[0] for k in [*range(159), *range(159 + lost, 159 + lost + asm.blocks - 159)]]
    i = lab.info()
    assert (i["lost"], i["overruns"]) == (lost, 1)


def test_an_interrupt_that_never_ran(lib):
    r, _ = grab(lib, seconds=20 * 0.032, skip=(5, 9, 10))
    expect(r.meta, [(5 * 256, 256, "overrun"), (8 * 256, 512, "overrun")])
    assert r.raw == halves(counter, [0, 1, 2, 3, 4, 6, 7, 8, *range(11, 20)]) and r.meta["dropped_samples"] == 768


def test_the_copy_set_up_again_is_a_loss_of_unknown_size(lib):
    r, _ = grab(lib, seconds=20 * 0.032, restart_at=(7,))
    expect(r.meta, [(7 * 256, None, "source_restart")])
    assert r.meta["dropped_samples"] is None


def test_an_interrupt_that_names_no_half(lib):
    r, _ = grab(lib, seconds=20 * 0.032, no_half=(4,))
    expect(r.meta, [(4 * 256, None, "unknown")])


def test_a_retune_during_a_capture_is_said(lib):
    r, _ = grab(lib, seconds=20 * 0.032, retune=(6,))
    expect(r.meta, [(6 * 256, None, "source_restart")])
    assert r.meta["center_frequency_hz"] is None and r.raw == halves(counter, range(20))
    radio = simradio.SimRadio(counter, lib=lib)
    lab = Lab(radio)
    lab.start(0)
    with pytest.raises(LabError, match="refused"):      # and the computer cannot cause one
        lab.tune(145000000)


def test_a_capture_that_gets_stuck_holds_nothing(lib):
    for limit in (159, 60000):
        radio = simradio.SimRadio(counter, lib=lib, stuck_from=10)
        lab = Lab(radio)
        lab.set_baud(250000)
        lab.start(limit)
        radio.sleep(9)
        assert radio.g("sim_baud").value == 115200
        radio.sleep(31)
        assert radio.g("sim_tap", ctypes.c_int).value == 0
    with pytest.raises(LabError, match="no more samples"):
        lrdhost.capture(Lab(simradio.SimRadio(counter, lib=lib, stuck_from=10)), mode="quiet", source="host_test", capture_id="t")


def test_late_interrupts_are_no_loss(lib):
    late = {3: 9000, 4: 0, 10: 31000, 11: 200, 12: 15000}
    r, _ = grab(lib, seconds=2, jitter_us=lambda k: late.get(k, k * 37 % 500))
    assert r.meta["discontinuities"] == [] and r.raw == halves(counter, range(63))


def test_a_half_that_comes_twice_is_not_explained(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    lab = Lab(radio)
    lab.info()
    lab.start(0)
    radio.sleep(3.5 * 0.032)
    radio.k += 1                            # the chip names the other half than it should, with no time gone
    radio.tap_t0 -= 0.032
    radio.sleep(3 * 0.032)
    asm = Assembler()
    for b in lab.read(0):
        asm.add(b)
    assert [(g["missing_samples"], g["reason"]) for g in asm.gaps] == [(None, "unknown")] and lab.info()["parity"] == 1


def test_a_loss_the_radio_does_not_know_of_is_the_transports():
    a = Assembler()
    for s in (3, 4, 7):
        a.add(Block(s, s * 32000, 0, 0, 1, bytes(512)))
    assert a.gaps == [{"sample_index": 512, "missing_samples": 512, "reason": "transport"}]
    with pytest.raises(LabError):
        a.add(Block(5, 0, 0, 0, 1, bytes(512)))


def test_numbers_and_the_clock_go_round(lib):
    first = 2**32 - 6
    radio = simradio.SimRadio(counter, lib=lib, first_seq=first)
    radio.t = 2**32 / 1e6 - 0.2             # the microsecond clock turns over too
    radio.radio_busy_until = 0
    lab, asm = Lab(radio), Assembler()
    lab.info()
    lab.start(20)
    radio.sleep(1)
    asm.next, nxt = None, first
    for _ in range(10):
        for b in lab.read(nxt) or ():
            asm.add(b)
        nxt = asm.next if asm.next is not None else nxt
    assert asm.gaps == [] and asm.first.seq == first and asm.last.seq == 13 and bytes(asm.raw) == halves(counter, range(20))
    assert max(map(abs, asm.jitter)) <= 1


def test_the_ring_against_a_model(lib, tmp_path):
    """Random halves, losses, restarts and reads: every number and flag the ring gives, against twenty lines of Python."""
    so = tmp_path / "r.so"
    so.write_bytes(Path(lib).read_bytes())
    c = ctypes.CDLL(str(so))

    class B(ctypes.Structure):
        _fields_ = [("seq", ctypes.c_uint32), ("t", ctypes.c_uint32), ("flags", ctypes.c_uint16), ("r", ctypes.c_uint16), ("s", ctypes.c_int16 * 256)]
    c.lrdcap_peek.restype = ctypes.POINTER(B)
    ring, cap = (B * 5)(), ctypes.byref(ctypes.c_uint8.in_dll(c, "lrd_cap"))
    assert c.lrdcap_init(cap, ring, ctypes.sizeof(ring))
    c.lrdcap_start(cap, 0, 0)
    g = lrdcap.Rng(3)

    def rnd(n):
        return g.u64() % n
    held, seq, k, pend, seen, now, parity = [], 0, 0, 0, 0, 0, 0
    for step in range(6000):
        what = rnd(20)
        if what < 12:
            missed = rnd(3) + 1 if what == 0 and k else 0
            restart = what == 1 and k > 0
            k += missed
            now += 32000 * (missed + 1)
            parity = parity + missed + 1 & 1
            if restart:
                pend |= 4                   # the clock starts over: what was missed is not counted
                missed = 0
            if missed:
                seq, pend = seq + missed, pend | 2
            s = (ctypes.c_int16 * 256)(*([step - 3000] * 256))
            kept = c.sim_half(s, ctypes.c_uint32(now + rnd(3000) & 0xFFFFFFFF), parity, int(restart))
            assert kept == (len(held) < 5)
            if kept:
                held.append((seq, pend, step - 3000))
                pend = 0
            else:
                pend |= 1
            seq, k = seq + 1, k + 1
        elif what < 14:
            c.sim_no_half()
            pend |= 16
        elif held:
            assert c.lrdcap_waiting(cap) == len(held)
            for i, (q, f, v) in enumerate(held):
                b = c.lrdcap_peek(cap, i).contents
                assert (b.seq, b.flags, b.s[0], b.s[255]) == (q, f, v, v)
                seen += 1
            assert not c.lrdcap_peek(cap, len(held))
            upto = held[rnd(len(held))][0] + rnd(2)
            c.lrdcap_free_before(cap, ctypes.c_uint32(upto))
            held = [h for h in held if h[0] >= upto]
    assert seen > 2000 and seq > 3000


# ---------------------------------------------------------------- the link's behavior
def test_the_simulator_catches_a_host_that_talks_over_the_radio(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    radio.write(lrdhost.frame(lrdhost.LRD, 1, b"\0"))
    with pytest.raises(simradio.BothAtOnce):
        radio.write(lrdhost.frame(lrdhost.LRD, 2, b"\0"))


def test_no_byte_on_the_cable_during_a_quiet_capture(lib):
    r, radio = grab(lib)
    start = next(t for t, cmd, p in radio.requests if p[:1] == b"\x01" and cmd == lrdhost.LRD)
    after = next(t for t, cmd, p in radio.requests if t > start)
    assert after - start > 159 * 0.032


def test_a_rate_the_cable_does_not_carry(lib):
    radio = simradio.SimRadio(counter, lib=lib, garbled_rates=(750000,))
    lab = Lab(radio)
    with pytest.raises(LabError, match="115200 again"):
        lab.set_baud(750000)
    assert lab.baud == 115200 and lab.info()["baud_code"] == 0
    lab.set_baud(250000)                    # and another may still work
    assert lab.info()["baud_code"] == 2


def test_the_radio_stops_by_itself_when_the_computer_is_gone(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    lab = Lab(radio)
    lab.set_baud(250000)
    lab.start(0)
    lab.afc(False)
    assert radio.fd(0x73) == 0x6691
    radio.sleep(3.2)
    assert radio.g("sim_baud").value == 115200 and radio.g("sim_tap", ctypes.c_int).value == 1
    radio.sleep(31)
    assert radio.g("sim_tap", ctypes.c_int).value == 0 and radio.fd(0x73) == 0x6681
    radio.set_baud(115200)
    assert Lab(radio).info()["tap"] is False


def test_the_registers_that_the_review_asked_for_are_read(lib):
    regs = Lab(simradio.SimRadio(counter, lib=lib)).regs()
    assert {f"fd6818:0x{a:02X}" for a in (0x43, 0x48, 0x4B, 0x73, 0x7E)} <= regs.keys()


def test_a_setting_that_moves_during_the_capture_is_named(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    r = lrdhost.capture(Lab(radio), mode="quiet", seconds=1, source="host_test", capture_id="t")
    assert r.meta["extensions"]["lrd_lab"]["settings_changed_during_capture"] == [] and r.meta["afc_state"]["state"] == "on"

    def moves(k):
        radio.fd(0x73, 0x6691)              # not by us: the AFC bit
        radio.fd(0x67, 0x0123 + k)          # a meter moves all the time
        return counter(k)
    radio.source = moves
    r = lrdhost.capture(Lab(radio), mode="quiet", seconds=1, source="host_test", capture_id="t")
    assert r.meta["extensions"]["lrd_lab"]["settings_changed_during_capture"] == ["fd6818:0x73"] and r.meta["afc_state"]["state"] == "unknown"


def test_a_cable_that_damages_everything_ends_the_capture(lib):
    radio = simradio.SimRadio(counter, lib=lib, damage=lambda n, f: f[:40] if len(f) > 500 else f)
    with pytest.raises(LabError, match="damages"):
        lrdhost.capture(Lab(radio), mode="quiet", seconds=1, source="host_test", capture_id="t")
    assert radio.g("sim_tap", ctypes.c_int).value == 0


def test_a_second_capture_and_a_stop_start_from_nothing(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    lab = Lab(radio)
    for _ in range(3):
        r = lrdhost.capture(lab, mode="quiet", seconds=1, source="host_test", capture_id="t")
        assert r.raw == halves(counter, range(32))


def test_not_on_a_dmr_channel_and_busy(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    radio.g("sim_dmr", ctypes.c_int).value = 0
    with pytest.raises(LabError, match="refused"):
        Lab(radio).start(5)
    radio.g("sim_state", ctypes.c_int).value = 1
    with pytest.raises(LabError, match="busy"):
        Lab(radio).start(5)


def test_afc_bit_alone_and_back(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    before = [radio.fd(r) for r in range(128)]
    r = lrdhost.capture(Lab(radio), mode="quiet", seconds=1, afc_off=True, source="host_test", capture_id="t")
    assert r.meta["afc_state"]["state"] == "off" and r.meta["extensions"]["lrd_lab"]["afc_register_before_after"] == ["0x6681", "0x6691"]
    assert [radio.fd(r) for r in range(128)] == before


def test_continuous_is_refused_where_the_rate_does_not_carry_it(lib):
    with pytest.raises(LabError, match="without a loss"):
        lrdhost.capture(Lab(simradio.SimRadio(counter, lib=lib)), mode="continuous", seconds=60, baud=115200, source="host_test", capture_id="t")
    assert [lrdhost.plan(b)["continuous"] for b in lrdhost.BAUDS] == [False, True, True, True, True]


# ---------------------------------------------------------------- the transmitter
def test_the_locks(lib, tmp_path):
    so = tmp_path / "l.so"
    so.write_bytes(Path(lib).read_bytes())
    c = ctypes.CDLL(str(so))
    c.lrdlock_pin.restype = c.lrdlock_rf.restype = ctypes.c_bool
    denied = [p for p in range(96) if not c.lrdlock_pin(p, True)]
    assert denied == [0x23, 0x37] and all(c.lrdlock_pin(p, False) for p in range(96))
    allowed = [v for v in range(65536) if c.lrdlock_rf(0x30, v)]
    assert allowed == [0x0000, 0x0200, 0xBFF1]
    assert all(c.lrdlock_rf(r, 0xC1FE) for r in range(128) if r != 0x30)
    n = (ctypes.c_uint32 * 3)()
    c.sim_locks(n)
    assert list(n) == [2, 65536 - 3, 0]


def test_only_these_requests_are_answered(lib):
    radio = simradio.SimRadio(counter, lib=lib)
    lab = Lab(radio)
    answered = []
    for cmd in range(1, 0x80):
        for op in range(256) if cmd == lrdhost.RADIO else (0, 1, 2, 4, 0xFF):
            for tail in (b"", b"\1\xFF\0\0\0\0", b"\0\0\0\0\0\0"):
                if cmd != lrdhost.LRD and lab.link.request(cmd, bytes((op,)) + tail)[0] != lrdhost.REFUSED:
                    answered.append((cmd, op if cmd == lrdhost.RADIO else None))
        radio.t += 1
    assert set(answered) == {(c, None) for c in (1, 2, 3, 8, 9, 0x0B)} | {(0x0A, 4), (0x0A, 5), (0x0A, 31)}
    # of the mode operation only DMR: not FM, M17 or "keep"
    assert [m for m in range(256) if lab.link.request(lrdhost.RADIO, bytes((31, m, 255, 0)))[0] == 0] == [1]
    assert radio.locks() == [0, 0, 0]


def test_only_an_image_that_names_itself(lib, monkeypatch):
    lab = Lab(simradio.SimRadio(counter, lib=lib))
    assert lab.version()["lab"] == re.search(r'LRDMARK_NAME\s+"(.+)"', (LAB / "src" / "lab" / "lrdmark.h").read_text()).group(1)
    monkeypatch.setattr(Lab, "version", lambda self: {"git": "56417e3e"})
    with pytest.raises(LabError, match="laboratory image"):
        lrdhost.capture(lab, mode="quiet", seconds=1, source="host_test", capture_id="t")


def test_no_capture_when_the_transmitter_does_not_look_off(lib):
    for addr, v in ((0x14100000, 1 << 3), (0x14100000, 1 << 23), (0x140F000C, 1), (0x11000560, 1), (0x14100004, 0)):
        radio = simradio.SimRadio(counter, lib=lib)
        radio.reg(addr)[0] = v
        with pytest.raises(LabError, match="not started"):
            lrdhost.capture(Lab(radio), mode="quiet", seconds=1, source="host_test", capture_id="t")
        assert not any(cmd == lrdhost.LRD and p[0] == lrdhost.START for _, cmd, p in radio.requests)
    radio = simradio.SimRadio(counter, lib=lib)
    radio.fd(0x30, 0xC1FE)
    with pytest.raises(LabError, match="state"):
        lrdhost.capture(Lab(radio), mode="quiet", seconds=1, source="host_test", capture_id="t")


@pytest.mark.parametrize("gone", ["gpio_b:0x00", "gpio_b:0x04", "dac:0x0C", "hrc7000:0x560", "fd6818:0x30"])
def test_a_register_that_is_missing_is_no_silent_transmitter(lib, monkeypatch, gone):
    """S7's LK-2: an incomplete answer was read as 0, and first-boot said "transmitter off" """
    radio, lines, whole = simradio.SimRadio(counter, lib=lib), [], Lab.regs
    lab = Lab(radio)
    lab.version = lambda: {"lab": "lrd-rx-only", "ver": "t"}
    assert gone in whole(lab)
    monkeypatch.setattr(Lab, "regs", lambda self: {k: v for k, v in whole(self).items() if k != gone})
    assert lrdhost.first_look(lab, lines.append) == 1 and "FAIL" in lines[-1] and gone in lines[-1]
    with pytest.raises(LabError, match="not started"):
        lrdhost.capture(Lab(radio), mode="quiet", seconds=1, source="host_test", capture_id="t")


def test_no_real_port_without_the_owners_word(capsys, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "serial", None)        # and none could open in this test anyway
    assert lrdhost.main(["capture", str(tmp_path / "x"), "--port", "COM99"]) == 2
    assert "owner's approval" in capsys.readouterr().err and not (tmp_path / "x").exists()


def test_the_real_port_goes_through_the_projects_lease(monkeypatch, tmp_path):
    """With a stand-in for pyserial: nothing is opened. HOST."""
    seen = []

    class Serial:
        dtr = rts = port = None
        in_waiting = 0

        def __init__(self, *a, **k):
            seen.append("made")

        def open(self):
            seen.append(("open", self.port, self.dtr, self.rts))
            if self.port.endswith("bad"):
                raise OSError("no such port")

        def close(self):
            seen.append("closed")
    monkeypatch.setitem(sys.modules, "serial", type(sys)("serial"))
    sys.modules["serial"].Serial = Serial
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    sdk = str(HW.parents[2] / "host" / "sdk" / "python")
    monkeypatch.syspath_prepend(sdk)
    from m17link.devlock import DeviceBusy
    from m17link.lease import hold_port, read_sidecar
    p = lrdhost.RealPort("/dev/ttyFAKE9", sdk, True)
    assert seen == ["made", ("open", "/dev/ttyFAKE9", False, False)]
    with pytest.raises(DeviceBusy):         # the gateway or Studio now finds it taken
        with hold_port("/dev/ttyFAKE9", "studio", "t", wait_s=0):
            pass
    p.close()
    with hold_port("/dev/ttyFAKE9", "studio", "t", wait_s=0):
        with pytest.raises(DeviceBusy):     # and we find it taken: never stolen
            lrdhost.RealPort("/dev/ttyFAKE9", sdk, True)
    with pytest.raises(OSError):
        lrdhost.RealPort("/dev/ttyFAKEbad", sdk, True)
    with hold_port("/dev/ttyFAKEbad", "studio", "t", wait_s=0):
        pass                                # a failed open leaves no lock
    assert read_sidecar(str(tmp_path), "ttyFAKE9") is None


# ---------------------------------------------------------------- what the overlay may touch
def test_every_added_line_is_behind_the_switch():
    """Production's images are compared byte for byte by build_lab.sh; this is the same said of the source."""
    name, depth, bad = None, 0, []
    for ln in (LAB / "hooks.patch").read_text().splitlines():
        if ln.startswith("+++ "):
            name, depth = ln[6:], 0
            continue
        if ln.startswith("@@"):
            depth = 0
            continue
        assert not (ln.startswith("-") and not ln.startswith("---")), f"{name}: a line of FP3.1 removed: {ln}"
        if not ln.startswith("+"):
            continue
        t = ln[1:].strip()
        if t in ("#if CONFIG_M17LINK_LRD_LAB", "ifeq ($(CONFIG_M17LINK_LRD_LAB),y)"):
            depth += 1
        elif t in ("#endif", "endif") and depth:
            depth -= 1
        elif depth == 0 and t and not t.startswith(("#", "//")):
            bad.append((name, t))
        elif depth and re.match(r"(ifneq|#if)\b", t):
            depth += 1
    assert bad == [("config/features.mk", "CONFIG_M17LINK_LRD_LAB ?= n"),
                   ("config/features.mk", "FEATURE_DEFS += $(if $(filter y,$(CONFIG_M17LINK_LRD_LAB)),-DCONFIG_M17LINK_LRD_LAB=1)")] or \
        [b for b in bad if b[0] != "core/config.h"] == bad[-2:]


def test_the_profile_has_no_way_to_transmit_or_store():
    v = dict(ln.split("=", 1) for ln in (LAB / "PROFILE").read_text().splitlines() if ln and not ln.startswith("#"))
    assert all(v["CONFIG_" + k] == "y" for k in ("M17LINK_LRD_LAB", "M17LINK_RX_ONLY", "M17LINK_NO_TX_PATH", "M17LINK_HOST_TX_IDLE"))
    assert all(v["CONFIG_" + k] == "n" for k in ("STUB_ENTRY", "CPS_OPENFW", "HOTSPOT", "APRS", "GPS", "DMR_EMERGENCY", "DMR_SMS", "DMR_ARS", "DMR_LRRP", "DMR_GPS",
                                                 "SCAN", "BATTERY_SAVE", "NET_PPP", "M17_VOICE", "M17_PACKET"))


def test_first_look(lib):
    radio, lines = simradio.SimRadio(counter, lib=lib), []
    lab = Lab(radio)
    lab.version = lambda: {"lab": "lrd-rx-only", "ver": "t"}            # the VERSION text itself is the firmware's (tests/proto_check.c)
    assert lrdhost.first_look(lab, lines.append) == 0 and "PASS" in lines[-1]
    radio.reg(0x14100000)[0] = 1 << 23
    assert lrdhost.first_look(lab, lines.append) == 1 and "VHF PA select is high" in lines[-1]
    lab.version = lambda: {"ver": "t"}
    assert lrdhost.first_look(lab, lines.append) == 1 and "NOT the laboratory image" in lines[-1]


@pytest.mark.parametrize("ask, blocks", [(5, 157), (5.024, 157), (1, 32), (0.032 * 40, 40), (None, 159)])
def test_never_shorter_than_asked(lib, ask, blocks):
    """LRD-S2 needs 5 s without a gap: 156 blocks are 4.992."""
    r, _ = grab(lib, seconds=ask)
    assert r.meta["sample_count"] == blocks * 256 and r.meta["discontinuities"] == []
