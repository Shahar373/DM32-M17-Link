// SPDX-License-Identifier: MIT
// DM32-M17-Link research: one HD voice call being received (m17hd.h). Nothing is heard before the header or a complete
// late entry record has passed its CRC and named a version and a codec this build knows. Runs in the caller's task.
#include "config.h"
#if CONFIG_M17LINK_HD_RX	// the whole file
#include "m17hd.h"

#include <string.h>

#define POS_UNKNOWN	0xFFu
// The header's second copy starts one frame after the first; the clock's accuracy is the provider's (3 ms at worst)
#define COPY_US		40000
#define COPY_SLACK_US	3500

static void finish(m17hd_rx_t *rx, m17hd_end_t why)
{
	bool was = rx->in_call;

	rx->in_call = rx->open = rx->late = false;
	rx->rec_mask = 0;
	rx->next_pos = POS_UNKNOWN;
	rx->unknown = 0;
	rx->lvl = 0;
	if (was) {
		rx->stats.ends[why]++;
		if (rx->hooks != NULL && rx->hooks->end != NULL)
			rx->hooks->end(why, rx->ctx);
	}
}

static void begin(m17hd_rx_t *rx, const m17hd_id_t *id, bool late)
{
	rx->id = *id;
	rx->in_call = rx->open = true;
	rx->late = late;
	rx->stats.last_n = 0xFFFFu;
	if (late)
		rx->stats.late++;
	if (rx->hooks != NULL && rx->hooks->start != NULL)
		rx->hooks->start(&rx->id, late, rx->ctx);
}

static unsigned field(const uint8_t *b, unsigned at, unsigned n)
{
	unsigned v = 0;

	while (n--)
		v = v << 1 | m17hd_bit(b, at++);
	return v;
}

// L holds the frame. True: a CRC-valid header is in b
static bool header_decode(m17hd_rx_t *rx, const int8_t *L, uint8_t b[31])
{
	(void)m17hd_viterbi(&rx->work, L, M17HD_INFO_MAX, M17HD_PAY_BITS, b);
	return m17hd_crc16(b, M17HD_HEADER_BITS) == 0;
}

#if CONFIG_M17LINK_HD_DATA
static void data_end(m17hd_rx_t *rx, bool eot)
{
	if (!rx->data_open)
		return;
	rx->data_open = false;
	rx->lvl = 0;
	rx->data->end(eot, rx->data_ctx);
}

// A header that is no voice call's. b NULL: its CRC failed. True: this unit belongs to HD
static bool data_header(m17hd_rx_t *rx, const uint8_t *b)
{
	if (rx->data == NULL)
		return false;
	unsigned n = rx->data->header(b, rx->L, rx->data_ctx);

	if (b == NULL)
		return rx->data_open;	// the second copy of a header that is known: its burst goes on
	// Which of the two copies this is, nobody says: one unit more than the header promises
	rx->data_left = (uint8_t)(n + 1u);
	rx->data_open = true;
	return true;
}
#endif

static bool header(m17hd_rx_t *rx, uint32_t t_us)
{
	uint8_t b[(M17HD_INFO_MAX + 7) / 8];
	bool ok = header_decode(rx, rx->L, b);
	int32_t d = (int32_t)(t_us - rx->hdr_t);

	if (!ok && rx->hdr_have && d >= COPY_US - COPY_SLACK_US && d <= COPY_US + COPY_SLACK_US) {
		// The second copy: the likelihoods of both, halved so that they stay in range
		for (unsigned i = 0; i < M17HD_PAY_BITS; i++)
			rx->hdr_L[i] = (int8_t)((rx->hdr_L[i] + rx->L[i]) / 2);
		ok = header_decode(rx, rx->hdr_L, b);
		rx->hdr_have = false;
		if (ok)
			rx->stats.header_combined++;
	} else if (!ok) {
		memcpy(rx->hdr_L, rx->L, sizeof rx->hdr_L);
		rx->hdr_have = true;
		rx->hdr_t = t_us;
	}
	if (!ok) {
		rx->stats.header_fail++;
#if CONFIG_M17LINK_HD_DATA
		return data_header(rx, NULL);
#else
		return false;
#endif
	}
	rx->hdr_have = false;
	rx->stats.headers++;

	m17hd_id_t id;

	memcpy(id.dst, b, sizeof id.dst);
	memcpy(id.src, b + 6, sizeof id.src);
	id.codec = (uint8_t)field(b, 104, 4);
#if CONFIG_M17LINK_HD_DATA
	if (rx->data != NULL && field(b, 96, 4) == M17HD_VERSION && field(b, 100, 4) != M17HD_KIND_VOICE) {
		finish(rx, M17HD_END_IDENTITY);		// a voice call it interrupts
		return data_header(rx, b);
	}
	data_end(rx, false);		// a voice call after a burst whose end was missed
#endif
	if (field(b, 96, 4) != M17HD_VERSION || field(b, 100, 4) != M17HD_KIND_VOICE || id.codec != M17HD_CODEC_IMBE) {
		rx->stats.unsupported++;
		finish(rx, M17HD_END_IDENTITY);
		return false;
	}
	if (rx->in_call && memcmp(&rx->id, &id, sizeof id) == 0)
		return true;		// the second copy
	finish(rx, M17HD_END_IDENTITY);
	rx->next_pos = 0;
	begin(rx, &id, false);
	return true;
}

