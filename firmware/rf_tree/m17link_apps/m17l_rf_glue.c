// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link applications bound to RadioFoundry (m17l_rf_apps.h). Firmware only; uiSim has its own fakes
// (tests/host/sim/m17l_apps_sim.c)
#include "config.h"

#if CONFIG_M17LINK_APPS
#include <stdio.h>
#include <string.h>
#include "m17l_rf_apps.h"
#if CONFIG_M17LINK_HD_DATA
#include "m17link/m17link_hd_ui.h"
#endif
#if CONFIG_M17LINK_HD_TX
#include "m17hd/m17hd_link.h"
#endif
#include "m17l_qsync.h"
#include "m17l_slot.h"
#include "FreeRTOS.h"
#include "task.h"
#include "hal_time.h"
#include "board.h"
#include "radio/radio.h"
#include "radio/radio_m17.h"
#include "m17/m17.h"
#include "m17/m17Voice.h"
#include "ui/ui_svc.h"
#include "ui/ui_screens.h"
#include "ui/ui_nav.h"	// ui_view(): the UI task's copy of the radio view (health reads it from the host task: a snapshot that can be one tick stale)
#include "m17link/m17link_rf.h"
#include "m17link/m17link_station.h"
#if CONFIG_M17LINK_TX_GUARD
#include "radio/m17link_tx_guard.h"
#endif
#if CONFIG_POSITION
#include "position/position.h"
#endif
#if CONFIG_TASK_STACKS
#include "app/task_stack.h"
#include "FreeRTOS.h"
#include "task.h"
#endif
#if CONFIG_WATCHDOG
#include "app/watchdog.h"
#endif
#ifndef RFOUNDRY_GIT
#define RFOUNDRY_GIT "unknown"
#endif

static m17l_apps_t app;
static volatile bool started;	// set once by the UI task after init; read by the receiver and audio tasks
static m17l_slot_t slot;	// our request in the radio core's message slot (shared with the host link)
static uint8_t last_why;	// m17l_why_t of the last refused send or failed result (Phase 12.2)

static uint64_t addr48(const uint8_t *a)
{
	uint64_t v = 0;
	for (unsigned i = 0; i < M17_ADDR_BYTES; i++)
		v = (v << 8) | a[i];
	return v;
}

// ---- radio ops (UI task) ----
// The station address the engine transmits with (m17link_station.h): not radio_m17_settings(), whose callsign is only
// the session override and stays empty when the operator set the callsign in Settings
static uint64_t g_own(void *ctx)
{
	(void)ctx;
	return m17link_own_station(ui_view()->ch.mode, NULL, NULL);
}

static uint32_t g_now(void *ctx) { (void)ctx; return hal_millis(); }

// The channel a transmission would use now: the radio core's selection (a new number for every channel, zone, VFO
// frequency or codeplug change, also when the radio comes back to the same channel) and the CAN. 0: no M17 channel
static uint32_t g_context(void *ctx)
{
	(void)ctx;
	const radio_m17_selected_t *s = &ui_view()->m17_selected;
	return s->generation == 0 ? 0 : (s->generation << 4) | (s->can & 15u);
}

// The start of the message ids after a power-up, taken at the first message: when that is depends on people and on
// other stations, so the microseconds and the cycle counter then differ from one start to the next. Not a secret, only
// a number that does not repeat; nothing is written to the flash for it
static uint16_t g_seed(void *ctx)
{
	(void)ctx;
	uint32_t x = hal_micros() ^ (hal_cycles() * 2654435761u) ^ ((uint32_t)ui_view()->battery_mv << 16);
	x ^= x >> 15;
	x *= 0x2C1B3C6Du;
	x ^= x >> 13;
	return (uint16_t)(x ^ (x >> 16));
}

#if CONFIG_M17LINK_HD_TX
// ---- HD DATA's own transfers and answers (m17hd_link.h) ----
static uint32_t hd_seen;		// token << 3 | state last told to the messenger
static bool hd_receipts;		// the operator's own choice for HD DATA. Off at every start

bool m17l_rf_hd_receipts(void) { return hd_receipts; }
void m17l_rf_hd_receipts_set(bool on) { hd_receipts = on; }

// The end of a message's repeats (m17l_msgr_stop): what the radio core still has of it goes too
void m17l_rf_msg_stop(uint32_t local, uint8_t why)
{
	uint32_t tok = m17l_msgr_stop(&app.msgr, local, why);

	if (tok != 0 && slot.serial != 0 && tok == m17l_slot_token(slot.serial))
		radio_m17_hd_tx_cancel(slot.serial);
	app.dirty = true;
	ui_dirty();
}

static m17hd_link_in_t hd_in(void)
{
	const radio_view_t *v = ui_view();
	radio_m17_hd_t h;

	radio_m17_hd_get(&h);
	return (m17hd_link_in_t){
		.own = g_own(NULL), .generation = v->m17_selected.generation, .on = h.running == RADIO_M17_HD_DATA,
		.free = slot.serial == 0 && v->state == RS_IDLE && (v->m17.flags & RADIO_M17_RX) == 0,
		.answer = hd_receipts && !m17link_hd_host_answers(),
	};
}

