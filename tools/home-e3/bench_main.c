// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// Phase 25A home-screen measurement (HOST, SIMULATION). Built in place of uiSim.c's main by tools/home-e3/measure.sh:
//   make -B uiSimDM32 M17L_HOME=<4|5|6> M17L_MAIN=<this file>
// For each scenario it runs the setup script in the simulator, then:
//   - times ui_app_draw() (host CPU, not the radio's: only the ratio between designs means anything)
//   - counts the display rows that change from one simulator tick to the next (what a partial update would send)
//   - counts the rows that change when one input changes (RSSI step, a message arriving)
// Output: one TSV line per scenario. Synthetic simulator data only; nothing here touches a radio.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "sim/ui_sim.h"
#include "ui/ui_app.h"
#include "ui/gfx.h"

static color_t snap[320][240];

static void take(void)
{
	for (int y = 0; y < gfx_height() && y < 320; y++)
		for (int x = 0; x < gfx_width() && x < 240; x++)
			snap[y][x] = gfx_get_pixel(x, y);
}

static int rows_changed(void)
{
	int n = 0;
	for (int y = 0; y < gfx_height() && y < 320; y++)
		for (int x = 0; x < gfx_width() && x < 240; x++)
			if (snap[y][x] != gfx_get_pixel(x, y)) {
				n++;
				break;
			}
	return n;
}

static double now_us(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1e6 + t.tv_nsec / 1e3;
}

static bool run(const char *s)
{
	char err[256];
	if (!sim_run(s, err, sizeof err)) {
		fprintf(stderr, "FAIL %s: %s\n", s, err);
		return false;
	}
	return true;
}

// name, setup, change (one input changed after setup)
static const char *const scen[][3] = {
	{ "m17_idle", "m17 dlmode:m17 rssi:-101 wait:2000", "rssi:-95" },
	{ "m17_rx", "m17 dlmode:m17 m17rx:4X1ABC,ALL,0,voice wait:2000", "rssi:-80" },
	{ "fm_rx", "dlmode:fm fmrx wait:2000", "rssi:-70" },
	{ "msg_arrives", "m17 dlmode:m17 rssi:-101 wait:2000", "m17apps:msg,4X1ABC,QRV_on_438 wait:200" },
};

int main(void)
{
	const int reps = 2000;
	printf("scenario\tdraw_us_host\tidle_tick_rows\tchange_rows\n");
	for (size_t i = 0; i < sizeof scen / sizeof scen[0]; i++) {
		sim_reset(sim_geom_find("240x320"), SIM_MAP_D);
		if (!run(scen[i][1]))
			return 1;
		double t0 = now_us();
		for (int r = 0; r < reps; r++)
			ui_app_draw();
		double us = (now_us() - t0) / reps;
		take();
		run("wait:100");
		int idle = rows_changed();
		take();
		run(scen[i][2]);
		run("wait:100");
		int chg = rows_changed();
		printf("%s\t%.1f\t%d\t%d\n", scen[i][0], us, idle, chg);
	}
	return 0;
}
