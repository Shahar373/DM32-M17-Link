// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// RC2.3 Phase C1 (overlay 1696, docs/rc2-3/PHASE_C1.md). EXPERIMENTAL, DRY RUN.
//
// Main menu > 4 Location, by task, every row one number key away:
//
//   1 My position          RadioFoundry's Position page (the receiver's fix, as Tools > Position opens it)
//   2 GPS status           RadioFoundry's GPS pages (status, sky, signal, grid)
//   3 Gateway              the configured Gateway: a contact, a typed callsign or a recent station (confirmed)
//   4 Location sharing     Off / Directed to the Gateway / Broadcast
//   5 Reporting policy     format, mode, intervals, device telemetry, low battery
//   6 Device telemetry     what this radio measures about itself, read only
//   7 Peer information     the Gateway's latest D1 and DT1, with this radio's own measurement of it (and, with
//                          CONFIG_M17LINK_RC23_GWS1, the Gateway's reported GWS1 status, read only)
//   8 Reporting statistics the policy's dry run: movement, budgets, last recommendation, next eligible, deferral
//
// Nothing here transmits, queues, acknowledges or stores anything. The settings are the Phase B RAM configuration
// (m17l_rcfg_t): they drive the dry run only and are back to their defaults (sharing Off, no Gateway) after every
// start. The image links no D1 / DT1 encoder and no reporting commit (build_profiles.sh checks it), so no setting
// here can start a transmission. The legacy position sharing (Messages > Sharing) is a separate setting this file
// never touches. Unknown values say so; nothing is estimated or simulated.
#include "config.h"
#if CONFIG_M17LINK_RC23 && CONFIG_M17LINK_RC21
#include <string.h>
#include "ui/ui.h"
#include "ui/font.h"
#include "ui/ui_nav.h"
#include "ui/ui_screens.h"
#include "ui/ui_svc.h"
#include "ui/fmt.h"
#include "ui/i18n.h"
#include "../../m17link_apps/m17l_rf_apps.h"
#include "../../m17link_apps/m17l_geo.h"
#if CONFIG_M17_CONTACTS
#include "m17/m17_contact.h"
#endif
#include "m17link/m17link_gate_ui.h"
#include "m17link/m17link_rc23_ui.h"
#if CONFIG_M17LINK_NAV4
#include "ui/m17l_e3_meter.h"
#include "m17link/m17link_hd_ui.h"
#include "m17link/m17link_role_ui.h"
const char *ui_m17a_msg_status(const m17l_msg_t *m);	// core/m17link/m17link_ui.c: the words of Sent
uint8_t ui_m17a_unread(void);
#endif
#if CONFIG_M17LINK_RC23_TX && CONFIG_M17LINK_KISS
#include "m17link/m17link_rf.h"
#endif

void item_num_set(ui_item_t *it, uint16_t n);	// core/ui/ui_menus.c
void ui_menus_m17a_text(char *target, uint8_t max, bool address, void (*done)(void));	// core/ui/ui_menus.c

#define T_OWN_FRESH_S	60u	// this radio's fix: as RadioFoundry's position service (POSITION_STALE_MS)

// One copy per screen draw (count() refreshes it), shared by the pages: kept off the UI task's stack
static struct {
	m17l_rsrc_pos_t pos;
	m17l_rsrc_dev_t dev;
	m17l_rtel_snap_t snap;
	m17l_rdry_diag_t diag;
	m17l_lq_station_t lq;
	bool lq_have, have;
	uint32_t now_ms;
	uint64_t own;
} t;
static uint32_t t_seen;		// the receiver's accepted-report count the Peer page last showed
#if CONFIG_M17LINK_RC23_TX
static uint8_t k_share;		// the confirmation page: 0 a Gateway; M17L_SHARE_DIRECTED / _BROADCAST start sharing
#endif

static m17l_apps_t *app(void) { return m17l_rf_apps(); }

static __attribute__((noinline)) bool refresh(void)
{
	m17l_apps_t *a = app();
	memset(&t, 0, sizeof t);
	if (a == NULL)
		return false;
	bool radio_free = false;
	t.now_ms = a->ops.now_ms != NULL ? a->ops.now_ms(a->ops.ctx) : 0;
	t.own = a->ops.own != NULL ? a->ops.own(a->ops.ctx) : 0;
	if (a->ops.rc23_inputs != NULL)
		a->ops.rc23_inputs(a->ops.ctx, &t.pos, &t.dev, &radio_free);
	m17l_rtel_snapshot(&a->rc23.rx, t.own, t.now_ms, &t.snap);
	m17l_rdry_diag(&a->rc23.dry, &t.diag);
	const m17l_lq_t *q = m17l_rf_lq();
	t.lq_have = q != NULL && t.snap.peer != 0 && m17l_lq_station(q, t.snap.peer, &t.lq);
	t.have = true;
	return true;
}

static const m17l_rcfg_t *cfg(void)
{
	m17l_apps_t *a = app();
	return a != NULL ? &a->rc23.dry.pol.cfg : NULL;
}

static uint32_t accepted(const m17l_apps_t *a)
{
	return a->rc23.rx.c.n[M17L_RTEL_D1] + a->rc23.rx.c.n[M17L_RTEL_DT1];
}

static bool peer_new(void)
{
	m17l_apps_t *a = app();
	return a != NULL && (a->rc23.rx.have_d1 || a->rc23.rx.have_dt1) && accepted(a) != t_seen;
}

static void unknown(ui_item_t *it, sbuf_t *b)
{
	sb_str(b, TR(M17T_UNKNOWN, "Unknown"));
	it->flags |= UI_ITEM_DIM;
}

static void label(ui_item_t *it, const char *s) { str_copy(it->label, sizeof it->label, s); }

static void call_text(uint64_t addr, sbuf_t *b)
{
	char c[12];
	m17l_addr_text(addr, c);
	sb_str(b, c);
}

static void secs_ago(sbuf_t *b, uint32_t s)
{
	sb_age(b, s > 0xFFFFFFFFu / 1000u ? 0xFFFFFFFFu : s * 1000u);
}

// A configuration change from a page: checked as the Phase B model checks it (sharing Directed needs a Gateway)
static bool apply(const m17l_rcfg_t *c)
{
	m17l_apps_t *a = app();
	if (a == NULL)
		return false;
	// The model's own check first, so its reason reaches the toast (the dry run reports any refusal alike)
	int e = m17l_rcfg_check(c);
	if (e == M17L_RCFG_OK)
		e = m17l_apps_rc23_set_cfg(a, c);
	if (e == M17L_RPOL_OK) {
		ui_dirty();
		return true;
	}
	ui_toast(e == M17L_RCFG_E_GATEWAY ? TR(M17T_TOAST_NEED_GW, "Choose a Gateway first") :
		 TR(M17T_TOAST_NOT_CHANGED, "Not changed"));
	return false;
}

static void set_gateway(uint64_t addr)
{
	const m17l_rcfg_t *now = cfg();
	if (now == NULL)
		return;
	m17l_rcfg_t c = *now;
	c.gateway = addr;
	// Without a Gateway, Directed has nowhere to go: sharing returns to Off (never to Broadcast)
	if (addr == 0 && c.sharing == M17L_SHARE_DIRECTED)
		c.sharing = M17L_SHARE_OFF;
	if (apply(&c))
		ui_toast(addr != 0 ? TR(M17T_TOAST_GW_SET, "Gateway set") : TR(M17T_TOAST_GW_CLEARED, "Gateway cleared"));
}

static void read_only(uint16_t i, bool hold) { (void)i; (void)hold; }	// a page to read

#if CONFIG_M17LINK_RC23_TX
// Phase C2: the transmit stage's state as the operator sees it. A destination the operator has not confirmed (after
// a change of Gateway or sharing mode) shows as such at once, before the next check updates the stage
static uint8_t tx_state(void)
{
	m17l_apps_t *a = app();
	const m17l_rcfg_t *c = cfg();
	if (a == NULL || c == NULL || m17l_rcfg_dst(c) == 0)
		return M17L_RTX_OFF;
	const m17l_rtx_t *x = m17l_apps_rc23_tx(a);
	return x->armed_dst != m17l_rcfg_dst(c) ? (uint8_t)M17L_RTX_CONFIRM : x->state;
}

static const char *tx_word(uint8_t st)
{
	switch (st) {
	case M17L_RTX_CONFIRM: return TR(M17T_TX_CONFIRM, "Not confirmed");
	case M17L_RTX_UNAVAILABLE: return TR(M17T_TX_UNAVAILABLE, "Unavailable");
	case M17L_RTX_SENDING: return TR(M17T_TX_SENDING, "Sending");
	case M17L_RTX_WAIT_GPS: return TR(M17T_TX_WAIT_GPS, "Waiting for GPS");
	case M17L_RTX_DEFER_BUSY: return TR(M17T_TX_DEFER_BUSY, "Deferred: channel");
	case M17L_RTX_DEFER_BUDGET: return TR(M17T_TX_DEFER_BUDGET, "Deferred: limit");
	case M17L_RTX_BATTERY: return TR(M17T_HOLD_BATTERY, "Battery low");
	case M17L_RTX_ON: return TR(M17T_ON, "On");
	default: return TR(M17T_OFF, "Off");
	}
}

