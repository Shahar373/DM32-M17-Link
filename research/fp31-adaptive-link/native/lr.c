/* SPDX-License-Identifier: MIT */
#include "lr.h"

#include <string.h>

static unsigned par7(unsigned v)
{
	v ^= v >> 4;
	return (0x6996u >> (v & 15u)) & 1u;
}

/* K = 7, rate 1/3, the newest bit on top */
static unsigned conv(unsigned reg) { return par7(reg & 0171u) << 2 | par7(reg & 0165u) << 1 | par7(reg & 0133u); }

static unsigned crc6(unsigned r, unsigned bit)
{
	unsigned top = (r >> 5 ^ bit) & 1u;

	r = (r << 1) & 63u;
	return top ? r ^ 0x27u : r;
}

/* Whitening x^9 + x^5 + 1 from all ones, as the HD frames */
static unsigned white(unsigned *s)
{
	unsigned b = *s >> 8 & 1u;

	*s = (*s << 1 | ((*s >> 8 ^ *s >> 4) & 1u)) & 0x1FFu;
	return b;
}

/* 372 coded bits, four of them not sent; then M17's interleaver. -1: not sent. *n counts the bits sent so far */
static int place(unsigned coded, unsigned *n)
{
	if (coded * LR_BITS / (3u * LR_STEPS) == (coded + 1u) * LR_BITS / (3u * LR_STEPS))
		return -1;
	unsigned k = (*n)++;

	return (int)((45u * k + 92u * k * k) % LR_BITS);
}

void lr_encode(uint16_t sig, const uint8_t v[LR_VOICE_BYTES], uint8_t d[LR_SYMS])
{
	unsigned c = 63, reg = 0, s = 0x1FF, n = 0;

	memset(d, 0, LR_SYMS);
	for (unsigned i = 0; i < LR_STEPS; i++) {
		unsigned b = 0;

		if (i < 112u) {
			b = i < 16u ? sig >> (15u - i) & 1u : v[(i - 16u) >> 3] >> (7u - (i & 7u)) & 1u;
			c = crc6(c, b);
		} else if (i < 118u) {
			b = c >> (117u - i) & 1u;
		}
		reg = reg >> 1 | b << 6;
		for (unsigned g = 0, o = conv(reg); g < 3u; g++) {
			int p = place(3u * i + g, &n);

			if (p >= 0 && (o >> (2u - g) & 1u))
				d[p >> 1] |= p & 1 ? 1u : 2u;
		}
	}
	for (unsigned i = 0; i < LR_SYMS; i++) {
		d[i] ^= (uint8_t)(white(&s) << 1);
		d[i] ^= (uint8_t)white(&s);
	}
}

