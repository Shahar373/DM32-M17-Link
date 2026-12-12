// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// Phase 5A cross-build harness: one codec configuration per build, chosen by a macro, linked bare-metal for the
// CK803S (sizes, stack graph) or as a static Linux ARM binary for the instruction-count proxy (qemu-arm).
//   CFG_FX3200   c2fx decoder (+ encoder unless C2FX_NO_ENCODER)
//   CFG_FX1600   c2fx + the c2x1600 prototype, both modes
//   CFG_REF      reference Codec 2, 3200 and 1600 only (CODEC2_MODE_EN_DEFAULT=0)
//   CFG_NONE     the harness alone: the baseline subtracted from the others
// FRAMES is the number of frames run per mode (0 for the init-only baseline of the instruction counts).
#include <stdint.h>
#include <string.h>

#if defined(CFG_FX3200) || defined(CFG_FX1600)
#include "c2fx.h"
#endif
#ifdef CFG_FX1600
#include "c2x1600.h"
#endif
#ifdef CFG_REF
#include <stdlib.h>
#ifdef REPORT_HEAP
#include <stdio.h>
#endif
#include "codec2.h"
/* With __EMBEDDED__ Codec 2 asks the platform for its allocator; count the bytes so the heap need is visible. */
size_t heap_now, heap_peak;
void *codec2_malloc(size_t n)
{
    size_t *p = malloc(n + sizeof(size_t));
    if (!p) return 0;
    *p = n; heap_now += n; if (heap_now > heap_peak) heap_peak = heap_now;
    return p + 1;
}
void *codec2_calloc(size_t m, size_t n) { void *p = codec2_malloc(m * n); if (p) memset(p, 0, m * n); return p; }
void codec2_free(void *q) { if (q) { size_t *p = (size_t *)q - 1; heap_now -= *p; free(p); } }
#endif

#ifndef FRAMES
#define FRAMES 50
#endif

/* Input. Bare metal: a deterministic generator (sizes only, nothing is timed). Under qemu-arm (-DINPUT_FILES):
 * real speech and a reference-encoded bit-stream read into memory before the codec runs; the init-only baseline
 * (FRAMES=0) reads the same files, so the reads cancel out of the instruction counts. */
static int16_t pcm[320];
static uint8_t bits[8];
static uint32_t rng = 0xC0FFEEu;
static uint32_t xr(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }

#ifdef INPUT_FILES
#include <stdio.h>
#define MAXS (8000 * 12)
static int16_t speech[MAXS];
static uint8_t stream3200[8 * 600], stream1600[8 * 300];
static long ns, nb3200, nb1600, ps, pb3200, pb1600;
static void load(const char *pa, const char *b3, const char *b1)
{
    FILE *f = fopen(pa, "rb"); ns = f ? (long)fread(speech, 2, MAXS, f) : 0; if (f) fclose(f);
    f = fopen(b3, "rb"); nb3200 = f ? (long)fread(stream3200, 1, sizeof stream3200, f) : 0; if (f) fclose(f);
    f = fopen(b1, "rb"); nb1600 = f ? (long)fread(stream1600, 1, sizeof stream1600, f) : 0; if (f) fclose(f);
}
static void make_pcm(int n) { for (int i = 0; i < n; i++) { pcm[i] = ns ? speech[ps] : 0; if (++ps >= ns) ps = 0; } }
static void make_bits_m(int mode)
{
    uint8_t *s = mode == 3200 ? stream3200 : stream1600;
    long n = mode == 3200 ? nb3200 : nb1600, *p = mode == 3200 ? &pb3200 : &pb1600;
    for (int j = 0; j < 8; j++) bits[j] = n ? s[*p + j] : (uint8_t)xr();
    if (n) { *p += 8; if (*p + 8 > n) *p = 0; }
}
#else
static int32_t y1, y2, ph;
static void make_pcm(int n)
{
    for (int i = 0; i < n; i++) {
        int32_t ex = (ph++ % 67) == 0 ? 6000 : ((int32_t)(xr() & 127) - 64);
        int32_t y = ex + ((y1 * 3595) >> 11) - ((y2 * 1848) >> 11);   /* r = 0.95 at 500 Hz */
        y = y > 32767 ? 32767 : (y < -32767 ? -32767 : y);
        y2 = y1; y1 = y;
        pcm[i] = (int16_t)y;
    }
}
static void make_bits_m(int mode) { (void)mode; for (int j = 0; j < 8; j++) bits[j] = (uint8_t)xr(); }
#endif

volatile uint32_t sink;

