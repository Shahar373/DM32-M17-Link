// SPDX-License-Identifier: MIT
// LRD-M receiver in fixed point, RESEARCH CODE, NOT FIRMWARE: written to learn what the method really needs in memory on the DM-32UV's processor (C-SKY CK803S, no
// FPU). 8 kHz discriminator samples in, decoded bits out, nothing stored that a radio could not store. One 64-bit product a sample, no heap, no float.
//
//   front     samples -> phase -> unit vector -> 2.67 kHz                        always
//   finder    8-bit running sums of the repeated word for 24 start phases        state SEARCH
//   tracker   tone energies along a drifting carrier, soft bits as they come     state DATA        never at the same time as the finder
//   decoder   tail-biting Viterbi, sliding traceback                             state DECODE      after the last tone; soft bits stay, tracker is done
//
// The union below holds what never lives at the same time. While DATA or DECODE runs nothing else can be found: that is part of the design, see docs/MEMORY.md.
#include <stdint.h>
#include <string.h>

#ifndef TONE_N
#define TONE_N 80                       // samples a tone at 2.67 kHz: 80 = 30 ms, 160 = 60 ms
#endif
#define FFT_N (TONE_N * 8 / 5)          // 128, 256
#define FFT_LOG (TONE_N == 80 ? 7 : 8)
#ifndef SPAN_HZ
#define SPAN_HZ 1100                    // carrier offsets looked for, each side
#endif
#define BINS (2 * (SPAN_HZ * 3 * FFT_N / 8000) + 1)
#define EDGE (100 * 3 * FFT_N / 8000 + 1)
#define PHASES 24                       // 8 tones x 3 steps a tone
#ifndef REACH_HZ
#define REACH_HZ 120
#endif
#define LATE 24                         // the finder places a burst that much too early, 1/16 samples: found by trying (information a bit)
#define EQ 7                            // taps that undo the droop of the audio path up to 3 kHz; without them 0.4 dB are lost
#define FINE 6
#define HALF ((REACH_HZ * FINE * TONE_N * 3 + 7999) / 8000)
#define OFFS (2 * HALF + 1)
#ifndef KMAX
#define KMAX 576                        // information bits of the longest format
#endif
#ifndef CONS
#define CONS 9                          // constraint length
#endif
#define STATES (1 << (CONS - 1))
#ifndef DEPTH
#define DEPTH 96                        // traceback rows
#endif
#ifndef BLOCK
#define BLOCK 32
#endif
#define WRAP (8 * CONS)
#define RING (TONE_N + TONE_N / 4 + 4)
#define TAPS 24
#ifndef REBASE
#define REBASE 960000u                  // hops after which the search counts anew: 2.7 hours at 30 ms
#endif
#define OPEN 64                         // 16 nats in quarter nats

typedef struct { int16_t re, im; } c16_t;
typedef struct { uint16_t nsym, k; } lrd_format_t;
typedef struct {                        // constants a radio keeps in flash
	uint32_t turn;                  // phase of one count, 2^32 a turn
	uint8_t word[8], last[6][8];    // the repeated word; the closing words name the format
	lrd_format_t format[6];
	uint8_t formats;
	uint16_t gens[3];
} lrd_par_t;

typedef struct {
	uint8_t sum[PHASES][BINS];
	c16_t x[FFT_N];                 // the transform, then the log powers in the same place
	int16_t after[8][4];            // evidence of the eight tones behind the best end
	uint16_t near[8][4][5];         // and their log powers: there, a hop before and after, a bin below and above
	uint16_t best, best_bin, best_row;
	int16_t dt, df;                 // fractions of a hop and of a bin, 1/64
	uint32_t best_hop;
	uint8_t words;
} finder_t;

typedef struct {
	uint16_t lg[OFFS][4];
	uint16_t p[OFFS];
	int32_t sig;                    // running signal energy a tone, log2, 1/4096
} tracker_t;

