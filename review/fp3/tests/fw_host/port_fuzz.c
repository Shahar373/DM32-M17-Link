/* SPDX-License-Identifier: MIT */
/* FP3 review fuzz: random and mutated host bytes, receptions, time steps and UI actions into the real port. HOST only. */
#include "m17link_port.h"
#include "m17link_role.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t T = 0xFFFF0000u, GEN = 1;
static uint64_t x = 88172645463325252ull;
static uint32_t rnd(uint32_t n) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; return (uint32_t)(x >> 20) % n; }
static m17l_port_t P;
static m17l_role_t RO;
static unsigned long subs, begins, bad;
static uint32_t streaming_since; static bool streaming;

static uint32_t now_ms(void *c) { (void)c; return T; }
#define OWN 0x9FDD51ull
static void need_armed(void) { if (!P.tnc.armed) { bad++; } }
static bool submit(void *c, uint64_t d, uint8_t t, const uint8_t *b, size_t n)
{ (void)c; (void)d; (void)t; uint8_t s = 0; for (size_t i = 0; i < n; i++) s ^= b[i]; need_armed(); if (n > 822) bad++; subs++; return s != 1; }
static void station(void *c, uint64_t *o, uint8_t *can, uint32_t *g) { (void)c; *o = OWN; *can = 0; *g = GEN; }
static bool sb(void *c, uint64_t d, uint8_t t) { (void)c; (void)d; (void)t; need_armed(); begins++; streaming = true; streaming_since = T; return true; }
static bool sf(void *c, const uint8_t p[16], bool e) { (void)c; (void)p; (void)e; need_armed(); return rnd(20) != 0; }
static void se(void *c, bool a) { (void)c; (void)a; streaming = false; }
static void rs(void *c, m17_tnc_radio_t *o) { (void)c; memset(o, 0, sizeof *o); o->valid = M17_TNC_RS_CHANNEL; }
static int8_t rssi(void *c) { (void)c; return -90; }
static uint8_t rec[M17L_GWREC_LEN];
static size_t dev(void *c, const uint8_t **o)
{ (void)c; m17l_gwstat_t s; m17l_role_status(&RO, &P, NULL, T, &s); *o = rec; return m17l_gwstat_encode(&s, rec, sizeof rec); }
static bool sample(void *c, int8_t *r, uint8_t *b, uint32_t *at) { (void)c; *r = -80; *b = 2; *at = T; return true; }
static uint8_t qr[260];
static size_t qg(void *c, const uint8_t **o) { (void)c; *o = qr; return 5 + rnd(250); }
static uint8_t qs(void *c, const uint8_t *r, size_t n, uint8_t *s) { (void)c; uint8_t v = 0; for (size_t i = 0; i < n; i++) v ^= r[i]; *s = v; return rnd(3); }

