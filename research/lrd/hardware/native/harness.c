// SPDX-License-Identifier: MIT
// HOST ONLY: RadioFoundry's soft modem, framer and M17 receiver, compiled unchanged from the pinned tree, driven from Python
// (tools/prodmodem.py). Nothing here goes into an image.
#include "config.h"

#include <string.h>

#include "air/air_framer.h"
#include "air/air_softmodem.h"
#include "air/air_syms.h"
#include "dsp/fxp.h"
#include "fec/conv.h"
#include "m17/m17.h"
#include "m17/m17_engine.h"
#include "m17/m17_rx.h"

uint32_t hal_micros(void) { return 0; }

static air_softmodem_t sm;
static air_framer_t fr;
static m17_rx_t rx;
static uint8_t hard[48];
static int8_t soft[192];

static bool never_start(void *c) { (void)c; return false; }
static uint32_t never_read(void *c) { (void)c; return 0; }

uint32_t h_state_bytes(void) { return sizeof sm; }

// Does the modem take a rate, on the DM-32UV's tap?
uint32_t h_fit(uint32_t rate, uint8_t levels, uint32_t lo, uint32_t hi)
{
	air_profile_t p = { .sym_rate = (uint16_t)rate, .levels = levels, .shape = AIR_SHAPE_NRZ, .dev_outer_hz = 1200 };
	hal_baseband_t bb = { .rx_rate_hz = 8000, .rx_channels = 1, .rx_lo_hz = (uint16_t)lo, .rx_hi_hz = (uint16_t)hi };

	bb.rx_start = (void *)never_start;
	bb.rx_read = (void *)never_read;
	return air_softmodem_rx_fit(&p, &bb);
}

// ── Any profile: every soft symbol the modem gives, and where it found the sync ──
static int8_t *o_soft;
static int o_n, o_max, o_syncs, o_first;
static void take(const air_chunk_t *c, void *ctx)
{
	(void)ctx;
	if (c->sync_at >= 0 && !o_syncs++)
		o_first = o_n + c->sync_at;
	for (int i = 0; i < c->nsyms && o_n < o_max; i++)
		o_soft[o_n++] = c->soft[i];
}

int h_soft(uint32_t rate, uint8_t levels, int shape, const uint8_t *sync, uint8_t nsync, const int16_t *x, int n, int8_t *out,
	   int max, int *syncs, int *first)
{
	static air_profile_t p;

	memset(&p, 0, sizeof p);
	p.sym_rate = (uint16_t)rate;
	p.levels = levels;
	p.shape = (air_shape_t)shape;
	p.shape_param = 50;
	p.dev_outer_hz = 2400;
	p.sync_any_syms = 4000;
	p.nsyncs = 1;
	p.sync[0].nsyms = nsync;
	memcpy(p.sync[0].syms, sync, (nsync + 3u) / 4u);
	o_soft = out;
	o_n = o_syncs = 0;
	o_first = -1;
	o_max = max;
	if (!air_softmodem_rx_open(&sm, &p, 8000, 0, 0, take, NULL))
		return -1;
	for (int i = 0; i + 256 <= n; i += 256)
		air_softmodem_rx(&sm, x + i, 256, (uint32_t)i * 125u);
	*syncs = o_syncs;
	*first = o_first;
	return o_n;
}

// ── M17 as the firmware receives it ──
typedef struct { int32_t locks, rejects, lsf, calls, packets, crc_fail, voice; } counts_t;
static counts_t ct;
static void on_start(const struct m17_rx *r, void *c) { (void)r; (void)c; ct.calls++; }
static void on_packet(const uint8_t *d, uint16_t n, void *c) { (void)d; (void)n; (void)c; ct.packets++; }
static void on_voice(const uint8_t v[16], uint16_t fn, void *c) { (void)v; (void)fn; (void)c; ct.voice++; }
static void to_framer(const air_chunk_t *c, void *ctx) { (void)ctx; air_framer_rx(&fr, c); }

void h_m17(const int16_t *x, int n, counts_t *out)
{
	static const m17_engine_hooks_t hooks = { .rx_start = on_start, .rx_packet = on_packet, .rx_voice = on_voice };

	memset(&ct, 0, sizeof ct);
	m17_rx_init(&rx, &hooks, NULL);
	air_framer_init(&fr, &m17_air_mode, &rx, hard, soft, 192);
	air_softmodem_rx_open(&sm, &m17_air_mode.profile, 8000, 0, 0, to_framer, NULL);
	for (int i = 0; i + 256 <= n; i += 256)
		air_softmodem_rx(&sm, x + i, 256, (uint32_t)i * 125u);
	ct.locks = fr.stats.locks;
	ct.rejects = fr.stats.rejects;
	ct.crc_fail = (int32_t)rx.pkt_stats.crc_fail;
	*out = ct;
}