/* -DPROFILE_MARKS (arm_profile.sh): an empty call before and after each timed codec call, so that a trace can count
 * the instructions of each call, here each 20 ms half, and find the peak, not only the average. */
#ifdef PROFILE_MARKS
__attribute__((noinline)) void prof_mark_begin(void) { __asm__ volatile(""); }
__attribute__((noinline)) void prof_mark_end(void) { __asm__ volatile(""); }
#define TIMED(call) do { prof_mark_begin(); call; prof_mark_end(); } while (0)
#else
#define TIMED(call) call
#endif

static void consume(const void *p, int n)
{
    const uint8_t *b = p;
    uint32_t h = 0;
    for (int i = 0; i < n; i++) h = h * 31 + b[i];
    sink += h;
}

#if defined(CFG_FX3200) || defined(CFG_FX1600)
static c2fx_scratch_t scratch;
static c2fx_dec_t fxd;
#ifndef C2FX_NO_ENCODER
static c2fx_enc_t fxe;
#endif
#endif
#ifdef CFG_FX1600
static c2x1600_dec_t xd;
#ifndef C2FX_NO_ENCODER
static c2x1600_enc_t xe;
#endif
#endif

int main(int argc, char **argv)
{
    (void)argc; (void)argv;
#ifdef INPUT_FILES
    if (argc > 3) load(argv[1], argv[2], argv[3]);
#endif
#if defined(CFG_FX3200) || defined(CFG_FX1600)
    c2fx_dec_init(&fxd);
#ifndef C2FX_NO_ENCODER
    c2fx_enc_init(&fxe);
#endif
#ifdef RUN_DEC3200
    for (int f = 0; f < FRAMES; f++) { make_bits_m(3200); TIMED(c2fx_decode(&fxd, bits, pcm, &scratch)); consume(pcm, 320); }
#endif
#if defined(RUN_ENC3200) && !defined(C2FX_NO_ENCODER)
    for (int f = 0; f < FRAMES; f++) { make_pcm(160); TIMED(c2fx_encode(&fxe, pcm, bits, &scratch)); consume(bits, 8); }
#endif
#endif
#ifdef CFG_FX1600
    c2x1600_dec_init(&xd);
#ifndef C2FX_NO_ENCODER
    c2x1600_enc_init(&xe);
#endif
#ifdef RUN_DEC1600
    for (int f = 0; f < FRAMES; f++) {
        make_bits_m(1600);
        TIMED(c2x1600_decode_half(&xd, bits, pcm, &scratch));
        TIMED(c2x1600_decode_half(&xd, bits, pcm + C2X1600_HALF_LEN, &scratch));
        consume(pcm, 640);
    }
#endif
#if defined(RUN_ENC1600) && !defined(C2FX_NO_ENCODER)
    for (int f = 0; f < FRAMES; f++) {
        make_pcm(320);
        TIMED(c2x1600_encode_half(&xe, pcm, bits, &scratch));
        TIMED(c2x1600_encode_half(&xe, pcm + C2X1600_HALF_LEN, bits, &scratch));
        consume(bits, 8);
    }
#endif
#endif
#ifdef CFG_REF
    struct CODEC2 *c3 = codec2_create(CODEC2_MODE_3200);
#ifdef REPORT_HEAP
    printf("heap_after_create_3200 %lu\n", (unsigned long)heap_now);
#endif
    struct CODEC2 *c1 = codec2_create(CODEC2_MODE_1600);
#ifdef REPORT_HEAP
    printf("heap_after_create_1600 %lu\n", (unsigned long)heap_now);
#endif
#ifdef RUN_DEC3200
    for (int f = 0; f < FRAMES; f++) { make_bits_m(3200); codec2_decode(c3, pcm, bits); consume(pcm, 320); }
#endif
#ifdef RUN_ENC3200
    for (int f = 0; f < FRAMES; f++) { make_pcm(160); codec2_encode(c3, bits, pcm); consume(bits, 8); }
#endif
#ifdef RUN_DEC1600
    for (int f = 0; f < FRAMES; f++) { make_bits_m(1600); codec2_decode(c1, pcm, bits); consume(pcm, 640); }
#endif
#ifdef RUN_ENC1600
    for (int f = 0; f < FRAMES; f++) { make_pcm(320); codec2_encode(c1, bits, pcm); consume(bits, 8); }
#endif
#ifdef REPORT_HEAP
    printf("heap_peak %lu heap_live %lu\n", (unsigned long)heap_peak, (unsigned long)heap_now);
#endif
    codec2_destroy(c3);
    codec2_destroy(c1);
#endif
    make_pcm(1);
    make_bits_m(3200);
    return (int)(sink & 1);
}
