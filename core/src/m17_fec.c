/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 * Golay(24,12), convolutional code + soft Viterbi, puncturing, interleaving,
 * randomizing (M17 2.2.0 appendices B-F). */
#include "m17link/m17.h"
#include <string.h>

/* ---- Golay(24,12), g(x) = 0xC75 --------------------------------------- */
static uint16_t golay_check12(uint16_t data)
{
    /* 11 check bits: remainder of data(x) * x^11 mod g(x) */
    uint32_t r = (uint32_t)(data & 0xFFFu) << 11;
    for (int i = 22; i >= 11; i--)
        if (r & (1u << i)) r ^= 0xC75u << (i - 11);
    uint32_t cw23 = ((uint32_t)(data & 0xFFFu) << 11) | (r & 0x7FFu);
    uint32_t par = 0;
    for (uint32_t x = cw23; x; x >>= 1) par ^= x & 1u;
    return (uint16_t)(((r & 0x7FFu) << 1) | par);
}

uint32_t m17_golay24_encode(uint16_t data12)
{
    data12 &= 0xFFFu;
    return ((uint32_t)data12 << 12) | golay_check12(data12);
}

static uint32_t golay_syndrome(uint32_t cw)
{
    return golay_check12((uint16_t)(cw >> 12)) ^ (cw & 0xFFFu);
}

/* syndrome -> error pattern for weight <= 3 (2325 patterns, all distinct). */
static uint32_t g_syn_table[4096];
static uint8_t  g_syn_weight[4096]; /* 0xFF = no pattern of weight <= 3 */
static volatile int g_syn_ready;

static void golay_init(void)
{
    if (g_syn_ready) return;
    memset(g_syn_weight, 0xFF, sizeof g_syn_weight);
    g_syn_weight[0] = 0; g_syn_table[0] = 0;
    for (int a = 0; a < 24; a++) {
        uint32_t e1 = 1u << a;
        uint32_t s = golay_syndrome(e1);
        if (g_syn_weight[s] > 1) { g_syn_weight[s] = 1; g_syn_table[s] = e1; }
        for (int b = a + 1; b < 24; b++) {
            uint32_t e2 = e1 | (1u << b);
            s = golay_syndrome(e2);
            if (g_syn_weight[s] > 2) { g_syn_weight[s] = 2; g_syn_table[s] = e2; }
            for (int c = b + 1; c < 24; c++) {
                uint32_t e3 = e2 | (1u << c);
                s = golay_syndrome(e3);
                if (g_syn_weight[s] > 3) { g_syn_weight[s] = 3; g_syn_table[s] = e3; }
            }
        }
    }
    g_syn_ready = 1;
}

uint16_t m17_golay24_decode(uint32_t cw, int *errors)
{
    golay_init();
    cw &= 0xFFFFFFu;
    uint32_t s = golay_syndrome(cw);
    if (g_syn_weight[s] == 0xFF) {
        if (errors) *errors = -1;
        return (uint16_t)(cw >> 12);
    }
    if (errors) *errors = g_syn_weight[s];
    return (uint16_t)((cw ^ g_syn_table[s]) >> 12);
}