static uint32_t hd_send(uint64_t dst, const uint8_t *obj, size_t n)
{
	m17hd_link_in_t in = hd_in();

	last_why = !in.on ? M17L_WHY_MODE : in.own == 0 ? M17L_WHY_IDENTITY : M17L_WHY_NONE;
	if (last_why != M17L_WHY_NONE)
		return 0;
	last_why = m17hd_link_busy() ? M17L_WHY_SLOT_BUSY : M17L_WHY_DESTINATION;
	// the session is the object's own number: sent again by the operator it is the same transfer for the receiver
	return m17hd_link_send(&in, dst, obj, (unsigned)n, (uint16_t)(obj[4] << 8 | obj[5]));
}
#endif

static uint32_t g_send(void *ctx, uint64_t dst, uint8_t type, const uint8_t *data, size_t len)
{
	(void)ctx;
#if CONFIG_M17LINK_HD_TX
	if (type == M17L_SEND_HD_OBJECT)
		return hd_send(dst, data, len);
#endif
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	uint32_t gen = ui_view()->m17_selected.generation;
	uint64_t serial;
	if (gen == 0) {
		last_why = M17L_WHY_MODE;	// no M17 channel selected
		return 0;
	}
	if (slot.serial != 0
#if CONFIG_M17LINK_HD_TX
	    || m17hd_link_busy()	// a transfer: its answer is due on this channel
#endif
	    ) {
		last_why = M17L_WHY_SLOT_BUSY;	// the radio core has one message slot: one request at a time
		return 0;
	}
	if (type == 0x05) {
		if (len < 2 || data[len - 1] != 0) {
			last_why = M17L_WHY_REFUSED;
			return 0;
		}
	}
	// read only when the request is not taken (validation or the request queue); set before the call, so nothing
	// stays live across it (the UI task's stack, Phase 12.2)
	last_why = M17L_WHY_PREPARE;
	if (type == 0x05)
		serial = radio_req_m17_msg_send(gen, dst, (const char *)data, len - 1);
	else
		serial = radio_req_m17_packet_send(gen, dst, type, data, len);
	return m17l_slot_taken(&slot, serial, hal_millis());
#else
	(void)dst; (void)type; (void)data; (void)len;
	return 0;
#endif
}

#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
// The radio core's reason (radio_m17_msg_tx_reason_t) as the messenger's (m17l_why_t). Where one radio reason covers
// several causes, the binding looks at what it can see now: the TX inhibit setting for GUARD, its own station address
// for ADDRESS. Nothing is guessed beyond that
static uint8_t why_of(uint8_t reason)
{
	switch (reason) {
	case RADIO_M17_MSG_TX_SENT: return M17L_WHY_NONE;
	case RADIO_M17_MSG_TX_BUSY: return M17L_WHY_BUSY;
	case RADIO_M17_MSG_TX_CONTEXT: return M17L_WHY_CONFIG;
	case RADIO_M17_MSG_TX_GUARD:	// the same rule the M17Link screen shows (m17link_rf.c)
		return m17link_tx_inhibited(ui_view()->ch.rx_only) ? M17L_WHY_INHIBIT : M17L_WHY_NOT_NOW;
	case RADIO_M17_MSG_TX_ADDRESS: return g_own(NULL) == 0 ? M17L_WHY_IDENTITY : M17L_WHY_DESTINATION;
	case RADIO_M17_MSG_TX_FIT: return M17L_WHY_MODE;
	case RADIO_M17_MSG_TX_REFUSED: return M17L_WHY_PREPARE;
	case RADIO_M17_MSG_TX_FAILED: return M17L_WHY_TX_FAILED;
	case RADIO_M17_MSG_TX_TIMEOUT: return M17L_WHY_TIMEOUT;
#if CONFIG_M17LINK_HD_TX
	case RADIO_M17_MSG_TX_ABORTED: return M17L_WHY_STOPPED;
#endif
	default: return M17L_WHY_REFUSED;
	}
}
#if CONFIG_M17LINK_HD_TX
static uint8_t hd_why(uint8_t reason)
{
	return reason == RADIO_M17_MSG_TX_PTT ? M17L_WHY_NOT_NOW : why_of(reason);
}
#endif
#endif

#if CONFIG_M17LINK_HD_TX
static __attribute__((noinline)) void hd_poll(void)
{
	static const uint8_t states[] = { 0, 0, M17L_MSG_AWAITING, M17L_MSG_DELIVERED, M17L_MSG_UNKNOWN, M17L_MSG_REJECTED,
					  M17L_MSG_FAILED, M17L_MSG_UNKNOWN };
	m17hd_link_in_t in = hd_in();
	m17hd_link_view_t v;

	static uint32_t aborts;
	static bool inhibited;
	bool inhibit = m17link_tx_inhibited(ui_view()->ch.rx_only);

	if (inhibit && !inhibited)
		m17l_rf_msg_stop(0, M17L_WHY_INHIBIT);
	inhibited = inhibit;
	if (m17link_host_aborts() != aborts) {
		aborts = m17link_host_aborts();
		m17l_rf_msg_stop(0, M17L_WHY_STOPPED);
	}
	in.inhibit = m17hd_link_busy() && inhibit;

	m17hd_link_poll(&in);
	m17hd_link_view(&v);
	if (hd_seen == (v.token << 3 | v.state))
		return;
	hd_seen = v.token << 3 | v.state;
	if (states[v.state] != 0) {
		m17l_msgr_hd_state(&app.msgr, v.token, states[v.state], v.state == M17HD_LINK_NOT_SENT ? hd_why(v.why) : 0);
		app.dirty = true;
	}
	ui_dirty();
}

