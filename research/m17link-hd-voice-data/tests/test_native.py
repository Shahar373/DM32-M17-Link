# SPDX-License-Identifier: MIT
"""The C port that the firmware profile compiles, on this computer: bit-exact with the Python prototype and its golden vectors, then the receiver."""
import re
import ctypes as C
import hashlib
import json
import subprocess

import make_vectors as MV
import numpy as np
import pytest
from conftest import HERE
from hdlab import fec, hdproto as H, native as N
from hdlab.voiceframe import IMBE_ORDER, SCHEMES

if not (N.BUILD / "libhd.so").exists():
    pytest.skip("run native/build.sh", allow_module_level=True)
VEC = json.loads((HERE / "vectors/hd_v1.json").read_text())
FRAME = {f["name"]: f for f in VEC["frames"]}
DST, SRC, SES = MV.DST, MV.SRC, MV.SES
ROOT = HERE.parents[1]
IMBE = SCHEMES["imbe_uep_k7"]


def pairs(n, seed=3):
    return np.random.default_rng(seed).integers(0, 2, (n, 176)).astype(np.uint8)


def frames(sym):
    """A burst without its preamble, cut into frames, as modem values."""
    s = sym[192:]
    return [s[i:i + 192] * 32. for i in range(0, s.size - 191, 192)]


def name(f):
    w = np.sign(f[:8])
    return next((k for k in ("header", "voice", "eot") if (w == np.sign(H.sync_symbols(k))).all()), None)


def run(rx, fr, noise=0., seed=1, lose=()):
    g = np.random.default_rng(seed)
    kept = []
    for i, f in enumerate(fr):
        n = name(f)
        if i in lose:
            f, n = g.normal(0, 60, 192), None
        kept.append(rx.unit(f + g.normal(0, noise, 192) if noise else f, n, 40000 * (i + 1)))
    return kept


def kinds(ev):
    return [e["event"] for e in ev]


# --- golden vectors -------------------------------------------------------------------------------------------------------------------------------

def test_tables():
    assert bytes((C.c_uint8 * 46).in_dll(N.lib(), "m17hd_white")).hex() == VEC["whitening"]
    assert tuple((C.c_uint8 * 88).in_dll(N.lib(), "m17hd_imbe_order")) == tuple(IMBE_ORDER)
    at, il = 0, []
    for k in range(368):
        il.append(at)
        at = N.lib().m17hd_il_next(at, k)
    assert il == list(H.IL) and N.lib().m17hd_crc16(b"123456789", 72) == VEC["crc16_check"]["crc"]


def test_encoder_reproduces_the_golden_frames_and_the_golden_burst():
    assert MV.pack(N.header(DST, SRC, session=SES)) == FRAME["voice header"]["symbols"]
    assert MV.pack(N.header(DST, SRC, kind=1, codec=2, flags=2, session=SES, meta=bytes(range(1, 13)))) == FRAME["data header"]["symbols"]
    assert N.record(DST, SRC).hex() == VEC["late_entry_record"]
    f = FRAME["voice frame, codec 1, position 3"]
    bits = np.unpackbits(np.frombuffer(bytes.fromhex(f["voice_bits"]), np.uint8))
    sig = 3 << 12 | H.bint(H.record(DST, SRC, 1)[36:48])
    assert MV.pack(N.voice(bits, sig)) == f["symbols"]
    b = N.burst(DST, SRC, [np.full(176, i & 1, np.uint8) for i in range(12)], SES)
    g = VEC["bursts"][1]
    assert b.size == g["symbols"] and hashlib.sha256(bytes.fromhex(MV.pack(b))).hexdigest() == g["sha256_of_dibits"]


def test_receiver_decodes_the_golden_frames():
    L, lvl, off = N.llr(MV.unpack(FRAME["voice header"]["symbols"]) * 32, "header")
    assert (lvl, off) == (96 * 16, 0)
    b, e = N.header_decode(L)
    assert np.packbits(b).tobytes().hex() == FRAME["voice header"]["info"] and e == 0
    f = FRAME["voice frame, codec 1, position 3"]
    v, sig, e = N.voice_decode(N.llr(MV.unpack(f["symbols"]) * 32, "voice")[0])
    assert np.packbits(v).tobytes().hex() == f["voice_bits"] and sig >> 12 == 3 and e == 0


