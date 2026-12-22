// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1: what stops a channel or zone change (core/codeplug/m17link_chguard.c), on the real codeplug over a simulated
// NOR flash. HOST, SYNTHETIC
#include <stdio.h>
#include <string.h>
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_tag.h"
#include "codeplug/m17link_chguard.h"
#include "settings/settings.h"
#include "storage/storage.h"
#include "sim/sim_flash.h"

static int failures;

#define CHECK(cond) do { if (!(cond)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); failures++; } } while (0)

void storage_lock(void) {}
void storage_unlock(void) {}
void storage_quick_lock(void) {}
void storage_quick_unlock(void) {}

#define FLASH_SIZE	0x200000u

static const hal_flash_map_t map = {
	.settings_addr = 0x11000u, .settings_size = 0x8000u, .journal_addr = 0x19000u,
	.openfw_eeprom = 0, .openfw_flash = 0x020000u, .openfw_end = FLASH_SIZE,
	.calibration_addr = 0x10000u, .calibration_size = 0x200u,
};

static band_t bands[] = { { 136000000, 174000000, true }, { 400000000, 480000000, true } };

const board_t board = { .name = "test", .bands = bands, .band_count = 2, .power_count = 9, .flash = &sim_flash };

static zone_t z;

static void put(uint16_t n, const char *name)
{
	channel_t c;
	memset(&c, 0, sizeof c);
	strncpy(c.name, name, CODEPLUG_NAME_LEN);
	c.rx_hz = c.tx_hz = 145500000;
	c.mode = RADIO_MODE_FM;
	c.bw = RADIO_BW_12K5;
	c.power = CODEPLUG_POWER_DEFAULT;
	c.color_code = 1;
	c.timeslot = 1;
	CHECK(codeplug_set_channel(n, &c));
}

static void fresh(uint16_t channels)
{
	sim_flash_create(FLASH_SIZE, &map);
	CHECK(storage_init());
	settings_init();
	codeplug_init();
	for (uint16_t n = 1; n <= channels; n++) {
		char name[CODEPLUG_NAME_LEN + 1];
		snprintf(name, sizeof name, "Ch %u", n);
		put(n, name);
	}
}

static void put_zone(uint16_t index, const char *name, const uint16_t *ch, uint16_t n)
{
	zone_t w;
	memset(&w, 0, sizeof w);
	strncpy(w.name, name, CODEPLUG_NAME_LEN);
	for (uint16_t i = 0; i < n; i++)
		w.channels[w.count++] = ch[i];
	CHECK(codeplug_set_zone(index, &w));
}

static m17link_chg_t del(uint16_t n, uint16_t zone, uint16_t pos, uint16_t dual_b, uint16_t *where)
{
	return m17link_chg_delete(n, zone, pos, dual_b, &z, where);
}

// No zones stored: the virtual "All channels" zone holds every channel, so only the active and last ones are kept
static void test_virtual_zone(void)
{
	fresh(3);
	CHECK(!codeplug_zones_stored());
	CHECK(del(9, 0, 0, 0, NULL) == M17LINK_CHG_NO_CHANNEL);
	CHECK(del(0, 0, 0, 0, NULL) == M17LINK_CHG_NO_CHANNEL);
	CHECK(del(1, 0, 0, 0, NULL) == M17LINK_CHG_ACTIVE);
	CHECK(del(2, 0, 0, 0, NULL) == M17LINK_CHG_OK);
	CHECK(del(2, 0, 0, 2, NULL) == M17LINK_CHG_DUAL);
	CHECK(m17link_chg_zone_delete(0, 0, &z) == M17LINK_CHG_NO_CHANNEL);
	fresh(1);
	// A blank radio gets default channels: leave only the first
	for (uint16_t n = 2; n <= codeplug_channel_count(); n++)
		if (codeplug_channel_used(n))
			CHECK(codeplug_delete_channel(n));
	CHECK(del(1, 0, 5, 0, NULL) == M17LINK_CHG_LAST);
}

static void test_zones(void)
{
	fresh(5);
	put_zone(0, "A", (const uint16_t[]){ 1, 2 }, 2);
	put_zone(1, "B", (const uint16_t[]){ 3 }, 1);
	uint16_t where = 99;
	CHECK(del(3, 0, 0, 0, &where) == M17LINK_CHG_IN_ZONE && where == 1);
	CHECK(del(4, 0, 0, 0, NULL) == M17LINK_CHG_OK);
	CHECK(del(1, 0, 0, 0, NULL) == M17LINK_CHG_ACTIVE);	// before the zone
	CHECK(m17link_chg_zone_remove(0, 0, 0, 0, &z) == M17LINK_CHG_ACTIVE);
	CHECK(m17link_chg_zone_remove(0, 1, 0, 0, &z) == M17LINK_CHG_OK);
	CHECK(m17link_chg_zone_remove(1, 0, 0, 0, &z) == M17LINK_CHG_OK);
	CHECK(m17link_chg_zone_remove(1, 7, 0, 0, &z) == M17LINK_CHG_NO_CHANNEL);
	CHECK(m17link_chg_zone_delete(0, 0, &z) == M17LINK_CHG_ACTIVE);
	CHECK(m17link_chg_zone_delete(1, 0, &z) == M17LINK_CHG_OK);
	CHECK(m17link_chg_zone_delete(5, 0, &z) == M17LINK_CHG_NO_CHANNEL);
	// A zone holding the only usable channel there is (active elsewhere: an empty zone)
	put_zone(0, "A", NULL, 0);
	CHECK(m17link_chg_zone_delete(1, 0, &z) == M17LINK_CHG_LAST);
	CHECK(m17link_chg_zone_remove(1, 0, 0, 0, &z) == M17LINK_CHG_LAST);
}

