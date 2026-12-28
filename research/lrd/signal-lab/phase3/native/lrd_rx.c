// SPDX-License-Identifier: MIT
// The receiver of lrd50.h. RESEARCH CODE, NOT FIRMWARE.
//
//   SEARCH --front found--> DATA --last tone--> DECODE --a few blocks later--> event LRD_DONE, SEARCH
//      ^                      |  no signal there after all, or too many samples lost: LRD_DROPPED
//      |<---------------------+
//   LISTEN (after my own burst) --answer there: LRD_HEARD / window over: LRD_SILENT --> SEARCH
//   lrd_cancel from anywhere: OFF, everything wiped. lrd_restart: SEARCH
//
// Phase. A discriminator gives frequency; its running sum is the phase, so a tone can be added up coherently for its whole 20 ms. Where samples are missing the sum is
// broken. No tone is ever added up across such a place: what it touches is dropped, and the count of samples keeps the time.
#include "lrd50.h"
#include "lrd_tables.h"                 // SIN[320] Q14, FIR, EQUAL, LG16, LNI0, LSE, EXPN, PRIOR, BRANCH: written by build.py
#include <string.h>

#ifndef LATE
#define LATE 24                         // the finder places a burst that much too early, 1/16 samples: found by trying (information a bit)
#endif
#define SETTLE 48                       // hops before the search begins: the noise estimate
#ifndef OPEN_AT
#define OPEN_AT 64                      // 16 nats in quarter nats
#endif
#ifndef CLOSE
#define CLOSE (8 * 16)                  // 8 nats: the closing word is that much likelier than the repeated one
#endif
#ifndef ENOUGH
#define ENOUGH (16 * 16)                // 16 nats for the whole front, closing word included
#endif
#define REBASE 960000u                  // hops after which the search counts anew: 1.8 hours
#define DES 21                          // the design level, 4 dB, in 1/16 octave
#define DES_NAT 40                      // and in 1/16 nat
#define MED 8                           // the mean of an exponential over its median
#define HZ100 (0xFFFFFFFFu / 40)
#define LN4 22                          // 1/16 nat
#ifndef DROP
#define DROP (32 * 16)                  // evidence against any signal at which a reception is given up, 1/16 nat
#endif
#define GAP_MAX 16000                   // samples (2 s) that may be missing before everything starts again
#ifndef PLAIN
#define PLAIN 100                       // strongest tone over the noise, 1/16 octave, from which the power places a burst and not the evidence
#endif
#define FLOOR 48                        // LISTEN: sums start here, quarter nats. Below 12 nats under zero nothing is kept
#define WRAP (8 * CONS)
#ifndef FULL
#define FULL 3u                         // PACK: 7 / FULL times the mean size of a soft value is the largest of four bits
#endif

unsigned lrd_sizes(int what)
{
	switch (what) {
	case 0: return sizeof(lrd_t);
	case 1: return sizeof(lrd_finder_t);
	case 2: return sizeof(lrd_answer_t);
	case 3: return sizeof(lrd_tracker_t);
	case 4: return sizeof(lrd_decoder_t);
	case 5: return RATE * KMAX;
	case 6: return sizeof(((lrd_t *)0)->ring);
	case 7: return sizeof(lrd_par_t);
	case 8: return sizeof(lrd_tx_t);
	case 9: return sizeof(lrd_link_t);
	case 10: return sizeof(lrd_text_t);
	default: return sizeof(((lrd_t *)0)->u);
	}
}

// log2 in 1/16
static uint16_t lg(uint32_t v)
{
	if (v < 32)
		return LG16[v];
	unsigned e = 31u - (unsigned)__builtin_clz(v);
	return (uint16_t)(((e - 4) << 4) + LG16[v >> (e - 4)]);
}

// ln I0(x) in 1/16 nat from log2 x in 1/16
static int lni0(int l)
{
	l += 48;
	return l < 0 ? 0 : l >= (int)(sizeof LNI0 / 2) ? LNI0[sizeof LNI0 / 2 - 1] : LNI0[l];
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
			for (c16_t *a = x + k; a < x + FFT_N; a += 2 * h) {
				c16_t *b = a + h;
				int32_t r = (b->re * c + b->im * d) >> 14, m = (b->im * c - b->re * d) >> 14, u = a->re, v = a->im;
				b->re = (int16_t)((u - r) >> 1);
				b->im = (int16_t)((v - m) >> 1);
				a->re = (int16_t)((u + r) >> 1);
				a->im = (int16_t)((v + m) >> 1);
			}
		}
}

static __attribute__((noinline)) unsigned median(const uint16_t *v, unsigned n)
{
	unsigned lo = 0, hi = 511;
	while (lo < hi) {
		unsigned mid = (lo + hi) / 2, c = 0;
		for (unsigned i = 0; i < n; i++)
			c += v[i] <= mid;
		if (2 * c >= n) hi = mid; else lo = mid + 1;
	}
	return lo;
}

