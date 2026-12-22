// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2 channel management (CONFIG_M17LINK_CHMGMT): deleting a stored channel without leaving a reference to it
// (docs/field-preview-2/CHANNEL_MANAGEMENT.md). codeplug_delete_channel() only clears the in-use bit, so a zone
// would keep the number and show whatever channel is written there next.
#ifndef M17LINK_CHDEL_H
#define M17LINK_CHDEL_H
#include <stdbool.h>
#include <stdint.h>
#include "config.h"
#if CONFIG_M17LINK_CHMGMT

typedef enum {
	M17L_CHDEL_OK = 0,
	M17L_CHDEL_GONE,	// no stored channel with this number
	M17L_CHDEL_BUILTIN,	// no stored codeplug: the built-in set (or another firmware's) is never edited here
	M17L_CHDEL_IN_USE,	// the channel tuned now, the stored one, or dual watch's other one
	M17L_CHDEL_LAST,	// no other channel could be selected afterwards
	M17L_CHDEL_FAILED,	// a flash write failed; the channel is still there, or gone with its zone places
} m17l_chdel_t;

// May channel `number` be deleted? current: the channel the radio is on (0: the VFO). The saved channel and dual watch's
// other channel are read from the settings. *zones (may be NULL): the zones that hold it. Writes nothing
m17l_chdel_t m17l_chdel_check(uint16_t number, uint16_t current, uint16_t *zones);
// The same checks again, then: the number out of every zone first, then the channel (and its tag). A power cut in
// between leaves a channel that is in fewer zones, never a zone naming a channel that is gone. A storage job: never
// from the UI task
m17l_chdel_t m17l_chdel_run(uint16_t number, uint16_t current);
#endif
#endif
