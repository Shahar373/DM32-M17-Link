// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// RC2.1 handheld experience (overlay 1690, CONFIG_M17LINK_RC21, docs/rc2-1/MENU_AUDIT.md). EXPERIMENTAL.
//
// The main menu by task, every row one number key away, nine rows on one DM-32UV screen (no scrolling):
//
//   OK  Menu
//     1 Radio          Zones, Channels, Recent, DMR messages and the M17 screen (mode, quick replies, stations,
//                      the classic message lists, M17 Apps & Link): everything about the radio's channels and modes
//     2 Messages       the Chats (Messenger V2), "N new" while mail is unread
//     3 Contacts
//     4 Location       the GPS pages (status, sky, signal, grid), as Tools > Position opens them
//     5 Link quality   what this radio measured of each station heard, and the delivery of what it sent there
//     6 Device role    Handheld, Gateway, PC / Terminal (overlay 1680); the role in force as the value
//     7 Settings
//     8 Diagnostics    Device info, radio and link counters, Audio Test, M17 Apps & Link, the radio's diagnostics
//     9 Tools          unchanged (scan, position, roaming, APRS, M17 Apps & Link ...): every old key path still opens
//
// Nothing here sends, arms, stores or starts anything: each row opens a screen that already exists, or a read-only
// one of this file. A row whose feature is not in the build is not listed. Back and Back held behave as everywhere
// (one level up; the home).
#include "config.h"
#if CONFIG_M17LINK_RC21
#include <string.h>
#include "ui/ui.h"
#include "ui/font.h"
#include "ui/ui_nav.h"
#include "ui/ui_screens.h"
#include "ui/ui_svc.h"
#include "ui/fmt.h"
#include "ui/i18n.h"
#include "../../m17link_apps/m17l_rf_apps.h"
#include "m17link/m17link_devdiag_ui.h"
#include "m17link/m17link_role_ui.h"
#include "m17link/m17link_gate_ui.h"
#include "m17link/m17link_rc21.h"
#include "m17link/m17link_rc23_ui.h"
#if CONFIG_M17LINK_NAV4
#include "m17link/m17link_rf.h"		// m17link_inhibit_set
void m17p_inhibit_toggle(void);			// core/m17link/m17link_m17menu.c
#endif

uint8_t ui_m17a_unread(void);			// core/m17link/m17link_ui.c
void item_num_set(ui_item_t *it, uint16_t n);	// core/ui/ui_menus.c

static void x_count(sbuf_t *b, uint32_t n) { sb_u32(b, n, 1); }

static void x_new(ui_item_t *it, uint32_t n)
{
	sbuf_t b;
	if (n == 0)
		return;
	sb_init(&b, it->value, sizeof it->value);
	sb_u32(&b, n, 1);
	sb_str(&b, TR(HUB_VALUE_NEW, " new"));
	it->flags |= UI_ITEM_WARN;
}

#if CONFIG_M17LINK_NAV4
// ======================= FP3.1 main menu: four daily rows =======================
// docs/fp31/s3/UX.md. The nine rows above, by how often they are used: talk, messages, location, and the rest under
// Settings. Every screen of the nine-row menu is still reachable, at most one level lower:
//
//   1 Communication  Now (one read-only page: channel, destination, mode, permission to transmit, reception, the peer's
//                    feedback, GPS, battery, messages, Gateway), Channels, Zones, Contacts, Stations heard, Recent, Link
//                    quality, the M17 screen, DMR messages
//   2 Messages       the Chats
//   3 Location       the Location menu
//   4 Settings       the radio's settings, TX inhibit, Device role, Tools, Diagnostics
enum { X4_COMM, X4_MSGS, X4_LOCATION, X4_SYS, X4_N };

uint16_t m17x_hub_count(void) { return X4_N; }

