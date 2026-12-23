// SPDX-License-Identifier: MIT
// DM32-M17-Link research: the combined M17 + HD receive mode (m17hd_air.h)
#include "config.h"
#if CONFIG_M17LINK_HD_RX	// the whole file
#include "m17hd_air.h"

#include <stddef.h>

#include "../m17/m17_rx.h"
#include "../../hal/hal_radio.h"
#include "m17hd_voice.h"
#if CONFIG_M17LINK_HD_DATA
#include "m17hd_data.h"
#endif
#include "hal_time.h"

enum { ID_HD_HEADER = 8, ID_HD_VOICE = 9, ID_HD_EOT = 10, ID_HD_DATA = 11 };	// beside M17_SYNC_ID_*

static m17hd_session_t *hd;
static const int8_t *raw;	// the framer's soft values as they came in, the frame's first at 0
static bool took;		// the head hook gave this unit to HD: M17's frame hook must not see it
static m17hd_air_times_t times;

void m17hd_time_add(m17hd_time_t *t, uint32_t us)
{
	t->avg16 = t->n == 0 ? us * 16u : t->avg16 - t->avg16 / 16u + us;
	t->n++;
	if (us > t->max)
		t->max = us;
}

static uint16_t unit(m17_rx_t *m17, const air_frame_t *f, uint16_t sync)
{
	// The framer looks for a sync only where one is due while it follows a call, so an HD word there is the next
	// transmission: M17's call ends first
	if (sync != 0 && m17->in_call)
		m17_air_mode.rx_lost(m17);

	uint32_t t0 = hal_micros();
	bool ok = m17hd_rx_unit(&hd->rx, sync, raw, f->t_us);
	uint32_t us = hal_micros() - t0;

	if (sync != M17HD_SYNC_EOT)
		m17hd_time_add(sync == M17HD_SYNC_HEADER ? &times.header : &times.voice, us);
	times.late += us >= 10000u;
	took = ok;
	return ok ? M17HD_FRAME_SYMS : 0;
}

static uint16_t head(const air_frame_t *f, void *ctx)
{
	took = false;
	if (hd != NULL && f->nsyms == M17HD_FRAME_SYMS && f->offset == 0) {
		if (f->flags & AIR_FRAME_NO_SYNC) {
			if (m17hd_rx_open(&hd->rx))
				return unit(ctx, f, 0);
		} else if (f->sync_id >= ID_HD_HEADER) {
			return unit(ctx, f, f->sync_id == ID_HD_HEADER ? M17HD_SYNC_HEADER :
				    f->sync_id == ID_HD_VOICE ? M17HD_SYNC_VOICE :
#if CONFIG_M17LINK_HD_DATA
				    f->sync_id == ID_HD_DATA ? M17HD_SYNC_DATA :
#endif
				    M17HD_SYNC_EOT);
		} else if (m17hd_rx_open(&hd->rx)) {
			m17hd_rx_lost(&hd->rx);		// an M17 word where the HD call's next one was due
		}
	}
	return f->sync_id >= ID_HD_HEADER ? 0 : m17_air_mode.head(f, ctx);
}

static void rx_frame(const air_frame_t *f, void *ctx)
{
	if (!took)
		m17_air_mode.rx_frame(f, ctx);
}

static void rx_lost(void *ctx)
{
	if (hd != NULL)
		m17hd_rx_lost(&hd->rx);
	m17_air_mode.rx_lost(ctx);
}

// One missed 8-symbol sync, and some place in the 184 symbols behind it looks like one in about every third frame. An HD
// frame's 354 coded bits say better than eight symbols whether the call is still there. And while a standard M17 call is
// open, the three words that are not M17's must not take its frames: M17's own words count as they do without HD
static bool stray(void *ctx, uint8_t id, uint8_t misses)
{
	const m17_rx_t *m17 = ctx;

	if ((hd != NULL && m17hd_rx_open(&hd->rx)) || (m17->in_call && id >= ID_HD_HEADER))
		return misses > 2;
	return true;
}

#if CONFIG_M17_PACKET
static void rx_discontinuity(void *ctx, uint8_t flags)
{
	m17_air_mode.rx_discontinuity(ctx, flags);
}
#endif

