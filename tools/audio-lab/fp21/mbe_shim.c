// SPDX-License-Identifier: MIT
// FP2.1 audio research, host only: RadioFoundry's fixed-point MBE codecs (core/mbe, pinned by firmware/upstream.lock,
// fetched at build time, not committed) behind a flat interface for ctypes. Frames go straight from the encoder to the
// decoder: no channel, no FEC errors.
#include <stdlib.h>
#include <string.h>
#include "mbe/mbe2400.h"
#include "mbe/imbe.h"
#include "mbe/mbe_est.h"

typedef struct {
	int kind;	// 2400 or 4400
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

int shim_frame_bytes(int kind) { return kind == 2400 ? MBE2400_BYTES : IMBE_BYTES; }

void *shim_open(int kind)
{
	ctx_t *c = calloc(1, sizeof *c);
	if (c == NULL || (kind != 2400 && kind != 4400)) { free(c); return NULL; }
	c->kind = kind;
	if (kind == 2400) {
		c->e2 = (mbe2400_enc_mem_t){ &c->es2, &c->est, &c->ep, c->ebuf };
		c->d2 = (mbe2400_mem_t){ &c->ds2, &c->dp, { &c->ms, &c->prev, &c->cur, c->dbuf } };
		mbe2400_enc_init(&c->e2);
		mbe2400_dec_init(&c->d2);
	} else {
		c->e4 = (imbe_enc_mem_t){ &c->es4, &c->est, &c->ep, c->ebuf };
		c->d4 = (imbe_mem_t){ &c->ds4, &c->dp, { &c->ms, &c->prev, &c->cur, c->dbuf } };
		imbe_enc_init(&c->e4);
		imbe_dec_init(&c->d4);
	}
	return c;
}

void shim_encode(void *p, const int16_t *pcm, uint8_t *out)
{
	ctx_t *c = p;
	if (c->kind == 2400)
		mbe2400_enc_frame(&c->e2, pcm, out);
	else
		imbe_enc_frame(&c->e4, pcm, out);
}

void shim_decode(void *p, const uint8_t *in, int16_t *pcm)
{
	ctx_t *c = p;
	uint8_t errs;
	if (c->kind == 2400)
		mbe2400_dec_frame(&c->d2, in, &errs, pcm);
	else
		imbe_dec_frame(&c->d4, in, 0, pcm);
}

void shim_close(void *p) { free(p); }