void m17x_hub_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[X4_N] = { TRN(M17N_ROW_COMM, "Communication"), TRN(M17X_ROW_MESSAGES, "Messages"),
		TRN(M17X_ROW_LOCATION, "Location"), TRN(TITLE_SETTINGS, "Settings") };
	if (i >= X4_N)
		return;
	str_copy(it->label, sizeof it->label, tr(names[i]));
	item_num_set(it, (uint16_t)(i + 1u));
	switch (i) {
	case X4_COMM: {
		uint32_t m17 = ui_m17a_unread();	// unread DMR messages live under this row
		x_new(it, ui_st.unread > m17 ? ui_st.unread - m17 : 0);
		if (it->value[0] == '\0' && ui_st.scanning)
			str_copy(it->value, sizeof it->value, TR(HUB_VALUE_SCANNING, "Scanning"));
		break;
	}
	case X4_MSGS: x_new(it, ui_m17a_unread()); break;
	case X4_LOCATION: m17t_hub_value(it); break;
	case X4_SYS:	// the one setting that stops every transmission is named before the row is opened
		if (m17link_inhibit_set()) {
			str_copy(it->value, sizeof it->value, TR(M17N_TX_BLOCKED, "TX blocked"));
			it->flags |= UI_ITEM_WARN;
		}
		break;
	default: break;
	}
}

bool m17x_hub_select(uint16_t i)
{
	static const uint8_t scr[X4_N] = { SCR_M17N_COMM, SCR_M17A_CHATS, SCR_M17T_LOC, SCR_M17N_SYS };
	if (i < X4_N)
		ui_push(scr[i], 0);
	return true;
}

// ----------------------- Communication -----------------------
enum { N_NOW, N_CHANNELS, N_ZONES, N_CONTACTS, N_STATIONS, N_RECENT, N_LINKQ, N_M17, N_DMR, N_N };

static uint16_t n_count(void) { return N_N; }

static void n_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[N_N] = { TRN(M17N_ROW_NOW, "Now"), TRN(TITLE_CHANNELS, "Channels"), TRN(TITLE_ZONES, "Zones"),
		TRN(TITLE_CONTACTS, "Contacts"), TRN(M17A_ROW_STATIONS, "Stations heard"), TRN(TITLE_RECENT, "Recent"),
		TRN(M17A_ROW_LINKQ, "Link quality"), TRN(M17N_ROW_M17, "M17 modes"), TRN(HUB_ROW_DMR_MESSAGES, "DMR messages") };
	sbuf_t b;
	if (i >= N_N)
		return;
	str_copy(it->label, sizeof it->label, tr(names[i]));
	item_num_set(it, (uint16_t)(i + 1u));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case N_CHANNELS:	// the channel in use; a name that does not fit beside the label is left out
		sb_str(&b, TEXT_ALT_OPEN);
		sb_str(&b, ui_view()->vfo ? "VFO" : ui_view()->ch.name);
		sb_str(&b, TEXT_ALT_NEXT TEXT_ALT_CLOSE);
		break;
	case N_ZONES:
		sb_str(&b, TEXT_ALT_OPEN);
		sb_str(&b, ui_view()->zone_name);
		sb_str(&b, TEXT_ALT_NEXT TEXT_ALT_CLOSE);
		break;
	case N_DMR: {
		uint32_t m17 = ui_m17a_unread();
		x_new(it, ui_st.unread > m17 ? ui_st.unread - m17 : 0);
		break;
	}
	default: break;
	}
}

static void n_select(uint16_t i, bool hold)
{
	static const uint8_t scr[N_N] = { SCR_M17N_NOW, SCR_CHANNELS, SCR_ZONES, SCR_CONTACTS, SCR_M17A_STATIONS, SCR_RECENT,
		SCR_M17A_LINKQ, SCR_M17P_MENU, SCR_MESSAGES };
	(void)hold;
	if (i < N_N)
		ui_push(scr[i], 0);
}

const ui_scr_def_t m17n_comm_screen = {
	.name = "m17n-comm", .flags = SF_LIST | SF_NUMBERED | SF_FIELD, .prefix = TRN(M17N_ROW_COMM, "Communication"),
	.hint = TRN(HINT_1_9_OPEN_BACK, "1-9 open  Back"), .count = n_count, .item = n_item, .select = n_select,
};

// ----------------------- Settings -----------------------
enum { Y_RADIO, Y_INHIBIT, Y_ROLE, Y_TOOLS, Y_DIAG,
#if CONFIG_M17LINK_CPS_GATE
       Y_GATE,	// last: the rows above keep their numbers
#endif
       Y_N };