// M17's profile with the HD words in the place of BERT's. The filter over the newest eight signs is made from the same
// words and allowances (m17_air.c has the scheme); every word here is all outer symbols
#define W_STREAM	0xFF, 0x5D
#define W_LSF		0x55, 0xF7
#define W_PACKET	0x75, 0xFF
#define W_EOT		0x55, 0x5D
#define W_HD_HEADER	0x57, 0xDF
#define W_HD_VOICE	0xF7, 0xF5
#define W_HD_EOT	0x7D, 0x55
#define W_HD_DATA	0xDF, 0xF7
#define SIGNS(hi, lo) \
	(((hi) & 0x80) | ((hi) & 0x20) << 1 | ((hi) & 0x08) << 2 | ((hi) & 0x02) << 3 \
	 | ((lo) & 0x80) >> 4 | ((lo) & 0x20) >> 3 | ((lo) & 0x08) >> 2 | ((lo) & 0x02) >> 1)
#define NEAR(x, hi, lo, errs)	(__builtin_popcount((x) ^ SIGNS(hi, lo)) <= (errs))
#define NEAR_W(x, word, errs)	NEAR(x, word, errs)
#define MASK7(x) \
	(NEAR_W(x, W_STREAM, 1) | NEAR_W(x, W_LSF, 2) << 1 | NEAR_W(x, W_PACKET, 1) << 2 | NEAR_W(x, W_EOT, 1) << 3 \
	 | NEAR_W(x, W_HD_HEADER, 1) << 4 | NEAR_W(x, W_HD_VOICE, 1) << 5 | NEAR_W(x, W_HD_EOT, 1) << 6)
#define MASK(x)		MASK7(x)
#define MASK4(x)	MASK(x), MASK((x) + 1), MASK((x) + 2), MASK((x) + 3)
#define MASK16(x)	MASK4(x), MASK4((x) + 4), MASK4((x) + 8), MASK4((x) + 12)
#define MASK64(x)	MASK16(x), MASK16((x) + 16), MASK16((x) + 32), MASK16((x) + 48)

static const uint8_t tail_masks[256] = { MASK64(0x00), MASK64(0x40), MASK64(0x80), MASK64(0xC0) };

const air_mode_t m17hd_air_mode = {
	.name = "M17+HD",
	.profile = {
		.sym_rate = 4800, .levels = 4, .shape = AIR_SHAPE_RRC, .shape_param = 50, .dev_outer_hz = 2400,
		.timing = AIR_TIMING_CONTINUOUS, .bw = RADIO_BW_12K5, .sync_every_syms = 0,
		.sync_any_syms = M17HD_FRAME_SYMS, .sync_period_syms = M17HD_FRAME_SYMS, .id = AIR_PROFILE_M17,
		.idle = 0x77, .nsyncs = 7,
		.sync = {
			{ .id = M17_SYNC_ID_STREAM, .nsyms = 8, .max_errs = 1, .syms = { W_STREAM } },
			{ .id = M17_SYNC_ID_LSF, .nsyms = 24, .max_errs = 2, .flags = AIR_SYNC_START_ONLY, .frame_at = 16,
			  .syms = { 0x77, 0x77, 0x77, 0x77, W_LSF } },
			{ .id = M17_SYNC_ID_PACKET, .nsyms = 8, .max_errs = 1, .syms = { W_PACKET } },
			{ .id = M17_SYNC_ID_EOT, .nsyms = 8, .max_errs = 1, .syms = { W_EOT } },
			{ .id = ID_HD_HEADER, .nsyms = 8, .max_errs = 1, .syms = { W_HD_HEADER } },
			{ .id = ID_HD_VOICE, .nsyms = 8, .max_errs = 1, .syms = { W_HD_VOICE } },
			{ .id = ID_HD_EOT, .nsyms = 8, .max_errs = 1, .syms = { W_HD_EOT } },
		},
	},
	.frame_syms = M17HD_FRAME_SYMS, .head_syms = M17HD_FRAME_SYMS,
	.lost_frames = 5,			// M17's: a fade of 200 ms ends an HD call too
	.head = head, .rx_frame = rx_frame, .rx_lost = rx_lost,
	.sync_tail_masks = tail_masks, .soft_raw = true, .stray = stray,
#if CONFIG_M17_PACKET
	.rx_discontinuity = rx_discontinuity,
#endif
};