@pytest.mark.parametrize("length", [1, 2, 9, 10, 11, 25])
def test_whole_bursts_equal_the_prototype(length):
    p = pairs(length, length)
    assert (N.burst(DST, SRC, p, 77) == H.voice_burst(DST, SRC, 1, list(p), 77)).all()


@pytest.mark.parametrize("sigma", [8, 20, 30, 45])
def test_viterbi_equals_the_prototype_on_noisy_likelihoods(sigma):
    """Same integers into both decoders: the same bits and the same error count, right or wrong."""
    g = np.random.default_rng(sigma)
    wh = 1 - 2 * H.WH.astype(int)
    wrong = 0
    for i in range(40):
        v, s = g.integers(0, 2, 176).astype(np.uint8), g.integers(0, 2, 16).astype(np.uint8)
        L = np.clip(np.round((1 - 2. * IMBE.encode(v, s)[0]) * 24 + g.normal(0, sigma, 368)), -126, 126)
        pv, ps, pe = IMBE.decode(L)
        cv, cs, ce = N.voice_decode(L * wh)
        assert (pv[0] == cv).all() and H.bint(ps[0]) == cs and pe[0] == ce
        wrong += (cv != v).any()
        info = g.integers(0, 2, 240).astype(np.uint8)
        L = np.clip(np.round((1 - 2. * H.code(info)) * 24 + g.normal(0, sigma, 368)), -126, 126)
        assert (H.decode(L, 240) == N.header_decode(L * wh)[0]).all()
    assert wrong == 0 if sigma == 8 else sigma < 45 or wrong > 0      # the last level breaks the code: equality holds on failures too


# --- level and offset ---------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("gain,offset", [(1, 0), (.7, 0), (1.25, 0), (1, 25), (.8, -20), (1.1, 15)])
def test_level_and_offset_are_recovered(gain, offset):
    f = MV.unpack(FRAME["voice frame, codec 1, position 3"]["symbols"]) * 32 * gain + offset
    L, lvl, off = N.llr(np.clip(np.round(f), -127, 127), "voice")
    assert abs(lvl / 16 - 96 * gain) < 3 and abs(off / 16 - offset) < 2
    assert N.voice_decode(L)[2] == 0


def test_a_level_no_transmission_has_is_refused():
    f = MV.unpack(FRAME["voice frame, codec 1, position 3"]["symbols"])
    assert N.llr(np.round(f * 6), "voice") is None
    assert N.llr(np.zeros(192), "voice") is None


# --- the receiver -------------------------------------------------------------------------------------------------------------------------------

def test_a_call_from_its_header():
    p = pairs(23)
    rx = N.Rx()
    kept = run(rx, frames(N.burst(DST, SRC, p)))
    ev = rx.events()
    assert kinds(ev) == ["header"] + ["voice"] * 23 + ["end"] and ev[0] | {} == {"event": "header", "dst": DST, "src": SRC, "codec": 1}
    assert (np.stack([e["bits"] for e in ev[1:-1]]) == p).all() and ev[-1]["why"] == "last" and rx.stats()["last_n"] == 23
    assert kept[:25] == [True] * 25


@pytest.mark.parametrize("skip", range(2, 14))
def test_late_entry_is_silent_until_the_record_is_complete(skip):
    p = pairs(40)
    fr = frames(N.burst(DST, SRC, p))
    rx = N.Rx()
    run(rx, fr[skip:])
    ev = rx.events()
    assert kinds(ev) == ["late_entry"] + ["voice"] * (40 - (skip - 2) - 9) + ["end"]       # nine frames unheard, the tenth completes it
    assert (ev[1]["bits"] == p[skip - 2 + 9]).all() and (ev[0]["dst"], ev[0]["src"]) == (DST, SRC) and rx.stats()["muted"] == 9


def test_the_second_header_copy_adds_to_the_first():
    fr = frames(N.burst(DST, SRC, pairs(3)))
    one = both = 0
    for s in range(60):
        rx = N.Rx()
        run(rx, fr[:2], noise=33, seed=s)
        st = rx.stats()
        both += st["headers"] > 0
        one += st["headers"] > 0 and st["header_combined"] == 0
    assert both > one + 5
    rx = N.Rx()                 # the first copy of one call and the second of another, 80 ms apart, are not added
    rx.unit(np.random.default_rng(1).normal(0, 50, 192), "header", 0)
    rx.unit(fr[1], "header", 80000)
    assert rx.stats()["header_combined"] == 0