int lr_decode(lr_work_t *w, const int8_t soft[LR_SYMS], uint16_t *sig, uint8_t voice[LR_VOICE_BYTES], uint16_t *off)
{
	unsigned s = 0x1FF, st = 0, c = 63, reg = 0, n = 0, errs = 0;
	uint8_t u[(LR_STEPS + 7u) / 8u] = { 0 };

	for (unsigned i = 0; i < LR_SYMS; i++) {	/* positive = 0 */
		int y = soft[i], a = y < 0 ? -y : y, hi = (a > 64 ? 2 * a - 64 : a) / 8, lo = (64 - a) / 8;

		hi = y < 0 ? -hi : hi;
		w->y[2u * i] = (int8_t)(white(&s) ? -hi : hi);
		w->y[2u * i + 1u] = (int8_t)(white(&s) ? -lo : lo);
	}
	for (unsigned i = 0; i < 64u; i++)
		w->m[0][i] = i ? 30000u : 0u;
	for (unsigned i = 0; i < LR_STEPS; i++) {
		const uint16_t *a = w->m[i & 1u];
		uint16_t *b = w->m[~i & 1u], low = 0xFFFF, cost[8];
		int y[3];

		for (unsigned g = 0; g < 3u; g++) {
			int p = place(3u * i + g, &n);

			y[g] = p < 0 ? 0 : w->y[p];
		}
		for (unsigned o = 0; o < 8u; o++)
			cost[o] = (uint16_t)(96 + (o & 4u ? y[0] : -y[0]) + (o & 2u ? y[1] : -y[1]) + (o & 1u ? y[2] : -y[2]));
		w->dec[i][0] = w->dec[i][1] = 0;
		for (unsigned t = 0; t < 64u; t++) {
			unsigned r = (t >> 5) << 6 | (t << 1 & 63u);	/* the register for predecessor bit 0 */
			unsigned m0 = a[r & 63u] + cost[conv(r)], m1 = a[(r & 63u) | 1u] + cost[conv(r | 1u)];

			if (m1 < m0) {
				w->dec[i][t >> 5] |= 1u << (t & 31u);
				m0 = m1;
			}
			b[t] = (uint16_t)m0;
			if (m0 < low)
				low = (uint16_t)m0;
		}
		for (unsigned t = 0; t < 64u; t++)
			b[t] = (uint16_t)(b[t] - low);
	}
	for (unsigned i = LR_STEPS; i-- > 0;) {
		if (st >> 5)
			u[i >> 3] |= (uint8_t)(0x80u >> (i & 7u));
		st = (st << 1 & 63u) | (w->dec[i][st >> 5] >> (st & 31u) & 1u);
	}
	n = 0;
	for (unsigned i = 0; i < LR_STEPS; i++) {
		unsigned b = u[i >> 3] >> (7u - (i & 7u)) & 1u;

		if (i < 118u)
			c = crc6(c, b);
		reg = reg >> 1 | b << 6;
		for (unsigned g = 0, o = conv(reg); g < 3u; g++) {
			int p = place(3u * i + g, &n);

			errs += p >= 0 && (w->y[p] < 0) != (o >> (2u - g) & 1u);
		}
	}
	*sig = (uint16_t)(u[0] << 8 | u[1]);
	memcpy(voice, u + 2, LR_VOICE_BYTES);
	*off = (uint16_t)errs;
	return c ? -1 : (int)errs;
}

/* ---- controller ---- */
static unsigned crc3(unsigned v)	/* x^3 + x + 1 over nine bits, preset so that an all-zero word fails */
{
	unsigned r = 5;

	for (unsigned i = 9; i-- > 0;) {
		unsigned top = (r >> 2 ^ v >> i) & 1u;

		r = (r << 1 & 7u) ^ (top ? 3u : 0u);
	}
	return r;
}

void lk_init(lk_t *k) { memset(k, 0, sizeof *k); }

void lk_heard(lk_t *k, uint32_t frames, uint32_t hd_lost, bool holes, uint32_t now)
{
	if (k->heard && now - k->t_heard > LK_STALE_MS) {
		k->want = LK_LR;
		k->good = 0;
	}
	if (k->want == LK_HD) {
		if (holes || hd_lost * 10u > frames * 256u) {			/* over 10 %: down, now */
			k->want = LK_LR;
			k->t_moved = now;
			k->moved = true;
		}
		k->good = 0;
	} else if (!holes && hd_lost * 100u <= frames * 256u * 3u) {		/* 3 % */
		k->good += k->good < 255u;
		if (k->good >= LK_UP_TURNS && (!k->moved || now - k->t_moved >= LK_DWELL_MS)) {
			k->want = LK_HD;
			k->t_moved = now;
			k->moved = true;
			k->good = 0;
		}
	} else {
		k->good = 0;
	}
	k->t_heard = now;
	k->heard = true;
	k->seq = (k->seq + 1u) & 3u;
}

uint16_t lk_say(const lk_t *k, uint32_t now)
{
	uint32_t age = now - k->t_heard;

	if (!k->heard || age > LK_STALE_MS)
		return 0;
	unsigned v = (unsigned)k->want << 7 | 1u << 4 | (unsigned)k->seq << 2 | (unsigned)(age / LK_AGE_MS);

	return (uint16_t)(v << 3 | crc3(v));
}

bool lk_take(lk_t *k, uint16_t word, uint32_t now)
{
	unsigned v = word >> 3;

	if (word > 0xFFFu || crc3(v) != (word & 7u) || v >> 7 > LK_HD || !(v >> 4 & 7u))
		return false;
	k->asked = (uint8_t)(v >> 7);
	k->t_asked = now - (v & 3u) * LK_AGE_MS;
	k->valid = true;
	return true;
}

uint8_t lk_choose(const lk_t *k, uint32_t now)
{
	return k->valid && now - k->t_asked <= LK_STALE_MS ? k->asked : LK_LR;
}
