// SPDX-License-Identifier: MIT
// DM32-M17-Link research: HD voice frames, coding (m17hd.h). Ported from the Python prototype
// (research/m17link-hd-voice-data/hdlab: fec.py, voiceframe.py) and held to its golden vectors.
#include "config.h"
#if CONFIG_M17LINK_HD_RX	// the whole file
#include "m17hd.h"

#include <string.h>

#define G0	0x79u			// 171 octal; the most significant bit weighs the newest input
#define G1	0x5Bu			// 133 octal

// x^9 + x^5 + 1 from 0x1FF, so that it differs from M17's sequence on purpose
const uint8_t m17hd_white[M17HD_PAY_BITS / 8] = {
	0xFF, 0x83, 0xDF, 0x17, 0x32, 0x09, 0x4E, 0xD1, 0xE7, 0xCD, 0x8A, 0x91, 0xC6, 0xD5, 0xC4, 0xC4,
	0x40, 0x21, 0x18, 0x4E, 0x55, 0x86, 0xF4, 0xDC, 0x8A, 0x15, 0xA7, 0xEC, 0x92, 0xDF, 0x93, 0x53,
	0x30, 0x18, 0xCA, 0x34, 0xBF, 0xA2, 0xC7, 0x59, 0x67, 0x8F, 0xBA, 0x0D, 0x6D, 0xD8,
};

// The codec's bits, most important first. 85 and 86 are the pitch's low bits and are protected; the seven sent
// uncoded are 79..84 and 87
const uint8_t m17hd_imbe_order[88] = {
	0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29,
	30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57,
	58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 85, 86, 79, 80, 81, 82, 83,
	84, 87,
};

uint8_t m17hd_bit(const uint8_t *b, unsigned i)
{
	return (uint8_t)((b[i >> 3] >> (7u - (i & 7u))) & 1u);
}

void m17hd_put(uint8_t *b, unsigned i, unsigned v)
{
	uint8_t m = (uint8_t)(0x80u >> (i & 7u));

	b[i >> 3] = (uint8_t)(v ? b[i >> 3] | m : b[i >> 3] & (uint8_t)~m);
}

uint16_t m17hd_crc16(const uint8_t *bits, unsigned nbits)
{
	uint32_t r = 0xFFFFu;

	for (unsigned i = 0; i < nbits; i++) {
		uint32_t top = (r >> 15) ^ m17hd_bit(bits, i);

		r = ((r << 1) & 0xFFFFu) ^ (top ? 0x5935u : 0);
	}
	return (uint16_t)r;
}

// IL[k] = (45 k + 92 k^2) mod 368, so IL[k + 1] - IL[k] = 137 + 184 k
unsigned m17hd_il_next(unsigned at, unsigned k)
{
	at += 137u + ((k & 1u) ? 184u : 0);
	return at >= M17HD_PAY_BITS ? at - M17HD_PAY_BITS : at;
}

static unsigned parity7(unsigned v)
{
	v ^= v >> 4;
	return (0x6996u >> (v & 15u)) & 1u;
}

unsigned m17hd_conv(unsigned *reg, unsigned bit)
{
	unsigned r = *reg | bit << 6;	// the newest input on top, five older ones and the oldest below

	*reg = r >> 1;
	return parity7(r & G0) << 1 | parity7(r & G1);
}

// The level of the outer symbol and the offset, x 16
static bool sane(int32_t lvl, int32_t off)
{
	return lvl >= 38 * 16 && lvl <= 144 * 16 && off >= -48 * 16 && off <= 48 * 16;
}