int main(int argc, char **argv)
{
    unsigned long n = strtoul(argv[1], NULL, 0);
    x ^= strtoull(argc > 2 ? argv[2] : "1", NULL, 0) * 0x9E3779B97F4A7C15ull;
    static const m17l_ops_t ops = {.now_ms = now_ms, .submit_packet = submit, .stream_begin = sb, .stream_frame = sf,
        .stream_end = se, .station = station, .radio_status = rs, .quick_get = qg, .quick_set = qs, .rx_rssi = rssi,
        .rx_sample = sample, .device_status = dev};
    m17_tnc_config_t cfg = {0, 0, 0xFFFFu, 10, "firmware-name-longer-than-24-bytes", "profile-name-longer-than-24-bytes"};
    m17l_port_init(&P, &ops, &cfg);
    m17l_role_init(&RO);
    static uint8_t f[1200], w[2500], o[64];
    for (unsigned long i = 0; i < n; i++) {
        uint32_t k = rnd(12);
        if (k < 6) {                                            /* a host frame, mostly well formed */
            size_t len = rnd(10) ? rnd(60) : rnd(1100);
            for (size_t j = 0; j < len; j++) f[j] = rnd(4) ? (uint8_t)rnd(256) : (uint8_t)(0xC0 + 0x1B * rnd(2));
            uint8_t port = (uint8_t)rnd(4), cmd = 0;
            if (rnd(3) == 0) {
                port = 0; cmd = 6;
                memcpy(f, "M17L\1", 5); f[5] = (uint8_t)(rnd(10) ? 1 + rnd(11) : rnd(256));
                if (len < 7) len = 7;
            } else if (len >= 30 && port) {
                for (int j = 0; j < 6; j++) { f[j] = 0xFF; f[6 + j] = (uint8_t)(OWN >> (40 - 8 * j)); }
                memset(f + 12, 0, 16); f[13] = (uint8_t)(port == 2 ? 5 : 2);
                uint16_t c = m17kiss_crc16(f, 28); f[28] = (uint8_t)(c >> 8); f[29] = (uint8_t)c;
                if (port == 2 && rnd(2)) len = 30;
                if (port == 1 && len > 34) { c = m17kiss_crc16(f + 30, len - 32); f[len - 2] = (uint8_t)(c >> 8); f[len - 1] = (uint8_t)c; }
            }
            size_t e = kiss_encode(port, cmd, f, len, w, sizeof w);
            if (rnd(8) == 0 && e) w[rnd((uint32_t)e)] = (uint8_t)rnd(256);
            if (rnd(8) == 0) e = rnd((uint32_t)e + 1);
            for (size_t a = 0; a < e;) { size_t c = 1 + rnd(64); if (c > e - a) c = e - a; m17l_port_feed(&P, w + a, c); a += c; }
        } else if (k < 9) {                                     /* a reception */
            uint8_t lsf[30]; for (int j = 0; j < 30; j++) lsf[j] = (uint8_t)rnd(256);
            if (rnd(2)) for (int j = 0; j < 6; j++) lsf[j] = (uint8_t)(OWN >> (40 - 8 * j));
            size_t len = rnd(6) ? rnd(40) : rnd(900);
            for (size_t j = 0; j < len; j++) f[j] = (uint8_t)rnd(256);
            if (len > 3 && rnd(2)) { f[0] = 0; f[1] = 0xD1; f[2] = (uint8_t)rnd(9); f[3] = (uint8_t)rnd(4); }
            switch (rnd(4)) {
            case 0: { uint8_t *h = malloc(len ? len : 1); memcpy(h, f, len); m17l_port_rx_packet(&P, lsf, h, len); free(h); break; }
            case 1: m17l_port_rx_lsf(&P, lsf); break;
            case 2: m17l_port_rx_stream(&P, (uint8_t)rnd(8), lsf, (uint16_t)rnd(65536), lsf + 5, (int)rnd(30) - 2, rnd(9) == 0); break;
            default: m17l_port_rx_end(&P);
            }
        } else if (k == 9) {
            T += rnd(40) ? rnd(100) : rnd(400000);
            m17l_port_poll(&P);
            if (streaming && (uint32_t)(T - streaming_since) > 10300u) bad++;      /* a host stream past its limit */
        } else if (k == 10) {
            uint32_t a = rnd(30);
            if (a < 14) m17l_port_confirm(&P, a != 0); else if (a == 14) m17l_port_disarm(&P); else if (a == 15) GEN++;
            else if (a == 16) (void)m17l_role_set(&RO, &P, (uint8_t)rnd(4)); else if (a == 17) m17l_port_abort(&P);
            m17l_port_poll(&P);
        } else {
            size_t g; int guard = 0;
            while ((g = m17l_port_output(&P, o, 1 + rnd(64))) > 0 && ++guard < 100000) { }
            if (guard >= 100000) bad++;
            if (P.out_len != 0 || P.head != P.tail) bad += P.session;               /* drained means empty */
        }
    }
    printf("submits=%lu begins=%lu bad=%lu\n", subs, begins, bad);
    return bad != 0;
}