uint16_t m17_golay24_decode_soft(const uint16_t soft[24], int *errors)
{
    uint32_t hard = 0;
    for (int i = 0; i < 24; i++) hard = (hard << 1) | (soft[i] >= 0x8000u);
    int e;
    uint16_t d = m17_golay24_decode(hard, &e);
    if (e >= 0) { if (errors) *errors = e; return d; }
    /* Chase-II style: flip combinations of the 5 least reliable bits */
    int idx[5]; uint16_t rel[5];
    /* only genuinely uncertain bits are candidates: with hard input (all
     * reliabilities maximal) a 4-error word stays flagged as uncorrectable */
    for (int k = 0; k < 5; k++) { idx[k] = -1; rel[k] = 0x6000; }
    for (int i = 0; i < 24; i++) {
        uint16_t r = soft[i] >= 0x8000u ? (uint16_t)(soft[i] - 0x8000u) : (uint16_t)(0x7FFFu - soft[i]);
        for (int k = 0; k < 5; k++) {
            if (r < rel[k]) {
                for (int m = 4; m > k; m--) { rel[m] = rel[m - 1]; idx[m] = idx[m - 1]; }
                rel[k] = r; idx[k] = i; break;
            }
        }
    }
    uint32_t best_cost = UINT32_MAX; uint16_t best = d; int found = 0;
    for (int mask = 1; mask < 32; mask++) {
        uint32_t t = hard;
        for (int k = 0; k < 5; k++) if ((mask >> k) & 1 && idx[k] >= 0) t ^= 1u << (23 - idx[k]);
        int e2; uint16_t d2 = m17_golay24_decode(t, &e2);
        if (e2 < 0) continue;
        uint32_t cw = m17_golay24_encode(d2), cost = 0;
        for (int i = 0; i < 24; i++) {
            int bit = (cw >> (23 - i)) & 1;
            cost += bit ? (0xFFFFu - soft[i]) : soft[i];
        }
        if (cost < best_cost) { best_cost = cost; best = d2; found = 1; }
    }
    if (errors) {
        if (!found) *errors = -1;
        else { uint32_t x = m17_golay24_encode(best) ^ hard; int n = 0; while (x) { n += x & 1; x >>= 1; } *errors = n; }
    }
    return best;
}

/* ---- convolutional code: G1 = 1+D^3+D^4 (0x19), G2 = 1+D+D^2+D^4 (0x17) */
static inline uint8_t parity5(uint32_t x) { x &= 0x1F; x ^= x >> 4; x ^= x >> 2; x ^= x >> 1; return x & 1u; }

void m17_conv_encode(const uint8_t *in, size_t n, uint8_t *out)
{
    uint32_t sr = 0;
    for (size_t i = 0; i < n + 4; i++) {
        uint8_t b = i < n ? (in[i] & 1u) : 0u;
        sr = ((sr << 1) | b) & 0x1Fu;
        out[2 * i] = parity5(sr & 0x19u);
        out[2 * i + 1] = parity5(sr & 0x17u);
    }
}

uint32_t m17_viterbi_decode_soft(const uint16_t *soft, size_t n, uint8_t *out)
{
    enum { NS = 16 };
    size_t steps = n + 4;
    uint32_t pm[NS], npm[NS];
    /* survivor: previous-state LSB bit dropped when shifting; store decision */
    uint8_t dec[260][NS]; /* 4 KiB on the stack; frames are at most 248 steps */
    if (steps > 260) return UINT32_MAX;
    for (int s = 0; s < NS; s++) pm[s] = s ? 0x3FFFFFFFu : 0u;
    for (size_t t = 0; t < steps; t++) {
        uint32_t s1 = soft[2 * t], s2 = soft[2 * t + 1];
        for (int ns = 0; ns < NS; ns++) {
            uint32_t in = (uint32_t)ns & 1u;
            uint32_t best = UINT32_MAX; uint8_t bd = 0;
            for (uint32_t d = 0; d < 2; d++) {
                uint32_t ps = (uint32_t)(ns >> 1) | (d << 3);
                uint32_t sr = ((ps << 1) | in) & 0x1Fu;
                uint32_t o1 = parity5(sr & 0x19u), o2 = parity5(sr & 0x17u);
                uint32_t c = pm[ps] + (o1 ? 0xFFFFu - s1 : s1) + (o2 ? 0xFFFFu - s2 : s2);
                if (c < best) { best = c; bd = (uint8_t)d; }
            }
            npm[ns] = best;
            dec[t][ns] = bd;
        }
        memcpy(pm, npm, sizeof pm);
    }
    /* trace back from state 0 (flush bits are zero) */
    uint32_t st = 0;
    for (size_t t = steps; t-- > 0;) {
        if (t < n) out[t] = st & 1u;
        st = (st >> 1) | ((uint32_t)dec[t][st] << 3);
    }
    return pm[0];
}