// The operator's own request on the HD menu: one report, now, to the station chosen for telemetry
m17l_hd_report_t m17l_rf_hd_report(uint8_t kind, bool ask, uint64_t *to)
{
	static uint8_t obj[M17L_HD_ENVELOPE + 16u];
	uint64_t dst = m17l_rcfg_dst(&m17l_apps_rc23_dry(&app)->pol.cfg);
	size_t n;

	*to = dst;
	if (dst == 0 || dst >= M17_ADDR_HASH_BASE)
		return M17L_HD_REPORT_NO_STATION;
	if (ask)
		return M17L_HD_REPORT_OK;
	n = m17l_apps_hd_report(&app, kind, obj);
	if (n == 0)
		return M17L_HD_REPORT_NO_DATA;
	if (m17link_tx_inhibited(ui_view()->ch.rx_only))
		return M17L_HD_REPORT_INHIBIT;
	return hd_send(dst, obj, n) != 0 ? M17L_HD_REPORT_OK : last_why == M17L_WHY_MODE ? M17L_HD_REPORT_MODE : M17L_HD_REPORT_BUSY;
}
#endif

static uint8_t g_why(void *ctx)
{
	(void)ctx;
	return last_why;
}

static bool g_result(void *ctx, uint32_t *token, bool *sent)
{
	(void)ctx;
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	radio_m17_msg_tx_result_t r;
	if (slot.serial == 0)
		return false;
	bool ours = radio_get_m17_msg_tx_result_of(slot.serial, &r);
	m17l_slot_ev_t ev = m17l_slot_look(&slot, ours, r.serial, hal_millis(), token);
	if (ev == M17L_SLOT_WAIT)
		return false;
	*sent = ev == M17L_SLOT_DONE && r.reason == RADIO_M17_MSG_TX_SENT;
	last_why = ev == M17L_SLOT_DONE ? why_of(r.reason) : M17L_WHY_NO_RESULT;
	return true;
#else
	(void)token; (void)sent;
	return false;
#endif
}

static bool g_location(void *ctx, m17l_vd_location_t *out)
{
	(void)ctx;
#if CONFIG_POSITION
	// Phase 16: only a live fix is shared. position_report() names the source (position_now() does not): a typed-in
	// fixed position (POSITION_SRC_FIXED) is never sent, because the VD location body (v1) cannot say it is not GPS,
	// and a receiver would show it as a GPS position. GPS and host NMEA fixes count only while fresh
	// (POSITION_STALE_MS, upstream). The ambiguity setting is applied as before (the same report() path)
	position_fix_t f;
	uint32_t err;
	uint8_t src = position_report(&f, &err, hal_millis());
	if (src != POSITION_SRC_GPS && src != POSITION_SRC_HOST)
		return false;
	out->lat_e7 = f.lat;
	out->lon_e7 = f.lon;
	out->alt_m = 0;
	out->flags = 0;
	return true;
#else
	(void)out;
	return false;
#endif
}

#if CONFIG_M17LINK_POSREP
// Automatic position reports (post-RC1, m17l_apps.h). Only the radio's own GPS counts as a receiver fix: a typed-in
// (fixed) position, one from a host's NMEA or from DMR is never sent by itself. The fix time is when the position
// service last updated it (position_fix_t.ms, hal_millis), so m17l_posrep can refuse a stale one (10 s), well inside
// the service's own limit (POSITION_STALE_MS)
static bool p_fix(void *ctx, m17l_posrep_fix_t *out)
{
	(void)ctx;
#if CONFIG_POSITION
	position_fix_t f;
	uint32_t err;
	uint8_t src = position_report(&f, &err, hal_millis());
	if (src == POSITION_SRC_NONE)
		return false;
	out->valid = true;
	out->from_receiver = src == POSITION_SRC_GPS;
	out->fix_ms = f.ms;
	out->lat_e7 = f.lat;
	out->lon_e7 = f.lon;
	out->acc_m = M17L_POSREP_ACC_UNKNOWN;
	{
		// The receiver's horizontal dilution of precision (x10) is the only accuracy figure the radio has: about
		// 5 m of error per unit of HDOP for a consumer receiver. Unknown (no GPS data) passes the filter
		position_gps_t g;
		if (src == POSITION_SRC_GPS && position_gps(&g, hal_millis()) && g.hdop10 != 0 && g.hdop10 != 0xFFFFu)
			out->acc_m = (uint16_t)((uint32_t)g.hdop10 * 5u / 10u);
	}
	return true;
#else
	(void)out;
	return false;
#endif
}

