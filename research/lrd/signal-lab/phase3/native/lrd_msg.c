// SPDX-License-Identifier: MIT
// What the bits mean: phase 1's formats (src/lrd/packet.py, text.py), bit for bit. RESEARCH CODE, NOT FIRMWARE.
#include "lrd50.h"
#include "lrd_text_tables.h"            // TEXT_MODEL (configs/text_o*.tbl), TEXT_ORDER, TEXT_CODE[] (code points), TEXT_SYMS
#include <string.h>

static unsigned nearest(unsigned a, unsigned b)         // a / b, halves to the even side
{
	const unsigned q = (2 * a + b) / (2 * b);
	return q - ((2 * a + b) % (2 * b) == 0 && (q & 1));
}

void lrd_pos_put(const lrd_pos_t *p, uint8_t b[9])
{
	uint32_t la = 0, lo = 0;
	if (p->kind != LRD_NOFIX) {             // round to the nearest of 2^24 and 2^25 steps
		la = (uint32_t)(((uint64_t)(uint32_t)(p->lat + 900000000) * 16777216u + 900000000u) / 1800000000u);
		lo = (uint32_t)(((uint64_t)((uint32_t)p->lon + 1800000000u) * 33554432u + 1800000000u) / 3600000000u) & 0x1ffffff;
		if (la > 0xffffff) la = 0xffffff;
	}
	int a = 511;
	if (p->alt != -32768 && p->kind != LRD_NOFIX)
		a = p->alt < -500 ? 0 : p->alt > 4600 ? 510 : (int)nearest((unsigned)(p->alt + 500), 10);
	lrd_put(b, 0, 8, (uint32_t)p->kind << 6 | (uint32_t)(p->urgent != 0) << 5 | (p->number & 31u));
	lrd_put(b, 8, 24, la);
	lrd_put(b, 32, 25, lo);
	lrd_put(b, 57, 9, (uint32_t)a);
	lrd_put(b, 66, 3, p->battery == 255 ? 7 : nearest((p->battery > 100 ? 100u : p->battery) * 6u, 100));
	lrd_put(b, 69, 3, p->age);
}

bool lrd_pos_get(const uint8_t *b, lrd_pos_t *p)
{
	const uint32_t la = lrd_get(b, 8, 24), lo = lrd_get(b, 32, 25), a = lrd_get(b, 57, 9), c = lrd_get(b, 66, 3);
	p->kind = b[0] >> 6;
	p->urgent = b[0] >> 5 & 1;
	p->number = b[0] & 31;
	if (p->kind == LRD_TEXT || (p->kind == LRD_NOFIX && (la | lo)))
		return false;
	p->lat = (int32_t)(((uint64_t)la * 1800000000u + (1u << 23)) >> 24) - 900000000;
	p->lon = (int32_t)((uint32_t)(((uint64_t)lo * 3600000000u + (1u << 24)) >> 25) - 1800000000u);
	if (p->kind == LRD_NOFIX) p->lat = p->lon = 0;
	p->alt = (int16_t)(a == 511 ? -32768 : -500 + 10 * (int)a);
	p->battery = (uint8_t)(c == 7 ? 255 : (c * 100 + 3) / 6);
	p->age = (uint8_t)lrd_get(b, 69, 3);
	return true;
}

// --- text: static contexts of 0 to TEXT_ORDER earlier characters, a range coder ---
enum { END, ESC };

static const uint8_t *context(const uint8_t *h, unsigned n)     // -> number of symbols, escape weight, (symbol, weight)...; NULL: no such context
{
	const uint8_t *p = TEXT_MODEL + 5;
	for (unsigned i = 0; i < TEXT_CONTEXTS; i++) {
		const unsigned l = p[0], k = p[1 + l];
		if (l == n && !memcmp(p + 1, h, n))
			return p + 1 + l;
		if (l > n)
			return 0;               // sorted by length
		p += 3 + l + 2 * k;
	}
	return 0;
}

static unsigned total(const uint8_t *c)
{
	unsigned t = c[1];
	for (unsigned i = 0; i < c[0]; i++)
		t += c[3 + 2 * i];
	return t;
}

