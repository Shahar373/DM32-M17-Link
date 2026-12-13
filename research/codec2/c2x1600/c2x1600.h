// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// c2x1600: RESEARCH PROTOTYPE of Codec 2 1600 bit/s (the M17 voice+data codec) in fixed point, built on c2fx 1.0.0's
// internal analysis and synthesis (c2fx is MIT; https://github.com/pskillen/c2fx). Not part of any M17Link release.
//
// What is new here, and what is c2fx's:
//   new    the 1600 bit layout (64 bits per 40 ms), the absolute LSP grid with its ordering and spacing rules, the
//          four-sub-frame interpolation, the four-row encoder pipeline, lost-frame repeat
//   c2fx   pitch, voicing, LPC analysis, the w0 / energy / LSP-to-LPC / envelope / phase / synthesis kernels, which run
//          unchanged; this file calls them through c2fx's private header, so it is tied to c2fx 1.0.0 exactly
//
// The LSP grid is not a table copied from Codec 2: each of the ten scalar quantisers is a uniform grid, and it is
// written here as (first value, step, size), which is what a 1600 bit-stream means (see
// docs/development/CODEC2_NATIVE_RESEARCH.md, "Licence").
#ifndef C2X1600_H
#define C2X1600_H

#include "c2fx.h"

#ifdef __cplusplus
extern "C" {
#endif

#define C2X1600_FRAME_LEN 320 /* 40 ms at 8 kHz */
#define C2X1600_BITS_BYTES 8

typedef struct c2x1600_front {
    uint8_t ready;
    uint8_t prev_voiced;  /* voicing of the last sub-frame of the previous frame */
    uint8_t prev_i;       /* its w0 index */
    uint8_t prev_e;       /* its energy index */
    int16_t prev_lsp_q1[C2FX_PRIV_LSP_ORDER];
} c2x1600_front;

typedef struct c2x1600_idx {
    int v[4];  /* voicing bits, sub-frames 0..3 */
    int i[2];  /* w0 index of sub-frames 1 and 3 */
    int e[2];  /* energy index of sub-frames 1 and 3 */
    int l[C2FX_PRIV_LSP_ORDER]; /* LSP grid indices of sub-frame 3 */
} c2x1600_idx;

typedef struct c2x1600_dec {
    c2fx_dec_t fx;         /* c2fx's synthesis state: phase, noise generator, overlap, background */
    c2x1600_front front;
    c2x1600_idx prev_idx;  /* for lost-frame repeat; between the two halves, the frame being decoded */
    uint8_t lost_run;
    uint8_t half;          /* c2x1600_decode_half: 0 expects the first half; 1 the second; 2 the second after a flush */
    uint8_t half_lost;     /* the frame being decoded is a lost one */
} c2x1600_dec_t;

typedef struct c2x1600_enc {
    int16_t pcm[C2FX_PRIV_PITCH_SPAN - C2FX_PRIV_HOP + C2X1600_FRAME_LEN];
    c2x1600_idx pending;
    int32_t prev_hz_q20;
    uint8_t ready;
    uint8_t base_m2;   /* base voicing two rows back */
    uint8_t base_m1;   /* base voicing of the last row */
    uint8_t tilt_m1;   /* its tilt band */
    uint8_t half;      /* c2x1600_encode_half: which half comes next */
    c2x1600_idx cur;   /* the frame being analysed, between the two halves */
} c2x1600_enc_t;

void c2x1600_dec_init(c2x1600_dec_t *d);
/* bits == NULL: a lost frame (repeated twice with falling energy, then the tail and silence) */
void c2x1600_decode(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_FRAME_LEN], c2fx_scratch_t *scratch);

void c2x1600_enc_init(c2x1600_enc_t *e);
/* One 40 ms frame in, one 64-bit frame out. Like c2fx, the output is the previous frame's (one frame of delay:
 * the last row's voicing needs the next row). */
void c2x1600_encode(c2x1600_enc_t *e, const int16_t pcm[C2X1600_FRAME_LEN], uint8_t bits[C2X1600_BITS_BYTES],
                    c2fx_scratch_t *scratch);

/* The same frame in two 20 ms halves, so that an audio callback every 20 ms carries half of the work (sub-frames, or
 * analysis rows, 0-1 then 2-3). Identical output to the whole-frame calls, which are these two calls in a row; the
 * scratch need not survive between the halves. Decode: bits are read at half 0 only (NULL: lost); half 1 ignores them.
 * Encode: half 0 takes the first 160 samples and writes the 8 output bytes; half 1 takes the next 160. */
#define C2X1600_HALF_LEN (C2X1600_FRAME_LEN / 2)
void c2x1600_decode_half(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_HALF_LEN], c2fx_scratch_t *scratch);
#if defined(CONFIG_TASK_CPU) && CONFIG_TASK_CPU
/* Accumulates dequantisation, envelope and synthesis (including background) ticks. */
void c2x1600_profile_half(c2x1600_dec_t *d, const uint8_t *bits, int16_t pcm[C2X1600_HALF_LEN], c2fx_scratch_t *scratch, uint32_t stages[3]);
#endif
/* End of a call: the last 10 ms still in the overlap, then silence, over one half (160 samples). The decoder starts
 * over (the next frame is a first half) and keeps its noise generator and learned background level */
void c2x1600_dec_flush(c2x1600_dec_t *d, int16_t pcm[C2X1600_HALF_LEN]);
void c2x1600_encode_half(c2x1600_enc_t *e, const int16_t pcm[C2X1600_HALF_LEN], uint8_t bits[C2X1600_BITS_BYTES],
                         c2fx_scratch_t *scratch);

/* Exposed for tests: the grid and the bit layout. */
int c2x1600_lsp_hz(int j, int index);
int c2x1600_lsp_bits(int j);
void c2x1600_unpack(const uint8_t in[8], c2x1600_idx *idx);
void c2x1600_pack(const c2x1600_idx *idx, uint8_t out[8]);

#ifdef __cplusplus
}
#endif
#endif