static uint16_t y_count(void) { return Y_N; }

static void y_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[Y_N] = { TRN(M17N_ROW_RADIO_SET, "Radio settings"), TRN(M17L_ROW_INHIBIT, "TX inhibit"),
		TRN(M17R_TITLE_ROLE, "Device role"), TRN(TITLE_TOOLS, "Tools"), TRN(M17N_ROW_DIAG, "Diagnostics and recovery"),
#if CONFIG_M17LINK_CPS_GATE
		TRN(M17W_TITLE, "Computer writing"),
#endif
	};
	if (i >= Y_N)
		return;
	str_copy(it->label, sizeof it->label, tr(names[i]));
	item_num_set(it, (uint16_t)(i + 1u));
	if (i == Y_INHIBIT) {
		bool on = m17link_inhibit_set();
		str_copy(it->value, sizeof it->value, on ? TR(M17L_VALUE_ON, "ON") : TR(M17L_VALUE_OFF, "Off"));
		if (on)
			it->flags |= UI_ITEM_WARN;
	} else if (i == Y_ROLE) {
		m17r_role_value(it);
	}
#if CONFIG_M17LINK_CPS_GATE
	else if (i == Y_GATE) {
		m17w_value(it);
	}
#endif
}

static void y_select(uint16_t i, bool hold)
{
	(void)hold;
	switch (i) {
	case Y_RADIO: ui_push(SCR_SETTINGS, 0); return;
	case Y_INHIBIT: m17p_inhibit_toggle(); return;
	case Y_ROLE: m17r_open_role(); return;
	case Y_TOOLS: ui_push(SCR_TOOLS, 0); return;
	case Y_DIAG: ui_push(SCR_M17X_DIAG, 0); return;
#if CONFIG_M17LINK_CPS_GATE
	case Y_GATE: m17w_open(); return;
#endif
	default: return;
	}
}

const ui_scr_def_t m17n_sys_screen = {
	.name = "m17n-sys", .flags = SF_LIST | SF_NUMBERED | SF_FIELD, .prefix = TRN(TITLE_SETTINGS, "Settings"),
	.hint = TRN(HINT_BACK, "Back"), .count = y_count, .item = y_item, .select = y_select,
};
#else
// ======================= main menu =======================
enum { X_RADIO, X_MSGS, X_CONTACTS, X_LOCATION, X_LINKQ, X_ROLE, X_SETTINGS, X_DIAG, X_TOOLS, X_N };

uint16_t m17x_hub_count(void) { return X_N; }

void m17x_hub_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[X_N] = { TRN(M17X_ROW_RADIO, "Radio"), TRN(M17X_ROW_MESSAGES, "Messages"),
		TRN(TITLE_CONTACTS, "Contacts"), TRN(M17X_ROW_LOCATION, "Location"), TRN(M17A_ROW_LINKQ, "Link quality"),
		TRN(M17R_TITLE_ROLE, "Device role"), TRN(TITLE_SETTINGS, "Settings"), TRN(TITLE_DIAGNOSTICS, "Diagnostics"),
		TRN(TITLE_TOOLS, "Tools") };
	if (i >= X_N)
		return;
	str_copy(it->label, sizeof it->label, tr(names[i]));
	item_num_set(it, (uint16_t)(i + 1u));
	switch (i) {
	case X_RADIO: {
		// the unread DMR or APRS messages, which live under Radio; the M17 ones are counted on Messages
		uint32_t m17 = ui_m17a_unread();
		x_new(it, ui_st.unread > m17 ? ui_st.unread - m17 : 0);
		if (it->value[0] == '\0' && ui_st.scanning)
			str_copy(it->value, sizeof it->value, TR(HUB_VALUE_SCANNING, "Scanning"));
		break;
	}
	case X_MSGS: x_new(it, ui_m17a_unread()); break;
#if CONFIG_M17LINK_RC23
	case X_LOCATION: m17t_hub_value(it); break;	// RC2.3: a peer report not yet shown (overlay 1696)
#endif
	case X_ROLE: {
#if CONFIG_M17LINK_NAV4
		m17r_role_value(it);
#else
		m17l_gwstat_t g;
		if (m17r_svc_status(&g))
			str_copy(it->value, sizeof it->value, g.role == M17L_DEVROLE_GATEWAY ? TR(M17R_ROLE_GATEWAY, "Gateway") :
				 g.role == M17L_DEVROLE_PC ? TR(M17R_ROLE_PC, "PC / Terminal") : TR(M17R_ROLE_HANDHELD, "Handheld"));
#endif
		break;
	}
	default: break;
	}
}

