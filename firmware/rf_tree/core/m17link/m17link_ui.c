// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link standalone applications on the radio's screen (CONFIG_M17LINK_APPS): Messages (inbox, sent, write,
// quick messages, stations, settings), the RF Link Tester, Radio Health and, in the experimental build
// (CONFIG_M17LINK_SCOPE), the receive-only Band Scope. Reached from Tools > M17Link. The screens only read and drive
// m17link_apps (m17l_rf_apps.h); every transmission goes through the radio core's own checks, and the two that are
// not a message the operator writes (a link test run, the link test responder) ask first and accept only the radio's
// own keys.
#include "config.h"

#if CONFIG_M17LINK_APPS
#include <string.h>
#include "ui/ui_nav.h"
#include "ui/ui_screens.h"
#include "ui/ui_svc.h"
#include "ui/fmt.h"
#include "ui/i18n.h"
#include "ui/gfx.h"
#include "m17/m17_text.h"
#if CONFIG_M17LINK_INPUT
#include "ui/m17h_input.h"
#endif
#if CONFIG_M17LINK_INPUT || CONFIG_M17LINK_NOTICES
#include "hal_time.h"
#endif
#if CONFIG_M17LINK_NOTICES && CONFIG_M17LINK_KISS
#include "radio/radio_m17.h"
#endif
#include "../../m17link_apps/m17l_rf_apps.h"
#if CONFIG_M17LINK_HEBREW
#include "ui/m17h_text.h"
// Hebrew messages keep their letters on screen (core/ui/m17h_text.h); without it they show as '?'
#define TO_DISPLAY(u, o, n)	m17h_utf8_to_display((u), (o), (n))
#define FROM_DISPLAY(d, o, n)	m17h_display_to_utf8((d), (o), (n))
#else
#define TO_DISPLAY(u, o, n)	m17l_utf8_to_display((u), (o), (n))
#define FROM_DISPLAY(d, o, n)	m17_text_from_display((d), (o), (n))
#endif

// ui_menus.c: the radio's text editor for a message body (display text) or an M17 address
void ui_menus_m17a_text(char *target, uint8_t max, bool address, void (*done)(void));

#define BCAST 0xFFFFFFFFFFFFull

// One screen draws at a time: the screens' bodies share one buffer
static char body_text[400];

static m17l_apps_t *apps(void) { return m17l_rf_apps(); }

static bool local_keys(void)
{
#if CONFIG_M17LINK_TX_GUARD
	return ui_svc_m17link_local();
#else
	return true;
#endif
}

static const char *state_word(uint8_t st)
{
	switch (st) {
	case M17L_MSG_QUEUED: return TR(M17A_ST_QUEUED, "waits for PTT");
	case M17L_MSG_SENDING: return TR(M17A_ST_SENDING, "sending");
	case M17L_MSG_SENT: return TR(M17A_ST_SENT, "sent");
	case M17L_MSG_DELIVERED: return TR(M17A_ST_DELIVERED, "delivered");
	case M17L_MSG_FAILED: return TR(M17A_ST_FAILED, "not sent");
	default: return "";
	}
}

#if CONFIG_M17LINK_MSG_UX
// A receipt rides on the peer's next own transmission, so it can be late. After this long without one, a message
// that asked for a receipt reads "delivery unknown": nothing more is known, and nothing is sent again by itself
#define M17A_RECEIPT_WAIT_MS	120000u
#endif

// What is known about a sent message (Phase 11 vocabulary, docs/phase11/MESSAGING_EXPERIENCE.md). "delivered" only
// from the peer's receipt; a message that asked for none stays "sent"
#if CONFIG_M17LINK_MSG_UX
// Sent, asked for a receipt, none after M17A_RECEIPT_WAIT_MS (0), none yet (1), or not that case (-1)
static int msg_receipt_wait(const m17l_msg_t *m)
{
	m17l_apps_t *a = apps();
	if (m->state != M17L_MSG_SENT || !(m->flags & M17L_MSG_F_ACKREQ) || a == NULL)
		return -1;
	return a->ops.now_ms(a->ops.ctx) - m->at_ms >= M17A_RECEIPT_WAIT_MS ? 0 : 1;
}
#endif

#if CONFIG_M17LINK_MSG_UX
// Why a message was not sent (Phase 12.2, m17l_why_t): a short word for lists and toasts. Only what the messenger or
// the radio core reported; M17L_WHY_REFUSED is "the radio said no and gave no more"
static const char *why_word(uint8_t why)
{
	switch (why) {
	case M17L_WHY_BUSY: return TR(M17A_WHY_BUSY, "channel busy");
	case M17L_WHY_IDENTITY: return TR(M17A_WHY_IDENTITY, "no valid callsign");
	case M17L_WHY_DESTINATION: return TR(M17A_WHY_DEST, "invalid destination");
	case M17L_WHY_CONFIG: return TR(M17A_WHY_CONFIG, "channel changed");
	case M17L_WHY_INHIBIT: return TR(M17A_WHY_INHIBIT, "TX inhibited");
	case M17L_WHY_NOT_NOW: return TR(M17A_WHY_NOT_NOW, "radio busy");
	case M17L_WHY_MODE: return TR(M17A_WHY_MODE, "not M17 now");
	case M17L_WHY_PREPARE: return TR(M17A_WHY_PREPARE, "not prepared");
	case M17L_WHY_TX_FAILED: return TR(M17A_WHY_TX_FAILED, "TX failed");
	case M17L_WHY_TIMEOUT: return TR(M17A_WHY_TIMEOUT, "timed out");
	case M17L_WHY_SLOT_BUSY: return TR(M17A_WHY_SLOT, "one at a time");
	case M17L_WHY_TOO_LONG: return TR(M17A_WHY_TOO_LONG, "too long");
	case M17L_WHY_QUEUE_FULL: return TR(M17A_WHY_QUEUE, "queue full");
	case M17L_WHY_NO_RESULT: return TR(M17A_WHY_NO_RESULT, "no result");
	default: return TR(M17A_WHY_REFUSED, "refused");
	}
}

// The same reason as a sentence for the details screen: what happened and what the operator can do
static const char *why_detail(uint8_t why)
{
	switch (why) {
	case M17L_WHY_BUSY: return TR(M17A_WHYD_BUSY, "Channel busy for 5 s. Nothing was transmitted.");
	case M17L_WHY_IDENTITY: return TR(M17A_WHYD_IDENTITY, "No valid M17 callsign. Set one in M17Link.");
	case M17L_WHY_DESTINATION: return TR(M17A_WHYD_DEST, "Not a valid M17 destination address.");
	case M17L_WHY_CONFIG: return TR(M17A_WHYD_CONFIG, "The channel changed before it went out.");
	case M17L_WHY_INHIBIT: return TR(M17A_WHYD_INHIBIT, "TX inhibited: setting, RX-only channel or build.");
	case M17L_WHY_NOT_NOW: return TR(M17A_WHYD_NOT_NOW, "The radio could not transmit then (PTT, scan, other mode or a TX check).");
	case M17L_WHY_MODE: return TR(M17A_WHYD_MODE, "Not on an M17 channel that can transmit.");
	case M17L_WHY_PREPARE: return TR(M17A_WHYD_PREPARE, "The radio could not prepare it.");
	case M17L_WHY_TX_FAILED: return TR(M17A_WHYD_TX_FAILED, "The transmission did not finish.");
	case M17L_WHY_TIMEOUT: return TR(M17A_WHYD_TIMEOUT, "The radio did not finish in time.");
	case M17L_WHY_SLOT_BUSY: return TR(M17A_WHYD_SLOT, "Another message was still sending.");
	case M17L_WHY_TOO_LONG: return TR(M17A_WHYD_TOO_LONG, "Too long for this route.");
	case M17L_WHY_QUEUE_FULL: return TR(M17A_WHYD_QUEUE, "The send queue was full.");
	case M17L_WHY_NO_RESULT: return TR(M17A_WHYD_NO_RESULT, "No result in 15 s: unknown if it went out.");
	default: return TR(M17A_WHYD_REFUSED, "The radio refused and gave no reason.");
	}
}
#endif

static const char *msg_status(const m17l_msg_t *m)
{
#if CONFIG_M17LINK_MSG_UX
	switch (msg_receipt_wait(m)) {
	case 0: return TR(M17A_ST_UNKNOWN, "delivery unknown");
	case 1: return TR(M17A_ST_WAIT_RECEIPT, "awaiting receipt");
	default: break;
	}
	// Handed to the radio: it listens for a clear channel first (CSMA), then transmits
	if (m->state == M17L_MSG_SENDING && ui_view()->state != RS_TX)
		return TR(M17A_ST_WAIT_CHANNEL, "waiting for channel");
	if (m->state == M17L_MSG_FAILED && m->why != M17L_WHY_NONE)
		return why_word(m->why);
#endif
	return state_word(m->state);
}

static void age_text(sbuf_t *b, uint32_t at_ms)
{
	uint32_t s = (m17l_rf_apps() ? (apps()->ops.now_ms(apps()->ops.ctx) - at_ms) : 0) / 1000u;
	if (s < 60) {
		sb_u32(b, s, 1);
		sb_chr(b, 's');
	} else if (s < 3600) {
		sb_u32(b, s / 60u, 1);
		sb_chr(b, 'm');
	} else {
		sb_u32(b, s / 3600u, 1);
		sb_chr(b, 'h');
	}
}

// ======================= compose state =======================
static uint64_t c_dst = BCAST;
static char c_text[M17L_MSGR_TEXT + 1];		// UTF-8
static char c_edit[UI_MSG_TEXT_MAX + 1];		// the editor's display text
static char c_dst_edit[12];
static uint8_t c_via;				// m17l_via_t
static uint32_t cur_local;			// the message the read screen shows
static uint8_t to_for;				// SCR_M17A_TO: 0 compose, 1 link test peer
static uint64_t lt_peer;
static uint16_t lt_count = 20, lt_interval_s = 2;
static uint8_t lt_payload = 40;

#if CONFIG_M17LINK_INPUT
static bool qk_into_editor;			// the quick message picker inserts into the editor (opened by *)
static void input_open(void);
#define QK_FOR_MESSAGE()	(qk_into_editor = false)
#else
#define QK_FOR_MESSAGE()	((void)0)
#endif

#if CONFIG_M17LINK_MSG_UX
// One draft in RAM (Phase 11, docs/phase11/MESSAGING_EXPERIENCE.md): the text the editor last kept and its
// destination. Write for the same destination opens with it; sending it or emptying it ends it. It is lost when the
// radio turns off: nothing is written to flash
static uint64_t d_dst;
static char d_text[M17L_MSGR_TEXT + 1];
static bool c_discard_ok;			// Discard was selected once: a second Select discards
static void draft_restore(void);
#endif

static void compose_open(uint64_t dst, const char *utf8)
{
	m17l_apps_t *a = apps();
	c_dst = dst;
	str_copy(c_text, sizeof c_text, utf8 != NULL ? utf8 : "");
#if CONFIG_M17LINK_MSG_UX
	c_discard_ok = false;		// a Discard selected on an earlier visit asks again
	if (c_text[0] == '\0' && d_text[0] != '\0' && d_dst == dst) {
		draft_restore();
		ui_toast(TR(M17A_TOAST_DRAFT, "Draft restored"));
	}
#endif
	c_via = a != NULL ? a->msgr.set.via : M17L_VIA_PACKET;
	ui_push(SCR_M17A_COMPOSE, 0);
#if CONFIG_M17LINK_INPUT
	// A new message opens straight in the keypad editor (one press less); Back there returns to Write
	if (c_text[0] == '\0')
		input_open();
#endif
}

// The limit in the toast is this build's store (M17L_MSGR_TEXT: 80, or 160 with CONFIG_M17LINK_MSG_LONG), never a
// fixed number. ui_toast keeps the pointer, so the text lives in a static buffer
static char toast_buf[64];
static void toast_too_long(void)
{
	sbuf_t b;
	sb_init(&b, toast_buf, sizeof toast_buf);
	sb_str(&b, TR(M17A_TOAST_LIMIT, "The text is too long. The limit in bytes is "));
	sb_u32(&b, M17L_MSGR_TEXT, 1);
	ui_toast(toast_buf);
}

static bool c_long_ok;			// the operator chose the receipt-less SMS route for this text (Send twice)

static void text_kept(void)
{
	char u[M17L_MSGR_TEXT * 2 + 2];
	size_t n = FROM_DISPLAY(c_edit, u, sizeof u);
	if (n == 0 || n > M17L_MSGR_TEXT) {
		toast_too_long();
		return;
	}
	str_copy(c_text, sizeof c_text, u);
	c_long_ok = false;
	ui_dirty();
}

static void dst_kept(void)
{
	uint64_t d;
	if (!m17l_addr_parse(c_dst_edit, &d)) {
		ui_toast(TR(M17A_TOAST_BAD_CALL, "Not an M17 callsign"));
		return;
	}
	if (to_for == 1)
		lt_peer = d;
	else
		c_dst = d;
	ui_pop();	// the picker
	ui_dirty();
}

#if CONFIG_M17LINK_NOTICES
// ======================= notification center =======================
// The last NT_MAX events the operator should know about, newest first, in a fixed ring (no heap): messages in, a
// delivery confirmed by a receipt, a message not sent, a low battery, the computer link and a host transfer. The
// same event again within 10 s counts up the line it is on, so a flapping link or a burst of messages is one line and
// one pop-up. Only the UI task touches it (ui_m17a_tick and the screens)
#define NT_MAX		8
#define NT_SAME_MS	10000u
enum { NT_MSG, NT_DELIVERED, NT_FAILED, NT_BATTERY, NT_HOST_ON, NT_HOST_OFF, NT_XFER, NT_XFER_END };
typedef struct {
	uint32_t at_ms;
	uint64_t peer;		// the station, 0 none
	uint8_t kind, count;
} notice_t;
static notice_t nt[NT_MAX];
static uint8_t nt_n, nt_new;		// lines kept; lines not yet seen in the list
static bool nt_quiet;			// list only: no pop-up (Messages > Sharing and receipts)

// Record an event. True when it should pop up now: a new line, and pop-ups on
static bool notice(uint8_t kind, uint64_t peer)
{
	uint32_t now = hal_millis();
	if (nt_n > 0 && nt[0].kind == kind && nt[0].peer == peer && now - nt[0].at_ms < NT_SAME_MS) {
		nt[0].at_ms = now;
		if (nt[0].count < 99)
			nt[0].count++;
		return false;
	}
	memmove(&nt[1], &nt[0], sizeof nt[0] * (NT_MAX - 1u));
	nt[0].at_ms = now;
	nt[0].peer = peer;
	nt[0].kind = kind;
	nt[0].count = 1;
	if (nt_n < NT_MAX)
		nt_n++;
	if (nt_new < NT_MAX)
		nt_new++;
	return !nt_quiet;
}

static const char *nt_word(uint8_t kind)
{
	switch (kind) {
	case NT_MSG: return TR(M17A_NT_MSG, "Message from ");
	case NT_DELIVERED: return TR(M17A_NT_DELIVERED, "Delivered to ");
	case NT_FAILED: return TR(M17A_NT_FAILED, "Not sent to ");
	case NT_BATTERY: return TR(M17A_NT_BATTERY, "Battery low");
	case NT_HOST_ON: return TR(M17A_NT_HOST_ON, "Computer connected");
	case NT_HOST_OFF: return TR(M17A_NT_HOST_OFF, "Computer disconnected");
	case NT_XFER: return TR(M17A_NT_XFER, "Computer transfer started");
	default: return TR(M17A_NT_XFER_END, "Computer transfer ended");
	}
}

// The battery, the computer link and a host transfer: their changes become lines (messages are noted where they
// are announced, in ui_m17a_tick). The low battery warning itself is RadioFoundry's banner: here it is only listed
// Kept out of ui_m17a_tick so its locals are not on the UI task's deepest path (the messenger poll below it)
__attribute__((noinline)) static void notices_tick(void)
{
	static bool low, host, xfer;
	bool now_low = ui_st.low_batt_pct != 0 && ui_st.battery_pct != 0 && ui_st.battery_pct <= ui_st.low_batt_pct;
	if (now_low && !low)
		notice(NT_BATTERY, 0);
	if (low && !now_low && ui_st.battery_pct < ui_st.low_batt_pct + 5u)
		now_low = true;		// 5 % of hysteresis: no line each time the reading wobbles
	low = now_low;
#if CONFIG_M17LINK_KISS
	ui_m17link_t l;
	bool now_host = ui_svc_m17link(&l) && l.session;
	if (now_host != host && notice(now_host ? NT_HOST_ON : NT_HOST_OFF, 0))
		ui_toast(nt_word(now_host ? NT_HOST_ON : NT_HOST_OFF));
	host = now_host;
	// Session 2's host stream status (overlay 0101): one reader, no second mechanism
	bool now_xfer = radio_m17_host_stream_busy();
	if (now_xfer != xfer)
		notice(now_xfer ? NT_XFER : NT_XFER_END, 0);	// listed only: the TX screen shows it already
	xfer = now_xfer;
#endif
}

static uint16_t nt_count(void) { return nt_n ? (uint16_t)(nt_n + 1u) : 0; }

static void nt_item(uint16_t i, ui_item_t *it)
{
	sbuf_t b;
	if (i >= nt_n) {
		str_copy(it->label, sizeof it->label, TR(M17A_NT_CLEAR, "Clear the list"));
		return;
	}
	const notice_t *n = &nt[i];
	sb_init(&b, it->label, sizeof it->label);
	sb_str(&b, nt_word(n->kind));
	if (n->peer != 0) {
		char call[12];
		m17l_addr_text(n->peer, call);
		sb_str(&b, call);
	}
	sb_init(&b, it->value, sizeof it->value);
	if (n->count > 1) {
		sb_u32(&b, n->count, 1);
		sb_str(&b, "x ");
	}
	uint32_t s = (hal_millis() - n->at_ms) / 1000u;
	sb_u32(&b, s < 60 ? s : s < 3600 ? s / 60u : s / 3600u, 1);
	sb_chr(&b, s < 60 ? 's' : s < 3600 ? 'm' : 'h');
	if (n->kind == NT_FAILED || n->kind == NT_BATTERY)
		it->flags |= UI_ITEM_WARN;
}

static void nt_select(uint16_t i, bool hold)
{
	(void)hold;
	if (i >= nt_n) {
		nt_n = nt_new = 0;
		ui_toast(TR(M17A_NT_CLEARED, "List cleared"));
	} else if (nt[i].kind == NT_MSG || nt[i].kind == NT_DELIVERED || nt[i].kind == NT_FAILED) {
		ui_pop();	// back to the messages, where the inbox and Sent are
		return;
	}
	ui_dirty();
}

// What goes on now, live: the radio, the computer link and a host transfer (Session 2's queue reading)
static const char *nt_body(void)
{
	sbuf_t b;
	const radio_view_t *v = ui_view();
	sb_init(&b, body_text, sizeof body_text);
	sb_str(&b, TR(M17A_NT_RADIO, "Radio: "));
	sb_str(&b, v->state == RS_TX ? TR(M17A_NT_TX, "transmitting") : v->state == RS_IDLE ? TR(M17A_NT_IDLE, "idle") :
		TR(M17A_NT_RX, "receiving"));
#if CONFIG_M17LINK_KISS
	ui_m17link_t l;
	sb_str(&b, TR(M17A_NT_PC, ". Computer: "));
	sb_str(&b, ui_svc_m17link(&l) && l.session ? TR(M17A_NT_LINKED, "linked") : TR(M17A_NT_UNLINKED, "not linked"));
	if (radio_m17_host_stream_busy()) {
		sb_str(&b, TR(M17A_NT_XFER_NOW, ", transfer with "));
		sb_u32(&b, radio_m17_host_stream_queued(), 1);
		sb_str(&b, TR(M17A_NT_XFER_FRAMES, " frames waiting"));
	}
#endif
	sb_chr(&b, '.');
	nt_new = 0;	// the list is seen
	return body_text;
}

const ui_scr_def_t m17a_notices_screen = {
	.name = "m17a-notices", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_NOTICES, "Notifications"),
	.empty = TRN(M17A_EMPTY_NOTICES, "Nothing yet"),
	.hint = TRN(HINT_BACK, "Back"), .count = nt_count, .item = nt_item, .select = nt_select, .body = nt_body,
};
#define NOTICE(k, p)	notice((k), (p))
#else
#define NOTICE(k, p)	true
#endif

#if CONFIG_M17LINK_LINKQ
// ======================= link quality =======================
// What the radio measured of each station heard: signal level, corrected bits, lost frames, with a validity flag per
// value (ui_svc_m17_linkq, Session 2's metrics; the simulator's fixtures until they exist). A value without its flag
// says "not reported": nothing is estimated, and no distance is ever derived from a signal level
static uint64_t lq_addr;	// the station the detail screen shows

static uint16_t lq_count(void)
{
	m17l_apps_t *a = apps();
	uint16_t n = 0;
	for (unsigned i = 0; a != NULL && i < M17L_MSGR_STATIONS; i++)
		n = (uint16_t)(n + (m17l_msgr_station_at(&a->msgr, i) != NULL));
	return n;
}

static const m17l_station_t *lq_station(uint16_t i)
{
	m17l_apps_t *a = apps();
	for (unsigned k = 0; a != NULL && k < M17L_MSGR_STATIONS; k++) {
		const m17l_station_t *s = m17l_msgr_station_at(&a->msgr, k);
		if (s != NULL && i-- == 0)
			return s;
	}
	return NULL;
}

static void lq_pct(sbuf_t *b, uint32_t part, uint32_t whole)
{
	uint32_t t = whole ? (uint32_t)((uint64_t)part * 1000u / whole) : 0;	// tenths of a percent
	sb_u32(b, t / 10u, 1);
	sb_chr(b, '.');
	sb_u32(b, t % 10u, 1);
	sb_chr(b, '%');
}

static void lq_item(uint16_t i, ui_item_t *it)
{
	const m17l_station_t *s = lq_station(i);
	ui_linkq_t q;
	sbuf_t b;
	if (s == NULL)
		return;
	m17l_addr_text(s->addr, it->label);
	sb_init(&b, it->value, sizeof it->value);
	if (ui_svc_m17_linkq(s->addr, &q) && (q.valid & UI_LQ_RSSI)) {
		// The station's last measured signal, with its age (Phase 11.6): a value from minutes ago must not read as
		// the signal now
		sb_i32(&b, q.rssi_dbm);
		sb_str(&b, " dBm");
		if (q.valid & UI_LQ_AGE) {
			sb_str(&b, ", ");
			age_text(&b, (apps() != NULL ? apps()->ops.now_ms(apps()->ops.ctx) : 0) - q.age_ms);
		}
	} else {
		sb_str(&b, TR(M17A_LQ_NO_DATA, "no data"));
		it->flags |= UI_ITEM_DIM;
	}
}

static void lq_select(uint16_t i, bool hold)
{
	(void)hold;
	const m17l_station_t *s = lq_station(i);
	if (s == NULL)
		return;
	lq_addr = s->addr;
	ui_push(SCR_M17A_LQ_STATION, 0);
}

static const char *lq_body(void)
{
	return TR(M17A_LQ_BODY, "Reception of each station, as the radio measured it. Distance is not estimated.");
}

const ui_scr_def_t m17a_linkq_screen = {
	.name = "m17a-linkq", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_LINKQ, "Link quality"),
	.empty = TRN(M17A_EMPTY_STATIONS, "No reports heard yet"),
	.hint = TRN(HINT_BACK, "Back"), .count = lq_count, .item = lq_item, .select = lq_select, .body = lq_body,
};

// One value line: its label, then the value or "not reported"
static void lq_line(sbuf_t *b, const char *label, bool valid)
{
	sb_chr(b, '\n');
	sb_str(b, label);
	if (!valid)
		sb_str(b, TR(M17A_LQ_NR, "not reported"));
}

static const char *lqs_body(void)
{
	ui_linkq_t q;
	sbuf_t b;
	char call[12];
	memset(&q, 0, sizeof q);
	bool got = ui_svc_m17_linkq(lq_addr, &q);
	sb_init(&b, body_text, sizeof body_text);
	m17l_addr_text(lq_addr, call);
	sb_str(&b, call);
	if (got && (q.valid & UI_LQ_AGE)) {
		sb_str(&b, TR(M17A_LQ_HEARD, ", heard "));
		age_text(&b, (apps() != NULL ? apps()->ops.now_ms(apps()->ops.ctx) : 0) - q.age_ms);
		sb_str(&b, TR(M17A_AGO, " ago"));
	}
	lq_line(&b, TR(M17A_LQ_RSSI, "Signal: "), got && (q.valid & UI_LQ_RSSI));
	if (got && (q.valid & UI_LQ_RSSI)) {
		sb_i32(&b, q.rssi_dbm);
		sb_str(&b, " dBm");
		if (q.valid & UI_LQ_RSSI_AVG) {
			sb_str(&b, TR(M17A_LQ_AVG, ", recent average "));
			sb_i32(&b, q.rssi_avg_dbm);
			sb_str(&b, " dBm");
		}
	}
	lq_line(&b, TR(M17A_LQ_BITS, "Bits corrected: "), got && (q.valid & UI_LQ_BITS));
	if (got && (q.valid & UI_LQ_BITS)) {
		sb_u32(&b, q.bits_corrected, 1);
		sb_str(&b, TR(M17A_LQ_OF, " of "));
		sb_u32(&b, q.bits, 1);
		sb_str(&b, " (");
		lq_pct(&b, q.bits_corrected, q.bits);
		sb_chr(&b, ')');
	}
	lq_line(&b, TR(M17A_LQ_LOSS, "Frames lost: "), got && (q.valid & UI_LQ_FRAMES));
	if (got && (q.valid & UI_LQ_FRAMES)) {
		sb_u32(&b, q.frames_lost, 1);
		sb_str(&b, TR(M17A_LQ_OF, " of "));
		sb_u32(&b, q.frames, 1);
		sb_str(&b, " (");
		lq_pct(&b, q.frames_lost, q.frames);
		sb_chr(&b, ')');
	}
	if (got && (q.valid & UI_LQ_SCALED)) {
		// the counters were halved together in a long transmission (m17l_lq.h): say why the counts look small, and
		// that the percentages still hold, so nobody takes it for a reception problem
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_LQ_SCALED, "Counts were scaled down during a long transmission. The percentages are still "
			      "accurate."));
	}
	return body_text;
}

