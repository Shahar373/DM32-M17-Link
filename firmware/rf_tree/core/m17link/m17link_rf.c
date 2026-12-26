// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// RadioFoundry binding of the M17Link host port (m17link_rf.h). The protocol, ring and TX rules are in m17link_port.c
// and m17_tnc.c, shared with DM32-M17-Link's host tests; this file only connects them to RadioFoundry.
#include "config.h"

#if CONFIG_M17LINK_KISS

#include <string.h>

#include "FreeRTOS.h"
#include "task.h"

#include "config.h"
#if CONFIG_M17LINK_FP21
#include "m17link/m17link_prefs.h"
#endif
#include "m17link/m17link_rf.h"
#include "m17link/m17link_station.h"
#include "m17/m17_codeplug.h"
#include "hostlink/hostlink_view.h"	// the host link task's one copy of the radio view
#include "ui/ui_nav.h"
#include "m17link/m17link_port.h"
#if CONFIG_M17LINK_HD_DATA
#include "m17hd/m17hd_raw.h"
#endif
#if CONFIG_M17LINK_ROLE
#include "m17link/m17link_role_ui.h"
#endif
#include "hostlink/hostlink.h"
#include "debuglink/dl_fmt.h"
#include "hal_time.h"
#if CONFIG_M17LINK_ROLE_AUTO
#include "board.h"
#include "support/sha256.h"
#endif
#include "radio/radio.h"
#include "radio/radio_m17.h"
#if CONFIG_M17LINK_TX_GUARD
#include "radio/m17link_tx_guard.h"
#include "input/input_engine.h"	// INPUT_KEYS_MAX
#endif
#include "m17/m17.h"
#if CONFIG_M17LINK_C2_1600
#include "m17/m17Voice.h"
#endif
#include "ui/ui_svc.h"
#include "ui/ui_nav.h"	// ui_view(): the UI task's copy of the radio view (ui_svc_m17link runs in the UI task)
#if CONFIG_M17LINK_APPS
#include "../../m17link_apps/m17l_rf_apps.h"
#endif
#if CONFIG_NET_PPP
#include "net/ppp.h"
#endif
#if CONFIG_APRS
#include "aprs/aprs_host.h"
#endif

#if !CONFIG_M17 || !CONFIG_HOSTLINK
#error "CONFIG_M17LINK_KISS needs CONFIG_M17 and CONFIG_HOSTLINK"
#endif

#define POLL_MS 20u

static m17l_port_t port;
static volatile bool ui_disarm, ui_allow, ui_deny, ui_cancel;
static uint8_t personality;
#if CONFIG_M17LINK_ROLE
// Device role (overlay 1680, EXPERIMENTAL): the role lives in RAM only and is Handheld after every power-up. The UI
// task asks for a change, the host link task applies it (it owns the port), as for Disarm above
static m17l_role_t role;
static volatile uint8_t ui_role_req = 0xFF;
#endif
#if CONFIG_M17LINK_ROLE_AUTO
// The automatic role (overlay 3300): ui_role_req carries a policy (M17L_POLICY_*) here, ui_role_stored says that it was kept, not chosen
static m17l_autorole_t autorole;
static volatile bool ui_role_stored;
static volatile bool ptt_down;		// the radio's own PTT key as the input task has it (m17link_local_ptt)
static volatile uint16_t ptt_events;
static volatile uint32_t arm_ask_ms;	// when the computer's request to transmit was last put to the operator
static bool arm_ask;
static uint16_t live_starved;
static bool cached_call;		// the radio core is in a call of its own, either way
static uint8_t ident[M17L_IDENT_LEN];
#endif
static uint32_t last_poll;
static uint32_t cached_generation;
static bool cached_inhibit;		// the radio refuses every TX now (station(), each poll)
static uint8_t cached_deny;		// M17_TNC_REFUSE_* of a refusal the radio shows now, 0 none
#if M17L_GW_META
// Gateway metadata (CONFIG_M17LINK_GW_META, KISS_INTERFACE.md 2.4), sampled by station() on every 20 ms poll: channel
// activity for GET_STATUS, and the signal of the reception now or the last one for RX_META
static bool cached_busy, cached_rx;
static int8_t cached_rssi = M17L_META_RSSI_UNKNOWN;
#if M17L_RX_EVENT
static uint32_t cached_rssi_at;		// when that level was read (both under the critical section: the M17 receiver reads them)
#endif
#endif

static void lock(void *ctx)
{
	(void)ctx;
	taskENTER_CRITICAL();
}

static void unlock(void *ctx)
{
	(void)ctx;
	taskEXIT_CRITICAL();
}

static uint32_t now_ms(void *ctx)
{
	(void)ctx;
	return hal_millis();
}