typedef struct {
	int16_t m[2][STATES];
	uint8_t path[DEPTH][STATES / 8];
} decoder_t;

typedef struct {
	const lrd_par_t *par;
	uint32_t phase, n;              // phase; decimated samples so far
	c16_t fir[TAPS];
	int16_t in[EQ + 1];
	c16_t ring[RING];
	uint8_t at, third, state, fmt;
	uint32_t hop, start;            // hops done; first sample of the data, in 1/16 samples
	int32_t noise;                  // log2 noise energy a tone in the finder's scale, 1/4096
	uint16_t sym, coded;
	uint16_t ord;                   // place of the next coded bit
	int32_t f0;                     // carrier, 2^32 a turn of the 2.67 kHz clock
	uint32_t opened;
	union {
		finder_t f;
		struct {
			int8_t soft[3 * KMAX];
			union { tracker_t t; decoder_t d; } u;
		} r;
	} u;
	uint8_t bits[KMAX / 8];
} lrd_t;

enum { SEARCH, DATA };
enum { EV_NONE, EV_OPEN, EV_DONE };
uint32_t lrd_bytes(int what)
{
	switch (what) {
	case 0: return sizeof(lrd_t);
	case 1: return sizeof(finder_t);
	case 2: return sizeof(tracker_t);
	case 3: return sizeof(decoder_t);
	case 4: return 3 * KMAX;
	case 5: return sizeof(((lrd_t *)0)->ring) + sizeof(((lrd_t *)0)->fir);
	default: return sizeof(lrd_par_t);
	}
}

#include "lrdm_tables.h"                // SIN[320] Q14, FIR[24], LNI0[], LSE[], EXPN[]: written by build.py

// log2 in 1/16
static uint16_t lg(uint32_t v)
{
	if (v < 16)
		return v ? (uint16_t)(LG16[v]) : 0;
	unsigned e = 31u - (unsigned)__builtin_clz(v);
	return (uint16_t)(((e - 4) << 4) + LG16[v >> (e - 4)]);
}

// ln I0(x) in 1/16 nat from log2 x in 1/16
static int lni0(int l)
{
	l += 48;
	return l < 0 ? 0 : l >= (int)sizeof LNI0 / 2 ? LNI0[sizeof LNI0 / 2 - 1] : LNI0[l];
}

static int lse(int a, int b)
{
	int d = a - b;
	if (d < 0) { a = b; d = -d; }
	return a + (d < (int)sizeof LSE ? LSE[d] : 0);
}

static __attribute__((noinline)) void fft(c16_t *x)
{
	for (unsigned i = 1, j = 0; i < FFT_N; i++) {
		unsigned b = FFT_N >> 1;
		for (; j & b; b >>= 1)
			j ^= b;
		j |= b;
		if (i < j) { c16_t t = x[i]; x[i] = x[j]; x[j] = t; }
	}
	for (unsigned h = 1, s = 128; h < FFT_N; h <<= 1, s >>= 1)
		for (unsigned k = 0; k < h; k++) {
			int32_t c = SIN[k * s + 64], d = SIN[k * s];
			for (unsigned i = k; i < FFT_N; i += 2 * h) {
				c16_t *a = x + i, *b = a + h;
				int32_t r = (b->re * c + b->im * d) >> 14, m = (b->im * c - b->re * d) >> 14;
				b->re = (int16_t)((a->re - r) >> 1);
				b->im = (int16_t)((a->im - m) >> 1);
				a->re = (int16_t)((a->re + r) >> 1);
				a->im = (int16_t)((a->im + m) >> 1);
			}
		}
}

static uint16_t median(const uint16_t *v, unsigned n)
{
	unsigned lo = 0, hi = 1023;
	while (lo < hi) {
		unsigned mid = (lo + hi) / 2, c = 0;
		for (unsigned i = 0; i < n; i++)
			c += v[i] <= mid;
		if (2 * c >= n) hi = mid; else lo = mid + 1;
	}
	return (uint16_t)lo;
}

