// SPDX-License-Identifier: MIT
// HOST ONLY, SIMULATION: one whole DM32-M17-Link radio on this computer, without hardware. What the image compiles runs here: the
// radio core with its PTT, inhibit, CSMA and time-outs (radio_sm.c), M17's session, engine and receiver, Codec 2, IMBE, HD, the
// messenger and its glue, and the host port (KISS). This file is the board, the clock and the radio core's request queue; the board's
// fakes are RadioFoundry's own radio core test's. tests/fp3/two.py loads the library twice: two radios that hear each other.
#define main radio_core_common_tests
#define radio_req_m17_msg_send_display	stub_msg_send_display	// the real ones are below
#define radio_req_m17_msg_send	stub_msg_send
#include "radioCoreTest.c"
#undef radio_req_m17_msg_send_display
#undef radio_req_m17_msg_send
#undef main

#include "air/air_syms.h"
#include "hostlink/hostlink.h"
#include "hostlink/hostlink_view.h"
#include "m17/m17Voice.h"
#include "m17hd/m17hd_data.h"
#include "m17hd/m17hd_link.h"
#include "m17hd/m17hd_raw.h"
#include "m17hd/m17hd_tx.h"
#include "m17hd/m17hd_voice.h"
#include "m17link/m17link_hd_ui.h"
#include "m17link/m17link_prefs.h"
#include "m17link/m17link_rf.h"
#include "m17link/m17link_role_ui.h"
#include "m17link_apps/m17l_rf_apps.h"
#include "radio/m17link_tx_guard.h"
#include "radio/radio_m17_msg_tx.h"
#include "ui/ui_nav.h"
#include "input/input.h"
#include "app/task_stack.h"
#include "app/watchdog.h"

// ---- the radio task's request queue: here a request is taken at once (radio_task.c) ----
static radio_m17_msg_tx_t slot_store;
static bool modem_stalls;		// a test's: the modem reports at the end that it stopped by itself (air_tap.c)
static bool queue_full;			// a test's: the radio task's queue refuses
static void slot_done(uint64_t serial, uint8_t reason)
{
	(void)radio_m17_msg_tx_complete(&slot_store, serial, reason);
	radio_m17_packet_tx_snap_note(serial, reason);
}
static struct { uint64_t serial; } posted;
static uint64_t slot_submit(uint64_t serial)
{
	if (serial == 0)
		return 0;
	if (queue_full) {
		(void)radio_m17_msg_tx_rollback(&slot_store, serial);
		return 0;
	}
	radio_m17_packet_tx_snap_arm(serial, slot_store.request.destination);
	posted.serial = serial;		// the radio task takes it at its next pass
	return serial;
}
static void slot_run(void)
{
	uint64_t s = posted.serial;

	posted.serial = 0;
	if (s != 0) {
		const radio_m17_msg_tx_request_t *r = radio_m17_msg_tx_consume(&slot_store, s);

		CHECK(r != NULL);
		radio_sm_m17_msg_accept(&sm, r, slot_done, now);
	}
}
uint64_t radio_req_m17_msg_send(uint32_t g, uint64_t d, const char *t, size_t n) { return slot_submit(radio_m17_msg_tx_reserve(&slot_store, g, d, t, n)); }
uint64_t radio_req_m17_msg_send_display(uint32_t g, uint64_t d, const char *t) { return slot_submit(radio_m17_msg_tx_reserve_display(&slot_store, g, d, t)); }
uint64_t radio_req_m17_packet_send(uint32_t g, uint64_t d, uint8_t type, const uint8_t *p, size_t n)
{
	return slot_submit(radio_m17_msg_tx_reserve_raw(&slot_store, g, d, type, p, n));
}
uint64_t radio_req_m17_stream_send(uint32_t g, uint64_t d, uint8_t t) { return slot_submit(radio_m17_msg_tx_reserve_stream(&slot_store, g, d, t)); }
uint64_t radio_req_m17_hd_send(uint32_t g, uint64_t d, void (*fill)(uint8_t *, void *), void *ctx, size_t n)
{
	uint64_t s = radio_m17_msg_tx_reserve_hd(&slot_store, g, d, fill != NULL ? RADIO_M17_HD_TX_OWN : RADIO_M17_HD_TX_RAW, n);

	if (s != 0 && fill != NULL)
		fill((uint8_t *)slot_store.request.text, ctx);
	return slot_submit(s);
}
uint64_t radio_req_m17_hd_live(uint32_t g, uint64_t d) { return radio_m17_msg_tx_reserve_hd(&slot_store, g, d, RADIO_M17_HD_TX_LIVE, 1); }
bool radio_m17_hd_live_put(uint64_t s, unsigned at, const uint8_t *b, unsigned n)
{
	if (!radio_m17_msg_tx_holds(&slot_store, s))
		return false;
	memcpy(slot_store.request.text + at, b, n);
	return true;
}
bool radio_req_m17_hd_live_go(uint64_t s) { return slot_submit(s) != 0; }
void radio_m17_hd_live_drop(uint64_t s) { (void)radio_m17_msg_tx_rollback(&slot_store, s); }
bool radio_get_m17_msg_tx_result_of(uint64_t serial, radio_m17_msg_tx_result_t *out) { return radio_m17_msg_tx_result_of(&slot_store, serial, out); }