// "Directed 2m ago" / "None yet": the last report the radio confirmed sent (RADIO_M17_MSG_TX_SENT)
static void last_ok(sbuf_t *b)
{
	m17l_apps_t *a = app();
	const m17l_rtx_t *x = a != NULL ? m17l_apps_rc23_tx(a) : NULL;
	uint8_t k = 0xFF;
	if (x != NULL && x->have_ok[M17L_RPOL_POS])
		k = M17L_RPOL_POS;
	if (x != NULL && x->have_ok[M17L_RPOL_TEL] && (k == 0xFF ||
	    t.now_ms - x->ok_ms[M17L_RPOL_TEL] < t.now_ms - x->ok_ms[M17L_RPOL_POS]))
		k = M17L_RPOL_TEL;
	if (k == 0xFF) {
		sb_str(b, TR(M17T_NONE_YET, "None yet"));
		return;
	}
	sb_str(b, k == M17L_RPOL_TEL ? "DT1 " : x->ok_dst[k] == 0xFFFFFFFFFFFFull ? "v1 " :
	       x->ok_fmt == M17L_LOCFMT_D1 ? "D1 " : "v1 ");
	sb_age(b, t.now_ms - x->ok_ms[k]);
}
#if CONFIG_M17LINK_FP21
// The latest report handed to the radio, and how old that news is. "sent" is the radio's own report that the packet
// went on air: nothing says any station received it
static void last_try(sbuf_t *b, ui_item_t *it)
{
	m17l_apps_t *a = app();
	const m17l_rtx_t *x = a != NULL ? m17l_apps_rc23_tx(a) : NULL;
	if (x == NULL || x->try_res == M17L_RTX_TRY_NONE) {
		sb_str(b, TR(M17T_NONE_YET, "None yet"));
		return;
	}
	// the state word first: between the format and the age it would split the age in a right-to-left language
	if (x->try_res == M17L_RTX_TRY_NOT_SENT) {
		sb_str(b, TR(M17T_TRY_NOT_SENT, "Not sent "));
		it->flags |= UI_ITEM_WARN;
	} else if (x->try_res == M17L_RTX_TRY_WAITING) {
		sb_str(b, TR(M17T_TRY_WAITING, "Waiting "));
	} else {
		sb_str(b, TR(M17T_TRY_SENT, "Sent "));
	}
	sb_str(b, x->try_kind == M17L_RPOL_TEL ? "DT1 " : x->try_fmt == M17L_LOCFMT_D1 ? "D1 " : "v1 ");
	sb_age(b, t.now_ms - x->try_ms);
}
#endif
#endif

// ======================= Location =======================
enum { L_POS, L_GPS, L_GW, L_SHARE, L_POLICY, L_DEV, L_PEER, L_STATS, L_N };

static uint16_t l_count(void) { (void)refresh(); return L_N; }

static const char *share_word(uint8_t s)
{
	return s == M17L_SHARE_DIRECTED ? TR(M17T_SHARE_DIRECTED, "Directed") :
	       s == M17L_SHARE_BROADCAST ? TR(M17T_SHARE_BROADCAST, "Broadcast") : TR(M17T_OFF, "Off");
}

static const char *mode_word(uint8_t m)
{
	return m == M17L_RMODE_MANUAL ? TR(M17T_MODE_MANUAL, "Manual") : m == M17L_RMODE_FIXED ?
	       TR(M17T_MODE_FIXED, "Fixed") : TR(M17T_MODE_ADAPTIVE, "Adaptive");
}

void m17t_share_status(ui_item_t *it)
{
	const m17l_rcfg_t *c = cfg();
	sbuf_t b;
	if (c == NULL)
		return;
	sb_init(&b, it->value, sizeof it->value);
	sb_str(&b, share_word(c->sharing));
#if CONFIG_M17LINK_RC23_TX
	if (c->sharing != M17L_SHARE_OFF && tx_state() != M17L_RTX_ON) {
		sb_str(&b, ", ");
		sb_str(&b, tx_word(tx_state()));
	}
#endif
	if (c->sharing != M17L_SHARE_OFF)
		it->flags |= UI_ITEM_WARN;
}

static void l_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[L_N] = { TRN(M17T_ROW_MY_POS, "My position"), TRN(M17T_ROW_GPS, "GPS status"),
		TRN(M17T_ROW_GATEWAY, "Gateway"), TRN(M17T_ROW_SHARING, "Location sharing"),
		TRN(M17T_ROW_POLICY, "Reporting policy"), TRN(M17T_ROW_DEVICE, "Device telemetry"),
		TRN(M17T_ROW_PEER, "Peer information"), TRN(M17T_ROW_STATS, "Reporting statistics") };
	const m17l_rcfg_t *c = cfg();
	sbuf_t b;
	if (i >= L_N)
		return;
	label(it, tr(names[i]));
	item_num_set(it, (uint16_t)(i + 1u));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case L_POS:
		sb_str(&b, t.pos.have && t.pos.receiver ? TR(M17T_GPS_FIX, "GPS fix") : TR(M17T_NO_FIX, "No fix"));
		if (!(t.pos.have && t.pos.receiver))
			it->flags |= UI_ITEM_DIM;
		break;
	case L_GW:
		if (c != NULL && c->gateway != 0)
			call_text(c->gateway, &b);
		else
			sb_str(&b, TR(M17T_NOT_SET, "Not set"));
		break;
	case L_SHARE: m17t_share_status(it); break;
	case L_POLICY:
		if (c != NULL)
			sb_str(&b, mode_word(c->mode));
		break;
	case L_PEER:
		if (peer_new()) {
			sb_str(&b, TR(M17T_NEW_REPORT, "New report"));
			it->flags |= UI_ITEM_WARN;
		}
		break;
#if CONFIG_M17LINK_RC23_TX
	case L_STATS: last_ok(&b); break;
#else
	case L_STATS: sb_str(&b, TR(M17T_DRY_RUN, "Dry run")); break;
#endif
	default: break;
	}
}

static void l_select(uint16_t i, bool hold)
{
	(void)hold;
	switch (i) {
	case L_POS: ui_push(SCR_INFO, 0); return;	// 0: INFO_POSITION, RadioFoundry's Position page
	case L_GPS: ui_push(CONFIG_GPS_SKY ? SCR_GPS : SCR_INFO, 0); return;
	case L_GW: ui_push(SCR_M17T_GW, 0); return;
	case L_SHARE: ui_push(SCR_M17T_SHARE, 0); return;
	case L_POLICY: ui_push(SCR_M17T_POLICY, 0); return;
	case L_DEV: ui_push(SCR_M17T_DEV, 0); return;
	case L_PEER: ui_push(SCR_M17T_PEER, 0); return;
	case L_STATS: ui_push(SCR_M17T_STATS, 0); return;
	default: return;
	}
}

const ui_scr_def_t m17t_loc_screen = {
	.name = "m17t-location", .flags = SF_LIST | SF_NUMBERED | SF_FIELD, .prefix = TRN(M17X_ROW_LOCATION, "Location"),
	.hint = TRN(HINT_1_8_OPEN_BACK, "1-8 open  Back"), .count = l_count, .item = l_item, .select = l_select,
};

// ======================= Gateway =======================
// The Gateway is chosen by the operator, never from what the radio hears: a contact, a typed callsign, or a station
// heard recently after a confirmation. Changing it drops the reports held for the previous one (m17l_rtel_set_peer)
enum { G_NOW, G_CONTACT, G_TYPE, G_RECENT, G_CLEAR, G_N };
static char g_typed[12];

static uint16_t g_count(void) { (void)refresh(); return G_N; }

static void g_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[G_N] = { TRN(M17T_ROW_GATEWAY, "Gateway"), TRN(M17T_GW_CONTACT, "Choose a contact"),
		TRN(M17T_GW_TYPE, "Type a callsign"), TRN(M17T_GW_RECENT, "Recent stations"),
		TRN(M17T_GW_CLEAR, "Clear the Gateway") };
	const m17l_rcfg_t *c = cfg();
	sbuf_t b;
	if (i >= G_N)
		return;
	label(it, tr(names[i]));
	sb_init(&b, it->value, sizeof it->value);
	if (i == G_NOW) {
		it->flags |= UI_ITEM_INFO;
		if (c != NULL && c->gateway != 0) {
			call_text(c->gateway, &b);
		} else {
			sb_str(&b, TR(M17T_NOT_SET, "Not set"));
			it->flags |= UI_ITEM_DIM;
		}
	} else if (i == G_CLEAR && (c == NULL || c->gateway == 0)) {
		it->flags |= UI_ITEM_DIM;
	} else if (i == G_CONTACT && !CONFIG_M17_CONTACTS) {
		it->flags |= UI_ITEM_DIM;
	}
}

static uint8_t pick_mode;	// 0 contacts, 1 recent stations

// A Gateway is a station: 3 to 9 characters with a letter and a digit, starting with either, no space. The address
// encoding alone also takes ".", "--" or a reflector's "M17-M17 A"
static bool call_ok(uint64_t addr)
{
	char c[12];
	bool letter = false, digit = false;
	m17l_addr_text(addr, c);
	size_t n = strlen(c);
	if (n < 3 || n > 9 || !((c[0] >= 'A' && c[0] <= 'Z') || (c[0] >= '0' && c[0] <= '9')))
		return false;
	for (size_t i = 0; i < n; i++) {
		if (c[i] == ' ')
			return false;
		letter |= c[i] >= 'A' && c[i] <= 'Z';
		digit |= c[i] >= '0' && c[i] <= '9';
	}
	return letter && digit;
}

static void typed_done(void)
{
	uint64_t addr;
#if CONFIG_M17LINK_FP21
	// A valid M17 address that is not a station (ALL, @ECHO, no digit) says so, apart from a badly written one
	if (m17l_addr_parse(g_typed, &addr) && (m17l_rcfg_callsign(g_typed, &addr) != M17L_RCFG_OK || !call_ok(addr))) {
		ui_toast(TR(M17T_TOAST_NOT_STATION, "Not a station: a callsign has letters and a digit"));
		return;
	}
#endif
	if (m17l_rcfg_callsign(g_typed, &addr) != M17L_RCFG_OK || !call_ok(addr)) {
		ui_toast(TR(M17T_TOAST_BAD_CALL, "Not a station callsign"));
		return;
	}
	set_gateway(addr);
}

static void g_select(uint16_t i, bool hold)
{
	(void)hold;
	switch (i) {
	case G_CONTACT:
		if (CONFIG_M17_CONTACTS) {
			pick_mode = 0;
			ui_push(SCR_M17T_PICK, 0);
		}
		return;
	case G_TYPE:
		g_typed[0] = '\0';
		ui_menus_m17a_text(g_typed, 9, true, typed_done);
		return;
	case G_RECENT:
		pick_mode = 1;
		ui_push(SCR_M17T_PICK, 0);
		return;
	case G_CLEAR: {
		const m17l_rcfg_t *c = cfg();
		if (c != NULL && c->gateway != 0)
			set_gateway(0);
		return;
	}
	default: return;
	}
}

static const char *g_body(void)
{
#if CONFIG_M17LINK_FP21
	return TR(M17T_GW_BODY_KEPT, "The station this radio reports to and shows on Peer information. The radio never "
		  "picks a Gateway by itself. Kept after a restart; location sharing is not.");
#else
	return TR(M17T_GW_BODY, "The station this radio reports to and shows on Peer information. The radio never picks a "
		  "Gateway by itself. Not kept after a restart.");
#endif
}