#define DES 21                          // the design level, 4 dB, in 1/16 octave
#define MED 8                           // the mean of an exponential over its median

static const int8_t STEPS[4] = { -(100 * 3 * FFT_N + 4000) / 8000, -(100 * FFT_N + 4000) / 8000, (100 * FFT_N + 4000) / 8000, (100 * 3 * FFT_N + 4000) / 8000 };

// evidence of four tones at bin b, 1/16 nat, against "one of the four"
static void evidence(const uint16_t *pw, int b, int q, int16_t out[4])
{
	int l[4], s;
	for (int i = 0; i < 4; i++)
		l[i] = lni0(16 + (DES + pw[b + EDGE + STEPS[i]] - q) / 2);
	s = lse(lse(l[0], l[1]), lse(l[2], l[3])) - 22;
	for (int i = 0; i < 4; i++)
		out[i] = (int16_t)(l[i] - s);
}

static void take(const uint16_t *pw, int b, int w, uint16_t to[4][5])
{
	for (int i = 0; i < 4; i++)
		to[i][w] = pw[b + EDGE + STEPS[i]];
}

static int peak(int a, int b, int c)    // vertex of a parabola, 1/64
{
	int d = a - 2 * b + c;
	int v = d < 0 ? 32 * (a - c) / d : 0;
	return v > 32 ? 32 : v < -32 ? -32 : v;
}

static int decide(lrd_t *d, uint32_t hop);
static void take(const uint16_t *pw, int b, int w, uint16_t to[4][5]);

static __attribute__((noinline)) int search(lrd_t *d)
{
	finder_t *f = &d->u.f;
	uint32_t hop = d->hop;
	for (unsigned i = 0, j = (d->at + RING - TONE_N) % RING; i < FFT_N; i++)
		if (i < TONE_N) { f->x[i] = d->ring[j]; if (++j == RING) j = 0; }
		else f->x[i].re = f->x[i].im = 0;
	fft(f->x);
	uint16_t *pw = (uint16_t *)f->x;        // log powers grow into the transform's own space: bin order is kept by moving the negative half first
	uint16_t hold[BINS / 2 + EDGE + 1];
	const int top = BINS / 2 + EDGE;
	for (int i = 0; i <= top; i++)
		hold[i] = lg((uint32_t)(f->x[i].re * f->x[i].re) + (uint32_t)(f->x[i].im * f->x[i].im));
	for (int i = 0; i < top; i++) {
		c16_t v = f->x[FFT_N - top + i];
		pw[i] = lg((uint32_t)(v.re * v.re) + (uint32_t)(v.im * v.im));
	}
	memcpy(pw + top, hold, sizeof hold);
	int med = (median(pw, 2u * (unsigned)top + 1) + MED) << 8;
	d->noise = hop ? d->noise + (med - d->noise) / 100 : med;
	int q = d->noise >> 8;
	if (hop < 48) {                         // let the noise estimate settle
		return EV_NONE;
	}
	unsigned h3 = hop % 3, w = hop / 3;
	for (int b = 0; b < BINS; b++) {
		int16_t e[4];
		evidence(pw, b, q, e);
		for (unsigned j = 0; j < 8; j++) {
			uint8_t *s = &f->sum[h3 + 3 * ((w - j) & 7)][b];
			int v = *s + ((e[d->par->word[j]] + 2) >> 2);
			*s = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
		}
	}
	// the word that ended one hop ago, with neighbours in time on both sides
	unsigned r[3];
	for (unsigned i = 0; i < 3; i++) {
		uint32_t g = hop - i;
		r[i] = g % 3 + 3 * ((g / 3 - 7) & 7);
	}
	int x = 0;
	const uint8_t *c = f->sum[r[1]];
	for (int b = 1; b < BINS; b++)
		if (c[b] > c[x]) x = b;
	if (c[x] >= OPEN && c[x] >= f->best) {
		f->best = c[x];
		f->best_bin = (uint16_t)x;
		f->best_hop = hop - 1;
		f->words = 0;
		f->df = (int16_t)peak(c[x ? x - 1 : 0], c[x], c[x < BINS - 1 ? x + 1 : x]);
		f->dt = (int16_t)peak(f->sum[r[2]][x], c[x], f->sum[r[0]][x]);
	}
	int ev = EV_NONE;
	if (f->best && hop > f->best_hop) {
		uint32_t since = hop - f->best_hop;     // 3 i + 3: the i-th tone behind the word; one hop less or more: beside it
		int b = f->best_bin;
		if (since % 3 == 2) take(pw, b, 1, f->near[(since / 3) & 7]);
		if (since % 3 == 0) {
			unsigned i = (since / 3 - 1) & 7;
			evidence(pw, b, q, f->after[i]);
			take(pw, b, 0, f->near[i]);
			take(pw, b > 0 ? b - 1 : b, 3, f->near[i]);
			take(pw, b < BINS - 1 ? b + 1 : b, 4, f->near[i]);
		}
		if (since % 3 == 1 && since > 3) {
			unsigned i = (since / 3 - 1) & 7;
			take(pw, b, 2, f->near[i]);
			if (i == 7)
				ev = decide(d, hop - 1);
		}
	}
	if (!ev && c[x] > 224) {                // keep the sums off their ceiling: strong signals must stay distinguishable
		for (unsigned i = 0; i < PHASES; i++)
			for (int b = 0; b < BINS; b++)
				f->sum[i][b] = (uint8_t)(f->sum[i][b] > 64 ? f->sum[i][b] - 64 : 0);
		f->best = (uint16_t)(f->best > 64 ? f->best - 64 : 0);
	}
	return ev;
}