// The last 20 ms of the ring -> log powers of the BINS + 2 EDGE bins around zero, lowest first, in the transform's own memory
#define TOP (BINS / 2 + EDGE)
static __attribute__((noinline)) uint16_t *spectrum(lrd_t *d, c16_t *x)
{
	unsigned j = (d->at + RING - TONE_N) & (RING - 1);
	for (unsigned i = 0; i < TONE_N; i++) {
		x[i].re = (int16_t)(d->ring[j][0] * 128);
		x[i].im = (int16_t)(d->ring[j][1] * 128);
		j = (j + 1) & (RING - 1);
	}
	memset(x + TONE_N, 0, (FFT_N - TONE_N) * sizeof *x);
	fft(x);
	uint16_t *pw = (uint16_t *)x;
	// a power takes half the room of its bin. First each half in its own place, then the two put together
	for (unsigned i = 0; i < FFT_N; i++) {
		c16_t v;
		memcpy(&v, (const char *)x + i * sizeof v, sizeof v);
		pw[i] = lg((uint32_t)(v.re * v.re) + (uint32_t)(v.im * v.im));
	}
	uint16_t *up = pw + FFT_N;              // free by now
	memcpy(up, pw + FFT_N - TOP, TOP * sizeof *pw);
	memcpy(up + TOP, pw, (TOP + 1) * sizeof *pw);
	return up;
}

// The tones lie 6.4 bins apart. Around a carrier half a bin above b they are at -9.1, -2.7, 3.7 and 10.1, never more than 0.3 from a bin (around b itself: 0.4)
static const int8_t STEP[4] = { -9, -3, 4, 10 };

// evidence of four tones by their log powers, 1/16 nat, against "one of the four"
static unsigned evidence(const uint16_t p[4], int q, int16_t out[4])                     // -> the strongest
{
	const unsigned x = p[0] > p[1] ? p[0] : p[1], y = p[2] > p[3] ? p[2] : p[3], top = x > y ? x : y;
	int l[4], s;
	// Beyond the table's end all would look alike, a tone that fills its window and one that fills a third of it. So the strongest is put at the end, the others as far below it
	// as they are
	s = 16 + 48 + (DES + (int)top - q) / 2 - (int)(sizeof LNI0 / 2 - 1);
	if (s > 0)
		q += 2 * s;
	for (int i = 0; i < 4; i++)
		l[i] = lni0(16 + (DES + p[i] - q) / 2);
	s = lse(lse(l[0], l[1]), lse(l[2], l[3])) - LN4;
	for (int i = 0; i < 4; i++)
		out[i] = (int16_t)(l[i] - s);
	return top;
}

static unsigned at_bin(const uint16_t *pw, int b, int q, int16_t out[4])                // -> the strongest
{
	const uint16_t p[4] = { pw[b + EDGE + STEP[0]], pw[b + EDGE + STEP[1]], pw[b + EDGE + STEP[2]], pw[b + EDGE + STEP[3]] };
	return evidence(p, q, out);
}

// Log powers of the four tones in the 20 ms that began `back` samples ago, around carrier f0, in the finder's scale
static __attribute__((noinline)) void exact(const lrd_t *d, unsigned back, uint32_t f0, uint16_t out[4])
{
	for (int k = 0; k < 4; k++) {
		const uint32_t w = f0 + (uint32_t)(2 * k - 3) * HZ100;
		uint32_t ph = 0;
		int32_t re = 0, im = 0;
		unsigned j = (d->at - back) & (RING - 1);
		for (int i = 0; i < TONE_N; i++) {
			const int32_t c = SIN[(ph >> 24) + 64], s = SIN[ph >> 24], x = d->ring[j][0], y = d->ring[j][1];
			re += x * c + y * s;
			im += y * c - x * s;
			ph += w;
			j = (j + 1) & (RING - 1);
		}
		re = (re + 0x2000) >> 14;
		im = (im + 0x2000) >> 14;
		out[k] = lg((uint32_t)(re * re) + (uint32_t)(im * im));
	}
}

static int peak(int a, int b, int c)    // vertex of a parabola, 1/64
{
	int d = a - 2 * b + c;
	int v = d < 0 ? 32 * (a - c) / d : 0;
	return v > 32 ? 32 : v < -32 ? -32 : v;
}

