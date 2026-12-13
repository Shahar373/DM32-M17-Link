// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Bit-exactness gate and profiling driver for the c2x1600 DECODER (Session 2, Phase F4).
//
// Every decoder optimisation must leave all four digests below unchanged. They cover:
//   bench   the firmware bench's worst-case frame (m17_bench.c bench_1600: voiced, w0 index 0, middle LSPs), 20 frames
//           decoded in halves; also its first half's CRC-32, which the radio reports as c2.c1600_dec_crc (0xdf13a4ab)
//   random  20,000 random 64-bit frames, with lost frames and flushes mixed in (every field value and LSP ordering case)
//   speech  a 1600 bit-stream file (argument 1, optional: the reference encoder's output of Codec 2's test speech)
//   sweep   every w0 index x voicing pattern x a few energies (harmonic counts 1..80, midpoint pitch cases)
//
//   c2x1600_golden [speech.c1600] [--loops N]    prints the digests; exit 1 if a recorded digest differs
// --loops N / --bench-loops N repeat the random / bench set N times and exit without checking (callgrind, perf).
#include "c2x1600.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t fnv(uint32_t h, const void *p, size_t n)
{
    const uint8_t *b = p;
    while (n--) { h ^= *b++; h *= 16777619u; }
    return h;
}

/* CRC-32/ISO-HDLC of 160 little-endian samples: m17_bench.c pcm_crc32 */
static uint32_t pcm_crc32(const int16_t pcm[C2X1600_HALF_LEN])
{
    uint32_t crc = UINT32_MAX;

    for (unsigned i = 0; i < C2X1600_HALF_LEN; i++) {
        uint16_t sample = (uint16_t)pcm[i];

        for (unsigned shift = 0; shift < 16; shift += 8) {
            crc ^= (sample >> shift) & 0xffu;
            for (unsigned bit = 0; bit < 8; bit++)
                crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
        }
    }
    return ~crc;
}

static c2x1600_dec_t dec;
static c2fx_scratch_t scratch;
static int16_t pcm[C2X1600_HALF_LEN];

/* decode one frame in two halves, scratch poisoned between them (the firmware lends it out) */
static uint32_t frame(uint32_t h, const uint8_t *bits)
{
    c2x1600_decode_half(&dec, bits, pcm, &scratch);
    h = fnv(h, pcm, sizeof pcm);
    memset(&scratch, 0xA5, sizeof scratch);
    c2x1600_decode_half(&dec, NULL, pcm, &scratch);
    return fnv(h, pcm, sizeof pcm);
}

static uint32_t rs;
static uint32_t xr(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }

static uint32_t run_bench(uint32_t *crc0)
{
    c2x1600_idx idx = { .v = { 1, 1, 1, 1 }, .i = { 0, 0 }, .e = { 16, 16 } };
    uint8_t bits[C2X1600_BITS_BYTES];
    uint32_t h = 2166136261u;

    for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++)
        idx.l[j] = (1 << c2x1600_lsp_bits(j)) / 2;
    c2x1600_pack(&idx, bits);
    c2x1600_dec_init(&dec);
    for (int i = 0; i < 20; i++) {
        c2x1600_decode_half(&dec, bits, pcm, &scratch);
        if (i == 0)
            *crc0 = pcm_crc32(pcm);
        h = fnv(h, pcm, sizeof pcm);
        c2x1600_decode_half(&dec, NULL, pcm, &scratch);
        h = fnv(h, pcm, sizeof pcm);
    }
    return h;
}

static uint32_t run_random(void)
{
    uint32_t h = 2166136261u;

    rs = 0x1600C2u;
    c2x1600_dec_init(&dec);
    for (int f = 0; f < 20000; f++) {
        uint8_t bits[8];
        uint32_t r = xr();

        for (int j = 0; j < 8; j++)
            bits[j] = (uint8_t)xr();
        if (r % 97 == 3) {
            c2x1600_dec_flush(&dec, pcm);
            h = fnv(h, pcm, sizeof pcm);
            continue;
        }
        h = frame(h, r % 13 == 1 ? NULL : bits);
    }
    return h;
}

static uint32_t run_sweep(void)
{
    uint32_t h = 2166136261u;

    c2x1600_dec_init(&dec);
    for (int i = 0; i < 128; i++) {
        for (int v = 0; v < 16; v++) {
            for (int e = 0; e < 32; e += 9) {
                c2x1600_idx idx = { .v = { v & 1, (v >> 1) & 1, (v >> 2) & 1, (v >> 3) & 1 },
                                    .i = { i, 127 - i }, .e = { e, 31 - e } };
                uint8_t bits[8];

                for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++)
                    idx.l[j] = (i + v + j * 3) & ((1 << c2x1600_lsp_bits(j)) - 1);
                c2x1600_pack(&idx, bits);
                h = frame(h, bits);
            }
        }
    }
    return h;
}

static uint32_t run_file(const char *path, long *frames)
{
    FILE *f = fopen(path, "rb");
    uint8_t bits[8];
    uint32_t h = 2166136261u;

    *frames = 0;
    if (f == NULL)
        return 0;
    c2x1600_dec_init(&dec);
    while (fread(bits, 1, 8, f) == 8) {
        h = frame(h, bits);
        (*frames)++;
    }
    fclose(f);
    return h;
}

/* Recorded from the Phase 5B decoder (codex/c1a-timing 8d7c583): the reference every optimisation must reproduce */
#define GOLD_BENCH_CRC0 0xdf13a4abu
#define GOLD_BENCH      0xfd370533u
#define GOLD_RANDOM     0x1ebe74f4u
#define GOLD_SWEEP      0x2d8e0060u
/* hts1a + hts2a + kristoff through the reference encoder at 1600 (research/codec2/cross/arm_profile.sh): 275 frames */
#define GOLD_SPEECH     0x25931957u

int main(int argc, char **argv)
{
    const char *speech = NULL;
    long loops = 0, bench_loops = 0, frames = 0;
    int bad = 0;

    for (int a = 1; a < argc; a++) {
        if (strcmp(argv[a], "--loops") == 0 && a + 1 < argc)
            loops = atol(argv[++a]);
        else if (strcmp(argv[a], "--bench-loops") == 0 && a + 1 < argc)
            bench_loops = atol(argv[++a]);
        else
            speech = argv[a];
    }
    for (long l = 0; l < loops; l++)
        (void)run_random();
    for (long l = 0; l < bench_loops; l++) {
        uint32_t c;

        (void)run_bench(&c);
    }
    if (loops || bench_loops)
        return 0;

    uint32_t crc0 = 0, b = run_bench(&crc0), r = run_random(), s = run_sweep();

    printf("bench  crc0=0x%08x digest=0x%08x %s\n", crc0, b,
           crc0 == GOLD_BENCH_CRC0 && b == GOLD_BENCH ? "OK" : "DIFFERS");
    printf("random digest=0x%08x %s\n", r, r == GOLD_RANDOM ? "OK" : "DIFFERS");
    printf("sweep  digest=0x%08x %s\n", s, s == GOLD_SWEEP ? "OK" : "DIFFERS");
    bad = crc0 != GOLD_BENCH_CRC0 || b != GOLD_BENCH || r != GOLD_RANDOM || s != GOLD_SWEEP;
    if (speech != NULL) {
        uint32_t f = run_file(speech, &frames);

        printf("speech digest=0x%08x frames=%ld %s\n", f, frames,
               frames != 275 ? "(another file: not checked)" : f == GOLD_SPEECH ? "OK" : "DIFFERS");
        bad |= frames == 275 && f != GOLD_SPEECH;
    }
    return bad;
}
