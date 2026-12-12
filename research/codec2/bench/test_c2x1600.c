// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Unit checks of the c2x1600 research prototype (host, also run under ASan/UBSan):
//   1. the (first, step, size) grids equal Codec 2's 1600 LSP codebook files, value for value
//   2. pack/unpack round-trips every field value, and the bit count is 64
//   3. every one of 20,000 random frames decodes with finite output and no sanitizer finding
//   4. lost frames: two repeats, then the tail and exact silence
//   5. the decoder is deterministic (same bits, same samples)
//   6. encoder: silence encodes, a frame later, to energy index 0 and unvoiced
//   test_c2x1600 <codec2 source dir>
#include "c2x1600.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; fprintf(stderr, "FAIL %s:%d: ", __FILE__, __LINE__); \
    fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); } } while (0)

static uint32_t rng = 12345;
static uint32_t xr(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }

int main(int argc, char **argv)
{
    static c2fx_scratch_t sc;
    if (argc < 2) { fprintf(stderr, "usage: test_c2x1600 <codec2 dir>\n"); return 2; }

    /* 1 */
    int total_bits = 0;
    for (int j = 0; j < 10; j++) {
        char p[1024];
        snprintf(p, sizeof p, "%s/src/codebook/lsp%d.txt", argv[1], j + 1);
        FILE *f = fopen(p, "r");
        CHECK(f, "open %s", p);
        if (!f) continue;
        int k, m;
        CHECK(fscanf(f, "%d %d", &k, &m) == 2 && k == 1, "header of %s", p);
        CHECK(m == 1 << c2x1600_lsp_bits(j), "size of lsp%d: %d entries, grid has %d", j + 1, m, 1 << c2x1600_lsp_bits(j));
        for (int i = 0; i < m; i++) {
            double v;
            CHECK(fscanf(f, "%lf", &v) == 1, "value %d of %s", i, p);
            CHECK((int)v == c2x1600_lsp_hz(j, i) && v == (int)v, "lsp%d[%d]: file %g, grid %d", j + 1, i, v, c2x1600_lsp_hz(j, i));
        }
        fclose(f);
        total_bits += c2x1600_lsp_bits(j);
    }
    CHECK(total_bits == 36, "LSP bits %d", total_bits);
    CHECK(2 * (1 + 1 + 7 + 5) + total_bits == 64, "frame bits");

    /* 2 */
    for (int t = 0; t < 5000; t++) {
        c2x1600_idx a, b;
        uint8_t bits[8];
        for (int k = 0; k < 4; k++) a.v[k] = (int)(xr() & 1);
        for (int h = 0; h < 2; h++) { a.i[h] = (int)(xr() & 127); a.e[h] = (int)(xr() & 31); }
        for (int j = 0; j < 10; j++) a.l[j] = (int)(xr() & ((1u << c2x1600_lsp_bits(j)) - 1));
        c2x1600_pack(&a, bits);
        c2x1600_unpack(bits, &b);
        CHECK(!memcmp(&a, &b, sizeof a), "round trip %d", t);
    }

    /* 3 + 5 */
    c2x1600_dec_t d1, d2;
    c2x1600_dec_init(&d1);
    c2x1600_dec_init(&d2);
    int16_t p1[320], p2[320];
    long peak = 0;
    for (int t = 0; t < 20000; t++) {
        uint8_t bits[8];
        for (int j = 0; j < 8; j++) bits[j] = (uint8_t)xr();
        c2x1600_decode(&d1, bits, p1, &sc);
        c2x1600_decode(&d2, bits, p2, &sc);
        CHECK(!memcmp(p1, p2, sizeof p1), "determinism at frame %d", t);
        for (int n = 0; n < 320; n++) if (labs(p1[n]) > peak) peak = labs(p1[n]);
    }
    CHECK(peak <= 32767, "peak %ld", peak);
    fprintf(stderr, "random frames: peak |sample| %ld\n", peak);

    /* 4 */
    int16_t p[320];
    c2x1600_dec_t d;
    c2x1600_dec_init(&d);
    c2x1600_decode(&d, NULL, p, &sc); /* lost before anything: silence */
    for (int n = 0; n < 320; n++) CHECK(p[n] == 0, "lost at start, sample %d = %d", n, p[n]);
    uint8_t loud[8] = {0xc8, 0x3f, 0xf3, 0x1f, 0x55, 0xaa, 0x5a, 0xa5};
    for (int t = 0; t < 5; t++) c2x1600_decode(&d, loud, p, &sc);
    long e_good = 0, e_l1 = 0, e_l2 = 0;
    for (int n = 0; n < 320; n++) e_good += (long)p[n] * p[n] / 320;
    c2x1600_decode(&d, NULL, p, &sc);
    for (int n = 0; n < 320; n++) e_l1 += (long)p[n] * p[n] / 320;
    c2x1600_decode(&d, NULL, p, &sc);
    for (int n = 0; n < 320; n++) e_l2 += (long)p[n] * p[n] / 320;
    c2x1600_decode(&d, NULL, p, &sc); /* third: tail, then zeros */
    for (int n = 80; n < 320; n++) CHECK(p[n] == 0, "after tail, sample %d = %d", n, p[n]);
    c2x1600_decode(&d, NULL, p, &sc);
    for (int n = 0; n < 320; n++) CHECK(p[n] == 0, "silence, sample %d = %d", n, p[n]);
    CHECK(e_l1 > 0 && e_l2 > 0 && e_l2 < e_good, "lost energy %ld %ld %ld", e_good, e_l1, e_l2);
    fprintf(stderr, "lost-frame power: good %ld, repeat 1 %ld, repeat 2 %ld\n", e_good, e_l1, e_l2);

    /* 6 */
    c2x1600_enc_t e;
    c2x1600_enc_init(&e);
    int16_t z[320] = {0};
    uint8_t out[8];
    c2x1600_idx x;
    for (int t = 0; t < 3; t++) c2x1600_encode(&e, z, out, &sc);
    c2x1600_unpack(out, &x);
    CHECK(x.e[0] == 0 && x.e[1] == 0 && !x.v[0] && !x.v[1] && !x.v[2] && !x.v[3], "silence: e %d %d v %d%d%d%d",
          x.e[0], x.e[1], x.v[0], x.v[1], x.v[2], x.v[3]);

    fprintf(stderr, "%s\n", fails ? "test_c2x1600: FAILED" : "test_c2x1600: PASS");
    return fails != 0;
}