// ---- the host link's task ----
static const hostlink_tnc_t *tnc_of;
void hostlink_set_tnc(const hostlink_tnc_t *t) { tnc_of = t; }

// ---- the UI task ----
const radio_view_t *ui_view(void) { return &sm.view; }

void ui_dirty(void) { }
bool ui_svc_privacy(bool on) { (void)on; return false; }
bool ui_svc_vox(bool on) { (void)on; return false; }
void ui_svc_vibrate(uint8_t v) { (void)v; }
uint8_t ui_svc_gps_power(void) { return 0; }
bool ui_svc_position(ui_position_t *out) { (void)out; return false; }
static m17l_set_t kept;			// settings, as the radio's flash would keep them until the next save
void m17a_prefs_get(m17l_set_t *s) { *s = kept; }
void m17a_prefs_put(const m17l_set_t *s) { kept = *s; }
void m17a_prefs_failed(void) { }
// the settings record in the "flash": its bytes and how often it was written
static uint8_t flash[M17L_SET_MAX_BYTES];
static size_t flash_n;
static uint32_t flash_writes;
int m17l_prefs_port_read(uint8_t *b, size_t n) { memcpy(b, flash, flash_n < n ? flash_n : n); return (int)flash_n; }
bool m17l_prefs_port_write(const uint8_t *b, size_t n) { memcpy(flash, b, n); flash_n = n; flash_writes++; return true; }
int rc_flash(int put, uint8_t *b, int n)	// before rc_open: what an earlier start left; later: what is there now
{
	if (put) {
		memcpy(flash, b, (size_t)n);
		flash_n = (size_t)n;
	} else {
		memcpy(b, flash, flash_n);
	}
	return (int)flash_n;
}
bool m17l_prefs_port_failed(void) { return false; }
#if !CONFIG_M17LINK_HD_TX	// with it, radioCoreTest.c (included above) has the same stand-in
bool m17link_prefs_forget(void);
bool m17link_prefs_forget(void) { return true; }
#endif

// ---- what the image has and this file does not need ----
uint32_t hal_micros(void) { return now * 1000u; }
uint32_t hal_cycles(void) { return now * 192000u; }
static input_source_t last_source = INPUT_SRC_KEYS;
input_source_t input_last_source(void) { return last_source; }
uint32_t input_injected_keys(void) { return 0; }
bool codeplug_channel_used(uint16_t n) { return n <= NCH && used[n]; }
void dlog(const char *f, ...) { (void)f; }
bool vibe_busy(void) { return false; }
radio_view_t hostlink_view;
hostlink_mode_t hostlink_mode(void) { return (hostlink_mode_t)0; }
const watchdog_state_t *watchdog_state(void) { static watchdog_state_t w; return &w; }
unsigned task_stack_snapshot(task_stack_t *o, unsigned m, unsigned *u) { (void)o; (void)m; *u = 0; return 0; }
void task_stack_heap(uint32_t *a, uint32_t *b) { *a = *b = 0; }
unsigned uxTaskGetStackHighWaterMark(void *t) { (void)t; return 100; }
bool radio_get_zone_pos(uint16_t *z, uint16_t *p, uint16_t *n) { (void)z; (void)p; (void)n; return false; }
uint8_t debuglink_m17_bench_run(void) { return 0; }
bool debuglink_m17_bench_armed(void) { return false; }
bool debuglink_m17_bench_audio(void *d, void *e, void *c, int16_t *p) { (void)d; (void)e; (void)c; (void)p; return false; }
static uint64_t addr_of(const char *call);
bool m17_dst_parse(const char *t, uint64_t *out) { *out = addr_of(t); return *out != 0; }

