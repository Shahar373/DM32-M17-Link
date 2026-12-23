// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: HD frames built in memory (m17hd_frame.h)
#include "config.h"
#if CONFIG_M17LINK_HD_SELF	// the whole file
#include "m17hd_frame.h"

#include <string.h>

void m17hd_frame_coded(uint16_t sync, const uint8_t c[M17HD_PAY_BITS / 8], int8_t soft[M17HD_FRAME_SYMS])
{
	static const int8_t level[4] = { 32, 96, -32, -96 };

	for (unsigned i = 0; i < M17HD_SYNC_SYMS; i++)
		soft[i] = level[(sync >> (14u - 2u * i)) & 3u];
	for (unsigned i = 0; i < M17HD_PAY_BITS / 2u; i++)
		soft[M17HD_SYNC_SYMS + i] = level[(c[i >> 2] >> (6u - 2u * (i & 3u))) & 3u];
}

typedef struct { unsigned at, k; } place_t;

static void code(const uint8_t *bits, unsigned info, unsigned keep, uint8_t c[M17HD_PAY_BITS / 8], place_t *p)
{
	unsigned acc = 0, reg = 0;

	for (unsigned t = 0; t < info; t++) {
		unsigned v = m17hd_conv(&reg, m17hd_bit(bits, t));

		for (unsigned i = 0; i < 2; i++) {
			acc += keep;
			if (acc < 2u * info)
				continue;
			acc -= 2u * info;
			m17hd_put(c, p->at, (v >> (1u - i) & 1u) ^ m17hd_bit(m17hd_white, p->at));
			p->at = m17hd_il_next(p->at, p->k++);
		}
	}
}

void m17hd_frame_header(const uint8_t bits30[30], int8_t soft[M17HD_FRAME_SYMS])
{
	uint8_t b[31] = { 0 }, c[M17HD_PAY_BITS / 8] = { 0 };
	place_t p = { 0, 0 };

	memcpy(b, bits30, 30);
	code(b, M17HD_INFO_MAX, M17HD_PAY_BITS, c, &p);
	m17hd_frame_coded(M17HD_SYNC_HEADER, c, soft);
}

void m17hd_frame_voice(const uint8_t imbe[2][M17HD_IMBE_BYTES], uint16_t sig, int8_t soft[M17HD_FRAME_SYMS])
{
	uint8_t b[23] = { 0 }, c[M17HD_PAY_BITS / 8] = { 0 };
	place_t p = { 0, 0 };

	b[0] = (uint8_t)(sig >> 8);
	b[1] = (uint8_t)sig;
	for (unsigned i = 0; i < 162; i++)
		m17hd_put(b, M17HD_SIG_BITS + i, m17hd_bit(imbe[i / 81], m17hd_imbe_order[i % 81]));
	code(b, 184, M17HD_VOICE_KEEP, c, &p);
	for (unsigned i = 0; i < 14; i++) {
		m17hd_put(c, p.at, m17hd_bit(imbe[i / 7], m17hd_imbe_order[81 + i % 7]) ^ m17hd_bit(m17hd_white, p.at));
		p.at = m17hd_il_next(p.at, p.k++);
	}
	m17hd_frame_coded(M17HD_SYNC_VOICE, c, soft);
}
#endif
