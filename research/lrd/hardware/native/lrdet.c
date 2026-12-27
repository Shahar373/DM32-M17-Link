// SPDX-License-Identifier: MIT
// PROTOTYPE, not firmware: a slow-FSK front end in fixed point, to learn what it costs on the DM-32UV's processor and that 16
// bits are enough. Frequency samples in; phase rebuilt, exp(j phase) from a table, decimated by two; every quarter symbol a
// 128-point spectrum of the last symbol, and the sync pattern's tones summed over all carrier offsets.
// No float, no 64-bit product, one division a block: the processor has no FPU and its HI/LO pair is not saved over a task switch.
#include <stdint.h>
#include <string.h>

#define N	128		// spectrum bins, 31.25 Hz each at 4 kHz
#define NSYNC	16		// symbols of the sync pattern
#ifndef SUB
#define SUB	4		// spectra a symbol: 2 halves the history
#endif
#define HIST	(NSYNC * SUB)
#define OFFS	65		// offsets tried: -32..32 bins = +-1000 Hz
#define SPAN	10		// the pattern's tones: at most this many bins from the carrier
#define KEEP	(OFFS + 2 * SPAN)

typedef struct { int16_t re, im; } c16_t;
typedef struct {
	uint32_t phase;		// 2^32 a turn
	uint32_t k;		// phase a count, 2^32 / (counts per Hz x 8000)
	int32_t dre, dim;
	uint8_t half;
	uint8_t at;		// ring of the last symbol's samples
	uint8_t sym;		// decimated samples a symbol (at most N)
	uint8_t due, hop;
	uint8_t row;
	c16_t ring[N];
	uint32_t scale;
	uint8_t pw[HIST][KEEP];	// spectra about the carrier, energy in 1/255 of a clean tone's
	uint8_t tone[NSYNC];	// the pattern: bin of each symbol's tone, SPAN for the carrier's own
	c16_t x[N];		// the transform's work
	uint16_t sum[OFFS];
	uint16_t best;		// this block's best sum
	uint8_t best_off;
	uint8_t best_share;	// the pattern's part of the energy in all four tones there, of 255
	uint32_t best_t, t;
} lrdet_t;

static const int16_t lrdet_sin[320] = {	// a turn of 256 steps and a quarter more, Q14
	0, 402, 804, 1205, 1606, 2006, 2404, 2801, 3196, 3590, 3981, 4370, 4756, 5139, 5520, 5897,
	6270, 6639, 7005, 7366, 7723, 8076, 8423, 8765, 9102, 9434, 9760, 10080, 10394, 10702, 11003, 11297,
	11585, 11866, 12140, 12406, 12665, 12916, 13160, 13395, 13623, 13842, 14053, 14256, 14449, 14635, 14811, 14978,
	15137, 15286, 15426, 15557, 15679, 15791, 15893, 15986, 16069, 16143, 16207, 16261, 16305, 16340, 16364, 16379,
	16384, 16379, 16364, 16340, 16305, 16261, 16207, 16143, 16069, 15986, 15893, 15791, 15679, 15557, 15426, 15286,
	15137, 14978, 14811, 14635, 14449, 14256, 14053, 13842, 13623, 13395, 13160, 12916, 12665, 12406, 12140, 11866,
	11585, 11297, 11003, 10702, 10394, 10080, 9760, 9434, 9102, 8765, 8423, 8076, 7723, 7366, 7005, 6639,
	6270, 5897, 5520, 5139, 4756, 4370, 3981, 3590, 3196, 2801, 2404, 2006, 1606, 1205, 804, 402,
	0, -402, -804, -1205, -1606, -2006, -2404, -2801, -3196, -3590, -3981, -4370, -4756, -5139, -5520, -5897,
	-6270, -6639, -7005, -7366, -7723, -8076, -8423, -8765, -9102, -9434, -9760, -10080, -10394, -10702, -11003, -11297,
	-11585, -11866, -12140, -12406, -12665, -12916, -13160, -13395, -13623, -13842, -14053, -14256, -14449, -14635, -14811, -14978,
	-15137, -15286, -15426, -15557, -15679, -15791, -15893, -15986, -16069, -16143, -16207, -16261, -16305, -16340, -16364, -16379,
	-16384, -16379, -16364, -16340, -16305, -16261, -16207, -16143, -16069, -15986, -15893, -15791, -15679, -15557, -15426, -15286,
	-15137, -14978, -14811, -14635, -14449, -14256, -14053, -13842, -13623, -13395, -13160, -12916, -12665, -12406, -12140, -11866,
	-11585, -11297, -11003, -10702, -10394, -10080, -9760, -9434, -9102, -8765, -8423, -8076, -7723, -7366, -7005, -6639,
	-6270, -5897, -5520, -5139, -4756, -4370, -3981, -3590, -3196, -2801, -2404, -2006, -1606, -1205, -804, -402,
	0, 402, 804, 1205, 1606, 2006, 2404, 2801, 3196, 3590, 3981, 4370, 4756, 5139, 5520, 5897,
	6270, 6639, 7005, 7366, 7723, 8076, 8423, 8765, 9102, 9434, 9760, 10080, 10394, 10702, 11003, 11297,
	11585, 11866, 12140, 12406, 12665, 12916, 13160, 13395, 13623, 13842, 14053, 14256, 14449, 14635, 14811, 14978,
	15137, 15286, 15426, 15557, 15679, 15791, 15893, 15986, 16069, 16143, 16207, 16261, 16305, 16340, 16364, 16379,
};

