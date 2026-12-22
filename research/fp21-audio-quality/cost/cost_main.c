// SPDX-License-Identifier: MIT
// FP2.1 research: one codec operation per build, for CK803S size / stack links and for the ARM instruction-count
// proxy (same method as research/codec2/cross). Nothing here runs on a radio.
//   -DCFG=0 harness only, 1 c2fx 3200, 2 MBE 2400, 3 IMBE 4400;  -DENC=1 encode, 0 decode;  -DFRAMES=n
#include <stdint.h>
#ifndef FRAMES
#define FRAMES 50
#endif
#if CFG == 1
#include "c2fx.h"
static c2fx_enc_t e;
static c2fx_dec_t d;
static c2fx_scratch_t scratch;
#define NB 8
#elif CFG == 2 || CFG == 3
#include "mbe/mbe2400.h"
#include "mbe/imbe.h"
#include "mbe/mbe_est.h"
#if CFG == 2
static mbe2400_state_t q;
#define NB 9
#else
#if ENC
static imbe_state_t q;
#else
static imbe_dec_state_t q;
#endif
#define NB 11
#endif
static mbe_est_state_t est;
static mbe_params_t par;
static int32_t buf[MBE_BUF_WORDS];
static mbe_state_t ms;
static mbe_frame_t prev, cur;
#else
#define NB 8
#endif

static int16_t pcm[160];
static uint8_t bits[16];
volatile uint32_t sink;
#ifdef INPUT_FILES
#include <stdio.h>
static int16_t speech[160 * 600];
static uint8_t stream[16 * 600];
#else
volatile int16_t in_pcm[160];
volatile uint8_t in_bits[16];
#endif

int main(int argc, char **argv)
{
	(void)argc;
	(void)argv;
#ifdef INPUT_FILES
	FILE *f = fopen(argv[1], "rb");
	if (!f || fread(speech, 320, 600, f) < FRAMES) return 2;
	fclose(f);
#if !ENC
	f = fopen(argv[2], "rb");
	if (!f || fread(stream, NB, 600, f) < FRAMES) return 2;
	fclose(f);
#endif
#endif
#if CFG == 1
#if ENC
	c2fx_enc_init(&e);
#else
	c2fx_dec_init(&d);
#endif
#elif CFG == 2
#if ENC
	mbe2400_enc_mem_t m = { &q, &est, &par, buf };
	mbe2400_enc_init(&m);
#else
	mbe2400_mem_t m = { &q, &par, { &ms, &prev, &cur, buf } };
	mbe2400_dec_init(&m);
#endif
#elif CFG == 3
#if ENC
	imbe_enc_mem_t m = { &q, &est, &par, buf };
	imbe_enc_init(&m);
#else
	imbe_mem_t m = { &q, &par, { &ms, &prev, &cur, buf } };
	imbe_dec_init(&m);
#endif
#endif
	for (int i = 0; i < FRAMES; i++) {
#ifdef INPUT_FILES
		for (int k = 0; k < 160; k++) pcm[k] = speech[160 * i + k];
		for (int k = 0; k < NB; k++) bits[k] = stream[NB * i + k];
#else
		for (int k = 0; k < 160; k++) pcm[k] = in_pcm[k];
		for (int k = 0; k < NB; k++) bits[k] = in_bits[k];
#endif
#if CFG == 1
#if ENC
		c2fx_encode(&e, pcm, bits, &scratch);
#else
		c2fx_decode(&d, bits, pcm, &scratch);
#endif
#elif CFG == 2
#if ENC
		mbe2400_enc_frame(&m, pcm, bits);
#else
		uint8_t errs;
		mbe2400_dec_frame(&m, bits, &errs, pcm);
#endif
#elif CFG == 3
#if ENC
		imbe_enc_frame(&m, pcm, bits);
#else
		imbe_dec_frame(&m, bits, 0, pcm);
#endif
#endif
		for (int k = 0; k < NB; k++) sink += bits[k];
		sink += (uint32_t)pcm[i % 160];
	}
	return 0;
}
