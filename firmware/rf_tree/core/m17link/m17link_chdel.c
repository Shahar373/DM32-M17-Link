// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2 channel management: the guarded channel delete (m17link_chdel.h)
#include "m17link/m17link_chdel.h"
#if CONFIG_M17LINK_CHMGMT
#include <stddef.h>
#include "codeplug/codeplug.h"
#include "settings/settings.h"
#include "storage/storage.h"

static zone_t cd_zone;		// 180 bytes, not on a task stack; only under storage_lock

static bool readable(uint16_t number)
{
	channel_t ch;
	return codeplug_channel(number, &ch);
}

// Takes `number` out of cd_zone; true when it was there
static bool drop(uint16_t number)
{
	uint16_t n = 0;
	for (uint16_t i = 0; i < cd_zone.count; i++) {
		if (cd_zone.channels[i] != number) {
			cd_zone.channels[n++] = cd_zone.channels[i];
		}
	}
	bool was = n != cd_zone.count;
	cd_zone.count = n;
	return was;
}

// Zones holding `number`; *other: some other readable channel stays selectable (in a zone, when zones are stored)
static uint16_t survey(uint16_t number, bool *other)
{
	uint16_t holding = 0;
	*other = false;
	if (codeplug_zones_stored()) {
		for (uint16_t i = 0; i < codeplug_zone_count(); i++) {
			if (!codeplug_zone(i, &cd_zone)) {
				continue;
			}
			holding = (uint16_t)(holding + (drop(number) ? 1u : 0u));
			for (uint16_t k = 0; k < cd_zone.count && !*other; k++) {
				*other = readable(cd_zone.channels[k]);
			}
		}
	} else {
		for (uint16_t m = 1; m <= codeplug_channel_count() && !*other; m++) {
			*other = m != number && readable(m);
		}
	}
	return holding;
}

static m17l_chdel_t check_locked(uint16_t number, uint16_t current, uint16_t *zones)
{
	if (codeplug_source() != CODEPLUG_OPENFW) {
		return M17L_CHDEL_BUILTIN;
	}
	if (number == 0 || !codeplug_channel_used(number)) {
		return M17L_CHDEL_GONE;
	}
	if (number == current ||
	    number == settings_read_field(offsetof(settings_t, channel), sizeof(uint16_t)) ||
	    number == settings_read_field(offsetof(settings_t, dual_b), sizeof(uint16_t))) {
		return M17L_CHDEL_IN_USE;
	}
	bool other;
	uint16_t holding = survey(number, &other);
	if (zones != NULL) {
		*zones = holding;
	}
	return other ? M17L_CHDEL_OK : M17L_CHDEL_LAST;
}

m17l_chdel_t m17l_chdel_check(uint16_t number, uint16_t current, uint16_t *zones)
{
	storage_lock();
	m17l_chdel_t r = check_locked(number, current, zones);
	storage_unlock();
	return r;
}

m17l_chdel_t m17l_chdel_run(uint16_t number, uint16_t current)
{
	storage_lock();
	m17l_chdel_t r = check_locked(number, current, NULL);
	bool stored = codeplug_zones_stored();
	for (uint16_t i = 0; r == M17L_CHDEL_OK && stored && i < codeplug_zone_count(); i++) {
		if (codeplug_zone(i, &cd_zone) && drop(number) && !codeplug_set_zone(i, &cd_zone)) {
			r = M17L_CHDEL_FAILED;
		}
	}
	if (r == M17L_CHDEL_OK && !codeplug_delete_channel(number)) {
		r = M17L_CHDEL_FAILED;
	}
	storage_unlock();
	return r;
}
#endif