static uint16_t lqs_count(void) { return 0; }

const ui_scr_def_t m17a_linkq_station_screen = {
	.name = "m17a-linkq-station", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_LINKQ, "Link quality"),
	.hint = TRN(HINT_BACK, "Back"), .count = lqs_count, .body = lqs_body,
};
#endif

#if CONFIG_M17LINK_VMSG_SIM
// ======================= voice messages: simulation only =======================
// Phase 11.8 prototype (docs/phase11/STANDALONE_VOICE_MESSAGES.md). Only the simulator builds this
// (tests/host: uiSimVmsg); no firmware profile can turn it on. The store is the real m17l_vmsg.c, filled with made-up
// frames: nothing is recorded, played or sent, and the screen says so
#include "m17l_vmsg.h"
static m17l_vmsg_store_t vm;
static uint8_t vm_next;		// which made-up message the next "Simulate" adds

static uint16_t vm_count(void) { return (uint16_t)(1u + m17l_vmsg_count(&vm)); }

// Newest first under the first row
static const m17l_vmsg_t *vm_row(uint16_t i)
{
	unsigned n = m17l_vmsg_count(&vm);
	return i >= 1u && i <= n ? m17l_vmsg_at(&vm, n - i) : NULL;
}

static void vm_item(uint16_t i, ui_item_t *it)
{
	sbuf_t b;
	if (i == 0) {
		str_copy(it->label, sizeof it->label, TR(M17A_VMSG_ADD, "Simulate a received message"));
		return;
	}
	const m17l_vmsg_t *m = vm_row(i);
	if (m == NULL)
		return;
	char call[12];
	m17l_addr_text(m->peer, call);
	sb_init(&b, it->label, sizeof it->label);
	sb_str(&b, call);
	sb_chr(&b, ' ');
	sb_u32(&b, m17l_vmsg_duration_ms(m) / 1000u, 1);
	sb_str(&b, TR(M17A_VMSG_SEC, " s"));
	sb_init(&b, it->value, sizeof it->value);
	sb_str(&b, m->codec == M17L_VMSG_1600 ? "1600, " : "3200, ");
	sb_u32(&b, m17l_vmsg_size(m), 1);
	sb_str(&b, " B");
	if (m->flags & M17L_VMSG_F_CUT) {
		sb_str(&b, TR(M17A_VMSG_CUT, ", cut"));
		it->flags |= UI_ITEM_WARN;
	} else if (m->flags & M17L_VMSG_F_UNHEARD) {
		sb_str(&b, TR(M17A_VMSG_NEW, ", new"));
	}
}

static void vm_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	if (i == 0) {
		// 3, 5, 10, 15 and 30 s, at 3200 then 1600, from two stations; frames are a byte pattern, not audio
		static const uint8_t secs[] = { 3, 5, 10, 15, 30 };
		unsigned k = vm_next++ % 10u;
		m17l_vmsg_codec_t c = k < 5u ? M17L_VMSG_3200 : M17L_VMSG_1600;
		uint64_t peer = 0;
		(void)m17l_addr_parse(k % 2u ? "4X1ABC" : "N0PEER", &peer);
		uint32_t id = m17l_vmsg_begin(&vm, peer, c, a != NULL ? a->ops.now_ms(a->ops.ctx) : 0);
		uint8_t f[16];
		for (unsigned n = 0; id != 0 && n < secs[k % 5u] * 1000u / M17L_VMSG_FRAME_MS; n++) {
			memset(f, (int)(n & 0xFFu), sizeof f);
			if (!m17l_vmsg_append(&vm, id, f))
				break;
		}
		m17l_vmsg_end(&vm, id);
		ui_dirty();
		return;
	}
	const m17l_vmsg_t *m = vm_row(i);
	if (m == NULL)
		return;
	m17l_vmsg_heard(&vm, m->id);
	ui_toast(TR(M17A_VMSG_PLAY, "Simulation: nothing is played"));
	ui_dirty();
}

static const char *vm_body(void)
{
	sbuf_t b;
	sb_init(&b, body_text, sizeof body_text);
	sb_str(&b, TR(M17A_VMSG_BODY, "SIMULATION. No audio is recorded or played. Store: "));
	sb_u32(&b, vm.used, 1);
	sb_str(&b, TR(M17A_LQ_OF, " of "));
	sb_u32(&b, M17L_VMSG_POOL, 1);
	sb_str(&b, TR(M17A_BODY_BYTES, " bytes"));
	if (vm.evicted > 0) {
		sb_str(&b, TR(M17A_VMSG_EVICTED, ". Oldest removed: "));
		sb_u32(&b, vm.evicted, 1);
	}
	return body_text;
}

const ui_scr_def_t m17a_vmsg_screen = {
	.name = "m17a-vmsg-sim", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_VMSG_SIM, "Voice messages (sim)"),
	.hint = TRN(HINT_BACK, "Back"), .count = vm_count, .item = vm_item, .select = vm_select, .body = vm_body,
};
#endif

// ======================= Messages =======================
enum { MS_WRITE, MS_QUICK, MS_SENT, MS_STATIONS, MS_SETTINGS, MS_FIXED };
// Rows after the inbox (Session 3 cycle 2), so the messages stay as near the top as they were
#define MS_EXTRAS	(CONFIG_M17LINK_NOTICES || CONFIG_M17LINK_LINKQ || CONFIG_M17LINK_INBOX_ALL || CONFIG_M17LINK_MSG_UX || \
			 CONFIG_M17LINK_VMSG_SIM)
enum {
#if CONFIG_M17LINK_MSG_UX
	MX_CONV,
#endif
#if CONFIG_M17LINK_NOTICES
	MX_NOTICES,
#endif
#if CONFIG_M17LINK_LINKQ
	MX_LINKQ,
#endif
#if CONFIG_M17LINK_INBOX_ALL
	MX_ALL,
#endif
#if CONFIG_M17LINK_VMSG_SIM
	MX_VMSG,
#endif
	MX_N
};

static uint16_t ms_count(void)
{
	m17l_apps_t *a = apps();
	return (uint16_t)(MS_FIXED + (a != NULL ? a->msgr.n_inbox : 0) + MX_N);
}

#if MS_EXTRAS
// The extra row x (MX_*), or -1 for a fixed or inbox row
static int ms_extra(uint16_t i)
{
	m17l_apps_t *a = apps();
	unsigned first = MS_FIXED + (a != NULL ? a->msgr.n_inbox : 0);
	return i >= first ? (int)(i - first) : -1;
}
#endif

// A message's text after "CALL: " in a list row's label, as a preview. With Hebrew, only the label's room left is
// converted: Hebrew takes two bytes a letter and fills the label before the row's width does, so the conversion cuts
// it and marks the cut with an ellipsis (sb_str would cut it silently)
static void label_preview(ui_item_t *it, sbuf_t *b, const char *utf8)
{
	char disp[40];
	size_t cap = sizeof disp;
#if CONFIG_M17LINK_HEBREW
	size_t room = sizeof it->label - strlen(it->label);
	if (room < cap)
		cap = room;
#endif
	TO_DISPLAY(utf8, disp, cap);
	sb_str(b, disp);
	it->flags |= UI_ITEM_PREVIEW;
}

static void ms_item(uint16_t i, ui_item_t *it)
{
	m17l_apps_t *a = apps();
	sbuf_t b;
	switch (i) {
	case MS_WRITE: str_copy(it->label, sizeof it->label, TR(M17A_ROW_WRITE, "Write message")); return;
	case MS_QUICK: str_copy(it->label, sizeof it->label, TR(M17A_ROW_QUICK, "Quick message")); return;
	case MS_SENT:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_SENT, "Sent"));
		sb_init(&b, it->value, sizeof it->value);
		sb_u32(&b, a != NULL ? a->msgr.n_sent : 0, 1);
		return;
	case MS_STATIONS:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_STATIONS, "Stations heard"));
		return;
	case MS_SETTINGS: str_copy(it->label, sizeof it->label, TR(M17A_ROW_SETTINGS, "Sharing and receipts")); return;
	default: break;
	}
#if MS_EXTRAS
	switch (ms_extra(i)) {
#if CONFIG_M17LINK_MSG_UX
	case MX_CONV:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_CONV, "Conversations"));
		return;
#endif
#if CONFIG_M17LINK_NOTICES
	case MX_NOTICES:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_NOTICES, "Notifications"));
		sb_init(&b, it->value, sizeof it->value);
		if (nt_new > 0) {
			sb_u32(&b, nt_new, 1);
			sb_str(&b, TR(M17A_VALUE_NEW_N, " new"));
		}
		return;
#endif
#if CONFIG_M17LINK_LINKQ
	case MX_LINKQ: str_copy(it->label, sizeof it->label, TR(M17A_ROW_LINKQ, "Link quality")); return;
#endif
#if CONFIG_M17LINK_INBOX_ALL
	case MX_ALL: str_copy(it->label, sizeof it->label, TR(M17A_ROW_ALL, "All messages, M17 and DMR")); return;
#endif
#if CONFIG_M17LINK_VMSG_SIM
	case MX_VMSG: str_copy(it->label, sizeof it->label, TR(M17A_ROW_VMSG_SIM, "Voice messages (simulation)")); return;
#endif
	default: break;
	}
#endif
	const m17l_msg_t *m = a != NULL ? m17l_msgr_inbox_at(&a->msgr, (unsigned)(i - MS_FIXED)) : NULL;
	if (m == NULL)
		return;
	char call[12];
	m17l_addr_text(m->peer, call);
	sb_init(&b, it->label, sizeof it->label);
	sb_str(&b, call);
	sb_str(&b, ": ");
	label_preview(it, &b, (m->flags & M17L_MSG_F_STATUS) && m->text[0] == '\0' ? "(status)" : m->text);
	sb_init(&b, it->value, sizeof it->value);
	if (m->flags & M17L_MSG_F_CUT)
		sb_str(&b, TR(M17A_MARK_CUT, "cut "));
	if (m->flags & M17L_MSG_F_UNREAD)
		sb_str(&b, TR(M17A_VALUE_NEW, "new"));
	else
		age_text(&b, m->at_ms);
}

static void ms_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
	switch (i) {
	case MS_WRITE: compose_open(BCAST, ""); return;
	case MS_QUICK: c_dst = BCAST; c_text[0] = '\0'; QK_FOR_MESSAGE(); ui_push(SCR_M17A_QUICK, 0); return;
	case MS_SENT: ui_push(SCR_M17A_SENT, 0); return;
	case MS_STATIONS: ui_push(SCR_M17A_STATIONS, 0); return;
	case MS_SETTINGS: ui_push(SCR_M17A_SET, 0); return;
	default: break;
	}
#if MS_EXTRAS
	switch (ms_extra(i)) {
#if CONFIG_M17LINK_MSG_UX
	case MX_CONV: ui_push(SCR_M17A_CONV, 0); return;
#endif
#if CONFIG_M17LINK_NOTICES
	case MX_NOTICES: ui_push(SCR_M17A_NOTICES, 0); return;
#endif
#if CONFIG_M17LINK_LINKQ
	case MX_LINKQ: ui_push(SCR_M17A_LINKQ, 0); return;
#endif
#if CONFIG_M17LINK_INBOX_ALL
	case MX_ALL: ui_push(SCR_M17A_ALL, 0); return;
#endif
#if CONFIG_M17LINK_VMSG_SIM
	case MX_VMSG: ui_push(SCR_M17A_VMSG, 0); return;
#endif
	default: break;
	}
#endif
	const m17l_msg_t *m = m17l_msgr_inbox_at(&a->msgr, (unsigned)(i - MS_FIXED));
	if (m == NULL)
		return;
	cur_local = m->local;
	m17l_msgr_mark_read(&a->msgr, m->local);
	ui_push(SCR_M17A_READ, 0);
}

static const char *ms_body(void)
{
	m17l_apps_t *a = apps();
	sbuf_t b;
	sb_init(&b, body_text, sizeof body_text);
	if (a == NULL)
		return body_text;
	sb_str(&b, TR(M17A_BODY_INBOX, "Inbox "));
	sb_u32(&b, a->msgr.n_inbox, 1);
	sb_str(&b, TR(M17A_BODY_UNREAD, ", unread "));
	sb_u32(&b, a->msgr.unread, 1);
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_BODY_RAM, "Kept until power-off (RAM)"));
	return body_text;
}

#if CONFIG_M17LINK_MSG_V2
// # on Messages opens the Chats (Phase 19A): the rows stay where they were, so habits and scripts keep working
static void ms_context(uint16_t i)
{
	(void)i;
	ui_push(SCR_M17A_CHATS, 0);
}
#endif

const ui_scr_def_t m17a_msgs_screen = {
	.name = "m17a-msgs", .flags = SF_LIST | SF_FIELD, .prefix = TRN(M17A_TITLE_MSGS, "Messages"),
#if CONFIG_M17LINK_MSG_V2
	.hint = TRN(M17A_V2_HINT_MSGS, "# Chats  Back"), .context = ms_context,
#else
	.hint = TRN(HINT_BACK, "Back"),
#endif
	.count = ms_count, .item = ms_item, .select = ms_select, .body = ms_body,
};

// ======================= one message =======================
static const m17l_msg_t *cur(bool *sent)
{
	m17l_apps_t *a = apps();
	if (a == NULL)
		return NULL;
	for (unsigned i = 0; i < a->msgr.n_sent; i++)
		if (a->msgr.sent[i].local == cur_local) {
			*sent = true;
			return &a->msgr.sent[i];
		}
	*sent = false;
	return m17l_msgr_find(&a->msgr, cur_local);
}

static uint16_t rd_count(void)
{
	bool sent;
	return cur(&sent) != NULL ? 3 : 0;
}

static void rd_item(uint16_t i, ui_item_t *it)
{
	bool sent;
	const m17l_msg_t *m = cur(&sent);
	if (m == NULL)
		return;
	if (i == 0)
		str_copy(it->label, sizeof it->label, sent ? TR(M17A_ROW_RESEND, "Send again") : TR(M17A_ROW_REPLY, "Reply"));
	else if (i == 1)
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_REPLY_QUICK, "Quick reply"));
	else
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_DELETE, "Delete"));
	if (i == 1 && sent)
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_WRITE_TO, "Write to this station"));
}

#if CONFIG_M17LINK_MSG_UX
static uint32_t rd_delete_ok;		// the message whose Delete was selected once
#endif

static void rd_select(uint16_t i, bool hold)
{
	(void)hold;
	bool sent;
	m17l_apps_t *a = apps();
	const m17l_msg_t *m = cur(&sent);
	if (m == NULL || a == NULL)
		return;
#if CONFIG_M17LINK_MSG_UX
	if (i != 2)
		rd_delete_ok = 0;
#endif
	if (i == 0 && sent) {
		ui_toast(m17l_msgr_resend(&a->msgr, m->local) ? TR(M17A_TOAST_RESENT, "Sending again") :
			TR(M17A_TOAST_NO_RESEND, "Not now: it is under way or delivered"));
	} else if (i == 0) {
		compose_open(m->peer, "");
	} else if (i == 1) {
		c_dst = m->peer;
		c_text[0] = '\0';
		QK_FOR_MESSAGE();
		ui_push(sent ? SCR_M17A_COMPOSE : SCR_M17A_QUICK, 0);
	} else {
#if CONFIG_M17LINK_MSG_UX
		// Two Selects: one press never deletes a message
		if (rd_delete_ok != m->local) {
			rd_delete_ok = m->local;
			ui_toast(TR(M17A_TOAST_DELETE_ASK, "Select Delete again to delete this message"));
			return;
		}
		rd_delete_ok = 0;
#endif
		m17l_msgr_delete(&a->msgr, m->local);
		ui_pop();
		ui_toast(TR(M17A_TOAST_DELETED, "Deleted"));
	}
}

static const char *rd_body(void)
{
	bool sent;
	const m17l_msg_t *m = cur(&sent);
	sbuf_t b;
	char call[12], disp[M17L_MSGR_TEXT + 1];
	sb_init(&b, body_text, sizeof body_text);
	if (m == NULL) {
		sb_str(&b, TR(M17A_GONE, "This message is gone"));
		return body_text;
	}
	m17l_addr_text(m->peer, call);
	sb_str(&b, sent ? TR(M17A_TO, "To ") : TR(M17A_FROM, "From "));
	sb_str(&b, call);
	sb_str(&b, ", ");
	age_text(&b, m->at_ms);
	sb_str(&b, TR(M17A_AGO, " ago"));
	sb_str(&b, m->via == M17L_VIA_VOICE || (m->flags & M17L_MSG_F_VOICE) ? TR(M17A_VIA_VOICE, ", in voice") :
		(m->flags & M17L_MSG_F_SMS) ? TR(M17A_VIA_SMS, ", M17 SMS") : TR(M17A_VIA_PACKET, ", packet"));
	if (sent) {
		sb_str(&b, ", ");
		sb_str(&b, msg_status(m));
	}
	sb_chr(&b, '\n');
#if CONFIG_M17LINK_MSG_UX
	// Why it was not sent first: the body is cut at the screen's end, and this is what the operator came to read
	if (sent && m->state == M17L_MSG_FAILED) {
		sb_str(&b, TR(M17A_DET_RESULT, "Result: "));
		sb_str(&b, why_detail(m->why));
		sb_chr(&b, '\n');
	}
#endif
	if (m->flags & M17L_MSG_F_STATUS) {
		sb_str(&b, TR(M17A_STATUS, "Status "));
		sb_u32(&b, m->code, 1);
		sb_str(&b, ": ");
	}
	TO_DISPLAY(m->text, disp, sizeof disp);
	sb_str(&b, disp);
	if (m->flags & M17L_MSG_F_CUT) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_READ_CUT, "The end of this message is missing because it was longer than this radio stores."));
	}
	if (m->flags & M17L_MSG_F_LONG) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_READ_LONG, "Sent as M17 SMS because it is over 80 bytes, so no delivery receipt can arrive."));
	}
#if CONFIG_M17LINK_MSG_UX
	// Details (Phase 11): the size, and what is known about the receipt. Only what the messenger records
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_DET_SIZE, "Size: "));
	sb_u32(&b, (uint32_t)strlen(m->text), 1);
	sb_str(&b, TR(M17A_BODY_BYTES, " bytes"));
	if (sent) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_DET_RECEIPT, "Receipt: "));
		if (m->flags & M17L_MSG_F_ACKREQ)
			sb_str(&b, m->state == M17L_MSG_DELIVERED ? TR(M17A_DET_RCPT_GOT, "received from the station") :
				TR(M17A_DET_RCPT_ASKED, "asked for, none yet"));
		else
			sb_str(&b, m->peer == BCAST ? TR(M17A_DET_RCPT_BCAST, "none for messages to everyone") :
				TR(M17A_DET_RCPT_NONE, "not asked for"));
		if (m->state == M17L_MSG_SENT && !(m->flags & M17L_MSG_F_ACKREQ)) {
			// sent means the radio finished transmitting here, nothing more
			sb_chr(&b, '\n');
			sb_str(&b, m->peer == BCAST ? TR(M17A_DET_SENT_BCAST, "Transmitted. Messages to everyone get no receipt.") :
				TR(M17A_DET_SENT_LOCAL, "Transmitted. No receipt was asked for, so delivery is not known."));
		}
		if (msg_receipt_wait(m) == 0) {
			sb_chr(&b, '\n');
			sb_str(&b, TR(M17A_DET_UNKNOWN, "No receipt so far. It can still arrive with the station's next transmission. The radio does not send the message again by itself."));
		}
	}
#endif
#if CONFIG_M17LINK_LINKQ
	// The messenger keeps no reception figures per message yet (SESSION3_REQUESTS S2-11): said, not guessed
	if (!sent) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_LQ_MSG_NR, "Reception of this message: not reported"));
	}
#endif
	return body_text;
}

#if CONFIG_M17LINK_MSG_UX
// Each visit asks again: a Delete selected once, then left, must not delete on the next visit's first Select
static void rd_enter(void) { rd_delete_ok = 0; }
#endif

const ui_scr_def_t m17a_read_screen = {
	.name = "m17a-read", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_READ, "Message"),
	.hint = TRN(HINT_BACK, "Back"), .count = rd_count, .item = rd_item, .select = rd_select, .body = rd_body,
#if CONFIG_M17LINK_MSG_UX
	.enter = rd_enter,
#endif
};

#if CONFIG_M17LINK_INBOX_ALL
// ======================= all messages: M17 and DMR in one list (an option) =======================
// One list, newest first, of the M17 messenger's inbox and RadioFoundry's DMR inbox, each row tagged with its
// network. The two stay apart: nothing is copied between them, OK opens a message in its own network's screen and a
// reply goes back the way it came. # cycles the filter: All, M17 only, DMR only. The order is a byte a row, made when
// the list is counted (both inboxes are short: 12 M17 messages and the DMR store's few)
#define IA_MAX		40u
#define IA_DMR		0x80u		// an order byte's network bit: DMR (the rest is the index in that inbox)
enum { IA_ALL, IA_M17, IA_DMR_ONLY, IA_N };
static uint8_t ia_filter;
static uint8_t ia_order[IA_MAX];
static uint8_t ia_n;

static uint32_t ia_m17_age(const m17l_msg_t *m)
{
	m17l_apps_t *a = apps();
	return a != NULL ? a->ops.now_ms(a->ops.ctx) - m->at_ms : 0;
}

// The DMR message's age, read through the shared scratch (the UI task's only; nothing else runs between the read
// and the use)
static bool ia_dmr(uint16_t i, uint32_t *age)
{
	if (!(ui_svc_features() & UI_FEAT_SMS) || !ui_svc_msg_get(i, &ui_message_scratch))
		return false;
	*age = ui_message_scratch.age_ms;
	return true;
}

static uint16_t ia_count(void)
{
	m17l_apps_t *a = apps();
	unsigned nm = a != NULL && ia_filter != IA_DMR_ONLY ? a->msgr.n_inbox : 0;
	unsigned nd = ia_filter != IA_M17 && (ui_svc_features() & UI_FEAT_SMS) ? ui_svc_msg_count() : 0;
	unsigned im = 0, id = 0;
	ia_n = 0;
	// Both inboxes are newest first: merge them by age
	while (ia_n < IA_MAX && (im < nm || id < nd)) {
		uint32_t am = UINT32_MAX, ad = UINT32_MAX;
		const m17l_msg_t *m = im < nm ? m17l_msgr_inbox_at(&a->msgr, im) : NULL;
		if (m != NULL)
			am = ia_m17_age(m);
		if (id < nd && !ia_dmr((uint16_t)id, &ad))
			nd = id;		// the DMR store changed under us: stop at what was read
		if (m == NULL && id >= nd)
			break;
		if (m != NULL && (id >= nd || am <= ad))
			ia_order[ia_n++] = (uint8_t)im++;
		else
			ia_order[ia_n++] = (uint8_t)(IA_DMR | id++);
	}
	return ia_n;
}

static void ia_item(uint16_t i, ui_item_t *it)
{
	if (i >= ia_n)
		return;
	sbuf_t b;
	uint8_t o = ia_order[i];
	sb_init(&b, it->label, sizeof it->label);
	if (o & IA_DMR) {
		ui_msg_t *d = &ui_message_scratch;
		if (!ui_svc_msg_get(o & ~IA_DMR, d))
			return;
		sb_str(&b, "DMR ");
		if (d->name[0] != '\0')
			sb_str(&b, d->name);
		else
			sb_u32(&b, d->src, 1);
		sb_str(&b, ": ");
		label_preview(it, &b, d->text);	// cut at the end with an ellipsis, as the M17 rows
		sb_init(&b, it->value, sizeof it->value);
		if (d->unread)
			sb_str(&b, TR(M17A_VALUE_NEW, "new"));
		else
			age_text(&b, apps() != NULL ? apps()->ops.now_ms(apps()->ops.ctx) - d->age_ms : 0);
		return;
	}
	m17l_apps_t *a = apps();
	const m17l_msg_t *m = a != NULL ? m17l_msgr_inbox_at(&a->msgr, o) : NULL;
	if (m == NULL)
		return;
	char call[12];
	m17l_addr_text(m->peer, call);
	sb_str(&b, "M17 ");
	sb_str(&b, call);
	sb_str(&b, ": ");
	label_preview(it, &b, (m->flags & M17L_MSG_F_STATUS) && m->text[0] == '\0' ? "(status)" : m->text);
	sb_init(&b, it->value, sizeof it->value);
	if (m->flags & M17L_MSG_F_CUT)
		sb_str(&b, TR(M17A_MARK_CUT, "cut "));
	if (m->flags & M17L_MSG_F_UNREAD)
		sb_str(&b, TR(M17A_VALUE_NEW, "new"));
	else
		age_text(&b, m->at_ms);
}