static void push(uint8_t hist[2], uint8_t *nh, uint8_t y)
{
	if (*nh == TEXT_ORDER) {
		for (unsigned i = 1; i < TEXT_ORDER; i++) hist[i - 1] = hist[i];
		hist[TEXT_ORDER - 1] = y;
	} else
		hist[(*nh)++] = y;
}

static void narrow(uint32_t *lo, uint32_t *hi, unsigned a, unsigned b, unsigned t)
{
	const uint64_t r = (uint64_t)(*hi - *lo) + 1;
	*hi = *lo + (uint32_t)(r * b / t) - 1;
	*lo += (uint32_t)(r * a / t);
}

static unsigned bit(const lrd_text_t *t, unsigned at) { return at < t->end ? lrd_get(t->bits, at, 1) : 0; }

static unsigned target(const lrd_text_t *t, unsigned tot)
{
	return (unsigned)((((uint64_t)(t->v - t->lo) + 1) * tot - 1) / ((uint64_t)(t->hi - t->lo) + 1));
}

static void taken(lrd_text_t *t, unsigned a, unsigned b, unsigned tot)
{
	narrow(&t->lo, &t->hi, a, b, tot);
	for (;;) {
		uint32_t d;
		if (t->hi < 0x80000000u) d = 0;
		else if (t->lo >= 0x80000000u) d = 0x80000000u;
		else if (t->lo >= 0x40000000u && t->hi < 0xc0000000u) d = 0x40000000u;
		else return;
		t->lo = (t->lo - d) << 1;
		t->hi = (t->hi - d) << 1 | 1;
		t->v = (t->v - d) << 1 | bit(t, t->at++);
	}
}

void lrd_text_open(lrd_text_t *t, const uint8_t *bits, unsigned nbits)
{
	memset(t, 0, sizeof *t);
	t->bits = bits;
	t->end = (uint16_t)nbits;
	t->hi = 0xffffffff;
	if (bits[0] >> 6 != LRD_TEXT) { t->end = 0; t->at = 0xffff; return; }
	t->plain = bits[1] >> 7;
	t->at = 9;
	if (t->plain) {
		t->left = (uint16_t)lrd_get(bits, 9, 8);
		t->at = 17;
		return;
	}
	for (unsigned i = 0; i < 32; i++)
		t->v = t->v << 1 | bit(t, t->at++);
}

int32_t lrd_text_next(lrd_text_t *t)
{
	if (t->at == 0xffff || t->at > t->end + 64u)
		return -1;
	if (t->plain) {
		if (!t->left) return 0;
		t->left--;
		t->at = (uint16_t)(t->at + 8);
		return t->at > t->end ? -1 : (int32_t)lrd_get(t->bits, t->at - 8u, 8);
	}
	for (int n = t->nh; n >= 0; n--) {
		const uint8_t *c = context(t->hist + t->nh - n, (unsigned)n);
		if (!c) continue;
		const unsigned tot = total(c), v = target(t, tot);
		unsigned lo = 0, i = 0;
		for (; i < c[0] && v >= lo + c[3 + 2 * i]; i++)
			lo += c[3 + 2 * i];
		if (i == c[0]) { taken(t, lo, tot, tot); continue; }
		const uint8_t y = c[2 + 2 * i];
		taken(t, lo, lo + c[3 + 2 * i], tot);
		if (y == END) { t->at = 0xffff - 1; return 0; }
		push(t->hist, &t->nh, y);
		if (y != ESC) return TEXT_CODE[y];
		uint32_t q = 0;
		for (unsigned k = 0; k < 3; k++) {
			const unsigned z = target(t, 128);
			taken(t, z, z + 1, 128);
			q = q << 7 | z;
		}
		return q && q < 0x110000 ? (int32_t)q : 0xfffd;
	}
	return -1;
}

typedef struct { uint32_t lo, hi; uint8_t *out; uint16_t at, end, pend; } enc_t;

static void bitout(enc_t *e, unsigned b)
{
	if (e->at < e->end) lrd_put(e->out, e->at, 1, b);
	e->at++;
}

static void emit(enc_t *e, unsigned b)
{
	bitout(e, b);
	for (; e->pend; e->pend--)
		bitout(e, b ^ 1);
}

