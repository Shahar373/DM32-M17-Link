"""ROUND 3: re-evaluation of earlier findings against the CURRENT composite, through the Gateway's production wrappers.
Every verdict here is measured, none is assumed. SYNTHETIC / HOST.
  R-TX-1  SDR transmitter samples (modem_tx) decode in the Gateway demodulator; same arguments, same samples
  IR-S4-8 a digital-zero gap between two calls no longer costs the second call (receiver reset in the middle of a burst)
  long-carrier false BUSY  a long non-M17 carrier reads BUSY while present and the channel returns to IDLE afterwards
  Q1 / G-5 firmware half answered (RELIABLE bit), Gateway half still open (covered in test_paths/test_roles)"""
import numpy as np
import pytest

from m17link_si import world
from m17link_si.world import OFF, RATE


def _hear(z, rate=RATE, off=OFF):
    from m17link_sdr import channel
    from m17link_vgw.radio.modem import M17Demodulator
    got = []
    dem = M17Demodulator(rate, off, got.append, receiver="modem", simulated=True)
    for c in channel.chunks(z.astype(np.complex64), "variable", seed=1):
        dem.feed(c)
    dem.flush()
    return got, dem


def test_r_tx_1_sdr_transmitter_vd_text_and_ack_decode_in_the_gateway_receiver_and_are_deterministic():
    from m17link_sdr.modem_tx import M17Transmitter
    tx = M17Transmitter(RATE, OFF)
    b1 = tx.vd_text("GW1TST", "4X5DEF", "שלום", 77, ackreq=True)
    b2 = tx.vd_text("GW1TST", "4X5DEF", "שלום", 77, ackreq=True)
    assert np.array_equal(b1.iq, b2.iq) and b1.meta["retry_owner"] == "caller"           # a retry is byte-identical; the SDR is not a retry owner
    pad = np.zeros(int(0.2 * RATE), np.complex64)
    got, _ = _hear(np.concatenate([pad, b1.iq, pad]))
    msgs = [f for f in got if f.kind == "text"]
    assert len(msgs) == 1 and msgs[0].text == "שלום" and msgs[0].vd_id == 77 and msgs[0].ackreq
    a = tx.vd_ack("4X5DEF", "GW1TST", 77, 0)
    got, dem = _hear(np.concatenate([pad, a.iq, pad]))
    acks = [f for f in got if f.kind == "ack"]
    assert len(acks) == 1 and acks[0].ack_for == 77 and acks[0].ack_result == 0 and dem.ack_rx_supported


def test_r_tx_1_gateway_adapter_and_sdr_transmitter_agree_on_the_wire_bytes():
    """Two independent builders of the same VD text (Gateway M17Modulator.vd_baseband, SDR modem_tx) are received identically."""
    from m17link_sdr.modem_tx import M17Transmitter, vd_text_wire
    from m17link_vgw.radio.modem import M17Modulator
    wire = vd_text_wire("בדיקה", 1234, dst="4X5DEF", ackreq=True)
    gw_iq = M17Modulator(RATE, OFF).iq(M17Modulator(RATE, OFF).vd_baseband("GW1TST", "4X5DEF", wire[1:]))
    sd_iq = M17Transmitter(RATE, OFF).vd_text("GW1TST", "4X5DEF", "בדיקה", 1234, ackreq=True).iq
    pad = np.zeros(int(0.2 * RATE), np.complex64)
    for z in (gw_iq, sd_iq):
        got, _ = _hear(np.concatenate([pad, z, pad]))
        t = [f for f in got if f.kind == "text"]
        assert len(t) == 1 and t[0].text == "בדיקה" and t[0].vd_id == 1234 and t[0].ackreq


@pytest.mark.parametrize("gap", [0.1, 0.3, 1.0])
def test_ir_s4_8_digital_zero_gap_keeps_both_calls(gap):
    """The 'noiseless gap' (a digital zero between two calls) is NOT what a real radio receiver produces, but a recorded or synthetic
    source can. Round 2 needed noisy gaps; PR #48 removed the receiver reset. Verified through the Gateway demodulator."""
    from m17link_vgw.radio.modem import M17Modulator
    from test_voice_chain import ptt_frames
    a, _ = ptt_frames(1.0, 3200, 1)
    b, _ = ptt_frames(1.0, 3200, 2)
    m = M17Modulator(RATE, OFF)
    z = np.concatenate([np.zeros(int(0.2 * RATE), np.complex64), m.voice_iq("4X1ABC", "GW1TST", a, 3200),
                        np.zeros(int(gap * RATE), np.complex64), m.voice_iq("4X9XYZ", "GW1TST", b, 3200),
                        np.zeros(int(0.2 * RATE), np.complex64)])
    got, _ = _hear(z)
    assert [f.voice_frames for f in got] == [a, b]


def test_long_non_m17_carrier_reads_busy_while_present_and_idle_after():
    """A 5 s unmodulated carrier (not M17). Before PR #48 the channel stayed BUSY after it ended (false BUSY would block the Gateway
    for ever). Safety direction kept: never IDLE while the carrier is present."""
    from m17link_sdr import rxfilter
    from m17link_vgw.radio.modem import M17Demodulator
    rate, off = 1_000_000.0, 50_000.0
    z = rxfilter.filtered_noise(int(14.0 * rate), rate, 200e3, lo_offset_hz=off, sigma=0.01, seed=4)
    n0, n1 = int(3.0 * rate), int(8.0 * rate)
    t = np.arange(n1 - n0) / rate
    z[n0:n1] += (0.3 * np.exp(2j * np.pi * (off + 1500.0) * t)).astype(np.complex64)
    dem = M17Demodulator(rate, off, lambda f: None, receiver="modem", simulated=True)
    during, after = [], []
    step = int(0.25 * rate)
    for i in range(0, len(z), step):
        dem.feed(z[i:i + step])
        s = dem.channel_state()
        if n0 + int(1.0 * rate) <= i + step <= n1:
            during.append(s.busy)
        if i >= n1 + int(4.0 * rate):
            after.append(s.busy)
    assert during and all(b is not False for b in during)                      # never IDLE (clear) while the carrier is on the air
    assert after and after[-1] is False and after.count(False) >= len(after) // 2   # and the channel clears afterwards


@pytest.mark.parametrize("defs", [["-DM17L_RELIABLE=1", "-DM17L_DATAONLY=1", "-DM17L_APPS_POSREP=1"], ["-DM17L_RELIABLE=1", "-DM17L_DATAONLY=0"],
                                  ["-DM17L_RELIABLE=0", "-DM17L_DATAONLY=0"]])
def test_composite_firmware_apps_compile_in_the_supported_configurations(defs):
    """HOST. The composite merges PR #45 and PR #46, which both edit m17l_apps_poll(); the resolution is documented in
    tools/system_integration/resolutions/. The merged file must compile (-Wall -Werror) in every supported configuration.
    (DATA ONLY needs RELIABLE and POSREP: without them PR #46 itself does not compile, reported as F-4.)"""
    import os
    import shutil
    import subprocess
    if not shutil.which("gcc"):
        pytest.skip("no gcc")
    t = os.environ["SI_TREE"]
    r = subprocess.run(["gcc", "-fsyntax-only", "-Wall", "-Werror", *defs, f"-I{t}/firmware/apps", f"-I{t}/firmware/host_interface",
                        f"-I{t}/host/kiss/include", f"-I{t}/core/include", f"{t}/firmware/apps/m17l_apps.c"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:800]
