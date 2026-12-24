// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The M17 screen (Phase 25B, overlay 1200, CONFIG_M17LINK_PREVIEW_MENU; docs/phase25b/MENU_STRUCTURE.md): the Hub's
// eighth row in the Preview profile. Everything M17 the operator uses often, one numbered key away:
//
//   Hub 8  M17
//     1 Chats             3 new           Messenger V2 (the conversations)
//     2 M17 mode          Voice 3200      the radio's own M17 voice, toggled in place (Voice + data 1600 the other)
//     3 Quick replies                     the quick reply manager
//     4 Stations heard                    battery, position and status reports
//     5 Link quality                      what this radio measured of each station (only with CONFIG_M17LINK_LINKQ)
//     6 Messages                          the classic lists: inbox, sent, write, settings (# there opens the Chats)
//     7 M17 Apps & Link                   Tools > M17 Apps & Link: host link, link test, health, Remote TX
//     8 Audio Test                        the local audio self-test (Phase 22C, CONFIG_M17LINK_AUDIO_TEST >= 1)
//     9 Device info                       the read-only diagnostics snapshot (Phase 26A, CONFIG_M17LINK_DEVDIAG >= 1)
//       TX inhibit        ON              the radio's TX inhibit setting (FP2, F-12): last, on when nothing may go out
//
// It only opens screens that exist and changes one setting the operator already has (Tools > M17 Apps & Link >
// M17 mode) the same way, from the radio's own keys only. It sends nothing, arms nothing and starts no test. A row
// whose feature is not in the build is not listed (no dead ends). Rows are added in this table only. Phase 27A
// (docs/phase27a/PREVIEW_CONFIGURATION.md) adds the Audio Test and Device info rows: each is listed only when its
// module is linked, and the numbers of the rows below a missing one move up (the numbered list counts built rows).
// Opening either screen transmits nothing: the Audio Test only plays locally and Device info only reads.
#include "config.h"

#if CONFIG_M17LINK_PREVIEW_MENU && CONFIG_M17LINK_APPS && CONFIG_M17LINK_MSG_V2
#include <string.h>
#include "ui/ui_nav.h"
#include "ui/ui_screens.h"
#include "ui/ui_svc.h"
#include "ui/fmt.h"
#include "ui/i18n.h"
#if CONFIG_M17LINK_POSREP
#include "../../m17link_apps/m17l_rf_apps.h"
#endif
#include "m17link/m17link_devdiag_ui.h"
#include "m17link/m17link_role_ui.h"
#include "m17link/m17link_hd_ui.h"
#if CONFIG_M17LINK_KISS
#include "m17link/m17link_rf.h"
#endif

uint8_t ui_m17a_unread(void);			// core/m17link/m17link_ui.c
void m17a_open_quick_replies(void);		// core/m17link/m17link_chats.h
void item_num_set(ui_item_t *it, uint16_t n);	// core/ui/ui_menus.c

#ifndef CONFIG_M17LINK_AUDIO_TEST
#define CONFIG_M17LINK_AUDIO_TEST	0
#endif

// The TX inhibit row (FP2, F-12): RC2.3's transmitting builds. A receive-only build transmits nothing anyway
#define MM_INHIBIT_ROW	(CONFIG_M17LINK_RC23_TX && CONFIG_M17LINK_KISS && !M17LINK_RF_OFF)

enum {
	MM_CHATS, MM_MODE, MM_QUICK, MM_STATIONS, MM_LINKQ, MM_MSGS, MM_APPS, MM_ATEST, MM_DIAG, MM_ROLE, MM_INHIBIT,
#if M17HS_MENU_ROW
	MM_HD,
#endif
#if CONFIG_M17LINK_HD_TX
	MM_APL,
#endif
	MM_N
};

// Whether a row is in this build
static bool mm_built(uint8_t e)
{
#if CONFIG_M17LINK_RC21
	// RC2.1 (overlay 1690, docs/rc2-1/MENU_AUDIT.md): these rows are on the main menu (Messages, Link quality, Device
	// role) or under Diagnostics (Audio Test, Device info); listed here too they were the same screen twice
	if (e == MM_CHATS || e == MM_LINKQ || e == MM_ROLE || e == MM_ATEST || e == MM_DIAG)
		return false;
#endif
#if CONFIG_M17LINK_NAV4
	if (e == MM_STATIONS)
		return false;	// FP3.1: on the Communication menu
#endif
	switch (e) {
	case MM_MODE: return CONFIG_M17LINK_C2_1600 && CONFIG_M17LINK_KISS;
	case MM_LINKQ: return CONFIG_M17LINK_LINKQ;
	case MM_APPS: return CONFIG_M17LINK_KISS;
	case MM_ATEST: return CONFIG_M17LINK_AUDIO_TEST != 0;
	case MM_DIAG: return M17L_DEVDIAG_MENU_ROW;
	case MM_ROLE: return M17R_MENU_ROW;
	case MM_INHIBIT: return MM_INHIBIT_ROW;
#if M17HS_MENU_ROW
	case MM_HD: return true;
#endif
#if CONFIG_M17LINK_HD_TX
	case MM_APL: return true;
#endif
	default: return true;
	}
}