// The radio's M17 station: callsign only on an M17 channel (elsewhere the host cannot arm), its CAN, and the selection
// generation, which the radio core bumps on every channel, zone and codeplug change
static void station(void *ctx, uint64_t *own, uint8_t *can, uint32_t *generation)
{
	(void)ctx;
	// The host link task's shared copy of the view (hostlink_view.h; Phase 16.1D: was a 604-byte copy of our own).
	// station() runs on the host link task, and once before it starts (m17link_host_start from hostlink_start), and
	// refreshes the copy before it reads it, as every user of hostlink_view does
	radio_view_t *const v = &hostlink_view;

	radio_get_view(v);
	// The address the engine transmits with, as the on-radio Messages use it (m17link_station.h)
	*own = m17link_own_station(v->ch.mode, NULL, NULL);
	*can = v->m17.can;
	*generation = v->m17_selected.generation;
	cached_generation = v->m17_selected.generation;

	// For the status extension (radio_status below): what the radio's own TX checks will say. The settings' TX inhibit
	// and the channel's RX-only refuse everything; a refusal on show (RS_TX_DENIED) names why the last request failed
	radio_settings_t set;

	radio_get_settings(&set);
	cached_inhibit = M17LINK_RF_OFF || set.tx_inhibit || v->ch.rx_only;
#if CONFIG_M17LINK_ROLE_AUTO
	cached_call = v->state == RS_TX;
#endif
#if M17L_GW_META
	// F1: busy while the squelch is open or the M17 receiver is in a call; receiving while that call lasts
	cached_rx = (v->m17.flags & RADIO_M17_RX) != 0;
	cached_busy = cached_rx || v->state == RS_RX;
	if (cached_busy && v->rssi_dbm != 0) {
#if M17L_RX_EVENT
		taskENTER_CRITICAL();
		cached_rssi_at = hal_millis();
#endif
		cached_rssi = (int8_t)(v->rssi_dbm < -127 ? -127 : v->rssi_dbm > 0 ? 0 : v->rssi_dbm);
#if M17L_RX_EVENT
		taskEXIT_CRITICAL();
#endif
	}
#endif
	cached_deny = 0;
	if (v->state == RS_TX_DENIED) {
		switch (v->tx_deny) {
		case TXDENY_BUSY: cached_deny = M17_TNC_REFUSE_BUSY_CHANNEL; break;
		case TXDENY_RX_ONLY: case TXDENY_INHIBIT: cached_deny = M17_TNC_REFUSE_INHIBIT; break;
		case TXDENY_TIMEOUT: cached_deny = M17_TNC_REFUSE_MAX_TIME; break;
		case TXDENY_MODE: case TXDENY_M17_CALL: cached_deny = M17_TNC_REFUSE_NOT_M17; break;
		default: cached_deny = M17_TNC_REFUSE_RADIO; break;
		}
	}
}

// The radio's side of host TX for GET_STATUS (CR-003..006): only what it knows. Channel activity (busy, receiving)
// only with CONFIG_M17LINK_GW_META; without it its bit stays clear and the host reads those flags as unknown
static void radio_status(void *ctx, m17_tnc_radio_t *out)
{
	(void)ctx;
	out->valid = M17_TNC_RS_INHIBIT | M17_TNC_RS_DENY;
	out->inhibit = cached_inhibit;
	out->deny = cached_deny;
#if M17L_GW_META
	out->valid |= M17_TNC_RS_CHANNEL;
	out->channel_busy = cached_busy;
	out->rx_active = cached_rx;
#endif
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	out->valid |= M17_TNC_RS_ZERO_FILL | M17_TNC_RS_BUSY | M17_TNC_RS_QUEUE;
	out->zero_fill = radio_m17_host_stream_underruns();
	out->busy = radio_m17_host_stream_busy();
	out->ended_well = radio_m17_host_stream_ended_well();
	out->queued = radio_m17_host_stream_queued();
	out->capacity = (uint8_t)RADIO_M17_HOST_STREAM_FRAMES;
#endif
}

#if M17L_GW_META
// RX_META's signal: the last RSSI the radio core measured during the reception (or the one before), host link task
static int8_t rx_rssi(void *ctx)
{
	(void)ctx;
	return cached_rssi;
}
#if M17L_RX_EVENT
// The same level with its time, for the packet being delivered (the M17 receiver's task). ESTIMATED: the DM32 driver
// turns the receiver chip's reading into dBm with a fixed offset; nobody has calibrated it on this board
static bool rx_sample(void *ctx, int8_t *rssi, uint8_t *basis, uint32_t *at)
{
	(void)ctx;
	taskENTER_CRITICAL();
	*rssi = cached_rssi;
	*at = cached_rssi_at;
	taskEXIT_CRITICAL();
	*basis = M17L_RSSI_ESTIMATED;
	return *rssi != M17L_META_RSSI_UNKNOWN;
}
#endif
#endif

#if CONFIG_M17LINK_HD_TX
static volatile uint32_t host_aborts;	// Abort, disarm, the session's end: the messenger's repeats end with them (UI task)
uint32_t m17link_host_aborts(void) { return host_aborts; }
static uint64_t host_packet;	// the request of the last packet a computer handed over, 0: none
static bool host_taken;		// ... and it took that one back
static bool host_packet_is(uint64_t serial)
{
	if (serial == 0)
		return false;	// refused, perhaps because of the one that waits: that stays the one Abort takes back
	host_packet = serial;
	host_taken = false;
	return true;
}
#define HOST_PACKET(serial)	host_packet_is(serial)
#else
#define HOST_PACKET(serial)	((serial) != 0)
#endif

static bool submit_packet(void *ctx, uint64_t dst, uint8_t type, const uint8_t *data, size_t len)
{
	(void)ctx;
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	if (cached_generation == 0)
		return false;
	if (type == 0x05) {	// SMS: the radio's own text path (UTF-8 checks, sent history); text ends in one NUL
		if (len < 2 || data[len - 1] != 0)
			return false;
		return HOST_PACKET(radio_req_m17_msg_send(cached_generation, dst, (const char *)data, len - 1));
	}
	return HOST_PACKET(radio_req_m17_packet_send(cached_generation, dst, type, data, len));
#else
	(void)dst; (void)type; (void)data; (void)len;
	return false;
#endif
}

#if CONFIG_M17LINK_HD_TX
// Abort, disarm, a change of role, a new program on the port: nothing the computer handed over goes out any more. Only its
// own request is named: the radio's messages use the same slot
static bool withdraw(void *ctx)
{
	radio_m17_msg_tx_result_t r;
	uint64_t s = host_packet;

	(void)ctx;
	host_aborts++;
	m17hd_raw_abort();
	if (s == 0 || host_taken || radio_get_m17_msg_tx_result_of(s, &r) || r.serial > s)
		return false;	// it has ended
	host_taken = true;
	radio_m17_hd_tx_cancel(s);
	return true;
}