// A first look before the report is built: an M17 channel with a station address, the receiver quiet (no carrier, no
// M17 stream), no transmission, scan, hotspot or TX inhibit, and the radio core's one packet slot free. The radio core
// still makes every one of its own checks when the packet is sent (busy channel, band, TX guard, time-out)
static bool p_tx_ok(void *ctx)
{
	(void)ctx;
	const radio_view_t *v = ui_view();
	return v->ch.mode == RADIO_MODE_M17 && v->state == RS_IDLE && (v->m17.flags & RADIO_M17_RX) == 0 &&
		   !v->ch.rx_only && v->scan == 0 && !v->hotspot && !m17link_tx_inhibited(v->ch.rx_only) &&
		   slot.serial == 0 && g_own(NULL) != 0
#if CONFIG_M17LINK_HD_TX
		   && !m17hd_link_busy()
#endif
		   ;
}

// The radio's battery: at or under 20 % reports go out half as often, at or under 10 % only the operator's own
// request sends one. 0 % means "not known"
#define POSREP_LOW_PCT 20u
#define POSREP_CRIT_PCT 10u
static uint8_t p_battery(void *ctx)
{
	(void)ctx;
	uint8_t pct = ui_view()->battery_pct;
	if (pct == 0)
		return M17L_POSREP_BAT_OK;
	return pct <= POSREP_CRIT_PCT ? M17L_POSREP_BAT_CRITICAL : pct <= POSREP_LOW_PCT ? M17L_POSREP_BAT_LOW : M17L_POSREP_BAT_OK;
}
#endif

#if CONFIG_M17LINK_RC23
// RC2.3 Phase B (docs/rc2-3/PHASE_B.md section 1): the raw values for the dry-run policy and the DT1 adapter, copied
// from the services that exist already; read only, no polling of hardware. The UI task, once a second, on a frame of
// its own (m17l_apps.c rc23_tick calls it)
static __attribute__((noinline)) void rc23_inputs(void *ctx, m17l_rsrc_pos_t *pos, m17l_rsrc_dev_t *dev, bool *radio_free)
{
	(void)ctx;
	uint32_t now = hal_millis();
	pos->alt_m = M17L_RSRC_ALT_NONE;
	pos->speed_kmh = pos->course_deg = pos->hdop10 = M17L_RSRC_U16_NONE;
#if CONFIG_POSITION
	{
		position_fix_t f;
		uint32_t err;
		uint8_t src = position_report(&f, &err, now);
		if (src != POSITION_SRC_NONE) {
			pos->have = true;
			pos->receiver = src == POSITION_SRC_GPS;	// typed-in, host NMEA: never a fix of ours
			pos->lat_e7 = f.lat;
			pos->lon_e7 = f.lon;
			pos->alt_m = f.alt_m;
			pos->speed_kmh = f.speed_kmh;
			pos->course_deg = f.course;
			pos->fix_ms = f.ms;
		}
	}
#if CONFIG_GPS
	{
		position_gps_t g;
		if (position_gps(&g, now)) {
			pos->gps_on = true;
			pos->sats = g.sats;
			pos->hdop10 = g.hdop10;
			pos->gsa_mode = g.mode;
		}
	}
#endif
#endif
	const radio_view_t *v = ui_view();
	dev->bat_mv = v->battery_mv;
	dev->bat_pct = v->battery_pct;
	dev->power_idx = v->power;
	dev->power_count = board.power_count;
	dev->rssi_last = M17L_RSRC_RSSI_NONE;
	const m17l_lq_t *q = m17l_rf_lq();
	m17l_lq_station_t s;
	if (dev->peer != 0u && q != NULL && m17l_lq_station(q, dev->peer, &s)) {
		dev->lq_have = true;
		dev->rssi_last = s.last.rssi_last;
		dev->heard_ms = s.heard_ms;
	}
	*radio_free = p_tx_ok(NULL);
}
#if CONFIG_M17LINK_RC23_TX
// RC2.3 Phase C2: may this radio send reports on this channel at all (the lasting part of p_tx_ok: an M17 channel that
// is not receive-only, no TX inhibit, an own address)? Whether it is free this second is p_tx_ok, via rc23_inputs.
// Every report still goes through radio_req_m17_packet_send and the radio core's own TX guard, CSMA and slot checks
static bool rc23_tx_able(void *ctx)
{
	(void)ctx;
	const radio_view_t *v = ui_view();
	return v->ch.mode == RADIO_MODE_M17 && !v->ch.rx_only && !m17link_tx_inhibited(v->ch.rx_only) && g_own(NULL) != 0;
}
#endif
#endif

static bool g_battery(void *ctx, m17l_vd_battery_t *out)
{
	(void)ctx;
	const radio_view_t *v = ui_view();
	if (v->battery_mv == 0)
		return false;
	out->mv = v->battery_mv;
	out->percent = v->battery_pct != 0 && v->battery_pct <= 100 ? v->battery_pct : 255;
	out->charging = 0;
	return true;
}

#if CONFIG_M17LINK_RELIABLE
static bool g_host_gateway(void *ctx)
{
	(void)ctx;
	return m17link_host_gateway();
}
#if M17L_RCPT_OWNER
// A computer owns the receipts now: ours that still waits for a free channel ends. One on the air is finished
static void g_withdraw(void *ctx, uint32_t token)
{
	(void)ctx;
	if (slot.serial != 0 && token == m17l_slot_token(slot.serial) && !radio_m17_hd_tx_started(slot.serial))
		radio_m17_hd_tx_cancel(slot.serial);
}
#endif
#endif

