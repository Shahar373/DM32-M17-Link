// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Home design E.3, "Last heard" (Phase 25B, docs/phase25b/HOME_E3_FINAL.md; resolves KI-25.1-1): which station the row
// names, kept apart from the drawing so the host tests (tests/preview) check it without a display.
//
// Before Phase 25B the row read only the messenger's station table, which holds status, location, battery and
// telemetry reports. A text message or a voice call never reached it, so the home could say "Nobody yet" beside
// "12 new". The row now takes the newest of every source this radio has, each one a thing its own receiver decoded:
//
//   E3H_STREAM   the link quality collector: a stream (voice, voice+data or data) whose LSF named its source
//   E3H_PACKET   the link quality collector: an M17 packet with a valid CRC
//   E3H_TEXT     the messenger's inbox: the newest received message (a text or a bare status report)
//   E3H_REPORT   the messenger's station table: a status, location, battery or telemetry report
//
// A transmission whose source never became known is never given to a station (the collector does not attribute it),
// so it never appears here as "last heard". What the receiver hears now is not "last heard": the screen names it as
// the current reception from radio_view_t.m17 instead (e3h_* is not asked while a call is open).
//
// A station's average signal is a historical measurement: it is shown only beside its own callsign, labelled as an
// average, never while a call is open, and only while it is fresh (E3H_FRESH_MS). After that the callsign and its
// age stay, dimmed, and the measurement is left out: an hour-old average says nothing about the link now.
#ifndef M17L_E3_HEARD_H
#define M17L_E3_HEARD_H
#include <stdbool.h>
#include <stdint.h>

#define E3H_FRESH_MS	(10u * 60u * 1000u)	// an average older than this is not shown

typedef enum { E3H_NONE, E3H_STREAM, E3H_PACKET, E3H_TEXT, E3H_REPORT } e3h_src_t;

typedef struct {
	uint64_t addr;		// 0: no candidate
	uint32_t at_ms;		// when it was heard, on the clock now_ms is read from
	uint8_t src;		// e3h_src_t
} e3h_cand_t;

// The age of a time stamp: 0 for one a little ahead of now (two readers of one clock), never a wrapped huge value
static inline uint32_t e3h_age(uint32_t now_ms, uint32_t at_ms)
{
	return (int32_t)(now_ms - at_ms) < 0 ? 0u : now_ms - at_ms;
}

// The index of the newest candidate with an address, or -1 when there is none. On a tie the earlier one in the list
// wins, so the caller lists the most specific source first (a stream before the report the same station sent)
static inline int e3h_newest(const e3h_cand_t *c, int n, uint32_t now_ms)
{
	int best = -1;
	uint32_t best_age = 0;
	for (int i = 0; i < n; i++) {
		if (c[i].addr == 0 || c[i].src == E3H_NONE)
			continue;
		uint32_t age = e3h_age(now_ms, c[i].at_ms);
		if (best < 0 || age < best_age) {
			best = i;
			best_age = age;
		}
	}
	return best;
}

// True while a station's measurements may be shown beside it
static inline bool e3h_fresh(uint32_t age_ms)
{
	return age_ms < E3H_FRESH_MS;
}

#endif
