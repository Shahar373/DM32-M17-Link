// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Unit checks of the c2x1600 research prototype (host, also run under ASan/UBSan):
//   1. the (first, step, size) grids equal Codec 2's 1600 LSP codebook files, value for value
//   2. pack/unpack round-trips every field value, and the bit count is 64
//   3. every one of 20,000 random frames decodes with finite output and no sanitizer finding
//   4. lost frames: two repeats, then the tail and exact silence
//   5. the decoder is deterministic (same bits, same samples)
//   6. encoder: silence encodes, a frame later, to energy index 0 and unvoiced
//   7. golden: 300 frames of synthetic voiced, noise and silent input, encoded and decoded with lost frames, give the
//      recorded FNV-1a digest (any change to the bitstream or the samples shows here; update it only on purpose)
//   8. the half-frame calls (20 ms each) give exactly the whole-frame output, with the scratch overwritten between halves
//   9. c2x1600_envelope (paired, table-driven DFT) against c2fx_envelope over 20,000 random sub-frames, closely spaced
//      LSPs included: the same harmonic counts, amplitudes within 8 counts of log2 in Q11 (0.024 dB), spectra within 192
//      (single bins at deep nulls)
//   test_c2x1600 <codec2 source dir>
#include "c2x1600.h"
#include "c2x1600_env.h"
#include "c2fx_fxp.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Synthetic input for the golden and half-frame checks: 25-frame segments of a voiced harmonic series with a
 * gliding pitch, white noise, and silence */
