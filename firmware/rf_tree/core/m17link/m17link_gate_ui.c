// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Settings > Computer writing (overlay 3400, docs/fp31/s3/WRITE_GATE.md). The first row is always the safe one: Cancel while closed,
// Stop now while open. The answer counts only from the radio's own keys, on this page, with no injected key since it came up
#include "m17link/m17link_gate_ui.h"

#if CONFIG_M17LINK_CPS_GATE
#include "hal_time.h"
#include "ui/ui.h"
#include "ui/ui_nav.h"
#include "ui/ui_svc.h"
#include "ui/i18n.h"

static void state_text(const cps_gate_view_t *v, sbuf_t *b)
{
	if (v->left_s == 0) {
		sb_str(b, v->busy ? TR(M17W_FINISHING, "Finishing") : TR(M17W_CLOSED, "Blocked"));
		return;
	}
	sb_str(b, v->busy ? TR(M17W_WRITING, "Writing") : TR(M17W_OPEN, "Allowed"));
	sb_chr(b, ' ');
	sb_u32(b, v->left_s / 60u, 1);
	sb_chr(b, ':');
	sb_u32(b, v->left_s % 60u, 2);
}

static const char *last_word(uint8_t last)
{
	switch (last) {
	case CPS_GATE_DONE: return TR(M17W_LAST_DONE, "Completed");
	case CPS_GATE_NOTHING: return TR(M17W_LAST_NOTHING, "Nothing written");
	case CPS_GATE_CUT: return TR(M17W_LAST_CUT, "Write cut off");
	case CPS_GATE_RESTART: return TR(M17W_LAST_RESTART, "Restart to finish");
	default: return TR(M17W_LAST_NONE, "None");
	}
}

void m17w_value(ui_item_t *it)
{
	cps_gate_view_t v;
	sbuf_t b;
	cps_gate_view(&v);
	sb_init(&b, it->value, sizeof it->value);
	state_text(&v, &b);
	if (v.left_s != 0 || v.busy || v.last >= CPS_GATE_CUT) {
		it->flags |= UI_ITEM_WARN;
	}
}

bool m17w_active(void)
{
	cps_gate_view_t v;
	cps_gate_view(&v);
	return v.left_s != 0 || v.busy;
}

enum { W_NO, W_YES, W_STATE, W_WROTE, W_LAST, W_N };

static uint8_t w_entry(uint16_t i)
{
	cps_gate_view_t v;
	cps_gate_view(&v);
	return (uint8_t)(i != 0 && v.left_s != 0 ? i + 1u : i);	// open: no second "allow"
}

static uint16_t w_count(void)
{
	cps_gate_view_t v;
	cps_gate_view(&v);
	return v.left_s != 0 ? W_N - 1u : W_N;
}

static void w_item(uint16_t i, ui_item_t *it)
{
	static const tr_id_t names[W_N] = { TRN(M17W_ROW_CANCEL, "Cancel"), TRN(M17W_ROW_ALLOW, "Allow for 5 minutes"),
		TRN(M17W_ROW_STATE, "State"), TRN(M17W_ROW_WROTE, "Written"), TRN(M17W_ROW_LAST, "Last write") };
	cps_gate_view_t v;
	uint8_t e = w_entry(i);
	sbuf_t b;
	if (e >= W_N) {
		return;
	}
	cps_gate_view(&v);
	str_copy(it->label, sizeof it->label, e == W_NO && v.left_s != 0 ? TR(M17W_ROW_STOP, "Block now") : tr(names[e]));
	sb_init(&b, it->value, sizeof it->value);
	if (e == W_STATE) {
		m17w_value(it);
	} else if (e == W_WROTE) {
		sb_u32(&b, v.wrote, 1);
	} else if (e == W_LAST) {
		sb_str(&b, last_word(v.last));
		if (v.last >= CPS_GATE_CUT) {
			it->flags |= UI_ITEM_WARN;
		}
	}
}

static void w_select(uint16_t i, bool hold)
{
	cps_gate_view_t v;
	(void)hold;
	cps_gate_view(&v);
	switch (w_entry(i)) {
	case W_NO:
		if (v.left_s == 0) {
			ui_pop();
			return;
		}
		cps_gate_close();	// any key may take the permission back
		ui_toast(TR(M17W_TOAST_CLOSED, "Computer writing blocked"));
		break;
	case W_YES:
		if (cps_gate_open()) {
			ui_toast(TR(M17W_TOAST_OPEN, "Computer writing allowed, 5 minutes"));
		} else {
			ui_toast(TR(M17W_TOAST_KEYS, "Not allowed: open this page again with the radio's own keys"));
		}
		break;
	default:
		return;
	}
	ui_dirty();
}

static const char *w_body(void)
{
	cps_gate_view_t v;
	cps_gate_view(&v);
	if (v.left_s != 0) {
		return TR(M17W_BODY_OPEN, "The connected computer may change this radio's channels and settings now. You can block it at any time.");
	}
	if (v.last == CPS_GATE_CUT) {
		return TR(M17W_BODY_CUT, "The last write was cut off: channels and settings may be part old, part new. Allow the computer to write "
			  "again, for 5 minutes?");
	}
	return TR(M17W_BODY, "Let the connected computer change this radio's channels and settings? Closes after 5 minutes, when the write "
		  "ends, or at power off. Reading is always possible.");
}

const ui_scr_def_t m17w_gate_screen = {
	.name = "m17w-gate", .flags = SF_LIST, .prefix = TRN(M17W_TITLE, "Computer writing"),
	.hint = TRN(HINT_OK_CHOOSE_BACK_CANCELS, "OK choose  Back cancel"),
	.count = w_count, .item = w_item, .select = w_select, .body = w_body,
};

void m17w_open(void)
{
	cps_gate_ask();
	ui_push(SCR_M17W_GATE, 0);
}

#define REFUSED_AGAIN_MS	10000u	// a program that keeps trying is reported once in this time
void m17w_tick(void)
{
	static uint16_t left;
	static uint8_t refused, busy;
	static uint32_t told_ms;
	static bool told;
	cps_gate_view_t v;
	cps_gate_view(&v);
	bool was_open = left != 0;
	if (was_open != (v.left_s != 0) && ui_frame()->scr == SCR_M17W_GATE) {
		ui_frame()->focus = 0;	// the rows changed under the operator's finger: back to the safe one
	}
	if (v.left_s != left || v.busy != busy) {
		ui_dirty();
	}
	if (v.refused != refused && (!told || hal_millis() - told_ms >= REFUSED_AGAIN_MS)) {
		told = true;
		told_ms = hal_millis();
		ui_toast(TR(M17W_TOAST_REFUSED, "Computer writing blocked: allow it in Settings"));
	}
	if (!v.busy && busy) {
		ui_toast(last_word(v.last));
	} else if (was_open && v.left_s == 0 && !v.busy && v.wrote == 0) {
		ui_toast(TR(M17W_TOAST_CLOSED, "Computer writing blocked"));
	}
	left = v.left_s;
	refused = v.refused;
	busy = v.busy;
}
#endif