bool m17hd_llr(const int8_t soft[M17HD_FRAME_SYMS], uint16_t sync, int16_t *lvl_io, int16_t *off_io,
	       int8_t L[M17HD_PAY_BITS])
{
	int32_t lvl = 0, off = 0;

	if (sync != 0) {
		// Every sync symbol is an outer one, so the least squares line goes through the means of the two levels
		int32_t up = 0, down = 0, nup = 0;

		for (unsigned i = 0; i < M17HD_SYNC_SYMS; i++) {
			if ((sync >> (15u - 2u * i)) & 1u) {
				down += soft[i];
			} else {
				up += soft[i];
				nup++;
			}
		}
		up = up * 16 / nup;
		down = down * 16 / (M17HD_SYNC_SYMS - nup);
		lvl = (up - down) / 2;
		off = (up + down) / 2;
		if (!sane(lvl, off))
			lvl = 0;
		else if (*lvl_io != 0) {
			lvl = *lvl_io + (lvl - *lvl_io) / 4;
			off = *off_io + (off - *off_io) / 4;
		}
	}
	if (lvl == 0) {
		lvl = *lvl_io;
		off = *off_io;
		if (lvl == 0)
			return false;
	}
	// Once over the whole frame: a line through the values and the nearest levels
	int32_t sd = 0, sdd = 0, sx = 0, sxd = 0, th = lvl * 2 / 3;

	for (unsigned i = 0; i < M17HD_FRAME_SYMS; i++) {
		int32_t v = soft[i] * 16 - off, a = v < 0 ? -v : v;
		int32_t d = a >= th ? 3 : 1;

		if (v < 0)
			d = -d;
		sd += d;
		sdd += d * d;
		sx += soft[i];
		sxd += d * soft[i];
	}
	int32_t det = (int32_t)M17HD_FRAME_SYMS * sdd - sd * sd;

	if (det > 0) {
		int32_t num = (int32_t)M17HD_FRAME_SYMS * sxd - sx * sd;
		int32_t l2 = 48 * num / det;
		int32_t o2 = (16 * sx - l2 * sd / 3) / (int32_t)M17HD_FRAME_SYMS;

		if (sane(l2, o2)) {
			lvl = l2;
			off = o2;
		}
	}
	*lvl_io = (int16_t)lvl;
	*off_io = (int16_t)off;

	// y with the inner level at 16. Max-log: the sign bit weighs y (2 y - 32 beyond the outer decision), the other
	// one 32 - |y|
	int32_t k = (48 << 12) / lvl;

	for (unsigned i = 0; i < M17HD_PAY_BITS / 2u; i++) {
		int32_t y = ((soft[M17HD_SYNC_SYMS + i] * 16 - off) * k) >> 12;
		int32_t a = y < 0 ? -y : y;

		if (a > 79)
			a = 79;
		int32_t s = a > 32 ? 2 * a - 32 : a;
		unsigned wh = (unsigned)m17hd_white[i >> 2] >> (6u - 2u * (i & 3u));

		L[2 * i] = (int8_t)((y < 0) != ((wh & 2u) != 0) ? -s : s);
		L[2 * i + 1] = (int8_t)((wh & 1u) ? a - 32 : 32 - a);
	}
	return true;
}

// The coded bits of the branch from state 2 j with input 0. Both generators take the newest and the oldest bit, so
// the other three branches of the butterfly are this one or its complement
static uint32_t branch_bits(unsigned g)
{
	uint32_t v = 0;

	for (unsigned j = 0; j < 32; j++)
		v |= (uint32_t)parity7((2u * j) & g) << j;
	return v;
}

