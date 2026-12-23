/* SPDX-License-Identifier: MIT */
/* Host test: KISS port 3 in the firmware's host port (M17L_HDRAW, FP3 laboratory, docs/hd-data/RAW_FRAME_INTERFACE.md).
 * SIMULATION: the raw frame source is a fake. Checked: the payload arrives unread and whole; M17's own frames go first
 * and are never split by a raw one; the source is told when the session ends; the capability bit is offered only by a
 * binding that has all three functions; without them port 3 is a protocol violation, as before. */
#include "m17link_port.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static struct { uint32_t now; uint8_t in[900]; size_t in_n; int feeds, stops, left; } R;
static uint32_t now_ms(void *c) { (void)c; return R.now; }
static bool submit(void *c, uint64_t d, uint8_t t, const uint8_t *p, size_t n) { (void)c; (void)d; (void)t; (void)p; (void)n; return false; }
static void station(void *c, uint64_t *own, uint8_t *can, uint32_t *gen) { (void)c; *own = 0x1234; *can = 0; *gen = 1; }
static void feed(void *c, const uint8_t *p, size_t n) { (void)c; R.feeds++; memcpy(R.in, p, n); R.in_n = n; }
static size_t next(void *c, uint8_t *out, size_t max)
{
    uint8_t b[187];
    (void)c;
    if (R.left == 0) return 0;
    memset(b, (R.left-- & 1) ? 0xC0 : 0xDB, sizeof b);      /* every byte escaped: the longest frame */
    CHECK(max >= 404);
    return kiss_encode(M17L_PORT_HDRAW, KISS_CMD_DATA, b, sizeof b, out, max);
}
static void stop(void *c) { (void)c; R.stops++; }
static const m17l_ops_t HD = {.now_ms = now_ms, .submit_packet = submit, .station = station, .hdraw_feed = feed, .hdraw_next = next, .hdraw_stop = stop};
static const m17l_ops_t HALF = {.now_ms = now_ms, .submit_packet = submit, .station = station, .hdraw_feed = feed, .hdraw_next = next};
static const m17l_ops_t NONE = {.now_ms = now_ms, .submit_packet = submit, .station = station};
static m17l_port_t P;

static void host(uint8_t port, uint8_t cmd, const uint8_t *p, size_t n)
{
    static uint8_t buf[KISS_ENCODED_MAX(1100)];
    size_t k = kiss_encode(port, cmd, p, n, buf, sizeof buf);
    for (size_t off = 0; off < k;) { size_t c = 1 + (size_t)(rand() % 37); if (c > k - off) c = k - off; m17l_port_feed(&P, buf + off, c); off += c; }
}

static struct { int total, hd, m17, info; uint32_t caps; } G;
static void drain(void)
{
    static kiss_decoder_t d; static bool init;
    uint8_t buf[64]; size_t n;
    if (!init) { kiss_decoder_init(&d); init = true; }
    memset(&G, 0, sizeof G);
    while ((n = m17l_port_output(&P, buf, sizeof buf)) > 0)
        for (size_t off = 0, u; off < n; off += u)
            if (kiss_decoder_feed(&d, buf + off, n - off, &u) == KISS_DEC_FRAME) {
                G.total++;
                if (d.frame[0] == 0x30) {
                    G.hd++;
                    CHECK(d.frame_len == 188);
                    for (size_t i = 2; i < d.frame_len; i++) CHECK(d.frame[i] == d.frame[1]);
                } else {
                    CHECK(G.hd == 0);                       /* nothing of M17 waits behind a raw frame */
                    m17l_ctl_t c;
                    if ((d.frame[0] & 0xF) == KISS_CMD_SETHARDWARE && m17l_ctl_parse(d.frame + 1, d.frame_len - 1, &c)) {
                        G.info++;
                        if (c.args_len >= 5) G.caps = (uint32_t)c.args[1] << 24 | (uint32_t)c.args[2] << 16 | (uint32_t)c.args[3] << 8 | c.args[4];
                    } else G.m17++;
                }
            }
}

static void hello(void) { uint8_t b[16]; size_t k = m17l_ctl_build(M17L_OP_GET_INFO, 7, NULL, 0, b, sizeof b); host(0, KISS_CMD_SETHARDWARE, b, k); }

static void begin(const m17l_ops_t *ops)
{
    m17_tnc_config_t cfg = { 0, 0, 0x11u, 10, "t", "t" };
    memset(&R, 0, sizeof R);
    m17l_port_init(&P, ops, &cfg);
    hello();
    drain();
}

int main(void)
{
    uint8_t b[320];
    for (size_t i = 0; i < sizeof b; i++) b[i] = (uint8_t)i;

    begin(&HD);
    CHECK(G.info == 1 && (G.caps & M17L_CAP_HDRAW));
    host(M17L_PORT_HDRAW, KISS_CMD_DATA, b, sizeof b);
    CHECK(R.feeds == 1 && R.in_n == sizeof b && !memcmp(R.in, b, sizeof b));
    uint32_t v0 = P.tnc.c.protocol_violations;
    host(4, KISS_CMD_DATA, b, 4);
    CHECK(R.feeds == 1 && P.tnc.c.protocol_violations == v0 + 1);

    /* raw frames and an M17 packet wait together */
    uint8_t lsf[30], pkt[21];
    memset(lsf, 0, sizeof lsf); memset(pkt, 0x55, sizeof pkt);
    lsf[5] = 1; lsf[11] = 2;
    m17l_port_rx_packet(&P, lsf, pkt, sizeof pkt);
    R.left = 9;
    drain();
    CHECK(G.hd == 9 && G.m17 >= 1);

    /* a full M17 ring loses nothing to raw frames */
    static const uint8_t z5[5], z16[16];
    m17l_port_rx_lsf(&P, lsf);
    for (int i = 0; i < 25; i++) m17l_port_rx_stream(&P, 0, z5, (uint16_t)i, z16, 0, false);
    R.left = 50;
    drain();
    CHECK(G.hd == 50 && G.m17 >= 25 && P.c.ring_drops == 0);

    /* the host goes quiet: the source is told, once */
    CHECK(R.stops == 0);
    R.now += M17L_SESSION_MS + 1u;
    m17l_port_poll(&P);
    CHECK(R.stops == 1);
    m17l_port_poll(&P);
    CHECK(R.stops == 1);

    begin(&HALF);                                           /* no stop: not offered */
    CHECK(G.info == 1 && !(G.caps & M17L_CAP_HDRAW) && (G.caps & 0x11u) == 0x11u);
    begin(&NONE);
    CHECK(G.info == 1 && !(G.caps & M17L_CAP_HDRAW) && (G.caps & 0x11u) == 0x11u);
    v0 = P.tnc.c.protocol_violations;
    host(M17L_PORT_HDRAW, KISS_CMD_DATA, b, 4);
    CHECK(P.tnc.c.protocol_violations == v0 + 1);

    printf("hdraw port: %d checks, %d failures\n", checks, fails);
    return fails != 0;
}