static uint8_t packet_state(void *ctx)
{
	radio_m17_msg_tx_result_t r;
	bool aired = radio_m17_hd_tx_started(host_packet);

	(void)ctx;
	if (!radio_get_m17_msg_tx_result_of(host_packet, &r) && r.serial <= host_packet)
		return aired ? M17_TNC_PKT_ON_AIR : M17_TNC_PKT_WAITS;
	if (r.serial != host_packet)
		return M17_TNC_PKT_CUT;		// two results later: nobody knows any more
	return r.reason == RADIO_M17_MSG_TX_SENT ? M17_TNC_PKT_SENT : aired ? M17_TNC_PKT_CUT :
	       r.reason == RADIO_M17_MSG_TX_BUSY ? M17_TNC_PKT_BUSY : M17_TNC_PKT_REFUSED;
}
#endif

// Host streams (KISS port 2): the radio core keys through its message slot (route, guards, TX gate, TOT, busy channel,
// 10.5 s limit); the frames wait in radio_m17's host stream queue, which the engine reads in the provider task
static bool stream_begin(void *ctx, uint64_t dst, uint8_t data_type)
{
	(void)ctx;
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	if (cached_generation == 0)
		return false;
	// The previous host stream may still be on air after its EOS frame: opening the queue now would reset it under
	// the engine and cut that transmission's tail (Session 2 review of D-04). The TNC refuses this first
	// (STILL_ON_AIR); this is the radio's own guard
	if (radio_m17_host_stream_busy())
		return false;
	radio_m17_host_stream_open();
	if (radio_req_m17_stream_send(cached_generation, dst, data_type) == 0) {
		radio_m17_host_stream_cancel();
		return false;
	}
	return true;
#else
	(void)dst; (void)data_type;
	return false;
#endif
}

static bool stream_frame(void *ctx, const uint8_t payload[16], bool eos)
{
	(void)ctx;
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	return radio_m17_host_stream_push(payload, eos);
#else
	(void)payload; (void)eos;
	return false;
#endif
}

static void stream_end(void *ctx, bool aborted)
{
	(void)ctx;
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	if (aborted)
		radio_m17_host_stream_cancel();
#else
	(void)aborted;
#endif
}

#if CONFIG_M17LINK_ROLE_AUTO
#define HOST_HELD	m17l_ar_hold(&autorole)	// the operator pressed PTT since the computer attached
#else
#define HOST_HELD	false
#endif

#if CONFIG_M17LINK_HD_TX
void m17hd_raw_env(m17hd_raw_env_t *e)
{
	radio_m17_hd_t h;

	radio_m17_hd_get(&h);
	*e = (m17hd_raw_env_t){ .armed = m17l_port_armed(&port) && !HOST_HELD, .asked = m17_tnc_asked(&port.tnc), .inhibit = cached_inhibit, .mode = h.want,
				.running = h.running == RADIO_M17_HD_DATA, .generation = cached_generation };
	e->live = h.running == RADIO_M17_HD_VOICE;
	e->own = port.tnc.cfg.own_src;
#if M17L_GW_META
	e->busy = cached_busy;
#endif
}

// UI task: a computer has said that it answers HD DATA, may send, and is there: the radio leaves it to that one (HOST_CONTRACT.md)
bool m17link_hd_host_answers(void)
{
	return m17l_port_armed(&port) && !HOST_HELD && m17hd_raw_stats()->answers && m17_tnc_present(&port.tnc, M17_TNC_PRESENT_MS);
}

// Radio task. A computer writes nothing while it is given a reception, so it could not take back what waits here meanwhile (HOST_CONTRACT.md).
// What waited through one waits another second after it: true
bool m17link_host_tx_holds(uint64_t serial, uint32_t since_ms, uint32_t now_ms)
{
	uint32_t a = m17l_port_given_ms(&port), b = m17hd_raw_given_ms(), last = (int32_t)(a - b) > 0 ? a : b;

	return ((uint32_t)serial == (uint32_t)host_packet || m17hd_raw_owns(serial)) && (int32_t)(last - since_ms) >= 0 &&
	       (int32_t)(now_ms - last) < 1000;
}
#endif

#if CONFIG_M17LINK_HD_DATA
static void hdraw_feed(void *ctx, const uint8_t *p, size_t n) { (void)ctx; m17hd_raw_feed(p, n, hal_millis()); }
static size_t hdraw_next(void *ctx, uint8_t *out, size_t max) { (void)ctx; return m17hd_raw_next(out, max, hal_millis()); }
static void hdraw_stop(void *ctx) { (void)ctx; m17hd_raw_stop(); }
#if CONFIG_M17LINK_HD_SERIAL
static bool hdraw_held(void *ctx) { (void)ctx; return m17hd_raw_held(hal_millis()); }
#endif
#endif

static uint32_t capabilities(void)
{
	uint32_t c = M17L_CAP_RX_STREAM;

#if CONFIG_M17_PACKET
	c |= M17L_CAP_RX_PACKET;
#if !M17LINK_RF_OFF
	c |= M17L_CAP_TX_PACKET | M17L_CAP_TX_STREAM;
#if CONFIG_M17LINK_HD_TX
	c |= M17L_CAP_HDRAW_TX;
#if CONFIG_M17LINK_HD_SERIAL
	c |= M17L_CAP_HDVOICE_RX | M17L_CAP_HDVOICE_TX;
#endif
#endif
#endif
#endif
#if CONFIG_M17_VOICE
	c |= M17L_CAP_VOICE_3200;
#endif
	return c;
}

// ---- receiver taps --------------------------------------------------------------------------------------------------
// The host's copy of what the M17 receiver hears, while a host session is open on the M17 personality
static bool host_wants(void)
{
	return personality == M17LINK_PERSONALITY_M17 && m17l_port_session(&port);
}

