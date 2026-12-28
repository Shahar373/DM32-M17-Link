// SPDX-License-Identifier: MIT
// Known sequences, CRC and sending for lrd50.h. RESEARCH CODE, NOT FIRMWARE.
//
// The sequences are the ones phase 1 fixed: SHA-256 of a label seeds numpy's generator (SeedSequence, PCG64), which shuffles 0 1 2 3 0 1 2 3 ... They are made here
// bit for bit, so that this code and every earlier result speak about the same waveform. A product may replace lrd_sequence() by something shorter, on both sides at once.
#include "lrd50.h"
#include <string.h>

const uint8_t LRD_WORD[8] = { LRD_WORD_TONES }, LRD_LAST[6][8] = { LRD_LAST_TONES };

static const uint32_t K[64] = {
	0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
	0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
	0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
	0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
};

static uint32_t ror(uint32_t x, unsigned n) { return x >> n | x << (32 - n); }

static unsigned decimal(uint8_t *s, uint32_t v)
{
	unsigned n = 1;
	for (uint32_t t = v; t >= 10; t /= 10)
		n++;
	for (unsigned i = n; i-- > 0; v /= 10)
		s[i] = (uint8_t)('0' + v % 10);
	return n;
}

// The first eight bytes of SHA-256 of a label below 56 characters
static __attribute__((noinline)) void digest(const char *what, uint32_t a, int32_t b, int32_t c, uint32_t out[2])
{
	uint32_t w[16], h[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };
	uint8_t s[64];
	unsigned n = 0;
	memset(s, 0, sizeof s);
	while (*what)
		s[n++] = (uint8_t)*what++;
	n += decimal(s + n, a);
	if (b >= 0) { s[n++] = ' '; n += decimal(s + n, (uint32_t)b); }
	if (c >= 0) { s[n++] = ' '; n += decimal(s + n, (uint32_t)c); }
	s[n] = 0x80;
	s[62] = (uint8_t)(n >> 5);
	s[63] = (uint8_t)(n << 3);
	for (unsigned i = 0; i < 16; i++)
		w[i] = (uint32_t)s[4 * i] << 24 | (uint32_t)s[4 * i + 1] << 16 | (uint32_t)s[4 * i + 2] << 8 | s[4 * i + 3];
	for (unsigned i = 0; i < 64; i++) {
		if (i > 15) {
			uint32_t x = w[(i + 1) & 15], y = w[(i + 14) & 15];
			w[i & 15] += (ror(x, 7) ^ ror(x, 18) ^ x >> 3) + w[(i + 9) & 15] + (ror(y, 17) ^ ror(y, 19) ^ y >> 10);
		}
		uint32_t t = h[7] + (ror(h[4], 6) ^ ror(h[4], 11) ^ ror(h[4], 25)) + ((h[4] & h[5]) ^ (~h[4] & h[6])) + K[i] + w[i & 15];
		uint32_t u = (ror(h[0], 2) ^ ror(h[0], 13) ^ ror(h[0], 22)) + ((h[0] & h[1]) ^ (h[0] & h[2]) ^ (h[1] & h[2]));
		memmove(h + 1, h, 7 * sizeof *h);
		h[4] += t;
		h[0] = t + u;
	}
	out[0] = h[0] + 0x6a09e667;
	out[1] = h[1] + 0xbb67ae85;
}

// numpy.random.SeedSequence
static uint32_t mixed(uint32_t v, uint32_t *c, uint32_t m)
{
	v ^= *c;
	*c *= m;
	v *= *c;
	return v ^ v >> 16;
}