const ui_scr_def_t m17t_gw_screen = {
	.name = "m17t-gateway", .flags = SF_LIST, .prefix = TRN(M17T_ROW_GATEWAY, "Gateway"),
	.hint = TRN(HINT_OK_CHOOSE_BACK, "OK choose  Back"), .count = g_count, .item = g_item, .select = g_select,
	.body = g_body,
};

// ---- the contact or recent station list ----
#define PICK_MAX	12u
static uint64_t pick_addr[PICK_MAX];
#if CONFIG_M17_CONTACTS
static uint16_t pick_slot[PICK_MAX];	// contacts: the codeplug slot, for the name
#endif
static uint8_t pick_n;
static uint64_t pick_chosen;

static void pick_enter(void)
{
	pick_n = 0;
	if (pick_mode == 0) {
#if CONFIG_M17_CONTACTS
		// One pass over the contact table, as the Talk to picker does; the first PICK_MAX M17 contacts
		for (uint16_t s = 1; s <= CODEPLUG_CONTACTS_MAX && pick_n < PICK_MAX; s++) {
			contact_t c;
			uint64_t a;
			if (codeplug_kind_contact(s, M17_CONTACT_KIND, &c) && m17_contact_addr(&c, &a) && a <= M17L_RCFG_ADDR_MAX && call_ok(a)) {
				pick_addr[pick_n] = a;
				pick_slot[pick_n++] = s;
			}
		}
#endif
		return;
	}
	const m17l_lq_t *q = m17l_rf_lq();
	for (unsigned k = 0; q != NULL && pick_n < PICK_MAX; k++) {
		m17l_lq_station_t s;
		if (!m17l_lq_heard(q, k, &s))
			break;
		if ((s.last.flags & M17L_LQ_F_SRC) && s.last.src != 0 && s.last.src <= M17L_RCFG_ADDR_MAX && call_ok(s.last.src))
			pick_addr[pick_n++] = s.last.src;
	}
}

static uint16_t pick_count(void) { (void)refresh(); return pick_n; }

static void pick_item(uint16_t i, ui_item_t *it)
{
	sbuf_t b;
	if (i >= pick_n)
		return;
	const m17l_rcfg_t *c = cfg();
	char call[12];
	m17l_addr_text(pick_addr[i], call);
	sb_init(&b, it->value, sizeof it->value);
#if CONFIG_M17_CONTACTS
	if (pick_mode == 0) {
		contact_t ct;
		label(it, codeplug_kind_contact(pick_slot[i], M17_CONTACT_KIND, &ct) ? ct.name : call);
		sb_str(&b, call);
	} else
#endif
	{
		label(it, call);
		m17l_lq_station_t s;
		const m17l_lq_t *q = m17l_rf_lq();
		if (q != NULL && m17l_lq_station(q, pick_addr[i], &s)) {
			sb_str(&b, TR(M17T_HEARD, "heard "));
			sb_age(&b, t.now_ms - s.heard_ms);
		}
	}
	if (c != NULL && c->gateway == pick_addr[i])
		it->flags |= UI_ITEM_WARN;
}

static void pick_select(uint16_t i, bool hold)
{
	(void)hold;
	if (i >= pick_n)
		return;
	if (pick_mode == 0) {
		ui_pop();
		set_gateway(pick_addr[i]);
		return;
	}
	pick_chosen = pick_addr[i];	// a station heard is only a candidate: the operator confirms it
#if CONFIG_M17LINK_RC23_TX
	k_share = 0;
#endif
	ui_push(SCR_M17T_CONFIRM, 0);
}

static const char *pick_title(void)
{
	return pick_mode == 0 ? TR(M17T_GW_CONTACT, "Choose a contact") : TR(M17T_GW_RECENT, "Recent stations");
}

const ui_scr_def_t m17t_pick_screen = {
	.name = "m17t-pick", .flags = SF_LIST, .prefix = TRN(M17T_ROW_GATEWAY, "Gateway"),
	.hint = TRN(HINT_OK_PICK_BACK, "OK pick  Back"), .empty = TRN(M17T_PICK_EMPTY, "No stations to choose"),
	.count = pick_count, .item = pick_item, .select = pick_select, .enter = pick_enter, .title = pick_title,
};

// ---- confirm a recent station (and, Phase C2, a sharing mode) ----
enum { K_YES, K_NO, K_N };
#if CONFIG_M17LINK_RC23_TX
static char k_body[240];
#else
static char k_body[120];
#endif

static uint16_t k_count(void) { return K_N; }

static void k_item(uint16_t i, ui_item_t *it)
{
#if CONFIG_M17LINK_RC23_TX
	if (k_share != 0 && i == K_YES) {
		label(it, k_share == M17L_SHARE_BROADCAST ? TR(M17T_CONFIRM_BCAST_YES, "Share with everyone") :
		      TR(M17T_CONFIRM_SHARE_YES, "Start sharing"));
		return;
	}
#endif
	label(it, i == K_YES ? TR(M17T_CONFIRM_YES, "Use as Gateway") : TR(M17T_CONFIRM_NO, "Cancel"));
}

static void k_select(uint16_t i, bool hold)
{
	(void)hold;
#if CONFIG_M17LINK_RC23_TX && CONFIG_M17LINK_TX_GUARD
	// Automatic sharing starts only at the radio's own keys, never by a host's injected key (FP2, F-14)
	if (k_share != 0 && i == K_YES && !ui_svc_m17link_local()) {
		ui_toast(TR(M17L_TOAST_REMOTE_KEYS, "Use the radio's own keys"));
		return;
	}
#endif
	ui_pop();	// the confirmation
	if (i != K_YES)
		return;
#if CONFIG_M17LINK_RC23_TX
	if (k_share != 0) {	// the operator's explicit action: this mode, to the destination shown, until Off or restart
		const m17l_rcfg_t *now = cfg();
		if (now == NULL)
			return;
		m17l_rcfg_t c = *now;
		c.sharing = k_share;
		if (apply(&c)) {
			m17l_apps_rc23_arm(app(), true);
			ui_toast(TR(M17T_TOAST_SHARING, "Location sharing on"));
		}
		return;
	}
#endif
	ui_pop();	// the list
	set_gateway(pick_chosen);
}

static const char *k_bodyf(void)
{
	sbuf_t b;
	sb_init(&b, k_body, sizeof k_body);
#if CONFIG_M17LINK_RC23_TX
	if (k_share == M17L_SHARE_BROADCAST) {
		sb_str(&b, TR(M17T_CONFIRM_BCAST, "Send this radio's position to every station automatically, as "
			      "Location v1. Reports are not encrypted. Off after every restart."));
		return k_body;
	}
	if (k_share == M17L_SHARE_DIRECTED) {
		const m17l_rcfg_t *c = cfg();
		sb_str(&b, TR(M17T_CONFIRM_DIRECTED, "Send this radio's position and telemetry automatically to"));
		sb_chr(&b, ' ');
		call_text(c != NULL ? c->gateway : 0, &b);
		sb_str(&b, TR(M17T_CONFIRM_NOT_ENC, ". Directed reports are not encrypted: any M17 receiver can read them. "
			      "Off after every restart."));
		return k_body;
	}
#endif
	sb_str(&b, TR(M17T_CONFIRM_BODY, "Use this station as the Gateway?"));
	sb_chr(&b, ' ');
	call_text(pick_chosen, &b);
	return k_body;
}

#if CONFIG_M17LINK_RC23_TX
static const char *k_title(void)
{
	return k_share != 0 ? TR(M17T_ROW_SHARING, "Location sharing") : TR(M17T_ROW_GATEWAY, "Gateway");
}
#endif

const ui_scr_def_t m17t_confirm_screen = {
#if CONFIG_M17LINK_RC23_TX
	.name = "m17t-confirm", .flags = SF_LIST, .prefix = TR_NONE, .title = k_title,
#else
	.name = "m17t-confirm", .flags = SF_LIST, .prefix = TRN(M17T_ROW_GATEWAY, "Gateway"),
#endif
	.hint = TRN(HINT_OK_CHOOSE_BACK_CANCELS, "OK choose  Back cancel"), .count = k_count, .item = k_item,
	.select = k_select, .body = k_bodyf,
};

// ======================= Location sharing =======================
static uint16_t s_count(void) { (void)refresh(); return 3; }

static void s_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[3] = { TRN(M17T_OFF, "Off"), TRN(M17T_SHARE_DIRECTED_LONG, "Directed to the Gateway"),
		TRN(M17T_SHARE_BROADCAST_LONG, "Broadcast to everyone") };
	const m17l_rcfg_t *c = cfg();
	if (i >= 3)
		return;
	label(it, tr(names[i]));
#if CONFIG_M17LINK_RC23_TX
	if (c != NULL && c->sharing == i && i != M17L_SHARE_OFF && tx_state() == M17L_RTX_CONFIRM) {
		str_copy(it->value, sizeof it->value, TR(M17T_TX_CONFIRM, "Not confirmed"));
		it->flags |= UI_ITEM_WARN;
	} else
#endif
	if (c != NULL && c->sharing == i)
		str_copy(it->value, sizeof it->value, TR(M17R_SELECTED, "Selected"));
	if (i == M17L_SHARE_DIRECTED && (c == NULL || c->gateway == 0))
		it->flags |= UI_ITEM_DIM;
}

static void s_select(uint16_t i, bool hold)
{
	(void)hold;
	const m17l_rcfg_t *now = cfg();
#if CONFIG_M17LINK_RC23_TX
	// Off at once; Directed and Broadcast only after the confirmation page (again after any change of destination)
	if (now == NULL || i >= 3 || (now->sharing == i && (i == M17L_SHARE_OFF || tx_state() != M17L_RTX_CONFIRM)))
		return;
	if (i == M17L_SHARE_OFF) {
		m17l_apps_rc23_arm(app(), false);
		ui_dirty();
		return;
	}
	m17l_rcfg_t c = *now;
	c.sharing = (uint8_t)i;
	if (m17l_rcfg_check(&c) == M17L_RCFG_E_GATEWAY) {
		ui_toast(TR(M17T_TOAST_NEED_GW, "Choose a Gateway first"));
		return;
	}
	k_share = (uint8_t)i;
	ui_push(SCR_M17T_CONFIRM, 0);
#else
	if (now == NULL || i >= 3 || now->sharing == i)
		return;
	m17l_rcfg_t c = *now;
	c.sharing = (uint8_t)i;
	(void)apply(&c);
#endif
}