// ---- scheduling on one thread ----
void test_enter_critical(void) { }
void test_exit_critical(void) { }

// ---- the radio, from Python ----

static uint64_t addr_of(const char *call)
{
	uint8_t raw[M17_ADDR_BYTES];
	uint64_t v = 0;

	if (strcmp(call, "ALL") == 0)
		return M17_ADDR_BROADCAST;
	if (!m17_addr_encode(call, raw))
		return 0;
	for (unsigned i = 0; i < sizeof raw; i++)
		v = v << 8 | raw[i];
	return v;
}

int rc_open(const char *call, const char *dst)
{
	codec_present = true;
	setup_codeplug();
	add(3, "M17 A", 446100000, RADIO_MODE_DMR, false, 2);
	add(4, "M17 B", 446200000, RADIO_MODE_DMR, false, 2);
	add(5, "M17 RX", 446300000, RADIO_MODE_DMR, true, 2);
	for (unsigned i = 3; i <= 5; i++) {
		chans[i].kind = CODEPLUG_KIND_M17;
		chans[i].system = 0xFF;
		stored_m17[i] = (m17_chan_t){ 0, false, addr_of(dst) };
	}
	strcpy(m17_record_call, call);
	start();
	req(RREQ_ZONE_POS, 2);
	m17link_host_start();
	return sm.view.ch.mode == RADIO_MODE_M17 && radio_m17_running();
}

// 60 ms: two air records of 30 ms and three audio blocks. rx: 288 hard symbols and soft values the receiver gets (NULL: noise).
// tx: what goes on air; the return value's bits 0 and 1 say which of the two records does. mic, spk: 480 samples
int rc_run(const uint8_t *rx, const int8_t *soft, uint8_t *tx, const int16_t *mic, int16_t *spk, int carrier)
{
	int sent = 0;
	unsigned a = 0, r = 0;

	hw.st.noise = carrier ? 20 : 120;
	hw.st.rssi_dbm = carrier ? -80 : -125;
	for (unsigned t = 5; t <= 60; t += 5) {
		now += 5;
		slot_run();
		if (now % RADIO_TICK_MS == 0)
			radio_sm_tick(&sm, now);
		if (now % RADIO_POLL_MS == 0)
			radio_sm_poll(&sm, now);
		if (t % 20 == 0) {
			int16_t o[AUDIO_BLOCK_SAMPLES] = { 0 };

			if (aud.started && aud.cb != NULL)
				aud.cb(mic + 160 * a, o, aud.ctx);
			if (!aud.pcm)
				memset(o, 0, sizeof o);
			memcpy(spk + 160 * a++, o, sizeof o);
		}
		if (t % 30 == 0) {
			fake_air_t *p = &fair[0];

			p->now_us += 30000;
			if (p->on) {
				if (!hw.keyed)
					p->keyed_violations++;
				if (!p->started) {
					p->started = true;
					air_ev(p, AIR_EV_TX_STARTED, NULL);
				}
				if (p->qn == 0) {
					p->underruns++;
					air_ev(p, AIR_EV_TX_UNDERRUN, NULL);
				} else {
					air_tx_chunk_t c = p->q[0];

					memmove(p->q, p->q + 1, (size_t)(--p->qn) * sizeof c);
					for (unsigned i = 0; i < AIR_CHUNK; i++)
						tx[r * AIR_CHUNK + i] = i < c.nsyms ? air_sym_get(c.syms, (uint16_t)i) : 1;
					sent |= 1 << r;
					if (c.flags & AIR_TX_LAST) {
						p->on = false;
						air_event_t e = { .kind = AIR_EV_TX_DONE, .t_us = p->now_us, .arg = modem_stalls ? AIR_TX_END_STALLED : AIR_TX_END_DRAINED };
						p->cb(&e, p->ctx);
					} else {
						air_ev(p, AIR_EV_TX_SPACE, NULL);
					}
				}
			} else if (p->open) {
				uint8_t hard[AIR_CHUNK / 4] = { 0 };
				int8_t s[AIR_CHUNK];
				air_chunk_t c = { .t_us = p->now_us, .nsyms = AIR_CHUNK, .sync_at = -1, .hard = hard, .soft = s };

				for (unsigned i = 0; i < AIR_CHUNK; i++) {
					uint8_t v = rx[r * AIR_CHUNK + i];

					hard[i / 4] |= (uint8_t)(v << (6 - 2 * (i & 3)));
					s[i] = soft[r * AIR_CHUNK + i];
				}
				air_ev(p, AIR_EV_RX, &c);
			}
			r++;
		}
	}
	m17l_rf_apps_poll();		// the UI task
	m17l_prefs_poll(m17l_rf_apps(), now, sm.view.state != RS_TX);	// ... as m17link_ui.c calls it
	return sent;
}