static void ia_select(uint16_t i, bool hold)
{
	(void)hold;
	if (i >= ia_n)
		return;
	uint8_t o = ia_order[i];
	if (o & IA_DMR) {
		ui_push(SCR_MESSAGE, (uint16_t)(o & ~IA_DMR));	// RadioFoundry's own DMR message screen, its reply path
		return;
	}
	m17l_apps_t *a = apps();
	const m17l_msg_t *m = a != NULL ? m17l_msgr_inbox_at(&a->msgr, o) : NULL;
	if (m == NULL)
		return;
	cur_local = m->local;
	m17l_msgr_mark_read(&a->msgr, m->local);
	ui_push(SCR_M17A_READ, 0);
}

static void ia_context(uint16_t i)
{
	(void)i;
	ia_filter = (uint8_t)((ia_filter + 1u) % IA_N);
	ui_dirty();
}

static const char *ia_body(void)
{
	if (ia_n != 0)
		return NULL;
	return TR(M17A_IA_EMPTY, "No messages");
}

// The title's name part: the filter
static const char *ia_title(void)
{
	static const char *const tag[] = { NULL, "M17", "DMR" };
	return tag[ia_filter];
}

const ui_scr_def_t m17a_all_screen = {
	.name = "m17a-all", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_ALL, "All messages"),
	.hint = TRN(M17A_HINT_ALL, "OK open  # M17/DMR  Back"), .count = ia_count, .item = ia_item, .select = ia_select,
	.context = ia_context, .body = ia_body, .title = ia_title,
};
#endif


#if CONFIG_M17LINK_MSG_UX
// ======================= conversations (Phase 11) =======================
// One row per station, newest first: the newest message with it (sent or received), its unread count. A row is a
// byte: the index of that newest message in the inbox, or in Sent with CV_SENT. Built when the list is counted; the
// stores are short (12 + 8 messages). The M17 inbox and Sent stay as they are: this is another view of them
#define CV_MAX		(M17L_MSGR_INBOX + M17L_MSGR_SENT)
#define CV_SENT		0x80u
static uint8_t cv_row[CV_MAX];
static uint8_t cv_n;
static uint64_t th_peer;			// the station the thread shows

static const m17l_msg_t *cv_msg(uint8_t r)
{
	m17l_apps_t *a = apps();
	if (a == NULL)
		return NULL;
	return (r & CV_SENT) ? m17l_msgr_sent_at(&a->msgr, r & 0x7Fu) : m17l_msgr_inbox_at(&a->msgr, r);
}

// m arrived or went out after n. A signed difference of the two stamps, not their ages: it holds across the
// 32-bit wrap and when the clock is behind a stamp (the simulator restarts its clock between flows)
static bool cv_newer(const m17l_msg_t *m, const m17l_msg_t *n)
{
	return (int32_t)(m->at_ms - n->at_ms) > 0;
}

static uint16_t cv_count(void)
{
	m17l_apps_t *a = apps();
	cv_n = 0;
	if (a == NULL)
		return 0;
	unsigned total = a->msgr.n_inbox + a->msgr.n_sent;
	for (unsigned k = 0; k < total; k++) {
		uint8_t r = k < a->msgr.n_inbox ? (uint8_t)k : (uint8_t)(CV_SENT | (k - a->msgr.n_inbox));
		const m17l_msg_t *m = cv_msg(r);
		if (m == NULL || m->peer == BCAST)
			continue;
		unsigned j = 0;
		while (j < cv_n && cv_msg(cv_row[j])->peer != m->peer)
			j++;
		if (j == cv_n)
			cv_row[cv_n++] = r;
		else if (cv_newer(m, cv_msg(cv_row[j])))
			cv_row[j] = r;
	}
	// Newest first (a few rows: insertion sort)
	for (unsigned i = 1; i < cv_n; i++)
		for (unsigned j = i; j > 0 && cv_newer(cv_msg(cv_row[j]), cv_msg(cv_row[j - 1])); j--) {
			uint8_t t = cv_row[j];
			cv_row[j] = cv_row[j - 1];
			cv_row[j - 1] = t;
		}
	return cv_n;
}

static unsigned cv_unread(uint64_t peer)
{
	m17l_apps_t *a = apps();
	unsigned n = 0;
	for (unsigned i = 0; a != NULL && i < a->msgr.n_inbox; i++)
		if (a->msgr.inbox[i].peer == peer && (a->msgr.inbox[i].flags & M17L_MSG_F_UNREAD))
			n++;
	return n;
}

static void cv_item(uint16_t i, ui_item_t *it)
{
	const m17l_msg_t *m = i < cv_n ? cv_msg(cv_row[i]) : NULL;
	if (m == NULL)
		return;
	char call[12];
	sbuf_t b;
	m17l_addr_text(m->peer, call);
	sb_init(&b, it->label, sizeof it->label);
	sb_str(&b, call);
	sb_str(&b, ": ");
	if (cv_row[i] & CV_SENT)
		sb_str(&b, TR(M17A_CV_ME, "Me: "));
	label_preview(it, &b, (m->flags & M17L_MSG_F_STATUS) && m->text[0] == '\0' ? "(status)" : m->text);
	sb_init(&b, it->value, sizeof it->value);
	unsigned un = cv_unread(m->peer);
	if (un > 0) {
		sb_u32(&b, un, 1);
		sb_str(&b, TR(M17A_VALUE_NEW_N, " new"));
	} else if (cv_row[i] & CV_SENT) {
		sb_str(&b, msg_status(m));
		if (m->state == M17L_MSG_FAILED)
			it->flags |= UI_ITEM_WARN;
	} else {
		age_text(&b, m->at_ms);
	}
}

static void cv_select(uint16_t i, bool hold)
{
	(void)hold;
	const m17l_msg_t *m = i < cv_n ? cv_msg(cv_row[i]) : NULL;
	if (m == NULL)
		return;
	th_peer = m->peer;
	ui_push(SCR_M17A_THREAD, 0);
}

static const char *cv_body(void)
{
	sbuf_t b;
	sb_init(&b, body_text, sizeof body_text);
	if (cv_n == 0)
		sb_str(&b, TR(M17A_CV_NONE, "No conversations yet. Messages to everyone are in the inbox and in Sent."));
	return body_text;
}

const ui_scr_def_t m17a_conv_screen = {
	.name = "m17a-conv", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_CONV, "Conversations"),
	.hint = TRN(HINT_BACK, "Back"), .count = cv_count, .item = cv_item, .select = cv_select, .body = cv_body,
};

// ======================= one conversation =======================
// Reply and Quick reply first, then every message with th_peer, oldest first (it reads like a chat). Rows after
// the first two are bytes as in the conversation list
#define TH_FIXED	2u
static uint8_t th_row[CV_MAX];
static uint8_t th_n;

static uint16_t th_count(void)
{
	m17l_apps_t *a = apps();
	th_n = 0;
	if (a == NULL)
		return TH_FIXED;
	unsigned total = a->msgr.n_inbox + a->msgr.n_sent;
	for (unsigned k = 0; k < total; k++) {
		uint8_t r = k < a->msgr.n_inbox ? (uint8_t)k : (uint8_t)(CV_SENT | (k - a->msgr.n_inbox));
		const m17l_msg_t *m = cv_msg(r);
		if (m != NULL && m->peer == th_peer)
			th_row[th_n++] = r;
	}
	// Oldest first
	for (unsigned i = 1; i < th_n; i++)
		for (unsigned j = i; j > 0 && cv_newer(cv_msg(th_row[j - 1]), cv_msg(th_row[j])); j--) {
			uint8_t t = th_row[j];
			th_row[j] = th_row[j - 1];
			th_row[j - 1] = t;
		}
	return (uint16_t)(TH_FIXED + th_n);
}

static void th_item(uint16_t i, ui_item_t *it)
{
	if (i == 0) {
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_REPLY, "Reply"));
		return;
	}
	if (i == 1) {
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_REPLY_QUICK, "Quick reply"));
		return;
	}
	unsigned k = i - TH_FIXED;
	const m17l_msg_t *m = k < th_n ? cv_msg(th_row[k]) : NULL;
	if (m == NULL)
		return;
	sbuf_t b;
	sb_init(&b, it->label, sizeof it->label);
	if (th_row[k] & CV_SENT)
		sb_str(&b, TR(M17A_CV_ME, "Me: "));
	label_preview(it, &b, (m->flags & M17L_MSG_F_STATUS) && m->text[0] == '\0' ? "(status)" : m->text);
	sb_init(&b, it->value, sizeof it->value);
	if (th_row[k] & CV_SENT) {
		sb_str(&b, msg_status(m));
		if (m->state == M17L_MSG_FAILED)
			it->flags |= UI_ITEM_WARN;
	} else if (m->flags & M17L_MSG_F_UNREAD) {
		sb_str(&b, TR(M17A_VALUE_NEW, "new"));
	} else {
		age_text(&b, m->at_ms);
	}
}

static void th_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
	if (i == 0) {
		compose_open(th_peer, "");
		return;
	}
	if (i == 1) {
		c_dst = th_peer;
		c_text[0] = '\0';
		QK_FOR_MESSAGE();
		ui_push(SCR_M17A_QUICK, 0);
		return;
	}
	unsigned k = i - TH_FIXED;
	const m17l_msg_t *m = k < th_n ? cv_msg(th_row[k]) : NULL;
	if (m == NULL)
		return;
	cur_local = m->local;
	if (!(th_row[k] & CV_SENT))
		m17l_msgr_mark_read(&a->msgr, m->local);
	ui_push(SCR_M17A_READ, 0);
}

static const char *th_title(void)
{
	static char t[12];
	m17l_addr_text(th_peer, t);
	return t;
}

const ui_scr_def_t m17a_thread_screen = {
	.name = "m17a-thread", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_CONV, "Conversations"),
	.hint = TRN(HINT_BACK, "Back"), .count = th_count, .item = th_item, .select = th_select, .title = th_title,
};
#endif

// ======================= sent =======================
static uint16_t se_count(void)
{
	m17l_apps_t *a = apps();
	return a != NULL ? a->msgr.n_sent : 0;
}

static void se_item(uint16_t i, ui_item_t *it)
{
	m17l_apps_t *a = apps();
	const m17l_msg_t *m = a != NULL ? m17l_msgr_sent_at(&a->msgr, i) : NULL;
	if (m == NULL)
		return;
	char call[12];
	sbuf_t b;
	m17l_addr_text(m->peer, call);
	sb_init(&b, it->label, sizeof it->label);
	sb_str(&b, call);
	sb_str(&b, ": ");
	label_preview(it, &b, m->text);
	sb_init(&b, it->value, sizeof it->value);
	if (m->flags & M17L_MSG_F_LONG)
		sb_str(&b, TR(M17A_MARK_SMS, "SMS "));
	sb_str(&b, msg_status(m));
	if (m->state == M17L_MSG_FAILED)
		it->flags |= UI_ITEM_WARN;
}

static void se_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	const m17l_msg_t *m = a != NULL ? m17l_msgr_sent_at(&a->msgr, i) : NULL;
	if (m == NULL)
		return;
	cur_local = m->local;
	ui_push(SCR_M17A_READ, 0);
}

const ui_scr_def_t m17a_sent_screen = {
	.name = "m17a-sent", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_SENT, "Sent"), .empty = TRN(M17A_EMPTY_SENT, "Nothing sent yet"),
	.hint = TRN(HINT_BACK, "Back"), .count = se_count, .item = se_item, .select = se_select,
};

// ======================= write =======================
enum { CO_TO, CO_TEXT, CO_ROUTE, CO_RECEIPT, CO_SEND, CO_N };

#if CONFIG_M17LINK_MSG_UX
// With text, a last row discards it (and the draft): two Selects, so one press never loses a message
#define CO_DISCARD	CO_N
static uint16_t co_count(void) { return CO_N + (c_text[0] != '\0'); }
#else
static uint16_t co_count(void) { return CO_N; }
#endif

static void co_item(uint16_t i, ui_item_t *it)
{
	m17l_apps_t *a = apps();
	char call[12], disp[44];
	switch (i) {
	case CO_TO:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_TO, "To"));
		m17l_addr_text(c_dst, call);
		str_copy(it->value, sizeof it->value, c_dst == BCAST ? TR(M17A_EVERYONE, "Everyone") : call);
		break;
	case CO_TEXT:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_TEXT, "Text"));
		TO_DISPLAY(c_text[0] ? c_text : "-", disp, sizeof disp);
		str_copy(it->value, sizeof it->value, disp);
		break;
	case CO_ROUTE:
#if CONFIG_M17LINK_MENU
		// Not "Send": that is the last row's action (Session 3 menu audit)
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_DELIVERY, "Deliver"));
		str_copy(it->value, sizeof it->value, c_via == M17L_VIA_VOICE ? TR(M17A_DELIVERY_VOICE, "With my next PTT") :
			TR(M17A_DELIVERY_PACKET, "Now, as data"));
#else
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_ROUTE, "Send"));
		str_copy(it->value, sizeof it->value, c_via == M17L_VIA_VOICE ? TR(M17A_ROUTE_VOICE, "with my next PTT") :
			TR(M17A_ROUTE_PACKET, "now, as a packet"));
#endif
		break;
	case CO_RECEIPT:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_RECEIPT, "Ask for a receipt"));
		str_copy(it->value, sizeof it->value, c_dst == BCAST ? "-" : a != NULL && a->msgr.set.ask_receipt ?
			TR(M17A_VALUE_YES, "Yes") : TR(M17A_VALUE_NO, "No"));
		break;
#if CONFIG_M17LINK_MSG_UX
	case CO_DISCARD:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_DISCARD, "Discard message"));
		break;
#endif
	default:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_SEND, "Send"));
		if (c_text[0] == '\0')
			it->flags |= UI_ITEM_DIM;
		break;
	}
}

static void co_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
#if CONFIG_M17LINK_MSG_UX
	if (i == CO_DISCARD) {
		if (!c_discard_ok) {
			c_discard_ok = true;
			ui_toast(TR(M17A_TOAST_DISCARD_ASK, "Select Discard again to delete this message"));
			return;
		}
		c_discard_ok = false;
		c_text[0] = '\0';
		if (d_dst == c_dst)
			d_text[0] = '\0';
		ui_pop();
		ui_toast(TR(M17A_TOAST_DISCARDED, "Message discarded"));
		return;
	}
	c_discard_ok = false;
#endif
	switch (i) {
	case CO_TO: to_for = 0; ui_push(SCR_M17A_TO, 0); return;
	case CO_TEXT:
#if CONFIG_M17LINK_INPUT
		input_open();	// Hebrew and English, the cursor anywhere (m17h_input.h)
		return;
#endif
		TO_DISPLAY(c_text, c_edit, sizeof c_edit);
#if CONFIG_M17LINK_HEBREW
		// The radio's editor types Latin letters only and moves a byte at a time: it must not cut a Hebrew letter
		if (m17h_disp_has_rtl(c_edit)) {
			ui_toast(TR(M17A_TOAST_HEB_EDIT, "Hebrew text cannot be edited on the radio. Send it, or write a new one"));
			return;
		}
#endif
		ui_menus_m17a_text(c_edit, 60, false, text_kept);
		return;
	case CO_ROUTE: c_via = c_via == M17L_VIA_VOICE ? M17L_VIA_PACKET : M17L_VIA_VOICE; ui_dirty(); return;
	case CO_RECEIPT: a->msgr.set.ask_receipt = !a->msgr.set.ask_receipt; ui_dirty(); return;
	default: break;
	}
	if (c_text[0] == '\0') {
		ui_toast(TR(M17A_TOAST_EMPTY, "Write the text first"));
		return;
	}
	if (a->ops.own(a->ops.ctx) == 0) {
		ui_toast(TR(M17A_TOAST_NOT_M17, "Needs an M17 channel and your callsign"));
		return;
	}
	// Over the VD limit (80 bytes; only with the long store): plain M17 SMS, which cannot ask for a receipt. Never
	// dropped silently: the operator is told, and a requested receipt needs a second Send to go without one
	switch (m17l_msgr_route(&a->msgr, c_dst, c_text, (m17l_via_t)c_via)) {
	case M17L_ROUTE_TOO_LONG:
		toast_too_long();
		return;
	case M17L_ROUTE_LONG_NO_VOICE:
		ui_toast(TR(M17A_TOAST_LONG_VOICE, "Voice carries 80 bytes at most. Choose Deliver now, as data, to send it as SMS"));
		return;
	case M17L_ROUTE_LONG_NEEDS_OK:
		if (!c_long_ok) {
			c_long_ok = true;
			ui_toast(TR(M17A_TOAST_LONG_CONFIRM, "Over 80 bytes goes as M17 SMS without a receipt. Select Send again to send it"));
			return;
		}
		break;
	default:
		break;
	}
	uint32_t l = m17l_msgr_send_text_opts(&a->msgr, c_dst, c_text, (m17l_via_t)c_via, c_long_ok ? M17L_SEND_NO_RECEIPT_OK : 0u);
	c_long_ok = false;
	const m17l_msg_t *m = l ? m17l_msgr_find(&a->msgr, l) : NULL;
	ui_pop();
#if CONFIG_M17LINK_MSG_UX
	static char why_t[112];	// the toast keeps the pointer
	if (m != NULL && m->state == M17L_MSG_FAILED && m->why != M17L_WHY_NONE) {
		sbuf_t wb;
		sb_init(&wb, why_t, sizeof why_t);
		sb_str(&wb, TR(M17A_TOAST_NOT_SENT_WHY, "Not sent: "));
		sb_str(&wb, why_word(m->why));
		// sending again can help only when the cause may pass (as the old toast said); not for a setting or the text
		if (m->why != M17L_WHY_IDENTITY && m->why != M17L_WHY_DESTINATION && m->why != M17L_WHY_INHIBIT &&
		    m->why != M17L_WHY_MODE && m->why != M17L_WHY_TOO_LONG)
			sb_str(&wb, TR(M17A_TOAST_RETRY, " (Sent > Send again)"));
		ui_toast(why_t);
	} else
#endif
	if (m == NULL || m->state == M17L_MSG_FAILED)
		ui_toast(TR(M17A_TOAST_NOT_SENT, "Not sent: the radio refused (Sent > Send again)"));
	else if (m->state == M17L_MSG_QUEUED)
		ui_toast(TR(M17A_TOAST_QUEUED, "Goes out with your next 1600 PTT"));
	else
		ui_toast(TR(M17A_TOAST_SENDING, "Sending"));
#if CONFIG_M17LINK_MSG_UX
	if (m != NULL && d_dst == c_dst)
		d_text[0] = '\0';	// the draft went out (a refused one stays in Sent, Send again)
#endif
	c_text[0] = '\0';
}

static const char *co_body(void)
{
	sbuf_t b;
	sb_init(&b, body_text, sizeof body_text);
	sb_str(&b, c_via == M17L_VIA_VOICE ? TR(M17A_BODY_VOICE, "Rides in the data half of your next M17 1600 voice transmission.") :
		TR(M17A_BODY_PACKET, "A packet now, after a clear-channel check. Plain text without receipt is M17 SMS."));
	// The size, against this build's limits: the VD message (80) and the store (M17L_MSGR_TEXT)
	size_t n = strlen(c_text);
	sb_chr(&b, '\n');
	sb_u32(&b, (uint32_t)n, 1);
	sb_chr(&b, '/');
	sb_u32(&b, M17L_MSGR_TEXT, 1);
	sb_str(&b, TR(M17A_BODY_BYTES, " bytes"));
	if (n > M17L_VD_TEXT_MAX) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_BODY_LONG, "Over 80 bytes goes as M17 SMS, without a delivery receipt."));
	}
	return body_text;
}

const ui_scr_def_t m17a_compose_screen = {
	.name = "m17a-write", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_WRITE, "Write"),
	.hint = TRN(HINT_BACK, "Back"), .count = co_count, .item = co_item, .select = co_select, .body = co_body,
};

#if CONFIG_M17LINK_INPUT
// ======================= the keypad editor (Hebrew and English) =======================
// Multi-tap typing with a cursor (core/ui/m17h_input.h). The text stays logical UTF-8 from the first key to the
// messenger: only this screen's drawing reorders a copy of each line. One editor, used by the UI task only, so its
// state and work arrays are static (the UI task's stack has about 400 bytes to spare)
#define IN_CAP		(M17L_MSGR_TEXT < M17H_IN_CAP_MAX ? M17L_MSGR_TEXT : M17H_IN_CAP_MAX)
#define IN_LINES	24		// more than the longest text can wrap to (160 bytes over 25-column lines)
static m17h_in_t in_ed;
static uint8_t in_lang = M17H_LANG_HE;	// the language the next editor starts in: the last one used
static uint8_t in_layout = CONFIG_M17LINK_INPUT_LAYOUT;	// M17H_LAYOUT_*: the Messages settings can change it
static bool in_auto_final = true;	// final letters at word ends, written by the editor
static uint8_t in_at[IN_LINES + 1];	// each drawn line's first byte, and the end
static uint16_t in_cp[M17H_LINE_MAX];
static uint8_t in_lv[M17H_LINE_MAX], in_ord[M17H_LINE_MAX], in_off[M17H_LINE_MAX + 1];

#if CONFIG_M17LINK_QUICK_EDIT
static int8_t in_quick = -1;		// the editor writes this quick reply (its own byte limit), not the message
#define IN_QUICK()	(in_quick >= 0)
#else
#define IN_QUICK()	false
#endif
#if CONFIG_M17LINK_MSG_V2
static bool in_search;			// the editor writes the Chats' search text (Phase 19A): no draft, nothing sent
static void v2_search_done(const char *utf8);
#define IN_SEARCH()	in_search
#else
#define IN_SEARCH()	false
#endif

static void input_open(void)
{
#if CONFIG_M17LINK_QUICK_EDIT
	in_quick = -1;
#endif
#if CONFIG_M17LINK_MSG_V2
	in_search = false;
#endif
	if (!m17h_in_init(&in_ed, c_text, IN_CAP, in_layout))
		m17h_in_init(&in_ed, NULL, IN_CAP, in_layout);	// cannot happen: c_text holds at most IN_CAP bytes
	in_ed.lang = in_lang;
	in_ed.auto_final = in_auto_final;
	ui_push(SCR_M17A_INPUT, 0);
}

#if CONFIG_M17LINK_MSG_UX
// The draft into Write's text, its words finished (final letters) by the editor, which is closed at this point
static void draft_restore(void)
{
	if (m17h_in_init(&in_ed, d_text, IN_CAP, in_layout)) {
		in_ed.auto_final = in_auto_final;
		m17h_in_finish(&in_ed);
		str_copy(c_text, sizeof c_text, in_ed.buf);
	}
}
#endif

#if CONFIG_M17LINK_QUICK_EDIT
// Edit one of the radio's own quick replies: the same editor, with the messenger's quick reply limit
static void input_open_quick(unsigned slot)
{
	m17l_apps_t *a = apps();
	if (a == NULL || slot >= M17L_MSGR_QUICK)
		return;
	in_quick = (int8_t)slot;
#if CONFIG_M17LINK_MSG_V2
	in_search = false;
#endif
	if (!m17h_in_init(&in_ed, a->msgr.quick[slot], M17L_MSGR_QUICK_LEN, in_layout))
		m17h_in_init(&in_ed, NULL, M17L_MSGR_QUICK_LEN, in_layout);
	in_ed.lang = in_lang;
	in_ed.auto_final = in_auto_final;
	ui_push(SCR_M17A_INPUT, 0);
}
#endif

#if CONFIG_M17LINK_MSG_V2
// Type the search text of the Chats: the same editor, a quick reply's limit, empty at the start
static void input_open_search(void)
{
#if CONFIG_M17LINK_QUICK_EDIT
	in_quick = -1;
#endif
	in_search = true;
	m17h_in_init(&in_ed, NULL, M17L_MSGR_QUICK_LEN, in_layout);
	in_ed.lang = in_lang;
	in_ed.auto_final = false;		// a search matches what was typed
	ui_push(SCR_M17A_INPUT, 0);
}
#endif

// The paragraph's direction: its first strong character's, else the input language's (an empty Hebrew text starts
// at the right)
static int in_base(void)
{
	for (uint8_t i = 0; i < in_ed.len; ) {
		int n;
		uint32_t cp = m17h_utf8_decode(in_ed.buf + i, in_ed.len - i, &n);
		uint8_t c = m17h_class(cp);
		if (c == M17H_L)
			return 0;
		if (c == M17H_R)
			return 1;
		i = (uint8_t)(i + n);
	}
	return in_ed.lang == M17H_LANG_HE;
}