static void seed(uint32_t lo, uint32_t hi, uint32_t s[8])
{
	uint32_t p[4], c = 0x43b0d7e5;
	const uint32_t e[4] = { lo, hi, 0, 0 };
	for (unsigned i = 0; i < 4; i++)
		p[i] = mixed(e[i], &c, 0x931e8875);
	for (unsigned i = 0; i < 4; i++)
		for (unsigned j = 0; j < 4; j++)
			if (i != j) {
				uint32_t r = 0xca01f9dd * p[j] - 0x4973f715 * mixed(p[i], &c, 0x931e8875);
				p[j] = r ^ r >> 16;
			}
	c = 0x8b51f9dd;
	for (unsigned i = 0; i < 8; i++)
		s[i] = mixed(p[i & 3], &c, 0x58f38ded);
}

typedef struct { uint32_t s[4], inc[4], kept; uint8_t have; } pcg_t;          // 128 bits, lowest word first

static void step(pcg_t *g)                      // s = s * 0x2360ED051FC65DA44385DF649FCCF645 + inc
{
	static const uint32_t M[4] = { 0x9fccf645, 0x4385df64, 0x1fc65da4, 0x2360ed05 };
	uint32_t r[4] = { g->inc[0], g->inc[1], g->inc[2], g->inc[3] };
	for (unsigned i = 0; i < 4; i++) {
		uint32_t carry = 0;
		for (unsigned j = 0; i + j < 4; j++) {
			uint64_t t = (uint64_t)g->s[i] * M[j] + r[i + j] + carry;
			r[i + j] = (uint32_t)t;
			carry = (uint32_t)(t >> 32);
		}
	}
	memcpy(g->s, r, sizeof r);
}

static uint32_t draw(pcg_t *g)
{
	if (g->have) { g->have = 0; return g->kept; }
	step(g);
	uint32_t a = g->s[0] ^ g->s[2], b = g->s[1] ^ g->s[3];
	const unsigned n = g->s[3] >> 26;
	if (n & 32) { uint32_t t = a; a = b; b = t; }
	const unsigned k = n & 31;
	g->kept = k ? b >> k | a << (32 - k) : b;
	g->have = 1;
	return k ? a >> k | b << (32 - k) : a;
}

// Balanced tones 0..3 from the label "<what><a>[ <b>[ <c>]]"
void lrd_sequence(const char *what, uint32_t a, int32_t b, int32_t c, uint8_t *tone, unsigned n)
{
	uint32_t h[2], s[8];
	pcg_t g;
	digest(what, a, b, c, h);
	seed(h[1], h[0], s);
	memset(&g, 0, sizeof g);
	// state = s[1] s[0] : s[3] s[2], sequence = s[5] s[4] : s[7] s[6], highest first
	g.inc[0] = s[6] << 1 | 1; g.inc[1] = s[7] << 1 | s[6] >> 31; g.inc[2] = s[4] << 1 | s[7] >> 31; g.inc[3] = s[5] << 1 | s[4] >> 31;
	step(&g);
	const uint32_t add[4] = { s[2], s[3], s[0], s[1] };
	uint32_t carry = 0;
	for (unsigned i = 0; i < 4; i++) {
		uint64_t t = (uint64_t)g.s[i] + add[i] + carry;
		g.s[i] = (uint32_t)t;
		carry = (uint32_t)(t >> 32);
	}
	step(&g);
	for (unsigned i = 0; i < n; i++)
		tone[i] = (uint8_t)(i & 3);
	for (uint32_t i = n - 1, m = 0xffffffff, j; i > 0; i--) {      // Fisher and Yates; what does not fit is drawn again
		while (m >> 1 >= i)
			m >>= 1;
		do j = draw(&g) & m; while (j > i);
		uint8_t x = tone[i];
		tone[i] = tone[j];
		tone[j] = x;
	}
}

unsigned lrd_tag_of(uint32_t pair, uint8_t msg, unsigned version)
{
	uint32_t h[2];
	digest("tag ", pair, -1, -1, h);
	return 4 * (((h[0] >> 24) + msg) & 255) + version % 4;
}