void rc_ptt(int on)
{
#if CONFIG_M17LINK_ROLE_AUTO
	m17link_local_ptt(on != 0);	// the input task, before it forwards the key (overlay 3300)
#endif
	req(RREQ_PTT, on);
}
void rc_channel(int pos) { req(RREQ_ZONE_POS, pos); }
void rc_vfo_mode(int mode) { req(RREQ_MODE, mode); }
void rc_modem_stalls(int on) { modem_stalls = on != 0; }
void rc_queue_full(int on) { queue_full = on != 0; }
void rc_key(int host) { last_source = host != 0 ? INPUT_SRC_HOST : INPUT_SRC_KEYS; m17link_input_seen(host != 0, now); }		// the operator's own key, or one a computer injected
void rc_inhibit(int on) { radio_settings_t s = sm.set; s.tx_inhibit = on != 0; radio_sm_set_settings(&sm, &s, now); }
void rc_tot(int s) { radio_settings_t t = sm.set; t.tot_s = (uint16_t)s; radio_sm_set_settings(&sm, &t, now); }	// the transmit time-out
void rc_serial_in(const uint8_t *p, unsigned n) { tnc_of->feed(p, n, now); }
unsigned rc_serial_out(uint8_t *p, unsigned max) { return (unsigned)tnc_of->output(p, max); }

uint32_t rc_get(const char *k)
{
	const m17hd_tx_stats_t *t = m17hd_tx_stats();
	const struct { const char *k; uint32_t v; } v[] = {
		{ "state", sm.view.state }, { "deny", sm.view.tx_deny }, { "keyed", hw.keyed }, { "tx_calls", (uint32_t)hw.tx_calls },
		{ "violations", fair[0].keyed_violations }, { "air_underruns", fair[0].underruns }, { "failures", (uint32_t)failures },
		{ "m17", (uint32_t)radio_m17_running() }, { "now", now }, { "flash_writes", flash_writes }, { "generation", sm.view.m17_selected.generation },
		{ "calls", t->calls }, { "frames", t->frames }, { "bursts", t->bursts }, { "underruns", t->underruns }, { "rekeys", (uint32_t)rekeys },
	};
	for (unsigned i = 0; i < sizeof v / sizeof *v; i++)
		if (strcmp(v[i].k, k) == 0)
			return v[i].v;
	return UINT32_MAX;
}
const char *rc_text(const char *k)
{
	return strcmp(k, "caller") == 0 ? sm.view.m17.caller : strcmp(k, "dest") == 0 ? sm.view.m17.dest : strcmp(k, "meta") == 0 ? sm.view.m17.meta : "";
}

