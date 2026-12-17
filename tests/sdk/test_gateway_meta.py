# SPDX-License-Identifier: MIT
"""Gateway metadata (capability GATEWAY_META, post-RC1; docs/protocol/KISS_INTERFACE.md 2.4) across the layers: the
SDK's parsers against the bytes the firmware's own TNC and port layer (firmware/host_interface) produce, compiled
here against a fake radio. HOST / SIMULATION only: nothing here touches a radio.
  python -m pytest -q tests/sdk/test_gateway_meta.py
"""
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
from m17link import kiss as K  # noqa: E402
from m17link.client import KissClient  # noqa: E402

# A fake radio drives the real port layer: GET_INFO with and without the gateway role, a location VD packet, an SMS,
# a stream with three frames, then GET_STATUS. Every KISS byte the radio sends goes to stdout as hex, one call per line
DRIVER = r"""
#include "m17link_port.h"
#include <stdio.h>
#include <string.h>
static uint32_t T;
static uint32_t now_ms(void *c) { (void)c; return T; }
static bool submit(void *c, uint64_t d, uint8_t t, const uint8_t *p, size_t n) { (void)c; (void)d; (void)t; (void)p; (void)n; return true; }
static void station(void *c, uint64_t *o, uint8_t *can, uint32_t *g) { (void)c; *o = 0x1234; *can = 3; *g = 1; }
static void rs(void *c, m17_tnc_radio_t *o) { (void)c; memset(o, 0, sizeof *o); o->valid = M17_TNC_RS_CHANNEL; o->channel_busy = 1; o->rx_active = 0; }
static int8_t rssi(void *c) { (void)c; return -101; }
static m17l_port_t P;
static void out(void) { uint8_t b[512]; size_t n; while ((n = m17l_port_output(&P, b, sizeof b)) > 0) { for (size_t i = 0; i < n; i++) printf("%02x", b[i]); } printf("\n"); }
static void ctl(uint8_t op, const uint8_t *a, size_t na) { uint8_t c[32], k[80]; size_t n = m17l_ctl_build(op, 5, a, na, c, sizeof c);
    size_t m = kiss_encode(0, KISS_CMD_SETHARDWARE, c, n, k, sizeof k); m17l_port_feed(&P, k, m); }
static void lsf_of(uint8_t l[30], uint8_t can, bool stream) { memset(l, 0, 30); memset(l, 0xFF, 6); l[11] = 0x34;
    uint16_t t = (uint16_t)((can << 7) | (stream ? 0x0005 : 0x0002)); l[12] = (uint8_t)(t >> 8); l[13] = (uint8_t)t;
    uint16_t c = m17kiss_crc16(l, 28); l[28] = (uint8_t)(c >> 8); l[29] = (uint8_t)c; }
int main(void)
{
    m17l_ops_t ops = {.now_ms = now_ms, .submit_packet = submit, .station = station, .radio_status = rs, .rx_rssi = rssi};
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET, 10, "fw", "next"};
    m17l_port_init(&P, &ops, &cfg);
    uint8_t role = M17L_ROLE_GATEWAY, l[30], pay[16] = {0}, ch[5] = {0};
    ctl(M17L_OP_GET_INFO, NULL, 0); out();
    ctl(M17L_OP_GET_INFO, &role, 1); out();
    uint8_t vd[] = {0x00, 0xD1, 0x02, 0x01, 0x0B, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 0, 0};
    lsf_of(l, 3, false); m17l_port_rx_packet(&P, l, vd, sizeof vd); out();
    uint8_t sms[] = {0x05, 'o', 'k', 0}; m17l_port_rx_packet(&P, l, sms, sizeof sms); out();
    lsf_of(l, 9, true); m17l_port_rx_lsf(&P, l);
    for (int i = 0; i < 3; i++) m17l_port_rx_stream(&P, (uint8_t)i, ch, (uint16_t)i, pay, i * 3, false);
    m17l_port_rx_end(&P); out();
    ctl(M17L_OP_GET_STATUS, NULL, 0); out();
    return 0;
}
"""