// What was heard is noted also with no computer on the cable; the port hands on nothing without a session
static bool host_or_screen(void)
{
#if CONFIG_M17LINK_HD_TX
	return personality == M17LINK_PERSONALITY_M17;
#else
	return host_wants();
#endif
}

// The stream decode for the taps: for the host, and (with the apps) for link quality on every M17 reception. A build
// with the apps decodes each frame for 1600 voice anyway, so this adds a call, not a decode
bool m17link_tap_wanted(void)
{
	return CONFIG_M17LINK_APPS || host_wants();
}

void m17link_tap_lsf(const uint8_t lsf[30])
{
#if CONFIG_M17LINK_APPS
	m17l_rf_lq_lsf(lsf);
#endif
	if (host_or_screen())
		m17l_port_rx_lsf(&port, lsf);
}

void m17link_tap_stream(uint8_t lich_cnt, const uint8_t chunk[5], uint16_t fn_raw, const uint8_t payload[16], int errs,
			bool lich_bad)
{
#if CONFIG_M17LINK_APPS
	m17l_rf_lq_frame(fn_raw, errs, lich_bad);
#endif
	if (host_wants())
		m17l_port_rx_stream(&port, lich_cnt, chunk, fn_raw, payload, errs, lich_bad);
}

void m17link_tap_packet(const uint8_t lsf[30], const uint8_t *type_and_data, uint16_t len)
{
#if CONFIG_M17LINK_APPS
	m17l_rf_lq_packet(lsf);
#endif
	if (host_or_screen())
		m17l_port_rx_packet(&port, lsf, type_and_data, len);
}

void m17link_tap_end(void)
{
#if CONFIG_M17LINK_APPS
	m17l_rf_lq_end();
#endif
	if (host_wants())
		m17l_port_rx_end(&port);
}

// ---- host link task -------------------------------------------------------------------------------------------------
#if CONFIG_M17LINK_ROLE_AUTO
static m17l_ar_env_t role_env(void)
{
	return (m17l_ar_env_t){ .ptt = ptt_down, .ptt_events = ptt_events, .busy = cached_busy || cached_call,
				.starved = (uint16_t)(live_starved + port.tnc.c.underruns) };
}

// Host link task: a computer's HD LIVE call was cut off from its data (m17hd_live.inc). At once, before what else it wrote is read
void m17hd_raw_starved(void)
{
	live_starved++;
	m17l_port_disarm(&port);
}

// Input task: the radio's own PTT key, not one injected over the link. On the DM-32 the key shares its line with the cable's data: a
// press is seen only while the computer is not sending (ROLE.md, "The shared line")
void m17link_local_ptt(bool down)
{
	if (down)
		ptt_events++;
	ptt_down = down;
}

// Input task, each scan: the radio's own PTT key, debounced as the input engine does it (two samples agree). From the scan and not from the
// engine's events: an injected PTT that is already down hides the real press there
void m17link_local_keys(const keymap_entry_t *map, uint32_t keys)
{
	static bool last;
	bool down = false;

	for (unsigned i = 0; i < INPUT_KEYS_MAX; i++)
		down = down || (map[i].short_action == ACT_PTT && map[i].bit < 32 && (keys >> map[i].bit & 1u) != 0);
	if (down == last && down != ptt_down)
		m17link_local_ptt(down);
	last = down;
}

static bool role_hold(void *ctx) { (void)ctx; return HOST_HELD; }

static size_t role_op(void *ctx, uint8_t opcode, const uint8_t *args, const uint8_t **out)
{
	m17l_ar_env_t e = role_env();

	(void)ctx;
	if (opcode == M17L_OP_IDENT) {
		*out = ident;
		return sizeof ident;
	}
	return m17l_ar_op(&autorole, &role, &port, &e, opcode, args, out);
}

// The unit's identity (ENABLING.md 3): a digest of the data flash's own ID, never the ID itself. False: it was not read at the start
static __attribute__((noinline)) bool read_ident(void)
{
	hal_chip_t c;
	sha256_t s;
	uint8_t id[12], sum[SHA256_LEN];

	if (board.system == NULL || board.system->chip == NULL || !board.system->chip(&c))
		return false;
	for (unsigned i = 0; i < sizeof id; i++)
		id[i] = (uint8_t)(c.uid[i / 4u] >> (8u * (i % 4u)));
	sha256_init(&s);
	sha256_update(&s, "M17L-UNIT-1", 11);
	sha256_update(&s, id, sizeof id);
	sha256_final(&s, sum);
	uint32_t j = board.flash != NULL && board.flash->jedec != NULL ? board.flash->jedec() : 0;
	ident[0] = M17L_IDENT_VERSION;
	ident[1] = M17L_IDENT_DATA_FLASH_UID;
	memcpy(ident + 2, sum, 8);
	ident[10] = (uint8_t)(j >> 16);
	ident[11] = (uint8_t)(j >> 8);
	ident[12] = (uint8_t)j;
	return true;
}
#endif

static void poll(void)
{
	uint32_t t = hal_millis();

	if (ui_disarm) {
		ui_disarm = false;
		m17l_port_disarm(&port);
	}
	if (ui_cancel) {
		ui_cancel = false;
		m17l_port_abort(&port);
	}
#if CONFIG_M17LINK_ROLE
	if (ui_role_req != 0xFF) {
		uint8_t r = ui_role_req;
		ui_role_req = 0xFF;
#if CONFIG_M17LINK_ROLE_AUTO
		m17l_ar_env_t e = role_env();
		(void)m17l_ar_policy(&autorole, &role, &port, &e, r, ui_role_stored ? M17L_ROLESRC_STORED : M17L_ROLESRC_RADIO_KEY);
#else
		(void)m17l_role_set(&role, &port, r);	// drops host TX rights, a question and a stream; arms nothing
#endif
	}
#endif
	if (ui_deny) {
		ui_deny = false;
		m17l_port_confirm(&port, false);
	}
	if (ui_allow) {
		ui_allow = false;
		m17l_port_confirm(&port, true);
	}
	if ((uint32_t)(t - last_poll) < POLL_MS)
		return;
	last_poll = t;
	m17l_port_poll(&port);
#if CONFIG_M17LINK_ROLE_AUTO
	bool ask = m17l_port_confirm_pending(&port);
	if (ask && !arm_ask)
		arm_ask_ms = t;		// the question comes up on the radio
	arm_ask = ask;
	m17l_ar_env_t e = role_env();
	m17l_ar_poll(&autorole, &role, &port, &e);
#endif
}