static uint32_t gr;
static double gph;
static void gen_reset(void) { gr = 1; gph = 0; }
static uint32_t gx(void) { gr ^= gr << 13; gr ^= gr >> 17; gr ^= gr << 5; return gr; }
static void gen_frame(int f, int16_t pcm[320])
{
    for (int n = 0; n < 320; n++) {
        int t = f * 320 + n, seg = (f / 25) % 3;
        double f0 = 110 + 60 * sin(t / 8000.0 * 1.3), v = 0;

        gph += 2 * 3.14159265358979 * f0 / 8000;
        if (seg == 0) {
            for (int k = 1; k < 20; k++) v += sin(k * gph) / k;
        } else if (seg == 1) {
            v = ((int)(gx() % 2001) - 1000) / 1000.0 * 0.5;
        }
        pcm[n] = (int16_t)(seg == 2 ? 0.0 : v * 3000);
    }
}
static int gen_lost(int f) { return f % 37 == 5 || f % 37 == 6 || f % 91 == 20 || f % 91 == 21 || f % 91 == 22; }
static uint32_t fnv(uint32_t h, const void *p, size_t n)
{
    const uint8_t *b = p;
    while (n--) { h ^= *b++; h *= 16777619u; }
    return h;
}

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

    /* 7 */
    {
        static c2x1600_enc_t ge;
        static c2x1600_dec_t gd;
        int16_t in[320], o[320];
        uint8_t b[8];
        uint32_t h = 2166136261u;

        gen_reset();
        c2x1600_enc_init(&ge);
        c2x1600_dec_init(&gd);
        for (int f = 0; f < 300; f++) {
            gen_frame(f, in);
            c2x1600_encode(&ge, in, b, &sc);
            h = fnv(h, b, 8);
            c2x1600_decode(&gd, gen_lost(f) ? NULL : b, o, &sc);
            h = fnv(h, o, sizeof o);
        }
        /* f9a0285d until Phase 5B changed the envelope DFT (c2x1600_env.c); speech decoded either way: 81 dB SNR, 4 LSB */
        CHECK(h == 0x98eb96fdu, "golden digest %08x, recorded 98eb96fd", (unsigned)h);
    }

    /* 8 */
    {
        static c2x1600_enc_t e1, e2;
        static c2x1600_dec_t d1, d2;
        int16_t in[320], o1[320], o2[320];
        uint8_t b1[8], b2[8];
        int same_bits = 1, same_pcm = 1;

        gen_reset();
        c2x1600_enc_init(&e1); c2x1600_enc_init(&e2);
        c2x1600_dec_init(&d1); c2x1600_dec_init(&d2);
        for (int f = 0; f < 300; f++) {
            gen_frame(f, in);
            c2x1600_encode(&e1, in, b1, &sc);
            memset(b2, 0, sizeof b2);
            c2x1600_encode_half(&e2, in, b2, &sc);
            memset(&sc, 0xa5, sizeof sc);
            c2x1600_encode_half(&e2, in + 160, b2, &sc);
            same_bits &= !memcmp(b1, b2, 8);
            c2x1600_decode(&d1, gen_lost(f) ? NULL : b1, o1, &sc);
            c2x1600_decode_half(&d2, gen_lost(f) ? NULL : b1, o2, &sc);
            memset(&sc, 0x5a, sizeof sc);
            c2x1600_decode_half(&d2, b1, o2 + 160, &sc); /* bits ignored in the second half */
            same_pcm &= !memcmp(o1, o2, sizeof o1);
        }
        CHECK(same_bits, "half-frame encode differs from whole-frame encode");
        CHECK(same_pcm, "half-frame decode differs from whole-frame decode");
    }

    {   /* 9: c2x1600_envelope against c2fx_envelope */
        static int32_t a_den[256], a_num[256], a_p[256], b_den[256], b_num[256], b_p[256];
        long d_spec = 0, d_amp = 0, n_amp = 0, n_diff = 0, same_count = 1;

        for (int t = 0; t < 20000; t++) {
            c2fx_priv_subframe a, b;
            int gap = t % 4 == 0 ? 1 + (int)(xr() % 8) : 40 + (int)(xr() % 300); /* every 4th: very sharp */
            int f = 2 + (int)(xr() % 200);

            memset(&a, 0, sizeof a);
            a.voiced = (int)(xr() & 1);
            a.pitch_mid = (int)(xr() & 1);
            a.pitch_key = (int)(xr() % (a.pitch_mid ? 255 : 128));
            a.w0 = xr();
            a.energy_log2_q11 = (int16_t)((int32_t)(xr() % 60000) - 30000);
            for (int j = 0; j < 10; j++) {
                f += gap + (int)(xr() % (unsigned)gap);
                a.lsp_q1[j] = (int16_t)(f < 7990 ? f : 7990 - (10 - j));
            }
            b = a;
            c2fx_envelope(&a, a_den, a_num, a_p);
            c2x1600_envelope(&b, b_den, b_num, b_p);
            for (int k = 0; k < 256; k++) {
                long d = labs((long)a_den[k] - b_den[k]);
                long e = labs((long)a_num[k] - b_num[k]);

                if (d > d_spec) d_spec = d;
                if (e > d_spec) d_spec = e;
            }
            same_count &= a.count == b.count;
            for (int m = 0; m < a.count; m++) {
                long d = labs((long)a.amp_log2_q11[m] - b.amp_log2_q11[m]);

                n_amp++;
                n_diff += d != 0;
                if (d > d_amp) d_amp = d;
            }
        }
        fprintf(stderr, "envelope vs c2fx: spectra max |diff| %ld Q11, amplitudes max |diff| %ld Q11, %ld of %ld differ\n",
                d_spec, d_amp, n_diff, n_amp);
        CHECK(same_count, "harmonic counts differ");
        /* Measured: amplitudes 7, spectra 131 (in single bins at the deep nulls of the sharpest random envelopes). */
        CHECK(d_amp <= 8, "harmonic amplitudes differ from c2fx_envelope by %ld Q11 (bound 8, 0.024 dB)", d_amp);
        CHECK(d_spec <= 192, "spectra differ from c2fx_envelope by %ld Q11 (bound 192)", d_spec);
    }

    fprintf(stderr, "%s\n", fails ? "test_c2x1600: FAILED" : "test_c2x1600: PASS");
    return fails != 0;
}