// Where between the hops and the bins the best end lies. Hops and bins are coarse, 6.7 ms and 31 Hz. The evidence says it well near the threshold; higher up it is full at
// every place that is about right, and there the power says it: a window that lies wrong holds less of its tone
static __attribute__((noinline)) void place(lrd_finder_t *f, int q, int before, int there, int after, int below, int above)
{
	f->dt = (int16_t)peak(before, there, after);
	f->df = (int16_t)peak(below, there, above);
	unsigned h = f->best_hop % 3;
	int b = f->best_bin, dh = 0, db = 0;
	if (b < 2 || b > BINS - 3 || f->pow[h][b] < 16 * (q + PLAIN))
		return;
	for (int i = -1; i < 2; i++)
		for (int j = -1; j < 2; j++)
			if (f->pow[(h + 3 + (unsigned)i) % 3][b + j] > f->pow[(h + 3 + (unsigned)dh) % 3][b + db]) { dh = i; db = j; }
	f->best_hop += (uint32_t)dh;
	b += db;
	f->best_bin = (uint16_t)b;
	h = f->best_hop % 3;
	const uint16_t *p = f->pow[h] + b;
	f->dt = (int16_t)peak(f->pow[(h + 2) % 3][b], *p, f->pow[(h + 1) % 3][b]);
	f->df = (int16_t)peak(p[-1], *p, p[1]);
}

static uint32_t carrier(const lrd_finder_t *f) { return (uint32_t)((f->best_bin - BINS / 2) * 64 + 32 + f->df) * (0x4000000u / FFT_N); }     // 2^32 / 64 / FFT_N a unit

static int level(lrd_t *d, const uint16_t *pw)          // noise, 1/16 octave, over about a second
{
	int med = ((int)median(pw, 2u * TOP + 1) + MED) << 8;
	d->noise = d->hop ? d->noise + (med - d->noise) / (d->hop < 100 ? (int)d->hop + 1 : 100) : med;
	return d->noise >> 8;
}

// Eight more tones are in. Did the repeated word go on, or was one of these words the closing one? A sequential test: it waits until one is likelier than the other by
// CLOSE. Usually that is at the closing word itself; when it takes a word longer, eight tones of the message are lost, which costs nothing
static __attribute__((noinline)) int decide(lrd_t *d, uint32_t hop)
{
	lrd_finder_t *f = &d->u.f;
	int top = -32768, who = -1, rep = 0;
	for (unsigned j = 0; j < 8; j++)
		rep += f->after[j][LRD_WORD[j]];
	for (unsigned m = 0; m < d->par->formats; m++) {
		int s = 0;
		if (!d->par->format[m].k)
			continue;               // a closing word that nobody uses
		for (unsigned j = 0; j < 8; j++)
			s += f->after[j][LRD_LAST[m][j]];
		if (s > top) { top = s; who = (int)m; }
	}
	if (f->rep + top > f->end) {
		f->end = (int16_t)(f->rep + top);
		f->who = (uint8_t)who;
		f->end_hop = hop;
	}
	f->rep = (int16_t)(f->rep + rep);
	if (f->end - f->rep < CLOSE) {
		if (++f->words > 12)
			f->best = 0;
		return LRD_NOTHING;
	}
	if (4 * f->best + f->end < ENOUGH) {
		f->best = 0;
		return LRD_NOTHING;
	}
	hop = f->end_hop;
	who = f->who;
	const int dt = f->dt;
	d->fmt = (uint8_t)who;
	d->f0 = carrier(f);
	d->start = (uint32_t)((int32_t)((hop * 16 * TONE_N) / 3) + dt * TONE_N / 12 + LATE);
	d->sym = d->coded = d->ord = 0;
	d->erased = 0;
	d->state = LRD_DATA;
	memset(&d->u.r, 0, sizeof d->u.r);
	memset(d->tag, 0, sizeof d->tag);
	lrd_tracker_t *k = &d->u.r.u.t;
	for (int i = 0; i < OFFS; i++) {
		int o = i - HALF;
		o = o < 0 ? -o : o;
		k->p[i] = o < 5 ? PRIOR[o] : 1;
	}
	k->sig = (d->noise >> 8) * 256 + DES * 256;
	return LRD_OPEN;
}

static void add(uint8_t *s, int v)
{
	v += *s;
	*s = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
}

