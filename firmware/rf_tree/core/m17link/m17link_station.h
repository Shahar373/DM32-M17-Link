// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The radio's own M17 station address, as the M17 engine transmits it: one answer for the on-radio Messages and Link
// test (m17l_rf_glue.c) and the host TNC (m17link_rf.c).
//
// The callsign in force is the session override (debug link operation 44), else the codeplug record written by
// Settings > My radio > M17 callsign, else the radio name's first word (RadioFoundry docs/spec/m17-codeplug.md 1.1,
// 1.2). The radio core resolves it when the engine starts or applies settings, into the settings in force
// (radio_m17_in_force). radio_m17_settings() returns the session settings only, whose callsign stays empty when the
// operator set it in Settings: reading it there refused every message on the radio (Phase 12.1).
//
// No address unless the selected channel runs M17 and the engine is running: nothing could be sent otherwise, and the
// transmitter would put this same callsign in the link setup frame. Validation is the engine's own
// (m17_addr_encode_station: a standard address; never broadcast, a hash or reserved).
#ifndef M17LINK_STATION_H
#define M17LINK_STATION_H

#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "config.h"

#if CONFIG_M17
#include "radio/radio.h"
#include "radio/radio_m17.h"
#include "m17/m17.h"

typedef enum {
	M17LINK_ID_OK = 0,
	M17LINK_ID_NOT_M17,		// the selected channel does not run M17
	M17LINK_ID_ENGINE_OFF,		// M17 is selected but the engine is not running (starting, changing channel)
	M17LINK_ID_NO_CALL,		// no session callsign, no valid record and no usable radio name
	M17LINK_ID_INVALID,		// the callsign in force is not a standard station address
	M17LINK_ID_UNSTABLE,		// the radio task was rewriting the settings in force: try again
} m17link_id_why_t;

// Any task. mode: the selected channel's mode (radio_view_t.ch.mode). call (RADIO_M17_CALL_LEN bytes) and why may be
// NULL. Returns the 48-bit address, 0 with *why set when there is none.
static inline uint64_t m17link_own_station(uint8_t mode, char *call, uint8_t *why)
{
	radio_m17_settings_t s, again;
	uint8_t a[M17_ADDR_BYTES];
	uint8_t r = M17LINK_ID_OK;
	uint64_t v = 0;
	bool stable = false;

	if (call != NULL)
		call[0] = '\0';
	if (mode != RADIO_MODE_M17) {
		r = M17LINK_ID_NOT_M17;
	} else if (!radio_m17_in_force(&s)) {
		r = M17LINK_ID_ENGINE_OFF;
	} else {
		// The radio task writes the settings in force on a begin or apply, without a lock: use a callsign that two
		// consecutive reads agree on (only the callsign is compared: a struct copy need not copy padding)
		for (unsigned i = 0; i < 3 && !stable && r == M17LINK_ID_OK; i++) {
			if (!radio_m17_in_force(&again)) {
				r = M17LINK_ID_ENGINE_OFF;
			} else {
				stable = memcmp(s.callsign, again.callsign, sizeof s.callsign) == 0;
				memcpy(s.callsign, again.callsign, sizeof s.callsign);
			}
		}
		s.callsign[sizeof s.callsign - 1] = '\0';
		if (r == M17LINK_ID_OK) {
			if (!stable)
				r = M17LINK_ID_UNSTABLE;
			else if (s.callsign[0] == '\0')
				r = M17LINK_ID_NO_CALL;
			else if (!m17_addr_encode_station(s.callsign, a))
				r = M17LINK_ID_INVALID;
			else
				for (unsigned i = 0; i < M17_ADDR_BYTES; i++)
					v = (v << 8) | a[i];
			if (call != NULL)
				memcpy(call, s.callsign, sizeof s.callsign);
		}
	}
	if (why != NULL)
		*why = r;
	return v;
}

static inline const char *m17link_id_why_name(uint8_t why)
{
	switch (why) {
	case M17LINK_ID_OK: return "ok";
	case M17LINK_ID_NOT_M17: return "not_m17";
	case M17LINK_ID_ENGINE_OFF: return "engine_off";
	case M17LINK_ID_NO_CALL: return "no_callsign";
	case M17LINK_ID_INVALID: return "invalid_callsign";
	case M17LINK_ID_UNSTABLE: return "unstable";
	default: return "?";
	}
}
#endif

#endif