static bool tnc_claims(uint8_t b)
{
	return b == 0xC0;
}

static void tnc_feed(const uint8_t *buf, size_t len, uint32_t now)
{
	(void)now;
	poll();
	m17l_port_feed(&port, buf, len);
}

static bool tnc_in_frame(void)
{
	return m17l_port_in_frame(&port);
}

static size_t tnc_output(uint8_t *buf, size_t max)
{
	poll();
	return m17l_port_output(&port, buf, max);
}

static const hostlink_tnc_t tnc = {
	.claims = tnc_claims,
	.feed = tnc_feed,
	.in_frame = tnc_in_frame,
	.output = tnc_output,
};

#if CONFIG_M17LINK_APPS
// Quick reply sync: the messenger's list, through the exchange in m17l_rf_glue.c (the TNC runs in this, the host task)
static size_t quick_get(void *ctx, const uint8_t **out)
{
	(void)ctx;
	return m17l_rf_quick_get(out);
}

static uint8_t quick_set(void *ctx, const uint8_t *rec, size_t len, uint8_t *seq)
{
	(void)ctx;
	return m17l_rf_quick_set(rec, len, seq);
}

#endif
#if CONFIG_M17LINK_ROLE
// The device status as the firmware has it now (UI task and host link task): counters and radio state written by other
// tasks, the same one-poll-old reading the Host Link screen has
static void role_snapshot(m17l_gwstat_t *out)
{
	m17_tnc_radio_t rs;
	m17l_role_radio_t rr;

	memset(&rs, 0, sizeof rs);
	radio_status(NULL, &rs);
	memset(&rr, 0, sizeof rr);
	rr.valid = rs.valid;
	rr.channel_busy = rs.channel_busy;
	rr.rx_active = rs.rx_active;
	rr.tx_inhibit = rs.inhibit;
	m17l_role_status(&role, &port, &rr, hal_millis(), out);
}

// GET_DEVICE (GATEWAY_SESSION_V1.md 3): read only, the role as APPLIED (not the one still asked for)
static size_t device_status(void *ctx, const uint8_t **out)
{
	static uint8_t rec[M17L_GWREC_LEN];
	m17l_gwstat_t s;

	(void)ctx;
	role_snapshot(&s);
	*out = rec;
	return m17l_gwstat_encode(&s, rec, sizeof rec);
}
#endif

void m17link_host_start(void)
{
	static const m17l_ops_t ops = {
		.lock = lock, .unlock = unlock, .now_ms = now_ms, .submit_packet = submit_packet, .station = station,
		.stream_begin = stream_begin, .stream_frame = stream_frame, .stream_end = stream_end,
		.radio_status = radio_status,
#if CONFIG_M17LINK_APPS
		.quick_get = quick_get, .quick_set = quick_set,
#endif
#if M17L_GW_META
		.rx_rssi = rx_rssi,
#endif
#if M17L_RX_EVENT
		.rx_sample = rx_sample,
#endif
#if CONFIG_M17LINK_ROLE
		.device_status = device_status,
#endif
#if CONFIG_M17LINK_HD_DATA
		.hdraw_feed = hdraw_feed, .hdraw_next = hdraw_next, .hdraw_stop = hdraw_stop,
#if CONFIG_M17LINK_HD_SERIAL
		.hdraw_held = hdraw_held,
#endif
#endif
#if CONFIG_M17LINK_HD_TX
		.withdraw = withdraw, .packet_state = packet_state,
#endif
#if CONFIG_M17LINK_ROLE_AUTO
		.role_op = role_op, .role_hold = role_hold,
#endif
	};
	m17_tnc_config_t cfg = {
		.own_src = 0, .can = 0, .capabilities = capabilities(), .max_tx_seconds = 10,
		.firmware = "RadioFoundry+M17Link",
#if CONFIG_M17LINK_RX_ONLY
		.profile = "lab-rx-only",
#elif CONFIG_M17LINK_RF_LOCK
		.profile = "fp3-lab-rf-locked",
#else
		.profile = "m17link",
#endif
	};

#if CONFIG_M17LINK_ROLE_AUTO
	if (read_ident())
		cfg.capabilities |= M17L_CAP_IDENT;
#endif
	m17l_port_init(&port, &ops, &cfg);
#if CONFIG_M17LINK_ROLE
	m17l_role_init(&role);
#endif
#if CONFIG_M17LINK_ROLE_AUTO
	m17l_ar_env_t e = role_env();
	m17l_ar_init(&autorole, &e);
#endif
	personality = M17LINK_PERSONALITY_M17;
	hostlink_set_tnc(&tnc);
}

bool m17link_host_gateway(void)
{
#if M17L_GW_META	// the role exists only with the gateway metadata (CONFIG_M17LINK_GW_META)
#if CONFIG_M17LINK_HD_TX
	return m17l_port_host_acks(&port);
#else
	return m17l_port_host_role(&port) == M17L_ROLE_GATEWAY;
#endif
#else
	return false;
#endif
}

