// SPDX-License-Identifier: MIT
// HOST ONLY (hd_tx.h)
#include "hd_tx.h"

#include <string.h>

static void sync_word(unsigned w, uint8_t *s)
{
	for (int i = 0; i < 8; i++)
		s[i] = (w >> (14 - 2 * i)) & 3;
}

// x: 368 channel bits in air order, before whitening
static void to_syms(const uint8_t x[M17HD_PAY_BITS], uint8_t *s)
{
	for (unsigned i = 0; i < M17HD_PAY_BITS; i += 2)
		s[i / 2] = (uint8_t)((x[i] ^ m17hd_bit(m17hd_white, i)) << 1 | (x[i + 1] ^ m17hd_bit(m17hd_white, i + 1)));
}

static void code(const uint8_t *bits, unsigned info, unsigned keep, uint8_t x[M17HD_PAY_BITS], unsigned *at, unsigned *k)
{
	unsigned acc = 0, reg = 0;

	for (unsigned t = 0; t < info; t++) {
		unsigned c = m17hd_conv(&reg, m17hd_bit(bits, t));

		for (unsigned i = 0; i < 2; i++) {
			acc += keep;
			if (acc < 2 * info)
				continue;
			acc -= 2 * info;
			x[*at] = (c >> (1 - i)) & 1;
			*at = m17hd_il_next(*at, (*k)++);
		}
	}
}

static void put(uint8_t *b, unsigned at, unsigned n, unsigned v)
{
	for (unsigned i = 0; i < n; i++)
		m17hd_put(b, at + i, (v >> (n - 1 - i)) & 1);
}

void hd_tx_header(const uint8_t dst[6], const uint8_t src[6], unsigned version, unsigned kind, unsigned codec, unsigned flags,
		  unsigned session, const uint8_t meta[12], uint8_t syms[M17HD_FRAME_SYMS])
{
	uint8_t b[31] = { 0 }, x[M17HD_PAY_BITS];
	unsigned at = 0, k = 0;

	memcpy(b, dst, 6);
	memcpy(b + 6, src, 6);
	put(b, 96, 4, version);
	put(b, 100, 4, kind);
	put(b, 104, 4, codec);
	put(b, 108, 4, flags);
	put(b, 112, 16, session);
	memcpy(b + 16, meta, 12);
	put(b, 224, 16, m17hd_crc16(b, 224));
	code(b, M17HD_INFO_MAX, M17HD_PAY_BITS, x, &at, &k);
	sync_word(M17HD_SYNC_HEADER, syms);
	to_syms(x, syms + 8);
}

void hd_tx_record(const uint8_t dst[6], const uint8_t src[6], unsigned version, unsigned codec, uint8_t rec[15])
{
	memset(rec, 0, 15);
	memcpy(rec, dst, 6);
	memcpy(rec + 6, src, 6);
	put(rec, 96, 4, version);
	put(rec, 100, 4, codec);
	put(rec, 104, 16, m17hd_crc16(rec, 104));
}

void hd_tx_voice(const uint8_t imbe[2][M17HD_IMBE_BYTES], unsigned sig, uint8_t syms[M17HD_FRAME_SYMS])
{
	uint8_t b[23] = { 0 }, x[M17HD_PAY_BITS];
	unsigned at = 0, k = 0;

	put(b, 0, 16, sig);
	for (unsigned i = 0; i < 162; i++)
		m17hd_put(b, 16 + i, m17hd_bit(imbe[i / 81], m17hd_imbe_order[i % 81]));
	code(b, 184, M17HD_VOICE_KEEP, x, &at, &k);
	for (unsigned i = 0; i < 14; i++) {
		x[at] = m17hd_bit(imbe[i / 7], m17hd_imbe_order[81 + i % 7]);
		at = m17hd_il_next(at, k++);
	}
	sync_word(M17HD_SYNC_VOICE, syms);
	to_syms(x, syms + 8);
}

unsigned hd_tx_burst(const uint8_t dst[6], const uint8_t src[6], unsigned session, const uint8_t (*imbe)[M17HD_IMBE_BYTES],
		     unsigned pairs, uint8_t *syms, unsigned max)
{
	static const uint8_t none[12];
	uint8_t rec[15];
	unsigned n = 192, words = 6;
	unsigned total = 192 + 384 + 192 * pairs + 48;

	total += (144 - total % 144) % 144;
	if (total > max || pairs == 0)
		return 0;
	for (unsigned i = 0; i < 192; i++)
		syms[i] = (i & 1) ? 3 : 1;
	hd_tx_header(dst, src, M17HD_VERSION, M17HD_KIND_VOICE, M17HD_CODEC_IMBE, 0, session, none, syms + n);
	memcpy(syms + n + 192, syms + n, 192);
	n += 384;
	hd_tx_record(dst, src, M17HD_VERSION, M17HD_CODEC_IMBE, rec);
	for (unsigned f = 0; f < pairs; f++, n += 192) {
		unsigned pos = f % M17HD_RECORD_FRAMES, sig = M17HD_POS_LAST << 12 | (pairs & 4095);

		if (f + 1 < pairs) {
			sig = pos << 12;
			for (unsigned i = 0; i < 12; i++)
				sig |= (unsigned)m17hd_bit(rec, 12 * pos + i) << (11 - i);
		}
		hd_tx_voice(imbe + 2 * f, sig, syms + n);
	}
	for (; words > 0 || n < total; words -= words > 0) {
		uint8_t w[8];

		sync_word(M17HD_SYNC_EOT, w);
		for (unsigned i = 0; i < 8 && n < total; i++)
			syms[n++] = w[i];
	}
	return total;
}
