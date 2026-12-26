// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The HD screens (m17link_hd_ui.h): reception only in the FP3 laboratory, and with CONFIG_M17LINK_HD_TX the modes, the
// codec of the PTT and the operator's own HD DATA reports. A mode, a codec and a report are changed or sent only from the
// radio's own keys. Texts of the second kind have M17HF_ keys: the laboratory image is built without them
#include "config.h"

#if CONFIG_M17LINK_HD_DATA	// the whole file
#include <string.h>
#include "ui/ui.h"
#include "ui/ui_screens.h"
#include "ui/ui_nav.h"
#include "ui/i18n.h"
#include "ui/fmt.h"
#include "m17link/m17link_hd_ui.h"
#if CONFIG_M17LINK_HD_TX
#include "ui/ui_svc.h"
#include "m17hd/m17hd_link.h"
#include "../../m17link_apps/m17l_rf_apps.h"
#include "../../m17link_apps/m17l_vd.h"
#endif

const char *m17hs_mode_word(uint8_t mode)
{
	switch (mode) {
#if CONFIG_M17LINK_HD_TX
	case M17HS_VOICE: return TR(M17HF_LIVE, "HD LIVE");
	case M17HS_DATA: return TR(M17HF_DATA, "HD DATA");
#else
	case M17HS_VOICE: return TR(M17HS_MODE_VOICE, "M17 + HD voice");
	case M17HS_DATA: return TR(M17HS_MODE_DATA, "M17 + HD + data");
#endif
	default: return TR(M17HS_MODE_STD, "Standard M17");
	}
}

#if CONFIG_M17LINK_HD_TX
const char *m17hs_codec_word(uint8_t codec)
{
	switch (codec) {
	case M17HS_CODEC_IMBE: return TR(M17HF_C_IMBE, "HD IMBE 4400");
	case M17HS_CODEC_1600: return TR(M17HF_C_1600, "Codec2 1600+data");
	default: return TR(M17HF_C_3200, "Codec2 3200");
	}
}

// ---------------------------------------------------------------------------------------------- the mode and its actions
enum { HM_CODEC = M17HS_MODES, HM_RCPT, HM_POS, HM_TEL, HM_CANCEL, HM_STATUS, HM_SELF, HM_N };
static uint8_t hm_sure;			// the report whose second press sends it

static bool hm_sending(const m17hs_status_t *s) { return s->link == M17HD_LINK_WAITING || s->link == M17HD_LINK_ON_AIR; }
#if CONFIG_M17LINK_NAV4 && !CONFIG_M17LINK_HD_SELF
static uint16_t hm_count(void) { return HM_SELF; }	// FP3.1: the last row is not listed where the self-test is not built
#else
static uint16_t hm_count(void) { return HM_N; }
#endif

static void hm_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t labels[HM_N - M17HS_MODES] = {
		TRN(M17HF_ROW_CODEC, "PTT voice"), TRN(M17HF_ROW_RCPT, "Send HD receipts"),
		TRN(M17HF_ROW_POS, "Send my position"), TRN(M17HF_ROW_TEL, "Send telemetry"),
		TRN(M17HF_ROW_CANCEL, "Stop sending"), TRN(M17HS_ROW_STATUS, "HD status"), TRN(M17HS_ROW_SELF, "HD self-test"),
	};
	m17hs_status_t s;

	if (i >= HM_N)
		return;
	m17hs_status(&s);
	if (i >= M17HS_MODES) {
		str_copy(it->label, sizeof it->label, tr(labels[i - M17HS_MODES]));
		if (i == HM_CODEC)
			str_copy(it->value, sizeof it->value, m17hs_codec_word(m17hs_codec()));
		else if (i == HM_RCPT)
			str_copy(it->value, sizeof it->value, m17hs_receipts() ? TR(M17L_VALUE_ON, "ON") : TR(M17L_VALUE_OFF, "Off"));
		else if (((i == HM_POS || i == HM_TEL) && (s.running != M17HS_DATA || hm_sending(&s))) || (i == HM_CANCEL && !hm_sending(&s)))
			it->flags |= UI_ITEM_DIM;
		return;
	}
	str_copy(it->label, sizeof it->label, m17hs_mode_word((uint8_t)i));
	if (s.want == i)
		str_copy(it->value, sizeof it->value, TR(M17R_SELECTED, "Selected"));
}

