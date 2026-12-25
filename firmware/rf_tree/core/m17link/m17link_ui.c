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
#include "m17link/m17link_gate_ui.h"
#include "m17link/m17link_hd_ui.h"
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
#if CONFIG_M17LINK_RC23_TX
#include "m17link/m17link_rc23_ui.h"
#if CONFIG_M17LINK_FP21
#include "m17link/m17link_prefs.h"
#endif
#endif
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

// One screen draws at a time: the screens' bodies share one buffer. RC2.1 (overlay 1690): 80 bytes more, for the
// message details with their reception and receipt lines
#if CONFIG_M17LINK_RC21
// The RC2.1 Link quality screens are lists without a body: their working state (the station list, the station page's
// snapshot) share this buffer's RAM instead of adding their own (lq_ws_t, lqs_t)
static union {
	char text[480];
	uint64_t align;
} body_u;
#define body_text body_u.text
#else
static char body_text[400];
#endif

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
#if M17L_REL_POLICY
	case M17L_WHY_STOPPED: return TR(M17HF_WHY_STOPPED, "stopped");
#endif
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
#if M17L_REL_POLICY
	case M17L_WHY_STOPPED: return TR(M17HF_WHYD_STOPPED, "Stopped before it was sent whole.");
#endif
	default: return TR(M17A_WHYD_REFUSED, "The radio refused and gave no reason.");
	}
}
#endif