// false: the menu itself opens the row (Location: the GPS pages, as Tools > Position, whose page ids it owns)
bool m17x_hub_select(uint16_t i)
{
	switch (i) {
	case X_RADIO: ui_push(SCR_M17X_RADIO, 0); return true;
	case X_MSGS: ui_push(SCR_M17A_CHATS, 0); return true;
	case X_CONTACTS: ui_push(SCR_CONTACTS, 0); return true;
#if CONFIG_M17LINK_RC23
	case X_LOCATION: ui_push(SCR_M17T_LOC, 0); return true;	// RC2.3: the Location menu by task (overlay 1696)
#endif
	case X_LINKQ: ui_push(SCR_M17A_LINKQ, 0); return true;
	case X_ROLE: m17r_open_role(); return true;
	case X_SETTINGS: ui_push(SCR_SETTINGS, 0); return true;
	case X_DIAG: ui_push(SCR_M17X_DIAG, 0); return true;
	case X_TOOLS: ui_push(SCR_TOOLS, 0); return true;
	default: return false;
	}
}

// ======================= Radio =======================
enum { R_ZONES, R_CHANNELS, R_RECENT, R_DMR_MSGS, R_M17, R_N };

static bool r_built(uint8_t e) { return e != R_CHANNELS || CONFIG_CHANNEL_LIST; }

static uint8_t r_entry(uint16_t i)
{
	for (uint8_t e = 0; e < R_N; e++)
		if (r_built(e) && i-- == 0)
			return e;
	return R_N;
}

static uint16_t r_count(void)
{
	uint16_t n = 0;
	for (uint8_t e = 0; e < R_N; e++)
		n = (uint16_t)(n + r_built(e));
	return n;
}

static void r_item(uint16_t i, ui_item_t *it)
{
	uint8_t e = r_entry(i);
	sbuf_t b;
	item_num_set(it, (uint16_t)(i + 1u));
	sb_init(&b, it->value, sizeof it->value);
	switch (e) {
	case R_ZONES:
		str_copy(it->label, sizeof it->label, TR(TITLE_ZONES, "Zones"));
		sb_str(&b, TEXT_ALT_OPEN);
		sb_str(&b, ui_view()->vfo ? "VFO" : ui_view()->zone_name);
		sb_str(&b, TEXT_ALT_NEXT TEXT_ALT_CLOSE);
		break;
	case R_CHANNELS: str_copy(it->label, sizeof it->label, TR(TITLE_CHANNELS, "Channels")); break;
	case R_RECENT: str_copy(it->label, sizeof it->label, TR(TITLE_RECENT, "Recent")); break;
	case R_DMR_MSGS: {
#if CONFIG_APRS
		str_copy(it->label, sizeof it->label, TR(TITLE_MESSAGES, "Messages"));
#else
		str_copy(it->label, sizeof it->label, TR(HUB_ROW_DMR_MESSAGES, "DMR messages"));
#endif
		uint32_t m17 = ui_m17a_unread();
		x_new(it, ui_st.unread > m17 ? ui_st.unread - m17 : 0);
		break;
	}
	case R_M17:
		str_copy(it->label, sizeof it->label, "M17");	// the protocol's name, untranslated (as the Preview menu)
		break;
	default: break;
	}
}

static void r_select(uint16_t i, bool hold)
{
	(void)hold;
	switch (r_entry(i)) {
	case R_ZONES: ui_push(SCR_ZONES, 0); return;
	case R_CHANNELS: ui_push(SCR_CHANNELS, 0); return;
	case R_RECENT: ui_push(SCR_RECENT, 0); return;
	case R_DMR_MSGS: ui_push(SCR_MESSAGES, 0); return;
	case R_M17: ui_push(SCR_M17P_MENU, 0); return;
	default: return;
	}
}