// Inlined in an image with one user; one copy for both where data uses it too
#if CONFIG_M17LINK_HD_DATA
__attribute__((noinline))
#endif
static int viterbi(uint32_t (*dec)[2], uint16_t tmp[2][64], const int8_t L[M17HD_PAY_BITS], unsigned info, unsigned keep, uint8_t *bits)
{
	const uint32_t c0 = branch_bits(G0), c1 = branch_bits(G1);
	const unsigned coded = 2u * info;
	unsigned acc = 0, k = 0, at = 0;
	uint16_t *m = tmp[0], *n = tmp[1];

	// State: the last six inputs, the newest on top. The start is state 0: six steps later every state has a path
	// from it, of cost 6 x 254 at most, so this start value keeps the others out for good
	for (unsigned s = 0; s < 64; s++)
		m[s] = 4096;
	m[0] = 0;
	for (unsigned t = 0; t < info; t++) {
		uint32_t cost[4];	// of the branch's two bits, by their value
		uint32_t d0 = 0, d1 = 0;
		int32_t l[2];

		for (unsigned i = 0; i < 2; i++) {
			acc += keep;
			if (acc >= coded) {
				acc -= coded;
				l[i] = L[at];
				at = m17hd_il_next(at, k++);
			} else {
				l[i] = 0;	// punctured
			}
		}
		cost[0] = (uint32_t)((l[0] < 0 ? -l[0] : 0) + (l[1] < 0 ? -l[1] : 0));
		cost[1] = (uint32_t)((l[0] < 0 ? -l[0] : 0) + (l[1] > 0 ? l[1] : 0));
		cost[2] = (uint32_t)((l[0] > 0 ? l[0] : 0) + (l[1] < 0 ? -l[1] : 0));
		cost[3] = (uint32_t)((l[0] > 0 ? l[0] : 0) + (l[1] > 0 ? l[1] : 0));
		for (unsigned j = 0; j < 32; j++) {
			unsigned c = ((c0 >> j) & 1u) << 1 | ((c1 >> j) & 1u);
			uint32_t a = cost[c], b = cost[c ^ 3u];
			uint32_t p = m[2 * j], q = m[2 * j + 1];
			uint32_t p0 = p + a, q0 = q + b, p1 = p + b, q1 = q + a;

			if (q0 < p0) {
				p0 = q0;
				d0 |= 1u << j;
			}
			if (q1 < p1) {
				p1 = q1;
				d1 |= 1u << j;
			}
			n[j] = (uint16_t)p0;
			n[j + 32] = (uint16_t)p1;
		}
		dec[t][0] = d0;
		dec[t][1] = d1;
		uint16_t *x = m;
		m = n;
		n = x;
	}
	unsigned s = 0;

	memset(bits, 0, (info + 7u) / 8u);
	for (unsigned t = info; t-- > 0;) {
		m17hd_put(bits, t, s >> 5);
		s = ((s << 1) & 63u) | ((dec[t][s >> 5] >> (s & 31u)) & 1u);
	}
	int errs = 0;
	unsigned reg = 0;

	acc = k = at = 0;
	for (unsigned t = 0; t < info; t++) {
		unsigned c = m17hd_conv(&reg, m17hd_bit(bits, t));

		for (unsigned i = 0; i < 2; i++) {
			acc += keep;
			if (acc < coded)
				continue;
			acc -= coded;
			errs += (L[at] < 0) != ((c >> (1u - i)) & 1u);
			at = m17hd_il_next(at, k++);
		}
	}
	return errs;
}

int m17hd_viterbi(m17hd_work_t *w, const int8_t L[M17HD_PAY_BITS], unsigned info, unsigned keep, uint8_t *bits)
{
	return viterbi(w->dec, w->m, L, info, keep, bits);
}

#if CONFIG_M17LINK_HD_DATA
int m17hd_data_viterbi(m17hd_data_work_t *w, const int8_t L[M17HD_PAY_BITS], unsigned info, uint8_t *bits)
{
	return viterbi(w->dec, w->m, L, info, M17HD_PAY_BITS, bits);
}
#endif

int m17hd_voice_decode(m17hd_work_t *w, const int8_t L[M17HD_PAY_BITS], uint16_t *sig, uint8_t imbe[2][M17HD_IMBE_BYTES])
{
	uint8_t b[23];
	int errs = m17hd_viterbi(w, L, 184, M17HD_VOICE_KEEP, b);
	unsigned at = 0;

	*sig = (uint16_t)(b[0] << 8 | b[1]);
	for (unsigned i = 0; i < 162; i++)
		m17hd_put(imbe[i >= 81], m17hd_imbe_order[i % 81], m17hd_bit(b, M17HD_SIG_BITS + i));
	for (unsigned k = 0; k < M17HD_VOICE_KEEP; k++)
		at = m17hd_il_next(at, k);
	for (unsigned i = 0; i < 14; i++) {
		m17hd_put(imbe[i >= 7], m17hd_imbe_order[81 + i % 7], L[at] < 0);
		at = m17hd_il_next(at, M17HD_VOICE_KEEP + i);
	}
	return errs;
}

#endif