int lrd_tag_find(const lrd_t *d, uint32_t pair, unsigned number, uint8_t *msg)
{
	uint8_t w[LRD_TAG];
	int best = -32768, second = -32768;
	for (unsigned m = number & 31; m < 256; m += 32) {
		int s = 0;
		lrd_sequence("tag ", lrd_tag_of(pair, (uint8_t)m, 0), -1, -1, w, LRD_TAG);
		for (unsigned i = 0; i < LRD_TAG; i++)
			s += d->tag[i][w[i]];
		if (s > best) { second = best; best = s; *msg = (uint8_t)m; }
		else if (s > second) second = s;
	}
	return best - second;
}

uint32_t lrd_crc(const uint8_t *b, unsigned nbits)
{
	uint32_t c = 0xffffff;
	for (unsigned i = 0; i < nbits; i++) {
		uint32_t x = (c >> 23 ^ (uint32_t)b[i >> 3] >> (7 - (i & 7))) & 1;
		c = (c << 1 & 0xffffff) ^ (x ? 0x864cfb : 0);
	}
	return c;
}

bool lrd_unseal(const uint8_t *b, unsigned k, uint32_t pair)
{
	return lrd_get(b, k - LRD_CRC, LRD_CRC) == ((lrd_crc(b, k - LRD_CRC) ^ pair) & 0xffffff);
}

void lrd_seal(uint8_t *b, unsigned k, uint32_t pair) { lrd_put(b, k - LRD_CRC, LRD_CRC, (lrd_crc(b, k - LRD_CRC) ^ pair) & 0xffffff); }

unsigned lrd_get(const uint8_t *b, unsigned at, unsigned n)
{
	unsigned v = 0;
	for (; n; n--, at++)
		v = v << 1 | (b[at >> 3] >> (7 - (at & 7)) & 1u);
	return v;
}

void lrd_put(uint8_t *b, unsigned at, unsigned n, uint32_t v)
{
	for (; n; at++) {
		uint8_t m = (uint8_t)(0x80 >> (at & 7));
		b[at >> 3] = (uint8_t)(v >> --n & 1 ? b[at >> 3] | m : b[at >> 3] & ~m);
	}
}

static const uint16_t GENS[RATE] = { LRD_GENS };

void lrd_tx_open(lrd_tx_t *t, const lrd_par_t *p, unsigned fmt, const uint8_t *sealed, uint32_t pair, uint8_t msg)
{
	memset(t, 0, sizeof *t);
	t->nsym = p->format[fmt].nsym;
	t->k = p->format[fmt].k;
	t->fmt = (uint8_t)fmt;
	memcpy(t->bits, sealed, (t->k + 7u) / 8);
	lrd_sequence("tag ", lrd_tag_of(pair, msg, 0), -1, -1, t->tag, LRD_TAG);
}

// One coded bit, straight from the message: the code runs on a circle, so there is no state to keep
static unsigned coded(lrd_tx_t *t)
{
	const unsigned at = t->ord / RATE, n = RATE * t->k;
	unsigned r = 0;
	for (unsigned i = 0; i < CONS; i++)
		r = r << 1 | lrd_get(t->bits, (at + t->k - i) % t->k, 1);       // the newest bit weighs most
	r &= GENS[t->ord % RATE];
	r ^= r >> 8;
	r ^= r >> 4;
	t->ord = lrd_next_place(t->ord, n);
	if (++t->coded == n) t->coded = t->ord = 0;
	return 0x6996u >> (r & 15) & 1;
}

int lrd_tx_tone(lrd_tx_t *t)
{
	const unsigned front = LRD_FRONT, h = t->nsym / 2u, i = t->i++;
	if (i < front - 8) return LRD_WORD[i & 7];
	if (i < front) return LRD_LAST[t->fmt][i - front + 8];
	const unsigned j = i - front;
	if (j - h < LRD_TAG) return t->tag[j - h];
	if (j >= t->nsym + 2u * LRD_TAG) return -1;
	if (j >= t->nsym + (unsigned)LRD_TAG) return t->tag[j - t->nsym - LRD_TAG];
	const unsigned a = coded(t), b = coded(t);
	return (int)(a << 1 | (a ^ b));                                         // Gray
}