static const char *s_body(void)
{
#if CONFIG_M17LINK_RC23_TX
	return TR(M17T_SHARE_BODY_TX, "Reports go out only after you confirm, and never while the channel is busy. "
		  "Not encrypted. Off after every restart.");
#else
	return TR(M17T_SHARE_BODY, "Dry run: this build never transmits location or telemetry. The choice only feeds "
		  "Reporting statistics. Off after every restart.");
#endif
}

const ui_scr_def_t m17t_share_screen = {
	.name = "m17t-sharing", .flags = SF_LIST, .prefix = TRN(M17T_ROW_SHARING, "Location sharing"),
	.hint = TRN(HINT_OK_CHOOSE_BACK, "OK choose  Back"), .count = s_count, .item = s_item, .select = s_select,
	.body = s_body,
};

// ======================= Reporting policy =======================
enum { P_FORMAT, P_MODE, P_FIXED, P_STAT, P_WALK, P_VEH, P_DEVTEL, P_DEVTEL_S, P_LOWBAT, P_N };

// Each press steps to the next value, back to the first after the last (as Messages > Sharing does)
static const uint16_t steps_fixed[] = { 10, 30, 60, 120, 300, 600, 1800, 3600 };
static const uint16_t steps_stat[] = { 60, 120, 300, 600, 1800, 3600 };
static const uint16_t steps_move[] = { 10, 15, 30, 60, 120, 300, 600 };
static const uint16_t steps_dt1[] = { 300, 600, 900, 1800, 3600 };
#define N_OF(a)	((uint8_t)(sizeof(a) / sizeof((a)[0])))

static uint16_t next_step(const uint16_t *s, uint8_t n, uint16_t v)
{
	for (uint8_t k = 0; k < n; k++)
		if (s[k] > v)
			return s[k];
	return s[0];
}

static void interval(sbuf_t *b, uint32_t s)
{
	if (s >= 60u && s % 60u == 0) {
		sb_u32(b, s / 60u, 1);
		sb_chr(b, ' ');
		sb_str(b, TR(M17A_UNIT_MIN, "min"));
	} else {
		sb_u32(b, s, 1);
		sb_chr(b, ' ');
		sb_str(b, TR(M17A_UNIT_S, "s"));
	}
}

static uint16_t p_count(void) { (void)refresh(); return P_N; }

static void p_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[P_N] = { TRN(M17T_P_FORMAT, "Location format"), TRN(M17T_P_MODE, "Reporting mode"),
		TRN(M17T_P_FIXED, "Fixed interval"), TRN(M17T_P_STAT, "Stationary"), TRN(M17T_P_WALK, "Walking"),
		TRN(M17T_P_VEH, "Vehicle"), TRN(M17T_P_DEVTEL, "Device telemetry"), TRN(M17T_P_DEVTEL_S, "Telemetry interval"),
		TRN(M17T_P_LOWBAT, "Low battery") };
	const m17l_rcfg_t *c = cfg();
	sbuf_t b;
	if (i >= P_N || c == NULL)
		return;
	label(it, tr(names[i]));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case P_FORMAT:
		sb_str(&b, c->loc_format == M17L_LOCFMT_D1 ? TR(M17T_FMT_D1, "D1 (experimental)") : TR(M17T_FMT_V1, "Legacy v1"));
		break;
	case P_MODE: sb_str(&b, mode_word(c->mode)); break;
	case P_FIXED: interval(&b, c->fixed_s); break;
	case P_STAT: interval(&b, c->stationary_s); break;
	case P_WALK: interval(&b, c->walking_s); break;
	case P_VEH: interval(&b, c->vehicle_s); break;
	case P_DEVTEL: sb_str(&b, c->devtel ? TR(M17T_ON, "On") : TR(M17T_OFF, "Off")); break;
	case P_DEVTEL_S: interval(&b, c->devtel_s); break;
	default:
		sb_str(&b, c->lowbat == M17L_LOWBAT_REDUCE ? TR(M17T_LOWBAT_REDUCE, "Report less") :
		       TR(M17T_LOWBAT_IGNORE, "No change"));
		break;
	}
	// the intervals a mode does not use
	if ((i == P_FIXED && c->mode != M17L_RMODE_FIXED) ||
	    ((i == P_STAT || i == P_WALK || i == P_VEH) && c->mode != M17L_RMODE_ADAPTIVE) || (i == P_DEVTEL_S && !c->devtel))
		it->flags |= UI_ITEM_DIM;
}

static void p_select(uint16_t i, bool hold)
{
	(void)hold;
	const m17l_rcfg_t *now = cfg();
	if (now == NULL)
		return;
	m17l_rcfg_t c = *now;
	switch (i) {
	case P_FORMAT: c.loc_format = c.loc_format == M17L_LOCFMT_D1 ? M17L_LOCFMT_V1 : M17L_LOCFMT_D1; break;
	case P_MODE: c.mode = (uint8_t)((c.mode + 1u) % 3u); break;
	case P_FIXED: c.fixed_s = next_step(steps_fixed, N_OF(steps_fixed), c.fixed_s); break;
	case P_STAT: c.stationary_s = next_step(steps_stat, N_OF(steps_stat), c.stationary_s); break;
	case P_WALK: c.walking_s = next_step(steps_move, N_OF(steps_move), c.walking_s); break;
	case P_VEH: c.vehicle_s = next_step(steps_move, N_OF(steps_move), c.vehicle_s); break;
	case P_DEVTEL: c.devtel = !c.devtel; break;
	case P_DEVTEL_S: c.devtel_s = next_step(steps_dt1, N_OF(steps_dt1), c.devtel_s); break;
	case P_LOWBAT: c.lowbat = c.lowbat == M17L_LOWBAT_REDUCE ? M17L_LOWBAT_IGNORE : M17L_LOWBAT_REDUCE; break;
	default: return;
	}
	(void)apply(&c);
}

static const char *p_body(void)
{
#if CONFIG_M17LINK_FP21
	return TR(M17T_POLICY_BODY_KEPT, "How often this radio reports by itself while Location sharing is on. At most "
		  "120 positions and 12 telemetry reports per hour. Kept after a restart.");
#else
#if CONFIG_M17LINK_RC23_TX
	return TR(M17T_POLICY_BODY_TX, "How often this radio reports by itself while Location sharing is on. At most "
		  "120 positions and 12 telemetry reports per hour. Defaults after every restart.");
#else
	return TR(M17T_POLICY_BODY, "Dry run: automatic telemetry transmission is not available in this build. At most "
		  "120 positions and 12 telemetry reports per hour. Defaults after every restart.");
#endif
#endif
}

const ui_scr_def_t m17t_policy_screen = {
	.name = "m17t-policy", .flags = SF_LIST, .prefix = TRN(M17T_ROW_POLICY, "Reporting policy"),
	.hint = TRN(HINT_OK_CHANGE_BACK, "OK change  Back"), .count = p_count, .item = p_item, .select = p_select,
	.body = p_body,
};

// ======================= Device telemetry (this radio) =======================
enum { D_BAT, D_MV, D_CHG, D_PWR, D_GPS, D_SATS, D_UP, D_SENT, D_N };

static const char *pwr_word(uint8_t p)
{
	return p == M17L_DT1_PWR_LOW ? TR(M17T_PWR_LOW, "Low") : p == M17L_DT1_PWR_MEDIUM ? TR(M17T_PWR_MEDIUM, "Medium") :
	       p == M17L_DT1_PWR_HIGH ? TR(M17T_PWR_HIGH, "High") : NULL;
}

static void mv_text(sbuf_t *b, uint32_t mv)
{
	sb_u32(b, mv / 1000u, 1);
	sb_chr(b, '.');
	sb_u32(b, (mv % 1000u) / 10u, 2);
	sb_str(b, " V");
}

static uint16_t d_count(void) { (void)refresh(); return D_N; }

static void d_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[D_N] = { TRN(M17T_D_BAT, "Battery"), TRN(M17T_D_MV, "Battery voltage"),
		TRN(M17T_D_CHG, "Charging"), TRN(M17T_D_PWR, "TX power (set)"), TRN(M17T_D_GPS, "GPS"),
		TRN(M17T_D_SATS, "Satellites"), TRN(M17T_D_UP, "Uptime"),
#if CONFIG_M17LINK_RC23_TX
		TRN(M17T_D_LAST, "Last report sent") };
#else
		TRN(M17T_D_SENT, "Reports sent") };
#endif
	m17l_apps_t *a = app();
	sbuf_t b;
	if (i >= D_N || a == NULL)
		return;
	label(it, tr(names[i]));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case D_BAT:
		if (t.dev.bat_pct == 0 || t.dev.bat_pct > 100)
			unknown(it, &b);
		else {
			sb_u32(&b, t.dev.bat_pct, 1);
			sb_str(&b, " %");
		}
		break;
	case D_MV:
		if (t.dev.bat_mv == 0)
			unknown(it, &b);
		else
			mv_text(&b, t.dev.bat_mv);
		break;
	case D_CHG:
		sb_str(&b, TR(M17T_NOT_MEASURED, "Not measured"));
		it->flags |= UI_ITEM_DIM;
		break;
	case D_PWR: {
		const char *w = pwr_word(m17l_rsrc_tx_power(t.dev.power_idx, t.dev.power_count));
		if (w == NULL) {
			unknown(it, &b);
		} else {
			sb_str(&b, w);
			sb_str(&b, " (");
			sb_str(&b, ui_power_name(t.dev.power_idx, ui_view()->ch.tx_hz));
			sb_chr(&b, ')');
		}
		break;
	}
	case D_GPS:
		if (!t.pos.gps_on)
			sb_str(&b, TR(M17T_GPS_OFF, "Off or silent"));
		else if (t.pos.have && t.pos.receiver)
			sb_str(&b, t.pos.gsa_mode == 3 ? TR(M17T_GPS_3D, "3D fix") : TR(M17T_GPS_FIX, "GPS fix"));
		else
			sb_str(&b, TR(M17T_GPS_SEARCH, "Searching"));
		break;
	case D_SATS:
		if (!t.pos.gps_on || t.pos.sats == 0)
			unknown(it, &b);
		else
			sb_u32(&b, t.pos.sats, 1);
		break;
	case D_UP: {
		uint32_t s = a->rc23.uptime_s;
		sb_u32(&b, s / 3600u, 1);
		sb_str(&b, " h ");
		sb_u32(&b, (s / 60u) % 60u, 2);
		sb_str(&b, " min");
		break;
	}
	default:
#if CONFIG_M17LINK_RC23_TX
		last_ok(&b);
#else
		sb_str(&b, TR(M17T_NONE_DRY, "None (dry run)"));
		it->flags |= UI_ITEM_DIM;
#endif
		break;
	}
}

static const char *d_body(void)
{
#if CONFIG_M17LINK_RC23_TX
	return TR(M17T_DEV_BODY_TX, "Measured by this radio. Sent to the Gateway only while Location sharing is Directed and "
		  "Device telemetry is on.");
#else
	return TR(M17T_DEV_BODY, "Measured by this radio. Nothing is sent in this build.");
#endif
}

const ui_scr_def_t m17t_dev_screen = {
	.name = "m17t-device", .flags = SF_LIST, .prefix = TRN(M17T_ROW_DEVICE, "Device telemetry"),
	.hint = TRN(HINT_BACK, "Back"), .count = d_count, .item = d_item, .select = read_only, .body = d_body,
};

// ======================= Peer information =======================
// The Gateway's own reports (D1 position, DT1 device), each with its age, and this radio's measurement of the
// Gateway's signal. Remote and local are on separate rows and say which they are; a stale report is marked
// RC2.3 C4 (CONFIG_M17LINK_RC23_GWS1, overlay 1698): the Gateway's GWS1 status report under the callsign. A report is the
// Gateway's own unauthenticated claim: the header says "reported, unverified"; a value is shown as current only while
// the report is fresh (m17l_gws1_view), else Stale; never received is Unknown. Nothing here asks for or acknowledges it
enum { R_STATION,
#if CONFIG_M17LINK_RC23_GWS1
       R_H_GWS, R_GWS_AGE, R_GWS_HOST, R_GWS_RADIO, R_GWS_INET, R_GWS_TG, R_GWS_POS,
#endif
       R_H_POS, R_POS_AGE, R_FIX_AGE, R_LAT, R_LON, R_ALT, R_SPEED, R_COURSE, R_RANGE, R_H_DEV, R_DEV_AGE,
       R_SATS, R_BAT, R_MV, R_PWR, R_UP, R_H_SIG, R_RSSI_HERE, R_RSSI_THERE, R_N };

static uint16_t r_count(void)
{
	m17l_apps_t *a = app();
	(void)refresh();
	if (a != NULL)
		t_seen = accepted(a);	// shown: the main menu and the home stop calling it new
	return R_N;
}

static bool own_fresh(void)
{
	return t.pos.have && t.pos.receiver && (uint32_t)(t.now_ms - t.pos.fix_ms) <= T_OWN_FRESH_S * 1000u;
}

static bool peer_pos(void) { return t.snap.have_d1 && t.snap.d1.fix != M17L_D1_FIX_NONE; }

static __attribute__((noinline)) void r_range(ui_item_t *it, sbuf_t *b)
{
	uint32_t m = 0;
	uint16_t deg = 0;
	if (!peer_pos() || t.snap.d1_stale || !own_fresh()) {
		sb_str(b, TR(M17T_RANGE_NEED, "Needs both fixes"));
		it->flags |= UI_ITEM_DIM;
		return;
	}
	if (!m17l_geo_range(t.pos.lat_e7, t.pos.lon_e7, t.snap.d1.lat_e7, t.snap.d1.lon_e7, &m, &deg)) {
		if (m > M17L_GEO_RANGE_MAX_M)
			sb_str(b, TR(M17T_RANGE_FAR, "Over 500 km"));
		else
			unknown(it, b);
		return;
	}
	// north-referenced: the bearing from true north, with its compass point. Not the radio's heading
	sb_range(b, m, deg);
	sb_str(b, "  ");
	sb_u32(b, deg, 3);
	sb_str(b, TR(M17T_DEG_TRUE, " deg T"));
}

static __attribute__((noinline)) void r_rssi(uint16_t i, ui_item_t *it, sbuf_t *b)
{
	if (i == R_RSSI_HERE) {
		// this radio's measurement of the Gateway: the last sample of its last transmission
		if (!t.lq_have || t.lq.last.rssi_last == M17L_LQ_RSSI_NONE) {
			sb_str(b, TR(M17T_NOT_MEASURED, "Not measured"));
			it->flags |= UI_ITEM_DIM;
			return;
		}
		sb_chr(b, '~');		// an estimate: the receiver's dBm scale is not calibrated on this radio
		sb_i32(b, t.lq.last.rssi_last);
		sb_str(b, " dBm, ");
		sb_age(b, t.now_ms - t.lq.heard_ms);
		return;
	}
	// the Gateway's measurement, as its DT1 reported it: of this radio, or of another station (named as such)
	const m17l_dt1_t *d = &t.snap.dt1;
	if (!t.snap.have_dt1 || d->rssi_kind == M17L_DT1_RSSI_NONE || d->rssi_dbm == M17L_DT1_RSSI_UNKNOWN) {
		unknown(it, b);
		return;
	}
	if (!t.snap.rssi_ours) {
		sb_str(b, TR(M17T_RSSI_OTHER, "Of another station"));
		it->flags |= UI_ITEM_DIM;
		return;
	}
	sb_chr(b, '~');		// DT1 does not say how the Gateway measured it: shown as the estimate it is
	sb_i32(b, d->rssi_dbm);
	sb_str(b, " dBm");
	if (d->rssi_age_s != M17L_DT1_UNKNOWN) {
		sb_str(b, ", ");
		secs_ago(b, d->rssi_age_s + t.snap.dt1_rx_age_s);
	}
}

static __attribute__((noinline)) void r_pos(uint16_t i, ui_item_t *it, sbuf_t *b)
{
	const m17l_d1_rx_t *d = &t.snap.d1;
	bool have = peer_pos();
	switch (i) {
	case R_POS_AGE:
		if (!t.snap.have_d1) {
			sb_str(b, TR(M17T_NONE_RECEIVED, "None received"));
			it->flags |= UI_ITEM_DIM;
			return;
		}
		secs_ago(b, t.snap.d1_rx_age_s);
		if (t.snap.d1_stale) {
			sb_str(b, TR(M17T_STALE_SUFFIX, ", stale"));
			it->flags |= UI_ITEM_WARN;
		}
		return;
	case R_FIX_AGE:
		if (!have) {
			sb_str(b, t.snap.have_d1 ? TR(M17T_NO_FIX, "No fix") : TR(M17T_UNKNOWN, "Unknown"));
			it->flags |= UI_ITEM_DIM;
		} else if (t.snap.d1_fix_age_s == M17L_RTEL_UNKNOWN) {
			unknown(it, b);
		} else {
			secs_ago(b, t.snap.d1_fix_age_s);
		}
		return;
	case R_LAT:
	case R_LON:
		if (!have) {
			unknown(it, b);
			return;
		}
		if (i == R_LAT)
			sb_coord(b, d->lat_e7, 'N', 'S');
		else
			sb_coord(b, d->lon_e7, 'E', 'W');
		if (d->fix == M17L_D1_FIX_OTHER)
			sb_str(b, TR(M17T_NOT_GNSS, " (not GPS)"));
		break;
	case R_ALT:
		if (!have || d->alt_m == M17L_D1_ALT_UNKNOWN) {
			unknown(it, b);
			return;
		}
		sb_i32(b, d->alt_m);
		sb_str(b, " m");
		break;
	case R_SPEED:
		if (!have || d->speed_cmps == M17L_D1_UNKNOWN) {
			unknown(it, b);
			return;
		}
		sb_u32(b, (d->speed_cmps * 36u + 500u) / 1000u, 1);	// cm/s -> km/h
		sb_str(b, " km/h");
		break;
	case R_COURSE:
		if (!have || d->course_cdeg == M17L_D1_UNKNOWN) {
			unknown(it, b);
			return;
		}
		sb_u32(b, (d->course_cdeg + 50u) / 100u % 360u, 3);
		sb_str(b, TR(M17T_DEG_TRUE, " deg T"));
		break;
	default: return;
	}
	if (t.snap.d1_stale)
		it->flags |= UI_ITEM_DIM;
}