static bool g_voice_tx(void *ctx)
{
	(void)ctx;
	const radio_view_t *v = ui_view();
	return v->state == RS_TX && !v->tx_auto && v->ch.mode == RADIO_MODE_M17 && m17VoiceTx1600Setting()
#if CONFIG_M17LINK_HD_TX
		&& !radio_m17_hd_ptt()
#endif
		;
}

static int16_t g_rssi(void *ctx)
{
	(void)ctx;
	int16_t r = ui_view()->rssi_dbm;
	return r != 0 ? r : (int16_t)M17L_LT_NO_RSSI;
}

#if CONFIG_M17LINK_SCOPE
// The scope steps the VFO through the radio core's own request (the VFO scan's path): the radio core keeps its
// checks, refuses while transmitting, and the receiver's RSSI comes from the view
static bool s_tune(void *ctx, uint32_t hz)
{
	(void)ctx;
	if (!ui_view()->vfo || !board_in_band(hz, false))
		return false;
	radio_req_vfo_set(hz);
	return true;
}

static bool s_rssi(void *ctx, int16_t *dbm)
{
	(void)ctx;
	const radio_view_t *v = ui_view();
	if (v->rssi_dbm == 0)
		return false;
	*dbm = v->rssi_dbm;
	return true;
}

static bool s_band(void *ctx, uint32_t hz) { (void)ctx; return board_in_band(hz, false); }
static uint32_t s_current(void *ctx) { (void)ctx; return ui_view()->ch.rx_hz; }

// Off at every power-on unless the image is built with CONFIG_M17LINK_SCOPE_ON=1: an experimental feature until it is
// validated on the radio. Only the operator's key on the scope screen turns it on; nothing from a host link can
static bool scope_on = CONFIG_M17LINK_SCOPE_ON != 0;

bool m17l_rf_scope_enabled(void) { return scope_on; }

void m17l_rf_scope_enable(bool on) { scope_on = on; }

uint8_t m17l_rf_scope_why(void)
{
	if (!scope_on)
		return 7;
	const radio_view_t *v = ui_view();
	if (v->state == RS_TX || v->state == RS_TX_DENIED)
		return 1;
	if (v->state == RS_RX)
		return 2;
	if (!v->vfo)
		return 3;
	if (v->scan != 0)
		return 4;
	if (v->hotspot)
		return 5;
	return 0;
}

void m17l_rf_scope_tune(uint32_t hz)
{
	if (m17l_rf_scope_why() == 0 && board_in_band(hz, false))
		radio_req_vfo_set(hz);
}

static bool s_busy(void *ctx) { (void)ctx; const radio_view_t *v = ui_view(); return !scope_on || v->state == RS_TX || v->state == RS_TX_DENIED || v->scan != 0 || !v->vfo; }
#else
bool m17l_rf_scope_enabled(void) { return false; }
void m17l_rf_scope_enable(bool on) { (void)on; }
uint8_t m17l_rf_scope_why(void) { return 6; }
void m17l_rf_scope_tune(uint32_t hz) { (void)hz; }
#endif

// ---- the real-time paths ----
// M17 provider task: a 1600 voice+data frame's data half (NULL: lost). A bounded copy into the ring
static void rx_data(const uint8_t lsf[30], const uint8_t *data8)
{
	if (!started)
		return;
	m17l_apps_rx_slot(&app, addr48(lsf + 6), addr48(lsf), data8);
}

void m17l_rf_apps_rx_packet(const uint8_t lsf[30], const uint8_t *td, uint16_t len)
{
	if (!started || len < 1)
		return;
	m17l_apps_rx_packet(&app, addr48(lsf + 6), addr48(lsf), td[0], td + 1, (size_t)len - 1u);
}

// ---- link quality: the M17 receiver's task writes, any task reads (m17l_lq.h: a sequence count, no lock) ----
static m17l_lq_t lq;
static volatile bool lq_ready;

static m17l_lq_t *lq_w(void)
{
	if (!lq_ready) {
		m17l_lq_init(&lq);
		__asm__ volatile("" ::: "memory");
		lq_ready = true;
	}
	return &lq;
}

static int16_t lq_rssi(void)
{
	int16_t r = ui_view()->rssi_dbm;	// the radio view's: 0 = none reported
	return r != 0 ? r : (int16_t)M17L_LQ_RSSI_NONE;
}

void m17l_rf_lq_lsf(const uint8_t lsf[30]) { m17l_lq_lsf(lq_w(), addr48(lsf + 6), hal_millis()); }
void m17l_rf_lq_frame(uint16_t fn_raw, int errs, bool lich_bad)
{
	m17l_lq_frame(lq_w(), fn_raw, errs, lich_bad, lq_rssi(), hal_millis());
}
void m17l_rf_lq_packet(const uint8_t lsf[30]) { m17l_lq_packet(lq_w(), addr48(lsf + 6), lq_rssi(), hal_millis()); }
void m17l_rf_lq_end(void) { m17l_lq_end(lq_w(), hal_millis()); }
const m17l_lq_t *m17l_rf_lq(void) { return lq_ready ? &lq : NULL; }