static void hm_report(uint16_t row)
{
	static char t[64];		// the toast keeps the pointer
	uint8_t kind = row == HM_POS ? 2 : 3;
	bool ask = hm_sure != row;
	uint64_t to;
	uint8_t r = m17hs_send(kind, ask, &to);

	hm_sure = 0;
	switch (r) {
	case M17L_HD_REPORT_OK: {
		char call[12];
		sbuf_t b;

		m17l_addr_text(to, call);
		sb_init(&b, t, sizeof t);
		sb_str(&b, ask ? TR(M17HF_ASK, "Select again to send to ") : TR(M17HF_SENDING, "Sending to "));
		sb_str(&b, call);
		if (ask)
			hm_sure = (uint8_t)row;
		ui_toast(t);
		break;
	}
	case M17L_HD_REPORT_NO_STATION: ui_toast(TR(M17HF_NO_STATION, "Choose one station first: Location > Gateway")); break;
	case M17L_HD_REPORT_NO_DATA: ui_toast(TR(M17HF_NO_FIX, "No GPS position now")); break;
	case M17L_HD_REPORT_MODE: ui_toast(TR(M17HF_NEED_DATA, "Choose HD DATA first")); break;
	case M17L_HD_REPORT_INHIBIT: ui_toast(TR(M17HF_INHIBIT, "TX inhibit is on")); break;
	default: ui_toast(TR(M17HF_BUSY, "Not now: something is being sent")); break;
	}
}

static void hm_select(uint16_t i, bool hold)
{
	m17hs_status_t s;

	(void)hold;
	if (i == HM_STATUS || i == HM_SELF) {
		ui_push(i == HM_STATUS ? SCR_M17L_HDSTAT : SCR_M17L_HDSELF, 0);
		return;
	}
	if (i >= HM_N || !ui_svc_m17link_local())	// what the radio sends, and when: never by a computer's key
		return;
	m17hs_status(&s);
	if (i != hm_sure)
		hm_sure = 0;
	if (i == HM_CODEC) {
		uint8_t c = (uint8_t)((m17hs_codec() + 1u) % M17HS_CODECS);

		if (!m17hs_codec_set(c)) {
			c = M17HS_CODEC_3200;
			(void)m17hs_codec_set(c);
		}
		ui_toast(m17hs_codec_word(c));
	} else if (i == HM_RCPT) {
		m17hs_receipts_set(!m17hs_receipts());
	} else if (i == HM_CANCEL) {
		if (hm_sending(&s))
			m17hs_send_cancel();
	} else if (i == HM_POS || i == HM_TEL) {
		hm_report(i);
	} else if (s.want != i) {
		m17hs_set((uint8_t)i);
		ui_toast(i == M17HS_STANDARD ? TR(M17HF_TOAST_STD, "Standard M17: voice and messages") :
			 i == M17HS_VOICE ? TR(M17HF_TOAST_LIVE, "HD LIVE: PTT sends HD voice") :
			 TR(M17HF_TOAST_DATA, "HD DATA: confirmed HD messages"));
	}
	ui_dirty();
}

static const char *hm_body(void)
{
	return TR(M17HF_BODY, "Experimental, FP3 radios only. Standard M17 is always received, and is the mode after every restart.");
}

const ui_scr_def_t m17hs_mode_screen = {
	.name = "m17hs-mode", .flags = SF_LIST, .prefix = TRN(M17HF_TITLE, "HD modes"),
	.hint = TRN(HINT_OK_CHOOSE_BACK_CANCELS, "OK choose  Back cancel"),
	.count = hm_count, .item = hm_item, .select = hm_select, .body = hm_body,
};

// ------------------------------------------------------------------------------------------------ DATA ONLY (M17)
static m17hs_apl_t ha;

static uint16_t ha_count(void)
{
	m17hs_apl(&ha);
	return 6;
}

