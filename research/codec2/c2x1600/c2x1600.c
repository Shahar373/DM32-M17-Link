// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Portions (the energy table and the two w0 helpers, marked) are copied from c2fx 1.0.0 src/c2fx_quant.c,
// Copyright (c) 2026 The c2fx Authors, MIT.
//
// RESEARCH PROTOTYPE: Codec 2 1600 in fixed point on c2fx's kernels. See c2x1600.h.

#include "c2x1600.h"

#include "c2fx_internal.h"
#include "c2x1600_env.h"

#include <stddef.h>

/* ---- the 1600 bit-stream ------------------------------------------------------------------------------------
 * 64 bits per 40 ms, MSB of byte 0 first, every field binary-reflected Gray (as at 3200):
 *   v0:1  v1:1 w0(1):7 e(1):5  v2:1  v3:1 w0(3):7 e(3):5  lsp0..9: 4,4,4,4,4,4,4,3,3,2
 * LSP j of sub-frame 3 is first[j] + step[j] * index, in Hz. These ten uniform grids are the whole quantiser.
 */
static const struct { int16_t first, step; uint8_t bits; } grid[C2FX_PRIV_LSP_ORDER] = {
    {225, 25, 4}, {325, 25, 4}, {500, 50, 4}, {700, 100, 4}, {950, 100, 4},
    {1100, 100, 4}, {1500, 100, 4}, {2300, 100, 3}, {2500, 100, 3}, {2900, 200, 2},
};

int c2x1600_lsp_hz(int j, int index) { return grid[j].first + grid[j].step * index; }
int c2x1600_lsp_bits(int j) { return grid[j].bits; }

static unsigned get_field(const uint8_t in[8], int *bit, int width)
{
    unsigned v = 0, n;

    for (int i = 0; i < width; i++, (*bit)++) {
        v = (v << 1) | (unsigned)((in[*bit >> 3] >> (7 - (*bit & 7))) & 1);
    }
    for (n = v >> 1; n; n >>= 1) {
        v ^= n; /* Gray to binary */
    }
    return v;
}

static void put_field(uint8_t out[8], int *bit, int width, unsigned v)
{
    v ^= v >> 1;
    for (int i = width - 1; i >= 0; i--, (*bit)++) {
        out[*bit >> 3] |= (uint8_t)(((v >> i) & 1u) << (7 - (*bit & 7)));
    }
}

void c2x1600_unpack(const uint8_t in[8], c2x1600_idx *x)
{
    int b = 0;

    for (int h = 0; h < 2; h++) {
        x->v[2 * h] = (int)get_field(in, &b, 1);
        x->v[2 * h + 1] = (int)get_field(in, &b, 1);
        x->i[h] = (int)get_field(in, &b, 7);
        x->e[h] = (int)get_field(in, &b, 5);
    }
    for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++) {
        x->l[j] = (int)get_field(in, &b, grid[j].bits);
    }
}

void c2x1600_pack(const c2x1600_idx *x, uint8_t out[8])
{
    int b = 0;

    for (int j = 0; j < 8; j++) {
        out[j] = 0;
    }
    for (int h = 0; h < 2; h++) {
        put_field(out, &b, 1, (unsigned)x->v[2 * h]);
        put_field(out, &b, 1, (unsigned)x->v[2 * h + 1]);
        put_field(out, &b, 7, (unsigned)x->i[h]);
        put_field(out, &b, 5, (unsigned)x->e[h]);
    }
    for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++) {
        put_field(out, &b, grid[j].bits, (unsigned)x->l[j]);
    }
}

/* ---- from c2fx 1.0.0 src/c2fx_quant.c (MIT) ------------------------------------------------------------------ */
/* log2(10^((-10 + q1 * 25/32) / 10)) in Q11; q1 is twice an energy index, or the sum of two. */
static const int16_t energy_log2_q11[63] = {
    -6803, -6272, -5740, -5209, -4677, -4146, -3614, -3083,
    -2551, -2020, -1488, -957, -425, 106, 638, 1169,
    1701, 2232, 2764, 3295, 3827, 4358, 4890, 5421,
    5953, 6484, 7016, 7547, 8079, 8610, 9142, 9673,
    10205, 10736, 11268, 11799, 12331, 12863, 13394, 13926,
    14457, 14989, 15520, 16052, 16583, 17115, 17646, 18178,
    18709, 19241, 19772, 20304, 20835, 21367, 21898, 22430,
    22961, 23493, 24024, 24556, 25087, 25619, 26150
};

static uint32_t w0_from_index(int index)
{
    uint32_t n = (uint32_t)(128 + 7 * index) * 1048576u;

    return (n + 2u) / 5u;
}

static uint32_t w0_from_sum(int sum)
{
    uint32_t n = (uint32_t)(256 + 7 * sum) * 524288u;

    return (n + 2u) / 5u;
}
/* ---- end of the c2fx copy -------------------------------------------------------------------------------------- */