#if defined(CONFIG_M17LINK_LINKQ) && CONFIG_M17LINK_LINKQ
// Session 3's link quality screens (overlay 0205, ui_svc.h): this radio's measurements of one station, each value
// with its flag; it replaces the weak stub that reports nothing. bits counts the coded bits the decoder saw (272 per
// decoded frame), so bits_corrected / bits is the corrected-bit ratio, not a BER. frames_lost is the frame-number gaps
bool ui_svc_m17_linkq(uint64_t addr, ui_linkq_t *out)
{
	m17l_lq_station_t s;
	const m17l_lq_t *q = m17l_rf_lq();
	memset(out, 0, sizeof *out);
	if (q == NULL || !m17l_lq_station(q, addr, &s))
		return false;
	const m17l_lq_tx_t *t = &s.last;
	if (t->rssi_last != M17L_LQ_RSSI_NONE) {
		out->rssi_dbm = t->rssi_last;
		out->valid |= UI_LQ_RSSI;
	}
	if (s.rssi_avg != M17L_LQ_RSSI_NONE) {
		out->rssi_avg_dbm = s.rssi_avg;
		out->valid |= UI_LQ_RSSI_AVG;
	}
	uint32_t good = (uint32_t)t->frames - t->frames_bad;
	if (good != 0) {
		out->bits = good * M17L_LQ_CODED_BITS;
		out->bits_corrected = t->bits_corrected;
		out->valid |= UI_LQ_BITS;
	}
	if (t->frames != 0) {
		out->frames = t->frames;
		out->frames_lost = t->fn_missing;
		out->valid |= UI_LQ_FRAMES;
	}
	if (t->flags & M17L_LQ_F_SCALED)
		out->valid |= UI_LQ_SCALED;	// the counts were halved (a transmission over 65535 frames): ratios only (0302)
	out->age_ms = hal_millis() - s.heard_ms;
	out->valid |= UI_LQ_AGE;
	return true;
}
#endif

// Audio callback: O(1)
static bool tx_data(uint8_t out[8])
{
	return started && m17l_apps_tx_data(&app, out, hal_millis());
}

// ---- quick reply sync (QR_GET / QR_SET, m17l_qsync.h): the host task's TNC and the UI task's messenger meet here.
// The critical section covers only the exchange's state changes; copies and the CRC run outside it
static void q_lock(void *ctx) { (void)ctx; taskENTER_CRITICAL(); }
static void q_unlock(void *ctx) { (void)ctx; taskEXIT_CRITICAL(); }
// Zero-initialized (.bss), so its ~236 bytes (628 with msg-long) are not copied from flash at boot. Both tasks reach it
// only through qs(), which initializes it once inside the critical section: the UI task (started first) and the host
// task (started later by hostlink_start) can each be the first user, and neither can see it half-initialized. Once
// ops.lock is set it never changes, so the test outside the section is only a fast path
static m17l_qsync_t qsync;
static m17l_qsync_t *qs(void)
{
	if (qsync.ops.lock == NULL) {
		static const m17l_qsync_ops_t ops = {.lock = q_lock, .unlock = q_unlock};
		taskENTER_CRITICAL();
		if (qsync.ops.lock == NULL)
			m17l_qsync_init(&qsync, &ops);
		taskEXIT_CRITICAL();
	}
	return &qsync;
}
static uint8_t qsync_out[M17L_QSYNC_HDR + M17L_QUICK_REC_MAX];	// host task only

size_t m17l_rf_quick_get(const uint8_t **out)
{
	size_t n = m17l_qsync_get(qs(), qsync_out, sizeof qsync_out);
	*out = qsync_out;
	return n;
}

uint8_t m17l_rf_quick_set(const uint8_t *rec, size_t len, uint8_t *seq)
{
	bool busy;
	m17l_quick_status_t st = m17l_qsync_set(qs(), rec, len, seq, &busy);
	return busy ? 0xFEu : (uint8_t)st;
}

// ---- UI task ----
m17l_apps_t *m17l_rf_apps(void) { return started ? &app : NULL; }

// Once, on the first poll. A function of its own (Phase 12.2): the ops table is only on the stack while it runs, not
// in every poll's frame, which is on the UI task's deepest path
static __attribute__((noinline)) void apps_start(void)
{
	m17l_apps_ops_t o;
	memset(&o, 0, sizeof o);
	o.send_packet = g_send;
	o.packet_result = g_result;
	o.packet_why = g_why;
	o.context = g_context;
	o.seed = g_seed;
	o.own = g_own;
	o.now_ms = g_now;
	o.location = g_location;
	o.battery = g_battery;
	o.voice_tx_1600 = g_voice_tx;
#if CONFIG_M17LINK_RELIABLE
	o.host_gateway = g_host_gateway;
#if M17L_RCPT_OWNER
	o.withdraw = g_withdraw;
#endif
#endif
	o.rssi = g_rssi;
#if CONFIG_M17LINK_POSREP
	o.posrep_fix = p_fix;
	o.posrep_tx_ok = p_tx_ok;
	o.battery_level = p_battery;
#endif
#if CONFIG_M17LINK_RC23
	o.rc23_inputs = rc23_inputs;
#endif
#if CONFIG_M17LINK_RC23_TX
	o.rc23_tx_able = rc23_tx_able;
#endif
#if CONFIG_M17LINK_SCOPE
	o.scope.tune_rx = s_tune;
	o.scope.rssi = s_rssi;
	o.scope.band_ok = s_band;
	o.scope.current_rx = s_current;
	o.scope_busy = s_busy;
#endif
	m17l_apps_init(&app, &o);
	started = true;
	m17VoiceSetTxData(tx_data);
	m17VoiceSetRxData(rx_data);
}

