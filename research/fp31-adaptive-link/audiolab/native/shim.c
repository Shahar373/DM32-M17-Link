// SPDX-License-Identifier: MIT
// Audio Lab, host only: one flat interface over the codec sources the radio firmware compiles. Memory in, memory out.
// Built twice, on the listener's own computer, from sources fetched and checked by s5lab/build.py. The library is never distributed.
//   LAB_MBE  RadioFoundry core/mbe: kind 4400 (IMBE), 2400 (MBE 2400)
//   LAB_C2   c2fx: kind 3200;  c2x1600: kind 1600
// lab_decode with bits == NULL is a lost frame, given to the codec exactly as the firmware gives it.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

#ifdef LAB_MBE
#include "mbe/imbe.h"
#include "mbe/mbe2400.h"
#include "mbe/mbe_est.h"
typedef struct {
	int kind;
	mbe2400_state_t es2, ds2;
	imbe_state_t es4;
	imbe_dec_state_t ds4;
	mbe_est_state_t est;
	mbe_params_t ep, dp;
	int32_t ebuf[MBE_BUF_WORDS], dbuf[MBE_BUF_WORDS];
	mbe_state_t ms;
	mbe_frame_t prev, cur;
	mbe2400_enc_mem_t e2;
	mbe2400_mem_t d2;
	imbe_enc_mem_t e4;
	imbe_mem_t d4;
} ctx_t;

API int lab_samples(int kind) { return kind == 2400 || kind == 4400 ? 160 : 0; }
API int lab_bytes(int kind) { return kind == 2400 ? MBE2400_BYTES : kind == 4400 ? IMBE_BYTES : 0; }

API void *lab_open(int kind)
{
	ctx_t *c = lab_bytes(kind) ? calloc(1, sizeof *c) : NULL;

	if (c == NULL)
		return NULL;
	c->kind = kind;
	c->e2 = (mbe2400_enc_mem_t){ &c->es2, &c->est, &c->ep, c->ebuf };
	c->d2 = (mbe2400_mem_t){ &c->ds2, &c->dp, { &c->ms, &c->prev, &c->cur, c->dbuf } };
	c->e4 = (imbe_enc_mem_t){ &c->es4, &c->est, &c->ep, c->ebuf };
	c->d4 = (imbe_mem_t){ &c->ds4, &c->dp, { &c->ms, &c->prev, &c->cur, c->dbuf } };
	if (kind == 2400) {
		mbe2400_enc_init(&c->e2);
		mbe2400_dec_init(&c->d2);
	} else {
		imbe_enc_init(&c->e4);
		imbe_dec_init(&c->d4);
	}
	return c;
}

API void lab_encode(void *p, const int16_t *pcm, uint8_t *bits)
{
	ctx_t *c = p;

	if (c->kind == 2400)
		mbe2400_enc_frame(&c->e2, pcm, bits);
	else
		imbe_enc_frame(&c->e4, pcm, bits);
}

API void lab_decode(void *p, const uint8_t *bits, int16_t *pcm)
{
	ctx_t *c = p;

	if (c->kind == 2400)
		mbe2400_dec_frame(&c->d2, bits, NULL, pcm);
	else	// as core/m17hd/m17hd_voice.c does it
		imbe_dec_frame(&c->d4, bits ? bits : imbe_silence, bits ? IMBE_ERRS(0, 0, 0) : IMBE_ERRS_LOST, pcm);
}
#endif

#ifdef LAB_C2
#include "c2fx.h"
#include "c2x1600.h"
typedef struct {
	int kind;
	c2fx_scratch_t es, ds;
	c2fx_enc_t e32;
	c2fx_dec_t d32;
	c2x1600_enc_t e16;
	c2x1600_dec_t d16;
} ctx_t;

API int lab_samples(int kind) { return kind == 3200 ? C2FX_FRAME_LEN : kind == 1600 ? C2X1600_FRAME_LEN : 0; }
API int lab_bytes(int kind) { return kind == 3200 || kind == 1600 ? 8 : 0; }

API void *lab_open(int kind)
{
	ctx_t *c = lab_bytes(kind) ? calloc(1, sizeof *c) : NULL;

	if (c == NULL)
		return NULL;
	c->kind = kind;
	c2fx_enc_init(&c->e32);
	c2fx_dec_init(&c->d32);
	c2x1600_enc_init(&c->e16);
	c2x1600_dec_init(&c->d16);
	return c;
}

API void lab_encode(void *p, const int16_t *pcm, uint8_t *bits)
{
	ctx_t *c = p;

	if (c->kind == 3200)
		c2fx_encode(&c->e32, pcm, bits, &c->es);
	else
		c2x1600_encode(&c->e16, pcm, bits, &c->es);
}

API void lab_decode(void *p, const uint8_t *bits, int16_t *pcm)
{
	ctx_t *c = p;

	if (c->kind == 3200)
		c2fx_decode(&c->d32, bits, pcm, &c->ds);
	else
		c2x1600_decode(&c->d16, bits, pcm, &c->ds);
}
#endif

API void lab_close(void *p) { free(p); }