// ── One packet frame, decoded as the firmware does (from sliced bits) and from the soft values it threw away ──
static uint8_t truth[25];
static int f_limit;
static int32_t f_seen, f_hard, f_soft;

static int soft_decode(uint8_t data[25])
{
	static m17_fec_work_t w;
	int8_t air[368], plain[368];
	uint8_t bits[27], fn, vb;
	bool last;
	int y = 0;

	for (int i = 0; i < 184; i++) {
		int v = (soft[8 + i] - fr.off) * AIR_SOFT_OUTER / fr.lvl, a = v < 0 ? -v : v, m = a - 2 * AIR_SOFT_OUTER / 3;

		// the dibit's first bit is the sign (1 below zero), its second the size (1 outer)
		air[2 * i] = (int8_t)fxp_clamp(-v, -f_limit, f_limit);
		air[2 * i + 1] = (int8_t)fxp_clamp(m, -f_limit, f_limit);
	}
	extern const uint8_t h_randomizer[46];
	for (int i = 0; i < 368; i++)
		if (h_randomizer[i >> 3] >> (7 - (i & 7)) & 1)
			air[i] = (int8_t)-air[i];
	for (int i = 0; i < 368; i++)
		plain[i] = air[m17_interleave_qpp((uint16_t)i)];
	for (int i = 0; i < 420; i++)
		w.soft[i] = i % 8 == 7 ? 0 : plain[y++];
	fec_conv_decode(&M17_CONV_CODE, w.soft, 210, w.dec, bits);
	m17_packet_unpack(bits, data, &fn, &last, &vb);
	return 0;
}

static uint16_t count_head(const air_frame_t *f, void *ctx)
{
	static m17_fec_work_t w;
	uint8_t d[25], fn, vb;
	bool last;

	(void)ctx;
	if (f->flags & AIR_FRAME_NO_SYNC || f->sync_id != M17_SYNC_ID_PACKET)
		return f->flags & AIR_FRAME_NO_SYNC ? M17_FRAME_SYMS : 0;
	f_seen++;
	m17_packet_decode(f->hard + 2, &w, d, &fn, &last, &vb);
	f_hard += !memcmp(d, truth, 25);
	soft_decode(d);
	f_soft += !memcmp(d, truth, 25);
	return M17_FRAME_SYMS;
}
static void no_frame(const air_frame_t *f, void *c) { (void)f; (void)c; }

void h_frames(const int16_t *x, int n, const uint8_t data[25], int limit, int32_t out[3])
{
	static air_mode_t mode;

	mode = m17_air_mode;
	mode.head = count_head;
	mode.rx_frame = no_frame;
	mode.rx_lost = NULL;
	mode.rx_discontinuity = NULL;
	memcpy(truth, data, 25);
	f_limit = limit;
	f_seen = f_hard = f_soft = 0;
	air_framer_init(&fr, &mode, NULL, hard, soft, 192);
	air_softmodem_rx_open(&sm, &mode.profile, 8000, 0, 0, to_framer, NULL);
	for (int i = 0; i + 256 <= n; i += 256)
		air_softmodem_rx(&sm, x + i, 256, (uint32_t)i * 125u);
	out[0] = f_seen;
	out[1] = f_hard;
	out[2] = f_soft;
}

void h_packet_payload(const uint8_t data[25], uint8_t out[46]) { m17_packet_encode(data, 0, false, 0, out); }

// A whole packet transmission's dibits, packed
int h_packet_tx(const uint8_t *data, int len, uint8_t *out, int max)
{
	static m17_engine_t e;
	m17_engine_cfg_t cfg = { .own = M17_ADDR_AB1CD, .dst = M17_ADDR_AB1CD, .tx_kind = M17_TX_PACKET };
	m17_engine_hooks_t hooks = { 0 };
	int n = 0;

	m17_engine_init(&e, &cfg, &hooks, NULL);
	if (!m17_engine_tx_start(&e, 5, data, (uint16_t)len))
		return -1;
	for (uint16_t g; n + 48 <= max && (g = m17_engine_tx_read(&e, out + n, 48)) != 0;)
		n += g;
	return n;
}

const uint8_t h_randomizer[46] = {	// M17's public randomizer sequence
	0xD6, 0xB5, 0xE2, 0x30, 0x82, 0xFF, 0x84, 0x62, 0xBA, 0x4E, 0x96, 0x90, 0xD8, 0x98, 0xDD, 0x5D,
	0x0C, 0xC8, 0x52, 0x43, 0x91, 0x1D, 0xF8, 0x6E, 0x68, 0x2F, 0x35, 0xDA, 0x14, 0xEA, 0xCD, 0x76,
	0x19, 0x8D, 0xD5, 0x80, 0xD1, 0x33, 0x87, 0x13, 0x57, 0x18, 0x2D, 0x29, 0x78, 0xC3,
};