#if CONFIG_M17LINK_ROLE
// ---- Device role (UI task) ----------------------------------------------------------------------------------------
// A snapshot of counters and radio state written by other tasks: the same one-poll-old reading the Host Link screen has
bool m17r_svc_status(m17l_gwstat_t *out)
{
	role_snapshot(out);
	if (!CONFIG_M17LINK_ROLE_AUTO && ui_role_req != 0xFF && ui_role_req < M17L_DEVROLE_COUNT)
		out->role = ui_role_req;	// asked, not yet applied by the host link task: show the operator's choice
	return true;
}

bool m17r_svc_set_role(uint8_t r)
{
	if (r >= (CONFIG_M17LINK_ROLE_AUTO ? M17L_POLICY_COUNT : M17L_DEVROLE_COUNT))
		return false;
#if CONFIG_M17LINK_TX_GUARD
	if (!ui_svc_m17link_local())	// only the radio's own keys, as for arming (a key injected over the debug link says no)
		return false;
#endif
#if CONFIG_M17LINK_ROLE_AUTO
	ui_role_stored = false;
#endif
	ui_role_req = r;
	return true;
}

#if CONFIG_M17LINK_ROLE_AUTO
void m17r_svc_auto(m17r_auto_t *out)
{
	uint8_t asked = ui_role_req;	// not yet applied by the host link task: show the operator's choice

	*out = (m17r_auto_t){ .policy = asked < M17L_POLICY_COUNT ? asked : autorole.policy, .why = autorole.why };
}
#endif

#if CONFIG_M17LINK_FP21
// The role kept from before the restart, applied as a chosen one is (m17l_role_set drops host TX rights and arms
// nothing)
void m17r_svc_restore_role(uint8_t r)
{
	if (r != M17L_DEVROLE_HANDHELD && r < M17L_DEVROLE_COUNT) {
#if CONFIG_M17LINK_ROLE_AUTO
		ui_role_stored = true;
		r = m17r_kept_policy(r);
#endif
		ui_role_req = r;
	}
}
#endif
#endif

// ---- UI -------------------------------------------------------------------------------------------------------------
void m17link_host_status(m17link_host_status_t *out)
{
	memset(out, 0, sizeof *out);
	out->personality = personality;
	out->session = m17l_port_session(&port);
	out->armed = m17l_port_armed(&port);
	out->confirm_pending = m17l_port_confirm_pending(&port);
	out->tx_capable = (capabilities() & M17L_CAP_TX_PACKET) != 0;
	out->rx_frames = port.c.rx_stream + port.c.rx_lsf;
	out->rx_packets = port.c.rx_packets;
	out->ring_drops = port.c.ring_drops;
	out->untrusted_drops = port.c.untrusted_drops;
	out->tx_submitted = port.c.tx_submitted;
	out->tx_refused = port.c.tx_refused_radio + port.c.tx_rejected_lsf + port.tnc.c.tx_refused;
	out->tx_streams = port.c.tx_streams;
	out->tx_stream_frames = port.c.tx_stream_frames;
	out->tx_stream_aborts = port.c.tx_stream_aborts;
	out->host_dropped_frames = port.tnc.c.dropped_host_frames;
	out->tx_inhibit = cached_inhibit;	// as of the host link's last poll; m17link_tx_inhibited() reads it fresh
	out->stream_capable = (capabilities() & M17L_CAP_TX_STREAM) != 0;
	out->stream_active = port.tnc.state == M17_TNC_STREAM;
	out->stream_draining = port.tnc.draining;
	out->cancel_pending = ui_cancel;
	out->last_result = port.tnc.last_result;
	out->last_refusal = port.tnc.last_refusal;
	out->result_seq = port.tnc.result_seq;
	out->tx_completed = port.tnc.c.tx_completed;
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	out->stream_underruns = radio_m17_host_stream_underruns();
	out->zero_fill = out->stream_underruns;
	out->stream_on_air = radio_m17_host_stream_busy();
	out->stream_queued = radio_m17_host_stream_queued();
	out->stream_capacity = (uint8_t)RADIO_M17_HOST_STREAM_FRAMES;
#endif
}

void m17link_host_cancel(void)
{
	ui_cancel = true;
}

bool m17link_tx_inhibited(bool channel_rx_only)
{
	// The same rule as the status extension's flag (station()), read fresh: the UI asks with no host connected too
	radio_settings_t set;

	radio_get_settings(&set);
	return M17LINK_RF_OFF || set.tx_inhibit || channel_rx_only;
}

#if CONFIG_M17LINK_RC23_TX
bool m17link_inhibit_set(void)
{
	return m17link_tx_inhibited(false);
}

__attribute__((noinline)) bool m17link_inhibit(bool on)
{
	radio_settings_t set;
	if (!on && !ui_svc_m17link_local())
		return false;
	radio_get_settings(&set);
	set.tx_inhibit = on;
	radio_set_settings(&set);
	return true;
}
#endif

// Read only: what the Debug Link (view section "m17link") and the HTTP server's /api/view show. Nothing here can arm,
// key or change the personality; that stays on the radio's keypad
#if CONFIG_M17LINK_APPS
static void view_kv(void *ctx, const char *k, const char *v)
{
	dl_text((dl_text_t *)ctx, "%s=%s\n", k, v);
}
#endif