static void ha_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t labels[6] = {
		TRN(M17HS_R_OBJECT, "Coming in"), TRN(M17HS_R_OBJECTS, "Received"), TRN(M17HF_A_ACKS, "Answers sent"),
		TRN(M17HS_R_ANSWERS, "Answers not sent"), TRN(M17HF_A_PACKETS, "Packets heard"), TRN(M17HF_A_OTHERS, "For others"),
	};
	const uint32_t v[6] = { 0, ha.messages, ha.acks, ha.receipts_off, ha.packets, ha.not_for_us };
	sbuf_t b;

	if (i >= 6)
		return;
	str_copy(it->label, sizeof it->label, tr(labels[i]));
	sb_init(&b, it->value, sizeof it->value);
	if (i != 0) {
		sb_u32(&b, v[i], 1);
	} else if (ha.of == 0) {
		sb_str(&b, TR(M17HS_NOTHING, "Nothing"));
		it->flags |= UI_ITEM_DIM;
	} else {
		sb_u32(&b, ha.have, 1);
		sb_chr(&b, '/');
		sb_u32(&b, ha.of, 1);
	}
}

static const char *ha_body(void)
{
	return TR(M17HF_A_BODY, "The older transfer over standard M17, not HD DATA. This radio receives short texts and answers if receipts are on. Sending is from a computer.");
}

const ui_scr_def_t m17hs_apl_screen = {
	.name = "m17hs-apl", .flags = SF_LIST, .prefix = TRN(M17HF_APL, "DATA ONLY (M17)"),
	.hint = TRN(HINT_BACK, "Back"), .count = ha_count, .item = ha_item, .body = ha_body,
};
#else
// ------------------------------------------------------------------------------------------------- what is received
enum { HM_STATUS = M17HS_MODES, HM_SELF, HM_N };

static uint16_t hm_count(void) { return HM_N; }

static void hm_item(uint16_t i, ui_item_t *it)
{
	m17hs_status_t s;

	if (i >= HM_N)
		return;
	if (i == HM_STATUS || i == HM_SELF) {
		str_copy(it->label, sizeof it->label, i == HM_STATUS ? TR(M17HS_ROW_STATUS, "HD status") : TR(M17HS_ROW_SELF, "HD self-test"));
		return;
	}
	m17hs_status(&s);
	str_copy(it->label, sizeof it->label, m17hs_mode_word((uint8_t)i));
	if (s.want == i)
		str_copy(it->value, sizeof it->value, TR(M17R_SELECTED, "Selected"));
}

static void hm_select(uint16_t i, bool hold)
{
	m17hs_status_t s;

	(void)hold;
	if (i == HM_STATUS || i == HM_SELF) {
		ui_push(i == HM_STATUS ? SCR_M17L_HDSTAT : SCR_M17L_HDSELF, 0);
		return;
	}
	m17hs_status(&s);
	if (i >= HM_N || s.want == i)
		return;
	m17hs_set((uint8_t)i);
	ui_toast(i == M17HS_STANDARD ? TR(M17HS_TOAST_STD, "Receiving standard M17 only") :
		 i == M17HS_VOICE ? TR(M17HS_TOAST_VOICE, "Receiving M17 and HD voice") :
		 TR(M17HS_TOAST_DATA, "Receiving M17, HD voice and HD data"));
	ui_dirty();
}

static const char *hm_body(void)
{
	return TR(M17HS_BODY, "Laboratory. Reception only: this firmware cannot transmit. Standard M17 is always received, and is the only mode after a restart.");
}

const ui_scr_def_t m17hs_mode_screen = {
	.name = "m17hs-mode", .flags = SF_LIST, .prefix = TRN(M17HS_TITLE, "HD reception"),
	.hint = TRN(HINT_OK_CHOOSE_BACK_CANCELS, "OK choose  Back cancel"),
	.count = hm_count, .item = hm_item, .select = hm_select, .body = hm_body,
};

#endif

