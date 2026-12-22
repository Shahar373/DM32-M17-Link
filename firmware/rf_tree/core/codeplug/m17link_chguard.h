// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1 (CONFIG_M17LINK_FP21): what may not be deleted or taken out of a zone on the radio. Read only: these calls
// change nothing; the change itself is RadioFoundry's codeplug_delete_channel / zone_edit_apply.
// Protected: the channel the radio is on (also while the VFO is shown: it goes back to it), the last usable channel,
// a channel a stored zone, dual watch or a fallback refers to, the zone in use and the last zone with a channel.
#ifndef M17LINK_CHGUARD_H
#define M17LINK_CHGUARD_H

#include <stdbool.h>
#include <stdint.h>
#include "codeplug/codeplug.h"

typedef enum {
	M17LINK_CHG_OK = 0,
	M17LINK_CHG_NO_CHANNEL,		// nothing stored at that number / position / zone
	M17LINK_CHG_ACTIVE,		// the radio is on it
	M17LINK_CHG_LAST,		// no other usable channel would be left
	M17LINK_CHG_IN_ZONE,		// a stored zone holds it (*where: the first such zone)
	M17LINK_CHG_DUAL,		// dual watch is running on it
	M17LINK_CHG_FALLBACK,		// another channel or a system falls back to it
	M17LINK_CHG_BUILTIN,		// no stored codeplug: the built-in set, or another firmware's, is never edited here
} m17link_chg_t;

// z: a scratch zone of the caller's (a zone_t is too large for the UI task's stack). dual_b: the other dual watch
// channel while the watch runs, else 0. The stored channel and dual watch's stored one are protected as well, whatever
// runs now: the radio takes them up at the next start
m17link_chg_t m17link_chg_delete(uint16_t number, uint16_t active_zone, uint16_t active_pos, uint16_t dual_b,
				 zone_t *z, uint16_t *where);
m17link_chg_t m17link_chg_zone_remove(uint16_t zone, uint16_t pos, uint16_t active_zone, uint16_t active_pos,
				      zone_t *z);
m17link_chg_t m17link_chg_zone_delete(uint16_t zone, uint16_t active_zone, zone_t *z);

#endif