static __attribute__((noinline)) int decide(lrd_t *d, uint32_t hop)
{
	finder_t *f = &d->u.f;
	int top = -32768, who = -1, rep = 0;
	for (unsigned j = 0; j < 8; j++)
		rep += f->after[j][d->par->word[j]];
	for (unsigned m = 0; m < d->par->formats; m++) {
		int s = 0;
		for (unsigned j = 0; j < 8; j++)
			s += f->after[j][d->par->last[m][j]];
		if (s > top) { top = s; who = (int)m; }
	}
	if (rep > top) {
		if (++f->words > 5) { f->best = 0; f->words = 0; }
		return EV_NONE;                 // still the front: the next eight tones
	}
	if (top < 0) { f->best = 0; return EV_NONE; }
	int dt = f->dt, df = f->df;
	if (top > 8 * 18) {                     // a strong signal: every sum is full, so place it by energy
		int v[5] = { 0 };
		for (unsigned j = 0; j < 8; j++)
			for (unsigned i = 0; i < 5; i++)
				v[i] += f->near[j][d->par->last[who][j]][i];
		dt = v[1] > v[0] && v[1] > v[2] ? -64 : v[2] > v[0] && v[2] > v[1] ? 64 : peak(v[1], v[0], v[2]);
		df = v[3] > v[0] && v[3] > v[4] ? -64 : v[4] > v[0] && v[4] > v[3] ? 64 : peak(v[3], v[0], v[4]);
	}
	int32_t bin = (f->best_bin - BINS / 2) * 64 + df;
	int32_t f0 = bin * (int32_t)(0x4000000u / FFT_N);   // 2^32 / 64 / FFT_N a unit
	int32_t t = (int32_t)((hop * 16 * TONE_N) / 3) + dt * TONE_N / 12 + LATE;
	d->fmt = (uint8_t)who;
	d->f0 = f0;
	d->start = (uint32_t)t;
	d->sym = d->coded = 0;
	d->ord = 0;
	d->state = DATA;
	d->opened++;
	memset(&d->u.r, 0, sizeof d->u.r);
	tracker_t *k = &d->u.r.u.t;
	for (int i = 0; i < OFFS; i++) {
		int o = i - HALF;
		o = o < 0 ? -o : o;
		k->p[i] = o < 5 ? PRIOR[o] : 1;
	}
	k->sig = (d->noise >> 8) * 256 + DES * 256;
	return EV_OPEN;
}