/* ---- puncturing -------------------------------------------------------- */
static const uint8_t P1[61] = {
    1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1,
    1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1, 1,0,1,1 };
static const uint8_t P2[12] = { 1,1,1,1,1,1,1,1,1,1,1,0 };
static const uint8_t P3[8]  = { 1,1,1,1,1,1,1,0 };

static const uint8_t *pattern(m17_punct_t p, size_t *len)
{
    switch (p) {
    case M17_PUNCT_P1: *len = 61; return P1;
    case M17_PUNCT_P2: *len = 12; return P2;
    default: *len = 8; return P3;
    }
}

size_t m17_puncture(const uint8_t *in, size_t n, m17_punct_t p, uint8_t *out)
{
    size_t pl; const uint8_t *pat = pattern(p, &pl);
    size_t k = 0;
    for (size_t i = 0; i < n; i++) if (pat[i % pl]) out[k++] = in[i];
    return k;
}

size_t m17_depuncture_soft(const uint16_t *in, size_t n_in, m17_punct_t p, uint16_t *out, size_t n_type2)
{
    size_t pl; const uint8_t *pat = pattern(p, &pl);
    size_t k = 0;
    for (size_t i = 0; i < n_type2; i++) {
        if (pat[i % pl] && k < n_in) out[i] = in[k++];
        else out[i] = M17_SOFT_ERASURE;
    }
    return k;
}

/* ---- interleaver: QPP pi(x) = (45x + 92x^2) mod 368 ------------------- */
static inline size_t qpp(size_t x) { return (45u * x + 92u * x * x) % 368u; }

void m17_interleave(const uint8_t in[M17_PAYLOAD_BITS], uint8_t out[M17_PAYLOAD_BITS])
{
    for (size_t i = 0; i < M17_PAYLOAD_BITS; i++) out[i] = in[qpp(i)];
}

void m17_deinterleave(const uint8_t in[M17_PAYLOAD_BITS], uint8_t out[M17_PAYLOAD_BITS])
{
    for (size_t i = 0; i < M17_PAYLOAD_BITS; i++) out[qpp(i)] = in[i];
}

void m17_deinterleave_soft(const uint16_t in[M17_PAYLOAD_BITS], uint16_t out[M17_PAYLOAD_BITS])
{
    for (size_t i = 0; i < M17_PAYLOAD_BITS; i++) out[qpp(i)] = in[i];
}

/* ---- randomizer (appendix B) ------------------------------------------ */
static const uint8_t RAND_SEQ[46] = {
    0xD6, 0xB5, 0xE2, 0x30, 0x82, 0xFF, 0x84, 0x62, 0xBA, 0x4E, 0x96, 0x90,
    0xD8, 0x98, 0xDD, 0x5D, 0x0C, 0xC8, 0x52, 0x43, 0x91, 0x1D, 0xF8, 0x6E,
    0x68, 0x2F, 0x35, 0xDA, 0x14, 0xEA, 0xCD, 0x76, 0x19, 0x8D, 0xD5, 0x80,
    0xD1, 0x33, 0x87, 0x13, 0x57, 0x18, 0x2D, 0x29, 0x78, 0xC3 };

void m17_randomize(uint8_t bits[M17_PAYLOAD_BITS])
{
    for (size_t i = 0; i < M17_PAYLOAD_BITS; i++)
        bits[i] ^= (RAND_SEQ[i >> 3] >> (7 - (i & 7))) & 1u;
}

void m17_derandomize_soft(uint16_t soft[M17_PAYLOAD_BITS])
{
    for (size_t i = 0; i < M17_PAYLOAD_BITS; i++)
        if ((RAND_SEQ[i >> 3] >> (7 - (i & 7))) & 1u) soft[i] = (uint16_t)(0xFFFFu - soft[i]);
}
