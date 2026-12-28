// SPDX-License-Identifier: MIT
// What the host tests need around the receiver; in no firmware.
#include "lrd50.h"
#include <string.h>

typedef struct { int32_t what, fmt; uint32_t at, start; float hz; int32_t erased; uint8_t bits[72]; int8_t tag[16][4]; } ev_t;

int h_feed(lrd_t *d, const int16_t *x, uint32_t n, uint32_t block, uint32_t *clock, ev_t *out, int most)
{
	int c = 0;
	for (uint32_t i = 0; i < n; i += block) {
		const uint32_t m = n - i < block ? n - i : block;
		const int ev = lrd_block(d, x + i, m);
		*clock += m;
		if (!ev) continue;
		if (c < most) {
			ev_t *e = out + c;
			memset(e, 0, sizeof *e);
			e->what = ev;
			e->fmt = d->fmt;
			e->at = *clock;
			// first sample of the first data tone; the receiver's two filters delay by 3 and 7 samples
			if (ev == LRD_OPEN) e->start = *clock - (d->n * 2 + d->odd - (d->start >> 3)) + 2 * TONE_N - 10;
			e->hz = (float)((int32_t)d->f0 * 4000. / 4294967296.);
			e->erased = d->erased;
			memcpy(e->bits, d->bits, sizeof d->bits);
			memcpy(e->tag, d->tag, sizeof d->tag);
		}
		c++;
	}
	return c;
}

int h_tones(const lrd_par_t *p, int fmt, const uint8_t *b, uint32_t pair, int msg, uint8_t *out)
{
	lrd_tx_t t;
	int n = 0, v;
	lrd_tx_open(&t, p, (unsigned)fmt, b, pair, (uint8_t)msg);
	while ((v = lrd_tx_tone(&t)) >= 0) out[n++] = (uint8_t)v;
	return n;
}

int h_rate(void) { return RATE; }
int h_fmt(const lrd_t *d) { return d->fmt; }
int h_state(const lrd_t *d) { return d->state; }
double h_f0(const lrd_t *d) { return (int32_t)d->f0 * 4000. / 4294967296.; }
void h_soft(const lrd_t *d, int8_t *o, int n) { memcpy(o, d->u.r.soft, (size_t)n); }
int h_text(const uint8_t *b, int nbits, int32_t *out, int most)
{
	lrd_text_t t;
	int n = 0;
	int32_t c;
	lrd_text_open(&t, b, (unsigned)nbits);
	while ((c = lrd_text_next(&t)) > 0 && n < most) out[n++] = c;
	return c < 0 ? -1 : t.plain ? 10000 + n : n;
}
int h_alive(const lrd_t *d) { return d->u.r.u.t.alive; }
void h_viterbi(const int8_t *soft, int k, uint8_t *out)
{
	lrd_par_t p = { .formats = 1, .format = { { 1190, (uint16_t)k } } };
	lrd_t d;
	int16_t x[1] = { 0 };
	lrd_open(&d, &p);
	d.state = LRD_DECODE;
	memcpy(d.u.r.soft, soft, (size_t)(RATE * k));
	while (lrd_block(&d, x, 1) != LRD_DONE) {}
	memcpy(out, d.bits, sizeof d.bits);
}