// Wrap the text into lines of cols characters, breaking after the last space that fits. Returns the line count
static uint8_t in_wrap(uint8_t cols)
{
	uint8_t lines = 0, i = 0;
	in_at[0] = 0;
	while (i < in_ed.len && lines < IN_LINES) {
		uint8_t start = i, chars = 0, brk = 0;
		while (i < in_ed.len && chars < cols) {
			int n;
			m17h_utf8_decode(in_ed.buf + i, in_ed.len - i, &n);
			i = (uint8_t)(i + n);
			chars++;
			if (in_ed.buf[i - n] == ' ')
				brk = i;
		}
		if (i < in_ed.len && brk > start)
			i = brk;
		in_at[++lines] = i;
	}
	if (lines == 0)
		in_at[++lines] = 0;
	// A cursor at the end of a full line goes to the start of a new one
	if (in_ed.cur == in_ed.len && in_ed.len > 0 && lines < IN_LINES) {
		uint8_t chars = 0;
		for (uint8_t k = in_at[lines - 1]; k < in_ed.len; chars++) {
			int n;
			m17h_utf8_decode(in_ed.buf + k, in_ed.len - k, &n);
			k = (uint8_t)(k + n);
		}
		if (chars >= cols)
			in_at[++lines] = in_ed.len;
	}
	return lines;
}

// One line, cell by cell in visual order: the open character on the focus color, the cursor as a bar. Drawing each
// cell where the levels put it keeps the cursor and the letters in step whatever the line mixes
static void in_line(const font_t *f, int x_left, int x_right, int y, uint8_t from, uint8_t to, int base, bool caret)
{
	int n = 0;
	for (uint8_t i = from; i < to && n < M17H_LINE_MAX; n++) {
		int l;
		in_off[n] = i;
		uint32_t cp = m17h_utf8_decode(in_ed.buf + i, to - i, &l);
		in_cp[n] = cp > 0xFFFFu ? (uint16_t)M17H_REPLACEMENT : (uint16_t)cp;
		i = (uint8_t)(i + l);
	}
	in_off[n] = to;
	m17h_levels(in_cp, n, base, in_lv);
	m17h_order(in_lv, n, in_ord);
	int ox = base ? x_right - n * f->w : x_left;
	int cx = -1;
	for (int v = 0; v < n; v++) {
		int k = in_ord[v], x = ox + v * f->w;
		char u[5], d[8];
		uint8_t len = (uint8_t)(in_off[k + 1] - in_off[k]);
		memcpy(u, in_ed.buf + in_off[k], len);
		u[len] = '\0';
		if (len == 1 && (in_lv[k] & 1u))
			u[0] = (char)m17h_mirror((uint8_t)u[0]);	// L4: a bracket in a right-to-left run
		m17h_utf8_to_display(u, d, sizeof d);
		if (in_ed.key >= 0 && in_off[k] == in_ed.pend)
			gfx_text_bg(f, x, y, d, ui_col.focus_fg, ui_col.focus);
		else
			gfx_text(f, x, y, d, ui_col.fg);
		if (caret && in_off[k] == in_ed.cur)		// before this character: its leading edge
			cx = (in_lv[k] & 1u) ? x + f->w - 1 : x;
	}
	if (caret && cx < 0) {					// after the line's last character
		if (n == 0) {
			cx = base ? x_right - 2 : x_left;
		} else {
			int last = n - 1, v = 0;
			while (in_ord[v] != last)
				v++;
			cx = (in_lv[last] & 1u) ? ox + v * f->w - 1 : ox + (v + 1) * f->w;
		}
	}
	if (caret)
		gfx_fill(cx < x_left ? x_left : cx > x_right - 2 ? x_right - 2 : cx, y, 2, f->h, ui_col.focus);
}

static void in_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	char t[48], call[12];
	sbuf_t b;
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, TR(M17A_TITLE_WRITE, "Write"), m17h_in_lang_name(in_ed.lang)) + 2;
	int w = gfx_width();
	// The destination, so the operator sees who gets it while typing
	sb_init(&b, t, sizeof t);
#if CONFIG_M17LINK_MSG_V2	// the search strings stay out of the language tables of the images without the Chats
	if (IN_SEARCH()) {
		(void)call;
		sb_str(&b, TR(M17A_IN_LABEL_SEARCH, "Search the messages for"));
	} else
#endif
	if (IN_QUICK()) {
		(void)call;
		sb_str(&b, TR(M17A_IN_LABEL_QUICK, "My quick reply"));
	} else {
		sb_str(&b, TR(M17A_IN_LABEL_TO, "To: "));
		m17l_addr_text(c_dst, call);
		sb_str(&b, c_dst == BCAST ? TR(M17A_EVERYONE, "Everyone") : call);
	}
	gfx_text(f, 4, y, t, ui_col.dim);
	y += f->h + 2;
	// The text box: as many lines as fit above the three lines below it
	int bottom = L->hint_y - 2 * f->h - 6;
	int rows = (bottom - y - 4) / f->h;
	uint8_t cols = (uint8_t)((w - 12) / f->w);
	if (cols > M17H_LINE_MAX)
		cols = M17H_LINE_MAX;
	gfx_rect(2, y, w - 4, rows * f->h + 4, ui_col.line);
	uint8_t lines = in_wrap(cols);
	uint8_t at = 0;
	while (at + 1u < lines && in_ed.cur >= in_at[at + 1] && !(in_ed.cur == in_at[at + 1] && in_ed.cur == in_ed.len &&
			at + 2u > lines))
		at++;
	uint8_t first = at >= rows ? (uint8_t)(at - rows + 1) : 0;
	int base = in_base();
	for (int r = 0; r < rows && first + r < lines; r++) {
		uint8_t li = (uint8_t)(first + r);
		in_line(f, 6, w - 6, y + 2 + r * f->h, in_at[li], in_at[li + 1], base, li == at);
	}
	y = bottom;
	// The open key's characters, the current one marked; otherwise the keypad and the final-letter rule
	if (in_ed.key >= 0) {
		const char *set = m17h_in_keyset(&in_ed, (uint8_t)in_ed.key);
		int x = 4;
		sb_init(&b, t, sizeof t);
		sb_chr(&b, (char)('0' + in_ed.key));
		sb_str(&b, ": ");
		x += gfx_text(f, x, y, t, ui_col.dim) - x;
		const char *open = in_ed.buf + in_ed.pend;
		for (const char *p = set; *p; ) {
			int n;
			m17h_utf8_decode(p, strlen(p), &n);
			char u[5], d[8];
			memcpy(u, p, (size_t)n);
			u[n] = '\0';
			m17h_utf8_to_display(u, d, sizeof d);
			bool now = memcmp(open, p, (size_t)n) == 0;
			if (u[0] == ' ')
				str_copy(d, sizeof d, GLYPH_DOT);	// the space, as a visible mark
			if (now)
				gfx_text_bg(f, x, y, d, ui_col.focus_fg, ui_col.focus);
			else
				gfx_text(f, x, y, d, ui_col.fg);
			x += f->w + 2;
			p += n;
		}
	} else {
		sb_init(&b, t, sizeof t);
		sb_str(&b, in_layout == M17H_LAYOUT_PHONE ? TR(M17A_IN_LAYOUT_B, "Keypad B (phone)") :
			TR(M17A_IN_LAYOUT_A, "Keypad A (alphabet)"));
		gfx_text(f, 4, y, t, ui_col.dim);
	}
	y += f->h + 2;
	// Bytes used of the budget, bytes left and lines: a Hebrew letter takes two
	sb_init(&b, t, sizeof t);
	sb_u32(&b, in_ed.len, 1);
	sb_chr(&b, '/');
	sb_u32(&b, in_ed.cap, 1);
	sb_str(&b, TR(M17A_IN_UNIT_BYTES, " B  "));
	sb_u32(&b, (uint32_t)(in_ed.cap - in_ed.len), 1);
	sb_str(&b, TR(M17A_IN_UNIT_LEFT, " left  "));
	uint8_t shown = in_ed.len ? lines : 0;
	sb_u32(&b, shown, 1);
	sb_str(&b, shown == 1 ? TR(M17A_IN_UNIT_LINE, " line") : TR(M17A_IN_UNIT_LINES, " lines"));
	gfx_text(f, 4, y, t, in_ed.cap - in_ed.len < 2 ? ui_col.warn : ui_col.dim);
#if CONFIG_M17LINK_MSG_V2
	if (IN_SEARCH())
		ui_draw_hint(TR(M17A_IN_HINT_SEARCH, "OK search  Back del  # lang"), false);
	else
#endif
	if (IN_QUICK())
		ui_draw_hint(TR(M17A_IN_HINT_QK, "OK save  Back del  # lang"), false);
	else
		ui_draw_hint(tr(TRN(M17A_IN_HINT, TEXT_ALT_OPEN "OK done  Back del  # lang  * quick" TEXT_ALT_NEXT
			"OK done  # lang  * quick" TEXT_ALT_CLOSE)), false);
}

static bool in_key(const input_event_t *ev)
{
	bool press = ev->gesture == GESTURE_PRESS, held = ev->gesture == GESTURE_LONG;
	uint8_t r = M17H_IN_DONE;
	if (ev->action >= ACT_DIGIT_0 && ev->action <= ACT_DIGIT_9 && (press || held)) {
		r = m17h_in_key(&in_ed, (uint8_t)(ev->action - ACT_DIGIT_0), held, hal_millis());
	} else if (ev->action == ACT_CONTEXT && press) {
		m17h_in_lang_next(&in_ed);
		in_lang = in_ed.lang;
	} else if (ev->action == ACT_QUICK && held) {
		// Hold * deletes the word before the cursor (Phase 11; it cleared the whole text before). A held # is the
		// talk target picker on every screen; a held * locks the keys only from Home
		if (m17h_in_delete_word(&in_ed) == M17H_IN_DONE)
			ui_toast(in_ed.len ? TR(M17A_IN_TOAST_WORD, "Word deleted") : TR(M17A_IN_TOAST_CLEARED, "Text cleared"));
	} else if (ev->action == ACT_QUICK && press && !IN_QUICK() && !IN_SEARCH()) {
		m17h_in_confirm(&in_ed);
		qk_into_editor = true;
		ui_push(SCR_M17A_QUICK, 0);
	} else if ((ev->action == ACT_NAV_LEFT || ev->action == ACT_NAV_RIGHT) && press) {
		// The arrows move the way the paragraph reads: in Hebrew, Left goes on and Right goes back
		int dir = ev->action == ACT_NAV_RIGHT ? 1 : -1;
		r = m17h_in_move(&in_ed, in_base() ? -dir : dir);
	} else if (ev->action == ACT_NAV_UP && press) {
		m17h_in_home(&in_ed);
	} else if (ev->action == ACT_NAV_DOWN && press) {
		m17h_in_end(&in_ed);
	} else if (ev->action == ACT_SELECT && press) {
		// OK closes an open character first; with none open it keeps the text and returns to Write (nothing is
		// sent from here: Write's Send row sends)
		if (!m17h_in_confirm(&in_ed)) {
			m17h_in_finish(&in_ed);
#if CONFIG_M17LINK_MSG_V2
			if (IN_SEARCH()) {
				in_search = false;
				ui_pop();
				v2_search_done(in_ed.buf);
				ui_dirty();
				return true;
			}
#endif
#if CONFIG_M17LINK_QUICK_EDIT
			m17l_apps_t *qa = apps();
			if (IN_QUICK() && qa != NULL) {
				// The editor never holds more than the reply's limit, and only whole characters
				if (in_ed.len == 0) {
					// emptied: the reply goes (an empty new slot has nothing to delete)
					if (m17l_msgr_quick_delete(&qa->msgr, (unsigned)in_quick))
						ui_toast(TR(M17A_TOAST_DELETED, "Deleted"));
				} else if (m17l_msgr_set_quick(&qa->msgr, (unsigned)in_quick, in_ed.buf)) {
					ui_toast(TR(M17A_QA_SAVED, "Reply saved"));
				}
				in_quick = -1;
				ui_pop();
				ui_dirty();
				return true;
			}
#endif
			str_copy(c_text, sizeof c_text, in_ed.buf);
#if CONFIG_M17LINK_MSG_UX
			d_dst = c_dst;
			str_copy(d_text, sizeof d_text, c_text);	// empty: no draft
#endif
			ui_pop();
		}
	} else if (ev->action == ACT_BACK && press) {
		if (in_ed.len == 0)
			ui_pop();		// an empty editor: leave, the message as it was
		else
			r = m17h_in_backspace(&in_ed);
	} else if (ev->action == ACT_BACK && held) {
		ui_pop();			// cancel: the message as it was before the editor opened
		ui_toast(TR(M17A_IN_TOAST_CANCELLED, "Changes not kept"));
	} else {
		return false;
	}
	if (r == M17H_IN_FULL)
		ui_toast(TR(M17A_IN_TOAST_FULL, "The message is full"));
#if CONFIG_M17LINK_MSG_UX
	// The draft follows the typing, so leaving any way (a held Back goes Home on every screen) keeps it. A quick
	// reply being edited is not a draft. An open character is kept as typed; restoring finishes the words
	if (!IN_QUICK() && !IN_SEARCH() && ui_frame()->scr == SCR_M17A_INPUT) {
		d_dst = c_dst;
		str_copy(d_text, sizeof d_text, in_ed.buf);
	}
#endif
	ui_dirty();
	return true;
}

const ui_scr_def_t m17a_input_screen = {
	.name = "m17a-input", .flags = 0, .prefix = TRN(M17A_TITLE_WRITE, "Write"),
	.key = in_key, .draw = in_draw,
};
#endif

// ======================= destination picker =======================
// Everyone, the stations of the inbox and the stations heard (each once), then a callsign typed in
static uint64_t to_list[M17L_MSGR_INBOX + M17L_MSGR_STATIONS];
static uint16_t to_n;

static void to_build(void)
{
	m17l_apps_t *a = apps();
	to_n = 0;
	if (to_for == 0)
		to_list[to_n++] = BCAST;
	if (a == NULL)
		return;
	for (unsigned i = 0; i < a->msgr.n_inbox + M17L_MSGR_STATIONS; i++) {
		uint64_t ad = 0;
		if (i < a->msgr.n_inbox)
			ad = a->msgr.inbox[i].peer;
		else if (m17l_msgr_station_at(&a->msgr, i - a->msgr.n_inbox) != NULL)
			ad = m17l_msgr_station_at(&a->msgr, i - a->msgr.n_inbox)->addr;
		if (ad == 0 || ad == BCAST)
			continue;
		bool dup = false;
		for (unsigned k = 0; k < to_n; k++)
			dup = dup || to_list[k] == ad;
		if (!dup && to_n < sizeof to_list / sizeof to_list[0])
			to_list[to_n++] = ad;
	}
}

static uint16_t to_count(void)
{
	to_build();
	return (uint16_t)(to_n + 1u);
}

static void to_item(uint16_t i, ui_item_t *it)
{
	char call[12];
	if (i >= to_n) {
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_TYPE_CALL, "Type a callsign"));
		return;
	}
	m17l_addr_text(to_list[i], call);
	str_copy(it->label, sizeof it->label, to_list[i] == BCAST ? TR(M17A_EVERYONE_ALL, "Everyone (ALL)") : call);
}

static void to_select(uint16_t i, bool hold)
{
	(void)hold;
	if (i >= to_n) {
		c_dst_edit[0] = '\0';
		ui_menus_m17a_text(c_dst_edit, 9, true, dst_kept);
		return;
	}
	if (to_for == 1)
		lt_peer = to_list[i];
	else
		c_dst = to_list[i];
	ui_pop();
}

const ui_scr_def_t m17a_to_screen = {
	.name = "m17a-to", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_TO, "Send to"),
	.hint = TRN(HINT_BACK, "Back"), .count = to_count, .item = to_item, .select = to_select,
};

// ======================= quick messages =======================
#if CONFIG_M17LINK_HEBREW
// The standard replies in Hebrew, first in the list (flash, not editable); the radio's eight editable quick messages
// follow them. UTF-8, as they are sent
static const char *const qk_he[] = {
	"התקבל", "בדרך", "הגעתי", "הכול תקין", "ממתין", "חזור שנית", "צור קשר", "שלח מיקום", "לא זמין", "אצור קשר בהמשך",
};
#define QK_HE	((uint16_t)(sizeof qk_he / sizeof qk_he[0]))
#else
#define QK_HE	0u
#endif

// Row i's text (UTF-8), or "" for an empty editable slot
static const char *qk_text(uint16_t i)
{
	m17l_apps_t *a = apps();
#if CONFIG_M17LINK_HEBREW
	if (i < QK_HE)
		return qk_he[i];
#endif
	i = (uint16_t)(i - QK_HE);
	return a != NULL && i < M17L_MSGR_QUICK ? a->msgr.quick[i] : "";
}

static uint16_t qk_count(void) { return (uint16_t)(QK_HE + M17L_MSGR_QUICK); }

static void qk_item(uint16_t i, ui_item_t *it)
{
	char disp[M17L_MSGR_TEXT + 1];
	if (apps() == NULL)
		return;
	item_num_set(it, (uint16_t)(i + 1u));
	const char *t = qk_text(i);
	TO_DISPLAY(t[0] ? t : "-", disp, sizeof disp);
	str_copy(it->label, sizeof it->label, disp);
}

static void qk_select(uint16_t i, bool hold)
{
	(void)hold;
	const char *t = qk_text(i);
	if (apps() == NULL || t[0] == '\0')
		return;
#if CONFIG_M17LINK_INPUT
	if (qk_into_editor) {
		qk_into_editor = false;
		ui_pop();
		if (m17h_in_insert(&in_ed, t) == M17H_IN_FULL)
			ui_toast(TR(M17A_IN_TOAST_NO_ROOM, "This reply does not fit in the message"));
		return;
	}
#endif
	uint64_t d = c_dst;
	ui_pop();
	compose_open(d, t);	// Write shows it with its destination: Send there is the confirmation
}

#if CONFIG_M17LINK_QUICK_EDIT
// ======================= quick replies: edit, order, delete, restore =======================
// # on a quick reply opens its actions. The ten Hebrew replies are built in (flash): they can be copied into the
// radio's own replies, which can be edited with the keypad editor, moved, deleted and restored. The replies are the
// messenger's own list (m17l_msgr_set_quick), with its byte limit (M17L_MSGR_QUICK_LEN: 24 bytes today, 48 when
// Session 2 raises it): no second store
static uint16_t qa_row;			// the quick list's row the actions are for
enum { QA_EDIT, QA_UP, QA_TOP, QA_DELETE, QA_RESTORE, QA_N };
enum { QA_COPY = QA_N };

#if CONFIG_M17LINK_MSG_UX
#define QA_NONE	0xFFu
static uint8_t qa_armed = QA_NONE;	// the action selected once (Delete or Restore), until the second Select
static void qa_enter(void) { qa_armed = QA_NONE; }
#endif

static bool qa_builtin(void) { return qa_row < QK_HE; }
static unsigned qa_slot(void) { return (unsigned)(qa_row - QK_HE); }

static void qk_context(uint16_t i)
{
	qa_row = i;
	ui_push(SCR_M17A_QK_ACT, 0);
}

// Built in: Copy, Restore. Own: Edit, Move up, Move to the top, Delete, Restore
static uint16_t qa_count(void) { return qa_builtin() ? 2u : QA_N; }
static uint8_t qa_action(uint16_t i) { return qa_builtin() ? (i == 0 ? QA_COPY : QA_RESTORE) : (uint8_t)i; }

static void qa_item(uint16_t i, ui_item_t *it)
{
	switch (qa_action(i)) {
	case QA_COPY: str_copy(it->label, sizeof it->label, TR(M17A_QA_COPY, "Copy to my replies")); break;
	case QA_EDIT: str_copy(it->label, sizeof it->label, TR(M17A_QA_EDIT, "Edit")); break;
	case QA_UP: str_copy(it->label, sizeof it->label, TR(M17A_QA_UP, "Move up")); break;
	case QA_TOP: str_copy(it->label, sizeof it->label, TR(M17A_QA_TOP, "Move to the top")); break;
	case QA_DELETE: str_copy(it->label, sizeof it->label, TR(M17A_QA_DELETE, "Delete")); break;
	default: str_copy(it->label, sizeof it->label, TR(M17A_QA_RESTORE, "Restore my replies")); break;
	}
}

// Moves and deletes go through the messenger (m17l_msgr_quick_move / _delete), which keeps each reply's stable id
// with its text: an empty slot must have id 0, or the saved store would not load again (Phase 9 integration fix)

static void qa_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
	m17l_msgr_t *m = &a->msgr;
	unsigned s = qa_slot();
#if CONFIG_M17LINK_MSG_UX
	// Delete and Restore (which replaces every reply of my own) take two Selects: one press never loses a reply
	uint8_t act = qa_action(i);
	if ((act == QA_DELETE || act == QA_RESTORE) && qa_armed != act) {
		qa_armed = act;
		ui_toast(act == QA_DELETE ? TR(M17A_QA_DELETE_ASK, "Select Delete again to delete this reply") :
			TR(M17A_QA_RESTORE_ASK, "Select Restore again to replace my replies with the built-in ones"));
		return;
	}
	qa_armed = QA_NONE;
#endif
	ui_pop();	// back to the list, which shows the result
	switch (qa_action(i)) {
	case QA_COPY: {
		const char *t = qk_text(qa_row);
		unsigned k = 0;
		while (k < M17L_MSGR_QUICK && m->quick[k][0] != '\0')
			k++;
		if (strlen(t) > M17L_MSGR_QUICK_LEN)
			ui_toast(TR(M17A_QA_TOO_LONG, "Too long for a saved reply"));
		else if (k == M17L_MSGR_QUICK)
			ui_toast(TR(M17A_QA_NO_ROOM, "No free place: delete a reply first"));
		else if (m17l_msgr_set_quick(m, k, t))
			ui_toast(TR(M17A_QA_COPIED, "Copied"));
		break;
	}
	case QA_EDIT: input_open_quick(s); break;
	case QA_UP: if (s > 0) (void)m17l_msgr_quick_move(m, s, s - 1u); break;
	case QA_TOP: if (s > 0) (void)m17l_msgr_quick_move(m, s, 0); break;
	case QA_DELETE: if (m17l_msgr_quick_delete(m, s)) ui_toast(TR(M17A_TOAST_DELETED, "Deleted")); break;
	default: m17l_msgr_quick_defaults(m); ui_toast(TR(M17A_QA_RESTORED, "Replies restored")); break;
	}
	ui_dirty();
}

static const char *qa_body(void)
{
	sbuf_t b;
	char disp[M17L_MSGR_TEXT + 1];
	sb_init(&b, body_text, sizeof body_text);
	const char *t = qk_text(qa_row);
	TO_DISPLAY(t[0] ? t : "-", disp, sizeof disp);
	sb_str(&b, disp);
	sb_chr(&b, '\n');
	sb_u32(&b, (uint32_t)strlen(t), 1);
	sb_chr(&b, '/');
	sb_u32(&b, qa_builtin() ? M17L_MSGR_TEXT : M17L_MSGR_QUICK_LEN, 1);
	sb_str(&b, qa_builtin() ? TR(M17A_QA_BUILTIN, " bytes, built in") : TR(M17A_QA_MINE, " bytes, my reply"));
	return body_text;
}

const ui_scr_def_t m17a_quick_act_screen = {
	.name = "m17a-quick-act", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_QA, "Reply"),
	.hint = TRN(HINT_BACK, "Back"), .count = qa_count, .item = qa_item, .select = qa_select, .body = qa_body,
#if CONFIG_M17LINK_MSG_UX
	.enter = qa_enter,
#endif
};
#endif

const ui_scr_def_t m17a_quick_screen = {
	.name = "m17a-quick", .flags = SF_LIST | SF_NUMBERED, .prefix = TRN(M17A_TITLE_QUICK, "Quick message"),
#if CONFIG_M17LINK_QUICK_EDIT
	.hint = TRN(M17A_HINT_QUICK, "OK use  # change  Back"), .context = qk_context,
#else
	.hint = TRN(HINT_BACK, "Back"),
#endif
	.count = qk_count, .item = qk_item, .select = qk_select,
};

#if CONFIG_M17LINK_MSG_V2
// ======================= Chats (Phase 19A, overlay 0900) =======================
// docs/phase19a/MESSENGER_ARCHITECTURE.md. The Chats screens are another view of the messenger's store: the
// conversation list (design B of DESIGN_COMPARISON.md: two lines a conversation), one chat drawn as bubbles, the full
// information of one message, message and chat actions, a confirmation for every removal, local search and the quick
// reply manager. What they compute comes from m17l_conv (firmware/apps/m17l_conv.h); what they change is local: read
// marks, favorites, the filter and deletions. Sending stays where it was: Write's Send row, after the operator saw the
// text and its destination. The local state is in RAM until Phase 18A gives it a store (STORAGE_INTERFACE.md).
// Buffers are static, not on the stack: the UI task has little to spare (docs/phase16-1/STACK_ANALYSIS.md)
#include "../../m17link_apps/m17l_conv.h"
#include "codeplug/codeplug.h"

