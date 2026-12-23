// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: HD frames built in memory (m17hd_frame.h)
#include "config.h"
#if CONFIG_M17LINK_HD_SELF || CONFIG_M17LINK_HD_TX	// the whole file
#include "m17hd_frame.h"

#include <string.h>

#if CONFIG_M17LINK_HD_SELF
void m17hd_frame_coded(uint16_t sync, const uint8_t c[M17HD_PAY_BITS / 8], int8_t soft[M17HD_FRAME_SYMS])
{
	static const int8_t level[4] = { 32, 96, -32, -96 };

	for (unsigned i = 0; i < M17HD_SYNC_SYMS; i++)
		soft[i] = level[(sync >> (14u - 2u * i)) & 3u];
	for (unsigned i = 0; i < M17HD_PAY_BITS / 2u; i++)
		soft[M17HD_SYNC_SYMS + i] = level[(c[i >> 2] >> (6u - 2u * (i & 3u))) & 3u];
}
#endif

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

void m17hd_code_header(const uint8_t bits30[30], uint8_t c[M17HD_PAY_BITS / 8])
{
	uint8_t b[31] = { 0 };
	place_t p = { 0, 0 };

	memcpy(b, bits30, 30);
	memset(c, 0, M17HD_PAY_BITS / 8);
	code(b, M17HD_INFO_MAX, M17HD_PAY_BITS, c, &p);
}

void m17hd_code_voice(const uint8_t *const imbe[2], uint16_t sig, uint8_t c[M17HD_PAY_BITS / 8])
{
	uint8_t b[23] = { 0 };
	place_t p = { 0, 0 };

	memset(c, 0, M17HD_PAY_BITS / 8);
	b[0] = (uint8_t)(sig >> 8);
	b[1] = (uint8_t)sig;
	for (unsigned i = 0; i < 162; i++)
		m17hd_put(b, M17HD_SIG_BITS + i, m17hd_bit(imbe[i / 81], m17hd_imbe_order[i % 81]));
	code(b, 184, M17HD_VOICE_KEEP, c, &p);
	for (unsigned i = 0; i < 14; i++) {
		m17hd_put(c, p.at, m17hd_bit(imbe[i / 7], m17hd_imbe_order[81 + i % 7]) ^ m17hd_bit(m17hd_white, p.at));
		p.at = m17hd_il_next(p.at, p.k++);
	}
}

void m17hd_voice_header(uint8_t b[30], uint8_t rec[15], const uint8_t dst[6], const uint8_t src[6], uint16_t session)
{
	memset(b, 0, 30);
	memcpy(b, dst, 6);
	memcpy(b + 6, src, 6);
	b[12] = M17HD_VERSION << 4 | M17HD_KIND_VOICE;
	b[13] = M17HD_CODEC_IMBE << 4;
	b[14] = (uint8_t)(session >> 8);
	b[15] = (uint8_t)session;
	uint16_t c = m17hd_crc16(b, 224);

	b[28] = (uint8_t)(c >> 8);
	b[29] = (uint8_t)c;
	memcpy(rec, b, 12);
	rec[12] = M17HD_VERSION << 4 | M17HD_CODEC_IMBE;
	c = m17hd_crc16(rec, 104);
	rec[13] = (uint8_t)(c >> 8);
	rec[14] = (uint8_t)c;
}

uint16_t m17hd_voice_sig(const uint8_t rec[15], unsigned frame, bool last)
{
	unsigned pos = frame % M17HD_RECORD_FRAMES, sig = pos << 12;

	if (last)
		return (uint16_t)(M17HD_POS_LAST << 12 | ((frame + 1u) & 0xFFFu));
	for (unsigned k = 0; k < 12; k++)
		sig |= (unsigned)m17hd_bit(rec, 12u * pos + k) << (11u - k);
	return (uint16_t)sig;
}

#if CONFIG_M17LINK_HD_SELF
void m17hd_frame_header(const uint8_t bits30[30], int8_t soft[M17HD_FRAME_SYMS])
{
	uint8_t c[M17HD_PAY_BITS / 8];

	m17hd_code_header(bits30, c);
	m17hd_frame_coded(M17HD_SYNC_HEADER, c, soft);
}

void m17hd_frame_voice(const uint8_t imbe[2][M17HD_IMBE_BYTES], uint16_t sig, int8_t soft[M17HD_FRAME_SYMS])
{
	uint8_t c[M17HD_PAY_BITS / 8];

	m17hd_code_voice((const uint8_t *const[2]){ imbe[0], imbe[1] }, sig, c);
	m17hd_frame_coded(M17HD_SYNC_VOICE, c, soft);
}
#endif
#endif