/* 0.1 rad in Q1 Hz (0.5 Hz units): 0.1 * 4000 / pi * 2 = 254.65 */
#define SWAP_NUDGE_Q1 255

/* The received LSPs, Q1 Hz: grid values, put in order, then spread (50 Hz apart below the fifth, 100 Hz above).
 * Same rules as Codec 2's decoder at 1600, in 0.5 Hz units instead of radians. */
static void lsp_dequant(const int l[C2FX_PRIV_LSP_ORDER], int16_t q1[C2FX_PRIV_LSP_ORDER])
{
    int32_t v[C2FX_PRIV_LSP_ORDER];
    int guard = 0;

    for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++) {
        v[j] = 2 * c2x1600_lsp_hz(j, l[j]);
    }
    for (int j = 1; j < C2FX_PRIV_LSP_ORDER; j++) {
        if (v[j] < v[j - 1] && guard++ < 100) {
            int32_t t = v[j - 1];

            v[j - 1] = v[j] - SWAP_NUDGE_Q1;
            v[j] = t + SWAP_NUDGE_Q1;
            j = 1; /* as the reference: the loop's increment makes the next check j = 2 */
        }
    }
    for (int j = 1; j < 4; j++) {
        if (v[j] - v[j - 1] < 100) {
            v[j] = v[j - 1] + 100;
        }
    }
    for (int j = 4; j < C2FX_PRIV_LSP_ORDER; j++) {
        if (v[j] - v[j - 1] < 200) {
            v[j] = v[j - 1] + 200;
        }
    }
    for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++) {
        int32_t x = v[j] < 0 ? 0 : (v[j] > 8000 ? 8000 : v[j]);

        q1[j] = (int16_t)x;
    }
}

/* Sub-frame k (0..3) of the frame idx, given the previous frame's front. */
static void dequant_sub(const c2x1600_front *st, const c2x1600_idx *x, const int16_t cur_q1[C2FX_PRIV_LSP_ORDER],
                        int k, c2fx_priv_subframe *out)
{
    int startup = !st->ready;

    out->pitch_mid = 0;
    if (k & 1) { /* 1 and 3 carry their own w0 and energy */
        int h = k >> 1;

        out->voiced = x->v[k];
        out->pitch_key = x->i[h];
        out->w0 = w0_from_index(x->i[h]);
        out->energy_log2_q11 = energy_log2_q11[2 * x->e[h]];
    } else {
        /* 0 lies between the previous frame's sub-frame 3 and this frame's 1; 2 between 1 and 3 */
        int pv = k == 0 ? st->prev_voiced : x->v[1];
        int pi = k == 0 ? st->prev_i : x->i[0];
        int pe = k == 0 ? st->prev_e : x->e[0];
        int nv = k == 0 ? x->v[1] : x->v[3];
        int ni = k == 0 ? x->i[0] : x->i[1];
        int ne = k == 0 ? x->e[0] : x->e[1];

        out->voiced = x->v[k] && (pv || nv);
        if (!out->voiced) {
            out->pitch_key = 0;
        } else if (!pv) {
            out->pitch_key = ni;
        } else if (!nv) {
            out->pitch_key = pi;
        } else {
            out->pitch_key = pi + ni;
            out->pitch_mid = 1;
        }
        out->w0 = out->pitch_mid ? w0_from_sum(out->pitch_key) : w0_from_index(out->pitch_key);
        if (k == 0 && startup) {
            out->energy_log2_q11 = (int16_t)(energy_log2_q11[2 * ne] / 2); /* dB midpoint with 0 dB */
        } else {
            out->energy_log2_q11 = energy_log2_q11[pe + ne];
        }
    }
    /* LSPs: sub-frame 3 as received, 0..2 at 1/4, 2/4, 3/4 of the way from the previous frame's */
    for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++) {
        int32_t prev = startup ? (int32_t)((8000 * j + 5) / 11) : st->prev_lsp_q1[j]; /* j * pi / 11, Q1 Hz */

        out->lsp_q1[j] = (int16_t)((prev * (3 - k) + cur_q1[j] * (k + 1)) / 4);
    }
}

void c2x1600_dec_init(c2x1600_dec_t *d)
{
    *d = (c2x1600_dec_t){0};
    c2fx_dec_init(&d->fx);
}

/* the OLA tail, then silence, over one half; the decoder restarts (keeping the noise generator and background) */
static void flush_half(c2x1600_dec_t *d, int16_t pcm[C2X1600_HALF_LEN])
{
    uint32_t rng = d->fx.rng;
    int16_t bg = d->fx.bg_log2_q11;

    c2fx_ola_tail(d->fx.ola, pcm);
    for (int n = C2FX_PRIV_HOP; n < C2X1600_HALF_LEN; n++) {
        pcm[n] = 0;
    }
    c2x1600_dec_init(d);
    d->fx.rng = rng;
    d->fx.bg_log2_q11 = bg;
}