static void test_fallback(void)
{
	fresh(3);
	codeplug_tag_t t;
	memset(&t, 0, sizeof t);
	t.kind = CODEPLUG_KIND_DMR_AES;
	t.system = CODEPLUG_SYSTEM_NONE;
	t.flags = CODEPLUG_TAG_TX | CODEPLUG_TAG_FALLBACK;
	t.fb_chan = 3;
	t.fb_check = codeplug_name_check("Ch 3");
	CHECK(codeplug_tag_write(2, "Ch 2", &t, NULL, 0));
	CHECK(del(3, 0, 0, 0, NULL) == M17LINK_CHG_FALLBACK);
	CHECK(del(2, 0, 0, 0, NULL) == M17LINK_CHG_OK);		// the one that falls back can go
	put(3, "Renamed");					// the reference no longer names it
	CHECK(del(3, 0, 0, 0, NULL) == M17LINK_CHG_OK);
}

static void save_settings(uint16_t channel, uint16_t dual_b)
{
	settings_t *s = settings_begin();
	s->channel = channel;
	s->dual_b = dual_b;
	settings_end(1);
	CHECK(settings_flush());
}

// What the radio takes up at its next start is protected too, whatever it shows now
static void test_stored(void)
{
	fresh(4);
	CHECK(del(3, 0, 0, 0, NULL) == M17LINK_CHG_OK);
	save_settings(3, 2);
	uint32_t units = sim_flash_units();
	CHECK(del(3, 0, 0, 0, NULL) == M17LINK_CHG_ACTIVE);
	CHECK(del(2, 0, 0, 0, NULL) == M17LINK_CHG_DUAL);	// dual watch is off, its channel is still chosen
	CHECK(del(4, 0, 0, 0, NULL) == M17LINK_CHG_OK);
	CHECK(sim_flash_units() == units);			// a check writes nothing
}

static void test_builtin(void)
{
	sim_flash_create(FLASH_SIZE, &map);
	CHECK(storage_init());
	settings_init();
	codeplug_init();
	CHECK(codeplug_source() == CODEPLUG_BUILTIN);
	CHECK(del(1, 0, 5, 0, NULL) == M17LINK_CHG_BUILTIN);
}

// A power cut at any unit of a delete: the channel is there or gone, no other one changes, and no zone ever named it
static void test_power_cut(void)
{
	fresh(5);
	put_zone(0, "A", (const uint16_t[]){ 1, 2 }, 2);
	uint32_t units = sim_flash_units();
	CHECK(codeplug_delete_channel(4));
	uint32_t total = sim_flash_units() - units;
	unsigned kept = 0, gone = 0;
	for (uint32_t cut = 0; cut <= total; cut += cut < 64 || total - cut < 64 ? 1u : 37u) {
		fresh(5);
		put_zone(0, "A", (const uint16_t[]){ 1, 2 }, 2);
		sim_flash_cut_after(cut);
		(void)codeplug_delete_channel(4);
		sim_flash_power_on();
		CHECK(storage_init());
		settings_init();
		codeplug_init();
		if (codeplug_channel_used(4))
			kept++;
		else
			gone++;
		CHECK(codeplug_channel_used(1) && codeplug_channel_used(2) && codeplug_channel_used(3) && codeplug_channel_used(5));
		CHECK(codeplug_zone(0, &z) && z.count == 2 && z.channels[0] == 1 && z.channels[1] == 2);
	}
	CHECK(kept > 0 && gone > 0);
}

// The delete itself (RadioFoundry's): gone, its tag too, the rest kept, after a restart as well
static void test_delete_restart(void)
{
	fresh(3);
	CHECK(del(2, 0, 0, 0, NULL) == M17LINK_CHG_OK);
	CHECK(codeplug_delete_channel(2));
	CHECK(storage_init());
	settings_init();
	codeplug_init();
	channel_t c;
	CHECK(!codeplug_channel_used(2));
	CHECK(codeplug_channel(1, &c) && strcmp(c.name, "Ch 1") == 0);
	CHECK(codeplug_channel(3, &c) && strcmp(c.name, "Ch 3") == 0);
}

int main(void)
{
	test_virtual_zone();
	test_zones();
	test_fallback();
	test_stored();
	test_builtin();
	test_power_cut();
	test_delete_restart();
	if (failures) {
		printf("m17linkChguardTest: %d failed\n", failures);
		return 1;
	}
	printf("m17linkChguardTest: all passed\n");
	return 0;
}