#if CONFIG_M17LINK_RC23_GWS1
static __attribute__((noinline)) void r_gws(uint16_t i, ui_item_t *it, sbuf_t *b)
{
	const m17l_gws1_t *g = &t.snap.gws1;
	uint32_t rx = t.snap.have_gws1 ? t.snap.gws1_rx_age_s : UINT32_MAX;
	if (i == R_H_GWS) {
		sb_str(b, TR(M17T_GWS_UNVERIFIED, "unverified"));
		it->flags |= UI_ITEM_INFO | UI_ITEM_DIM;
		return;
	}
	if (!t.snap.have_gws1) {
		if (i == R_GWS_AGE)
			sb_str(b, TR(M17T_NONE_RECEIVED, "None received"));
		else
			sb_str(b, TR(M17T_UNKNOWN, "Unknown"));
		it->flags |= UI_ITEM_DIM;
		return;
	}
	if (i == R_GWS_AGE) {
		// the measurement's age: the time since it arrived plus the age the Gateway reported (a lower bound when that
		// was "older than 2 min" or unknown)
		bool exact = g->status_age_s != M17L_GWS1_AGE_UNKNOWN && g->status_age_s != M17L_GWS1_AGE_OLDER_S;
		if (!exact)
			sb_str(b, "> ");
		secs_ago(b, rx + (g->status_age_s == M17L_GWS1_AGE_UNKNOWN ? 0u : g->status_age_s));
		if (m17l_gws1_view(g, 0, rx) == M17L_GWS1_V_STALE) {
			sb_str(b, TR(M17T_GWS_STALE_SUFFIX, ", stale"));
			it->flags |= UI_ITEM_DIM;
		} else if (t.snap.gws1_restarted) {
			sb_str(b, TR(M17T_GWS_RESTARTED, ", restarted"));
		}
		return;
	}
	if (i == R_GWS_POS) {
		static const tr_id_t pos[] = { TRN(M17T_UNKNOWN, "Unknown"), TRN(M17T_GWS_POS_NONE, "None"),
			TRN(M17T_GWS_POS_CONF, "Fixed (typed in)"), TRN(M17T_GWS_POS_GNSS, "GNSS fix"),
			TRN(M17T_GWS_POS_NOFIX, "GNSS, no fix"), TRN(M17T_GWS_POS_SIM, "Simulated") };
		sb_str(b, tr(pos[g->pos_src <= M17L_GWS1_POS_SIMULATED ? g->pos_src : 0]));
		if ((g->pos_src != M17L_GWS1_POS_CONFIGURED && g->pos_src != M17L_GWS1_POS_GNSS_FIX) ||
		    m17l_gws1_view(g, 0, rx) == M17L_GWS1_V_STALE)
			it->flags |= UI_ITEM_DIM;	// a stale report's source is history, not the Gateway's state now
		return;
	}
	unsigned f = i == R_GWS_HOST ? 0u : i == R_GWS_RADIO ? 1u : i == R_GWS_INET ? 3u : 4u;
	m17l_gws1_view_t v = m17l_gws1_view(g, f, rx);
	switch (v) {
	case M17L_GWS1_V_CONNECTED:
		sb_str(b, f == 1u ? TR(M17T_GWS_OK, "OK") : f == 4u ? TR(M17T_GWS_ONLINE, "Online") :
			  TR(M17T_GWS_CONNECTED, "Connected"));
		return;
	case M17L_GWS1_V_DEGRADED:
		sb_str(b, TR(M17T_GWS_DEGRADED, "Degraded"));
		return;
	case M17L_GWS1_V_DISCONNECTED:
		sb_str(b, f == 1u ? TR(M17T_GWS_UNAVAIL, "Unavailable") : f == 4u ? TR(M17T_GWS_OFFLINE, "Offline") :
			  TR(M17T_GWS_DISCONNECTED, "Disconnected"));
		return;
	case M17L_GWS1_V_STALE:
		sb_str(b, TR(M17T_GWS_STALE, "Stale"));
		break;
	case M17L_GWS1_V_NOT_CONFIGURED:
		sb_str(b, TR(M17T_GWS_NOT_CONF, "Not configured"));
		break;
	default:
		sb_str(b, TR(M17T_UNKNOWN, "Unknown"));
		break;
	}
	it->flags |= UI_ITEM_DIM;
}
#endif

static __attribute__((noinline)) void r_dev(uint16_t i, ui_item_t *it, sbuf_t *b)
{
	const m17l_dt1_t *d = &t.snap.dt1;
	if (i == R_DEV_AGE) {
		if (!t.snap.have_dt1) {
			sb_str(b, TR(M17T_NONE_RECEIVED, "None received"));
			it->flags |= UI_ITEM_DIM;
			return;
		}
		secs_ago(b, t.snap.dt1_rx_age_s);
		if (t.snap.dt1_stale) {
			sb_str(b, TR(M17T_STALE_SUFFIX, ", stale"));
			it->flags |= UI_ITEM_WARN;
		}
		return;
	}
	if (!t.snap.have_dt1) {
		unknown(it, b);
		return;
	}
	switch (i) {
	case R_SATS:
		if (d->sats == M17L_DT1_U8_UNKNOWN) {
			unknown(it, b);
			return;
		}
		sb_u32(b, d->sats, 1);
		break;
	case R_BAT:
		if (d->bat_pct == M17L_DT1_U8_UNKNOWN) {
			unknown(it, b);
			return;
		}
		sb_u32(b, d->bat_pct, 1);
		sb_str(b, " %");
		break;
	case R_MV:
		if (d->bat_mv == M17L_DT1_UNKNOWN) {
			unknown(it, b);
			return;
		}
		mv_text(b, d->bat_mv);
		break;
	case R_PWR: {
		const char *w = pwr_word(d->tx_power);
		if (w == NULL) {
			unknown(it, b);
			return;
		}
		sb_str(b, w);
		break;
	}
	case R_UP:
		if (d->uptime_s == M17L_DT1_UNKNOWN) {
			unknown(it, b);
			return;
		}
		sb_u32(b, d->uptime_s / 3600u, 1);
		sb_str(b, " h ");
		sb_u32(b, (d->uptime_s / 60u) % 60u, 2);
		sb_str(b, " min");
		break;
	default: return;
	}
	if (t.snap.dt1_stale)
		it->flags |= UI_ITEM_DIM;
}

static void r_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[R_N] = { TRN(M17T_ROW_GATEWAY, "Gateway"),
#if CONFIG_M17LINK_RC23_GWS1
		TRN(M17T_H_GWS, "Status (reported)"), TRN(M17T_GWS_AGE, "Status age"), TRN(M17T_GWS_HOST, "Host link"),
		TRN(M17T_GWS_RADIO, "Gateway radio"), TRN(M17T_GWS_INET, "Internet"), TRN(M17T_GWS_TG, "Telegram"),
		TRN(M17T_GWS_POS, "GW position"),
#endif
		TRN(M17T_H_POS, "Position (reported)"),
		TRN(M17T_R_RECEIVED, "Received"), TRN(M17T_R_FIX_AGE, "GPS fix age"), TRN(M17T_R_LAT, "Latitude"),
		TRN(M17T_R_LON, "Longitude"), TRN(M17T_R_ALT, "Altitude"), TRN(M17T_R_SPEED, "Speed"),
		TRN(M17T_R_COURSE, "Course"), TRN(M17T_R_RANGE, "Distance"), TRN(M17T_H_DEV, "Device (reported)"),
		TRN(M17T_R_RECEIVED, "Received"), TRN(M17T_D_SATS, "Satellites"), TRN(M17T_D_BAT, "Battery"),
		TRN(M17T_D_MV, "Battery voltage"), TRN(M17T_D_PWR, "TX power (set)"), TRN(M17T_D_UP, "Uptime"),
		TRN(M17T_H_SIG, "Signal"), TRN(M17T_R_RSSI_HERE, "Local RSSI"),
		TRN(M17T_R_RSSI_THERE, "Remote RSSI") };
	sbuf_t b;
	if (i >= R_N)
		return;
	label(it, tr(names[i]));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case R_STATION:
		it->flags |= UI_ITEM_INFO;
		if (t.snap.peer != 0) {
			call_text(t.snap.peer, &b);
		} else {
			sb_str(&b, TR(M17T_NOT_SET, "Not set"));
			it->flags |= UI_ITEM_DIM;
		}
		return;
	case R_H_POS:
	case R_H_DEV:
	case R_H_SIG:
		it->flags |= UI_ITEM_INFO;
		return;
#if CONFIG_M17LINK_RC23_GWS1
	case R_H_GWS:
	case R_GWS_AGE:
	case R_GWS_HOST:
	case R_GWS_RADIO:
	case R_GWS_INET:
	case R_GWS_TG:
	case R_GWS_POS: r_gws(i, it, &b); return;
#endif
	case R_RANGE: r_range(it, &b); return;
	case R_RSSI_HERE:
	case R_RSSI_THERE: r_rssi(i, it, &b); return;
	default:
		if (i < R_H_DEV)
			r_pos(i, it, &b);
		else
			r_dev(i, it, &b);
		return;
	}
}

const ui_scr_def_t m17t_peer_screen = {
	.name = "m17t-peer", .flags = SF_LIST, .prefix = TRN(M17T_ROW_PEER, "Peer information"),
	.hint = TRN(HINT_BACK, "Back"), .count = r_count, .item = r_item, .select = read_only,
};

// ======================= Reporting statistics =======================
enum { S_MODE, S_SHARING,
#if CONFIG_M17LINK_RC23_TX
       S_LAST_OK,	// Phase C2: near the top, where the operator looks first
#endif
#if CONFIG_M17LINK_FP21 && CONFIG_M17LINK_RC23_TX
       S_TRY, S_GW,	// FP2.1: the latest report's fate, and the Gateway it would go to
#endif
       S_MOVE, S_GPS, S_TOKENS, S_POS_HOUR, S_TEL_HOUR, S_LAST, S_NEXT_POS, S_NEXT_TEL, S_WHY, S_RECS, S_SENT, S_N };

static const char *why_word(uint8_t w)
{
	switch (w) {
	case M17L_RWHY_FIRST: return TR(M17T_WHY_FIRST, "First report");
	case M17L_RWHY_PERIODIC: return TR(M17T_WHY_PERIODIC, "Interval");
	case M17L_RWHY_TURN: return TR(M17T_WHY_TURN, "Turn");
	case M17L_RWHY_STOP: return TR(M17T_WHY_STOP, "Stopped");
	case M17L_RWHY_START: return TR(M17T_WHY_START, "Started moving");
	case M17L_RWHY_RECOVERY: return TR(M17T_WHY_RECOVERY, "GPS back");
	default: return TR(M17T_NONE_YET, "None yet");
	}
}

static const char *hold_word(uint8_t h)
{
	switch (h) {
	case M17L_HOLD_OFF: return TR(M17T_HOLD_OFF, "Sharing is off");
	case M17L_HOLD_MANUAL: return TR(M17T_HOLD_MANUAL, "Manual mode");
	case M17L_HOLD_PENDING: return TR(M17T_HOLD_PENDING, "Report pending");
	case M17L_HOLD_NO_FIX: return TR(M17T_HOLD_NO_FIX, "No GPS fix");
	case M17L_HOLD_STALE: return TR(M17T_HOLD_STALE, "GPS fix too old");
	case M17L_HOLD_BATTERY: return TR(M17T_HOLD_BATTERY, "Battery low");
	case M17L_HOLD_WAIT: return TR(M17T_HOLD_WAIT, "Interval not reached");
	case M17L_HOLD_SPACING: return TR(M17T_HOLD_SPACING, "Too soon after the last");
	case M17L_HOLD_BUSY: return TR(M17T_HOLD_BUSY, "Channel busy");
	case M17L_HOLD_BUDGET: return TR(M17T_HOLD_BUDGET, "Hourly limit reached");
	default: return TR(M17T_HOLD_NONE, "Not deferred");
	}
}

static uint16_t st_count(void) { (void)refresh(); return S_N; }