#if defined(CONFIG_TASK_CPU) && CONFIG_TASK_CPU
#include "hal_time.h"
#define BEGIN_STAGE() uint32_t tick = stages ? hal_cycles() : 0
#define END_STAGE(i) do { if (stages) stages[i] += hal_cycles() - tick; } while (0)
#define NEXT_STAGE() do { if (stages) tick = hal_cycles(); } while (0)
static inline void decode_inner(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_HALF_LEN], c2fx_scratch_t *scratch, uint32_t stages[3])
#else
#define BEGIN_STAGE() ((void)0)
#define END_STAGE(i) ((void)0)
#define NEXT_STAGE() ((void)0)
void c2x1600_decode_half(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_HALF_LEN], c2fx_scratch_t *scratch)
#endif
{
    struct c2fx_priv_dec_scratch *sc = &scratch->dec;
    c2x1600_idx x;
    int16_t cur_q1[C2FX_PRIV_LSP_ORDER];
    uint32_t rng;
    int k0;

    if (d->half == 2) {
        for (int n = 0; n < C2X1600_HALF_LEN; n++) {
            pcm[n] = 0;
        }
        d->half = 0;
        return;
    }
    if (d->half == 0) {
        int lost = bits == NULL;

        if (lost) {
            /* two repeats (80 ms) with the energy down 3.1 dB each, then the tail and silence (as c2fx at 3200) */
            if (!d->front.ready || ++d->lost_run > 2) {
                flush_half(d, pcm);
                d->half = 2;
                return;
            }
            x = d->prev_idx;
            x.v[0] = x.v[1] = x.v[2] = x.v[3] = d->front.prev_voiced;
            for (int h = 0; h < 2; h++) {
                x.e[h] = x.e[h] >= 2 ? x.e[h] - 2 : 0;
            }
        } else {
            d->lost_run = 0;
            c2x1600_unpack(bits, &x);
        }
        d->prev_idx = x;
        d->half_lost = (uint8_t)lost;
        k0 = 0;
    } else {
        x = d->prev_idx;
        k0 = 2;
    }
    lsp_dequant(x.l, cur_q1);

    rng = d->fx.rng ^ C2FX_PHASE_SEED;
    for (int k = k0; k < k0 + 2; k++) {
        c2fx_priv_subframe *s = &sc->sub[k & 1];
        int32_t floor_q11;

        BEGIN_STAGE();
        dequant_sub(&d->front, &x, cur_q1, k, s);
        END_STAGE(0);
        NEXT_STAGE();
        c2x1600_envelope(s, sc->buffers.envelope.log_den, sc->buffers.envelope.log_num, sc->buffers.envelope.log_p);
        END_STAGE(1);
        NEXT_STAGE();
        floor_q11 = c2fx_bg_step(&d->fx.bg_log2_q11, s, d->half_lost, sc->buffers.synth.spec);
        c2fx_synth_hop(s, sc->buffers.synth.work, sc->buffers.synth.spec, &d->fx.phi1, &rng, floor_q11, d->fx.ola,
                       pcm + (k - k0) * C2FX_PRIV_HOP);
        END_STAGE(2);
    }
    d->fx.rng = rng ^ C2FX_PHASE_SEED;

    if (k0 == 0) {
        d->half = 1;
        return;
    }
    d->half = 0;
    d->front.ready = 1;
    d->front.prev_voiced = (uint8_t)x.v[3];
    d->front.prev_i = (uint8_t)x.i[1];
    d->front.prev_e = (uint8_t)x.e[1];
    for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++) {
        d->front.prev_lsp_q1[j] = cur_q1[j];
    }
}

#undef BEGIN_STAGE
#undef NEXT_STAGE
#undef END_STAGE
#if defined(CONFIG_TASK_CPU) && CONFIG_TASK_CPU
void c2x1600_decode_half(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_HALF_LEN], c2fx_scratch_t *scratch)
{
    decode_inner(d, bits, pcm, scratch, NULL);
}

void c2x1600_profile_half(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_HALF_LEN], c2fx_scratch_t *scratch, uint32_t stages[3])
{
    decode_inner(d, bits, pcm, scratch, stages);
}
#endif

void c2x1600_dec_flush(c2x1600_dec_t *d, int16_t pcm[C2X1600_HALF_LEN])
{
    flush_half(d, pcm);
}

void c2x1600_decode(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_FRAME_LEN], c2fx_scratch_t *scratch)
{
    c2x1600_decode_half(d, bits, pcm, scratch);
    c2x1600_decode_half(d, NULL, pcm + C2X1600_HALF_LEN, scratch);
}