// A good frame's part of the late entry record
static void record(m17hd_rx_t *rx, unsigned pos, unsigned val)
{
	for (unsigned i = 0; i < 12; i++)
		m17hd_put(rx->rec, 12 * pos + i, (val >> (11 - i)) & 1u);
	rx->rec_mask |= (uint16_t)(1u << pos);
	if (rx->rec_mask != (1u << M17HD_RECORD_FRAMES) - 1u)
		return;
	rx->rec_mask = 0;
	if (m17hd_crc16(rx->rec, M17HD_RECORD_BITS) != 0) {
		rx->stats.record_fail++;
		return;
	}
	m17hd_id_t id;

	memcpy(id.dst, rx->rec, sizeof id.dst);
	memcpy(id.src, rx->rec + 6, sizeof id.src);
	id.codec = (uint8_t)field(rx->rec, 100, 4);
	if (field(rx->rec, 96, 4) != M17HD_VERSION || id.codec != M17HD_CODEC_IMBE) {
		rx->stats.unsupported++;
		if (rx->in_call)
			finish(rx, M17HD_END_IDENTITY);
		return;
	}
	if (rx->in_call && memcmp(&rx->id, &id, sizeof id) == 0)
		return;
	if (rx->in_call) {
		// Another station's call on the same frame clock: two calls, never one with a changed name
		int16_t lvl = rx->lvl, off = rx->off;
		uint8_t next = rx->next_pos;

		finish(rx, M17HD_END_IDENTITY);
		rx->lvl = lvl;
		rx->off = off;
		rx->next_pos = next;
	}
	begin(rx, &id, true);
}

static bool voice(m17hd_rx_t *rx, bool synced)
{
	uint8_t imbe[2][M17HD_IMBE_BYTES];
	uint16_t sig;
	int errs = m17hd_voice_decode(&rx->work, rx->L, &sig, imbe);
	bool good = errs <= M17HD_ERRS_MAX;
	unsigned pos = sig >> 12, val = sig & 0xFFFu;
	bool last = pos == M17HD_POS_LAST;

	if (good && pos >= M17HD_RECORD_FRAMES && !last)
		good = false;		// no such frame: the decoder's path was a guess after all
	if (!rx->open) {
		// A lock outside a call, on eight symbols alone: the code has to agree
		if (!good || !synced) {
			rx->stats.refused++;
			rx->lvl = 0;
			return false;
		}
		rx->open = true;
		rx->unknown = 0;
		rx->next_pos = POS_UNKNOWN;
		rx->rec_mask = 0;
	}
	if (good && !last) {
		if (rx->next_pos != POS_UNKNOWN && pos != rx->next_pos)
			rx->rec_mask = 0;	// not the frame that follows: the parts gathered may be another call's
		rx->next_pos = (uint8_t)pos;
	}
	if (rx->next_pos != POS_UNKNOWN)
		rx->next_pos = (uint8_t)(rx->next_pos + 1u == M17HD_RECORD_FRAMES ? 0 : rx->next_pos + 1u);
	if (good && !last)
		record(rx, pos, val);
	if (rx->in_call) {
		rx->stats.frames++;
		rx->stats.errs_sum += (uint32_t)errs;
		if ((uint32_t)errs > rx->stats.errs_peak)
			rx->stats.errs_peak = (uint32_t)errs;
		if (!good)
			rx->stats.bad++;
		if (rx->hooks != NULL && rx->hooks->voice != NULL)
			rx->hooks->voice(good ? (const uint8_t (*)[M17HD_IMBE_BYTES])imbe : NULL, rx->ctx);
		if (good && last) {
			rx->stats.last_n = val;
			finish(rx, M17HD_END_LAST);
		}
		return true;
	}
	rx->stats.muted++;
	if ((good && last) || ++rx->unknown > M17HD_MUTED_MAX) {
		finish(rx, M17HD_END_LOST);	// never named: nothing was heard of it
		return good && last;
	}
	return true;
}