uint32_t lrdet_bytes(void) { return sizeof(lrdet_t); }

void lrdet_open(lrdet_t *d, uint32_t k, uint8_t sym, const uint8_t tone[NSYNC])
{
	memset(d, 0, sizeof *d);
	d->k = k;
	d->sym = sym;
	d->hop = d->due = (uint8_t)(sym / SUB);
	d->scale = 4177920u / ((uint32_t)sym * sym);	// once a session
	memcpy(d->tone, tone, NSYNC);
}

// In place, radix 2, halved at each stage: the sum of up to 128 values of Q14 stays in 16 bits
static void fft(c16_t *x)
{
	for (unsigned i = 1, j = 0; i < N; i++) {
		unsigned bit = N >> 1;

		for (; j & bit; bit >>= 1)
			j ^= bit;
		j ^= bit;
		if (i < j) {
			c16_t t = x[i];

			x[i] = x[j];
			x[j] = t;
		}
	}
	for (unsigned len = 2, step = 256 / 2; len <= N; len <<= 1, step >>= 1)
		for (unsigned k = 0; k < len / 2; k++) {
			int32_t wr = lrdet_sin[k * step + 64], wi = -lrdet_sin[k * step];

			for (unsigned i = k; i < N; i += len) {
				c16_t *a = x + i, *b = a + len / 2;
				int32_t re = (b->re * wr - b->im * wi) >> 14, im = (b->re * wi + b->im * wr) >> 14;
				int32_t ar = a->re, ai = a->im;

				a->re = (int16_t)((ar + re) >> 1);
				a->im = (int16_t)((ai + im) >> 1);
				b->re = (int16_t)((ar - re) >> 1);
				b->im = (int16_t)((ai - im) >> 1);
			}
		}
}

static void spectrum(lrdet_t *d)
{
	c16_t *x = d->x;
	unsigned p = (unsigned)d->at + N - d->sym;
	uint8_t *o = d->pw[d->row];

	for (unsigned i = 0; i < d->sym; i++)
		x[i] = d->ring[(p + i) & (N - 1)];
	memset(x + d->sym, 0, (N - d->sym) * sizeof x[0]);
	fft(x);
	for (unsigned i = 0; i < KEEP; i++) {
		const c16_t *b = x + ((i + N - KEEP / 2) & (N - 1));
		uint32_t e = ((uint32_t)(b->re * b->re) + (uint32_t)(b->im * b->im)) >> 10;	// clean: 16 sym^2
		uint32_t v = (e * d->scale) >> 18;

		o[i] = (uint8_t)(v > 255 ? 255 : v);
	}
	d->row = (uint8_t)(d->row + 1 == HIST ? 0 : d->row + 1);
	// The pattern ending now, at every offset
	uint16_t *sum = d->sum;

	memset(sum, 0, sizeof d->sum);
	for (unsigned s = 0; s < NSYNC; s++) {
		unsigned r = d->row + SUB - 1 + s * SUB;
		const uint8_t *w = d->pw[r >= HIST ? r - HIST : r];

		w += d->tone[s];
		for (unsigned f = 0; f < OFFS; f++)
			sum[f] = (uint16_t)(sum[f] + w[f]);
	}
	unsigned top = 0;

	for (unsigned f = 1; f < OFFS; f++)
		if (sum[f] > sum[top])
			top = f;
	if (sum[top] <= d->best)
		return;
	d->best = sum[top];
	d->best_off = (uint8_t)top;
	d->best_t = d->t;
	// A steady carrier, or sound on FM, fills one tone's bin for many symbols: it gets a quarter of the energy
	uint32_t all = 0;

	for (unsigned s = 0; s < NSYNC; s++) {
		unsigned r = d->row + SUB - 1 + s * SUB;
		const uint8_t *w = d->pw[r >= HIST ? r - HIST : r] + top;

		// (the first four symbols of the pattern hold each tone once)
		all += w[d->tone[0]] + w[d->tone[1]] + w[d->tone[2]] + w[d->tone[3]];
	}
	d->best_share = (uint8_t)(all ? sum[top] * 255u / all : 0);	// once a block or so
}

// n samples; the block's best sum (of NSYNC x 255), its offset bin, its time and its share in *off, *t and *share
uint16_t lrdet_run(lrdet_t *d, const int16_t *x, unsigned n, uint8_t *off, uint32_t *t, uint8_t *share)
{
	d->best = 0;
	for (unsigned i = 0; i < n; i++) {
		d->phase += (uint32_t)((int32_t)x[i] * (int32_t)d->k);
		unsigned a = d->phase >> 24;

		d->dre += lrdet_sin[a + 64];
		d->dim += lrdet_sin[a];
		d->t++;
		if ((d->half ^= 1) != 0)
			continue;
		d->ring[d->at] = (c16_t){ (int16_t)(d->dre >> 1), (int16_t)(d->dim >> 1) };
		d->at = (uint8_t)((d->at + 1) & (N - 1));
		d->dre = d->dim = 0;
		if (--d->due == 0) {
			d->due = d->hop;
			spectrum(d);
		}
	}
	*off = d->best_off;
	*t = d->best_t;
	*share = d->best_share;
	return d->best;
}