/* ---- encoder ---------------------------------------------------------------------------------------------------- */
#ifndef C2FX_NO_ENCODER
#define HISTORY (C2FX_PRIV_PITCH_SPAN - C2FX_PRIV_HOP)
#define WINDOW_OFFSET (C2FX_PRIV_PITCH_BEFORE - C2FX_PRIV_ANALYSIS_CENTER)

void c2x1600_enc_init(c2x1600_enc_t *e)
{
    *e = (c2x1600_enc_t){0};
}

/* nearest grid point to an LSP in Q16 Hz; a tie takes the lower point, as a nearest-neighbour search that keeps
 * the first minimum does */
static int lsp_index(int j, int32_t hz_q16)
{
    int64_t t = (int64_t)hz_q16 - ((int64_t)grid[j].first << 16);
    int n = 1 << grid[j].bits;
    int k;

    if (t <= 0) {
        return 0;
    }
    /* k = round(t / step), a tie going down */
    {
        int64_t step = (int64_t)grid[j].step << 16;

        k = (int)((t + step / 2 - 1) / step);
    }
    return k < n ? k : n - 1;
}

/* one 10 ms row: base voicing and tilt (c2fx's own steps), pitch in Q20 Hz */
static int32_t row_voicing(c2x1600_enc_t *e, const int16_t *x, int *base, c2fx_voicing_tilt_band *tilt,
                           struct c2fx_priv_enc_scratch *s)
{
    int32_t hz = c2fx_pitch_hz(x, e->prev_hz_q20, s);
    int pass = c2fx_voicing_snr_pass(c2fx_voicing_snr(hz, s));

    *tilt = c2fx_voicing_tilt(x + WINDOW_OFFSET, s);
    *base = c2fx_voicing_base(pass, *tilt);
    e->prev_hz_q20 = *base ? hz : 0;
    return hz;
}

void c2x1600_encode_half(c2x1600_enc_t *e, const int16_t pcm[C2X1600_HALF_LEN], uint8_t bits[C2X1600_BITS_BYTES],
                         c2fx_scratch_t *scratch)
{
    struct c2fx_priv_enc_scratch *s = &scratch->enc;
    int r0 = e->half ? 2 : 0;

    /* rows r0 and r0 + 1 read the history and the new samples up to 80 * (r0 + 2): this half's */
    for (int j = 0; j < C2X1600_HALF_LEN; j++) {
        e->pcm[HISTORY + r0 * C2FX_PRIV_HOP + j] = pcm[j];
    }
    if (r0 == 0) {
        e->cur = (c2x1600_idx){0};
    }
    for (int r = r0; r < r0 + 2; r++) {
        const int16_t *x = e->pcm + r * C2FX_PRIV_HOP;
        c2fx_voicing_tilt_band tilt;
        int base;
        int32_t hz = row_voicing(e, x, &base, &tilt, s);
        /* the previous row's voicing is final now that this row's base is known */
        int fin = c2fx_voicing_final(e->base_m2, e->base_m1, base, (c2fx_voicing_tilt_band)e->tilt_m1);

        if (r == 0) {
            /* closes the pending frame: emit it */
            e->pending.v[3] = fin;
            if (e->ready) {
                c2x1600_pack(&e->pending, bits);
            } else {
                c2x1600_idx z = {0};

                c2x1600_pack(&z, bits);
                e->ready = 1;
            }
        } else {
            e->cur.v[r - 1] = fin;
        }
        if (r & 1) {
            c2fx_enc_row row;

            c2fx_lpc_analyze(x + WINDOW_OFFSET, &row, s);
            e->cur.i[r >> 1] = c2fx_quant_w0_index(hz);
            e->cur.e[r >> 1] = c2fx_quant_energy_index(&row);
            if (r == 3) {
                for (int j = 0; j < C2FX_PRIV_LSP_ORDER; j++) {
                    e->cur.l[j] = lsp_index(j, row.lsp_hz_q16[j]);
                }
            }
        }
        e->base_m2 = e->base_m1;
        e->base_m1 = (uint8_t)base;
        e->tilt_m1 = (uint8_t)tilt;
    }
    if (r0 == 0) {
        e->half = 1;
        return;
    }
    e->half = 0;
    e->pending = e->cur;
    for (int j = 0; j < HISTORY; j++) {
        e->pcm[j] = e->pcm[j + C2X1600_FRAME_LEN];
    }
}

void c2x1600_encode(c2x1600_enc_t *e, const int16_t pcm[C2X1600_FRAME_LEN], uint8_t bits[C2X1600_BITS_BYTES],
                    c2fx_scratch_t *scratch)
{
    c2x1600_encode_half(e, pcm, bits, scratch);
    c2x1600_encode_half(e, pcm + C2X1600_HALF_LEN, bits, scratch);
}
#endif