static uint8_t mm_entry(uint16_t i)
{
	for (uint8_t e = 0; e < MM_N; e++)
		if (mm_built(e) && i-- == 0)
			return e;
	return MM_N;
}

static uint16_t mm_count(void)
{
	uint16_t n = 0;
	for (uint8_t e = 0; e < MM_N; e++)
		n = (uint16_t)(n + mm_built(e));
	return n;
}

#if CONFIG_M17LINK_C2_1600 && CONFIG_M17LINK_KISS
// The radio's own M17 voice mode now: true for voice + data 1600 (the same snapshot Tools > M17 Apps & Link reads)
static bool mm_c1600(void)
{
	ui_m17link_t s;
	return ui_svc_m17link(&s) && s.c1600_built && s.c1600_tx;
}
#endif

static void mm_item(uint16_t i, ui_item_t *it)
{
	uint8_t e = mm_entry(i);
	sbuf_t b;
	item_num_set(it, (uint16_t)(i + 1u));
	sb_init(&b, it->value, sizeof it->value);
	switch (e) {
	case MM_CHATS: {
		str_copy(it->label, sizeof it->label, TR(M17A_V2_TITLE_CHATS, "Chats"));
		uint8_t n = ui_m17a_unread();
		if (n) {
			sb_u32(&b, n, 1);
			sb_str(&b, TR(HUB_VALUE_NEW, " new"));
			it->flags |= UI_ITEM_WARN;
		}
		break;
	}
#if CONFIG_M17LINK_C2_1600 && CONFIG_M17LINK_KISS
	case MM_MODE:
		// the mode by what it carries, the words Tools > M17 Apps & Link uses
		str_copy(it->label, sizeof it->label, TR(M17L_ROW_COMM_MODE, "M17 mode"));
#if CONFIG_M17LINK_HD_TX
		if (m17hs_codec() == M17HS_CODEC_IMBE)
			sb_str(&b, m17hs_codec_word(M17HS_CODEC_IMBE));
		else
#endif
		sb_str(&b, mm_c1600() ? TR(M17L_VALUE_VOICE_DATA, "Voice + data 1600") : TR(M17L_VALUE_VOICE, "Voice 3200"));
		break;
#endif
	case MM_QUICK: str_copy(it->label, sizeof it->label, TR(M17A_V2_TITLE_QR, "Quick replies")); break;
	case MM_STATIONS: str_copy(it->label, sizeof it->label, TR(M17A_ROW_STATIONS, "Stations heard")); break;
#if CONFIG_M17LINK_LINKQ
	case MM_LINKQ: str_copy(it->label, sizeof it->label, TR(M17A_ROW_LINKQ, "Link quality")); break;
#endif
	case MM_MSGS: str_copy(it->label, sizeof it->label, TR(M17A_TITLE_MSGS, "Messages")); break;
#if CONFIG_M17LINK_KISS
	case MM_APPS: str_copy(it->label, sizeof it->label, TR(M17L_TITLE_APPS, "M17 Apps & Link")); break;
#endif
#if CONFIG_M17LINK_AUDIO_TEST
	case MM_ATEST: str_copy(it->label, sizeof it->label, TR(M17AT_TITLE, "Audio Test")); break;
#endif
#if M17L_DEVDIAG_MENU_ROW
	case MM_DIAG: str_copy(it->label, sizeof it->label, TR(M17D_TITLE, "Device info")); break;
#endif
#if CONFIG_M17LINK_ROLE
	case MM_ROLE: {	// Experimental: the role in force now, Handheld after every power-up (overlay 1680)
		str_copy(it->label, sizeof it->label, TR(M17R_TITLE_ROLE, "Device role"));
#if CONFIG_M17LINK_NAV4
		m17r_role_value(it);
#else
		m17l_gwstat_t g;
		if (m17r_svc_status(&g))
			sb_str(&b, g.role == M17L_DEVROLE_GATEWAY ? TR(M17R_ROLE_GATEWAY, "Gateway") :
				   g.role == M17L_DEVROLE_PC ? TR(M17R_ROLE_PC, "PC / Terminal") : TR(M17R_ROLE_HANDHELD, "Handheld"));
#endif
		break;
	}
#endif
#if CONFIG_M17LINK_RC23_TX && CONFIG_M17LINK_KISS
	case MM_INHIBIT:	// the setting itself: a receive-only channel has its own notice
		str_copy(it->label, sizeof it->label, TR(M17L_ROW_INHIBIT, "TX inhibit"));
		if (m17link_inhibit_set())
			it->flags |= UI_ITEM_WARN;
		sb_str(&b, m17link_inhibit_set() ? TR(M17L_VALUE_ON, "ON") : TR(M17L_VALUE_OFF, "Off"));
		break;
#endif
#if CONFIG_M17LINK_HD_DATA
	case MM_HD: {
		m17hs_status_t s;
		m17hs_status(&s);
#if CONFIG_M17LINK_HD_TX
		str_copy(it->label, sizeof it->label, TR(M17HF_TITLE, "HD modes"));
		sb_str(&b, m17hs_mode_word(s.want));
#else
		str_copy(it->label, sizeof it->label, TR(M17HS_TITLE, "HD reception"));
		sb_str(&b, s.want == M17HS_STANDARD ? TR(M17L_VALUE_OFF, "Off") : s.want == M17HS_VOICE ? TR(M17HS_SHORT_VOICE, "Voice") :
			   TR(M17HS_SHORT_DATA, "Voice, data"));
#endif
		break;
	}
#endif
#if CONFIG_M17LINK_HD_TX
	case MM_APL: str_copy(it->label, sizeof it->label, TR(M17HF_APL, "DATA ONLY (M17)")); break;
#endif
	default: break;
	}
}