static m17l_conv_state_t cs;			// favorites and the list's filter (RAM, until Phase 18A)
static uint8_t ch_rows[M17L_CONV_ROWS], ch_n, ch_focus, ch_top;
static uint64_t ch_focus_peer;			// the focused conversation: kept when the list reorders
static uint64_t ch_peer;			// the open chat
static uint8_t th2_rows[M17L_CONV_ROWS], th2_n, th2_focus;	// th2_focus == th2_n: the draft (when there is one)
static uint32_t mi_local;			// the message the information page and its actions are for
static uint16_t mi_first, mi_max;
static bool ma_from_chat;			// message actions opened from a chat (else from the information page)
static uint8_t ca_mode;				// chat actions: 0 from the list (and general rows), 1 from a chat
static uint8_t cf_kind;				// what the confirmation removes (CF_*)
static uint8_t sr_rows[M17L_CONV_ROWS], sr_n;
static char sq[M17L_MSGR_QUICK_LEN + 1];	// the search text (UTF-8)
static uint16_t qp_row;				// the quick reply the preview shows (a row of the classic list)
static char v2_line[64];			// one wrapped line
static char v2_disp[M17L_MSGR_TEXT + 1];	// a message in display text
static char v2_name[CODEPLUG_NAME_LEN + 1];
enum { CF_DEL_MSG, CF_DEL_CHAT, CF_CLEAR_READ, CF_DEL_QUICK };

static m17l_msgr_t *v2_msgr(void)
{
	m17l_apps_t *a = apps();
	return a != NULL ? &a->msgr : NULL;
}

static uint32_t v2_now(void)
{
	m17l_apps_t *a = apps();
	return a != NULL ? a->ops.now_ms(a->ops.ctx) : 0;
}

static bool v2_rtl(void) { return strcmp(lang_code(lang_current()), "he") == 0; }
// x mirrored for a right-to-left screen: a box of width pw that starts x from the left starts x from the right
static int v2_x(int x, int pw) { return v2_rtl() ? gfx_width() - x - pw : x; }

static uint64_t v2_draft_peer(void) { return d_text[0] != '\0' ? d_dst : 0; }

static m17l_ds_info_t v2_ds(const m17l_msg_t *m, bool out)
{
	// TRANSMITTING needs the radio's own word: it is transmitting now
	return m17l_conv_ds(m, out, v2_now(), ui_view()->state == RS_TX, M17A_RECEIPT_WAIT_MS);
}

// Contact names of the stations on the screen. The shared cache (ui_m17_contact_name) keeps 3, and a miss is one pass
// over the contact table in flash: a list of 6 rows would make 6 passes on every redraw. 8 entries cover a screen; all
// are dropped when the codeplug changes (codeplug_serial), a miss is cached too. 200 B of RAM
#define V2_NAMES	8
static struct {
	uint64_t addr;
	char name[CODEPLUG_NAME_LEN + 1];	// empty: no contact has the address
} v2_names[V2_NAMES];
static uint8_t v2_names_n, v2_names_next;
static uint32_t v2_names_serial;

static bool v2_name_of(uint64_t addr, char out[CODEPLUG_NAME_LEN + 1])
{
	uint32_t serial = codeplug_serial();
	if (serial != v2_names_serial) {
		v2_names_serial = serial;
		v2_names_n = 0;
	}
	uint8_t i;
	for (i = 0; i < v2_names_n && v2_names[i].addr != addr; i++)
		;
	if (i == v2_names_n) {
		if (v2_names_n < V2_NAMES) {
			i = v2_names_n++;
		} else {
			i = v2_names_next;
			v2_names_next = (uint8_t)((i + 1u) % V2_NAMES);
		}
		v2_names[i].addr = addr;
		if (!ui_m17_contact_name(addr, v2_names[i].name))
			v2_names[i].name[0] = '\0';
	}
	str_copy(out, CODEPLUG_NAME_LEN + 1, v2_names[i].name);
	return out[0] != '\0';
}

// Who a conversation is with: the M17 contact's name, else the callsign; everyone for broadcast. True: a name
static bool v2_who(uint64_t peer, char *out, size_t cap)
{
	if (peer == M17L_CONV_BCAST) {
		str_copy(out, cap, TR(M17A_V2_EVERYONE, "Everyone"));
		return false;
	}
	if (v2_name_of(peer, v2_name)) {
		str_copy(out, cap, v2_name);
		return true;
	}
	char call[12];
	m17l_addr_text(peer, call);
	str_copy(out, cap, call);
	return false;
}

// The eight states: a word for lists, a mark, a color. Every color has its word (P5)
static const char *ds_word(uint8_t st)
{
	switch (st) {
	case M17L_DS_DRAFT: return TR(M17A_DS_DRAFT, "draft");
	case M17L_DS_QUEUED: return TR(M17A_DS_QUEUED, "queued");
	case M17L_DS_TRANSMITTING: return TR(M17A_DS_TX, "transmitting");
	case M17L_DS_SENT: return TR(M17A_DS_SENT, "sent");
	case M17L_DS_DELIVERED: return TR(M17A_DS_DELIVERED, "delivered");
	case M17L_DS_FAILED: return TR(M17A_DS_FAILED, "failed");
	case M17L_DS_UNCERTAIN: return TR(M17A_DS_UNCERTAIN, "unknown");
	case M17L_DS_CANCELLED: return TR(M17A_DS_CANCELLED, "cancelled");
	default: return TR(M17A_DS_RECEIVED, "received");
	}
}

static const char *ds_mark(uint8_t st)
{
	switch (st) {
	case M17L_DS_DRAFT: return "~";
	case M17L_DS_QUEUED: return GLYPH_ELLIPSIS;
	case M17L_DS_TRANSMITTING: return GLYPH_UP;
	case M17L_DS_SENT: return GLYPH_ARROW;
	case M17L_DS_DELIVERED: return GLYPH_REPLY;	// the receipt came back
	case M17L_DS_FAILED: return "!";
	case M17L_DS_UNCERTAIN: return "?";
	case M17L_DS_CANCELLED: return "x";
	default: return "";
	}
}

static color_t ds_color(uint8_t st)
{
	switch (st) {
	case M17L_DS_FAILED: return ui_col.warn;
	case M17L_DS_UNCERTAIN: return ui_col.warn;
	case M17L_DS_TRANSMITTING: return ui_col.tx;
	case M17L_DS_DELIVERED: return ui_col.rx;
	case M17L_DS_DRAFT: case M17L_DS_QUEUED: case M17L_DS_CANCELLED: return ui_col.dim;
	default: return ui_col.fg;
	}
}

// What the state rests on, as a sentence (MESSAGE_STATES.md). Only what the messenger recorded
static const char *ds_detail(m17l_ds_info_t d, const m17l_msg_t *m)
{
	switch (d.why) {
	case M17L_DSW_WAIT_PTT: return TR(M17A_DSD_WAIT_PTT, "Goes out with your next M17 1600 voice transmission.");
	case M17L_DSW_WAIT_CHANNEL: return TR(M17A_DSD_WAIT_CH, "The radio waits for a clear channel before it transmits.");
	case M17L_DSW_AWAIT_RECEIPT: return TR(M17A_DSD_AWAIT, "Transmitted. The station's receipt has not arrived yet.");
	case M17L_DSW_NO_RECEIPT_ASKED: return TR(M17A_DET_SENT_LOCAL, "Transmitted. No receipt was asked for, so delivery is not known.");
	case M17L_DSW_BROADCAST: return TR(M17A_DET_SENT_BCAST, "Transmitted. Messages to everyone get no receipt.");
	case M17L_DSW_LONG_SMS: return TR(M17A_READ_LONG, "Sent as M17 SMS because it is over 80 bytes, so no delivery receipt can arrive.");
	case M17L_DSW_RECEIPT_LATE: return TR(M17A_DET_UNKNOWN, "No receipt so far. It can still arrive with the station's next transmission. The radio does not send the message again by itself.");
	case M17L_DSW_NO_RESULT: return why_detail(M17L_WHY_NO_RESULT);
	case M17L_DSW_RESTART: return TR(M17A_DSD_RESTART, "The radio restarted before the result was known.");
	case M17L_DSW_RADIO: return why_detail(m->why);
	default: break;
	}
	if (d.state == M17L_DS_TRANSMITTING)
		return TR(M17A_DSD_TX, "The radio is transmitting it now.");
	if (d.state == M17L_DS_DELIVERED)
		return TR(M17A_DSD_DELIVERED, "The station's receipt arrived. A receipt does not mean it was read.");
	return "";
}

// A message's age, or "--" when it has no stamp (loaded after a restart: the saved image keeps none)
static void v2_age(sbuf_t *b, const m17l_msg_t *m)
{
	if (m == NULL || !m17l_conv_time_known(m))
		sb_str(b, "--");
	else
		age_text(b, m->at_ms);
}

// The pop back to a screen of the Chats (or Messages when it is not on the stack)
static void v2_pop_to(uint8_t scr)
{
	// the search results, the list and Messages stop it too: an action from a search goes back to the results
	while (ui_depth() > 1 && ui_frame()->scr != scr && ui_frame()->scr != SCR_M17A_MSGS &&
			ui_frame()->scr != SCR_M17A_CHATS && ui_frame()->scr != SCR_M17A_SEARCH)
		ui_pop();
}

// Write opened from an action menu: Back from Write returns to the chat or the list, not to the menu
static void v2_pop_actions(void)
{
	while (ui_depth() > 1 && (ui_frame()->scr == SCR_M17A_MACT || ui_frame()->scr == SCR_M17A_CACT ||
			ui_frame()->scr == SCR_M17A_QR || ui_frame()->scr == SCR_M17A_QPREV || ui_frame()->scr == SCR_M17A_CONFIRM))
		ui_pop();
}

// ---- the conversation list ----
static void chats_rebuild(void)
{
	m17l_msgr_t *m = v2_msgr();
	(void)m17l_conv_prune(&cs, m);
	ch_n = m17l_conv_list(m, &cs, cs.filter, v2_draft_peer(), v2_now(), ch_rows);
	// the focus stays on its conversation when a new message moves it
	for (uint8_t i = 0; i < ch_n; i++)
		if (m17l_conv_row_peer(m, ch_rows[i], v2_draft_peer()) == ch_focus_peer) {
			ch_focus = i;
			break;
		}
	if (ch_focus >= ch_n)
		ch_focus = ch_n > 0 ? (uint8_t)(ch_n - 1u) : 0;
	ch_focus_peer = ch_n > 0 ? m17l_conv_row_peer(m, ch_rows[ch_focus], v2_draft_peer()) : 0;
}

static const char *filter_word(uint8_t f)
{
	switch (f) {
	case M17L_CF_UNREAD: return TR(M17A_CF_UNREAD, "Unread");
	case M17L_CF_FAILED: return TR(M17A_CF_FAILED, "Not sent or unknown");
	case M17L_CF_FAVORITE: return TR(M17A_CF_FAV, "Favorites");
	default: return TR(M17A_CF_ALL, "All chats");
	}
}

static int chats_row_h(const font_t *f) { return 2 * f->h + 6; }

static void chats_row(int y, int rh, uint8_t row, bool focus)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	m17l_msgr_t *m = v2_msgr();
	int w = gfx_width();
	uint64_t dp = v2_draft_peer(), peer = m17l_conv_row_peer(m, row, dp);
	const m17l_msg_t *last = m17l_conv_msg(m, row);
	m17l_conv_sum_t s;
	m17l_conv_summary(m, &cs, peer, dp, v2_now(), &s);
	color_t fg = focus ? ui_col.focus_fg : ui_col.fg, dim = focus ? ui_col.focus_fg : ui_col.dim;
	if (focus)
		gfx_fill(0, y, w, rh - 1, ui_col.focus);
	else
		gfx_hline(4, y + rh - 1, w - 8, ui_col.line);
	char t[24], who[CODEPLUG_NAME_LEN + 1];
	sbuf_t b;
	// line 1: the favorite mark, who, the callsign after a contact's name; the age on the other side
	int y1 = y + 2, y2 = y + 3 + f->h;
	sb_init(&b, t, sizeof t);
	if (last != NULL)
		v2_age(&b, last);
	else
		sb_str(&b, TR(M17A_DS_DRAFT, "draft"));
	int tw = gfx_text_width(f, t);
	gfx_text(f, v2_x(w - 4 - tw, tw), y1, t, s.unread ? (focus ? fg : ui_col.focus) : dim);
	int x = 4;
	if (s.fav) {
		gfx_text(f, v2_x(x, f->w), y1, "*", focus ? fg : ui_col.warn);
		x += f->w + 2;
	}
	bool named = v2_who(peer, who, sizeof who);
	int room = w - x - tw - 10;
	gfx_text_fit_end(f, who, room, v2_line, sizeof v2_line);
	int nw = gfx_text_width(f, v2_line);
	gfx_text(f, v2_x(x, nw), y1, v2_line, fg);
	if (named && room - nw > 6 * f->w) {
		char call[12];
		m17l_addr_text(peer, call);
		int cw = gfx_text_width(f, call);
		if (cw <= room - nw - f->w)
			gfx_text(f, v2_x(x + nw + f->w, cw), y1, call, dim);
	}
	// line 2: the unread count or the state of my last message on the other side, then the preview
	int right = w - 4;
	if (s.unread > 0) {
		sb_init(&b, t, sizeof t);
		sb_u32(&b, s.unread, 1);
		int pw = gfx_text_width(f, t) + 2 * (f->w >= 8 ? 4 : 3);
		gfx_pill(f, v2_x(right - pw, pw), y2, f->h, t, focus ? ui_col.focus : ui_col.focus_fg,
			focus ? ui_col.focus_fg : ui_col.focus);
		right -= pw + 4;
	} else if (last != NULL && m17l_conv_ref_out(row)) {
		m17l_ds_info_t d = v2_ds(last, true);
		sb_init(&b, t, sizeof t);
		sb_str(&b, ds_mark(d.state));
		sb_chr(&b, ' ');
		sb_str(&b, ds_word(d.state));
		int sw = gfx_text_width(f, t);
		gfx_text(f, v2_x(right - sw, sw), y2, t, focus ? fg : ds_color(d.state));
		right -= sw + 6;
	}
	x = 4;
	const char *pre = NULL;
	if (s.draft) {
		pre = TR(M17A_V2_DRAFT, "Draft: ");
		TO_DISPLAY(d_text, v2_disp, sizeof v2_disp);
	} else if (last != NULL) {
		if (m17l_conv_ref_out(row))
			pre = TR(M17A_CV_ME, "Me: ");
		TO_DISPLAY((last->flags & M17L_MSG_F_STATUS) && last->text[0] == '\0' ? "(status)" : last->text, v2_disp,
			sizeof v2_disp);
	} else {
		v2_disp[0] = '\0';
	}
	if (pre != NULL) {
		int pw = gfx_text_width(f, pre);
		gfx_text(f, v2_x(x, pw), y2, pre, s.draft ? (focus ? fg : ui_col.warn) : dim);
		x += pw + 3;	// the prefix's space is not drawn at its end in a right-to-left row
	}
	gfx_text_fit_end(f, v2_disp, right - x, v2_line, sizeof v2_line);
	int lw = gfx_text_width(f, v2_line);
	gfx_text(f, v2_x(x, lw), y2, v2_line, s.unread > 0 ? fg : dim);
}

static void chats_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	int w = gfx_width();
	m17l_msgr_t *m = v2_msgr();
	chats_rebuild();
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, TR(M17A_V2_TITLE_CHATS, "Chats"), NULL);
	// the filter and the counts: what the list holds
	char h[48];
	sbuf_t b;
	sb_init(&b, h, sizeof h);
	sb_str(&b, filter_word(cs.filter));
	sb_str(&b, " (");
	sb_u32(&b, ch_n, 1);
	sb_chr(&b, ')');
	if (m != NULL && m->unread > 0) {
		sb_str(&b, TR(M17A_V2_UNREAD_N, ", unread "));
		sb_u32(&b, m->unread, 1);
	}
	if (gfx_text_width(f, h) > w - 4)	// a long filter name in a large font: the count goes first
	{
		gfx_text_fit_end(f, h, w - 4, v2_line, sizeof v2_line);
		str_copy(h, sizeof h, v2_line);
	}
	int hw = gfx_text_width(f, h);
	gfx_text(f, v2_x(2, hw), y, h, cs.filter != M17L_CF_ALL ? ui_col.warn : ui_col.dim);
	y += f->h + 1;
	gfx_hline(0, y, w, ui_col.line);
	y += 2;
	int rh = chats_row_h(f), fit = (L->hint_y - y) / rh;
	if (fit < 1)
		fit = 1;
	if (ch_n == 0) {
		const char *l1 = cs.filter == M17L_CF_ALL ? TR(M17A_V2_EMPTY, "No messages yet") :
			TR(M17A_V2_EMPTY_FILTER, "No chats match this filter");
		const char *l2 = cs.filter == M17L_CF_ALL ? TR(M17A_V2_EMPTY_HINT, "# opens the menu: New message") :
			TR(M17A_V2_EMPTY_FILTER_HINT, "0 shows the next filter");
		int cy = y + (L->hint_y - y) / 2 - f->h;
		gfx_text(f, (w - gfx_text_width(f, l1)) / 2, cy, l1, ui_col.fg);
		gfx_text(f, (w - gfx_text_width(f, l2)) / 2, cy + f->h + 4, l2, ui_col.dim);
	} else {
		if (ch_focus < ch_top)
			ch_top = ch_focus;
		if (ch_focus >= ch_top + fit)
			ch_top = (uint8_t)(ch_focus - fit + 1);
		if (ch_top + fit > ch_n)
			ch_top = (uint8_t)(ch_n > fit ? ch_n - fit : 0);
		for (int r = 0; r < fit && ch_top + r < ch_n; r++)
			chats_row(y + r * rh, rh, ch_rows[ch_top + r], ch_top + r == ch_focus);
		// more above or below: a mark at the edge
		if (ch_top > 0)
			gfx_fill(w - 3, y, 3, 3, ui_col.dim);
		if (ch_top + fit < ch_n)
			gfx_fill(w - 3, y + fit * rh - 4, 3, 3, ui_col.dim);
	}
	ui_draw_banner(&ui_st);
	ui_draw_bottom(&ui_st, TR(M17A_V2_HINT_CHATS, "OK open  # menu  0 show"));
}

static void chats_open_focus(void)
{
	if (ch_n == 0)
		return;
	ch_peer = m17l_conv_row_peer(v2_msgr(), ch_rows[ch_focus], v2_draft_peer());
	ui_push(SCR_M17A_CHAT, 0);
}

// Up and Down (and the knob) move a focus within n rows; true when the key was one of them
static bool v2_move(const input_event_t *ev, uint8_t *focus, uint8_t n)
{
	int dir = ev->action == ACT_NAV_UP ? -1 : ev->action == ACT_NAV_DOWN ? 1 :
		ev->action == ACT_ENC_STEP ? (ev->value > 0 ? 1 : -1) : 0;
	if (dir == 0 || (ev->gesture != GESTURE_PRESS && ev->gesture != GESTURE_REPEAT && ev->action != ACT_ENC_STEP))
		return false;
	int f = *focus + dir;
	*focus = (uint8_t)(f < 0 ? 0 : f >= n ? (n > 0 ? n - 1 : 0) : f);
	return true;
}

static bool chats_key(const input_event_t *ev)
{
	chats_rebuild();
	if (v2_move(ev, &ch_focus, ch_n)) {
		ch_focus_peer = ch_n > 0 ? m17l_conv_row_peer(v2_msgr(), ch_rows[ch_focus], v2_draft_peer()) : 0;
		ui_dirty();
		return true;
	}
	if (ev->gesture != GESTURE_PRESS)
		return false;
	switch (ev->action) {
	case ACT_SELECT:
		chats_open_focus();
		return true;
	case ACT_CONTEXT:
		ca_mode = 0;
		ui_push(SCR_M17A_CACT, 0);
		return true;
	case ACT_DIGIT_0:
		// 0 steps through the filters (the DM-32 has no Left and Right keys; * stays quick settings, as on every
		// screen). The # menu's Show row does the same
		cs.filter = (uint8_t)((cs.filter + 1u) % M17L_CF_COUNT);
		cs.gen++;
		ch_focus = 0;
		ch_top = 0;
		ch_focus_peer = 0;
		ui_toast(filter_word(cs.filter));
		ui_dirty();
		return true;
	default:
		return false;
	}
}

static void chats_enter(void)
{
	ch_top = 0;
}

const ui_scr_def_t m17a_chats_screen = {
	.name = "m17a-chats", .flags = 0, .prefix = TRN(M17A_V2_TITLE_CHATS, "Chats"),
	.key = chats_key, .draw = chats_draw, .enter = chats_enter,
};

// ---- one chat ----
static void chat_rebuild(void)
{
	th2_n = m17l_conv_thread(v2_msgr(), ch_peer, th2_rows);
	uint8_t last = (uint8_t)(th2_n + (v2_draft_peer() == ch_peer && ch_peer != 0));
	if (th2_focus >= last)
		th2_focus = last > 0 ? (uint8_t)(last - 1u) : 0;
}

static bool chat_has_draft(void) { return v2_draft_peer() == ch_peer && ch_peer != 0; }
static uint8_t chat_count(void) { return (uint8_t)(th2_n + chat_has_draft()); }

// Wrap a display text into a bubble: lines of width tw, at most max (the last one shortened when more follows). Draws
// them at x, y when draw. Returns the line count
static int chat_lines(const font_t *f, const char *t, int tw, int max, bool draw, int x, int y, color_t c)
{
	int n = 0;
#if CONFIG_M17LINK_HEBREW
	int level = m17h_disp_level(t);
#endif
	while (*t && n < max) {
		const char *next = ui_wrap_line(f, t, tw, v2_line, sizeof v2_line);
		if (n == max - 1 && *next)
			gfx_text_fit_end(f, t, tw, v2_line, sizeof v2_line);
		if (draw) {
#if CONFIG_M17LINK_HEBREW
			gfx_text_base(level);
			gfx_text(f, level ? x + tw - gfx_text_width(f, v2_line) : x, y + n * f->h, v2_line, c);
			gfx_text_base(-1);
#else
			gfx_text(f, x, y + n * f->h, v2_line, c);
#endif
		}
		t = next;
		n++;
	}
	return n > 0 ? n : 1;
}

// Row k of the chat: a message, or the draft after the last one
static const m17l_msg_t *chat_msg(uint8_t k, bool *out)
{
	*out = k < th2_n && m17l_conv_ref_out(th2_rows[k]);
	return k < th2_n ? m17l_conv_msg(v2_msgr(), th2_rows[k]) : NULL;
}

static const char *chat_text(uint8_t k)
{
	bool out;
	const m17l_msg_t *m = chat_msg(k, &out);
	const char *u = m == NULL ? d_text : (m->flags & M17L_MSG_F_STATUS) && m->text[0] == '\0' ? "(status)" : m->text;
	TO_DISPLAY(u, v2_disp, sizeof v2_disp);
	return v2_disp;
}

#define CHAT_MAX_LINES	3		// a bubble's lines; the focused one shows up to 6, the rest is on OK
static int chat_block_h(const font_t *f, int bw, uint8_t k)
{
	int n = chat_lines(f, chat_text(k), bw - 8, k == th2_focus ? 2 * CHAT_MAX_LINES : CHAT_MAX_LINES, false, 0, 0, 0);
	return (n + 1) * f->h + 8;
}

static void chat_block(const font_t *f, int y, int bw, uint8_t k)
{
	bool out, draft = k >= th2_n;
	const m17l_msg_t *m = chat_msg(k, &out);
	int w = gfx_width();
	out = out || draft;
	int x = out ? w - bw - 4 : 4;
	if (v2_rtl())
		x = w - x - bw;		// Hebrew: what came in on the right, my own on the left
	int h = chat_block_h(f, bw, k) - 4;
	bool focus = k == th2_focus;
	if (out)
		gfx_round_fill(x, y, bw, h, ui_col.hint_bg);
	gfx_rect(x, y, bw, h, focus ? ui_col.focus : ui_col.line);
	if (focus)
		gfx_rect(x + 1, y + 1, bw - 2, h - 2, ui_col.focus);
	int n = chat_lines(f, chat_text(k), bw - 8, focus ? 2 * CHAT_MAX_LINES : CHAT_MAX_LINES, true, x + 4, y + 3,
		ui_col.fg);
	// the meta line: the age, the favorite mark, my message's state
	char t[40];
	sbuf_t b;
	sb_init(&b, t, sizeof t);
	m17l_ds_info_t d = { M17L_DS_DRAFT, 0 };
	if (!draft) {
		v2_age(&b, m);
		if (m17l_conv_fav_msg(&cs, m->local))
			sb_str(&b, " *");
		d = v2_ds(m, out);
	}
	int my = y + 3 + n * f->h;
	gfx_text(f, x + 4, my, t, ui_col.dim);
	if (out) {
		sb_init(&b, t, sizeof t);
		sb_str(&b, ds_mark(d.state));
		sb_chr(&b, ' ');
		sb_str(&b, ds_word(d.state));
		gfx_text(f, x + bw - 4 - gfx_text_width(f, t), my, t, ds_color(d.state));
	}
}

