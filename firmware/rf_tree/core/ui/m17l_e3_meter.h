// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Home design E.3 (Phase 25A, docs/phase25a/SIGNAL_METER.md): the horizontal RSSI meter's arithmetic, kept apart from
// the drawing so the host tests (tests/home-e3) check it without a display.
//
// What it is: a relative bar graph of radio_view_t.rssi_dbm, the receiver's own reading, on the same linear scale as
// RadioFoundry's FM receive meter (core/ui/ui_screens.c draw_meter: -120 to -60 dBm), in 20 segments of 3 dB instead
// of 10 of 6 dB. It is not an S-meter: there is no S-unit calibration for this radio, and none is implied.
//
// What it is not: a transmit power reading (while the transmitter is on the meter says so and shows no level), a
// station's past signal (that is the "Last heard" average, measured by this radio over that station's transmissions)
// or a link score.
#ifndef M17L_E3_METER_H
#define M17L_E3_METER_H

#include <stdbool.h>
#include <stdint.h>

#define E3M_SEGS	20
#define E3M_MIN_DBM	(-120)
#define E3M_MAX_DBM	(-60)
#define E3M_STEP_DB	((E3M_MAX_DBM - E3M_MIN_DBM) / E3M_SEGS)	// 3 dB a segment
#define E3M_HYST_DB	1	// a neighbouring segment needs this much past the edge to change (no edge flicker)

// What the meter shows
typedef enum {
	E3M_NONE,	// no reading at all (rssi_dbm 0, the radio's "none"): outlines and "no reading"
	E3M_ASLEEP,	// battery save has the receiver off: the last value is stale, not shown
	E3M_TX,		// the transmitter is on: the receiver does not measure; no level, no power figure
	E3M_QUIET,	// a reading with the squelch closed (the band's level now): grey segments
	E3M_SIGNAL,	// receiving (squelch open, a call): green segments
} e3m_state_t;

static inline e3m_state_t e3m_state(int dbm, bool rx, bool tx, bool asleep)
{
	if (tx)
		return E3M_TX;
	if (asleep)
		return E3M_ASLEEP;
	if (dbm == 0)
		return E3M_NONE;
	return rx ? E3M_SIGNAL : E3M_QUIET;
}

// Lit segments for a reading, without memory: as draw_meter, a reading above the floor lights at least one
static inline int e3m_raw(int dbm)
{
	if (dbm <= E3M_MIN_DBM)
		return 0;
	int lit = (dbm - E3M_MIN_DBM) / E3M_STEP_DB;
	if (lit < 1)
		lit = 1;
	return lit > E3M_SEGS ? E3M_SEGS : lit;
}

// Lit segments with the last frame's count prev (-1: none). A step to the next segment up or down waits until the
// reading is E3M_HYST_DB past the edge between them, so a reading sitting on an edge does not blink; a larger change
// shows at once, so a real change is never held back
static inline int e3m_level(int dbm, int prev)
{
	int n = e3m_raw(dbm);
	// Zero and one segment are "nothing" and "something above the floor": no edge to hold there
	if (prev < 1 || prev > E3M_SEGS || n < 1 || n == prev)
		return n;
	if (n == prev + 1) {
		int edge = E3M_MIN_DBM + E3M_STEP_DB * n;	// where segment n lights
		return dbm >= edge + E3M_HYST_DB ? n : prev;
	}
	if (n == prev - 1) {
		int edge = E3M_MIN_DBM + E3M_STEP_DB * prev;	// where segment prev went out
		return dbm < edge - E3M_HYST_DB ? n : prev;
	}
	return n;
}

#endif
