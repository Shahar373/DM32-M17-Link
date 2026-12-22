// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// m17link_chguard.h. Compiled only with CONFIG_M17LINK_FP21
#include "config.h"

#if CONFIG_M17LINK_FP21
#include <stddef.h>
#include "codeplug/m17link_chguard.h"
#include "codeplug/codeplug_kv.h"
#include "codeplug/codeplug_tag.h"
#include "codeplug/codeplug_records.h"
#include "settings/settings.h"

static __attribute__((noinline)) bool usable(uint16_t number)
{
	channel_t ch;
	return codeplug_channel_used(number) && codeplug_channel(number, &ch);
}

static bool zone_usable_but(const zone_t *z, int skip_pos)
{
	for (uint16_t p = 0; p < z->count; p++) {
		if ((int)p != skip_pos && usable(z->channels[p]))
			return true;
	}
	return false;
}

// A usable channel in a stored zone other than skip_zone
static bool other_zone_usable(uint16_t skip_zone, zone_t *z)
{
	for (uint16_t i = 0; i < codeplug_zone_count(); i++) {
		if (i != skip_zone && codeplug_zone(i, z) && zone_usable_but(z, -1))
			return true;
	}
	return false;
}

// A live fallback reference to number: a channel tag's, or a system's
static __attribute__((noinline)) bool falls_back_to(uint16_t number)
{
	char name[CODEPLUG_NAME_LEN + 1];
	if (!codeplug_channel_name(number, name))
		return false;
	uint16_t check = codeplug_name_check(name);
	codeplug_kv_cursor_t c;
	uint16_t key;
	codeplug_kv_begin(&c, CODEPLUG_KEY_CH_TAG, CODEPLUG_KEY_CH_TAG + CODEPLUG_CHANNELS_MAX - 1u);
	while (codeplug_kv_next(&c, &key, NULL, 0) >= 0) {
		uint16_t n = (uint16_t)(key - CODEPLUG_KEY_CH_TAG + 1u);
		codeplug_tag_t t;
		if (n != number && codeplug_channel_used(n) && codeplug_tag_read(n, &t) &&
		    (t.flags & CODEPLUG_TAG_FALLBACK) != 0 && t.fb_chan == number && t.fb_check == check)
			return true;
	}
#if CODEPLUG_MODE_RECORDS
	for (uint8_t i = 0; i < CODEPLUG_SYSTEMS_RUN; i++) {
		codeplug_system_t s;
		uint8_t block[CODEPLUG_SYS_HDR];
		if (codeplug_system(i, &s, block, 0) >= 0 && s.fb_chan == number && s.fb_check == check)
			return true;
	}
#endif
	return false;
}

static bool is_active(uint16_t number, uint16_t active_zone, uint16_t active_pos, zone_t *z)
{
	return codeplug_zone(active_zone, z) && active_pos < z->count && z->channels[active_pos] == number;
}

m17link_chg_t m17link_chg_delete(uint16_t number, uint16_t active_zone, uint16_t active_pos, uint16_t dual_b,
				 zone_t *z, uint16_t *where)
{
	if (codeplug_source() != CODEPLUG_OPENFW)
		return M17LINK_CHG_BUILTIN;
	if (number < 1 || number > CODEPLUG_CHANNELS_MAX || !codeplug_channel_used(number))
		return M17LINK_CHG_NO_CHANNEL;
	if (is_active(number, active_zone, active_pos, z) ||
	    number == settings_read_field(offsetof(settings_t, channel), sizeof(uint16_t)))
		return M17LINK_CHG_ACTIVE;
	bool other = false;
	for (uint16_t n = 1; !other && n <= codeplug_channel_count(); n++)
		other = n != number && usable(n);
	if (!other)
		return M17LINK_CHG_LAST;
	if (codeplug_zones_stored()) {	// the virtual "All channels" zone follows the channels by itself
		for (uint16_t i = 0; i < codeplug_zone_count(); i++) {
			if (!codeplug_zone(i, z))
				continue;
			for (uint16_t p = 0; p < z->count; p++) {
				if (z->channels[p] == number) {
					if (where != NULL)
						*where = i;
					return M17LINK_CHG_IN_ZONE;
				}
			}
		}
	}
	if (dual_b == number || number == settings_read_field(offsetof(settings_t, dual_b), sizeof(uint16_t)))
		return M17LINK_CHG_DUAL;
	return falls_back_to(number) ? M17LINK_CHG_FALLBACK : M17LINK_CHG_OK;
}

m17link_chg_t m17link_chg_zone_remove(uint16_t zone, uint16_t pos, uint16_t active_zone, uint16_t active_pos,
				      zone_t *z)
{
	if (!codeplug_zone(zone, z) || pos >= z->count)
		return M17LINK_CHG_NO_CHANNEL;
	if (zone == active_zone && pos == active_pos)
		return M17LINK_CHG_ACTIVE;
	if (zone_usable_but(z, pos))
		return M17LINK_CHG_OK;
	return other_zone_usable(zone, z) ? M17LINK_CHG_OK : M17LINK_CHG_LAST;
}

m17link_chg_t m17link_chg_zone_delete(uint16_t zone, uint16_t active_zone, zone_t *z)
{
	if (!codeplug_zones_stored() || zone >= codeplug_zone_count())
		return M17LINK_CHG_NO_CHANNEL;
	if (zone == active_zone)
		return M17LINK_CHG_ACTIVE;
	// the only stored zone gone, the virtual one (every channel) takes its place
	return codeplug_zone_count() == 1 || other_zone_usable(zone, z) ? M17LINK_CHG_OK : M17LINK_CHG_LAST;
}
#else
typedef int m17link_chguard_not_built_t;
#endif