// Places of the coded bits: 0..n-1 in the order of frac(j / golden ratio). By the three gap theorem the next place is one of three steps away:
// no table. up: the largest Fibonacci number below n whose share lies just above a whole number; down: just below one.
static uint16_t next_place(unsigned j, unsigned n)
{
	static const uint16_t U[] = { 1597, 610, 233, 89, 34, 13, 5, 2 }, D[] = { 987, 377, 144, 55, 21, 8, 3, 1 };
	unsigned a = 0, b = 0;
	while (U[a] >= n) a++;
	while (D[b] >= n) b++;
	if (j + U[a] < n) return (uint16_t)(j + U[a]);
	return (uint16_t)(j >= D[b] ? j - D[b] : j + U[a] - D[b]);
}

static __attribute__((noinline)) int track(lrd_t *d, uint32_t from)   // one tone, first sample `from`
{
	tracker_t *t = &d->u.r.u.t;
	const lrd_format_t *fm = &d->par->format[d->fmt];
	const uint32_t third = 0xFFFFFFFFu / 80;       // 33.3 Hz at 2.67 kHz
	unsigned base = from % RING;
	const uint32_t fine = 0xFFFFFFFFu / (FINE * TONE_N);
	for (int o = 0; o < OFFS; o++)
		for (int k = 0; k < 4; k++) {
			uint32_t w = (uint32_t)d->f0 + (uint32_t)((o - HALF) * (int32_t)fine) + (uint32_t)((2 * k - 3) * (int32_t)third), ph = 0;
			int32_t re = 0, im = 0;
			unsigned j = base;
			for (unsigned i = 0; i < TONE_N; i++) {
				int32_t c = SIN[(ph >> 24) + 64], s = SIN[ph >> 24];
				re += (d->ring[j].re * c + d->ring[j].im * s) >> 14;
				im += (d->ring[j].im * c - d->ring[j].re * s) >> 14;
				ph += w;
				if (++j == RING) j = 0;
			}
			re = (re + FFT_N / 2) >> FFT_LOG;       // the finder's scale
			im = (im + FFT_N / 2) >> FFT_LOG;
			t->lg[o][k] = lg((uint32_t)(re * re + im * im));
		}
	int med = (median(&t->lg[0][0], OFFS * 4) + MED) << 8;
	d->noise += (med - d->noise) / 32;
	int q = d->noise >> 8, mx = -32768;
	// predict, weigh, choose
	uint32_t sum = 0;
	uint16_t last = 0;
	int best = 0;
	uint32_t top = 0;
	for (int o = 0; o < OFFS; o++) {
		const uint16_t *g = t->lg[o];
		int s = lse(lse(lni0(16 + (DES + g[0] - q) / 2), lni0(16 + (DES + g[1] - q) / 2)), lse(lni0(16 + (DES + g[2] - q) / 2), lni0(16 + (DES + g[3] - q) / 2)));
		if (s > mx) mx = s;
	}
	for (int o = 0; o < OFFS; o++) {
		const uint16_t *g = t->lg[o];
		int s = mx - lse(lse(lni0(16 + (DES + g[0] - q) / 2), lni0(16 + (DES + g[1] - q) / 2)), lse(lni0(16 + (DES + g[2] - q) / 2), lni0(16 + (DES + g[3] - q) / 2)));
		uint32_t cur = t->p[o], nx = o + 1 < OFFS ? t->p[o + 1] : 0;
		uint32_t pr = (cur * 486 + (last + nx) * 13) >> 9;               // 5 % move, half each way
		last = (uint16_t)cur;
		pr = (pr * (s < 160 ? EXPN[s] : 0)) >> 15;
		if (pr > top) { top = pr; best = o; }
		t->p[o] = (uint16_t)pr;
		sum += pr;
	}
	if (!sum) sum = 1;
	uint32_t g = 0x7fff0000u / sum;                                 // back to a sum of one; a floor keeps every carrier possible
	for (int o = 0; o < OFFS; o++) {
		uint32_t v = ((uint32_t)t->p[o] * (g >> 8) >> 8) + 1;
		t->p[o] = (uint16_t)(v > 32767 ? 32767 : v);
	}
	const uint16_t *e = t->lg[best];
	unsigned h = fm->nsym / 2, i = d->sym++;
	int tag = (i >= h && i < h + 16) || i >= (unsigned)fm->nsym + 16;
	// signal: strongest of the four, slowly
	int mxe = e[0];
	for (int k = 1; k < 4; k++) if (e[k] > mxe) mxe = e[k];
	t->sig += ((mxe << 8) - t->sig) / 32;
	if (!tag) {
		int l[4], sg = (t->sig >> 8) - 4;
		if (sg < q) sg = q;
		for (int k = 0; k < 4; k++)
			l[k] = lni0(16 + (e[k] + sg) / 2 - q);
		int b0 = lse(l[0], l[1]) - lse(l[2], l[3]), b1 = lse(l[0], l[3]) - lse(l[1], l[2]);
		for (int k = 0; k < 2; k++) {
			int v = (k ? b1 : b0) / 4 + d->u.r.soft[d->ord];
			d->u.r.soft[d->ord] = (int8_t)(v > 127 ? 127 : v < -127 ? -127 : v);
			d->ord = next_place(d->ord, 3u * fm->k);
			if (++d->coded == 3 * fm->k) d->coded = d->ord = 0;     // all sent once: from the start again
		}
	}
	return i + 1 == (unsigned)fm->nsym + 32;
}