// One step of a third of a tone. pw: NULL when samples of it are missing; then nothing is learned, only the time goes on
static __attribute__((noinline)) int search(lrd_t *d, const uint16_t *pw)
{
	lrd_finder_t *f = &d->u.f;
	const uint32_t hop = d->hop;
	const int q = pw ? level(d, pw) : 0;
	int16_t e[4];
	int x = 0;
	if (hop < SETTLE)
		return LRD_NOTHING;
	const unsigned h3 = hop % 3, w = hop / 3;
	if (pw) {
		uint8_t *row[8];
		for (unsigned j = 0; j < 8; j++)
			row[j] = f->sum[h3 + 3 * ((w - j) & 7)];
		for (int b = 0; b < BINS; b++) {
			const unsigned m = at_bin(pw, b, q, e);
			f->pow[h3][b] = (uint16_t)(f->pow[h3][b] + m - (f->pow[h3][b] >> 4));
			for (int i = 0; i < 4; i++)
				e[i] = (int16_t)((e[i] + 2) >> 2);
			for (unsigned j = 0; j < 8; j++)
				add(row[j] + b, e[LRD_WORD[j]]);
		}
		// the word that ended one hop ago, with neighbours in time on both sides
		const uint8_t *r[3];
		for (unsigned i = 0; i < 3; i++) {
			uint32_t g = hop - i;
			r[i] = f->sum[g % 3 + 3 * ((g / 3 - 7) & 7)];
		}
		const uint8_t *c = r[1];
		for (int b = 1; b < BINS; b++)
			if (c[b] > c[x]) x = b;
		// A strong signal fills the sums of places beside its own as well. Within the word the place with more power stays
		const bool keep = f->best && hop - 1 - f->best_hop < 24 && f->pow[f->best_hop % 3][f->best_bin] > 16 * (q + PLAIN) &&
		                  f->pow[f->best_hop % 3][f->best_bin] > f->pow[(hop - 1) % 3][x];
		if (c[x] >= OPEN_AT && c[x] >= f->best && !keep) {
			f->best = c[x];
			f->best_bin = (uint16_t)x;
			f->best_hop = hop - 1;
			f->words = 0;
			f->rep = 0;
			f->end = -16384;
			place(f, q, r[2][x], c[x], r[0][x], c[x ? x - 1 : 0], c[x < BINS - 1 ? x + 1 : x]);
		}
		x = c[x];
	}
	int ev = LRD_NOTHING;
	if (f->best && hop > f->best_hop) {
		uint32_t since = hop - f->best_hop;     // 3 i + 3: the i-th tone behind the word; one hop less or more: beside it
		if (since % 3 == 1 && since > 3) {
			unsigned i = (since / 3 - 1) & 7;
			memset(f->after[i], 0, sizeof f->after[i]);
			// the tone that ended about a hop ago, where the sums say that it began: a third of a tone and a bin are coarse steps
			const unsigned back = d->n - (unsigned)((int32_t)((hop - 1) * TONE_N / 3) + f->dt * TONE_N / (64 * 3));
			if (d->fresh >= back + TAPS / 2 && back <= RING) {
				uint16_t p[4];
				exact(d, back, carrier(f), p);
				evidence(p, d->noise >> 8, f->after[i]);
			}
			if (i == 7)
				ev = decide(d, hop - 1);
		}
	}
	if (!ev && x > 224) {                   // keep the sums off their ceiling: strong signals must stay distinguishable
		uint8_t *s = &f->sum[0][0];
		for (unsigned i = 0; i < sizeof f->sum; i++)
			s[i] = (uint8_t)(s[i] > 64 ? s[i] - 64 : 0);
		f->best = (uint16_t)(f->best > 64 ? f->best - 64 : 0);
	}
	return ev;
}

// The answer: 144 known tones, their start and carrier unknown. The sum of the evidence is the logarithm of a likelihood ratio, so whatever comes instead, the chance that
// any of the N sums ever reaches `need` is below N exp(-need). It may therefore be believed the moment it gets there
static __attribute__((noinline)) int listen(lrd_t *d, const uint16_t *pw)
{
	lrd_answer_t *a = &d->u.a;
	const int hop = (int)d->hop;
	if (pw) {
		const int q = level(d, pw);
		int first = hop < PHASES ? 0 : (hop - PHASES + 3) / 3, last = hop / 3;
		if (last > LRD_ANSWER - 1) last = LRD_ANSWER - 1;
		for (int b = 0; b < BINS; b++) {
			int16_t e[4];
			at_bin(pw, b, q, e);
			for (int i = first; i <= last; i++) {
				uint8_t *s = &a->sum[hop - 3 * i][b];
				add(s, (e[a->tone[i]] + 2) >> 2);
				if (*s > a->top) a->top = *s;
			}
		}
		if (a->top >= FLOOR + a->need)
			return LRD_HEARD;
	}
	return hop >= PHASES - 1 + 3 * (LRD_ANSWER - 1) ? LRD_SILENT : LRD_NOTHING;
}

uint16_t lrd_next_place(unsigned j, unsigned n)
{
	// Places of the coded bits: 0..n-1 in the order of frac(j / golden ratio). By the three gap theorem the next place is one of three steps away: no table.
	// up: the largest Fibonacci number below n whose share lies just above a whole number; down: just below one
	static const uint16_t U[] = { 1597, 610, 233, 89, 34, 13, 5, 2 }, D[] = { 987, 377, 144, 55, 21, 8, 3, 1 };
	unsigned a = 0, b = 0;
	while (U[a] >= n) a++;
	while (D[b] >= n) b++;
	if (j + U[a] < n) return (uint16_t)(j + U[a]);
	return (uint16_t)(j >= D[b] ? j - D[b] : j + U[a] - D[b]);
}