const ui_scr_def_t m17x_radio_screen = {
	.name = "m17x-radio", .flags = SF_LIST | SF_NUMBERED | SF_FIELD, .prefix = TRN(M17X_ROW_RADIO, "Radio"),
	.hint = TRN(HINT_BACK, "Back"), .count = r_count, .item = r_item, .select = r_select,
};

#endif

// ======================= Diagnostics =======================
// Kept apart from the everyday rows: each opens a read-only screen (the Audio Test plays locally and never transmits)
enum { D_INFO, D_COUNTERS, D_ATEST, D_APPS, D_RADIO, D_N };

static bool d_built(uint8_t e)
{
	switch (e) {
	case D_INFO: return M17L_DEVDIAG_MENU_ROW;
	case D_ATEST: return CONFIG_M17LINK_AUDIO_TEST != 0;
	case D_APPS: return CONFIG_M17LINK_KISS;
	case D_RADIO: return CONFIG_DIAG;
	default: return true;
	}
}

static uint8_t d_entry(uint16_t i)
{
	for (uint8_t e = 0; e < D_N; e++)
		if (d_built(e) && i-- == 0)
			return e;
	return D_N;
}

static uint16_t d_count(void)
{
	uint16_t n = 0;
	for (uint8_t e = 0; e < D_N; e++)
		n = (uint16_t)(n + d_built(e));
	return n;
}

static void d_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[D_N] = { TRN(M17D_TITLE, "Device info"), TRN(M17X_ROW_COUNTERS, "Radio and link counters"),
		TRN(M17AT_TITLE, "Audio Test"), TRN(M17L_TITLE_APPS, "M17 Apps & Link"), TRN(M17X_ROW_RADIO_DIAG, "Radio diagnostics") };
	uint8_t e = d_entry(i);
	if (e >= D_N)
		return;
	item_num_set(it, (uint16_t)(i + 1u));
	str_copy(it->label, sizeof it->label, tr(names[e]));
}

static void d_select(uint16_t i, bool hold)
{
	(void)hold;
	switch (d_entry(i)) {
#if M17L_DEVDIAG_MENU_ROW
	case D_INFO: m17l_devdiag_open(); return;
#endif
	case D_COUNTERS: ui_push(SCR_M17X_COUNTERS, 0); return;
#if CONFIG_M17LINK_AUDIO_TEST
	case D_ATEST: ui_push(SCR_M17A_ATEST, 0); return;
#endif
#if CONFIG_M17LINK_KISS
	case D_APPS: ui_push(SCR_M17LINK, 0); return;
#endif
	case D_RADIO: ui_push(SCR_DIAG, 0); return;
	default: return;
	}
}

const ui_scr_def_t m17x_diag_screen = {
	.name = "m17x-diag", .flags = SF_LIST | SF_NUMBERED | SF_FIELD, .prefix = TRN(TITLE_DIAGNOSTICS, "Diagnostics"),
	.hint = TRN(HINT_BACK, "Back"), .count = d_count, .item = d_item, .select = d_select,
};

// ======================= Radio and link counters =======================
// Counts since power-on that the radio already keeps, one per row (Up/Down scrolls): nothing new is measured and
// nothing runs in the background. A count this build or moment cannot give says UNKNOWN
enum { C_HOST, C_HOST_RX, C_HOST_PKTS, C_HOST_TX, C_HOST_REFUSED, C_HOST_DROPS, C_M17_TX, C_M17_PKTS, C_M17_NOCALL,
       C_MSG_IN, C_MSG_DUP, C_MSG_OUT, C_MSG_REFUSED, C_RETRIES, C_ACK_IN, C_ACK_OUT, C_UNKNOWN, C_QDROPS, C_NOT_MEASURED,
       C_N };

static uint16_t c_count(void) { return C_N; }