static unsigned par8(unsigned x) { x ^= x >> 8; x ^= x >> 4; return 0x6996u >> (x & 15) & 1; }

static __attribute__((noinline)) void decode(lrd_t *d)
{
	decoder_t *v = &d->u.r.u.d;
	const int T = d->par->format[d->fmt].k, N = T + 2 * WRAP;
	int cur = 0;
	memset(v, 0, sizeof *v);
	memset(d->bits, 0, sizeof d->bits);
	for (int k = 0; k < N; k++) {
		const int8_t *l = d->u.r.soft + 3 * ((k - WRAP + 2 * T) % T);
		int16_t *a = v->m[cur], *b = v->m[cur ^ 1];
		uint8_t *q = v->path[k % DEPTH];
		int bm[8], best = -32768, bi = 0;
		for (int o = 0; o < 8; o++)
			bm[o] = (o & 1 ? -l[0] : l[0]) + (o & 2 ? -l[1] : l[1]) + (o & 4 ? -l[2] : l[2]);
		memset(q, 0, STATES / 8);
		for (int t = 0; t < STATES; t++) {
			int p = (t << 1) & (STATES - 1);
			unsigned r = ((unsigned)(t >> (CONS - 2)) << (CONS - 1)) | (unsigned)p, o = 0;
			for (int j = 0; j < 3; j++)
				o |= par8(r & d->par->gens[j]) << j;
			int u = a[p] + bm[o], w = a[p | 1] + bm[o ^ 7];     // all generators end in 1: the other branch is the complement
			if (w > u) { q[t >> 3] |= (uint8_t)(1 << (t & 7)); u = w; }
			b[t] = (int16_t)u;
			if (u > best) { best = u; bi = t; }
		}
		for (int t = 0; t < STATES; t++) {
			int w = b[t] - best;
			b[t] = (int16_t)(w < -16000 ? -16000 : w);
		}
		cur ^= 1;
		int full = k + 1 >= DEPTH && (k + 1 - DEPTH) % BLOCK == 0;
		if (full || k == N - 1) {                                   // walk back; what lies deeper than DEPTH - BLOCK is settled
			int s = bi, lo = k - DEPTH + 1 < 0 ? 0 : k - DEPTH + 1, keep = k == N - 1 ? N : lo + BLOCK;
			for (int i = k; i >= lo; i--) {
				int at = i - WRAP;
				if (i < keep && at >= 0 && at < T) {
					uint8_t m = (uint8_t)(0x80 >> (at & 7));
					if (s >> (CONS - 2)) d->bits[at >> 3] |= m; else d->bits[at >> 3] &= (uint8_t)~m;
				}
				s = ((s << 1) & (STATES - 1)) | (v->path[i % DEPTH][s >> 3] >> (s & 7) & 1);
			}
		}
	}
}