// Energies of one tone on all carriers, in two steps: 16 sums of 5 samples at the middle carrier, then those turned to each other carrier. A carrier 125 Hz off loses 0.4 dB
static __attribute__((noinline)) void energies(lrd_t *d, unsigned base)
{
	lrd_tracker_t *t = &d->u.r.u.t;
	const uint32_t fine = 0xFFFFFFFFu / (FINE * TONE_N) * (TONE_N / SEGS);
	for (int k = 0; k < 4; k++) {
		const uint32_t w = d->f0 + (uint32_t)(2 * k - 3) * HZ100;
		uint32_t ph = 0;
		unsigned j = base;
		for (int g = 0; g < SEGS; g++) {
			int32_t re = 0, im = 0;
			for (int i = 0; i < TONE_N / SEGS; i++) {
				const int32_t c = SIN[(ph >> 24) + 64], s = SIN[ph >> 24], x = d->ring[j][0], y = d->ring[j][1];
				re += x * c + y * s;
				im += y * c - x * s;
				ph += w;
				j = (j + 1) & (RING - 1);
			}
			t->seg[g][0] = re >> 12;
			t->seg[g][1] = im >> 12;
		}
		for (int o = 0; o < OFFS; o++) {
			const uint32_t v = (uint32_t)(o - HALF) * fine;
			int32_t re = 0, im = 0;
			ph = 0;
			for (int g = 0; g < SEGS; g++) {
				const int32_t c = SIN[(ph >> 24) + 64], s = SIN[ph >> 24], x = t->seg[g][0], y = t->seg[g][1];
				re += x * c + y * s;
				im += y * c - x * s;
				ph += v;
			}
			re = (re + 0x8000) >> 16;       // the finder's scale
			im = (im + 0x8000) >> 16;
			t->lg[o][k] = lg((uint32_t)(re * re) + (uint32_t)(im * im));
		}
	}
}

static int four(const uint16_t *g, int q)               // evidence of a signal at the design level, whichever the tone, 1/16 nat, without its constant
{
	int l[4];
	for (int k = 0; k < 4; k++)
		l[k] = lni0(16 + (DES + g[k] - q) / 2);
	return lse(lse(l[0], l[1]), lse(l[2], l[3]));
}

// One tone that begins at `base` in the ring; good = 0: its samples are missing. -> LRD_NOTHING, LRD_DROPPED, or 1000 after the last one
static __attribute__((noinline)) int track(lrd_t *d, unsigned base, int good)
{
	lrd_tracker_t *t = &d->u.r.u.t;
	const lrd_format_t *fm = &d->par->format[d->fmt];
	int best = 0, q = 0, mx = -32768;
	if (good) {
		energies(d, base);
		int med = ((int)median(&t->lg[0][0], OFFS * 4) + MED) << 8;
		d->noise += (med - d->noise) / 32;
		q = d->noise >> 8;
		for (int o = 0; o < OFFS; o++) {
			int s = four(t->lg[o], q);
			if (s > mx) mx = s;
		}
	} else if (d->erased < 255)
		d->erased++;
	// where the carrier can be now: predicted, weighed by this tone, the likeliest chosen
	uint32_t sum = 0, top = 0;
	uint16_t last = 0;
	for (int o = 0; o < OFFS; o++) {
		uint32_t cur = t->p[o], nx = o + 1 < OFFS ? t->p[o + 1] : 0;
		uint32_t pr = (cur * 486 + (last + nx) * 13) >> 8;                      // 5 % move, half each way; twice the scale of p
		last = (uint16_t)cur;
		if (good) {
			int s = mx - four(t->lg[o], q);
			pr = (pr * (s < (int)(sizeof EXPN / 2) ? EXPN[s] : 0) + 0x4000) >> 15;       // rounded: the least chance must live on where the evidence is best
		}
		if (pr > top) { top = pr; best = o; }
		t->p[o] = (uint16_t)pr;
		sum += pr;
	}
	if (good) {                             // ln of (chance of this tone with a signal of the design level) / (with noise alone)
		t->alive += mx - LN4 - DES_NAT + ((int)lg(sum) - 256) * 11 / 16;
		if (t->alive > 0) t->alive = 0; // what was heard long ago says nothing about now: a burst that was cut must not hold the receiver until its planned end
	}
	if (!sum) sum = 1;
	const uint32_t g = 0x7fff0000u / sum;   // back to a sum of one; a floor keeps every carrier possible
	for (int o = 0; o < OFFS; o++) {
		uint32_t v = ((uint32_t)t->p[o] * (g >> 8) >> 8) + 1;
		t->p[o] = (uint16_t)(v > 32767 ? 32767 : v);
	}
	const uint16_t *e = t->lg[best];
	const unsigned h = fm->nsym / 2, i = d->sym++;
	int l[4] = { 0, 0, 0, 0 };
	if (good) {
		int mxe = e[0];                 // the signal: strongest of the four, slowly
		for (int k = 1; k < 4; k++)
			if (e[k] > mxe) mxe = e[k];
		t->sig += ((mxe << 8) - t->sig) / 32;
		int sg = (t->sig >> 8) - 4;
		if (sg < q) sg = q;
		for (int k = 0; k < 4; k++)
			l[k] = lni0(16 + (e[k] + sg) / 2 - q);
	}
	if (i - h < LRD_TAG || i >= (unsigned)fm->nsym + LRD_TAG) {
		int8_t *a = d->tag[i - h < LRD_TAG ? i - h : i - fm->nsym - LRD_TAG];
		int s = lse(lse(l[0], l[1]), lse(l[2], l[3])) - LN4;
		for (int k = 0; k < 4 && good; k++) {
			int v = a[k] + ((l[k] - s) >> 2);
			a[k] = (int8_t)(v < -127 ? -127 : v > 127 ? 127 : v);
		}
	} else {
		const int b[2] = { lse(l[0], l[1]) - lse(l[2], l[3]), lse(l[0], l[3]) - lse(l[1], l[2]) };
		for (int k = 0; k < 2; k++) {
			int8_t *s = &d->u.r.soft[d->ord];
			int v = b[k] / 4 + *s;
			*s = (int8_t)(v > 127 ? 127 : v < -127 ? -127 : v);
			d->ord = lrd_next_place(d->ord, (unsigned)RATE * fm->k);
			if (++d->coded == RATE * fm->k) d->coded = d->ord = 0;          // all sent once: from the start again
		}
	}
	if (t->alive < -DROP)
		return LRD_DROPPED;
	return i + 1 == (unsigned)fm->nsym + 2 * LRD_TAG ? 1000 : LRD_NOTHING;
}

