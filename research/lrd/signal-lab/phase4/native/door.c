// SPDX-License-Identifier: MIT
// HOST AND COUNTING ONLY, in no firmware: FP3.1's own receive chain as it stands in the radio (soft modem, framer, M17, HD voice's receiver, HD DATA with its decoder and
// objects) and beside it LRD behind phase 4's interface. The same file is built for this computer and, by the radio's compiler, for emulate.py. Replaced: the clock, the
// audio side (counted) and the message store of the M17 side (counted).
#include "config.h"
#include <string.h>
#include "air/air_framer.h"
#include "air/air_softmodem.h"
#include "m17/m17_rx.h"
#include "m17hd/m17hd_air.h"
#include "m17hd/m17hd_data.h"
#include "m17hd/m17hd_voice.h"
#include "lrd50.h"
#include "lrd_port.h"

static struct {
	air_softmodem_t sm;
	air_framer_t fr;
	m17_rx_t rx;
	uint8_t hard[(M17_FRAME_SYMS + 3) / 4];
	int8_t soft[M17_FRAME_SYMS];
	m17hd_session_t hd;
	m17hd_data_t data;
	uint32_t now, trace, hd_calls, packets, voice, m17_calls;
} s;

static uint32_t step, gone;            // tests of the time counters: how far the clock goes on at every look, and by now
uint32_t hal_micros(void) { return s.now + (gone += step); }
void door_clock(uint32_t us) { step = us; }
uint32_t hal_cycles(void) { return s.now; }
uint32_t hal_millis(void) { return s.now / 1000u; }

// What came out of the ordinary receiver, folded into one number: two runs are the same only if everything they reported was
static void note(uint32_t v) { s.trace = (s.trace ^ v) * 16777619u; }
static void note_n(const uint8_t *b, unsigned n) { while (n--) note(*b++); }

static void hd_start(const m17hd_id_t *id, bool late, void *c) { (void)c; s.hd_calls++; note(1u + late); note_n((const uint8_t *)id, sizeof *id); }
static void hd_voice(const uint8_t (*v)[M17HD_IMBE_BYTES], void *c) { (void)c; s.voice++; note(3); if (v) note_n(v[0], M17HD_IMBE_BYTES); }
static void hd_end(m17hd_end_t why, void *c) { (void)c; note(4u + (uint32_t)why * 16u); }
static const m17hd_hooks_t hooks = { .start = hd_start, .voice = hd_voice, .end = hd_end };
const m17hd_hooks_t *m17hd_voice_hooks(void) { return &hooks; }
void m17hd_voice_begin(m17hd_entry_t *q) { (void)q; }
void m17hd_voice_end(void) { }
static void m17_start(const struct m17_rx *r, void *c) { (void)c; s.m17_calls++; note(5); note_n(r->lsf, 30); }
static void m17_end(void *c) { (void)c; note(6); }
static void m17_lost(void *c) { (void)c; note(7); }
static void m17_packet(const uint8_t *d, uint16_t n, void *c) { (void)c; s.packets++; note(8); note_n(d, n); }
static void m17_voice(const uint8_t *v, uint16_t fn, int errs, bool lich, void *c) { (void)c; (void)lich; s.voice++; note((uint32_t)errs); note(fn); if (v) note_n(v, 16); }
static const m17_engine_hooks_t m17_hooks = { .rx_start = m17_start, .rx_end = m17_end, .rx_lost = m17_lost, .rx_packet = m17_packet, .rx_voice_fec = m17_voice };

// The tap to the computer and the message store: other tasks' business, counted here
#include "m17link/m17link_rf.h"
#include "m17l_rf_apps.h"
bool m17link_tap_wanted(void) { return true; }
void m17link_tap_lsf(const uint8_t lsf[30]) { note(9); note_n(lsf, 30); }
void m17link_tap_stream(uint8_t lich_cnt, const uint8_t c[5], uint16_t fn, const uint8_t p[16], int errs, bool bad) { (void)c; note(lich_cnt + 32u * bad); note(fn); note((uint32_t)errs); if (errs >= 0) note_n(p, 16); }
void m17link_tap_packet(const uint8_t lsf[30], const uint8_t *d, uint16_t n) { (void)lsf; note(10); note_n(d, n); }
void m17link_tap_end(void) { note(11); }
void m17l_rf_apps_rx_packet(const uint8_t lsf[30], const uint8_t *d, uint16_t n) { (void)lsf; (void)d; note(n); }
static void chunk(const air_chunk_t *c, void *ctx) { air_framer_rx(ctx, c); }

void door_open(uint32_t own, int lrd, uint32_t pair)
{
	memset(&s, 0, sizeof s);
	s.now = 1000000;
	m17_rx_init(&s.rx, &m17_hooks, NULL);
	m17hd_air_begin(&s.hd, s.soft);
	m17hd_data_open(&s.data);
	m17hd_data_station(&s.data, own);
	m17hd_air_data(&s.hd, &s.data);
	air_framer_init(&s.fr, &m17hd_data_air_mode, &s.rx, s.hard, s.soft, M17_FRAME_SYMS);
	air_softmodem_rx_open(&s.sm, &m17hd_data_air_mode.profile, 8000, 0, 0, chunk, &s.fr);
	lrd_port_peers(&pair, 1);
	lrd_port_on(lrd);
}

void door_modem(const int16_t *x, int gap)              // the ordinary modem's part of rx_samples()
{
	if (gap)
		air_softmodem_rx_reset(&s.sm);
	air_softmodem_rx(&s.sm, x, 256, s.now);
}

void door_lrd(const int16_t *x, int gap) { lrd_port_samples(x, 256, gap, s.now); }

void door_tick(uint32_t blocks) { s.now += 32000u * blocks; }

uint32_t door_get(int what)
{
	const m17hd_data_stats_t *d = m17hd_data_stats();
	static m17hd_mail_t m;
	switch (what) {
	case 0: return s.trace;
	case 1: return s.hd.rx.data_open;
	case 2: return d->delivered;
	case 3: return s.packets;
	case 4: return s.hd_calls;
	case 5: return s.voice;
	case 6: return d->frames;
	case 7: return m17hd_data_take(&m);             // empties the store as the UI task would
	case 8: return d->bursts;
	case 9: return s.hd.rx.stats.header_fail;
	case 10: return s.m17_calls;
	default: return 0;
	}
}

int door_take(lrd_port_msg_t *m) { return lrd_port_take(m); }
uint32_t door_stat(int i) { return i < 4 ? (&lrd_port_stats()->blocks)[i] : (&lrd_port_stats()->opened)[i - 4]; }