void m17l_rf_apps_poll(void)
{
	if (!started)
		apps_start();
	m17l_apps_poll(&app);
	m17l_qsync_service(qs(), &app.msgr);
#if CONFIG_M17LINK_HD_DATA
	m17hs_service();
#endif
#if CONFIG_M17LINK_HD_TX
	hd_poll();
#endif
}

#if CONFIG_M17LINK_HD_DATA
bool m17l_rf_apps_rx_hd(uint64_t src, const uint8_t *obj, uint16_t n) { return started && m17l_apps_rx_hd(&app, src, obj, n); }
#endif

// ---- health ----
static void kvf(m17l_kv_fn kv, void *ctx, const char *k, const char *fmt, unsigned long v)
{
	char b[16];
	snprintf(b, sizeof b, fmt, v);
	kv(ctx, k, b);
}

#if CONFIG_TASK_STACKS
// Stack and heap rows: a part of its own (m17l_rf_health below)
static __attribute__((noinline)) void health_stacks(m17l_kv_fn kv, void *ctx)
	{
		// not on the caller's stack (the UI task's is small). The UI (health screen) and the host task (debug link)
		// both call this: a call that finds the buffer in use reports the value as unavailable rather than torn
		static task_stack_t ts[TASK_STACK_MAX];
		static volatile bool ts_busy;
		// test and set as one step: without the critical section both tasks could see "free" and share the buffer
		taskENTER_CRITICAL();
		bool mine = !ts_busy;
		if (mine)
			ts_busy = true;
		taskEXIT_CRITICAL();
		unsigned untracked = 0, n = mine ? task_stack_snapshot(ts, TASK_STACK_MAX, &untracked) : 0;
		uint32_t least = UINT32_MAX;
		for (unsigned i = 0; i < n; i++)
			if (ts[i].free_bytes < least)
				least = ts[i].free_bytes;
		if (n)
			kvf(kv, ctx, "health.stack_min_free", "%lu", least);
		else
			kv(ctx, "health.stack_min_free", "-");
		// each task's high-water mark (the build's stack check gives the static worst case to compare with). The key
		// buffer is static, not on the UI task's small stack; n is 0 unless this call holds ts_busy
		static char k[24 + TASK_STACK_NAME_LEN];
		for (unsigned i = 0; i < n; i++) {
			snprintf(k, sizeof k, "health.stack_free.%.*s", (int)TASK_STACK_NAME_LEN, ts[i].name);
			kvf(kv, ctx, k, "%lu", ts[i].free_bytes);
		}
		if (mine)
			ts_busy = false;
		uint32_t now_free, least_free;
		task_stack_heap(&now_free, &least_free);
		kvf(kv, ctx, "health.heap_min_free", "%lu", least_free);
	}
#endif

// The rows come from small helpers that are not inlined, so their locals (the host status, the codec counters, a
// text buffer) are never on the stack together: the health screen is the UI task's deepest path (the stack check)
#define HEALTH_PART static __attribute__((noinline)) void

HEALTH_PART health_radio(m17l_kv_fn kv, void *ctx, const radio_view_t *v)
{
	char b[24];
	kv(ctx, "health.firmware", RFOUNDRY_GIT);
	kvf(kv, ctx, "health.uptime_s", "%lu", (unsigned long)(hal_millis() / 1000u));
	if (v->battery_mv != 0) {
		snprintf(b, sizeof b, "%u.%02u", v->battery_mv / 1000u, (v->battery_mv % 1000u) / 10u);
		kv(ctx, "health.battery_v", b);
	} else {
		kv(ctx, "health.battery_v", "-");
	}
	kv(ctx, "health.mode", ui_mode_name(v->ch.mode));
	kv(ctx, "health.state", v->state == RS_TX ? "tx" : v->state == RS_RX ? "rx" : v->state == RS_TX_DENIED ? "tx_denied" : "idle");
	if (v->rssi_dbm != 0)
		{ snprintf(b, sizeof b, "%d", v->rssi_dbm); kv(ctx, "health.rssi_dbm", b); }
	else
		kv(ctx, "health.rssi_dbm", "-");
}

HEALTH_PART health_host(m17l_kv_fn kv, void *ctx, bool armed_only)
{
	m17link_host_status_t h;
	m17link_host_status(&h);
	if (armed_only) {
		kv(ctx, "health.host_tx_armed", h.armed ? "1" : "0");
		return;
	}
	kv(ctx, "health.hostlink", h.personality ? "aprs" : "m17");
	kv(ctx, "health.host_session", h.session ? "1" : "0");
	kvf(kv, ctx, "health.rx_packets", "%lu", h.rx_packets);
	kvf(kv, ctx, "health.ring_drops", "%lu", h.ring_drops);
}