static void give(enc_t *e, unsigned a, unsigned b, unsigned tot)
{
	narrow(&e->lo, &e->hi, a, b, tot);
	for (;;) {
		uint32_t d;
		if (e->hi < 0x80000000u) { emit(e, 0); d = 0; }
		else if (e->lo >= 0x80000000u) { emit(e, 1); d = 0x80000000u; }
		else if (e->lo >= 0x40000000u && e->hi < 0xc0000000u) { e->pend++; d = 0x40000000u; }
		else return;
		e->lo = (e->lo - d) << 1;
		e->hi = (e->hi - d) << 1 | 1;
	}
}

static void symbol(enc_t *e, const uint8_t *hist, unsigned nh, uint8_t y)
{
	for (int n = (int)nh; n >= 0; n--) {
		const uint8_t *c = context(hist + nh - n, (unsigned)n);
		if (!c) continue;
		const unsigned tot = total(c);
		unsigned lo = 0, i = 0;
		for (; i < c[0] && c[2 + 2 * i] != y; i++)
			lo += c[3 + 2 * i];
		if (i < c[0]) { give(e, lo, lo + c[3 + 2 * i], tot); return; }
		give(e, lo, tot, tot);
	}
}

static uint32_t rune(const char **s)                    // one code point of UTF-8; broken input: U+FFFD
{
	const uint8_t *p = (const uint8_t *)*s;
	unsigned n = p[0] < 0x80 ? 0 : p[0] >> 5 == 6 ? 1 : p[0] >> 4 == 14 ? 2 : p[0] >> 3 == 30 ? 3 : 9;
	uint32_t v = n == 0 ? p[0] : p[0] & (0x3fu >> n);
	if (n == 9) { (*s)++; return 0xfffd; }
	for (unsigned i = 1; i <= n; i++) {
		if (p[i] >> 6 != 2) { *s += i; return 0xfffd; }
		v = v << 6 | (p[i] & 63u);
	}
	*s += n + 1;
	return v;
}

int lrd_text_put(const char *s, unsigned number, bool urgent, uint8_t *bits, unsigned nbits)
{
	enc_t e = { 0, 0xffffffff, bits, 9, (uint16_t)nbits, 0 };
	uint8_t hist[2] = { 0, 0 }, nh = 0;
	const size_t plain = strlen(s);
	memset(bits, 0, (nbits + 7) / 8);
	for (const char *p = s; *p; ) {
		const uint32_t c = rune(&p);
		uint8_t y = 2;
		while (y < TEXT_SYMS && TEXT_CODE[y] != c) y++;
		if (y == TEXT_SYMS) y = ESC;
		symbol(&e, hist, nh, y);
		if (y == ESC)
			for (int i = 14; i >= 0; i -= 7)
				give(&e, c >> i & 127, (c >> i & 127) + 1, 128);
		push(hist, &nh, y);
	}
	symbol(&e, hist, nh, END);
	for (unsigned n = 0; n < 33; n++) {             // the shortest end that stays inside whatever zeros follow
		const uint32_t mask = n == 0 ? 0xffffffff : n == 32 ? 0 : 0xffffffffu >> n;
		const uint32_t v = (e.lo + mask) & ~mask;
		if (e.lo + mask < e.lo && n) continue;
		if (n == 0 && e.lo) continue;
		if (v < e.lo || v > e.hi) continue;
		if (n == 0) { if (e.pend) emit(&e, 0); break; }
		for (unsigned i = 0; i < n; i++)
			emit(&e, v >> (31 - i) & 1);
		break;
	}
	unsigned used = e.at;
	if (used - 9 > 8 * plain + 8 && plain < 256) {  // stranger than the model knows: as it is
		used = 17 + 8 * (unsigned)plain;
		if (used <= nbits) {
			memset(bits, 0, (nbits + 7) / 8);
			lrd_put(bits, 8, 9, 0x100 | (uint32_t)plain);
			for (unsigned i = 0; i < plain; i++)
				lrd_put(bits, 17 + 8 * i, 8, (uint8_t)s[i]);
		}
	}
	if (used > nbits)
		return -1;
	lrd_put(bits, 0, 8, (uint32_t)LRD_TEXT << 6 | (uint32_t)urgent << 5 | (number & 31));
	return (int)used;
}