static void st_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[S_N] = { TRN(M17T_S_MODE, "Transmission"), TRN(M17T_ROW_SHARING, "Location sharing"),
#if CONFIG_M17LINK_RC23_TX
		TRN(M17T_S_LAST_OK, "Last report sent"),
#endif
#if CONFIG_M17LINK_FP21 && CONFIG_M17LINK_RC23_TX
		TRN(M17T_S_TRY, "Latest report"), TRN(M17T_ROW_GATEWAY, "Gateway"),
#endif
		TRN(M17T_S_MOVE, "Movement"), TRN(M17T_S_GPS, "GPS for reports"), TRN(M17T_S_TOKENS, "Position tokens"),
		TRN(M17T_S_POS_HOUR, "Positions, last hour"), TRN(M17T_S_TEL_HOUR, "Telemetry, last hour"),
		TRN(M17T_S_LAST, "Recommended"), TRN(M17T_S_NEXT_POS, "Next position in"),
		TRN(M17T_S_NEXT_TEL, "Next telemetry in"), TRN(M17T_S_WHY, "Deferred because"),
		TRN(M17T_S_RECS, "Recommended"), TRN(M17T_D_SENT, "Reports sent") };
	const m17l_rcfg_t *c = cfg();
	const m17l_rdry_diag_t *d = &t.diag;
	sbuf_t b;
	if (i >= S_N || c == NULL)
		return;
	label(it, tr(names[i]));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case S_MODE:
#if CONFIG_M17LINK_RC23_TX
		sb_str(&b, tx_word(tx_state()));
		if (tx_state() != M17L_RTX_OFF)
			it->flags |= UI_ITEM_WARN;
#else
		sb_str(&b, TR(M17T_S_OFF_DRY, "Off (dry run)"));
		it->flags |= UI_ITEM_WARN;
#endif
		break;
	case S_SHARING: sb_str(&b, share_word(c->sharing)); break;
#if CONFIG_M17LINK_FP21 && CONFIG_M17LINK_RC23_TX
	case S_TRY: last_try(&b, it); break;
	case S_GW:
		if (c->gateway != 0) {
			call_text(c->gateway, &b);
		} else {
			sb_str(&b, TR(M17T_NOT_SET, "Not set"));
			it->flags |= UI_ITEM_DIM;
		}
		break;
#endif
	case S_MOVE:
		sb_str(&b, d->move == M17L_MOVE_VEHICLE ? TR(M17T_MOVE_VEHICLE, "Vehicle") : d->move == M17L_MOVE_WALKING ?
		       TR(M17T_MOVE_WALKING, "Walking") : TR(M17T_MOVE_STATIONARY, "Stationary"));
		if (!d->fix_valid)
			it->flags |= UI_ITEM_DIM;
		break;
	case S_GPS:
		if (!d->fix_valid) {
			sb_str(&b, TR(M17T_NO_FIX, "No fix"));
			it->flags |= UI_ITEM_DIM;
		} else {
			sb_str(&b, TR(M17T_VALID, "Valid"));
			if (d->fix_age_s != M17L_RPOL_UNKNOWN) {
				sb_str(&b, ", ");
				secs_ago(&b, d->fix_age_s);
			}
		}
		break;
	case S_TOKENS: sb_u32(&b, d->tokens, 1); sb_str(&b, " / 20"); break;
	case S_POS_HOUR: sb_u32(&b, d->pos_in_hour, 1); sb_str(&b, " / 120"); break;
	case S_TEL_HOUR: sb_u32(&b, d->tel_in_hour, 1); sb_str(&b, " / 12"); break;
	case S_LAST: sb_str(&b, why_word(d->last_why)); break;
	case S_NEXT_POS:
	case S_NEXT_TEL: {
#if CONFIG_M17LINK_RC23_TX
		bool on = i == S_NEXT_POS ? c->sharing != M17L_SHARE_OFF && c->mode != M17L_RMODE_MANUAL
		                           : c->sharing == M17L_SHARE_DIRECTED && c->devtel;	// DT1: Directed only
#else
		bool on = c->sharing != M17L_SHARE_OFF && (i == S_NEXT_POS ? c->mode != M17L_RMODE_MANUAL : c->devtel);
#endif
		uint32_t s = i == S_NEXT_POS ? d->next_pos_s : d->next_tel_s;
		if (!on) {
			sb_str(&b, TR(M17T_NOT_SCHEDULED, "Not scheduled"));
			it->flags |= UI_ITEM_DIM;
		} else if (s == 0) {
			sb_str(&b, TR(M17T_NOW, "Now"));
		} else {
			sb_mmss(&b, s);
		}
		break;
	}
	case S_WHY: sb_str(&b, hold_word(d->pos_hold)); break;
	case S_RECS:
		sb_u32(&b, d->recs_pos, 1);
		sb_str(&b, TR(M17T_S_POS_SHORT, " pos, "));
		sb_u32(&b, d->recs_tel, 1);
		sb_str(&b, TR(M17T_S_TEL_SHORT, " tel"));
		break;
#if CONFIG_M17LINK_RC23_TX
	case S_LAST_OK: last_ok(&b); break;
	default: {	// what the radio confirmed sent (the allowance is used only then)
		const m17l_rtx_t *x = m17l_apps_rc23_tx(app());
		sb_u32(&b, x->c.sent[M17L_RPOL_POS], 1);
		sb_str(&b, TR(M17T_S_POS_SHORT, " pos, "));
		sb_u32(&b, x->c.sent[M17L_RPOL_TEL], 1);
		sb_str(&b, TR(M17T_S_TEL_SHORT, " tel"));
		break;
	}
#else
	default:
		sb_u32(&b, d->commits_pos + d->commits_tel, 1);	// always 0: the image cannot commit (build check)
		break;
#endif
	}
}

static const char *st_body(void)
{
#if CONFIG_M17LINK_RC23_TX
#if CONFIG_M17LINK_FP21
	return TR(M17T_STATS_BODY_SENT, "Experimental. Sent means this radio transmitted the report, not that any "
		  "station received it. Reports are not encrypted.");
#endif
	return TR(M17T_STATS_BODY_TX, "Experimental. An allowance is used only when the radio reports a packet sent. "
		  "Reports are not encrypted.");
#else
	return TR(M17T_STATS_BODY, "Automatic telemetry transmission is not available in this build. These are the "
		  "decisions the policy would make, and nothing is sent.");
#endif
}

const ui_scr_def_t m17t_stats_screen = {
	.name = "m17t-stats", .flags = SF_LIST, .prefix = TRN(M17T_ROW_STATS, "Reporting statistics"),
	.hint = TRN(HINT_BACK, "Back"), .count = st_count, .item = st_item, .select = read_only, .body = st_body,
};

#if CONFIG_M17LINK_NAV4
// ======================= Now (FP3.1) =======================
// One read-only page with what decides whether the next call or message gets through. Every value is one the radio already
// has: nothing is measured, asked or sent for it. A value that is unknown, or too old to speak for now, says so
enum { N_CHANNEL, N_DEST, N_MODE, N_VOICE, N_TX, N_SIGNAL, N_LAST, N_PEER, N_GPS, N_BAT, N_MSG, N_GW, N_HOST, N_ROLE, N_N };

static uint16_t n_count(void) { (void)refresh(); return N_N; }

static bool gps_text(sbuf_t *b)
{
	ui_position_t p;
	uint8_t pw = ui_svc_gps_power();
	if (own_fresh()) {		// the fix a report from this radio would carry (the Location menu's source)
		sb_str(b, TR(M17N_GPS_OK, "GPS valid"));
		return true;
	}
	if (pw != UI_GPS_POWER_ON) {
		sb_str(b, pw == UI_GPS_POWER_OFF ? TR(M17N_GPS_OFF, "GPS off") : TR(M17N_GPS_NONE, "No GPS"));
		return false;
	}
	if (!ui_svc_position(&p) || !p.fix) {
		sb_str(b, TR(M17N_GPS_WAIT, "No GPS fix"));
		return false;
	}
	sb_str(b, TR(M17N_GPS_OK, "GPS valid"));
	return true;
}

static __attribute__((noinline)) void n_radio(uint16_t i, ui_item_t *it, sbuf_t *b)
{
	const radio_view_t *v = ui_view();
	bool m17 = v->ch.mode == RADIO_MODE_M17;
	switch (i) {
	case N_CHANNEL:
		if (v->vfo || v->ch.name[0] == '\0') {
			sb_freq(b, v->ch.rx_hz);
			sb_str(b, " MHz");
		} else {
			sb_str(b, v->ch.name);
		}
		return;
	case N_DEST:
		if (m17 && v->m17.tx_dst[0] != '\0') {
			sb_str(b, strcmp(v->m17.tx_dst, "ALL") == 0 ? TR(QUICK_VALUE_ALL, "All") : v->m17.tx_dst);
		} else if (v->ch.mode == RADIO_MODE_DMR && v->dmr.target_id != 0) {
			sb_str(b, v->dmr.target_private ? "" : "TG ");
			sb_u32(b, v->dmr.target_id, 1);
		} else {
			sb_str(b, TR(M17N_DEST_CHANNEL, "All on the channel"));
		}
		return;
	case N_MODE:
		if (m17) {
			m17hs_status_t s;
			m17hs_status(&s);
			sb_str(b, "M17");
			if (s.running != M17HS_STANDARD) {
				sb_str(b, ", ");
				sb_str(b, m17hs_mode_word(s.running));
			}
		} else {
			sb_str(b, v->bcast || v->ch.mode == RADIO_MODE_FM ? v->am ? "AM" : "FM" : "DMR");
		}
		return;
	case N_VOICE:
		sb_str(b, m17 ? m17hs_codec_word(m17hs_codec()) : v->ch.mode == RADIO_MODE_DMR ? "AMBE+2" :
			TR(M17N_VOICE_ANALOG, "Analog"));
		return;
	case N_TX: {
		// the reason, the operator's own setting first: it is the one that can be changed here
		ui_m17link_t ml;
		bool have = ui_svc_m17link(&ml) && (ml.tx_valid & UI_M17L_TXV_INHIBIT);
		const char *w = m17link_inhibit_set() ? TR(M17N_TX_BLOCKED, "TX blocked") :
			v->ch.rx_only || v->am || v->bcast ? TR(M17N_TX_RX_CHANNEL, "Receive-only channel") :
			have && ml.tx_inhibit ? TR(M17N_TX_BLOCKED, "TX blocked") : TR(M17N_TX_ALLOWED, "Allowed");
		sb_str(b, w);
		if (m17link_inhibit_set() || v->ch.rx_only || v->am || v->bcast || (have && ml.tx_inhibit))
			it->flags |= UI_ITEM_WARN;
		return;
	}
	case N_SIGNAL: {
		e3m_state_t st = e3m_state(v->rssi_dbm, v->state == RS_RX, v->state == RS_TX, v->rx_sleeping);
		if (st != E3M_QUIET && st != E3M_SIGNAL) {
			sb_str(b, "--");
			it->flags |= UI_ITEM_DIM;
			return;
		}
		sb_chr(b, '~');		// an estimate: the receiver's dBm scale is not calibrated on this radio
		sb_i32(b, v->rssi_dbm);
		sb_str(b, " dBm");
		return;
	}
	default: return;
	}
}