HEALTH_PART health_codec(m17l_kv_fn kv, void *ctx)
{
#if CONFIG_M17LINK_C2_1600
	m17_voice_1600_counts_t c;
	m17VoiceGet1600Counts(&c);
	kvf(kv, ctx, "health.codec_dec_us_avg", "%lu", c.dec_us_avg);
	kvf(kv, ctx, "health.codec_enc_us_avg", "%lu", c.enc_us_avg);
	kvf(kv, ctx, "health.codec_dec_us_peak", "%lu", c.dec_us_peak);
	kvf(kv, ctx, "health.codec_enc_us_peak", "%lu", c.enc_us_peak);
	kvf(kv, ctx, "health.deadline_misses", "%lu", c.late);
#endif
	m17_voice_counts_t vc;
	m17VoiceGetCounts(&vc);
	kvf(kv, ctx, "health.audio_underruns", "%lu", (unsigned long)(vc.rx_underruns + vc.tx_underruns));
	kvf(kv, ctx, "health.audio_overruns", "%lu", (unsigned long)(vc.rx_dropped + vc.tx_dropped));
}

// Link quality of the transmission in progress or the last one, raw (m17l_lq.h; "-" when unavailable)
HEALTH_PART health_lq(m17l_kv_fn kv, void *ctx)
{
	m17l_lq_tx_t c;
	char b[24];
	const m17l_lq_t *q = m17l_rf_lq();
	if (q == NULL || !m17l_lq_current(q, &c)) {
		kv(ctx, "lq.frames", "-");
		return;
	}
	if (c.flags & M17L_LQ_F_SRC)
		m17l_addr_text(c.src, b);
	kv(ctx, "lq.src", (c.flags & M17L_LQ_F_SRC) ? b : "-");
	kv(ctx, "lq.active", m17l_lq_active(&c, hal_millis()) ? "1" : "0");
	kv(ctx, "lq.late", (c.flags & M17L_LQ_F_LATE) ? "1" : "0");
	kv(ctx, "lq.scaled", (c.flags & M17L_LQ_F_SCALED) ? "1" : "0");	// counts halved (over 65535 frames): ratios only
	snprintf(b, sizeof b, "%u", (unsigned)c.frames);
	kv(ctx, "lq.frames", b);
	snprintf(b, sizeof b, "%u", (unsigned)c.frames_bad);
	kv(ctx, "lq.frames_bad", b);
	snprintf(b, sizeof b, "%u", (unsigned)c.lich_bad);
	kv(ctx, "lq.lich_bad", b);
	snprintf(b, sizeof b, "%u", (unsigned)c.fn_missing);
	kv(ctx, "lq.fn_missing", b);
	snprintf(b, sizeof b, "%lu", (unsigned long)c.bits_corrected);
	kv(ctx, "lq.bits_corrected", b);
	uint32_t cbr = m17l_lq_cbr_ppm(&c);
	snprintf(b, sizeof b, "%lu", (unsigned long)cbr);
	kv(ctx, "lq.corrected_ppm", cbr != UINT32_MAX ? b : "-");
	int16_t r = m17l_lq_rssi_avg(&c);
	snprintf(b, sizeof b, "%d", r);
	kv(ctx, "lq.rssi_avg_dbm", r != M17L_LQ_RSSI_NONE ? b : "-");
	snprintf(b, sizeof b, "%lu", (unsigned long)q->unattributed);
	kv(ctx, "lq.unattributed", b);
}

void m17l_rf_health(m17l_kv_fn kv, void *ctx)
{
	const radio_view_t *v = ui_view();
	health_radio(kv, ctx, v);
	health_host(kv, ctx, false);
	health_codec(kv, ctx);
	health_lq(kv, ctx);
#if CONFIG_TASK_STACKS
	health_stacks(kv, ctx);
#else
	kv(ctx, "health.stack_min_free", "-");
	kv(ctx, "health.heap_min_free", "-");
#endif
#if CONFIG_WATCHDOG
	kvf(kv, ctx, "health.watchdog_max_gap_ms", "%lu", watchdog_state()->max_gap_ms);
#else
	kv(ctx, "health.watchdog_max_gap_ms", "-");
#endif
	kvf(kv, ctx, "health.tx_elapsed_ms", "%lu", v->state == RS_TX ? v->tx_elapsed_ms : 0u);
	kvf(kv, ctx, "health.tot_s", "%lu", v->tot_s);
	kv(ctx, "health.tot_warning", v->tot_warning ? "1" : "0");
	health_host(kv, ctx, true);
#if CONFIG_M17LINK_TX_GUARD
	kv(ctx, "health.remote_tx", m17link_remote_tx_allowed(hal_millis()) ? "1" : "0");
#else
	kv(ctx, "health.remote_tx", "-");
#endif
	kv(ctx, "health.scope", CONFIG_M17LINK_SCOPE ? (m17l_rf_scope_enabled() ? "on" : "off") : "-");
}
#endif
