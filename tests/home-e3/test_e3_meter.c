// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Host test of home design E.3's RSSI meter arithmetic (firmware/rf_tree/core/ui/m17l_e3_meter.h). Synthetic readings
// only: no radio, no display.
#include <stdio.h>
#include "m17l_e3_meter.h"

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

int main(void)
{
	// scale: the same -120..-60 dBm as RadioFoundry's FM meter, 20 segments of 3 dB
	CHECK(E3M_STEP_DB == 3);
	CHECK(e3m_raw(-130) == 0);
	CHECK(e3m_raw(-120) == 0);
	CHECK(e3m_raw(-119) == 1);		// above the floor lights one (as draw_meter)
	CHECK(e3m_raw(-114) == 2);
	CHECK(e3m_raw(-90) == 10);
	CHECK(e3m_raw(-60) == 20);
	CHECK(e3m_raw(-20) == 20);		// clamped, never past the last segment
	for (int d = -140; d <= 0; d++) {	// monotonic and bounded
		CHECK(e3m_raw(d) >= 0 && e3m_raw(d) <= E3M_SEGS);
		if (d > -140)
			CHECK(e3m_raw(d) >= e3m_raw(d - 1));
	}

	// states: TX first (the receiver does not measure), then power save, then "no reading", then quiet / signal
	CHECK(e3m_state(-90, true, true, false) == E3M_TX);
	CHECK(e3m_state(-90, false, false, true) == E3M_ASLEEP);
	CHECK(e3m_state(0, true, false, false) == E3M_NONE);
	CHECK(e3m_state(-95, false, false, false) == E3M_QUIET);
	CHECK(e3m_state(-80, true, false, false) == E3M_SIGNAL);

	// hysteresis: a reading wobbling 1 dB around the 10/11 edge (-90 dBm) does not blink
	int lvl = e3m_level(-91, -1);
	CHECK(lvl == 9);
	int changes = 0, prev = lvl;
	static const int wobble[] = { -90, -91, -90, -91, -90, -90, -91 };
	for (unsigned i = 0; i < sizeof wobble / sizeof wobble[0]; i++) {
		lvl = e3m_level(wobble[i], lvl);
		changes += lvl != prev;
		prev = lvl;
	}
	CHECK(changes == 0);
	// a clear rise past the edge moves at once, and so does a jump of several segments
	CHECK(e3m_level(-89, 9) == 10);
	CHECK(e3m_level(-70, 9) == 16);
	CHECK(e3m_level(-110, 16) == 3);
	// falling back needs the same margin below the edge
	CHECK(e3m_level(-91, 10) == 10);
	CHECK(e3m_level(-92, 10) == 9);
	// no memory (first frame) and the floor never hold anything
	CHECK(e3m_level(-119, 0) == 1);
	CHECK(e3m_level(-125, 1) == 0);
	CHECK(e3m_level(-95, 99) == e3m_raw(-95));	// a corrupt previous count is ignored

	// every reading settles to its raw level within two frames from any previous level
	for (int p = -1; p <= E3M_SEGS; p++)
		for (int d = -130; d <= -50; d++) {
			int a = e3m_level(d, p);
			CHECK(a >= 0 && a <= E3M_SEGS);
			int diff = a - e3m_raw(d);
			CHECK(diff >= -1 && diff <= 1);	// held at most one segment away
		}

	printf("e3 meter: %d checks, %d failed\n", checks, fails);
	return fails != 0;
}