static void c_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t labels[C_N] = {
		TRN(M17X_C_HOST, "Host link"), TRN(M17X_C_HOST_RX, "Host RX frames"), TRN(M17X_C_HOST_PKTS, "Host RX packets"),
		TRN(M17X_C_HOST_TX, "Host TX sent"), TRN(M17X_C_HOST_REFUSED, "Host TX refused"),
		TRN(M17X_C_HOST_DROPS, "Host frames dropped"), TRN(M17X_C_M17_TX, "M17 transmissions"),
		TRN(M17X_C_M17_PKTS, "M17 packets in"), TRN(M17X_C_NOCALL, "Without a callsign"),
		TRN(M17X_C_MSG_IN, "Messages in"), TRN(M17X_C_DUPS, "Duplicates ignored"), TRN(M17X_C_MSG_OUT, "Packets sent"),
		TRN(M17X_C_REFUSED, "Packets refused"), TRN(M17X_C_RETRIES, "Retries"), TRN(M17X_C_ACK_IN, "Receipts in"),
		TRN(M17X_C_ACK_OUT, "Receipts out"), TRN(M17X_C_UNKNOWN_DELIVERY, "Delivery unknown"),
		TRN(M17X_C_QUEUE_DROPS, "Receive queue drops"), TRN(M17X_C_NOT_MEASURED, "SNR, BER") };
	sbuf_t b;
	if (i >= C_N)
		return;
	str_copy(it->label, sizeof it->label, tr(labels[i]));
	sb_init(&b, it->value, sizeof it->value);
	const char *unk = TR(M17X_UNKNOWN, "UNKNOWN");
	bool have = false;
	uint32_t v = 0;
#if CONFIG_M17LINK_KISS
	ui_m17link_t ml;
	memset(&ml, 0, sizeof ml);
	bool host = ui_svc_m17link(&ml);
	if (i == C_HOST) {
		sb_str(&b, !host ? unk : ml.session ? TR(M17X_C_HOST_ON, "connected") : TR(M17X_C_HOST_OFF, "no host (30 s)"));
		return;
	}
	if (host && i >= C_HOST_RX && i <= C_HOST_DROPS) {
		have = true;
		v = i == C_HOST_RX ? ml.rx_frames : i == C_HOST_PKTS ? ml.rx_packets : i == C_HOST_TX ? ml.tx_sent :
			i == C_HOST_REFUSED ? ml.tx_refused : ml.drops;
	}
#endif
#if CONFIG_M17LINK_APPS
	const m17l_lq_t *q = m17l_rf_lq();
	if (q != NULL && i >= C_M17_TX && i <= C_M17_NOCALL) {
		have = true;
		v = i == C_M17_TX ? q->transmissions : i == C_M17_PKTS ? q->packets : q->unattributed;
	}
	const m17l_apps_t *a = m17l_rf_apps();
	if (a != NULL) {
		const m17l_msgr_counts_t *c = &a->msgr.c;
		switch (i) {
		case C_MSG_IN: have = true, v = c->rx_sms + c->rx_vd; break;
		case C_MSG_DUP: have = true, v = c->rx_dup; break;
		case C_MSG_OUT: have = true, v = c->tx_packets; break;
		case C_MSG_REFUSED: have = true, v = c->tx_refused; break;
#if M17L_RELIABLE
		case C_RETRIES: have = true, v = a->msgr.rel.retries; break;
		case C_ACK_IN: have = true, v = a->msgr.rel.acks_rx; break;
		case C_ACK_OUT: have = true, v = a->msgr.rel.acks_tx; break;
		case C_UNKNOWN: have = true, v = a->msgr.rel.unknown; break;
#endif
		case C_QDROPS: have = true, v = a->c.pkts_dropped + a->c.slots_dropped; break;
		default: break;
		}
	}
#endif
	if (i == C_NOT_MEASURED) {
		sb_str(&b, TR(M17X_C_NOT_ON_RADIO, "not measured on this radio"));
		it->flags |= UI_ITEM_DIM;
	} else if (have) {
		x_count(&b, v);
	} else {
		sb_str(&b, unk);
		it->flags |= UI_ITEM_DIM;
	}
}

static void c_select(uint16_t i, bool hold) { (void)i; (void)hold; }	// read only

const ui_scr_def_t m17x_counters_screen = {
	.name = "m17x-counters", .flags = SF_LIST, .prefix = TRN(M17X_ROW_COUNTERS, "Radio and link counters"),
	.hint = TRN(HINT_BACK, "Back"), .count = c_count, .item = c_item, .select = c_select,
};
#endif