def test_a_fade_conceals_and_the_call_goes_on():
    p = pairs(40)
    rx = N.Rx()
    run(rx, frames(N.burst(DST, SRC, p)), lose=(12, 13, 14, 15))
    ev, st = rx.events(), rx.stats()
    v = [e for e in ev if e["event"] in ("voice", "voice_lost")]
    assert len(v) == 40 and sum(e["event"] == "voice_lost" for e in v) == 4 == st["missed"] == st["bad"]
    assert all((e["bits"] == p[i]).all() for i, e in enumerate(v) if e["event"] == "voice") and ev[-1]["why"] == "last"


def test_a_lost_signal_ends_the_call_and_it_is_entered_again():
    fr = frames(N.burst(DST, SRC, pairs(60)))
    rx = N.Rx()
    run(rx, fr[:12])
    rx.lost()
    run(rx, fr[25:])
    k = [e.get("why", e["event"]) for e in rx.events() if e["event"] != "voice"]
    assert k == ["header", "lost", "late_entry", "last"]


def test_end_words_close_a_call_whose_last_frame_was_lost():
    fr = frames(N.burst(DST, SRC, pairs(20)))
    rx = N.Rx()
    last = 2 + 19
    run(rx, fr[:last] + [np.zeros(192)])
    rx.unit(np.tile(H.sync_symbols("eot"), 24) * 32., "eot")
    assert rx.events()[-1] == {"event": "end", "why": "eot"}
    assert not rx.unit(np.tile(H.sync_symbols("eot"), 24) * 32., "eot")          # nothing left to end


def test_two_calls_are_never_one():
    """A second station on the same frame clock without a gap: identities do not mix, by record or by header."""
    a, b = frames(N.burst(1, 2, pairs(30))), frames(N.burst(3, 4, pairs(40)))
    rx = N.Rx()
    run(rx, a[:15] + b[8:])
    ev = [e for e in rx.events() if not e["event"].startswith("voice")]
    assert [(e["event"], e.get("src", e.get("why"))) for e in ev] == [("header", 2), ("end", "identity"), ("late_entry", 4), ("end", "last")]
    rx = N.Rx()
    run(rx, a[:15] + b)
    ev = [e for e in rx.events() if not e["event"].startswith("voice")]
    assert [(e["event"], e.get("src", e.get("why"))) for e in ev] == [("header", 2), ("end", "identity"), ("header", 4), ("end", "last")]


@pytest.mark.parametrize("kw", [{"version": 2}, {"version": 0}, {"codec": 2}, {"codec": 3}, {"kind": 1}, {"kind": 2}, {"kind": 3}])
def test_what_it_does_not_know_is_never_played(kw):
    rx = N.Rx()
    h = N.header(DST, SRC, **kw) * 32.
    assert not rx.unit(h, "header") and rx.events() == [] and rx.stats()["unsupported"] == 1


@pytest.mark.parametrize("version,codec", [(2, 1), (1, 2)])
def test_a_late_entry_of_an_unknown_kind_stays_silent(version, codec):
    rec = np.unpackbits(np.frombuffer(N.record(DST, SRC, version, codec), np.uint8))
    rx = N.Rx()
    for i in range(60):
        f = N.voice(pairs(1)[0], (i % 10) << 12 | H.bint(rec[12 * (i % 10):12 * (i % 10) + 12])) * 32.
        rx.unit(f, "voice")
    assert rx.events() == [] and rx.stats()["unsupported"] >= 2


def test_a_damaged_record_names_nobody():
    rec = np.unpackbits(np.frombuffer(N.record(DST, SRC), np.uint8))
    rec[17] ^= 1
    rx = N.Rx()
    for i in range(24):
        rx.unit(N.voice(pairs(1)[0], (i % 10) << 12 | H.bint(rec[12 * (i % 10):12 * (i % 10) + 12])) * 32., "voice")
    assert rx.events() == [] and rx.stats()["record_fail"] == 2


def test_noise_is_not_a_call():
    g, rx = np.random.default_rng(5), N.Rx()
    s = [H.sync_symbols(k) * 32. for k in ("voice", "header", "eot")]
    kept = 0
    for i in range(3000):
        f = np.clip(g.normal(0, 70, 192), -127, 127)
        f[:8] = s[i % 3]
        kept += rx.unit(f, ("voice", "header", "eot")[i % 3])
        rx.lost()
    assert rx.events() == [] and kept <= 2, kept