// Decoder: Viterbi on a circle, in place. The metric of state s lies at s turned left by the number of steps done (modulo CONS - 1), so the two states that a pair becomes
// take the pair's places
#define MASK (STATES - 1u)
#define TURN(s, r) ((((s) << (r)) | ((s) >> (CONS - 1 - (r)))) & MASK)

static __attribute__((noinline)) void trellis(lrd_decoder_t *v, const int8_t *l, unsigned r, uint32_t *q)
{
	int16_t bm[1 << RATE];
	for (unsigned o = 0; o < 1u << RATE; o++) {
		int s = 0;
		for (unsigned j = 0; j < RATE; j++)
			s += o >> j & 1 ? -l[j] : l[j];
		bm[o] = (int16_t)s;
	}
	const unsigned next = 1u << r;
	for (unsigned w = 0; w < STATES / 64; w++) {
		uint32_t d0 = 0, d1 = 0;
		for (unsigned i = 0; i < 32; i++) {
			unsigned j = 32 * w + i;
			int16_t *a = &v->m[TURN(2 * j, r)], *b = a + next;
			int m = bm[BRANCH[j]], x = *a, y = *b;
			int p = x + m, z = y - m;       // all generators begin and end in 1: the other branches are the complement
			if (z > p) { p = z; d0 |= 1u << i; }
			*a = (int16_t)p;
			p = x - m; z = y + m;
			if (z > p) { p = z; d1 |= 1u << i; }
			*b = (int16_t)p;
		}
		q[w] = d0;
		q[w + STATES / 64] = d1;
	}
}

#if PACK
#define DECODER(d) (&(d)->u.r.dec)
// Four bits, 7 at 2.3 times the mean size (tried: 1.2 to 7). In place: value i goes to byte i / 2
static __attribute__((noinline)) void pack(lrd_t *d)
{
	const unsigned n = (unsigned)RATE * d->par->format[d->fmt].k;
	const int8_t *s = d->u.r.soft;
	uint32_t sum = 0;
	for (unsigned i = 0; i < n; i++)
		sum += (uint32_t)(s[i] < 0 ? -s[i] : s[i]);
	const uint32_t k = sum < n ? FULL << 16 : ((FULL * n) << 12) / sum << 4;       // 16 fractional bits
	for (unsigned i = 0; i < n; i++) {
		const int x = s[i];
		uint32_t v = ((uint32_t)(x < 0 ? -x : x) * k + 32768) >> 16;
		if (v > 7) v = 7;
		const unsigned q = (x < 0 ? 0u - v : v) & 15;
		uint8_t *o = &d->u.r.four[i / 2];
		*o = (uint8_t)(i & 1 ? *o | q << 4 : q);
	}
}
#else
#define DECODER(d) (&(d)->u.r.u.d)
#endif

