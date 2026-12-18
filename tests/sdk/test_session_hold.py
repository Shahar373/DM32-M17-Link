# SPDX-License-Identifier: MIT
"""Session hold (capability SESSION_HOLD, post-RC1; docs/protocol/KISS_INTERFACE.md 2.5) across the layers: the SDK
decodes what the firmware's own port layer (firmware/host_interface), compiled here against a fake radio, sends to a
host that stops writing before a received call. HOST / SIMULATION only: nothing here touches a radio.
  python -m pytest -q tests/sdk/test_session_hold.py
"""
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
from m17link import kiss as K  # noqa: E402

# The host sends one GET_INFO and then nothing. 25 s later a 20 s call starts (500 frames at 40 ms, the port layer
# polled every 20 ms as the binding does), then its end. Line 1: the GET_INFO answer. Line 2: everything during the
# call. Line 3: whether the session is still open 3 s after the call, then the counters
DRIVER = r"""
#include "m17link_port.h"
#include <stdio.h>
#include <string.h>
static uint32_t T;
static uint32_t now_ms(void *c) { (void)c; return T; }
static bool submit(void *c, uint64_t d, uint8_t t, const uint8_t *p, size_t n) { (void)c; (void)d; (void)t; (void)p; (void)n; return true; }
static void station(void *c, uint64_t *o, uint8_t *can, uint32_t *g) { (void)c; *o = 0x1234; *can = 3; *g = 1; }
static m17l_port_t P;
static void out(void) { uint8_t b[512]; size_t n; while ((n = m17l_port_output(&P, b, sizeof b)) > 0) { for (size_t i = 0; i < n; i++) printf("%02x", b[i]); } }
int main(void)
{
    m17l_ops_t ops = {.now_ms = now_ms, .submit_packet = submit, .station = station};
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET, 10, "fw", "next"};
    m17l_port_init(&P, &ops, &cfg);
    uint8_t c[32], k[80], l[30], pay[16] = {0}, ch[5] = {0};
    size_t n = m17l_ctl_build(M17L_OP_GET_INFO, 5, NULL, 0, c, sizeof c);
    size_t m = kiss_encode(0, KISS_CMD_SETHARDWARE, c, n, k, sizeof k);
    T = 1000; m17l_port_feed(&P, k, m); m17l_port_poll(&P); out(); printf("\n");
    for (; T < 26000; T += 20) m17l_port_poll(&P);
    memset(l, 0, 30); memset(l, 0xFF, 6); l[11] = 0x34;
    uint16_t t = (uint16_t)((3 << 7) | 0x0005); l[12] = (uint8_t)(t >> 8); l[13] = (uint8_t)t;
    uint16_t cr = m17kiss_crc16(l, 28); l[28] = (uint8_t)(cr >> 8); l[29] = (uint8_t)cr;
    m17l_port_rx_lsf(&P, l);
    for (int i = 0; i < 500; i++) {
        pay[0] = (uint8_t)i;
        m17l_port_rx_stream(&P, (uint8_t)(i % 6), ch, (uint16_t)(i & 0x7FFF), pay, 0, false);
        m17l_port_poll(&P); out(); T += 20; m17l_port_poll(&P); out(); T += 20;
    }
    m17l_port_rx_end(&P); m17l_port_poll(&P); out(); printf("\n");
    T += 3000; m17l_port_poll(&P);
#if M17L_RX_HOLD
    unsigned holds = P.c.session_holds;
#else
    unsigned holds = 0;
#endif
    printf("%d %u %u\n", m17l_port_session(&P), holds, (unsigned)P.c.no_session_drops);
    return 0;
}
"""


def build(tmp, hold):
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("needs a C compiler")
    (tmp / "drv.c").write_text(DRIVER)
    exe = tmp / f"drv{hold}"
    hi = ROOT / "firmware/host_interface"
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", f"-DM17L_RX_HOLD={hold}", "-DM17L_GW_META=0",
                    f"-I{hi}", f"-I{ROOT / 'host/kiss/include'}", str(tmp / "drv.c"), str(hi / "m17link_port.c"),
                    str(hi / "m17_tnc.c"), str(ROOT / "host/kiss/src/kiss.c"), "-o", str(exe)], check=True)
    return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.split("\n")


def frames(hexline):
    return list(K.Decoder().feed(bytes.fromhex(hexline)))


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    d = tmp_path_factory.mktemp("hold")
    return {h: build(d, h) for h in (0, 1)}


def test_capability_bit_matches_c_header():
    h = (ROOT / "host/kiss/include/m17link/kiss.h").read_text()
    m = re.search(r"#define M17L_CAP_SESSION_HOLD \(1u << (\d+)\)", h)
    assert m and K.CAP_SESSION_HOLD == 1 << int(m.group(1)) == 1 << 11
    others = [int(x) for x in re.findall(r"#define M17L_CAP_\w+ \(1u << (\d+)\)", h)]
    assert others.count(11) == 1


def test_get_info_announces_the_hold_only_when_built(runs):
    for hold, out in runs.items():
        (f,) = frames(out[0])
        info = K.TncInfo.unpack(K.Control.parse(f.payload).args)
        assert bool(info.capabilities & K.CAP_SESSION_HOLD) == bool(hold)


def test_quiet_host_gets_the_whole_call_with_the_hold(runs):
    fs = frames(runs[1][1])
    voice = [f for f in fs if f.port == 2]
    assert len(voice) == 1 + 500 + 1                      # LSF, every frame, the 0-byte end
    assert len(voice[0].payload) == 30 and len(voice[-1].payload) == 0
    assert [f.payload[8] for f in voice[1:-1]] == [i & 0xFF for i in range(500)]
    is_open, holds, drops = map(int, runs[1][2].split())
    assert (is_open, holds, drops) == (0, 1, 0)           # ended after the call, as without the hold


def test_without_the_hold_the_call_is_cut_at_30_s(runs):
    fs = frames(runs[0][1])
    voice = [f for f in fs if f.port == 2]
    assert len(voice) < 200 and all(len(f.payload) for f in voice)   # no end frame reaches the host
    is_open, _, drops = map(int, runs[0][2].split())
    assert is_open == 0 and drops > 300
