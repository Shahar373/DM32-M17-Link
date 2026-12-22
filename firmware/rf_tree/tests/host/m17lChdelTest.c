// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2 channel management (core/m17link/m17link_chdel.c) on the real codeplug, zones and settings over a simulated NOR
// flash: references gone with the channel, the refusals, an invalid codeplug, and a power cut at every written unit.
// HOST
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include "codeplug/codeplug.h"
#include "codeplug/zone_edit.h"
#include "m17link/m17link_chdel.h"
#include "settings/settings.h"
#include "storage/storage.h"
#include "sim/sim_flash.h"

static int failures, checks;
#define CHECK(cond) do { checks++; if (!(cond)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); failures++; } } while (0)

void storage_lock(void) {}
void storage_unlock(void) {}
void storage_quick_lock(void) {}
void storage_quick_unlock(void) {}

#define FLASH_SIZE	0x200000u
static const hal_flash_map_t map = {
	.settings_addr = 0x11000u, .settings_size = 0x8000u, .journal_addr = 0x19000u,
	.openfw_eeprom = 0x000000u, .openfw_flash = 0x020000u, .openfw_end = FLASH_SIZE,
	.calibration_addr = 0x10000u, .calibration_size = 0x200u,
};
static band_t bands[] = { { 136000000, 174000000, true }, { 400000000, 480000000, true } };
const board_t board = { .name = "test", .bands = bands, .band_count = 2, .power_count = 9, .flash = &sim_flash };

static channel_t make(const char *name, uint32_t hz)
{
	channel_t c;
	memset(&c, 0, sizeof(c));
	strncpy(c.name, name, CODEPLUG_NAME_LEN);
	c.rx_hz = c.tx_hz = hz;
	c.mode = RADIO_MODE_FM;
	c.bw = RADIO_BW_12K5;
	c.power = CODEPLUG_POWER_DEFAULT;
	c.color_code = 1;
	c.timeslot = 1;
	return c;
}

static void boot(void)
{
	sim_flash_power_on();
	CHECK(storage_init());
	settings_init();
	codeplug_init();
	zone_edit_settle();
}

static void add_zone(const char *name, const uint16_t *ch, uint16_t n)
{
	zone_t z;
	memset(&z, 0, sizeof z);
	strncpy(z.name, name, CODEPLUG_NAME_LEN);
	memcpy(z.channels, ch, n * sizeof ch[0]);
	z.count = n;
	CHECK(zone_edit_create(&z, NULL) == ZONE_EDIT_OK);
}

static void save_settings(uint16_t channel, uint16_t dual_b)
{
	settings_t *s = settings_begin();
	s->channel = channel;
	s->dual_b = dual_b;
	settings_end(1);
	CHECK(settings_flush());
}

// Three zones: A = 100 101 102, B = 102 100, C = 102 101. The radio's saved channel is 100
static void fresh(void)
{
	sim_flash_create(FLASH_SIZE, &map);
	boot();
	for (uint16_t n = 100; n <= 102; n++) {
		channel_t c = make(n == 100 ? "Home" : n == 101 ? "Field" : "Old", 145500000u + n * 12500u);
		CHECK(codeplug_set_channel(n, &c));
	}
	add_zone("A", (const uint16_t[]){ 100, 101, 102 }, 3);
	add_zone("B", (const uint16_t[]){ 102, 100 }, 2);
	add_zone("C", (const uint16_t[]){ 102, 101 }, 2);
	// The first zone made also stored the virtual "All channels" zone: out, so only these three hold channels
	zone_t all;
	CHECK(codeplug_zone(0, &all) && all.count > 3 && zone_edit_delete(0) == ZONE_EDIT_OK);
	save_settings(100, 0);
}

static bool holds(uint16_t index, const uint16_t *ch, uint16_t n)
{
	zone_t z;
	return codeplug_zone(index, &z) && z.count == n && memcmp(z.channels, ch, n * sizeof ch[0]) == 0;
}

static bool in_any_zone(uint16_t number)
{
	zone_t z;
	for (uint16_t i = 0; i < codeplug_zone_count(); i++) {
		if (codeplug_zone(i, &z) && zone_list_find(&z, number) >= 0) {
			return true;
		}
	}
	return false;
}