// Eight symbols read as the end word, with one wrong at most
static bool end_word(const m17hd_rx_t *rx, const int8_t *soft)
{
	int32_t th = rx->lvl != 0 ? rx->lvl * 2 / 3 : 64 * 16;
	unsigned wrong = 0;

	for (unsigned i = 0; i < M17HD_SYNC_SYMS; i++) {
		int32_t v = soft[i] * 16 - rx->off;
		bool down = (M17HD_SYNC_EOT >> (15u - 2u * i)) & 1u;

		wrong += down ? v > -th : v < th;
	}
	return wrong <= 1;
}

void m17hd_rx_init(m17hd_rx_t *rx, const m17hd_hooks_t *hooks, void *ctx)
{
	memset(rx, 0, sizeof *rx);
	rx->hooks = hooks;
	rx->ctx = ctx;
	rx->next_pos = POS_UNKNOWN;
	rx->stats.last_n = 0xFFFFu;
}

bool m17hd_rx_unit(m17hd_rx_t *rx, uint16_t sync, const int8_t soft[M17HD_FRAME_SYMS], uint32_t t_us)
{
#if CONFIG_M17LINK_HD_DATA
	if (rx->data_open && sync != M17HD_SYNC_HEADER) {
		if (sync == M17HD_SYNC_EOT && end_word(rx, soft + M17HD_SYNC_SYMS)) {
			data_end(rx, true);
			return true;
		}
		if (sync != M17HD_SYNC_VOICE) {
			// A data frame is due, whatever its eight sync symbols look like: its own CRC decides
			bool ok = m17hd_llr(soft, sync == M17HD_SYNC_DATA ? sync : 0, &rx->lvl, &rx->off, rx->L);

			rx->data->frame(ok ? rx->L : NULL, rx->data_ctx);
			if (--rx->data_left == 0)
				data_end(rx, false);
			return true;
		}
		data_end(rx, false);
	}
	if (sync == M17HD_SYNC_DATA)
		return false;		// no header before it: nobody knows whose it is or how to decode it
#endif
	if (sync == M17HD_SYNC_EOT) {
		if (!rx->open || !end_word(rx, soft + M17HD_SYNC_SYMS))
			return false;
		finish(rx, M17HD_END_EOT);
		return true;
	}
	if (!m17hd_rx_open(rx))
		rx->lvl = 0;		// nothing known of this signal's level yet
	if (sync == M17HD_SYNC_HEADER)
		return m17hd_llr(soft, sync, &rx->lvl, &rx->off, rx->L) && header(rx, t_us);
	if (sync != 0 && sync != M17HD_SYNC_VOICE)
		return false;
	if (sync == 0) {
		if (!rx->open)
			return false;
		if (rx->in_call)
			rx->stats.missed++;
	}
	if (!m17hd_llr(soft, sync, &rx->lvl, &rx->off, rx->L))
		return false;
	return voice(rx, sync != 0);
}

#if CONFIG_M17LINK_HD_DATA
void m17hd_rx_set_data(m17hd_rx_t *rx, const m17hd_data_hooks_t *hooks, void *ctx)
{
	rx->data = hooks;
	rx->data_ctx = ctx;
}
#endif

void m17hd_rx_lost(m17hd_rx_t *rx)
{
#if CONFIG_M17LINK_HD_DATA
	data_end(rx, false);
#endif
	finish(rx, M17HD_END_LOST);
}

void m17hd_rx_reset(m17hd_rx_t *rx)
{
#if CONFIG_M17LINK_HD_DATA
	data_end(rx, false);
#endif
	finish(rx, M17HD_END_RESET);
	rx->hdr_have = false;
}

#endif