static __attribute__((noinline)) int decode(lrd_t *d)   // some steps of it. -> 1 when done
{
	lrd_decoder_t *v = DECODER(d);
#if PACK
	if (d->sym) {                           // the first call
		pack(d);
		memset(v, 0, sizeof *v);
		d->sym = 0;
	}
#endif
	const unsigned T = d->par->format[d->fmt].k, N = T + 2 * WRAP;
	if (v->at == 0) {
		memset(d->bits, 0, sizeof d->bits);
		if (DEPTH * RATE * 127 > 32767)         // the first time the metrics are brought down comes later than 16 bits last: begin low
			for (unsigned i = 0; i < STATES; i++)
				v->m[i] = -16384;
	}
	for (unsigned c = 0; c < STEPS && v->at < N; c++) {
		const unsigned k = v->at++, r = k % (CONS - 1);
#if PACK
		int8_t l[RATE];
		for (unsigned j = 0, i = RATE * ((k + T - WRAP % T) % T); j < RATE; j++, i++)
			l[j] = (int8_t)((int8_t)(d->u.r.four[i / 2] << (i & 1 ? 0 : 4)) >> 4);
#else
		const int8_t *l = d->u.r.soft + RATE * ((k + T - WRAP % T) % T);
#endif
		trellis(v, l, r, v->path[k % DEPTH]);
		const int settle = k + 1 >= DEPTH && (k + 1 - DEPTH) % BLOCK == 0, over = k + 1 == N;
		if (!settle && !over)
			continue;
		unsigned x = 0;
		for (unsigned i = 1; i < STATES; i++)
			if (v->m[i] > v->m[x]) x = i;
		for (int i = STATES - 1, top = v->m[x]; i >= 0; i--)
			v->m[i] = (int16_t)(v->m[i] - top);
		unsigned s = TURN(x, (CONS - 1 - (k + 1) % (CONS - 1)) % (CONS - 1));
		const int lo = (int)k + 1 - DEPTH < 0 ? 0 : (int)k + 1 - DEPTH, keep = over ? (int)N : lo + BLOCK;
		for (int i = (int)k; i >= lo; i--) {                            // walk back; what lies deeper than DEPTH - BLOCK is settled
			const int at = i - WRAP;
			if (i < keep && at >= 0 && at < (int)T && s >> (CONS - 2))
				d->bits[at >> 3] |= (uint8_t)(0x80 >> (at & 7));
			s = ((s << 1) & MASK) | (v->path[i % DEPTH][s >> 5] >> (s & 31) & 1);
		}
	}
	return v->at == N;
}

static void fresh_start(lrd_t *d, uint8_t state)
{
	memset(&d->u, 0, sizeof d->u);
	d->hop = d->n = 0;
	d->fresh = 0;
	d->state = state;
}

void lrd_open(lrd_t *d, const lrd_par_t *p)
{
	memset(d, 0, sizeof *d);
	d->par = p;
	d->state = LRD_SEARCH;
}

void lrd_restart(lrd_t *d) { fresh_start(d, LRD_SEARCH); }

void lrd_cancel(lrd_t *d) { lrd_open(d, d->par); d->state = LRD_OFF; }

void lrd_listen(lrd_t *d, uint32_t pair, uint8_t msg, uint32_t skip)
{
	uint8_t w[LRD_ANSWER];
	lrd_sequence("answer ", pair, msg, 1, w, LRD_ANSWER);
	lrd_wait(d, w, skip);
}

void lrd_wait(lrd_t *d, const uint8_t *tones, uint32_t skip)
{
	fresh_start(d, LRD_LISTEN);
	lrd_answer_t *a = &d->u.a;
	memcpy(a->tone, tones, LRD_ANSWER);
	memset(a->sum, FLOOR, sizeof a->sum);
	a->skip = skip;
	a->need = 95;                           // ln(24 x 71 / 1e-7) = 23.6 nats
}

// What is due at sample n. good: the last 20 ms are whole
static __attribute__((noinline)) int due(lrd_t *d)
{
	const int whole = d->fresh >= TONE_N + TAPS / 2;
	int ev = LRD_NOTHING;
	if (d->state == LRD_DATA) {
		const uint32_t end = (d->start >> 4) + 2 * TONE_N + (uint32_t)d->sym * TONE_N;          // the data begin where the closing word's last tone ended
		if (d->n < end)
			return ev;
		const unsigned back = d->n - end + TONE_N;                                      // that many samples ago
		ev = back > RING ? track(d, 0, 0) : track(d, (d->at - back) & (RING - 1), d->fresh >= back + TAPS / 2);
		if (ev == 1000) {
			d->state = LRD_DECODE;
#if !PACK
			memset(DECODER(d), 0, sizeof(lrd_decoder_t));
#endif
			ev = LRD_NOTHING;
		} else if (ev == LRD_DROPPED)
			fresh_start(d, LRD_SEARCH);
		return ev;
	}
	if (d->n < TONE_N || (d->n - TONE_N) * 3 + 1 < d->hop * TONE_N)        // hop h ends at sample TONE_N + h TONE_N / 3
		return ev;
	const int now = (d->n - TONE_N) * 3 + 1 < d->hop * TONE_N + 3;          // not one that passed while samples were missing
	c16_t *x = d->state == LRD_SEARCH ? d->u.f.x : d->u.a.x;
	const uint16_t *pw = whole && now ? spectrum(d, x) : 0;
	ev = d->state == LRD_SEARCH ? search(d, pw) : listen(d, pw);
	d->hop++;
	if (ev == LRD_HEARD || ev == LRD_SILENT)
		fresh_start(d, LRD_SEARCH);
	else if (d->state == LRD_SEARCH && !d->u.f.best && d->hop >= REBASE + 240) {     // the counts start again before they overflow
		d->hop -= REBASE;
		d->n -= REBASE / 3 * TONE_N;
	}
	return ev;
}

