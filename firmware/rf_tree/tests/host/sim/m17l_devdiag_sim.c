// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// uiSim's device diagnostics (overlay 1400): m17l_devdiag_snapshot() on SYNTHETIC providers, so the Device info screen
// can be drawn and checked without a radio. Every snapshot it makes is marked synthetic (the screen's Diagnostics row
// then ends in "SIM"). Included by sim/ui_sim.c, like m17l_apps_sim.c. Script words (ui_sim.c):
//   devdiag            open the screen with the synthetic values
//   devdiag:unknown    every provider missing: every row shows "-"
//   devdiag:lowbatt    battery warning low and a crash record from before this start
// Nothing here is a measurement.
#if CONFIG_M17LINK_DEVDIAG
#include "m17link/m17link_devdiag.h"
#include "m17link/m17link_devdiag_ui.h"

static uint8_t dd_sim_mode;	// 0 synthetic, 1 unknown, 2 low battery and crash
static m17l_diag_state_t dd_sim_state;
static m17l_errlog_t dd_sim_log;

static void dd_sim_ident(m17l_diag_snap_t *s)
{
	str_copy(s->version, sizeof s->version, "SIM-0000000");
	str_copy(s->profile, sizeof s->profile, "uiSim");
	str_copy(s->board, sizeof s->board, "DM-32UV");
	str_copy(s->preset, sizeof s->preset, "custom");
	s->git_time = 1765843200u;
	s->build_id = 0x00000000u;
	s->dirty = 1;
}
static uint32_t dd_sim_ms(void) { return hal_millis() + 3723000u; }
static void dd_sim_reset(m17l_diag_snap_t *s)
{
	str_copy(s->reset_name, sizeof s->reset_name, "power");
	s->reset_cause = 0;
	s->reset_why = 0;
	s->crash_valid = dd_sim_mode == 2 ? 1u : 0u;
	if (dd_sim_mode == 2) {
		s->crash_kind = 2;
		str_copy(s->crash_task, sizeof s->crash_task, "ui");
	}
	s->prev_uptime_ms = 0;
}
static void dd_sim_heap(m17l_diag_snap_t *s)
{
	s->heap_total = 33312;
	s->heap_free = 2304;
	s->heap_min_free = 1872;
	s->heap_largest = 1504;
	s->heap_allocs = 61;
	s->heap_frees = 3;
}
static void dd_sim_stacks(m17l_diag_snap_t *s)
{
	s->stk_count = 13;
	s->stk_untracked = 0;
	s->stk_warn = 0;
	s->stk_min_free = 404;
	str_copy(s->stk_min_task, sizeof s->stk_min_task, "dmrrf");
}
static void dd_sim_batt(m17l_diag_snap_t *s)
{
	s->batt_mv = view.battery_mv != 0 ? view.battery_mv : 7840;
	s->batt_pct = dd_sim_mode == 2 ? 12 : 71;
	s->batt_level = dd_sim_mode == 2 ? 1 : 0;
}
static void dd_sim_gps(m17l_diag_snap_t *s)
{
	s->gps_present = 1;
	s->gps_enabled = 1;
	s->gps_running = 1;
	s->gps_fix = 1;
	s->gps_sats = 7;
	s->gps_fix_age_ms = 2000;
	s->nmea_good = 1200;
	s->nmea_bad = 0;
}
static void dd_sim_msgs(m17l_diag_snap_t *s)
{
	s->msg_inbox = 3;
	s->msg_inbox_cap = 12;
	s->msg_sent = 1;
	s->msg_sent_cap = 8;
}
static void dd_sim_audio(m17l_diag_audio_t *a)
{
	a->present = M17L_DA_CODEC | M17L_DA_ENC_US | M17L_DA_DEC_US | M17L_DA_UNDERRUN | M17L_DA_OVERRUN | M17L_DA_LATE;
	a->codec = M17L_DA_CODEC_C2_1600;
	a->enc_us_avg = 6100;
	a->enc_us_peak = 9100;
	a->dec_us_avg = 4200;
	a->dec_us_peak = 7000;
	a->underruns = 0;
	a->overruns = 0;
	a->late = 0;
}

bool m17l_devdiag_snapshot(m17l_diag_snap_t *s)
{
	m17l_diag_providers_t p;
	memset(&p, 0, sizeof p);
	p.level = (uint8_t)CONFIG_M17LINK_DEVDIAG;
	p.synthetic = 1;
	if (dd_sim_mode != 1) {
		p.ident = dd_sim_ident;
		p.millis = dd_sim_ms;
		p.reset = dd_sim_reset;
		p.heap = dd_sim_heap;
		p.stacks = dd_sim_stacks;
		p.battery = dd_sim_batt;
		p.gps = dd_sim_gps;
		p.msgs = dd_sim_msgs;
		p.audio = dd_sim_audio;
		p.audio_source = 1;
	}
	m17l_diag_collect(&p, &dd_sim_state, &dd_sim_log, s);
	return true;
}

static void dd_sim_open(const char *arg)
{
	dd_sim_mode = arg == NULL ? 0 : strcmp(arg, "unknown") == 0 ? 1 : strcmp(arg, "lowbatt") == 0 ? 2 : 0;
	m17l_diag_state_init(&dd_sim_state);
	m17l_errlog_init(&dd_sim_log);
	m17l_devdiag_open();
}
#endif