// ---- the messenger and the HD screens' service ----
unsigned rc_send(int via, const char *dst, const char *text)
{
	m17l_apps_t *a = m17l_rf_apps();

	return a == NULL ? 0 : m17l_msgr_send_text(&a->msgr, addr_of(dst), text, (m17l_via_t)via);
}
// box 0: inbox, 1: sent. "state|via|peer|why|text" of entry i, newest first; 0: no such entry
int rc_msg(int box, unsigned i, char *out, unsigned max)
{
	m17l_apps_t *a = m17l_rf_apps();
	const m17l_msg_t *m = a == NULL ? NULL : box != 0 ? m17l_msgr_sent_at(&a->msgr, i) : m17l_msgr_inbox_at(&a->msgr, i);

	return m == NULL ? 0 : snprintf(out, max, "%s|%u|%llu|%u|%s", m17l_state_name(m->state), m->via, (unsigned long long)m->peer, m->why, m->text);
}
void rc_receipts(int answer, int ask)
{
	m17l_rf_apps()->msgr.set.receipts = answer != 0;
	m17l_rf_apps()->msgr.set.ask_receipt = ask != 0;
	m17l_rf_hd_receipts_set(answer != 0);
}
void rc_receipts_hd(int answer) { m17l_rf_hd_receipts_set(answer != 0); }
void rc_attempts(int n) { m17l_rf_apps()->msgr.set.attempts = (uint8_t)n; }
void rc_stop(unsigned local) { m17l_rf_msg_stop(local, M17L_WHY_STOPPED); }
void rc_mode(int m) { m17hs_set((uint8_t)m); }
int rc_codec(int c) { return c < 0 ? m17hs_codec() : m17hs_codec_set((uint8_t)c); }
int rc_mode_running(void) { m17hs_status_t s; m17hs_status(&s); return s.running; }
int rc_gateway(const char *call)	// the station chosen for reports, and "directed" confirmed: the menu's own steps
{
	m17l_rcfg_t c;

	m17l_rcfg_defaults(&c);
	c.gateway = addr_of(call);
	c.sharing = M17L_SHARE_DIRECTED;
	c.loc_format = M17L_LOCFMT_D1;
	c.mode = M17L_RMODE_MANUAL;
	return m17l_apps_rc23_set_cfg(m17l_rf_apps(), &c);
}
int rc_report(int kind, int ask, uint64_t *to) { return m17hs_send((uint8_t)kind, ask != 0, to); }
void rc_cancel(void) { m17hs_send_cancel(); }
void rc_link(uint32_t o[8])
{
	m17hd_link_view_t v;

	m17hd_link_view(&v);
	const uint32_t x[8] = { v.state, v.why, v.frames, v.missing, v.bursts, v.queries, v.answers, v.answers_lost };
	memcpy(o, x, sizeof x);
}
void rc_nmea(const char *t)		// the radio's own GPS receiver says this
{
	if (!gps_here)
		position_gps_enable(true);
	gps_here = true;
	position_nmea(t, strlen(t), true, now);
}
int rc_station(const char *call, double *lat, double *lon)
{
	const m17l_msgr_t *m = &m17l_rf_apps()->msgr;

	for (unsigned i = 0; i < M17L_MSGR_STATIONS; i++) {
		const m17l_station_t *s = m17l_msgr_station_at(m, i);

		if (s != NULL && s->addr == addr_of(call) && s->has_loc) {
			*lat = s->loc.lat_e7 / 1e7;
			*lon = s->loc.lon_e7 / 1e7;
			return 1;
		}
	}
	return 0;
}
void rc_role(int r) { m17r_svc_restore_role((uint8_t)r); }
int rc_policy(int p) { return m17r_svc_set_role((uint8_t)p); }	// the operator's choice in the menu
unsigned rc_role_now(void)	// role in force | policy << 4 | why << 8
{
	m17l_gwstat_t s;
	unsigned v = m17r_svc_status(&s) ? s.role : 0xFu;

#if CONFIG_M17LINK_ROLE_AUTO
	m17r_auto_t a;
	m17r_svc_auto(&a);
	v |= (unsigned)a.policy << 4 | (unsigned)a.why << 8;
#endif
	return v;
}
void rc_host_cancel(void) { m17link_host_cancel(); }
int rc_send_display(const char *dst, const char *text)	// the radio's ready-made replies: display text, as ui_menus.c sends it
{
	return radio_req_m17_msg_send_display(sm.view.m17_selected.generation, addr_of(dst), text) != 0;
}
void rc_host_accept(int yes) { m17link_host_confirm(yes != 0); }
void rc_apl(uint32_t o[7])
{
	m17hs_apl_t a;

	m17hs_apl(&a);
	const uint32_t x[7] = { a.packets, a.messages, a.acks, a.receipts_off, a.not_for_us, a.have, a.of };
	memcpy(o, x, sizeof x);
}