def test_a_retune_ends_the_call():
    rx = N.Rx()
    run(rx, frames(N.burst(DST, SRC, pairs(20)))[:8])
    rx.reset()
    assert rx.events()[-1] == {"event": "end", "why": "reset"}


def test_sanitizers_and_fuzz():
    r = subprocess.run([str(N.BUILD / "hd_san"), "20000"], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr[-3000:]


# --- the research burst builder stays on this computer; the firmware's own transmit half is a closed list ---------------------------------------

# FP3 full (docs/fp3/FULL.md, CONFIG_M17LINK_HD_TX) is the only profile that may send HD, and these are the only files that know how
FIRMWARE_TX = {"firmware/overlays/2200-m17link-fp3-full.patch", "firmware/rf_tree/core/m17hd/m17hd_tx.c", "firmware/rf_tree/core/m17hd/m17hd_tx.h",
               "firmware/rf_tree/core/m17hd/m17hd_link.c", "firmware/rf_tree/core/m17hd/m17hd_raw.c", "firmware/rf_tree/core/m17link/m17link_hd_svc.c",
               "firmware/rf_tree/core/m17link/m17link_rf.c", "firmware/rf_tree/m17link_apps/m17l_rf_glue.c"}    # these two take back what waits, and ask


def test_only_the_full_profiles_files_can_send_hd():
    seen = set()
    for p in (ROOT / "firmware").rglob("*"):
        if p.is_file() and "_work" not in p.parts and p.suffix in (".c", ".h", ".sh", ".patch", ".mk") and p.name != "build_profiles.sh":
            t = p.read_text(errors="replace")
            assert not [ln for ln in t.splitlines() if re.search(r"(?<![A-Za-z0-9_])hd_tx_\w", ln)], p      # the research builder itself: never
            if "hd_tx_" in t:
                seen.add(p.relative_to(ROOT).as_posix())
    assert seen == FIRMWARE_TX


def test_the_firmwares_transmit_half_needs_its_own_switch():
    hd = ROOT / "firmware/rf_tree/core/m17hd"
    for name in ("m17hd_tx.c", "m17hd_link.c"):
        first = next(ln for ln in (hd / name).read_text().splitlines() if ln.startswith("#if"))
        assert first.startswith("#if CONFIG_M17LINK_HD_TX"), name
    for rel in ("core/m17hd/m17hd_raw.c", "core/m17link/m17link_hd_svc.c", "core/m17link/m17link_rf.c", "m17link_apps/m17l_rf_glue.c"):   # both halves in one file: every use is inside the switch
        on = []
        for n, ln in enumerate((ROOT / "firmware/rf_tree" / rel).read_text().splitlines(), 1):
            if re.match(r"#\s*if", ln):
                on.append("CONFIG_M17LINK_HD_TX" in ln and "!" not in ln)
            elif re.match(r"#\s*else", ln):
                on[-1] = False
            elif re.match(r"#\s*endif", ln):
                on.pop()
            elif "hd_tx_" in ln:
                assert any(on), (rel, n, ln)
    for f in FIRMWARE_TX:
        if f.endswith(("m17link_rf.c", "m17l_rf_glue.c")):
            # m17link_rf.c also asks whether a packet has left: its result is true only then
            assert set(re.findall(r"\w*hd_tx_\w+", (ROOT / f).read_text())) == {"radio_m17_hd_tx_cancel"} | ({"radio_m17_hd_tx_started"} if f.endswith("m17link_rf.c") else set()), f


def test_the_build_refuses_hd_transmit_code_in_every_other_image():
    t = (ROOT / "firmware/scripts/build_profiles.sh").read_text()
    assert "HD transmit code in another profile: DO NOT USE THIS IMAGE" in t
    assert len(re.findall(r"^\t[\w-]+\) .*CONFIG_M17LINK_HD_TX=y\b", t, re.M)) == len(re.findall(r"^\t[\w-]+\) .*CONFIG_M17LINK_HD_SERIAL=y\b", t, re.M)) == 1 and "'(m17|radio_m17_)?hd_tx_.*' 'm17hd_link_.*'" in t
    assert "m17hd_voice_tap.*|radio_(req_)?m17_hd_live.*" in t