static __attribute__((noinline)) void n_last(ui_item_t *it, sbuf_t *b)
{
	const m17l_lq_t *q = m17l_rf_lq();
	m17l_lq_station_t s;
	if (q == NULL || !m17l_lq_heard(q, 0, &s) || !(s.last.flags & M17L_LQ_F_SRC)) {
		sb_str(b, TR(M17X_H_NONE_YET, "none yet"));
		it->flags |= UI_ITEM_DIM;
		return;
	}
	call_text(s.last.src, b);
	sb_str(b, "  ");
	if (s.last.rssi_last != M17L_LQ_RSSI_NONE) {
		sb_chr(b, '~');
		sb_i32(b, s.last.rssi_last);
		sb_str(b, " dBm  ");
	}
	sb_age(b, t.now_ms - s.heard_ms);
}

#define M17N_PEER_FRESH_S	120u	// this page's max_age_s (SHARED_CONTRACTS C11 names no number): a chosen value, not a measured one
// How the chosen station hears this radio. Only its own fresh report counts: an old one, or one about another station,
// says nothing about the link now
static bool peer_fresh(void)
{
	return t.snap.have_dt1 && !t.snap.dt1_stale && t.snap.rssi_ours && t.snap.dt1.rssi_kind != M17L_DT1_RSSI_NONE &&
	       t.snap.dt1.rssi_dbm != M17L_DT1_RSSI_UNKNOWN &&
	       // the reading's own age as well: a new report may repeat a level measured long before it. An unknown age is no proof
	       t.snap.dt1.rssi_age_s <= M17N_PEER_FRESH_S && t.snap.dt1_rx_age_s <= M17N_PEER_FRESH_S - t.snap.dt1.rssi_age_s;
}

static __attribute__((noinline)) void n_link(uint16_t i, ui_item_t *it, sbuf_t *b)
{
	const m17l_rcfg_t *c = cfg();
	switch (i) {
	case N_PEER:
		if (!peer_fresh()) {
			sb_str(b, TR(M17N_PEER_NONE, "No fresh feedback"));
			it->flags |= UI_ITEM_DIM;
			return;
		}
		r_rssi(R_RSSI_THERE, it, b);
		return;
	case N_MSG: {
		uint8_t n = ui_m17a_unread();
		if (n != 0) {
			sb_u32(b, n, 1);
			sb_str(b, TR(HUB_VALUE_NEW, " new"));
			it->flags |= UI_ITEM_WARN;
			return;
		}
		m17l_apps_t *a = app();
		const m17l_msg_t *m = a != NULL ? m17l_msgr_sent_at(&a->msgr, 0) : NULL;
		if (m != NULL)
			sb_str(b, ui_m17a_msg_status(m));	// the latest one sent: what is known of its delivery
		else
			sb_str(b, TR(M17N_MSG_NONE_NEW, "None new"));
		return;
	}
	case N_GW:
		if (c == NULL || c->gateway == 0) {
			sb_str(b, TR(M17T_NOT_SET, "Not set"));
			it->flags |= UI_ITEM_DIM;
			return;
		}
		(void)m17t_home_gateway(b);
		return;
	case N_HOST: {
		ui_m17link_t ml;
		if (!ui_svc_m17link(&ml))
			unknown(it, b);
		else
			sb_str(b, ml.session ? TR(M17X_C_HOST_ON, "connected") : TR(M17X_H_NO_HOST, "not connected"));
		return;
	}
	default: return;
	}
}

static void n_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[N_N] = { TRN(M17X_H_CHANNEL, "Channel"), TRN(M17N_DEST, "Destination"),
		TRN(M17N_MODE, "Mode"), TRN(M17HF_ROW_CODEC, "PTT voice"), TRN(M17N_TX, "Transmission"),
		TRN(M17N_SIGNAL, "Signal here now"), TRN(M17N_LAST, "Last heard"), TRN(M17N_PEER, "Heard by the peer"),
		TRN(M17N_GPS, "Position fix"), TRN(M17T_D_BAT, "Battery"), TRN(M17X_ROW_MESSAGES, "Messages"),
		TRN(M17R_ROLE_GATEWAY, "Gateway"), TRN(M17N_HOST, "Computer"), TRN(M17R_TITLE_ROLE, "Device role") };
	sbuf_t b;
	if (i >= N_N)
		return;
	label(it, tr(names[i]));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case N_LAST: n_last(it, &b); return;
	case N_GPS:
		if (!gps_text(&b))
			it->flags |= UI_ITEM_DIM;
		return;
	case N_BAT:
		if (ui_st.no_battery) {
			sb_str(&b, "--");
			it->flags |= UI_ITEM_DIM;
			return;
		}
		sb_u32(&b, ui_st.battery_pct, 1);
		sb_chr(&b, '%');
		if (ui_st.low_batt_pct != 0 && ui_st.battery_pct <= ui_st.low_batt_pct)
			it->flags |= UI_ITEM_WARN;
		return;
	case N_ROLE: m17r_role_value(it); return;
	case N_PEER:
	case N_MSG:
	case N_GW:
	case N_HOST: n_link(i, it, &b); return;
	default: n_radio(i, it, &b); return;
	}
}

void m17n_home_row(unsigned i, ui_item_t *it)
{
	static const uint8_t rows[M17N_HOME_ROWS] = { N_TX, N_SIGNAL, N_GPS, N_GW };
	if (i == 0)
		(void)refresh();
#if CONFIG_M17LINK_CPS_GATE
	if (i == 1 && m17w_active()) {	// instead of the signal's row, which the level bar shows too
		label(it, TR(M17W_TITLE, "Computer writing"));
		m17w_value(it);
		return;
	}
#endif
	if (i < M17N_HOME_ROWS)
		n_item(rows[i], it);
}

const ui_scr_def_t m17n_now_screen = {
	.name = "m17n-now", .flags = SF_LIST, .prefix = TRN(M17N_ROW_NOW, "Now"),
	.hint = TRN(HINT_BACK, "Back"), .count = n_count, .item = n_item, .select = read_only,
};

bool m17t_home_gps(sbuf_t *b)
{
	(void)refresh();
	return gps_text(b);
}

// "Connected  4X1ABC": the Gateway the operator chose and its computer link, as its own fresh status report says it (GWS1).
// With no report or an old one: no information, never a guess that it is there or that it is not
bool m17t_home_gateway(sbuf_t *b)
{
	const m17l_rcfg_t *c = cfg();
	if (c == NULL || c->gateway == 0 || !refresh())
		return false;
	m17l_gws1_view_t w = t.snap.have_gws1 && t.snap.peer == c->gateway ?
		m17l_gws1_view(&t.snap.gws1, 0, t.snap.gws1_rx_age_s) : M17L_GWS1_V_STALE;
	sb_str(b, w == M17L_GWS1_V_CONNECTED ? TR(M17T_GWS_CONNECTED, "Connected") :
	       w == M17L_GWS1_V_DEGRADED ? TR(M17T_GWS_DEGRADED, "Degraded") :
	       w == M17L_GWS1_V_DISCONNECTED ? TR(M17T_GWS_DISCONNECTED, "Disconnected") :
	       TR(M17N_GW_NO_INFO, "no information"));
	sb_str(b, "  ");	// the word first: in a right-to-left line it is then beside the row's label
	call_text(c->gateway, b);
	return w == M17L_GWS1_V_CONNECTED;
}
#endif

// ======================= main menu and home =======================
void m17t_hub_value(ui_item_t *it)
{
	if (peer_new()) {
		str_copy(it->value, sizeof it->value, TR(M17T_NEW_REPORT, "New report"));
		it->flags |= UI_ITEM_WARN;
	}
}

uint8_t m17t_home_status(sbuf_t *b, bool empty)
{
	const m17l_rcfg_t *c = cfg();
	uint8_t col = 0;
	if (c == NULL)
		return 0;
#if CONFIG_M17LINK_RC23_TX && CONFIG_M17LINK_KISS
	if (m17link_inhibit_set()) {	// FP2 (F-12): nothing goes out, whatever sharing says
		sb_str(b, empty ? "" : "  ");
#if CONFIG_M17LINK_NAV4
		sb_str(b, TR(M17N_TX_BLOCKED, "TX blocked"));
#else
		sb_str(b, TR(M17L_ROW_INHIBIT, "TX inhibit"));
#endif
		empty = false;
		col = 2;
	}
#endif
	if (c->sharing != M17L_SHARE_OFF) {
		if (!empty)
			sb_str(b, "  ");
		empty = false;
#if CONFIG_M17LINK_RC23_TX
		uint8_t st = tx_state();
		sb_str(b, st == M17L_RTX_CONFIRM ? TR(M17T_HOME_CONFIRM, "Sharing: confirm") :
		       st == M17L_RTX_UNAVAILABLE ? TR(M17T_HOME_UNAVAIL, "Sharing unavailable") :
		       st == M17L_RTX_WAIT_GPS ? TR(M17T_HOME_NO_GPS, "Sharing: no GPS") :
		       c->sharing == M17L_SHARE_BROADCAST ? TR(M17T_HOME_SHARE_ALL, "Sharing to all") :
		       TR(M17T_HOME_SHARE_GW, "Sharing to Gateway"));
#else
		sb_str(b, TR(M17T_HOME_DRY, "Telemetry dry run"));
#endif
		col = col ? col : 1;
	}
	if (peer_new()) {
		if (!empty)
			sb_str(b, "  ");
		sb_str(b, TR(M17T_HOME_NEW, "New peer report"));
		col = 2;
	}
	return col;
}
#endif