#if CONFIG_M17LINK_HD_DATA
// The same mode with the HD DATA word, in the last place of the framer's table and of the masks' byte. A mode of its own:
// voice without data must not pay for a word it does not want
#undef MASK
#define MASK(x)		(MASK7(x) | NEAR_W(x, W_HD_DATA, 1) << 7)
_Static_assert(AIR_SYNCS_MAX == 8, "the tail masks are one byte a pattern bit");
static const uint8_t data_tail_masks[256] = { MASK64(0x00), MASK64(0x40), MASK64(0x80), MASK64(0xC0) };

const air_mode_t m17hd_data_air_mode = {
	.name = "M17+HD data",
	.profile = {
		.sym_rate = 4800, .levels = 4, .shape = AIR_SHAPE_RRC, .shape_param = 50, .dev_outer_hz = 2400,
		.timing = AIR_TIMING_CONTINUOUS, .bw = RADIO_BW_12K5, .sync_every_syms = 0,
		.sync_any_syms = M17HD_FRAME_SYMS, .sync_period_syms = M17HD_FRAME_SYMS, .id = AIR_PROFILE_M17,
		.idle = 0x77, .nsyncs = 8,
		.sync = {
			{ .id = M17_SYNC_ID_STREAM, .nsyms = 8, .max_errs = 1, .syms = { W_STREAM } },
			{ .id = M17_SYNC_ID_LSF, .nsyms = 24, .max_errs = 2, .flags = AIR_SYNC_START_ONLY, .frame_at = 16,
			  .syms = { 0x77, 0x77, 0x77, 0x77, W_LSF } },
			{ .id = M17_SYNC_ID_PACKET, .nsyms = 8, .max_errs = 1, .syms = { W_PACKET } },
			{ .id = M17_SYNC_ID_EOT, .nsyms = 8, .max_errs = 1, .syms = { W_EOT } },
			{ .id = ID_HD_HEADER, .nsyms = 8, .max_errs = 1, .syms = { W_HD_HEADER } },
			{ .id = ID_HD_VOICE, .nsyms = 8, .max_errs = 1, .syms = { W_HD_VOICE } },
			{ .id = ID_HD_EOT, .nsyms = 8, .max_errs = 1, .syms = { W_HD_EOT } },
			{ .id = ID_HD_DATA, .nsyms = 8, .max_errs = 1, .syms = { W_HD_DATA } },
		},
	},
	.frame_syms = M17HD_FRAME_SYMS, .head_syms = M17HD_FRAME_SYMS,
	.lost_frames = 5,			// M17's: a fade of 200 ms ends an HD call too
	.head = head, .rx_frame = rx_frame, .rx_lost = rx_lost,
	.sync_tail_masks = data_tail_masks, .soft_raw = true, .stray = stray,
#if CONFIG_M17_PACKET
	.rx_discontinuity = rx_discontinuity,
#endif
};
#endif

void m17hd_air_begin(m17hd_session_t *s, const int8_t *soft)
{
	raw = soft;
	took = false;
	m17hd_rx_init(&s->rx, m17hd_voice_hooks(), NULL);
	m17hd_voice_begin(s->q);
	hd = s;
}

#if CONFIG_M17LINK_HD_DATA
void m17hd_air_data(m17hd_session_t *s, m17hd_data_t *d) { m17hd_rx_set_data(&s->rx, &m17hd_data_hooks, d); }
#endif

// The provider is closed: no hook runs
void m17hd_air_end(void)
{
#if CONFIG_M17LINK_HD_DATA
	if (hd != NULL && hd->rx.data_open)
		m17hd_rx_reset(&hd->rx);	// its burst ends here: the object's parts wait for the next one
#endif
	hd = NULL;
	m17hd_voice_end();
}

#if CONFIG_M17LINK_HD_TX
void m17hd_air_tx_ended(void)
{
	if (hd != NULL && m17hd_rx_open(&hd->rx))
		m17hd_rx_lost(&hd->rx);
}
#endif

void m17hd_air_retuned(void)
{
	if (hd != NULL)
		m17hd_rx_reset(&hd->rx);
}

const m17hd_rx_t *m17hd_air_rx(void)
{
	return hd != NULL ? &hd->rx : NULL;
}

const m17hd_air_times_t *m17hd_air_times(void)
{
	return &times;
}
#endif