// ----------------------------------------------------------------------------------------------------------- status
enum {
	HS_NOW, HS_TX, HS_OBJECT, HS_OBJECTS, HS_BAD, HS_ANSWERS, HS_CALLS, HS_PC,
#if CONFIG_M17LINK_HD_TX
	HS_OWN, HS_ANSWERED, HS_ENC, HS_LATE,
#endif
	HS_N
};
static m17hs_status_t hs;

static uint16_t hs_count(void)
{
	m17hs_status(&hs);
	return HS_N;
}

static void hs_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t labels[HS_N] = {
		TRN(M17HS_R_NOW, "Receiving"), TRN(M17HS_R_TX, "Transmit"), TRN(M17HS_R_OBJECT, "Coming in"),
		TRN(M17HS_R_OBJECTS, "Received"), TRN(M17HS_R_BAD, "Not accepted"), TRN(M17HS_R_ANSWERS, "Answers not sent"),
		TRN(M17HS_R_CALLS, "HD calls heard"), TRN(M17HS_R_PC, "Computer"),
#if CONFIG_M17LINK_HD_TX
		TRN(M17HF_S_OWN, "My transfer"), TRN(M17HF_A_ACKS, "Answers sent"), TRN(M17HF_S_ENC, "Voice encoder"),
		TRN(M17HF_S_LATE, "Voice late"),
#endif
	};
	sbuf_t b;

	if (i >= HS_N)
		return;
	str_copy(it->label, sizeof it->label, tr(labels[i]));
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case HS_NOW:
		if (!hs.session) {
			sb_str(&b, TR(M17HS_NO_CHANNEL, "No M17 channel"));
			it->flags |= UI_ITEM_DIM;
		} else if (hs.no_memory) {
			sb_str(&b, TR(M17HS_NO_MEMORY, "Data: memory in use"));
			it->flags |= UI_ITEM_WARN;
		} else {
			sb_str(&b, m17hs_mode_word(hs.running));
		}
		break;
#if CONFIG_M17LINK_HD_TX
	case HS_TX:
		sb_str(&b, hs.inhibit ? TR(M17HF_INHIBITED, "Inhibited") : m17hs_codec_word(m17hs_codec()));
		if (hs.inhibit)
			it->flags |= UI_ITEM_WARN;
		break;
	case HS_OWN: {
		static const tr_id_t w[] = {
			TRN(M17HS_NOTHING, "Nothing"), TRN(M17HF_L_WAIT, "Waits for channel"), TRN(M17HF_L_AIR, "Sending"),
			TRN(M17HF_L_DELIVERED, "Delivered"), TRN(M17HF_L_UNKNOWN, "Not confirmed"), TRN(M17HF_L_REJECTED, "Refused there"),
			TRN(M17HF_L_NOT_SENT, "Not sent"), TRN(M17HF_L_CUT, "Incomplete"),
		};
		sb_str(&b, tr(w[hs.link & 7u]));
		if (hs.link == M17HD_LINK_ON_AIR || hs.link == M17HD_LINK_INTERRUPTED) {
			sb_chr(&b, ' ');
			sb_u32(&b, hs.link_have, 1);
			sb_chr(&b, '/');
			sb_u32(&b, hs.link_of, 1);
		}
		break;
	}
	case HS_ANSWERED: sb_u32(&b, hs.answers, 1); break;
	case HS_ENC:
		sb_u32(&b, hs.enc_us / 1000u, 1);
		sb_chr(&b, '.');
		sb_u32(&b, hs.enc_us / 100u % 10u, 1);
		sb_str(&b, " ms");
		break;
	case HS_LATE:
		sb_u32(&b, hs.late, 1);
		if (hs.late != 0)
			it->flags |= UI_ITEM_WARN;
		break;
#else
	case HS_TX: sb_str(&b, TR(M17HS_LOCKED, "Locked")); break;