static void chat_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	int w = gfx_width();
	chat_rebuild();
	gfx_clear(ui_col.bg);
	char who[CODEPLUG_NAME_LEN + 1];
	bool named = v2_who(ch_peer, who, sizeof who);
	int y = ui_draw_top(ui_view(), &ui_st, NULL, who);
	// under the title: the callsign after a contact's name, or what the Everyone chat is
	char h[48];
	sbuf_t b;
	sb_init(&b, h, sizeof h);
	if (ch_peer == M17L_CONV_BCAST) {
		sb_str(&b, TR(M17A_V2_BCAST_NOTE, "To all stations, no receipts"));
	} else {
		char call[12];
		m17l_addr_text(ch_peer, call);
		if (named) {
			sb_str(&b, call);
			sb_str(&b, ", ");
		}
		sb_u32(&b, th2_n, 1);
		sb_str(&b, TR(M17A_V2_N_MSGS, " messages"));
	}
	int hw = gfx_text_width(f, h);
	gfx_text(f, v2_x(2, hw), y, h, ui_col.dim);
	y += f->h + 2;
	int bottom = L->hint_y - 2, bw = w * 3 / 4;
	uint8_t n = chat_count();
	if (n == 0) {
		const char *l1 = TR(M17A_V2_CHAT_EMPTY, "No messages in this chat");
		gfx_text(f, (w - gfx_text_width(f, l1)) / 2, y + (bottom - y) / 2 - f->h, l1, ui_col.dim);
	} else {
		// the first block shown: as many before the focus as fit with it, so the newest sits at the bottom
		int used = chat_block_h(f, bw, th2_focus);
		uint8_t top = th2_focus;
		while (top > 0 && used + chat_block_h(f, bw, (uint8_t)(top - 1u)) <= bottom - y) {
			top--;
			used += chat_block_h(f, bw, top);
		}
		// room left below the focus: fill it with older blocks first only when the focus is the last one
		if (top > 0)
			gfx_fill(w / 2 - 1, y - 2, 3, 2, ui_col.dim);
		int yy = y;
		for (uint8_t k = top; k < n; k++) {
			int bh = chat_block_h(f, bw, k);
			if (yy + bh - 4 > bottom)
				break;
			chat_block(f, yy, bw, k);
			yy += bh;
		}
	}
	ui_draw_banner(&ui_st);
	ui_draw_bottom(&ui_st, TR(M17A_V2_HINT_CHAT, "OK info  # menu  Back"));
}

static void chat_open_info(void)
{
	bool out;
	if (th2_focus >= th2_n) {		// the draft: Write opens with it
		compose_open(ch_peer, "");
		return;
	}
	const m17l_msg_t *m = chat_msg(th2_focus, &out);
	if (m == NULL)
		return;
	mi_local = m->local;
	ui_push(SCR_M17A_MINFO, 0);
}

static bool chat_key(const input_event_t *ev)
{
	chat_rebuild();
	if (v2_move(ev, &th2_focus, chat_count())) {
		ui_dirty();
		return true;
	}
	if (ev->gesture != GESTURE_PRESS)
		return false;
	bool out;
	const m17l_msg_t *m;
	switch (ev->action) {
	case ACT_SELECT:
		chat_open_info();
		return true;
	case ACT_CONTEXT:
		m = th2_focus < th2_n ? chat_msg(th2_focus, &out) : NULL;
		if (m != NULL) {
			mi_local = m->local;
			ma_from_chat = true;
			ui_push(SCR_M17A_MACT, 0);
		} else {
			ca_mode = 1;
			ui_push(SCR_M17A_CACT, 0);
		}
		return true;
	default:
		return false;
	}
}

static void chat_enter(void)
{
	// opening a chat reads it: its received messages are marked read (here, on this radio only)
	(void)m17l_conv_mark_read(v2_msgr(), ch_peer);
	th2_n = m17l_conv_thread(v2_msgr(), ch_peer, th2_rows);
	th2_focus = (uint8_t)(chat_count() > 0 ? chat_count() - 1u : 0);	// the newest
}

const ui_scr_def_t m17a_chat_screen = {
	.name = "m17a-chat", .flags = 0, .prefix = TRN(M17A_V2_TITLE_CHAT, "Chat"),
	.key = chat_key, .draw = chat_draw, .enter = chat_enter,
};

// ---- message information ----
static const m17l_msg_t *mi_msg(bool *out)
{
	m17l_msgr_t *m = v2_msgr();
	uint8_t r = m17l_conv_ref(m, mi_local);
	*out = r != 0xFFu && m17l_conv_ref_out(r);
	return m17l_conv_msg(m, r);
}

static void mi_field(sbuf_t *b, const char *label, const char *value)
{
	sb_str(b, label);
	sb_str(b, value);
	sb_chr(b, '\n');
}

// The page: the text first (what the operator came for), then every field the store has. A field the store does not
// keep says so; nothing is filled in
static const char *mi_text(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	sbuf_t b;
	char t[CODEPLUG_NAME_LEN + 16], call[12];
	sb_init(&b, body_text, sizeof body_text);
	if (m == NULL) {
		sb_str(&b, TR(M17A_GONE, "This message is gone"));
		return body_text;
	}
	if (m->flags & M17L_MSG_F_STATUS) {
		sb_str(&b, TR(M17A_STATUS, "Status "));
		sb_u32(&b, m->code, 1);
		sb_str(&b, ": ");
	}
	TO_DISPLAY(m->text, v2_disp, sizeof v2_disp);
	sb_str(&b, v2_disp);
	sb_str(&b, "\n\n");
	// who
	bool named = v2_who(m->peer, t, sizeof t);
	m17l_addr_text(m->peer, call);
	sb_str(&b, out ? TR(M17A_MI_TO, "To: ") : TR(M17A_MI_FROM, "From: "));
	sb_str(&b, t);
	if (named) {
		sb_str(&b, " (");
		sb_str(&b, call);
		sb_chr(&b, ')');
	}
	sb_chr(&b, '\n');
	// the other end: a received message's destination is not kept by the store
	sb_str(&b, out ? TR(M17A_MI_FROM, "From: ") : TR(M17A_MI_TO, "To: "));
	if (out) {
		m17l_apps_t *a = apps();
		uint64_t own = a != NULL ? a->ops.own(a->ops.ctx) : 0;
		if (own != 0) {
			m17l_addr_text(own, call);
			sb_str(&b, call);
		} else {
			sb_str(&b, TR(M17A_MI_NO_CALL, "no callsign set"));
		}
	} else {
		sb_str(&b, TR(M17A_MI_NOT_KEPT, "not recorded"));
	}
	sb_chr(&b, '\n');
	mi_field(&b, TR(M17A_MI_DIR, "Direction: "), out ? TR(M17A_MI_OUT, "outgoing") : TR(M17A_MI_IN, "incoming"));
	sb_str(&b, out ? TR(M17A_MI_SENT_AT, "Sent: ") : TR(M17A_MI_RX_AT, "Received: "));
	if (m17l_conv_time_known(m)) {
		age_text(&b, m->at_ms);
		sb_str(&b, TR(M17A_AGO, " ago"));
	} else {
		sb_str(&b, TR(M17A_MI_NO_TIME, "time not recorded"));
	}
	sb_chr(&b, '\n');
	m17l_ds_info_t d = v2_ds(m, out);
	if (out) {
		sb_str(&b, TR(M17A_MI_STATE, "Status: "));
		sb_str(&b, ds_word(d.state));
		sb_chr(&b, '\n');
		const char *det = ds_detail(d, m);
		if (det[0] != '\0') {
			sb_str(&b, det);
			sb_chr(&b, '\n');
		}
	}
	mi_field(&b, TR(M17A_MI_ROUTE, "Route: "), m->via == M17L_VIA_VOICE || (m->flags & M17L_MSG_F_VOICE) ?
		TR(M17A_MI_VOICE, "in a voice transmission") : (m->flags & M17L_MSG_F_SMS) || (m->flags & M17L_MSG_F_LONG) ?
		TR(M17A_MI_SMS, "M17 SMS") : TR(M17A_MI_PACKET, "M17Link data packet"));
	mi_field(&b, TR(M17A_MI_TYPE, "Type: "), (m->flags & M17L_MSG_F_STATUS) ? TR(M17A_MI_T_STATUS, "status") :
		TR(M17A_MI_T_TEXT, "text"));
	if (!out)
		mi_field(&b, TR(M17A_MI_RECEPTION, "Reception: "), TR(M17A_MI_NOT_KEPT, "not recorded"));
	mi_field(&b, TR(M17A_MI_CHANNEL, "Channel: "), TR(M17A_MI_NOT_KEPT, "not recorded"));
	sb_str(&b, TR(M17A_DET_SIZE, "Size: "));
	sb_u32(&b, (uint32_t)strlen(m->text), 1);
	sb_str(&b, TR(M17A_BODY_BYTES, " bytes"));
	if (m->flags & M17L_MSG_F_CUT) {
		sb_str(&b, ", ");
		sb_str(&b, TR(M17A_MI_CUT, "end missing"));
	}
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_MI_ID, "Local ID: "));
	sb_u32(&b, m->local, 1);
	if (m17l_conv_fav_msg(&cs, m->local)) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_MI_FAV, "Favorite"));
	}
	return body_text;
}

// The page drawn in the small font, scrolled by lines; labels dim. The message's own lines are drawn as written
static void mi_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	int w = gfx_width();
	const char *text = mi_text();
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, TR(M17A_V2_TITLE_INFO, "Message"), NULL);
	int rows = (L->hint_y - y) / f->h;
	if (rows < 1)
		rows = 1;
	// the message itself is the text before the first blank line
	const char *fields = strstr(text, "\n\n");
	int total = 0;
	for (const char *t = text; *t; total++)
		t = ui_wrap_line(f, t, w - 6, v2_line, sizeof v2_line);
	mi_max = (uint16_t)(total > rows ? total - rows : 0);
	if (mi_first > mi_max)
		mi_first = mi_max;
	const char *t = text;
#if CONFIG_M17LINK_HEBREW
	int level = 0;
#endif
	for (int i = 0; *t; i++) {
		bool starts = t == text || t[-1] == '\n', field = fields != NULL && t > fields;
#if CONFIG_M17LINK_HEBREW
		if (starts)
			level = m17h_disp_level(t);
#endif
		const char *colon = field && starts ? strchr(t, ':') : NULL;
		const char *eol = strchr(t, '\n');
		size_t lab = colon != NULL && (eol == NULL || colon < eol) && colon - t < 24 ? (size_t)(colon - t + 1) : 0;
		t = ui_wrap_line(f, t, w - 6, v2_line, sizeof v2_line);
		int r = i - mi_first;
		if (r < 0)
			continue;
		if (r >= rows)
			break;
		int yy = y + r * f->h;
		if (lab > 0 && lab < strlen(v2_line)) {
			char label[25];
			memcpy(label, v2_line, lab);
			label[lab] = '\0';
			int lw = gfx_text_width(f, label);
			const char *val = v2_line + lab;
			while (*val == ' ')
				val++;
			if (v2_rtl()) {
				gfx_text(f, w - 3 - lw, yy, label, ui_col.dim);
				gfx_text_base(1);
				gfx_text(f, w - 3 - lw - f->w - gfx_text_width(f, val), yy, val, ui_col.fg);
				gfx_text_base(-1);
			} else {
				gfx_text(f, 3, yy, label, ui_col.dim);
				gfx_text(f, 3 + lw + f->w, yy, val, ui_col.fg);
			}
		} else {
#if CONFIG_M17LINK_HEBREW
			gfx_text_base(level);
			gfx_text(f, level ? w - 3 - gfx_text_width(f, v2_line) : 3, yy, v2_line, field ? ui_col.dim : ui_col.fg);
			gfx_text_base(-1);
#else
			gfx_text(f, 3, yy, v2_line, field ? ui_col.dim : ui_col.fg);
#endif
		}
	}
	if (mi_first > 0)
		gfx_fill(w - 3, y, 3, 3, ui_col.dim);
	if (mi_first < mi_max)
		gfx_fill(w - 3, y + rows * f->h - 3, 3, 3, ui_col.dim);
	ui_draw_banner(&ui_st);
	ui_draw_bottom(&ui_st, mi_max > 0 ? TR(M17A_V2_HINT_INFO_MORE, "Up/Dn more  OK actions") :
		TR(M17A_V2_HINT_INFO, "OK actions  Back"));
}

static bool mi_key(const input_event_t *ev)
{
	int dir = ev->action == ACT_NAV_UP ? -1 : ev->action == ACT_NAV_DOWN ? 1 :
		ev->action == ACT_ENC_STEP ? (ev->value > 0 ? 1 : -1) : 0;
	if (dir != 0 && (ev->gesture == GESTURE_PRESS || ev->gesture == GESTURE_REPEAT || ev->action == ACT_ENC_STEP)) {
		int f = mi_first + dir;
		mi_first = (uint16_t)(f < 0 ? 0 : f > mi_max ? mi_max : f);
		ui_dirty();
		return true;
	}
	if (ev->gesture == GESTURE_PRESS && (ev->action == ACT_SELECT || ev->action == ACT_CONTEXT)) {
		bool out;
		if (mi_msg(&out) != NULL) {
			ma_from_chat = false;
			ui_push(SCR_M17A_MACT, 0);
		}
		return true;
	}
	return false;
}

static void mi_enter(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	mi_first = 0;
	if (m != NULL && !out)
		(void)m17l_msgr_mark_read(v2_msgr(), m->local);	// opened: read here
}

const ui_scr_def_t m17a_minfo_screen = {
	.name = "m17a-minfo", .flags = 0, .prefix = TRN(M17A_V2_TITLE_INFO, "Message"),
	.key = mi_key, .draw = mi_draw, .enter = mi_enter,
};

// ---- message actions ----
enum { MA_REPLY, MA_QUICK, MA_INFO, MA_RESEND, MA_FAV, MA_READ, MA_SAVEQ, MA_CHAT, MA_DELETE, MA_N };
static uint8_t ma_list[MA_N], ma_n;

static uint16_t ma_count(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	ma_n = 0;
	if (m == NULL)
		return 0;
	ma_list[ma_n++] = MA_REPLY;
	ma_list[ma_n++] = MA_QUICK;
	if (ma_from_chat)
		ma_list[ma_n++] = MA_INFO;
	if (out) {
		m17l_ds_info_t d = v2_ds(m, true);
		if (d.state == M17L_DS_FAILED || d.state == M17L_DS_UNCERTAIN)
			ma_list[ma_n++] = MA_RESEND;
	}
	ma_list[ma_n++] = MA_FAV;
	if (!out)
		ma_list[ma_n++] = MA_READ;
	if (!(m->flags & M17L_MSG_F_STATUS))
		ma_list[ma_n++] = MA_SAVEQ;
	if (ma_from_chat)
		ma_list[ma_n++] = MA_CHAT;
	ma_list[ma_n++] = MA_DELETE;
	return ma_n;
}

static void ma_item(uint16_t i, ui_item_t *it)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	if (m == NULL || i >= ma_n)
		return;
	switch (ma_list[i]) {
	case MA_REPLY: str_copy(it->label, sizeof it->label, m->peer == M17L_CONV_BCAST ?
		TR(M17A_MA_WRITE_ALL, "Write to everyone") : TR(M17A_MA_REPLY, "Reply")); break;
	case MA_QUICK: str_copy(it->label, sizeof it->label, TR(M17A_ROW_REPLY_QUICK, "Quick reply")); break;
	case MA_INFO: str_copy(it->label, sizeof it->label, TR(M17A_MA_INFO, "Message information")); break;
	case MA_RESEND: str_copy(it->label, sizeof it->label, TR(M17A_ROW_RESEND, "Send again")); break;
	case MA_FAV:
		str_copy(it->label, sizeof it->label, m17l_conv_fav_msg(&cs, m->local) ?
			TR(M17A_MA_UNFAV, "Remove from favorites") : TR(M17A_MA_FAV, "Add to favorites"));
		break;
	case MA_READ:
		str_copy(it->label, sizeof it->label, (m->flags & M17L_MSG_F_UNREAD) ? TR(M17A_MA_READ, "Mark as read") :
			TR(M17A_MA_UNREAD, "Mark as unread"));
		break;
	case MA_SAVEQ: str_copy(it->label, sizeof it->label, TR(M17A_MA_SAVEQ, "Save as a quick reply")); break;
	case MA_CHAT: str_copy(it->label, sizeof it->label, TR(M17A_MA_CHAT, "Chat options")); break;
	default:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_DELETE, "Delete"));
		it->flags |= UI_ITEM_WARN;
		break;
	}
}

static void ma_select(uint16_t i, bool hold)
{
	(void)hold;
	bool out;
	m17l_msgr_t *mg = v2_msgr();
	const m17l_msg_t *m = mi_msg(&out);
	if (m == NULL || mg == NULL || i >= ma_n)
		return;
	switch (ma_list[i]) {
	case MA_REPLY:
		v2_pop_actions();
		compose_open(m->peer, "");
		return;
	case MA_QUICK:
		c_dst = m->peer;
		ui_push(SCR_M17A_QR, 0);
		return;
	case MA_INFO:
		ui_pop();
		ui_push(SCR_M17A_MINFO, 0);
		return;
	case MA_RESEND:
		// the operator's own Send again (Phase 11): never by itself
		ui_toast(m17l_msgr_resend(mg, m->local) ? TR(M17A_TOAST_RESENT, "Sending again") :
			TR(M17A_TOAST_NO_RESEND, "Not now: it is under way or delivered"));
		ui_pop();
		return;
	case MA_FAV: {
		bool on = !m17l_conv_fav_msg(&cs, m->local);
		if (!m17l_conv_set_fav_msg(&cs, m->local, on))
			ui_toast(TR(M17A_TOAST_FAV_FULL, "Favorites are full: remove one first"));
		else
			ui_toast(on ? TR(M17A_TOAST_FAV_ON, "Added to favorites") : TR(M17A_TOAST_FAV_OFF, "Removed from favorites"));
		ui_dirty();
		return;
	}
	case MA_READ:
		if (m->flags & M17L_MSG_F_UNREAD)
			(void)m17l_msgr_mark_read(mg, m->local);
		else
			(void)m17l_msgr_mark_unread(mg, m->local);
		ui_toast((m->flags & M17L_MSG_F_UNREAD) ? TR(M17A_TOAST_UNREAD, "Marked as unread") :
			TR(M17A_TOAST_READ, "Marked as read"));
		v2_pop_to(SCR_M17A_CHATS);
		return;
	case MA_SAVEQ:
		if (strlen(m->text) > M17L_MSGR_QUICK_LEN) {
			ui_toast(TR(M17A_QA_TOO_LONG, "Too long for a saved reply"));
		} else if (m17l_conv_quick_free(mg) < 0) {
			ui_toast(TR(M17A_TOAST_QR_FULL, "Quick replies are full: delete one first"));
		} else if (m17l_conv_quick_add(mg, m->text) >= 0) {
			ui_toast(TR(M17A_TOAST_QR_SAVED, "Saved as a quick reply"));
		}
		return;
	case MA_CHAT:
		ch_peer = m->peer;
		ca_mode = 1;
		ui_push(SCR_M17A_CACT, 0);
		return;
	default:
		cf_kind = CF_DEL_MSG;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	}
}

static const char *ma_body(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	sbuf_t b;
	sb_init(&b, body_text, sizeof body_text);
	if (m != NULL) {
		TO_DISPLAY(m->text, v2_disp, sizeof v2_disp);
		gfx_text_fit_end(ui_layout.small, v2_disp, gfx_width() - 4, v2_line, sizeof v2_line);
		sb_str(&b, v2_line);
	}
	return body_text;
}

const ui_scr_def_t m17a_mact_screen = {
	.name = "m17a-mact", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_MACT, "Message actions"),
	.hint = TRN(HINT_BACK, "Back"), .count = ma_count, .item = ma_item, .select = ma_select, .body = ma_body,
};

// ---- chat actions and the Chats menu ----
enum { CA_OPEN, CA_WRITE, CA_QUICK, CA_READ, CA_FAV, CA_DELETE, CA_NEW, CA_SEARCH, CA_FILTER, CA_CLEAR, CA_QR,
	CA_CLASSIC, CA_N };
static uint8_t ca_list[CA_N], ca_n;

static uint64_t ca_peer(void)
{
	if (ca_mode == 1)
		return ch_peer;
	return ch_n > 0 ? m17l_conv_row_peer(v2_msgr(), ch_rows[ch_focus], v2_draft_peer()) : 0;
}

// The chat has a received message (read marks are for those only)
static bool v2_has_in(uint64_t peer)
{
	m17l_msgr_t *mg = v2_msgr();
	for (unsigned k = 0; mg != NULL && k < mg->n_inbox; k++)
		if (mg->inbox[k].peer == peer)
			return true;
	return false;
}

static uint16_t ca_count(void)
{
	ca_n = 0;
	if (ca_mode == 0)
		chats_rebuild();
	if (ca_peer() != 0) {
		if (ca_mode == 0)
			ca_list[ca_n++] = CA_OPEN;
		ca_list[ca_n++] = CA_WRITE;
		ca_list[ca_n++] = CA_QUICK;
		if (v2_has_in(ca_peer()))
			ca_list[ca_n++] = CA_READ;
		ca_list[ca_n++] = CA_FAV;
		ca_list[ca_n++] = CA_DELETE;
	}
	if (ca_mode == 0) {
		ca_list[ca_n++] = CA_NEW;
		ca_list[ca_n++] = CA_SEARCH;
		ca_list[ca_n++] = CA_FILTER;
		ca_list[ca_n++] = CA_CLEAR;
		ca_list[ca_n++] = CA_QR;
		ca_list[ca_n++] = CA_CLASSIC;
	}
	return ca_n;
}

static void ca_item(uint16_t i, ui_item_t *it)
{
	m17l_conv_sum_t s;
	if (i >= ca_n)
		return;
	uint64_t p = ca_peer();
	m17l_conv_summary(v2_msgr(), &cs, p, v2_draft_peer(), v2_now(), &s);
	switch (ca_list[i]) {
	case CA_OPEN: str_copy(it->label, sizeof it->label, TR(M17A_CA_OPEN, "Open chat")); break;
	case CA_WRITE: str_copy(it->label, sizeof it->label, TR(M17A_CA_WRITE, "Write a message")); break;
	case CA_QUICK: str_copy(it->label, sizeof it->label, TR(M17A_ROW_REPLY_QUICK, "Quick reply")); break;
	case CA_READ:
		str_copy(it->label, sizeof it->label, s.unread > 0 ? TR(M17A_CA_READ, "Mark chat as read") :
			TR(M17A_CA_UNREAD, "Mark chat as unread"));
		break;
	case CA_FAV:
		str_copy(it->label, sizeof it->label, s.fav ? TR(M17A_CA_UNFAV, "Remove chat from favorites") :
			TR(M17A_CA_FAV, "Add chat to favorites"));
		break;
	case CA_DELETE:
		str_copy(it->label, sizeof it->label, TR(M17A_CA_DELETE, "Delete chat"));
		it->flags |= UI_ITEM_WARN;
		break;
	case CA_NEW: str_copy(it->label, sizeof it->label, TR(M17A_CA_NEW, "New message")); break;
	case CA_SEARCH: str_copy(it->label, sizeof it->label, TR(M17A_CA_SEARCH, "Search messages")); break;
	case CA_FILTER:
		str_copy(it->label, sizeof it->label, TR(M17A_CA_FILTER, "Show"));
		str_copy(it->value, sizeof it->value, filter_word(cs.filter));
		break;
	case CA_CLEAR: str_copy(it->label, sizeof it->label, TR(M17A_CA_CLEAR, "Clear read messages")); break;
	case CA_QR: str_copy(it->label, sizeof it->label, TR(M17A_CA_QR, "Quick replies")); break;
	default: str_copy(it->label, sizeof it->label, TR(M17A_CA_CLASSIC, "Classic conversation list")); break;
	}
}

static void ca_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_msgr_t *mg = v2_msgr();
	if (i >= ca_n || mg == NULL)
		return;
	uint64_t p = ca_peer();
	m17l_conv_sum_t s;
	m17l_conv_summary(mg, &cs, p, v2_draft_peer(), v2_now(), &s);
	switch (ca_list[i]) {
	case CA_OPEN:
		ui_pop();
		chats_open_focus();
		return;
	case CA_WRITE:
		v2_pop_actions();
		compose_open(p, "");
		return;
	case CA_QUICK:
		c_dst = p;
		ui_push(SCR_M17A_QR, 0);
		return;
	case CA_READ:
		if (s.unread > 0) {
			(void)m17l_conv_mark_read(mg, p);
			ui_toast(TR(M17A_TOAST_READ, "Marked as read"));
		} else {
			// unread again: the newest received message of the chat
			for (unsigned k = 0; k < mg->n_inbox; k++)
				if (mg->inbox[k].peer == p) {
					(void)m17l_msgr_mark_unread(mg, mg->inbox[k].local);
					break;
				}
			ui_toast(TR(M17A_TOAST_UNREAD, "Marked as unread"));
		}
		v2_pop_to(SCR_M17A_CHATS);
		return;
	case CA_FAV:
		if (!m17l_conv_set_fav_peer(&cs, p, !s.fav))
			ui_toast(TR(M17A_TOAST_FAV_FULL, "Favorites are full: remove one first"));
		else
			ui_toast(!s.fav ? TR(M17A_TOAST_FAV_ON, "Added to favorites") : TR(M17A_TOAST_FAV_OFF, "Removed from favorites"));
		ui_pop();
		return;
	case CA_DELETE:
		ch_peer = p;
		cf_kind = CF_DEL_CHAT;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	case CA_NEW:
		v2_pop_actions();
		compose_open(BCAST, "");
		return;
	case CA_SEARCH:
		input_open_search();
		return;
	case CA_FILTER:
		cs.filter = (uint8_t)((cs.filter + 1u) % M17L_CF_COUNT);
		cs.gen++;
		ch_focus = 0;
		ch_focus_peer = 0;
		ui_dirty();
		return;
	case CA_CLEAR:
		cf_kind = CF_CLEAR_READ;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	case CA_QR:
		c_dst = BCAST;
		ui_push(SCR_M17A_QR, 0);
		return;
	default:
		ui_push(SCR_M17A_CONV, 0);	// the Phase 11 list stays until the Chats have the field hours (KNOWN_ISSUES.md)
		return;
	}
}