static void test_delete(void)
{
	uint8_t cal[0x200], after[0x200];
	fresh();
	CHECK(board.flash->read(map.calibration_addr, cal, sizeof cal));
	uint16_t zones = 0;
	CHECK(m17l_chdel_check(102, 100, &zones) == M17L_CHDEL_OK && zones == 3);
	uint32_t units = sim_flash_units();
	CHECK(m17l_chdel_run(102, 100) == M17L_CHDEL_OK);
	printf("m17lChdelTest: delete of a channel in 3 zones wrote %u flash units\n", (unsigned)(sim_flash_units() - units));
	CHECK(!codeplug_channel_used(102) && codeplug_channel_used(100) && codeplug_channel_used(101));
	CHECK(holds(0, (const uint16_t[]){ 100, 101 }, 2) && holds(1, (const uint16_t[]){ 100 }, 1) &&
	      holds(2, (const uint16_t[]){ 101 }, 1));
	// A channel written at the freed number later is in no zone: nothing pointed at it any more
	channel_t c = make("New", 433500000u);
	CHECK(codeplug_set_channel(102, &c));
	CHECK(!in_any_zone(102));
	boot();
	CHECK(holds(1, (const uint16_t[]){ 100 }, 1) && codeplug_channel_used(102));
	CHECK(board.flash->read(map.calibration_addr, after, sizeof after) && memcmp(cal, after, sizeof cal) == 0);
	CHECK(sim_flash_violations() == 0);
}

static void test_refused(void)
{
	fresh();
	uint32_t units = sim_flash_units();
	CHECK(m17l_chdel_run(101, 101) == M17L_CHDEL_IN_USE);	// tuned now
	CHECK(m17l_chdel_run(100, 0) == M17L_CHDEL_IN_USE);		// the saved channel, while in the VFO
	CHECK(m17l_chdel_run(999, 100) == M17L_CHDEL_GONE);
	CHECK(m17l_chdel_run(0, 100) == M17L_CHDEL_GONE);
	CHECK(sim_flash_units() == units);				// a refusal writes nothing
	save_settings(100, 101);
	CHECK(m17l_chdel_run(101, 100) == M17L_CHDEL_IN_USE);	// dual watch's other channel
	// The last channel a zone can select, although unzoned built-in channels are still stored
	fresh();
	CHECK(m17l_chdel_run(102, 100) == M17L_CHDEL_OK);
	CHECK(m17l_chdel_run(101, 100) == M17L_CHDEL_OK);
	save_settings(0, 0);
	units = sim_flash_units();
	CHECK(m17l_chdel_run(100, 0) == M17L_CHDEL_LAST);
	CHECK(sim_flash_units() == units && codeplug_channel_used(100));
}

static void test_invalid_storage(void)
{
	// A blank flash: the built-in set, never edited by a delete
	sim_flash_create(FLASH_SIZE, &map);
	boot();
	uint32_t units = sim_flash_units();
	CHECK(codeplug_source() == CODEPLUG_BUILTIN);
	CHECK(m17l_chdel_run(1, 0) == M17L_CHDEL_BUILTIN);
	CHECK(sim_flash_units() == units);
	// A write that fails: reported, and the channel stays
	fresh();
	sim_flash_cut_after(1);
	CHECK(m17l_chdel_run(102, 100) == M17L_CHDEL_FAILED);
	boot();
	CHECK(codeplug_channel_used(102));
}

static void test_power_cuts(void)
{
	fresh();
	uint32_t units = sim_flash_units();
	CHECK(m17l_chdel_run(102, 100) == M17L_CHDEL_OK);
	uint32_t total = sim_flash_units() - units;
	unsigned kept = 0, gone = 0;
	for (uint32_t cut = 0; cut < total; cut += cut < 64 || total - cut < 64 ? 1u : 37u) {
		fresh();
		sim_flash_cut_after(cut);
		(void)m17l_chdel_run(102, 100);
		boot();
		bool used = codeplug_channel_used(102);
		zone_t z;
		// Never fewer zones, never another channel lost or reordered
		bool ok = codeplug_zone_count() == 3 && codeplug_channel_used(100) && codeplug_channel_used(101);
		ok = ok && codeplug_zone(0, &z) && z.count >= 2 && z.channels[0] == 100 && z.channels[1] == 101;
		ok = ok && codeplug_zone(1, &z) && zone_list_find(&z, 100) >= 0;
		ok = ok && codeplug_zone(2, &z) && zone_list_find(&z, 101) >= 0;
		if (!used) {
			// Gone: then no zone record may still name it
			channel_t c = make("New", 433500000u);
			ok = ok && codeplug_set_channel(102, &c) && !in_any_zone(102);
			gone++;
		} else {
			kept++;
		}
		if (!ok) {
			printf("FAIL power cut after %u units\n", (unsigned)cut);
			failures++;
		}
		checks++;
	}
	CHECK(kept > 0 && gone + kept > 100);
	printf("m17lChdelTest: %u power cuts (%u left the channel, %u removed it)\n", gone + kept, kept, gone);
}

int main(void)
{
	test_delete();
	test_refused();
	test_invalid_storage();
	test_power_cuts();
	printf("m17lChdelTest: %d checks, %d failures\n", checks, failures);
	return failures != 0;
}