#endif
	case HS_OBJECT:
		if (hs.of == 0) {
			sb_str(&b, TR(M17HS_NOTHING, "Nothing"));
			it->flags |= UI_ITEM_DIM;
		} else {
			sb_u32(&b, hs.have, 1);
			sb_chr(&b, '/');
			sb_u32(&b, hs.of, 1);
		}
		break;
	case HS_OBJECTS: sb_u32(&b, hs.objects, 1); break;
	case HS_BAD:
		sb_u32(&b, hs.damaged + hs.refused, 1);
		if (hs.damaged + hs.refused != 0)
			it->flags |= UI_ITEM_WARN;
		break;
	case HS_ANSWERS: sb_u32(&b, hs.withheld, 1); break;
	case HS_CALLS: sb_u32(&b, hs.calls, 1); break;
	case HS_PC: sb_str(&b, hs.raw ? TR(M17HS_PC_ON, "Takes raw frames") : TR(M17HS_PC_OFF, "Not listening")); break;
	}
}

static const char *hs_body(void)
{
#if CONFIG_M17LINK_HD_TX
	return TR(M17HF_STATUS_BODY, "Delivered means the other station confirmed the whole message. Answers go out only with Send HD receipts on.");
#else
	return TR(M17HS_STATUS_BODY, "This radio never answers, so a sender cannot know that its message arrived.");
#endif
}

const ui_scr_def_t m17hs_status_screen = {
	.name = "m17hs-status", .flags = SF_LIST, .prefix = TRN(M17HS_ROW_STATUS, "HD status"),
	.hint = TRN(HINT_BACK, "Back"), .count = hs_count, .item = hs_item, .body = hs_body,
};

// -------------------------------------------------------------------------------------------------------- self-test
enum { HT_START, HT_ENC, HT_DEC, HT_VOICE, HT_DATA, HT_N };
static m17hs_self_t ht;

static uint16_t ht_count(void)
{
	m17hs_self(&ht);
	return HT_N;
}

static void ht_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t labels[HT_N] = {
		TRN(M17HS_T_START, "Start"), TRN(M17HS_T_ENC, "Encoder"), TRN(M17HS_T_DEC, "Decoder"),
		TRN(M17HS_T_VOICE, "Voice frames"), TRN(M17HS_T_DATA, "Data and repeat"),
	};
	sbuf_t b;

	if (i >= HT_N)
		return;
	str_copy(it->label, sizeof it->label, tr(labels[i]));
	sb_init(&b, it->value, sizeof it->value);
	if (i == HT_START) {
		if (ht.running) {
			sb_u32(&b, ht.percent, 1);
			sb_chr(&b, '%');
		}
		return;
	}
	if (!ht.done) {
		sb_chr(&b, '-');
		it->flags |= UI_ITEM_DIM;
		return;
	}
	if (!(ht.pass & (1u << (i - HT_ENC)))) {
		sb_str(&b, TR(M17HS_T_WRONG, "WRONG"));
		it->flags |= UI_ITEM_WARN;
		return;
	}
	uint32_t us = ht.us[i - HT_ENC];

	sb_str(&b, TR(M17HS_T_RIGHT, "OK"));
	sb_chr(&b, ' ');
	sb_u32(&b, us / 1000u, 1);
	sb_chr(&b, '.');
	sb_u32(&b, us / 100u % 10u, 1);
	sb_str(&b, " ms");
}

static void ht_select(uint16_t i, bool hold)
{
	(void)hold;
	m17hs_self(&ht);
	if (i != HT_START || ht.running)
		return;
	switch (m17hs_self_start()) {
	case M17HS_BUSY: ui_toast(TR(M17HS_TOAST_CALL, "Not during a call")); break;
	case M17HS_MEMORY: ui_toast(TR(M17HS_TOAST_MEMORY, "Turn off HD data and the Audio Test first")); break;
	default: break;
	}
	ui_dirty();
}

static const char *ht_body(void)
{
	return TR(M17HS_SELF_BODY, "In memory only: nothing is transmitted or kept. The time is the longest step; the limits are 20 ms, 20 ms, 40 ms, 40 ms.");
}

const ui_scr_def_t m17hs_self_screen = {
	.name = "m17hs-self", .flags = SF_LIST, .prefix = TRN(M17HS_ROW_SELF, "HD self-test"),
	.hint = TRN(HINT_BACK, "Back"), .count = ht_count, .item = ht_item, .select = ht_select, .body = ht_body,
};

void m17hs_open(void) { ui_push(SCR_M17L_HD, 0); }
#endif