void m17link_view(dl_text_t *t)
{
	m17link_host_status_t s;
	static const char *const names[] = { "m17", "aprs" };

	m17link_host_status(&s);
	dl_text(t, "m17link.built=1\nm17link.rx_only=%u\nm17link.tx_capable=%u\nm17link.personality=%s\n",
		M17LINK_RF_OFF ? 1u : 0u, s.tx_capable ? 1u : 0u, names[s.personality & 1u]);
	dl_text(t, "m17link.session=%u\nm17link.armed=%u\nm17link.confirm_pending=%u\nm17link.hostlink_mode=%u\n",
		s.session ? 1u : 0u, s.armed ? 1u : 0u, s.confirm_pending ? 1u : 0u, (unsigned)hostlink_mode());
	// Station identity (Phase 12.1): the session override, the stored record, the callsign in force, and what the
	// Messages and the host TNC take from them, with the reason when there is none. Read only; the UI mode is the UI
	// task's copy of the view (one tick stale at most)
	{
		radio_m17_settings_t ss, inf;
		char stored[M17_CP_CALL_LEN], own[RADIO_M17_CALL_LEN];
		uint8_t why, mode = ui_view()->ch.mode;
		bool has_stored = m17_callsign_stored(stored);
		bool running = radio_m17_in_force(&inf);
		uint64_t me = m17link_own_station(mode, own, &why);

		radio_m17_settings(&ss);
		ss.callsign[sizeof ss.callsign - 1] = '\0';
		inf.callsign[sizeof inf.callsign - 1] = '\0';
		dl_text(t, "m17link.id.session=%s\nm17link.id.stored=%s\nm17link.id.in_force=%s\nm17link.id.ui_m17=%u\n",
			ss.callsign, has_stored ? stored : "", running ? inf.callsign : "",
			mode == RADIO_MODE_M17 ? 1u : 0u);
		dl_text(t, "m17link.id.own=%s\nm17link.id.valid=%u\nm17link.id.reason=%s\n", me != 0 ? own : "",
			me != 0 ? 1u : 0u, m17link_id_why_name(why));
	}
	dl_text(t, "m17link.rx_frames=%lu\nm17link.rx_packets=%lu\nm17link.ring_drops=%lu\nm17link.untrusted_drops=%lu\n",
		(unsigned long)s.rx_frames, (unsigned long)s.rx_packets, (unsigned long)s.ring_drops,
		(unsigned long)s.untrusted_drops);
	dl_text(t, "m17link.tx_submitted=%lu\nm17link.tx_refused=%lu\nm17link.tx_streams=%lu\n"
		"m17link.tx_stream_frames=%lu\nm17link.tx_stream_aborts=%lu\nm17link.stream_underruns=%lu\n"
		"m17link.host_dropped_frames=%lu\n", (unsigned long)s.tx_submitted, (unsigned long)s.tx_refused,
		(unsigned long)s.tx_streams, (unsigned long)s.tx_stream_frames, (unsigned long)s.tx_stream_aborts,
		(unsigned long)s.stream_underruns, (unsigned long)s.host_dropped_frames);
#if CONFIG_M17LINK_TX_GUARD
	// The operator's Remote TX permission and what it let through or refused, by source (radio/m17link_tx_guard.h)
	m17l_tx_guard_stats_t g;
	static const char *const src[M17L_TXSRC_COUNT] = { "inject", "rigctl", "ipgw", "dl_data", "host_ptt", "menu" };
	m17link_tx_guard_stats(&g, hal_millis());
	dl_text(t, "m17link.tx_guard=1\nm17link.remote_tx=%u\nm17link.remote_grants=%lu\nm17link.remote_refused_grants=%lu\n"
		"m17link.remote_revokes=%lu\nm17link.remote_expiries=%lu\nm17link.inhibit_kept=%lu\n", g.allowed ? 1u : 0u,
		(unsigned long)g.grants, (unsigned long)g.refused_grants, (unsigned long)g.revokes, (unsigned long)g.expiries,
		(unsigned long)g.inhibit_kept);
	for (unsigned i = 0; i < M17L_TXSRC_COUNT; i++)
		dl_text(t, "m17link.remote_%s=%lu/%lu\n", src[i], (unsigned long)g.used[i], (unsigned long)g.refused[i]);
#endif
#if CONFIG_M17LINK_C2_1600
	// Codec 2 1600 on the radio (experimental): the setting for the radio's own transmissions, and what was coded
	m17_voice_1600_counts_t c;
	m17VoiceGet1600Counts(&c);
	dl_text(t, "m17link.c1600=1\nm17link.tx_codec=%s\nm17link.c1600_rx_frames=%lu\nm17link.c1600_rx_lost=%lu\n"
		"m17link.c1600_tx_frames=%lu\nm17link.c1600_tx_data=%lu\n", m17VoiceTx1600Setting() ? "1600" : "3200",
		(unsigned long)c.rx_frames, (unsigned long)c.rx_lost, (unsigned long)c.tx_frames, (unsigned long)c.tx_data);
	// The codec's time per 20 ms half on this radio (hal_micros, the audio task): running average and peak, and the
	// halves that took 20 ms or more (each a missed audio deadline). The test plan's C1 and C6 read these. Stacks,
	// heap and the watchdog's longest gap are in the "tasks" and "watchdog" views; voice queue under/overruns in "m17v"
	dl_text(t, "m17link.c1600_dec_us_avg=%lu\nm17link.c1600_dec_us_peak=%lu\nm17link.c1600_enc_us_avg=%lu\n"
		"m17link.c1600_enc_us_peak=%lu\nm17link.c1600_late=%lu\n", (unsigned long)c.dec_us_avg,
		(unsigned long)c.dec_us_peak, (unsigned long)c.enc_us_avg, (unsigned long)c.enc_us_peak,
		(unsigned long)c.late);
#endif
#if CONFIG_M17LINK_APPS
	// Radio health (health.*: one place for the values above and the tasks/watchdog/m17v views; "-" where this radio
	// has no measurement) and the on-radio applications' counters (apps.*, lt.*, scope.*)
	m17l_rf_health(view_kv, t);
	if (m17l_rf_apps() != NULL) {
		m17l_apps_view(m17l_rf_apps(), view_kv, t);
#if CONFIG_M17LINK_RC23
		// RC2.3 Phase B (docs/rc2-3/PHASE_B.md): the dry-run policy and the D1 / DT1 receiver, read only
		m17l_apps_rc23_view(m17l_rf_apps(), view_kv, t);
#endif
	}
#endif
}

