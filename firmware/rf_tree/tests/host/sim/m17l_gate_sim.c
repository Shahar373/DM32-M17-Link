// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// uiSim's codeplug write permission (overlay 3400): the REAL cps/cps_gate.c; the programs that write are made up, nothing is stored.
// Included by sim/m17l_role_sim.c. Script words:
//   gate           open Settings > Computer writing            hostkey   a key injected by a program (not acted on, only counted)
//   cps:begin      a program starts to write (refused while closed)   cps:block   it writes a block   cps:end   it ends as it should
//   cps:cut        it goes silent   cps:poll   the radio notices a window that has closed under it
#if CONFIG_M17LINK_CPS_GATE
#include "m17link/m17link_gate_ui.h"
#include "radio/m17link_tx_guard.h"

static uint32_t gate_key_ms;
static bool gate_key;
bool m17link_local_answer(uint32_t asked_ms)	// as in radio/m17link_tx_guard.c
{
	uint32_t now = hal_millis();
	return ui_svc_m17link_local() && (!gate_key || now - gate_key_ms > now - asked_ms + M17LINK_QUIET_MS);
}

static bool gate_token(const char *t, const char *arg)
{
	if (strcmp(t, "gate") == 0) { m17w_open(); return true; }
	if (strcmp(t, "hostkey") == 0) { gate_key = true; gate_key_ms = hal_millis(); return true; }
	if (strcmp(t, "cps") != 0 || arg == NULL)
		return false;
	if (strcmp(arg, "begin") == 0) {
		if (cps_gate_ok(CPS_GATE_FAST))
			cps_gate_take(CPS_GATE_FAST);
	} else if (strcmp(arg, "block") == 0) {
		if (cps_gate_ok(CPS_GATE_FAST))
			cps_gate_wrote();
	} else if (strcmp(arg, "end") == 0) {
		cps_gate_end(CPS_GATE_FAST, true);
	} else if (strcmp(arg, "cut") == 0) {
		cps_gate_end(CPS_GATE_FAST, false);
	} else if (strcmp(arg, "poll") == 0 && cps_gate_lapsed(CPS_GATE_FAST)) {
		cps_gate_end(CPS_GATE_FAST, false);
	}
	return true;
}
#endif