void lrd_open(lrd_t *d, const lrd_par_t *p)
{
	memset(d, 0, sizeof *d);
	d->par = p;
}

static void restart(lrd_t *d)
{
	d->state = SEARCH;
	memset(&d->u, 0, sizeof d->u);
	d->hop = d->n = 0;
}

// Feeds samples; stops after the one that ends an event. -> samples used, *ev what happened
int lrd_push(lrd_t *d, const int16_t *x, int n, int *ev)
{
	*ev = EV_NONE;
	for (int i = 0; i < n; i++) {
		memmove(d->in, d->in + 1, (EQ - 1) * sizeof d->in[0]);
		d->in[EQ - 1] = x[i];
		int32_t f = 0;
		for (int k = 0; k < EQ; k++) f += d->in[k] * EQUAL[k];
		d->phase += (uint32_t)(((int64_t)f * d->par->turn) >> 10);
		memmove(d->fir, d->fir + 1, sizeof d->fir - sizeof d->fir[0]);
		d->fir[TAPS - 1].re = SIN[(d->phase >> 24) + 64];
		d->fir[TAPS - 1].im = SIN[d->phase >> 24];
		if (++d->third < 3)
			continue;
		d->third = 0;
		int32_t re = 0, im = 0;
		for (int k = 0; k < TAPS; k++) { re += d->fir[k].re * FIR[k]; im += d->fir[k].im * FIR[k]; }
		d->ring[d->at].re = (int16_t)(re >> 15);
		d->ring[d->at].im = (int16_t)(im >> 15);
		if (++d->at == RING) d->at = 0;
		d->n++;
		if (d->state == SEARCH) {
			if (d->n < TONE_N || (d->n - TONE_N) * 3 + 1 < d->hop * TONE_N)     // hop h ends at sample TONE_N + h TONE_N / 3
				continue;
			*ev = search(d);
			d->hop++;
			if (d->state == SEARCH && !d->u.f.best && d->hop >= REBASE + 240) {      // the counts start again before they overflow: a word of 8 tones and 3 hops still divides
				d->hop -= REBASE;
				d->n -= REBASE / 3 * TONE_N;
			}
			if (*ev) return i + 1;
		} else {
			uint32_t from = (d->start >> 4) + TONE_N + (uint32_t)d->sym * TONE_N;     // the data begin where the closing word's last tone ended
			if (d->n < from + TONE_N)
				continue;
			unsigned back = d->n - from;                                          // that many samples ago, d->at is the next free place
			if (track(d, d->at + 2u * RING - back)) {
				decode(d);
				*ev = EV_DONE;
				return i + 1;
			}
		}
	}
	return n;
}
void lrd_restart(lrd_t *d) { restart(d); }
int lrd_info(const lrd_t *d, int w) { return w == 0 ? d->fmt : w == 1 ? (int)d->opened : w == 2 ? (int)(d->start >> 4) : d->f0; }
void lrd_bits(const lrd_t *d, uint8_t *o) { memcpy(o, d->bits, sizeof d->bits); }
const int8_t *lrd_soft(const lrd_t *d) { return d->u.r.soft; }
