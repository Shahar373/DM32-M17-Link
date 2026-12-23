# SPDX-License-Identifier: MIT
"""HOST, SIMULATION: PTT, packets and host streams through the real radio core (ptt_fuzz.c), FP2.1 and the FP3 integration."""
import os
import pathlib
import re
import subprocess

import pytest

HERE = pathlib.Path(__file__).parent
SEEDS = int(os.environ.get("FP3_PTT_SEEDS", 12))


def build(tree, d, *defs, sources=()):
    """RadioFoundry's own m17MessageRadioKissDiagTest with our main(). Its fake transmitter ends without a reason; ours says "drained",
    as the HR-C7000's does, or the radio would call every packet failed."""
    h = tree / "firmware/_work/pr/tests/host"
    if not h.exists():
        pytest.skip("firmware tree not prepared (setup.sh --firmware)")
    s = (h / "m17MessageRadioTest.c").read_text().replace("int main(void)", "int m17_message_radio_tests(void)")
    (d / "m17_message_radio_no_main.h").write_text(s)
    s = (h / "radioCoreTest.c").read_text()
    a = "\t\tp->on = false;\n\t\tair_ev(p, AIR_EV_TX_DONE, NULL);"
    assert s.count(a) == 1
    s = s.replace(a, "\t\tp->on = false;\n\t\tconst air_event_t fin = { .kind = AIR_EV_TX_DONE, .t_us = p->now_us, .arg = AIR_TX_END_DRAINED };\n\t\tp->cb(&fin, p->ctx);")
    (d / "radioCoreTest.c").write_text(s)
    t = "m17MessageRadioKissDiagTest"
    lines = subprocess.run(["make", "-n", "-B", t], cwd=h, capture_output=True, text=True, check=True).stdout.replace("\\\n", " ").splitlines()
    cc = next(x for x in lines if f"-o {t} " in x)
    out = d / "ptt_fuzz"
    cc = cc.replace(f"-o {t} m17MessageRadioTest.c", f"-I{d} {' '.join(defs)} -o {out} {HERE / 'ptt_fuzz.c'} {' '.join('../../core/' + x for x in sources)}")
    r = subprocess.run(cc, shell=True, cwd=h, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-3000:])
    return out


@pytest.fixture(scope="module", params=["base", "hdlab"])
def exe(request, tree, tmp_path_factory):
    return build(tree(request.param), tmp_path_factory.mktemp(request.param))


def run(exe, *a):
    return subprocess.run([str(exe), *map(str, a)], capture_output=True, text=True, timeout=300)


@pytest.mark.parametrize("seed", range(1, SEEDS + 1))
def test_random_operation(exe, seed):
    """Nothing keys without a cause, each packet ends exactly once, no transmission outlives its cause, and the radio works afterwards."""
    r = run(exe, "fuzz", seed, 3000)
    print(r.stdout)
    assert r.returncode == 0, r.stdout
    n = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", r.stdout)}
    assert n["sent"] > 40 and n["voice"] > 40 and n["refused"] > 100     # the run did something


def test_ptt_against_a_packet(exe):
    out = run(exe, "ptt").stdout
    print(out)
    assert "tap during a packet: packet reason 1, transmissions after it 0, keyed 0" in out
    assert re.search(r"held through a packet: voice 1, \d{1,2} ms after the packet, off [1-3]?\d{1,2} ms after release", out)
    assert "PTT against a waiting packet: completions 1 reason 4, anything sent later 0" in out


def test_a_packet_never_waits_longer_than_five_seconds(exe):
    assert "not keyed, reason 2 at 50" in run(exe, "late", 6000).stdout


def test_a_waiting_packet_does_key_late(exe):
    """The time window of FW-01: nothing in the radio core withdraws a packet whose host has gone or was disarmed after it was accepted."""
    out = run(exe, "late", 4500).stdout
    print(out)
    assert 4500 <= int(re.search(r"keyed at (\d+) ms", out)[1]) <= 5100


def test_receive_only_build_never_keys(tree, tmp_path):
    """The laboratory's lock at the radio core: the same random operation with CONFIG_M17LINK_RX_ONLY keys nothing at all."""
    r = run(build(tree("hdlab"), tmp_path, "-DCONFIG_M17LINK_RX_ONLY=1"), "fuzz", 1, 3000)
    n = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", r.stdout)}
    assert n["keyups"] == 0 and n["submitted"] == n["refused"] > 100


HD = ["m17/m17Voice.c", "m17hd/m17hd_code.c", "m17hd/m17hd_rx.c", "m17hd/m17hd_air.c", "m17hd/m17hd_voice.c", "m17hd/m17hd_view.c", "mbe/imbe_dec.c", "mbe/imbe_tab.c",
      "mbe/mbe_dsp.c", "mbe/mbe_q.c", "mbe/mbe_synth.c", "mbe/mbe_tab.c"]


@pytest.fixture(scope="module")
def hd(tree, tmp_path_factory):
    """HD reception in a radio that may transmit: the laboratory's build system refuses that today. It is what a two-way FP3 will be."""
    return build(tree("hdlab"), tmp_path_factory.mktemp("hd"), "-DCONFIG_M17LINK_HD_RX=1", "-DCONFIG_IMBE=1", "-DCONFIG_MBE=1",
                 "-DCONFIG_M17_VOICE=1", "-DCONFIG_M17_STATIC_CODEC=1", *(f"-I../../third_party/c2fx/{x}" for x in ("include", "src", "src/dsp", "src/tables")),
                 "../../third_party/c2fx/src/*.c", "../../third_party/c2fx/src/dsp/*.c", "../../third_party/c2fx/src/tables/*.c", "-UHAL_VOCODER_LEND_BYTES",
                 "-DHAL_VOCODER_LEND_BYTES=0x4000", sources=HD)       # 64-bit pointers: the block has to be larger than on the radio


def test_two_hd_calls_are_heard(hd):
    r = run(hd, "hd", 0)
    print(r.stdout)
    assert r.returncode == 0 and r.stdout.count("HD still holds the audio 0") == 2


@pytest.mark.finding("HD-04")
def test_ptt_during_an_hd_call_leaves_the_speaker_working(hd):
    """The transmission takes the audio path without telling HD's player, which then believes for good that it holds it."""
    r = run(hd, "hd", 1)
    print(r.stdout)
    assert "transmitted 1" in r.stdout or r.returncode > 1
    assert r.returncode == 0
