// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// HD reception screens of the FP3 laboratory (m17link_hd_ui.h)
#include "config.h"

#if CONFIG_M17LINK_HD_DATA	// the whole file
#include <string.h>
#include "ui/ui.h"
#include "ui/ui_screens.h"
#include "ui/ui_nav.h"
#include "ui/i18n.h"
#include "ui/fmt.h"
#include "m17link/m17link_hd_ui.h"

const char *m17hs_mode_word(uint8_t mode)
{
	switch (mode) {
	case M17HS_VOICE: return TR(M17HS_MODE_VOICE, "M17 + HD voice");
	case M17HS_DATA: return TR(M17HS_MODE_DATA, "M17 + HD + data");
	default: return TR(M17HS_MODE_STD, "Standard M17");
	}
}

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

// ----------------------------------------------------------------------------------------------------------- status
enum { HS_NOW, HS_TX, HS_OBJECT, HS_OBJECTS, HS_BAD, HS_ANSWERS, HS_CALLS, HS_PC, HS_N };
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
	case HS_TX: sb_str(&b, TR(M17HS_LOCKED, "Locked")); break;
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
	return TR(M17HS_STATUS_BODY, "This radio never answers, so a sender cannot know that its message arrived.");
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