static const char *ca_title(void)
{
	static char t[CODEPLUG_NAME_LEN + 1];
	uint64_t p = ca_peer();
	if (p == 0)
		return NULL;
	(void)v2_who(p, t, sizeof t);
	return t;
}

const ui_scr_def_t m17a_cact_screen = {
	.name = "m17a-cact", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_MENU, "Menu"),
	.hint = TRN(HINT_BACK, "Back"), .count = ca_count, .item = ca_item, .select = ca_select, .title = ca_title,
};

// ---- the confirmation of a removal: Cancel first and focused, so one stray OK removes nothing ----
static unsigned cf_what(void)
{
	m17l_msgr_t *mg = v2_msgr();
	m17l_conv_sum_t s;
	switch (cf_kind) {
	case CF_DEL_CHAT:
		m17l_conv_summary(mg, &cs, ch_peer, 0, v2_now(), &s);
		return s.total;
	case CF_CLEAR_READ:
		return m17l_conv_clear_read_count(mg, &cs);
	default:
		return 1;
	}
}

static uint16_t cf_count(void) { return 2; }

static void cf_item(uint16_t i, ui_item_t *it)
{
	if (i == 0) {
		str_copy(it->label, sizeof it->label, TR(M17A_CF_CANCEL, "Cancel, keep everything"));
		return;
	}
	str_copy(it->label, sizeof it->label, cf_kind == CF_CLEAR_READ ? TR(M17A_CF_CLEAR, "Clear them") :
		TR(M17A_CF_DELETE, "Delete"));
	it->flags |= UI_ITEM_WARN;
	if (cf_kind != CF_DEL_QUICK && cf_what() == 0)
		it->flags |= UI_ITEM_DIM;
}

static const char *cf_body(void)
{
	sbuf_t b;
	char who[CODEPLUG_NAME_LEN + 1];
	m17l_conv_sum_t s;
	sb_init(&b, body_text, sizeof body_text);
	switch (cf_kind) {
	case CF_DEL_CHAT:
		(void)v2_who(ch_peer, who, sizeof who);
		m17l_conv_summary(v2_msgr(), &cs, ch_peer, 0, v2_now(), &s);
		sb_str(&b, TR(M17A_CF_CHAT_Q, "Delete the chat with "));
		sb_str(&b, who);
		sb_str(&b, "?\n");
		sb_u32(&b, s.total, 1);
		sb_str(&b, TR(M17A_CF_N_MSGS, " messages, in and out"));
		if (s.fav_msgs > 0) {
			sb_str(&b, TR(M17A_CF_N_FAV, ", favorites included: "));
			sb_u32(&b, s.fav_msgs, 1);
		}
		sb_chr(&b, '.');
		break;
	case CF_CLEAR_READ:
		sb_str(&b, TR(M17A_CF_CLEAR_Q, "Clear the received messages you have read?"));
		sb_chr(&b, '\n');
		sb_u32(&b, cf_what(), 1);
		sb_str(&b, TR(M17A_CF_CLEAR_N, " messages. Unread, favorite and sent messages stay."));
		break;
	case CF_DEL_QUICK:
		sb_str(&b, TR(M17A_CF_QUICK_Q, "Delete this quick reply?"));
		sb_chr(&b, '\n');
		TO_DISPLAY(qk_text(qp_row), v2_disp, sizeof v2_disp);
		sb_str(&b, v2_disp);
		break;
	default: {
		bool out;
		const m17l_msg_t *m = mi_msg(&out);
		sb_str(&b, TR(M17A_CF_MSG_Q, "Delete this message?"));
		if (m != NULL) {
			sb_chr(&b, '\n');
			TO_DISPLAY(m->text, v2_disp, sizeof v2_disp);
			sb_str(&b, v2_disp);
		}
		break;
	}
	}
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_CF_LOCAL, "Only on this radio. It cannot be undone."));
	return body_text;
}

static void cf_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_msgr_t *mg = v2_msgr();
	if (i == 0 || mg == NULL) {
		ui_pop();
		return;
	}
	static char done[40];	// the toast keeps the pointer
	sbuf_t b;
	sb_init(&b, done, sizeof done);
	unsigned n = 0;
	switch (cf_kind) {
	case CF_DEL_CHAT:
		n = m17l_conv_delete(mg, &cs, ch_peer, false);
		if (d_dst == ch_peer)
			d_text[0] = '\0';	// the chat's draft goes with it
		v2_pop_to(SCR_M17A_CHATS);
		break;
	case CF_CLEAR_READ:
		n = m17l_conv_clear_read(mg, &cs);
		v2_pop_to(SCR_M17A_CHATS);
		break;
	case CF_DEL_QUICK:
		if (qp_row >= QK_HE && m17l_conv_quick_delete(mg, &cs, (unsigned)(qp_row - QK_HE)))
			n = 1;
		v2_pop_to(SCR_M17A_QR);
		ui_toast(n ? TR(M17A_TOAST_DELETED, "Deleted") : TR(M17A_TOAST_NOTHING, "Nothing was deleted"));
		return;
	default:
		n = m17l_conv_delete_msg(mg, &cs, mi_local) ? 1u : 0u;
		v2_pop_to(SCR_M17A_CHAT);
		break;
	}
	sb_str(&b, TR(M17A_TOAST_DELETED_N, "Deleted: "));
	sb_u32(&b, n, 1);
	ui_toast(done);
	ui_dirty();
}

const ui_scr_def_t m17a_confirm_screen = {
	.name = "m17a-confirm", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_CONFIRM, "Are you sure?"),
	.hint = TRN(HINT_BACK, "Back"), .count = cf_count, .item = cf_item, .select = cf_select, .body = cf_body,
};

// ---- search ----
static bool sr_name(void *ctx, uint64_t addr, char *out, size_t cap)
{
	(void)ctx;
	if (!v2_name_of(addr, v2_name))
		return false;
	str_copy(out, cap, v2_name);
	return true;
}

static uint16_t sr_count(void)
{
	sr_n = m17l_conv_search(v2_msgr(), sq, sr_name, NULL, sr_rows);
	return sr_n;
}

static void sr_item(uint16_t i, ui_item_t *it)
{
	const m17l_msg_t *m = i < sr_n ? m17l_conv_msg(v2_msgr(), sr_rows[i]) : NULL;
	if (m == NULL)
		return;
	char who[CODEPLUG_NAME_LEN + 1];
	sbuf_t b;
	(void)v2_who(m->peer, who, sizeof who);
	sb_init(&b, it->label, sizeof it->label);
	sb_str(&b, who);
	sb_str(&b, ": ");
	if (m17l_conv_ref_out(sr_rows[i]))
		sb_str(&b, TR(M17A_CV_ME, "Me: "));
	label_preview(it, &b, m->text);
	sb_init(&b, it->value, sizeof it->value);
	v2_age(&b, m);
}

static void sr_select(uint16_t i, bool hold)
{
	(void)hold;
	const m17l_msg_t *m = i < sr_n ? m17l_conv_msg(v2_msgr(), sr_rows[i]) : NULL;
	if (m == NULL)
		return;
	mi_local = m->local;
	ui_push(SCR_M17A_MINFO, 0);
}

static const char *sr_title(void)
{
	TO_DISPLAY(sq, v2_disp, sizeof v2_disp);
	return v2_disp;
}

const ui_scr_def_t m17a_search_screen = {
	.name = "m17a-search", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_SEARCH, "Search:"),
	.empty = TRN(M17A_V2_SEARCH_NONE, "No message has this text"), .hint = TRN(HINT_BACK, "Back"),
	.count = sr_count, .item = sr_item, .select = sr_select, .title = sr_title,
};

// Called by the keypad editor when its search text is done
static void v2_search_done(const char *utf8)
{
	str_copy(sq, sizeof sq, utf8);
	if (sq[0] != '\0')
		ui_push(SCR_M17A_SEARCH, 0);
}

// ---- quick replies: favorites first, a preview before use, add, delete with a confirmation ----
// Rows: the radio's own replies (favorites first), the built-in ones, then "Add a reply". Use opens Write with the
// text and the destination: Send there is the confirmation, as before (nothing is sent from here)
static uint8_t qr_order[M17L_MSGR_QUICK], qr_own;

static uint16_t qr_count(void)
{
	qr_own = m17l_conv_quick_order(v2_msgr(), &cs, qr_order);
	return (uint16_t)(qr_own + QK_HE + 1u);
}

// The classic list's row of a manager row (0xFFFF: the Add row)
static uint16_t qr_row_of(uint16_t i)
{
	if (i < qr_own)
		return (uint16_t)(QK_HE + qr_order[i]);
	if (i < qr_own + QK_HE)
		return (uint16_t)(i - qr_own);
	return 0xFFFFu;
}

static void qr_item(uint16_t i, ui_item_t *it)
{
	uint16_t r = qr_row_of(i);
	sbuf_t b;
	if (r == 0xFFFFu) {
		str_copy(it->label, sizeof it->label, TR(M17A_QR_ADD, "+ Add a reply"));
		sb_init(&b, it->value, sizeof it->value);
		sb_u32(&b, m17l_conv_quick_used(v2_msgr()), 1);
		sb_chr(&b, '/');
		sb_u32(&b, M17L_MSGR_QUICK, 1);
		if (m17l_conv_quick_free(v2_msgr()) < 0)
			it->flags |= UI_ITEM_DIM;
		return;
	}
	sb_init(&b, it->label, sizeof it->label);
	if (r >= QK_HE && m17l_conv_qfav(&cs, m17l_msgr_quick_id(v2_msgr(), r - QK_HE)))
		sb_str(&b, "* ");
	TO_DISPLAY(qk_text(r), v2_disp, sizeof v2_disp);
	sb_str(&b, v2_disp);
	it->flags |= UI_ITEM_PREVIEW;
	if (r < QK_HE)
		str_copy(it->value, sizeof it->value, TR(M17A_QR_BUILTIN, "built in"));
}

static void qr_select(uint16_t i, bool hold)
{
	(void)hold;
	uint16_t r = qr_row_of(i);
	m17l_msgr_t *mg = v2_msgr();
	if (mg == NULL)
		return;
	if (r == 0xFFFFu) {
		int slot = m17l_conv_quick_free(mg);
		if (slot < 0)
			ui_toast(TR(M17A_TOAST_QR_FULL, "Quick replies are full: delete one first"));
		else
			input_open_quick((unsigned)slot);
		return;
	}
	qp_row = r;
	ui_push(SCR_M17A_QPREV, 0);
}

static void qr_context(uint16_t i)
{
	uint16_t r = qr_row_of(i);
	if (r == 0xFFFFu)
		return;
	qa_row = r;			// the Phase 11 actions: edit, move, delete, restore (own) or copy (built in)
	ui_push(SCR_M17A_QK_ACT, 0);
}

static const char *qr_body(void)
{
	sbuf_t b;
	char who[CODEPLUG_NAME_LEN + 1];
	sb_init(&b, body_text, sizeof body_text);
	sb_str(&b, TR(M17A_QR_FOR, "For: "));
	(void)v2_who(c_dst, who, sizeof who);
	sb_str(&b, who);
	if (m17l_conv_quick_free(v2_msgr()) < 0) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_QR_FULL, "Storage full: delete a reply to add another."));
	}
	return body_text;
}

const ui_scr_def_t m17a_qr_screen = {
	.name = "m17a-qr", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_QR, "Quick replies"),
	.hint = TRN(M17A_V2_HINT_QR, "OK preview  # change  Back"), .count = qr_count, .item = qr_item,
	.select = qr_select, .context = qr_context, .body = qr_body,
};

enum { QP_USE, QP_EDIT, QP_FAV, QP_DELETE };
static bool qp_own(void) { return qp_row >= QK_HE; }
static uint16_t qp_count(void) { return qp_own() ? 4u : 2u; }

static void qp_item(uint16_t i, ui_item_t *it)
{
	switch (i) {
	case QP_USE: str_copy(it->label, sizeof it->label, TR(M17A_QP_USE, "Use in a message")); break;
	case QP_EDIT: str_copy(it->label, sizeof it->label, TR(M17A_QP_EDIT, "Edit it, then send")); break;
	case QP_FAV:
		str_copy(it->label, sizeof it->label, m17l_conv_qfav(&cs, m17l_msgr_quick_id(v2_msgr(), qp_row - QK_HE)) ?
			TR(M17A_MA_UNFAV, "Remove from favorites") : TR(M17A_MA_FAV, "Add to favorites"));
		break;
	default:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_DELETE, "Delete"));
		it->flags |= UI_ITEM_WARN;
		break;
	}
}

static void qp_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_msgr_t *mg = v2_msgr();
	const char *t = qk_text(qp_row);
	if (mg == NULL || t[0] == '\0')
		return;
	uint64_t d = c_dst;
	switch (i) {
	case QP_USE:
	case QP_EDIT:
		// Write with the text and the destination; Send there is the operator's confirmation
		v2_pop_actions();
		compose_open(d, t);
		if (i == QP_EDIT)
			input_open();
		return;
	case QP_FAV: {
		uint8_t id = m17l_msgr_quick_id(mg, qp_row - QK_HE);
		bool on = !m17l_conv_qfav(&cs, id);
		if (m17l_conv_set_qfav(&cs, id, on))
			ui_toast(on ? TR(M17A_TOAST_FAV_ON, "Added to favorites") : TR(M17A_TOAST_FAV_OFF, "Removed from favorites"));
		ui_dirty();
		return;
	}
	default:
		cf_kind = CF_DEL_QUICK;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	}
}

static const char *qp_body(void)
{
	sbuf_t b;
	const char *t = qk_text(qp_row);
	sb_init(&b, body_text, sizeof body_text);
	TO_DISPLAY(t, v2_disp, sizeof v2_disp);
	sb_str(&b, v2_disp);
	sb_chr(&b, '\n');
	sb_u32(&b, (uint32_t)strlen(t), 1);
	sb_chr(&b, '/');
	sb_u32(&b, qp_own() ? M17L_MSGR_QUICK_LEN : M17L_MSGR_TEXT, 1);
	sb_str(&b, qp_own() ? TR(M17A_QA_MINE, " bytes, my reply") : TR(M17A_QA_BUILTIN, " bytes, built in"));
	return body_text;
}

const ui_scr_def_t m17a_qprev_screen = {
	.name = "m17a-qprev", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_QPREV, "Quick reply"),
	.hint = TRN(HINT_BACK, "Back"), .count = qp_count, .item = qp_item, .select = qp_select, .body = qp_body,
};

// ---- the simulator's expect: keys (tests/host/sim/m17l_apps_sim.c, m17a_cv_<key>) ----
bool m17a_chats_expect(const char *key, char *got, size_t cap);
bool m17a_chats_expect(const char *key, char *got, size_t cap)
{
	sbuf_t b;
	sb_init(&b, got, cap);
	m17l_msgr_t *mg = v2_msgr();
	if (strcmp(key, "filter") == 0) {
		sb_str(&b, m17l_conv_filter_name(cs.filter));
	} else if (strcmp(key, "n") == 0) {
		chats_rebuild();
		sb_u32(&b, ch_n, 1);
	} else if (strcmp(key, "favpeers") == 0 || strcmp(key, "favmsgs") == 0) {
		unsigned n = 0;
		for (unsigned i = 0; i < M17L_CONV_FAV_PEERS && key[3] == 'p'; i++)
			n += cs.fav_peer[i] != 0;
		for (unsigned i = 0; i < M17L_CONV_FAV_MSGS && key[3] == 'm'; i++)
			n += cs.fav_msg[i] != 0;
		sb_u32(&b, n, 1);
	} else if (strcmp(key, "qfav") == 0) {
		unsigned n = 0;
		for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
			n += cs.qfav[i] != 0;
		sb_u32(&b, n, 1);
	} else if (strcmp(key, "ds") == 0) {	// the newest sent message's Phase 19A state
		const m17l_msg_t *m = mg != NULL ? m17l_msgr_sent_at(mg, 0) : NULL;
		sb_str(&b, m != NULL ? m17l_ds_name(v2_ds(m, true).state) : "none");
	} else if (strcmp(key, "peer") == 0) {	// the open chat
		char call[12];
		m17l_addr_text(ch_peer, call);
		sb_str(&b, call);
	} else if (strcmp(key, "first") == 0) {	// the first conversation of the list
		char call[12];
		chats_rebuild();
		m17l_addr_text(ch_n > 0 ? m17l_conv_row_peer(mg, ch_rows[0], v2_draft_peer()) : 0, call);
		sb_str(&b, ch_n > 0 ? call : "none");
	} else if (strcmp(key, "draft") == 0) {
		sb_str(&b, d_text[0] != '\0' ? "yes" : "no");
	} else {
		return false;
	}
	return true;
}
#endif

// ======================= stations heard =======================
static uint16_t st_count(void)
{
	m17l_apps_t *a = apps();
	uint16_t n = 0;
	for (unsigned i = 0; a != NULL && i < M17L_MSGR_STATIONS; i++)
		n = (uint16_t)(n + (m17l_msgr_station_at(&a->msgr, i) != NULL));
	return n;
}

static const m17l_station_t *st_at(uint16_t row)
{
	m17l_apps_t *a = apps();
	for (unsigned i = 0; a != NULL && i < M17L_MSGR_STATIONS; i++) {
		const m17l_station_t *s = m17l_msgr_station_at(&a->msgr, i);
		if (s != NULL && row-- == 0)
			return s;
	}
	return NULL;
}

static void st_item(uint16_t i, ui_item_t *it)
{
	const m17l_station_t *s = st_at(i);
	char call[12];
	sbuf_t b;
	if (s == NULL)
		return;
	m17l_addr_text(s->addr, call);
	str_copy(it->label, sizeof it->label, call);
	sb_init(&b, it->value, sizeof it->value);
	if (s->has_bat) {
		sb_u32(&b, s->bat.mv / 1000u, 1);
		sb_chr(&b, '.');
		sb_u32(&b, (s->bat.mv % 1000u) / 10u, 2);
		sb_str(&b, "V ");
	}
	if (s->has_loc)
		sb_str(&b, TR(M17A_VALUE_POS, "pos "));
	if (s->has_status) {
		sb_chr(&b, 'S');
		sb_u32(&b, s->status, 1);
		sb_chr(&b, ' ');
	}
	age_text(&b, s->at_ms);
}

static void st_select(uint16_t i, bool hold)
{
	(void)hold;
	const m17l_station_t *s = st_at(i);
	static char t[48];
	static char c[M17L_VD_COORD_TEXT];	// static: off the UI task's stack (docs/phase16/STACK_REPORT.md)
	sbuf_t b;
	if (s == NULL)
		return;
	if (!s->has_loc) {
		compose_open(s->addr, "");
		return;
	}
	sb_init(&b, t, sizeof t);
	// the sign is written apart from the integer part (Phase 16: -0.5 used to show as 0.5000)
	m17l_vd_coord_text(c, sizeof c, s->loc.lat_e7);
	sb_str(&b, c);
	sb_str(&b, " ");
	m17l_vd_coord_text(c, sizeof c, s->loc.lon_e7);
	sb_str(&b, c);
	ui_toast(t);
}

const ui_scr_def_t m17a_stations_screen = {
	.name = "m17a-stations", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_STATIONS, "Stations heard"),
	.empty = TRN(M17A_EMPTY_STATIONS, "No reports heard yet"),
	.hint = TRN(HINT_BACK, "Back"), .count = st_count, .item = st_item, .select = st_select,
};

// ======================= sharing and receipts =======================
#if CONFIG_M17LINK_INPUT
// The keypad editor's two choices: until the messenger's saved settings hold them (SESSION3_REQUESTS S2-9), they
// last until power-off
enum { SE_LOC, SE_BAT, SE_RECEIPTS, SE_ASK, SE_ROUTE, SE_KEYPAD, SE_FINALS, SE_NOTICES, SE_N };
#else
enum { SE_LOC, SE_BAT, SE_RECEIPTS, SE_ASK, SE_ROUTE, SE_NOTICES, SE_N };
#endif

// The notification row is the last: left out without the notification center
static uint16_t set_count(void) { return CONFIG_M17LINK_NOTICES ? SE_N : SE_NOTICES; }

static void set_item(uint16_t i, ui_item_t *it)
{
	m17l_apps_t *a = apps();
	bool v = false;
	if (a == NULL)
		return;
	switch (i) {
	case SE_LOC: str_copy(it->label, sizeof it->label, TR(M17A_SET_LOC, "Share my position")); v = a->msgr.set.share_location; break;
	case SE_BAT: str_copy(it->label, sizeof it->label, TR(M17A_SET_BAT, "Share my battery")); v = a->msgr.set.share_battery; break;
	case SE_RECEIPTS: str_copy(it->label, sizeof it->label, TR(M17A_SET_RECEIPTS, "Send receipts")); v = a->msgr.set.receipts; break;
	case SE_ASK: str_copy(it->label, sizeof it->label, TR(M17A_SET_ASK, "Ask for receipts")); v = a->msgr.set.ask_receipt; break;
#if CONFIG_M17LINK_INPUT
	case SE_KEYPAD:
		str_copy(it->label, sizeof it->label, TR(M17A_SET_KEYPAD, "Hebrew keypad"));
		str_copy(it->value, sizeof it->value, in_layout == M17H_LAYOUT_PHONE ? TR(M17A_SET_KEYPAD_B, "B, phone") :
			TR(M17A_SET_KEYPAD_A, "A, alphabet"));
		return;
	case SE_FINALS: str_copy(it->label, sizeof it->label, TR(M17A_SET_FINALS, "Final letters by themselves")); v = in_auto_final; break;
#endif
	case SE_NOTICES:
#if CONFIG_M17LINK_NOTICES
		str_copy(it->label, sizeof it->label, TR(M17A_SET_NOTICES, "Notifications"));
		str_copy(it->value, sizeof it->value, nt_quiet ? TR(M17A_SET_NOTICES_LIST, "List only") :
			TR(M17A_SET_NOTICES_POP, "Pop-up and list"));
#endif
		return;
	default:
		str_copy(it->label, sizeof it->label, TR(M17A_SET_ROUTE, "New messages go"));
		str_copy(it->value, sizeof it->value, a->msgr.set.via == M17L_VIA_VOICE ? TR(M17A_ROUTE_VOICE, "with my next PTT") :
			TR(M17A_ROUTE_PACKET, "now, as a packet"));
		return;
	}
	str_copy(it->value, sizeof it->value, v ? TR(M17L_VALUE_ON, "ON") : TR(M17L_VALUE_OFF, "Off"));
	if (v && (i == SE_LOC))
		it->flags |= UI_ITEM_WARN;
}

static void set_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
	switch (i) {
	case SE_LOC: a->msgr.set.share_location = !a->msgr.set.share_location; break;
	case SE_BAT: a->msgr.set.share_battery = !a->msgr.set.share_battery; break;
	case SE_RECEIPTS: a->msgr.set.receipts = !a->msgr.set.receipts; break;
	case SE_ASK: a->msgr.set.ask_receipt = !a->msgr.set.ask_receipt; break;
#if CONFIG_M17LINK_INPUT
	case SE_KEYPAD: in_layout = in_layout == M17H_LAYOUT_PHONE ? M17H_LAYOUT_ALPHA : M17H_LAYOUT_PHONE; break;
	case SE_FINALS: in_auto_final = !in_auto_final; break;
#endif
	case SE_NOTICES:
#if CONFIG_M17LINK_NOTICES
		nt_quiet = !nt_quiet;
#endif
		break;
	default: a->msgr.set.via = a->msgr.set.via == M17L_VIA_VOICE ? M17L_VIA_PACKET : M17L_VIA_VOICE; break;
	}
	ui_dirty();
}

static const char *set_body(void)
{
	return TR(M17A_SET_BODY, "Position and battery go only inside your own 1600 voice transmissions, and only while on. "
		  "Receipts too: the radio never transmits by itself. All off at power-up.");
}

const ui_scr_def_t m17a_set_screen = {
	.name = "m17a-settings", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_SET, "Sharing"),
	.hint = TRN(HINT_BACK, "Back"), .count = set_count, .item = set_item, .select = set_select, .body = set_body,
};

// ======================= RF link tester =======================
enum { LT_PEER, LT_COUNT, LT_INTERVAL, LT_PAYLOAD, LT_START, LT_RESPOND, LT_CLEAR, LT_N };

static uint16_t lt_rows(void) { return LT_N; }

