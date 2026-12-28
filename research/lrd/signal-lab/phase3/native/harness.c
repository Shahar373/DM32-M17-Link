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
// For the statistics of false events. The checksum is XORed with the pair, so any word is accepted by exactly one pair number: which?
uint32_t h_accepted_by(const uint8_t *b, unsigned k) { return lrd_crc(b, k - LRD_CRC) ^ lrd_get(b, k - LRD_CRC, LRD_CRC); }
uint32_t h_random_words(uint64_t seed, uint32_t n, unsigned k, uint32_t below)  // of n random words, how many have a pair number under `below`
{
	uint32_t hit = 0;
	uint64_t x = seed * 0x9E3779B97F4A7C15u | 1;
	uint8_t b[72];
	for (uint32_t i = 0; i < n; i++) {
		for (unsigned j = 0; j < sizeof b; j += 8) {
			x ^= x << 13; x ^= x >> 7; x ^= x << 17;
			const uint64_t y = x * 0x2545F4914F6CDD1Du;
			memcpy(b + j, &y, 8);
		}
		hit += h_accepted_by(b, k) < below;
	}
	return hit;
}
// A window of the answer search: the highest sum it ever reached, quarter nats over its floor, and its event
int h_answer_top(lrd_t *d, const int16_t *x, uint32_t n, int *event)
{
	int top = -1000;
	*event = 0;
	for (uint32_t i = 0; i + 256 <= n; i += 256) {
		const int ev = lrd_block(d, x + i, 256);
		if (ev) { *event = ev; break; }
		if (d->u.a.top > top) top = d->u.a.top;
	}
	return top;
}
void h_viterbi(const int8_t *soft, int k, uint8_t *out)
{
	lrd_par_t p = { .formats = 1, .format = { { 1190, (uint16_t)k } } };
	lrd_t d;
	int16_t x[1] = { 0 };
	lrd_open(&d, &p);
	d.state = LRD_DECODE;
	memcpy(d.u.r.soft, soft, (size_t)(RATE * k));
	d.sym = 1;
	while (lrd_block(&d, x, 1) != LRD_DONE) {}
	memcpy(out, d.bits, sizeof d.bits);
}