static const char *msg_status(const m17l_msg_t *m)
{
#if CONFIG_M17LINK_RELIABLE
	// Reliable messaging (docs/protocol/RELIABLE_MESSAGING.md): the states the messenger adds
	switch (m->state) {
	case M17L_MSG_AWAITING: return TR(M17A_ST_WAIT_RECEIPT, "awaiting receipt");
#if M17L_REL_POLICY
	case M17L_MSG_UNKNOWN: return m->why == M17L_WHY_NO_RESULT ? TR(M17HF_ST_NO_RESULT, "unknown if sent") : TR(M17HF_ST_NO_RECEIPT, "sent, no receipt");
#else
	case M17L_MSG_UNKNOWN: return TR(M17A_ST_UNKNOWN, "delivery unknown");
#endif
	case M17L_MSG_REJECTED: return TR(M17A_ST_REJECTED, "refused by station");
	case M17L_MSG_EXPIRED: return TR(M17A_ST_FAILED, "not sent");
	default: break;
	}
#endif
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
static uint64_t c_dst;				// 0: not chosen yet, Send asks for it (FP2, F-07); BCAST only when chosen
static bool c_private;				// the text was written while one station was the destination
static bool c_all_ok;				// Send to Everyone was selected once for such a text: a second one sends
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
static bool d_private;				// c_private of the draft
static bool c_discard_ok;			// Discard was selected once: a second Select discards
static void draft_restore(void);
#endif

static void compose_open(uint64_t dst, const char *utf8)
{
	m17l_apps_t *a = apps();
	c_dst = dst;
	c_private = c_all_ok = false;
	str_copy(c_text, sizeof c_text, utf8 != NULL ? utf8 : "");
#if CONFIG_M17LINK_MSG_UX
	c_discard_ok = false;		// a Discard selected on an earlier visit asks again
	if (c_text[0] == '\0' && d_text[0] != '\0' && d_dst == dst) {
		draft_restore();
		c_private = d_private;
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

// The operator chose another destination in Write. The draft goes with the text, so Write for the old destination
// does not bring it back there; a text written for one station asks once more before it goes to everyone (co_select)
static void dst_set(uint64_t d)
{
	if (d == c_dst)
		return;
#if CONFIG_M17LINK_MSG_UX
	bool draft = d_text[0] != '\0' && c_text[0] != '\0' && d_dst == c_dst;
#endif
	if (c_text[0] != '\0' && c_dst != 0 && c_dst != BCAST)
		c_private = true;
	c_dst = d;
	c_all_ok = c_long_ok = false;
#if CONFIG_M17LINK_MSG_UX
	if (draft) {
		d_dst = d;
		d_private = c_private;
	}
#endif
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
		dst_set(d);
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
enum { NT_MSG, NT_DELIVERED, NT_FAILED, NT_UNSURE, NT_BATTERY, NT_HOST_ON, NT_HOST_OFF, NT_XFER, NT_XFER_END };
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
	case NT_UNSURE: return TR(M17A_NT_UNSURE, "Delivery not confirmed: ");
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
	if (n->kind == NT_FAILED || n->kind == NT_UNSURE || n->kind == NT_BATTERY)
		it->flags |= UI_ITEM_WARN;
}

static void nt_select(uint16_t i, bool hold)
{
	(void)hold;
	if (i >= nt_n) {
		nt_n = nt_new = 0;
		ui_toast(TR(M17A_NT_CLEARED, "List cleared"));
	} else if (nt[i].kind == NT_MSG || nt[i].kind == NT_DELIVERED || nt[i].kind == NT_FAILED ||
		   nt[i].kind == NT_UNSURE) {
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

#if CONFIG_M17LINK_RC21
// RC2.1: every station this radio's receiver heard (the link quality cache, most recent first), then the stations
// known only from their reports, then those this radio sent to and never heard. Rebuilt on each count; addresses only
#define LQ_LIST_MAX 12u
typedef struct {
	uint64_t list[LQ_LIST_MAX];
	uint16_t n;
} lq_ws_t;
_Static_assert(sizeof(lq_ws_t) <= sizeof body_u, "the station list must fit the shared body buffer");
#define lq_list (((lq_ws_t *)(void *)&body_u)->list)
#define lq_n (((lq_ws_t *)(void *)&body_u)->n)

static void lq_add(uint64_t addr)
{
	if (addr == 0 || addr == BCAST || lq_n >= LQ_LIST_MAX)
		return;
	for (uint16_t j = 0; j < lq_n; j++)
		if (lq_list[j] == addr)
			return;
	lq_list[lq_n++] = addr;
}

static uint16_t lq_count(void)
{
	m17l_apps_t *a = apps();
	const m17l_lq_t *q = m17l_rf_lq();
	m17l_lq_station_t st;
	lq_n = 0;
	for (unsigned i = 0; q != NULL && i < M17L_LQ_STATIONS && m17l_lq_heard(q, i, &st); i++)
		lq_add(st.last.src);
	for (unsigned k = 0; a != NULL && k < M17L_MSGR_STATIONS; k++) {
		const m17l_station_t *s = m17l_msgr_station_at(&a->msgr, k);
		if (s != NULL)
			lq_add(s->addr);
	}
	for (unsigned k = 0; a != NULL && k < a->msgr.n_sent; k++)
		lq_add(a->msgr.sent[k].peer);
	return lq_n;
}

static uint64_t lq_at(uint16_t i) { return i < lq_n ? lq_list[i] : 0; }
#else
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

static uint64_t lq_at(uint16_t i)
{
	const m17l_station_t *s = lq_station(i);
	return s != NULL ? s->addr : 0;
}
#endif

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
	uint64_t addr = lq_at(i);
	ui_linkq_t q;
	sbuf_t b;
	if (addr == 0)
		return;
	m17l_addr_text(addr, it->label);
	sb_init(&b, it->value, sizeof it->value);
	if (ui_svc_m17_linkq(addr, &q) && (q.valid & UI_LQ_RSSI)) {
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
	uint64_t addr = lq_at(i);
	if (addr == 0)
		return;
	lq_addr = addr;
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

#if CONFIG_M17LINK_RC21
// RC2.1 (docs/rc2-1/LINK_QUALITY.md): the station page as rows, scrolled with Up/Down. Three groups, each under its
// heading: what this radio's receiver measured of the station; the delivery of this radio's own messages to it (the
// sent list in RAM, its last M17L_MSGR_SENT messages); what the station reported of itself. A value nobody measured
// says so. Nothing is estimated, and no remote signal report exists in the protocol
enum { LQR_CALL, LQR_H_LOCAL, LQR_SIGNAL, LQR_AVG, LQR_BITS, LQR_LOST, LQR_PACKETS, LQR_TXS, LQR_H_SENT, LQR_SENT,
       LQR_OUTCOME, LQR_RETRIES, LQR_ACK, LQR_H_REMOTE, LQR_REPORTS, LQR_REMOTE_RX, LQR_N };

typedef struct {
	bool got, heard;
	ui_linkq_t q;
	m17l_lq_station_t st;
	uint32_t n, ok, wait, unk, bad, retries, lat_n, lat_sum, lat_last;
	const m17l_station_t *rs;
} lqs_t;
// gathered once per count, in the shared body buffer (the station page is a list without a body; one screen draws at
// a time): the UI task's stack is small, and no RAM is added for it
_Static_assert(sizeof(lqs_t) <= sizeof body_u, "the station page must fit the shared body buffer");
#define lqs (*(lqs_t *)(void *)&body_u)

static void lq_secs(sbuf_t *b, uint32_t ms)
{
	sb_u32(b, ms / 1000u, 1);
	sb_chr(b, '.');
	sb_u32(b, (ms % 1000u) / 100u, 1);
	sb_chr(b, 's');
}

static uint16_t lqs_count(void)
{
	lqs_t *x = &lqs;
	m17l_apps_t *a = apps();
	const m17l_lq_t *lq = m17l_rf_lq();
	memset(x, 0, sizeof *x);
	x->got = ui_svc_m17_linkq(lq_addr, &x->q);
	x->heard = lq != NULL && m17l_lq_station(lq, lq_addr, &x->st);
	for (unsigned i = 0; a != NULL && i < a->msgr.n_sent; i++) {
		const m17l_msg_t *e = &a->msgr.sent[i];
		if (e->peer != lq_addr)
			continue;
		x->n++;
		switch (e->state) {
		case M17L_MSG_DELIVERED: x->ok++; break;
		case M17L_MSG_UNKNOWN: x->unk++; break;
		case M17L_MSG_FAILED: case M17L_MSG_REJECTED: x->bad++; break;
		case M17L_MSG_AWAITING: case M17L_MSG_SENDING: case M17L_MSG_QUEUED: x->wait++; break;
		default: break;
		}
#if M17L_RELIABLE
		if (e->tries > 1)
			x->retries += e->tries - 1u;
		uint32_t ms;
		if (m17l_txm_latency(e, &ms)) {
			if (x->lat_n == 0)
				x->lat_last = ms;	// the list is newest first
			x->lat_n++;
			x->lat_sum += ms;
		}
#endif
	}
	for (unsigned k = 0; a != NULL && k < M17L_MSGR_STATIONS && x->rs == NULL; k++) {
		const m17l_station_t *s = m17l_msgr_station_at(&a->msgr, k);
		if (s != NULL && s->addr == lq_addr)
			x->rs = s;
	}
	return LQR_N;
}

static void lqs_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t labels[LQR_N] = {
		TRN(M17X_LQ_STATION, "Station"), TRN(M17X_LQ_LOCAL, "Measured by this radio"), TRN(M17X_LQ_SIGNAL, "Signal"),
		TRN(M17X_LQ_AVERAGE, "Average"), TRN(M17X_LQ_CORRECTED, "Bits corrected"), TRN(M17X_LQ_LOST, "Frames lost"),
		TRN(M17X_LQ_PACKETS, "Packets"), TRN(M17X_LQ_TXS, "Transmissions"), TRN(M17X_LQ_SENT_HDR, "Sent from this radio"),
		TRN(M17X_LQ_SENT, "Delivered/sent"), TRN(M17X_LQ_OUTCOME, "Wait/unknown/failed"), TRN(M17X_LQ_RETRIES, "Retries"),
		TRN(M17X_LQ_ACK, "Receipt time"), TRN(M17X_LQ_REMOTE_HDR, "Reported by the station"),
		TRN(M17X_LQ_REPORTS, "Reports"), TRN(M17X_LQ_REMOTE_RX, "Its reception of us") };
	const lqs_t *x = &lqs;
	const ui_linkq_t *q = &x->q;
	sbuf_t b;
	if (i >= LQR_N)
		return;
	str_copy(it->label, sizeof it->label, tr(labels[i]));
	sb_init(&b, it->value, sizeof it->value);
	const char *nr = TR(M17X_UNKNOWN, "UNKNOWN");
	switch (i) {
	case LQR_CALL: {
		char call[12];
		m17l_addr_text(lq_addr, call);
		sb_str(&b, call);
		if (x->got && (q->valid & UI_LQ_AGE)) {
			sb_str(&b, ", ");
			age_text(&b, (apps() != NULL ? apps()->ops.now_ms(apps()->ops.ctx) : 0) - q->age_ms);
		}
		break;
	}
	case LQR_H_LOCAL: case LQR_H_SENT: case LQR_H_REMOTE: it->flags |= UI_ITEM_INFO | UI_ITEM_WARN; break;
	case LQR_SIGNAL:
		if (x->got && (q->valid & UI_LQ_RSSI)) { sb_i32(&b, q->rssi_dbm); sb_str(&b, " dBm"); } else sb_str(&b, nr);
		break;
	case LQR_AVG:
		if (x->got && (q->valid & UI_LQ_RSSI_AVG)) { sb_i32(&b, q->rssi_avg_dbm); sb_str(&b, " dBm"); } else sb_str(&b, nr);
		break;
	case LQR_BITS:
		if (x->got && (q->valid & UI_LQ_BITS)) {
			lq_pct(&b, q->bits_corrected, q->bits);	// the ratio only: the counts do not fit beside the label
		} else {
			sb_str(&b, nr);
		}
		break;
	case LQR_LOST:
		if (x->got && (q->valid & UI_LQ_FRAMES)) {
			lq_pct(&b, q->frames_lost, q->frames);
			sb_str(&b, " (");
			sb_u32(&b, q->frames_lost, 1);
			sb_chr(&b, '/');
			sb_u32(&b, q->frames, 1);
			sb_chr(&b, ')');
			if (q->valid & UI_LQ_SCALED)
				sb_str(&b, " *");
		} else {
			sb_str(&b, nr);
		}
		break;
	case LQR_PACKETS: if (x->heard) sb_u32(&b, x->st.packets, 1); else sb_str(&b, nr); break;
	case LQR_TXS: if (x->heard) sb_u32(&b, x->st.transmissions, 1); else sb_str(&b, nr); break;
	case LQR_SENT:	// numbers only, so the value reads the same in a right-to-left language
		sb_u32(&b, x->ok, 1);
		sb_chr(&b, '/');
		sb_u32(&b, x->n, 1);
		break;
	case LQR_OUTCOME:
		sb_u32(&b, x->wait, 1);
		sb_chr(&b, '/');
		sb_u32(&b, x->unk, 1);
		sb_chr(&b, '/');
		sb_u32(&b, x->bad, 1);
		break;
	case LQR_RETRIES: sb_u32(&b, x->retries, 1); break;
	case LQR_ACK:
		if (x->lat_n) {
			lq_secs(&b, x->lat_last);
			sb_str(&b, TR(M17X_LQ_AVG2, ", avg "));
			lq_secs(&b, x->lat_sum / x->lat_n);
		} else {
			sb_str(&b, TR(M17X_LQ_NO_RECEIPT, "no receipt yet"));
		}
		break;
	case LQR_REPORTS:
		if (x->rs == NULL || !(x->rs->has_bat || x->rs->has_loc || x->rs->has_status)) {
			sb_str(&b, TR(M17X_LQ_NONE, "none"));
			break;
		}
		if (x->rs->has_bat)
			sb_str(&b, TR(M17X_LQ_BATTERY, "battery "));
		if (x->rs->has_loc)
			sb_str(&b, TR(M17X_LQ_POSITION, "position "));
		if (x->rs->has_status)
			sb_str(&b, TR(M17X_LQ_STATUS, "status"));
		break;
	case LQR_REMOTE_RX: sb_str(&b, TR(M17X_LQ_NOT_IN_PROTOCOL, "not in the protocol")); it->flags |= UI_ITEM_DIM; break;
	default: break;
	}
}

static void lqs_select(uint16_t i, bool hold) { (void)i; (void)hold; }	// read only

const ui_scr_def_t m17a_linkq_station_screen = {
	.name = "m17a-linkq-station", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_LINKQ, "Link quality"),
	.hint = TRN(HINT_BACK, "Back"), .count = lqs_count, .item = lqs_item, .select = lqs_select,
};
#else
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
#endif /* CONFIG_M17LINK_RC21 */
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
	case MS_WRITE: compose_open(0, ""); return;
	case MS_QUICK: c_dst = 0; c_text[0] = '\0'; QK_FOR_MESSAGE(); ui_push(SCR_M17A_QUICK, 0); return;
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
	sb_str(&b,
#if CONFIG_M17LINK_HD_TX
		m->via == M17L_VIA_HD ? TR(M17HF_VIA_MARK, ", HD DATA") :
#endif
		m->via == M17L_VIA_VOICE || (m->flags & M17L_MSG_F_VOICE) ? TR(M17A_VIA_VOICE, ", in voice") :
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
		str_copy(it->value, sizeof it->value, c_dst == 0 ? TR(M17A_TO_CHOOSE, "Choose") :
			c_dst == BCAST ? TR(M17A_EVERYONE, "Everyone") : call);
		if (c_dst == 0)
			it->flags |= UI_ITEM_WARN;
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
		str_copy(it->value, sizeof it->value,
#if CONFIG_M17LINK_HD_TX
			c_via == M17L_VIA_HD ? TR(M17HF_VIA, "HD DATA, confirmed") :
#endif
			c_via == M17L_VIA_VOICE ? TR(M17A_DELIVERY_VOICE, "With my next PTT") :
			TR(M17A_DELIVERY_PACKET, "Now, as data"));
#else
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_ROUTE, "Send"));
		str_copy(it->value, sizeof it->value, c_via == M17L_VIA_VOICE ? TR(M17A_ROUTE_VOICE, "with my next PTT") :
			TR(M17A_ROUTE_PACKET, "now, as a packet"));
#endif
		break;
	case CO_RECEIPT:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_RECEIPT, "Ask for a receipt"));
		str_copy(it->value, sizeof it->value, c_dst == BCAST || c_dst == 0 ? "-" : a != NULL && a->msgr.set.ask_receipt ?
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
	if (i != CO_SEND)
		c_all_ok = false;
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
#if CONFIG_M17LINK_HD_TX
	case CO_ROUTE: {	// packet, voice, and HD DATA while that mode runs
		m17hs_status_t hs;
		m17hs_status(&hs);
		c_via = c_via == M17L_VIA_PACKET ? M17L_VIA_VOICE : c_via == M17L_VIA_VOICE && hs.running == M17HS_DATA ? M17L_VIA_HD : M17L_VIA_PACKET;
		ui_dirty();
		return;
	}
#else
	case CO_ROUTE: c_via = c_via == M17L_VIA_VOICE ? M17L_VIA_PACKET : M17L_VIA_VOICE; ui_dirty(); return;
#endif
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
	if (c_dst == 0) {
		to_for = 0;
		ui_push(SCR_M17A_TO, 0);
		ui_toast(TR(M17A_TOAST_NEED_TO, "Choose who gets it first"));
		return;
	}
	if (c_dst == BCAST && c_private && !c_all_ok) {
		c_all_ok = true;
		ui_toast(TR(M17A_TOAST_ALL_ASK, "Written for one station. Select Send again to send it to Everyone"));
		return;
	}
#if CONFIG_M17LINK_HD_TX
	if (c_via == M17L_VIA_HD && c_dst == BCAST) {
		ui_toast(TR(M17HF_ONE, "HD DATA goes to one station, not to Everyone"));
		return;
	}
#endif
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
	sb_str(&b,
#if CONFIG_M17LINK_HD_TX
		c_via == M17L_VIA_HD ? TR(M17HF_VIA_BODY, "FP3 radios in HD DATA only. Lost parts are sent again until the station confirms all of it.") :
#endif
		c_via == M17L_VIA_VOICE ? TR(M17A_BODY_VOICE, "Rides in the data half of your next M17 1600 voice transmission.") :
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

// One part of the counter line: its spaces at the end become the gap, on the right in every language
static int in_part(const font_t *f, int x, int y, char *t, color_t col)
{
	size_t n = strlen(t);
	while (n > 0 && t[n - 1] == ' ')
		t[--n] = '\0';
	return gfx_text(f, x, y, t, col) + gfx_text_width(f, "  ");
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
		sb_str(&b, c_dst == 0 ? TR(M17A_TO_CHOOSE, "Choose") : c_dst == BCAST ? TR(M17A_EVERYONE, "Everyone") : call);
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
	// Bytes used of the budget, bytes left and lines: a Hebrew letter takes two. Each is drawn by itself: in one
	// string the right-to-left order would put a number beside the wrong word (FP2, F-15)
	color_t col = in_ed.cap - in_ed.len < 2 ? ui_col.warn : ui_col.dim;
	sb_init(&b, t, sizeof t);
	sb_u32(&b, in_ed.len, 1);
	sb_chr(&b, '/');
	sb_u32(&b, in_ed.cap, 1);
	sb_str(&b, TR(M17A_IN_UNIT_BYTES, " B  "));
	int nx = in_part(f, 4, y, t, col);
	sb_init(&b, t, sizeof t);
	sb_u32(&b, (uint32_t)(in_ed.cap - in_ed.len), 1);
	sb_str(&b, TR(M17A_IN_UNIT_LEFT, " left  "));
	nx = in_part(f, nx, y, t, col);
	sb_init(&b, t, sizeof t);
	uint8_t shown = in_ed.len ? lines : 0;
	sb_u32(&b, shown, 1);
	sb_str(&b, shown == 1 ? TR(M17A_IN_UNIT_LINE, " line") : TR(M17A_IN_UNIT_LINES, " lines"));
	gfx_text(f, nx, y, t, col);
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
			d_private = c_private;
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
		d_private = c_private;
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

// The list is made when the picker opens and stays: a message that comes in meanwhile must not move another station
// under the row the operator is about to select (FP2, F-07)
static uint16_t to_count(void)
{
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
		dst_set(to_list[i]);
	ui_pop();
}

const ui_scr_def_t m17a_to_screen = {
	.name = "m17a-to", .flags = SF_LIST, .prefix = TRN(M17A_TITLE_TO, "Send to"),
	.hint = TRN(HINT_BACK, "Back"), .count = to_count, .item = to_item, .select = to_select,
	.enter = to_build,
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
// ======================= Chats (Phase 19A/19B): firmware/rf_tree/core/m17link/m17link_chats.h =======================
#include "m17link_chats.h"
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
// The keypad editor's two choices: until the messenger's saved settings hold them (SESSION3_REQUESTS S2-9), they
// last until power-off.
// Post-RC1 (CONFIG_M17LINK_POSREP): automatic position reports, right under "Share my position", which they need. Both
// rows are off at every power-up and never stored (m17l_apps.h)
// FP2 (F-03, CONFIG_M17LINK_RC23_TX): RC2.3's Location sharing is the only sharing state. The first row shows what it
// really does and opens its page; the older automatic report's two rows are not there (m17l_apps.c keeps it off)
enum {
	SE_LOC,
#if CONFIG_M17LINK_POSREP
#if !CONFIG_M17LINK_RC23_TX
	SE_AUTO, SE_MOVE,
#endif
	SE_ACC, SE_SEND,
#endif
	SE_BAT, SE_RECEIPTS, SE_ASK, SE_ROUTE,
#if CONFIG_M17LINK_INPUT
	SE_KEYPAD, SE_FINALS,
#endif
	SE_NOTICES, SE_N
};

// The notification row is the last: left out without the notification center
static uint16_t set_count(void) { return CONFIG_M17LINK_NOTICES ? SE_N : SE_NOTICES; }

static void set_item(uint16_t i, ui_item_t *it)
{
	m17l_apps_t *a = apps();
	bool v = false;
	if (a == NULL)
		return;
	switch (i) {
	case SE_LOC:
#if CONFIG_M17LINK_FP21
		str_copy(it->label, sizeof it->label, TR(M17A_SET_LOC_ROW, "Share my position"));	// shorter in Hebrew: it fits
#else
		str_copy(it->label, sizeof it->label, TR(M17A_SET_LOC, "Share my position"));
#endif
#if CONFIG_M17LINK_RC23_TX
		m17t_share_status(it);
		return;
#else
		v = a->msgr.set.share_location;
		break;
#endif
#if CONFIG_M17LINK_POSREP
#if CONFIG_M17LINK_RC23_TX
	case SE_ACC: {
		sbuf_t b;
		str_copy(it->label, sizeof it->label, TR(M17A_SET_ACC, "Only if accurate to"));
		sb_init(&b, it->value, sizeof it->value);
		if (m17l_apps_posrep_acc_m(a->pr.acc) == 0) {
			sb_str(&b, TR(M17L_VALUE_OFF, "Off"));
			return;
		}
		sb_u32(&b, m17l_apps_posrep_acc_m(a->pr.acc), 1);
		sb_str(&b, " ");
		sb_str(&b, TR(M17A_UNIT_M, "m"));
		return;
	}
#else
	case SE_AUTO:
	case SE_MOVE:
	case SE_ACC: {
		sbuf_t b;
		uint16_t n = i == SE_AUTO ? m17l_apps_posrep_every_s(a->pr.every) :
			i == SE_MOVE ? m17l_apps_posrep_move_m(a->pr.move) : m17l_apps_posrep_acc_m(a->pr.acc);
		str_copy(it->label, sizeof it->label, i == SE_AUTO ? TR(M17A_SET_AUTO, "Automatic position") :
			i == SE_MOVE ? TR(M17A_SET_MOVE, "When I move") : TR(M17A_SET_ACC, "Only if accurate to"));
		sb_init(&b, it->value, sizeof it->value);
		if (n == 0) {
			sb_str(&b, TR(M17L_VALUE_OFF, "Off"));
			return;
		}
		if (i == SE_AUTO) {
			sb_str(&b, TR(M17A_SET_AUTO_EVERY, "every"));
			sb_str(&b, " ");
			if (n >= 60u)
				n = (uint16_t)(n / 60u);
		}
		sb_u32(&b, n, 1);
		sb_str(&b, " ");
		sb_str(&b, i == SE_AUTO ? (m17l_apps_posrep_every_s(a->pr.every) >= 60u ? TR(M17A_UNIT_MIN, "min") :
			TR(M17A_UNIT_S, "s")) : TR(M17A_UNIT_M, "m"));
		if (i != SE_ACC)
			it->flags |= UI_ITEM_WARN;
		return;
	}
#endif
	case SE_SEND: {
		// The operator's own request, now. The value is the answer to the last press
		str_copy(it->label, sizeof it->label, TR(M17A_SET_SEND, "Send my location now"));
		switch (a->pr.man) {
		case M17L_POSREP_SEND_MANUAL: str_copy(it->value, sizeof it->value, TR(M17A_SEND_OK, "Sent")); break;
		case M17L_POSREP_DISABLED: str_copy(it->value, sizeof it->value, TR(M17A_SEND_OFF, "Sharing is off")); break;
		case M17L_POSREP_NO_FIX:
		case M17L_POSREP_STALE:
		case M17L_POSREP_POOR_ACCURACY: str_copy(it->value, sizeof it->value, TR(M17A_SEND_NOFIX, "No good GPS fix")); break;
		case M17L_POSREP_WAIT: str_copy(it->value, sizeof it->value, TR(M17A_SEND_PRESS, "OK to send")); break;
		default: str_copy(it->value, sizeof it->value, TR(M17A_SEND_WAIT, "Not now")); break;
		}
		return;
	}
#endif
	case SE_BAT: str_copy(it->label, sizeof it->label, TR(M17A_SET_BAT, "Share my battery")); v = a->msgr.set.share_battery; break;
	case SE_RECEIPTS: str_copy(it->label, sizeof it->label, TR(M17A_SET_RECEIPTS, "Send receipts")); v = a->msgr.set.receipts; break;
	case SE_ASK:
		str_copy(it->label, sizeof it->label, TR(M17A_SET_ASK, "Ask for receipts"));
		v = a->msgr.set.ask_receipt;
#if M17L_REL_POLICY
		if (v) {	// how often a message is sent at most until its receipt comes
			sbuf_t b;

			sb_init(&b, it->value, sizeof it->value);
			sb_str(&b, TR(M17L_VALUE_ON, "ON"));
			sb_str(&b, " x");
			sb_u32(&b, a->msgr.set.attempts != 0 ? a->msgr.set.attempts : M17L_REL_MAX_TRIES, 1);
			return;
		}
#endif
		break;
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

// What makes the radio send by itself is switched on only from its own keys, never by a host's injected key (FP2,
// F-14). Switching off is always allowed
static bool own_keys_only(bool turning_on)
{
	if (!turning_on || local_keys())
		return true;
	ui_toast(TR(M17L_TOAST_REMOTE_KEYS, "Use the radio's own keys"));
	return false;
}

static void set_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
#if CONFIG_M17LINK_RC23_TX
	if (i == SE_LOC) {
		ui_push(SCR_M17T_SHARE, 0);
		return;
	}
#else
	if (i == SE_LOC && !own_keys_only(!a->msgr.set.share_location))
		return;
#endif
	if ((i == SE_BAT && !own_keys_only(!a->msgr.set.share_battery)) ||
	    (i == SE_RECEIPTS && !own_keys_only(!a->msgr.set.receipts)))
		return;
#if CONFIG_M17LINK_POSREP
	if (i == SE_SEND && !own_keys_only(true))
		return;
#if !CONFIG_M17LINK_RC23_TX
	if ((i == SE_AUTO || i == SE_MOVE) && !own_keys_only(true))
		return;
#endif
#endif
	switch (i) {
	case SE_LOC: a->msgr.set.share_location = !a->msgr.set.share_location; break;
#if CONFIG_M17LINK_POSREP
#if !CONFIG_M17LINK_RC23_TX
	// each press steps to the next choice, back to Off after the last
	case SE_AUTO: m17l_apps_posrep_set(a, (uint8_t)((a->pr.every + 1u) % M17L_POSREP_EVERY_N), a->pr.move); break;
	case SE_MOVE: m17l_apps_posrep_set(a, a->pr.every, (uint8_t)((a->pr.move + 1u) % M17L_POSREP_MOVE_N)); break;
#endif
	case SE_ACC: m17l_apps_posrep_set_acc(a, (uint8_t)((a->pr.acc + 1u) % M17L_POSREP_ACC_N)); break;
	case SE_SEND: (void)m17l_apps_posrep_manual(a); break;
#endif
	case SE_BAT: a->msgr.set.share_battery = !a->msgr.set.share_battery; break;
	case SE_RECEIPTS: a->msgr.set.receipts = !a->msgr.set.receipts; break;
	case SE_ASK:
#if M17L_REL_POLICY
	{	// Off, x3, x2, x1
		uint8_t n = !a->msgr.set.ask_receipt ? 4u : a->msgr.set.attempts != 0 ? a->msgr.set.attempts : M17L_REL_MAX_TRIES;

		a->msgr.set.ask_receipt = n > 1u;
		a->msgr.set.attempts = n > 1u ? (uint8_t)(n - 1u) : M17L_REL_MAX_TRIES;
		break;
	}
#else
		a->msgr.set.ask_receipt = !a->msgr.set.ask_receipt; break;
#endif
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
#if M17L_REL_POLICY
	return TR(M17HF_SET_BODY_FP3, "Send receipts: the radio answers messages sent to it, by itself. x3: a message is sent up to 3 times "
		  "until its receipt comes. Battery goes with your own 1600 voice transmissions. Off at power-up: receipts, battery, location sharing.");
#elif CONFIG_M17LINK_RC23_TX
	return TR(M17A_SET_BODY_RC23, "Send receipts: the radio answers messages sent to it, by itself. Battery goes with "
		  "your own 1600 voice transmissions. Both, and location sharing, are off at power-up.");
#elif CONFIG_M17LINK_POSREP
	return TR(M17A_SET_BODY_AUTO, "Position, battery and receipts go inside your own 1600 voice transmissions, and "
		  "only while on. Automatic position and When I move make the radio transmit your GPS position by itself, to "
		  "everyone, while Share my position is on. All off at power-up.");
#else
	return TR(M17A_SET_BODY, "Position and battery go only inside your own 1600 voice transmissions, and only while on. "
		  "Receipts too: the radio never transmits by itself. All off at power-up.");
#endif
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
#if CONFIG_M17LINK_NAV4
static const tr_id_t h_names[H_ROWS] = {	// FP3.1: the same rows in the language's words
	TRN(M17N_H_BATT, "Battery V"), TRN(M17N_H_UPTIME, "Uptime s"), TRN(M17N_H_MODE, "Mode"),
	TRN(M17N_H_RSSI, "RSSI dBm"), TRN(M17N_H_HOST, "Host link"), TRN(M17N_H_LATE, "1600 late"),
	TRN(M17N_H_DEC, "Decode us"), TRN(M17N_H_ENC, "Encode us"), TRN(M17N_H_UNDER, "Underruns"),
	TRN(M17N_H_OVER, "Overruns"), TRN(M17N_H_STACK, "Stack min free"), TRN(M17N_H_HEAP, "Heap min free"),
	TRN(M17N_H_WDOG, "Watchdog gap ms"), TRN(M17N_H_REMOTE, "Remote TX"), TRN(M17N_H_VD, "VD messages in"),
	TRN(M17N_H_CRC, "VD CRC errors"), TRN(M17N_H_DROP, "Packets dropped"),
};
#endif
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
#if CONFIG_M17LINK_NAV4
	str_copy(it->label, sizeof it->label, tr(h_names[i]));
#else
	str_copy(it->label, sizeof it->label, h_show[i][1]);
#endif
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

#if CONFIG_M17LINK_OWN_M17_INBOX
#include "ui/ui_app.h"
// KI-14: a received message's banner opens it here (ui_app.c): the read screen when it is still in the inbox, else
// the inbox itself
void ui_m17a_open_message(uint32_t local)
{
	m17l_apps_t *a = apps();
	const m17l_msg_t *m = NULL;
	for (unsigned i = 0; a != NULL && (m = m17l_msgr_inbox_at(&a->msgr, i)) != NULL; i++) {
		if (m->local == local)
			break;
	}
	if (m == NULL) {
		ui_push(SCR_M17A_MSGS, 0);
		return;
	}
	cur_local = m->local;
	m17l_msgr_mark_read(&a->msgr, m->local);
	ui_push(SCR_M17A_READ, 0);
}

// KI-14: the one notice of a received M17 message (SMS or VD): a banner with the sender and the text as the inbox
// draws it, Hebrew included. A newer message of the same burst (NOTICE merges them) replaces an open banner's text
// silently, so the banner always shows, and opens, the newest message. Not inlined: its line buffer stays off the UI
// task's deepest path (the messenger poll)
__attribute__((noinline)) static void announce(const m17l_msg_t *m, char *t, size_t cap)
{
	char call[12], disp[UI_BANNER_TEXT];
	sbuf_t b;
	sb_init(&b, t, cap);
	m17l_addr_text(m->peer, call);
	sb_str(&b, TR(M17A_TOAST_FROM, "Message from "));
	size_t name_at = strlen(t);
	sb_str(&b, call);
	TO_DISPLAY(m->text, disp, sizeof disp);	// whole characters, an ellipsis when cut
	bool pop = NOTICE(NT_MSG, m->peer);
	if (pop || ui_app_m17l_banner_up())
		ui_app_m17l_message(m->local, t, name_at, disp, pop);
}
#endif

// Every UI tick (ui_m17link_tick): run the service, and say when a message came that the radio's own M17 messages
// did not already announce (VD messages; standard M17 SMS is announced by RadioFoundry's own inbox)
void ui_m17a_tick(void)
{
	static uint32_t seen;		// the newest received message announced: its local id only grows
#if CONFIG_M17LINK_INPUT
	// The open character closes when its tap time passes: draw it closed
	if (ui_frame()->scr == SCR_M17A_INPUT && m17h_in_tick(&in_ed, hal_millis()))
		ui_dirty();
#endif
	m17l_rf_apps_poll();
#if CONFIG_M17LINK_NOTICES
	notices_tick();
#endif
#if CONFIG_M17LINK_CPS_GATE
	m17w_tick();
#endif
	m17l_apps_t *a = apps();
	if (a == NULL)
		return;
#if CONFIG_M17LINK_FP21
	m17l_prefs_poll(a, hal_millis(), ui_view()->state != RS_TX);	// loads once, then writes what changes
#endif
	// A new entry in the inbox, not a new packet: a position, battery or receipt that comes in announces nothing, and
	// does not announce the last text again (FP2, F-09)
	const m17l_msg_t *newest = m17l_msgr_inbox_at(&a->msgr, 0);
	bool new_msg = newest != NULL && (int32_t)(newest->local - seen) > 0;
#if CONFIG_M17LINK_MSG_UX
	static char t[72];	// "Not sent to <call>: <reason>", Hebrew two bytes a letter
#else
	static char t[40];
#endif
	char call[12];
	sbuf_t b;
	if (new_msg) {
		const m17l_msg_t *m = newest;
		seen = m->local;
#if CONFIG_M17LINK_MENU
		// A standard M17 SMS is announced too (Session 3, RADIO_NOTIFICATIONS.md): it came in silently, and Home
		// kept "No new messages" until the next key
		if (m != NULL && (m->flags & M17L_MSG_F_UNREAD)) {
#else
		if (m != NULL && (m->flags & M17L_MSG_F_UNREAD) && !(m->flags & M17L_MSG_F_SMS)) {
#endif
#if CONFIG_M17LINK_OWN_M17_INBOX
			announce(m, t, sizeof t);
#else
			sb_init(&b, t, sizeof t);
			m17l_addr_text(m->peer, call);
			sb_str(&b, TR(M17A_TOAST_FROM, "Message from "));
			sb_str(&b, call);
			if (NOTICE(NT_MSG, m->peer))
				ui_toast(t);
#endif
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
			// Every end is told, also the ones that are not a plain "delivered" or "failed" (FP2, F-08)
			bool unsure = m->state == M17L_MSG_UNKNOWN || m->state == M17L_MSG_REJECTED;
			bool failed = m->state == M17L_MSG_FAILED || m->state == M17L_MSG_EXPIRED;
			if (m->state == M17L_MSG_DELIVERED || failed || unsure) {
				sb_init(&b, t, sizeof t);
				m17l_addr_text(m->peer, call);
				sb_str(&b, unsure ? TR(M17A_NT_UNSURE, "Delivery not confirmed: ") :
					m->state == M17L_MSG_DELIVERED ? TR(M17A_TOAST_DELIVERED_TO, "Delivered to ") :
					TR(M17A_TOAST_NOT_SENT_TO, "Not sent to "));
				sb_str(&b, call);
#if CONFIG_M17LINK_MSG_UX
				if (failed && m->why != M17L_WHY_NONE) {
					sb_str(&b, ": ");
					sb_str(&b, why_word(m->why));
				}
#endif
				if (NOTICE(unsure ? NT_UNSURE : failed ? NT_FAILED : NT_DELIVERED, m->peer))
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

#if CONFIG_M17LINK_FP21
// The choices these screens hold, for the kept record (m17link_prefs.c)
void m17a_prefs_failed(void)
{
	ui_toast(TR(M17L_TOAST_PREFS_FAILED, "Settings not saved"));
}

void m17a_prefs_get(m17l_set_t *s)
{
#if CONFIG_M17LINK_INPUT
	s->layout = in_layout == M17H_LAYOUT_PHONE ? 1u : 0u;
	s->auto_final = in_auto_final;
#endif
#if CONFIG_M17LINK_NOTICES
	s->notices_quiet = nt_quiet;
#endif
	(void)s;
}

void m17a_prefs_put(const m17l_set_t *s)
{
#if CONFIG_M17LINK_INPUT
	in_layout = s->layout != 0 ? M17H_LAYOUT_PHONE : M17H_LAYOUT_ALPHA;
	in_auto_final = s->auto_final;
#endif
#if CONFIG_M17LINK_NOTICES
	nt_quiet = s->notices_quiet;
#endif
	(void)s;
}
#endif