void m17link_host_confirm(bool allow)
{
	if (allow)
		ui_allow = true;
	else
		ui_deny = true;
}

void m17link_host_disarm(void)
{
	ui_disarm = true;
}

bool m17link_host_select(m17link_personality_t p)
{
	if (p == M17LINK_PERSONALITY_M17) {
		ui_disarm = true;
		personality = M17LINK_PERSONALITY_M17;
		hostlink_set_tnc(&tnc);
		return true;
	}
#if CONFIG_APRS
	if (p == M17LINK_PERSONALITY_APRS) {
		ui_disarm = true;
		personality = M17LINK_PERSONALITY_APRS;
		aprs_host_start();	// registers the APRS KISS TNC in our place
		return true;
	}
#endif
	return false;
}

// The UI shows the TNC's result codes by name (overlay 0300): the two lists must stay in step
_Static_assert((int)UI_M17L_RES_SENT == (int)M17_TNC_RESULT_SENT && (int)UI_M17L_RES_ABORTED == (int)M17_TNC_RESULT_ABORTED &&
	(int)UI_M17L_RES_REFUSED == (int)M17_TNC_RESULT_REFUSED &&
	(int)UI_M17L_RES_HANDED_OFF == (int)M17_TNC_RESULT_HANDED_OFF,
	"ui_svc.h UI_M17L_RES_* and m17_tnc.h M17_TNC_RESULT_* differ");

// ---- The UI's service calls (core/ui/ui_svc.h): Tools > M17 host link and the host TX question ----------------------
bool ui_svc_m17link(ui_m17link_t *out)
{
	m17link_host_status_t s;
	m17link_host_status(&s);
	memset(out, 0, sizeof *out);
	out->personality = s.personality;
	out->session = s.session;
	out->armed = s.armed;
	out->pending = s.confirm_pending;
	out->tx_capable = s.tx_capable;
	out->aprs_built = CONFIG_APRS != 0;
	out->rx_frames = s.rx_frames;
	out->rx_packets = s.rx_packets;
	out->drops = s.ring_drops;
	out->tx_sent = s.tx_submitted;
	out->tx_refused = s.tx_refused;
	out->tx_streams = s.tx_streams;
	out->tx_stream_frames = s.tx_stream_frames;
#if CONFIG_M17LINK_TX_GUARD
	out->remote_tx = m17link_remote_tx_allowed(hal_millis());
#endif
#if CONFIG_M17LINK_C2_1600
	out->c1600_built = true;
	out->c1600_tx = m17VoiceTx1600Setting();
#endif
	// Host TX state (overlay 0300, Phase 9.6). TX inhibit is read fresh (S2-10's accessor, the rule the TNC applies);
	// the rest are the TNC's and the radio queue's own byte-sized fields, a snapshot that can be one poll old
	out->tx_inhibit = m17link_tx_inhibited(ui_view()->ch.rx_only);
	out->tx_valid = UI_M17L_TXV_INHIBIT | UI_M17L_TXV_CANCEL | UI_M17L_TXV_RESULT;
	out->cancel_pending = ui_cancel || ui_disarm;
	out->last_result = port.tnc.last_result;
#if CONFIG_M17_PACKET && !CONFIG_M17LINK_RX_ONLY
	out->on_air = s.stream_active || s.stream_draining || s.stream_on_air;
	out->queued = s.stream_queued;
	out->capacity = s.stream_capacity;
	out->tx_valid |= UI_M17L_TXV_ON_AIR | UI_M17L_TXV_QUEUE;
#endif
	// what the shared serial port carries now (one protocol at a time: core/hostlink/hostlink.c decides)
	switch (hostlink_mode()) {
	case HOSTLINK_TNC: out->port_mode = UI_M17L_PORT_KISS; break;
	case HOSTLINK_CPS: out->port_mode = UI_M17L_PORT_CPS; break;
	case HOSTLINK_HOTSPOT: out->port_mode = UI_M17L_PORT_HOTSPOT; break;
	default: out->port_mode = UI_M17L_PORT_IDLE; break;
	}
#if CONFIG_NET_PPP
	if (ppp_running())
		out->port_mode = UI_M17L_PORT_PPP;
#endif
	return true;
}

#if CONFIG_M17LINK_TX_GUARD
// Only the radio's own keys arm host TX: a key injected over the debug link or Web Control answers No
#if CONFIG_M17LINK_ROLE_AUTO
void ui_svc_m17link_answer(bool allow) { m17link_host_confirm(allow && m17link_local_answer(arm_ask_ms)); }
#else
void ui_svc_m17link_answer(bool allow) { m17link_host_confirm(allow && m17link_local_input()); }
#endif
bool ui_svc_m17link_local(void) { return m17link_local_input(); }
bool ui_svc_m17link_remote(bool on)
{
	if (!on) {
		m17link_remote_tx_revoke();
		return true;
	}
	return m17link_remote_tx_grant(hal_millis());
}
#else
void ui_svc_m17link_answer(bool allow) { m17link_host_confirm(allow); }
#endif
#if CONFIG_M17LINK_C2_1600
// The codec of the radio's own M17 voice: 3200, or 1600 with 8 data bytes a frame (voice+data). Not a TX action: it
// keys nothing, and it takes effect at the next PTT
void ui_svc_m17link_codec(bool c1600) { m17VoiceSetTx1600(c1600); }
#endif
void ui_svc_m17link_disarm(void) { m17link_host_disarm(); }
bool ui_svc_m17link_select(uint8_t p) { return m17link_host_select((m17link_personality_t)p); }

#endif	// CONFIG_M17LINK_KISS
