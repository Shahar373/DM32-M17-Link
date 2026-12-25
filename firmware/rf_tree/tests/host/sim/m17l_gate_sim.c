// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// uiSim's codeplug write permission (overlay 3400): the REAL cps/cps_gate.c; the programs that write are made up, nothing is stored.
// Included by sim/m17l_role_sim.c. Script words:
//   gate           open Settings > Computer writing            hostkey   a key injected by a program (not acted on, only counted)
//   cps:begin      a program starts to write (refused while closed)   cps:block   it writes a block   cps:end   it ends as it should
//   cps:cut        it goes silent   cps:poll   the radio notices a window that has closed under it
#if CONFIG_M17LINK_CPS_GATE
#include "m17link/m17link_gate_ui.h"

static uint32_t gate_host_n;
bool m17link_local_input(void) { return ui_svc_m17link_local(); }
uint32_t m17link_host_input_count(void) { return gate_host_n; }

static bool gate_token(const char *t, const char *arg)
{
	if (strcmp(t, "gate") == 0) { m17w_open(); return true; }
	if (strcmp(t, "hostkey") == 0) { gate_host_n++; return true; }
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