@pytest.fixture(scope="module")
def radio_lines(tmp_path_factory):
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("needs a C compiler")
    d = tmp_path_factory.mktemp("gw")
    (d / "drv.c").write_text(DRIVER)
    exe = d / "drv"
    hi = ROOT / "firmware/host_interface"
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-DM17L_GW_META=1", f"-I{hi}",
                    f"-I{ROOT / 'host/kiss/include'}", str(d / "drv.c"), str(hi / "m17link_port.c"),
                    str(hi / "m17_tnc.c"), str(ROOT / "host/kiss/src/kiss.c"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.split("\n")
    return [bytes.fromhex(x) for x in out[:6]]


def frames(raw):
    d = K.Decoder()
    return list(d.feed(raw))


def controls(raw):
    return [K.Control.parse(f.payload) for f in frames(raw) if f.cmd == K.CMD_SETHARDWARE]


def test_info_without_role_reports_gateway_bytes_and_no_role(radio_lines):
    (c,) = controls(radio_lines[0])
    info = K.TncInfo.unpack(c.args)
    assert info.capabilities & K.CAP_GATEWAY_META and info.capabilities & K.CAP_STATUS_EXT
    assert info.gw_ext_version == 1 and info.host_role == K.ROLE_NONE and info.channel_can == 3


def test_info_with_gateway_role_is_echoed(radio_lines):
    (c,) = controls(radio_lines[1])
    assert K.TncInfo.unpack(c.args).host_role == K.ROLE_GATEWAY


def test_location_vd_is_forwarded_and_flagged(radio_lines):
    fs = frames(radio_lines[2])
    assert [f.port for f in fs] == [1, 0, 0] and fs[2].cmd == K.CMD_SETHARDWARE
    assert fs[0].payload[30:30 + 18][:3] == bytes([0x00, 0xD1, 0x02])
    m = K.parse_rx_meta(K.Control.parse(fs[2].payload))
    assert (m.kind, m.ref, m.rssi_dbm, m.quality, m.can) == (K.META_PACKET, 1, -101, None, 3)
    assert m.crc_ok and m.location_vd


def test_sms_meta_has_no_location_flag(radio_lines):
    (c,) = controls(radio_lines[3])
    m = K.parse_rx_meta(c)
    assert m.kind == K.META_PACKET and m.ref == 2 and not m.location_vd


def test_stream_start_and_end_meta(radio_lines):
    ms = [K.parse_rx_meta(c) for c in controls(radio_lines[4])]
    assert [(m.kind, m.ref, m.can) for m in ms] == [(K.META_STREAM_START, 1, 9), (K.META_STREAM_END, 1, 9)]
    assert ms[0].quality is None and ms[1].quality == 100 - (0 + 3 + 6) * 100 // (3 * 18)


def test_status_channel_activity(radio_lines):
    (c,) = controls(radio_lines[5])
    d = K.parse_status(c.args)
    assert d["channel_busy"] is True and d["rx_active"] is False


def test_rx_meta_round_trip_and_unknowns():
    m = K.RxMeta(7, K.META_STREAM_END, 200, None, None, 15, False, False)
    back = K.parse_rx_meta(K.Control.parse(m.pack()))
    assert back == m
    assert K.parse_rx_meta(K.Control(K.OP_GET_INFO | K.CTL_RESPONSE, 1, b"\x01" * 6)) is None


def test_old_info_without_gateway_bytes():
    info = K.TncInfo(1, "fw", K.CAP_STATUS_EXT, "p", 10, channel_can=2, own_src=5)
    back = K.TncInfo.unpack(info.pack())
    assert back.gw_ext_version is None and back.host_role is None


def test_client_queues_rx_meta_as_event():
    """an unsolicited RX_META reaches the application as an RxMeta event, not as a raw frame"""
    from m17link.client import ClientStats
    cl = KissClient.__new__(KissClient)
    ev = []
    cl._put = ev.append
    cl.stats = ClientStats()
    m = K.RxMeta(1, K.META_PACKET, 4, -90, None, 3, True, True)
    (f,) = frames(K.encode(0, K.CMD_SETHARDWARE, m.pack()))
    cl._dispatch(f)
    assert ev == [m]
