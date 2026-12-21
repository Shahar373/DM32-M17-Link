// SPDX-License-Identifier: MIT
/* Clean-channel sweep of the M17 packet receiver (docs/rc2-3/FP2_MODEM_REVIEW.md, F-05). HOST, SYNTHETIC, no radio.
 *
 * Valid packets from the firmware's own encoder go symbol by symbol, back to back, into its own framer and receiver. Nothing is
 * impaired, so every loss is the receiver's. Build and run: tools/rc23/pkt_rx_sweep.sh
 *
 *   pkt_rx_sweep [packets per class] [seed] [-v]      -v prints the bytes of every packet lost */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "air/air_syms.h"
#include "m17/m17_rx.h"

#define FRAME_BYTES (M17_FRAME_SYMS / 4)
#define CHUNK 48

static struct {
    m17_rx_t rx;
    air_framer_t fr;
    uint8_t hard[FRAME_BYTES];
    int8_t soft[M17_FRAME_SYMS];
    uint32_t t_us;
    unsigned got;
    uint16_t len;
    uint8_t bytes[M17_PACKET_MAX_BYTES];
} r;

static uint32_t rng = 1;
static uint8_t rnd8(void)
{
    rng ^= rng << 13, rng ^= rng >> 17, rng ^= rng << 5;
    return (uint8_t)(rng >> 9);
}

static void on_packet(const uint8_t *d, uint16_t n, void *ctx)
{
    (void)ctx;
    r.got++;
    r.len = n;
    memcpy(r.bytes, d, n);
}

static void begin(void)
{
    static const m17_engine_hooks_t hooks = { .rx_packet = on_packet };
    memset(&r, 0, sizeof r);
    m17_rx_init(&r.rx, &hooks, NULL);
    air_framer_init(&r.fr, &m17_air_mode, &r.rx, r.hard, r.soft, M17_FRAME_SYMS);
    r.t_us = 1000000;
}

static void feed(const uint8_t *b, unsigned nbytes)
{
    for (unsigned at = 0; at < nbytes * 4; at += CHUNK) {
        int8_t soft[CHUNK];
        air_chunk_t c = { .t_us = r.t_us, .nsyms = CHUNK, .hard = b + at / 4, .soft = soft, .sync_at = -1 };
        for (unsigned i = 0; i < CHUNK; i++)
            soft[i] = (int8_t)(air_sym_level(air_sym_get(c.hard, (uint16_t)i)) * 32);
        air_framer_rx(&r.fr, &c);
        r.t_us += 10000;
    }
}

/* vd: M17Link message type in a VD envelope, or -1 for text (type 0x05) */
static void sweep(const char *name, int vd, unsigned len, unsigned n, int verbose)
{
    static uint8_t air[(M17_PACKET_MAX_FRAMES + 3) * FRAME_BYTES], d[M17_PACKET_MAX_BYTES];
    unsigned lost = 0, fec = 0, crc = 0, other = 0, wrong = 0;
    begin();
    for (unsigned i = 0; i < n; i++) {
        static m17_engine_t tx;
        uint64_t src = 1 + ((uint64_t)rnd8() << 32 | (uint64_t)rnd8() << 24 | (uint64_t)rnd8() << 16 | (uint64_t)rnd8() << 8 | rnd8());
        m17_engine_cfg_t cfg = { .own = src, .dst = i & 1 ? M17_ADDR_BROADCAST : src ^ 0x5A5A5A, .can = rnd8() & 15,
                                 .tx_kind = M17_TX_PACKET };
        uint8_t type = vd < 0 ? 0x05 : 0x00;
        for (unsigned k = 0; k < len; k++)
            d[k] = vd < 0 ? (uint8_t)(32 + rnd8() % 95) : rnd8();
        if (vd >= 0)
            d[0] = 0xD1, d[1] = (uint8_t)vd, d[2] = 0, d[5] = (uint8_t)(len - 8);
        m17_engine_init(&tx, &cfg, NULL, NULL);
        if (!m17_engine_tx_start(&tx, type, d, (uint16_t)len))
            exit(2);
        unsigned bytes = 0, k, before = r.got;
        while ((k = m17_engine_tx_read(&tx, air + bytes, (uint16_t)(sizeof air - bytes))) != 0)
            bytes += k;
        m17_packet_rx_stats_t s = r.rx.pkt_stats;
        feed(air, bytes);
        if (r.got == before + 1 && r.len == len + 1 && r.bytes[0] == type && !memcmp(r.bytes + 1, d, len))
            continue;
        if (r.got != before) {
            wrong++;
            continue;
        }
        lost++;
        if (r.rx.pkt_stats.crc_fail != s.crc_fail)
            crc++;
        else if (r.rx.pkt_stats.fec_reject != s.fec_reject)
            fec++;
        else
            other++;
        if (verbose) {
            printf("  lost %s #%u src %010llx can %u%s:", name, i, (unsigned long long)src, cfg.can, i & 1 ? " broadcast" : "");
            for (k = 0; k < len; k++)
                printf("%02x", d[k]);
            puts("");
        }
    }
    printf("%-22s %4u B %2u fr %7u sent %5u lost  (fec_reject %u, crc %u, other %u)  wrong %u\n", name, len,
           (len + 3 + 24) / 25, n, lost, fec, crc, other, wrong);
}

int main(int argc, char **argv)
{
    unsigned n = argc > 1 ? (unsigned)atoi(argv[1]) : 4000;
    int v = argc > 3 && !strcmp(argv[3], "-v");
    static const unsigned text[] = { 1, 4, 10, 16, 18, 20, 21, 22, 23, 47, 48, 60, 100, 172, 200, 400, 821 };
    rng = argc > 2 ? (uint32_t)strtoul(argv[2], NULL, 0) | 1 : 0x4D313701u;
    sweep("receipt (VD 3)", 3, 11, n, v);
    sweep("GWS1 (VD 10)", 10, 14, n, v);
    sweep("D1 (VD 2)", 2, 20, n, v);
    sweep("DT1 (VD 9)", 9, 20, n, v);
    for (unsigned i = 0; i < sizeof text / sizeof *text; i++)
        sweep("text", -1, text[i], text[i] > 300 ? n / 4 : n, v);
    return 0;
}