static void lt_item(uint16_t i, ui_item_t *it)
{
	m17l_apps_t *a = apps();
	char call[12];
	sbuf_t b;
	if (a == NULL)
		return;
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case LT_PEER:
		str_copy(it->label, sizeof it->label, TR(M17A_LT_PEER, "Peer station"));
		m17l_addr_text(lt_peer, call);
		sb_str(&b, lt_peer ? call : TR(M17A_LT_PICK, "pick one"));
		break;
	case LT_COUNT: str_copy(it->label, sizeof it->label, TR(M17A_LT_COUNT, "Packets")); sb_u32(&b, lt_count, 1); break;
	case LT_INTERVAL:
		str_copy(it->label, sizeof it->label, TR(M17A_LT_INTERVAL, "Every"));
		sb_u32(&b, lt_interval_s, 1);
		sb_str(&b, " s");
		break;
	case LT_PAYLOAD:
		str_copy(it->label, sizeof it->label, TR(M17A_LT_PAYLOAD, "Test bytes"));
		sb_u32(&b, lt_payload, 1);
		break;
	case LT_START:
		str_copy(it->label, sizeof it->label, a->lt.state == M17L_LT_RUNNING ? TR(M17A_LT_STOP, "Stop the test") :
			TR(M17A_LT_START, "Start test (transmits)"));
		it->flags |= UI_ITEM_WARN;
		break;
	case LT_RESPOND:
		str_copy(it->label, sizeof it->label, TR(M17A_LT_RESPOND, "Answer a peer's test"));
		sb_str(&b, a->lt.respond ? TR(M17L_VALUE_ON, "ON") : TR(M17L_VALUE_OFF, "Off"));
		if (a->lt.respond)
			it->flags |= UI_ITEM_WARN;
		break;
	default: str_copy(it->label, sizeof it->label, TR(M17A_LT_CLEAR, "Clear results")); break;
	}
}

static void lt_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	static const uint16_t counts[] = {10, 20, 50, 100, 200};
	static const uint16_t ivals[] = {1, 2, 5, 10};
	static const uint8_t pays[] = {8, 40, 80};
	if (a == NULL)
		return;
	switch (i) {
	case LT_PEER: to_for = 1; ui_push(SCR_M17A_TO, 0); return;
	case LT_COUNT: {
		unsigned k = 0;
		while (k < 5 && counts[k] != lt_count) k++;
		lt_count = counts[(k + 1) % 5];
		break;
	}
	case LT_INTERVAL: {
		unsigned k = 0;
		while (k < 4 && ivals[k] != lt_interval_s) k++;
		lt_interval_s = ivals[(k + 1) % 4];
		break;
	}
	case LT_PAYLOAD: {
		unsigned k = 0;
		while (k < 3 && pays[k] != lt_payload) k++;
		lt_payload = pays[(k + 1) % 3];
		break;
	}
	case LT_START:
		if (a->lt.state == M17L_LT_RUNNING) {
			m17l_lt_stop(&a->lt);
			ui_toast(TR(M17A_LT_STOPPED, "Test stopped"));
		} else if (lt_peer == 0 || lt_peer == BCAST) {
			ui_toast(TR(M17A_LT_NEED_PEER, "Pick the peer station first"));
		} else {
			ui_push(SCR_M17A_LT_ASK, 0);
		}
		return;
	case LT_RESPOND:
		if (a->lt.respond) {
			m17l_lt_respond(&a->lt, false, false, 0);
			ui_toast(TR(M17A_LT_RESP_OFF, "No longer answering"));
		} else {
			ui_push(SCR_M17A_LT_ASK, 1);
		}
		return;
	default:
		m17l_lt_reset_rx(&a->lt);
		a->lt.sent = a->lt.refused = a->lt.echoes = 0;
		break;
	}
	if (lt_count * lt_interval_s > M17L_LT_MAX_RUN_MS / 1000u)
		lt_interval_s = (uint16_t)(M17L_LT_MAX_RUN_MS / 1000u / lt_count);
	ui_dirty();
}

static void sb_ppm_pct(sbuf_t *b, uint32_t ppm)
{
	sb_u32(b, ppm / 10000u, 1);
	sb_chr(b, '.');
	sb_u32(b, (ppm % 10000u) / 100u, 2);
	sb_chr(b, '%');
}

static const char *lt_body(void)
{
	m17l_apps_t *a = apps();
	m17l_lt_report_t r;
	sbuf_t b;
	sb_init(&b, body_text, sizeof body_text);
	if (a == NULL)
		return body_text;
	m17l_lt_report(&a->lt, &r);
	sb_str(&b, TR(M17A_LT_TX, "TX "));
	sb_u32(&b, r.sent, 1);
	if (r.refused) {
		sb_str(&b, " (");
		sb_u32(&b, r.refused, 1);
		sb_str(&b, TR(M17A_LT_REFUSED, " refused)"));
	}
	sb_str(&b, TR(M17A_LT_ECHO, "  echo "));
	sb_u32(&b, r.echoes, 1);
	if (r.rtt_valid) {
		sb_str(&b, TR(M17A_LT_RTT, "  RTT "));
		sb_u32(&b, r.rtt_avg_ms, 1);
		sb_str(&b, "ms");
	}
	if (r.sent != 0) {	// this radio's run: what did not come back (either direction)
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_LT_RT_LOSS, "Round-trip loss "));
		sb_ppm_pct(&b, (uint32_t)((uint64_t)(r.sent - (r.echoes < r.sent ? r.echoes : r.sent)) * 1000000u / r.sent));
	}
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_LT_RX, "RX "));
	if (r.received + r.lost == 0) {
		sb_chr(&b, '-');	// nothing addressed to this radio's tester yet
	} else {
		sb_u32(&b, r.received, 1);
		sb_str(&b, TR(M17A_LT_LOST, " lost "));
		sb_u32(&b, r.lost, 1);
		sb_str(&b, " PER ");
		sb_ppm_pct(&b, r.per_ppm);
	}
	sb_chr(&b, '\n');
	sb_str(&b, "BER ");
	if (r.bits) {
		uint64_t ppm = r.bit_errors * 1000000u / r.bits;
		sb_ppm_pct(&b, (uint32_t)ppm);
	} else {
		sb_chr(&b, '-');
	}
	sb_str(&b, "  RSSI ");
	if (r.rssi_avg != M17L_LT_NO_RSSI) {
		sb_i32(&b, r.rssi_avg);
		sb_str(&b, " dBm");
	} else {
		sb_chr(&b, '-');
	}
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_LT_GOODPUT, "Goodput "));
	sb_u32(&b, r.goodput_bps, 1);
	sb_str(&b, TR(M17A_LT_VOICE, " bit/s  voice "));
	if (r.voice_frames + r.voice_lost)
		sb_ppm_pct(&b, r.continuity_ppm);
	else
		sb_chr(&b, '-');
	return body_text;
}

const ui_scr_def_t m17a_lt_screen = {
	.name = "m17a-linktest", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_LT, "Link test"),
	.hint = TRN(HINT_BACK, "Back"), .count = lt_rows, .item = lt_item, .select = lt_select, .body = lt_body,
};

// The question before the radio transmits for a test (arg 0: a run; 1: the responder). No is first and the focus;
// only the radio's own keys can say yes
static uint16_t lta_count(void) { return 2; }

static void lta_item(uint16_t i, ui_item_t *it)
{
	str_copy(it->label, sizeof it->label, i == 0 ? TR(M17L_ASK_NO, "No") : TR(M17A_LTA_YES, "Yes, transmit"));
	if (i == 1)
		it->flags |= UI_ITEM_WARN;
}

static void lta_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	bool yes = i == 1 && local_keys() && a != NULL;
	uint16_t what = ui_frame()->arg;
	bool ok = false;
	if (yes && what == 0) {
		m17l_lt_config_t c = {lt_peer, lt_count, (uint32_t)lt_interval_s * 1000u, lt_payload};
		ok = m17l_lt_start(&a->lt, &c, true, a->ops.now_ms(a->ops.ctx));
	} else if (yes) {
		ok = m17l_lt_respond(&a->lt, true, true, a->ops.now_ms(a->ops.ctx));
	}
	ui_pop();
	ui_toast(ok ? (what == 0 ? TR(M17A_LTA_STARTED, "Test running") : TR(M17A_LTA_RESPONDING, "Answering for 10 min")) :
		i == 1 && !local_keys() ? TR(M17L_TOAST_REMOTE_KEYS, "Use the radio's own keys") :
		i == 1 ? TR(M17A_LTA_REFUSED, "Not started: M17 channel and callsign?") : TR(M17A_LTA_NO, "Nothing sent"));
}

static const char *lta_body(void)
{
	sbuf_t b;
	char call[12];
	sb_init(&b, body_text, sizeof body_text);
	if (ui_frame()->arg == 0) {
		m17l_addr_text(lt_peer, call);
		sb_str(&b, TR(M17A_LTA_RUN, "Transmit "));
		sb_u32(&b, lt_count, 1);
		sb_str(&b, TR(M17A_LTA_PACKETS_TO, " test packets to "));
		sb_str(&b, call);
		sb_str(&b, TR(M17A_LTA_OVER, " over "));
		sb_u32(&b, (uint32_t)lt_count * lt_interval_s, 1);
		sb_str(&b, " s?");
	} else {
		sb_str(&b, TR(M17A_LTA_RESP, "Answer each test packet addressed to you, for 10 minutes (500 at most)?"));
	}
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_LTA_RULES, "Only with a cooperating station, on a frequency you may use. TX checks stay."));
	return body_text;
}

const ui_scr_def_t m17a_lt_ask_screen = {
	.name = "m17a-linktest-ask", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_LTA, "Transmit?"),
	.hint = TRN(HINT_OK_CHOOSE_BACK_CANCELS, "OK choose  Back cancel"),
	.count = lta_count, .item = lta_item, .select = lta_select, .body = lta_body,
};

// ======================= radio health =======================
// One row per value: the radio's (m17l_rf_health) and the applications' (m17l_apps_view); "-" where nothing measures it
static const char *const h_show[][2] = {
	{"health.battery_v", "Battery V"}, {"health.uptime_s", "Uptime s"}, {"health.mode", "Mode"},
	{"health.rssi_dbm", "RSSI dBm"}, {"health.hostlink", "Host link"}, {"health.deadline_misses", "1600 late"},
	{"health.codec_dec_us_avg", "Decode us"}, {"health.codec_enc_us_avg", "Encode us"},
	{"health.audio_underruns", "Underruns"}, {"health.audio_overruns", "Overruns"},
	{"health.stack_min_free", "Stack min free"}, {"health.heap_min_free", "Heap min free"},
	{"health.watchdog_max_gap_ms", "Watchdog gap ms"}, {"health.remote_tx", "Remote TX"},
	{"apps.rx_vd", "VD messages in"}, {"apps.vd_crc_fail", "VD CRC errors"}, {"apps.pkts_dropped", "Packets dropped"},
};
#define H_ROWS (sizeof h_show / sizeof h_show[0])
static char h_val[H_ROWS][12];

static void h_kv(void *ctx, const char *k, const char *v)
{
	(void)ctx;
	for (unsigned i = 0; i < H_ROWS; i++)
		if (strcmp(k, h_show[i][0]) == 0)
			str_copy(h_val[i], sizeof h_val[i], v);
}

static uint16_t he_count(void)
{
	for (unsigned i = 0; i < H_ROWS; i++)
		str_copy(h_val[i], sizeof h_val[i], "-");
	m17l_rf_health(h_kv, NULL);
	if (apps() != NULL)
		m17l_apps_view(apps(), h_kv, NULL);
	return (uint16_t)H_ROWS;
}

static void he_item(uint16_t i, ui_item_t *it)
{
	if (i >= H_ROWS)
		return;
	str_copy(it->label, sizeof it->label, h_show[i][1]);
	str_copy(it->value, sizeof it->value, h_val[i]);
	if (h_val[i][0] == '-' && h_val[i][1] == '\0')
		it->flags |= UI_ITEM_DIM;
}

static const char *he_body(void)
{
	return TR(M17A_HEALTH_FOOT, "- : not measured on this radio. Debug Link and Web Control show all values.");
}

const ui_scr_def_t m17a_health_screen = {
	.name = "m17a-health", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_HEALTH, "Radio health"),
	.hint = TRN(HINT_BACK, "Back"), .count = he_count, .item = he_item, .body = he_body,
};

#if CONFIG_M17LINK_SCOPE
// ======================= band scope (experimental, receive only) =======================
static uint16_t sc_cursor;
static uint8_t sc_span = 1;		// index into spans
static const uint32_t sc_steps[] = {6250u, 12500u, 25000u, 100000u};

static void sc_config(m17l_scope_config_t *c)
{
	const radio_view_t *v = ui_view();
	c->step_hz = sc_steps[sc_span];
	c->bins = 48;
	c->settle_ms = 60;		// placeholder until measured on the radio (BAND_SCOPE.md)
	c->reads = 1;
	uint32_t half = c->step_hz * (c->bins / 2u);
	c->start_hz = v->ch.rx_hz > half ? v->ch.rx_hz - half : v->ch.rx_hz;
	m17l_apps_t *a = apps();
	if (a != NULL && m17l_scope_active(&a->scope))
		c->start_hz = a->scope.cfg.start_hz;
}

static const char *sc_blocked(void)
{
	switch (m17l_rf_scope_why()) {
	case 0: return NULL;
	case 1: return TR(M17A_SC_TX, "Not while transmitting");
	case 2: return TR(M17A_SC_RX, "Not while a signal is received");
	case 3: return TR(M17A_SC_VFO, "Open the VFO first");
	case 4: return TR(M17A_SC_SCAN, "Stop scan or dual watch first");
	case 5: return TR(M17A_SC_HOTSPOT, "Not in hotspot mode");
	case 7: return TR(M17A_SC_OFF, "Trial: off. RX only");
	default: return TR(M17A_SC_NONE, "Not in this build");
	}
}

static void sc_draw(void)
{
	m17l_apps_t *a = apps();
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, TR(M17A_TITLE_SCOPE, "Band scope"), NULL) + 2;
	int w = gfx_width(), h = ui_layout.hint_y - y - ui_layout.small->h * 2 - 6;
	if (a == NULL || h < 20) {
		ui_draw_bottom(&ui_st, TR(HINT_BACK, "Back"));
		return;
	}
	const m17l_scope_t *s = &a->scope;
	unsigned n = s->cfg.bins ? s->cfg.bins : 48u;
	int bw = (w - 4) / (int)n;
	int x0 = (w - bw * (int)n) / 2, base = y + h;
	gfx_hline(x0, base, bw * (int)n, ui_col.line);
	for (unsigned i = 0; i < n && i < M17L_SCOPE_BINS; i++) {
		int16_t lv = s->level[i], pk = s->peak[i];
		int x = x0 + (int)i * bw;
		if (lv != M17L_SCOPE_NO_RSSI) {
			int hh = (lv + 130) * h / 80;		// -130 .. -50 dBm
			hh = hh < 1 ? 1 : hh > h ? h : hh;
			gfx_fill(x, base - hh, bw > 1 ? bw - 1 : 1, hh, i == sc_cursor ? ui_col.focus : ui_col.rx);
		}
		if (pk != M17L_SCOPE_NO_RSSI) {
			int ph = (pk + 130) * h / 80;
			ph = ph < 1 ? 1 : ph > h ? h : ph;
			gfx_hline(x, base - ph, bw > 1 ? bw - 1 : 1, ui_col.warn);
		}
	}
	gfx_vline(x0 + (int)sc_cursor * bw + bw / 2, y, h, ui_col.dim);
	char t[64];
	sbuf_t b;
	sb_init(&b, t, sizeof t);
	uint32_t hz = s->cfg.step_hz ? m17l_scope_bin_hz(s, sc_cursor) : ui_view()->ch.rx_hz;
	sb_u32(&b, hz / 1000000u, 1);
	sb_chr(&b, '.');
	sb_u32(&b, (hz % 1000000u) / 1000u, 3);
	sb_str(&b, " MHz ");
	if (s->level[sc_cursor] != M17L_SCOPE_NO_RSSI) {
		sb_i32(&b, s->level[sc_cursor]);
		sb_str(&b, " dBm");
	}
	gfx_text(ui_layout.small, 2, base + 3, t, ui_col.fg);
	sb_init(&b, t, sizeof t);
	const char *why = m17l_scope_active(s) ? NULL : sc_blocked();
	if (why != NULL) {
		sb_str(&b, why);
	} else {
		sb_str(&b, m17l_scope_active(s) ? TR(M17A_SC_SWEEP, "Run ") : TR(M17A_SC_IDLE, "Stop "));
		sb_u32(&b, sc_steps[sc_span] / 100u / 10u, 1);
		sb_chr(&b, '.');
		sb_u32(&b, sc_steps[sc_span] / 100u % 10u, 1);
		sb_str(&b, TR(M17A_SC_KHZ, " kHz/step "));
		if (s->last_sweep_ms != 0) {
			sb_u32(&b, s->last_sweep_ms, 1);
			sb_str(&b, " ms");
		}
	}
	gfx_text(ui_layout.small, 2, base + 3 + ui_layout.small->h, t, why != NULL ? ui_col.warn : ui_col.dim);
	ui_draw_bottom(&ui_st, !m17l_rf_scope_enabled() ? TR(M17A_SC_HINT_ON, "OK: on till power-off") :
		!m17l_scope_active(s) && s->cfg.step_hz != 0 ? TR(M17A_SC_HINT_TUNE, "Hold OK tune  0 clear") :
		TR(M17A_SC_HINT, "OK run  1 once  # step"));
	ui_draw_banner(&ui_st);
}

static bool sc_key(const input_event_t *ev)
{
	m17l_apps_t *a = apps();
	if (a == NULL)
		return false;
	m17l_scope_t *s = &a->scope;
	uint32_t now = a->ops.now_ms(a->ops.ctx);
	if (ev->gesture != GESTURE_PRESS && ev->gesture != GESTURE_REPEAT && ev->gesture != GESTURE_LONG &&
	    ev->action != ACT_ENC_STEP)
		return false;
	int dir = 0;
	if (ev->action == ACT_ENC_STEP)
		dir = ev->value > 0 ? 1 : -1;
	else if (ev->action == ACT_NAV_RIGHT || ev->action == ACT_NAV_DOWN)
		dir = 1;
	else if (ev->action == ACT_NAV_LEFT || ev->action == ACT_NAV_UP)
		dir = -1;
	if (dir != 0) {
		unsigned n = s->cfg.bins ? s->cfg.bins : 48u;
		sc_cursor = (uint16_t)((sc_cursor + n + (unsigned)(dir + (int)n)) % n);
		ui_dirty();
		return true;
	}
	if (ev->action == ACT_SELECT && ev->gesture == GESTURE_LONG) {
		// VFO integration: tune the VFO to the cursor's frequency (receive; PTT keeps every check)
		if (s->cfg.step_hz != 0 && !m17l_scope_active(s) && m17l_rf_scope_why() == 0) {
			m17l_rf_scope_tune(m17l_scope_bin_hz(s, sc_cursor));
			ui_toast(TR(M17A_SC_TUNED, "VFO tuned"));
		}
		return true;
	}
	if (ev->gesture != GESTURE_PRESS)
		return false;
	if (!m17l_rf_scope_enabled()) {
		// experimental and off: only this key, pressed by the operator on the radio, switches it on (until power-off)
		if (ev->action == ACT_SELECT && !local_keys()) {
			ui_toast(TR(M17A_SC_KEYS, "Use the radio's own keys"));
			return true;
		}
		if (ev->action == ACT_SELECT) {
			m17l_rf_scope_enable(true);
			ui_toast(TR(M17A_SC_ON, "Band scope on (receive only)"));
			ui_dirty();
			return true;
		}
		return ev->action != ACT_BACK;
	}
	if (ev->action == ACT_SELECT || ev->action == ACT_DIGIT_1) {
		if (m17l_scope_active(s)) {
			m17l_scope_cancel(s);
		} else {
			const char *why = sc_blocked();
			m17l_scope_config_t c;
			sc_config(&c);
			if (why != NULL || !m17l_scope_start(s, &c, ev->action == ACT_SELECT, false, now))
				ui_toast(why != NULL ? why : TR(M17A_SC_RANGE, "Out of the receive range"));
		}
		ui_dirty();
		return true;
	}
	if (ev->action == ACT_QUICK || ev->action == ACT_CONTEXT) {	// '#': the step
		if (!m17l_scope_active(s))
			sc_span = (uint8_t)((sc_span + 1u) % 4u);
		ui_dirty();
		return true;
	}
	if (ev->action == ACT_DIGIT_0) {
		m17l_scope_clear_peaks(s);
		ui_dirty();
		return true;
	}
	if (ev->action == ACT_BACK)
		m17l_scope_cancel(s);
	return false;
}

static void sc_enter(void)
{
	sc_cursor = 24;
}

const ui_scr_def_t m17a_scope_screen = {
	.name = "m17a-scope", .flags = 0, .key = sc_key, .draw = sc_draw, .enter = sc_enter,
};
#endif

// ======================= the hub's rows and the tick =======================
uint8_t ui_m17a_unread(void)
{
	m17l_apps_t *a = apps();
	return a != NULL ? a->msgr.unread : 0;
}

#if CONFIG_M17LINK_HOME == 5 || CONFIG_M17LINK_HOME == 6
// Home designs E and E.3 (core/ui/m17l_home.c, m17l_home_e3.c): a sent message's status in the same words as Sent and
// the conversations
const char *ui_m17a_msg_status(const m17l_msg_t *m)
{
	return msg_status(m);
}
#endif

// Every UI tick (ui_m17link_tick): run the service, and say when a message came that the radio's own M17 messages
// did not already announce (VD messages; standard M17 SMS is announced by RadioFoundry's own inbox)
void ui_m17a_tick(void)
{
	static uint32_t seen_vd;
#if CONFIG_M17LINK_INPUT
	// The open character closes when its tap time passes: draw it closed
	if (ui_frame()->scr == SCR_M17A_INPUT && m17h_in_tick(&in_ed, hal_millis()))
		ui_dirty();
#endif
	m17l_rf_apps_poll();
#if CONFIG_M17LINK_NOTICES
	notices_tick();
#endif
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
#if CONFIG_M17LINK_MENU
	static uint32_t seen_sms;
	bool new_msg = a->msgr.c.rx_vd != seen_vd || a->msgr.c.rx_sms != seen_sms;
	seen_sms = a->msgr.c.rx_sms;
#else
	bool new_msg = a->msgr.c.rx_vd != seen_vd;
#endif
#if CONFIG_M17LINK_MSG_UX
	static char t[72];	// "Not sent to <call>: <reason>", Hebrew two bytes a letter
#else
	static char t[40];
#endif
	char call[12];
	sbuf_t b;
	if (new_msg) {
		const m17l_msg_t *m = m17l_msgr_inbox_at(&a->msgr, 0);
		seen_vd = a->msgr.c.rx_vd;
#if CONFIG_M17LINK_MENU
		// A standard M17 SMS is announced too (Session 3, RADIO_NOTIFICATIONS.md): it came in silently, and Home
		// kept "No new messages" until the next key
		if (m != NULL && (m->flags & M17L_MSG_F_UNREAD)) {
#else
		if (m != NULL && (m->flags & M17L_MSG_F_UNREAD) && !(m->flags & M17L_MSG_F_SMS)) {
#endif
			sb_init(&b, t, sizeof t);
			m17l_addr_text(m->peer, call);
			sb_str(&b, TR(M17A_TOAST_FROM, "Message from "));
			sb_str(&b, call);
			if (NOTICE(NT_MSG, m->peer))
				ui_toast(t);
		}
	}
#if CONFIG_M17LINK_MENU
	// A sent message's outcome, once the messenger knows it: "delivered" only on the peer's receipt, never on "sent"
	static uint32_t was_local[M17L_MSGR_SENT];
	static uint8_t was_state[M17L_MSGR_SENT], was_n;
	uint32_t now_local[M17L_MSGR_SENT];
	uint8_t now_state[M17L_MSGR_SENT], n = 0;
	for (const m17l_msg_t *m; n < M17L_MSGR_SENT && (m = m17l_msgr_sent_at(&a->msgr, n)) != NULL; n++) {
		now_local[n] = m->local;
		now_state[n] = m->state;
		for (uint8_t j = 0; j < was_n; j++) {
			if (was_local[j] != m->local || was_state[j] == m->state)
				continue;
			if (m->state == M17L_MSG_DELIVERED || m->state == M17L_MSG_FAILED) {
				sb_init(&b, t, sizeof t);
				m17l_addr_text(m->peer, call);
				sb_str(&b, m->state == M17L_MSG_DELIVERED ? TR(M17A_TOAST_DELIVERED_TO, "Delivered to ") :
					TR(M17A_TOAST_NOT_SENT_TO, "Not sent to "));
				sb_str(&b, call);
#if CONFIG_M17LINK_MSG_UX
				if (m->state == M17L_MSG_FAILED && m->why != M17L_WHY_NONE) {
					sb_str(&b, ": ");
					sb_str(&b, why_word(m->why));
				}
#endif
				if (NOTICE(m->state == M17L_MSG_DELIVERED ? NT_DELIVERED : NT_FAILED, m->peer))
					ui_toast(t);
			}
		}
	}
	memcpy(was_local, now_local, sizeof now_local[0] * n);
	memcpy(was_state, now_state, n);
	was_n = n;
#endif
	if (a->lt.state == M17L_LT_DONE) {
		a->lt.state = M17L_LT_IDLE;
		ui_toast(TR(M17A_LT_DONE, "Link test done"));
	}
}
#endif