#if CONFIG_M17LINK_RC23_TX && CONFIG_M17LINK_KISS
#if CONFIG_M17LINK_NAV4
void m17p_inhibit_toggle(void);			// also Settings > TX inhibit (m17link_rc21.c)
#else
static
#endif
void m17p_inhibit_toggle(void)
{
	// On by any key; off only from the radio's own (the radio core refuses a host's too, m17link_tx_guard.c)
	bool on = !m17link_inhibit_set();
	if (!m17link_inhibit(on))
		ui_toast(TR(M17L_TOAST_REMOTE_KEYS, "Use the radio's own keys"));
	else
		ui_toast(on ? TR(M17L_TOAST_INHIBIT_ON, "TX inhibit on: no new transmission starts") :
			TR(M17L_TOAST_INHIBIT_OFF, "TX inhibit off"));
	ui_dirty();
}
#endif

static void mm_select(uint16_t i, bool hold)
{
	(void)hold;
	switch (mm_entry(i)) {
	case MM_CHATS: ui_push(SCR_M17A_CHATS, 0); return;
#if CONFIG_M17LINK_C2_1600 && CONFIG_M17LINK_KISS
	case MM_MODE: {
#if CONFIG_M17LINK_TX_GUARD
		// a setting of the radio's own transmissions: only from the radio's own keys, never a host's injected key
		if (!ui_svc_m17link_local())
			return;
#endif
#if CONFIG_M17LINK_HD_TX
		if (m17hs_codec() == M17HS_CODEC_IMBE)
			(void)m17hs_codec_set(M17HS_CODEC_1600);	// the toast below then says Voice 3200
#endif
		bool c1600 = mm_c1600();
		ui_svc_m17link_codec(!c1600);
		ui_toast(c1600 ? TR(M17L_TOAST_MODE_VOICE, "M17 mode: voice 3200") :
			TR(M17L_TOAST_MODE_VOICE_DATA, "M17 mode: voice and data 1600, experimental"));
		return;
	}
#endif
	case MM_QUICK: m17a_open_quick_replies(); return;
	case MM_STATIONS: ui_push(SCR_M17A_STATIONS, 0); return;
#if CONFIG_M17LINK_LINKQ
	case MM_LINKQ: ui_push(SCR_M17A_LINKQ, 0); return;
#endif
	case MM_MSGS: ui_push(SCR_M17A_MSGS, 0); return;
#if CONFIG_M17LINK_KISS
	case MM_APPS: ui_push(SCR_M17LINK, 0); return;
#endif
#if CONFIG_M17LINK_AUDIO_TEST
	// the same screen as Tools > M17 Apps & Link > Audio Test in other profiles; it refuses while a call, PTT or a
	// transmission owns the audio path and never keys the transmitter (docs/phase22c/AUDIO_STATE_MACHINE.md)
	case MM_ATEST: ui_push(SCR_M17A_ATEST, 0); return;
#endif
#if M17L_DEVDIAG_MENU_ROW
	case MM_DIAG: m17l_devdiag_open(); return;	// a fresh read-only snapshot each time (overlay 1400)
#endif
#if CONFIG_M17LINK_ROLE
	case MM_ROLE: m17r_open_role(); return;
#endif
#if CONFIG_M17LINK_RC23_TX && CONFIG_M17LINK_KISS
	case MM_INHIBIT: m17p_inhibit_toggle(); return;
#endif
#if CONFIG_M17LINK_HD_DATA
	case MM_HD: m17hs_open(); return;
#endif
#if CONFIG_M17LINK_HD_TX
	case MM_APL: ui_push(SCR_M17L_APL, 0); return;
#endif
	default: return;
	}
}

// The title is the protocol's name, the same in every language: no translation key. Post-RC1 (CONFIG_M17LINK_POSREP):
// "M17 POS" while position sharing is on, so the operator sees from the menu that the radio may send the position
static const char *mm_title(void)
{
#if CONFIG_M17LINK_POSREP
	const m17l_apps_t *a = m17l_rf_apps();
	if (a != NULL && m17l_apps_posrep_sharing(a))
		return "M17 POS";
#endif
	return "M17";
}

const ui_scr_def_t m17p_menu_screen = {
	.name = "m17p-menu", .flags = SF_LIST | SF_NUMBERED | SF_FIELD, .prefix = TR_NONE,
	.hint = TRN(HINT_BACK, "Back"), .count = mm_count, .item = mm_item, .select = mm_select, .title = mm_title,
};
#endif
