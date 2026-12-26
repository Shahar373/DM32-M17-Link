// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The operator's permission to write the codeplug from the cable (cps_gate.h). The UI task opens and closes, the host link task asks and
// ends: each field is written whole, and wherever the two meet the window ends up closed, never open
#include "cps/cps_gate.h"

#if CONFIG_M17LINK_CPS_GATE
#include "hal_time.h"
#include "radio/m17link_tx_guard.h"

static struct {
	uint32_t open_ms, asked_ms;
	uint16_t wrote, before;		// before: what was written in this window when the session took it
	bool on, broke;
	uint8_t holder, last, refused;
} volatile g;

static uint32_t left_ms(void)
{
	if (!g.on) {
		return 0;
	}
	uint32_t t = g.open_ms, gone = hal_millis() - t;	// in this order: a window opened in between is younger, never older
	if (gone >= CPS_GATE_MS) {
		g.on = false;
		return 0;
	}
	return CPS_GATE_MS - gone;
}

void cps_gate_ask(void) { g.asked_ms = hal_millis(); }

bool cps_gate_open(void)
{
	if (!m17link_local_answer(g.asked_ms) || g.holder != CPS_GATE_ONE) {
		return false;
	}
	if (left_ms() == 0) {
		g.wrote = 0;
		g.open_ms = hal_millis();
		g.on = true;
	}
	return true;
}

void cps_gate_close(void) { g.on = false; }

void cps_gate_view(cps_gate_view_t *v)
{
	*v = (cps_gate_view_t){ .left_s = (uint16_t)((left_ms() + 999u) / 1000u), .wrote = g.wrote, .busy = g.holder != CPS_GATE_ONE,
				.last = g.last, .refused = g.refused };
}

bool cps_gate_ok(uint8_t who)
{
	if (left_ms() != 0 && (g.holder == CPS_GATE_ONE || g.holder == who)) {
		return true;
	}
	g.refused = (uint8_t)(g.refused + 1u);
	return false;
}

bool cps_gate_lapsed(uint8_t who) { return g.holder == who && left_ms() == 0; }

bool cps_gate_menu_ok(void)
{
	if (m17link_local_answer(hal_millis())) {
		return true;
	}
	if (!cps_gate_ok(CPS_GATE_ONE)) {
		return false;
	}
	cps_gate_wrote();
	return true;
}

void cps_gate_take(uint8_t who)
{
	if (g.holder != who) {
		g.before = g.wrote;
		g.broke = false;
		g.holder = who;
	}
}

void cps_gate_wrote(void) { g.wrote = (uint16_t)(g.wrote + 1u); }

void cps_gate_broke(void) { g.broke = true; }

void cps_gate_end(uint8_t who, bool clean)
{
	if (g.holder != who) {
		return;
	}
	g.on = false;
	if (g.wrote != g.before || g.broke) {
		g.last = clean && !g.broke ? CPS_GATE_DONE : CPS_GATE_CUT;
	} else if (g.last != CPS_GATE_CUT && g.last != CPS_GATE_RESTART) {
		g.last = CPS_GATE_NOTHING;	// a session that wrote nothing does not mend one that was cut off
	}
	g.holder = CPS_GATE_ONE;
}

void cps_gate_failed(uint8_t who)
{
	cps_gate_end(who, false);
	g.last = CPS_GATE_RESTART;
}
#endif