int lrd_block(lrd_t *d, const int16_t *x, unsigned n)
{
	if (d->state == LRD_OFF)
		return LRD_NOTHING;
	if (d->state == LRD_DECODE) {           // deaf for these few blocks
		if (!decode(d))
			return LRD_NOTHING;
		fresh_start(d, LRD_SEARCH);
		return LRD_DONE;
	}
	int ev = LRD_NOTHING;
	for (unsigned i = 0; i < n; i++) {
		if (d->state == LRD_LISTEN && d->u.a.skip) {
			d->u.a.skip--;
			continue;
		}
		// seven taps undo what the radio's own audio path takes from 1 to 3 kHz; exactly one at zero frequency: an error there would be an error of the phase
		d->in[d->in_at & 7] = x[i];
		const unsigned a = d->in_at++;
		int32_t f = d->in[(a - 3) & 7] * EQUAL[3];
		for (unsigned k = 0; k < 3; k++)
			f += (d->in[(a - k) & 7] + d->in[(a - 6 + k) & 7]) * EQUAL[k];
		f = (f + 32) >> 6;                                                              // 1/16 counts
		if (d->par->hp) {
			int32_t s = d->held + f;
			d->held = s > 0x3fffffff ? 0x3fffffff : s < -0x3fffffff ? -0x3fffffff : s;
			f += ((d->held >> 12) * d->par->hp) >> 8;
		}
		d->phase += (uint32_t)f * d->par->turn;
		d->fir[d->fir_at++ & 15] = (uint8_t)(d->phase >> 24);
		if (!(d->odd ^= 1)) {
			const unsigned m = d->fir_at - 1u;                                      // half-band: every other tap is zero
			unsigned p = d->fir[(m - 7) & 15];
			int32_t re = SIN[p + 64] * FIR[0], im = SIN[p] * FIR[0];
			for (unsigned k = 1; k <= 4; k++) {
				p = d->fir[(m - 8 + 2 * k) & 15];
				const unsigned o = d->fir[(m - 6 - 2 * k) & 15];
				re += (SIN[p + 64] + SIN[o + 64]) * FIR[k];
				im += (SIN[p] + SIN[o]) * FIR[k];
			}
			re = (re + (1 << 20)) >> 21;                                            // 16384 x 16384 -> 120
			im = (im + (1 << 20)) >> 21;
			d->ring[d->at][0] = (int8_t)(re > 127 ? 127 : re < -127 ? -127 : re);
			d->ring[d->at][1] = (int8_t)(im > 127 ? 127 : im < -127 ? -127 : im);
			d->at = (uint8_t)((d->at + 1) & (RING - 1));
			if (d->fresh < 0xffff) d->fresh++;
			d->n++;
			const int e = due(d);
			if (e)
				ev = e;                 // never two in one block: a front alone takes longer
			if (d->state == LRD_DECODE)
				break;                  // the last tone is in; what follows is not needed
		}
	}
	return ev;
}

int lrd_gap(lrd_t *d, int32_t lost)
{
	if (d->state == LRD_OFF || d->state == LRD_DECODE || lost == 0)
		return LRD_NOTHING;
	d->fresh = 0;
	if (d->state == LRD_LISTEN && d->u.a.skip && lost > 0) {
		uint32_t s = (uint32_t)lost < d->u.a.skip ? (uint32_t)lost : d->u.a.skip;
		d->u.a.skip -= s;
		lost -= (int32_t)s;
	}
	if (lost < 0 || lost > GAP_MAX) {       // the time is lost with them
		int ev = d->state == LRD_DATA ? LRD_DROPPED : d->state == LRD_LISTEN ? LRD_SILENT : LRD_NOTHING;
		fresh_start(d, LRD_SEARCH);
		return ev;
	}
	uint32_t n = d->odd + (uint32_t)lost;
	d->odd = n & 1;
	int open = LRD_NOTHING;
	for (n >>= 1; n; ) {                    // the counts go on; what was due meanwhile is entered as "nothing learned"
		uint32_t s = n < 13 ? n : 13;
		d->n += s;
		n -= s;
		for (;;) {
			const uint32_t h = d->hop;
			const uint16_t y = d->sym;
			const int ev = due(d);
			if (ev == LRD_OPEN)
				open = ev;              // found by what came before the gap: the rest of it belongs to the burst
			else if (ev || d->state == LRD_DECODE)
				return ev;
			if (d->hop == h && d->sym == y)
				break;
		}
	}
	return open;
}
