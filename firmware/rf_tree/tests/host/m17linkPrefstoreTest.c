// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1: the settings record in the codeplug settings area (core/codeplug/m17link_prefstore.c), on the real codeplug
// over a simulated NOR flash: kept across a restart, a power cut at every unit of a write leaves the old record or the
// new one, channels, other keys and calibration untouched, no flash wear where nothing changes. HOST, SYNTHETIC
#include <stdio.h>
#include <string.h>
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"
#include "codeplug/m17link_prefstore.h"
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
#define CAL		0x10000u
#define CAL_SIZE	0x200u
#define OTHER_KEY	0x0001u

static const hal_flash_map_t map = {
	.settings_addr = 0x11000u, .settings_size = 0x8000u, .journal_addr = 0x19000u,
	.openfw_eeprom = 0, .openfw_flash = 0x020000u, .openfw_end = FLASH_SIZE,
	.calibration_addr = CAL, .calibration_size = CAL_SIZE,
};

static band_t bands[] = { { 136000000, 174000000, true }, { 400000000, 480000000, true } };

const board_t board = { .name = "test", .bands = bands, .band_count = 2, .power_count = 9, .flash = &sim_flash };

static const uint8_t OLD[5] = { 1, 2, 3, 4, 5 }, NEW[7] = { 9, 8, 7, 6, 5, 4, 3 };
static uint8_t cal[CAL_SIZE];

static void boot(void)
{
	sim_flash_power_on();
	CHECK(storage_init());
	settings_init();
	codeplug_init();
}

static void fresh(void)
{
	sim_flash_create(FLASH_SIZE, &map);
	for (unsigned i = 0; i < CAL_SIZE; i++)
		sim_flash_data[CAL + i] = cal[i] = (uint8_t)(i * 7u + 1u);
	CHECK(storage_init());
	settings_init();
	codeplug_init();
	channel_t c;
	memset(&c, 0, sizeof c);
	strcpy(c.name, "Keep me");
	c.rx_hz = c.tx_hz = 145500000;
	c.mode = RADIO_MODE_FM;
	c.power = CODEPLUG_POWER_DEFAULT;
	CHECK(codeplug_set_channel(1, &c));
	CHECK(codeplug_kv_set_u32(OTHER_KEY, 1234));
}

static void untouched(void)
{
	channel_t c;
	uint8_t v[8];
	CHECK(codeplug_channel(1, &c) && strcmp(c.name, "Keep me") == 0);
	CHECK(codeplug_kv_get(OTHER_KEY, v, sizeof v) == 4 && v[0] == (1234 & 0xFF) && v[1] == 1234 >> 8);
	CHECK(memcmp(sim_flash_data + CAL, cal, CAL_SIZE) == 0);
}

static int stored(uint8_t *buf)
{
	return m17link_prefstore_read(buf, 128);
}

static void test_store(void)
{
	uint8_t buf[128];
	fresh();
	CHECK(stored(buf) == 0);
	CHECK(m17link_prefstore_write(OLD, sizeof OLD));
	CHECK(stored(buf) == sizeof OLD && memcmp(buf, OLD, sizeof OLD) == 0);
	uint32_t units = sim_flash_units();
	CHECK(m17link_prefstore_write(OLD, sizeof OLD));	// the same record again
	CHECK(sim_flash_units() == units);			// nothing programmed or erased
	CHECK(m17link_prefstore_write(NEW, sizeof NEW));
	boot();
	CHECK(stored(buf) == sizeof NEW && memcmp(buf, NEW, sizeof NEW) == 0);
	untouched();
	uint8_t small[3];
	CHECK(m17link_prefstore_read(small, sizeof small) == M17LINK_PREFS_LOCKED);	// too long for the reader
}

static void test_power_cut(void)
{
	uint8_t buf[128];
	fresh();
	CHECK(m17link_prefstore_write(OLD, sizeof OLD));
	uint32_t before = sim_flash_units();
	CHECK(m17link_prefstore_write(NEW, sizeof NEW));
	uint32_t total = sim_flash_units() - before;
	unsigned old = 0, neu = 0, step = total > 600 ? total / 600 : 1;
	for (uint32_t cut = 1; cut <= total; cut += cut < 16 || cut + 16 > total ? 1 : step) {
		fresh();
		CHECK(m17link_prefstore_write(OLD, sizeof OLD));
		sim_flash_cut_after(cut);
		(void)m17link_prefstore_write(NEW, sizeof NEW);
		sim_flash_cut_after(0);
		boot();
		int n = stored(buf);
		if (n == sizeof OLD && memcmp(buf, OLD, sizeof OLD) == 0)
			old++;
		else if (n == sizeof NEW && memcmp(buf, NEW, sizeof NEW) == 0)
			neu++;
		else {
			printf("FAIL cut after %u of %u units: %d\n", (unsigned)cut, (unsigned)total, n);
			failures++;
		}
		untouched();
	}
	CHECK(old > 0 && neu > 0);
}

// The area of a later version, or unreadable: read as locked, never written
static void test_locked(void)
{
	uint8_t buf[128], sector[SIM_FLASH_SECTOR];
	fresh();
	CHECK(m17link_prefstore_write(OLD, sizeof OLD));
	uint32_t at = 0;
	for (uint32_t a = 0; a + 4 <= FLASH_SIZE && at == 0; a += SIM_FLASH_SECTOR)
		if (memcmp(sim_flash_data + a, "RFKV", 4) == 0)
			at = a;
	CHECK(at != 0);
	sim_flash_data[at + 4] = 9;	// its version
	memcpy(sector, sim_flash_data + at, sizeof sector);
	CHECK(stored(buf) == M17LINK_PREFS_LOCKED);
	CHECK(!m17link_prefstore_write(NEW, sizeof NEW));
	CHECK(memcmp(sim_flash_data + at, sector, sizeof sector) == 0);
	sim_flash_data[at + 4] = 0;	// no version: corrupt
	CHECK(stored(buf) == M17LINK_PREFS_LOCKED);
	CHECK(!m17link_prefstore_write(NEW, sizeof NEW));
}

int main(void)
{
	test_store();
	test_power_cut();
	test_locked();
	if (failures) {
		printf("m17linkPrefstoreTest: %d failed\n", failures);
		return 1;
	}
	printf("m17linkPrefstoreTest: all passed\n");
	return 0;
}
