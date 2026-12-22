// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1 preferences' storage (core/m17link/m17link_prefs_kv.c) on the real codeplug settings area over a simulated NOR
// flash: kept across a restart, unrelated keys, channels and calibration untouched, unchanged values not rewritten, a
// power cut at every written unit, and a damaged area left alone. HOST
#include <stdio.h>
#include <string.h>
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"
#include "m17link/m17link_prefs.h"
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
#define KV_ADDR		CODEPLUG_KV_ADDR	// the EEPROM image starts at 0
static const hal_flash_map_t map = {
	.settings_addr = 0x11000u, .settings_size = 0x8000u, .journal_addr = 0x19000u,
	.openfw_eeprom = 0x000000u, .openfw_flash = 0x020000u, .openfw_end = FLASH_SIZE,
	.calibration_addr = 0x10000u, .calibration_size = 0x200u,
};
static band_t bands[] = { { 136000000, 174000000, true }, { 400000000, 480000000, true } };
const board_t board = { .name = "test", .bands = bands, .band_count = 2, .power_count = 9, .flash = &sim_flash };

static uint8_t record(uint8_t out[M17L_SET_MAX_BYTES], uint64_t gateway)
{
	m17l_set_t s;
	m17l_set_defaults(&s);
	s.report.gateway = gateway;
	return (uint8_t)m17l_set_encode(&s, M17L_SET_VERSION, out, M17L_SET_MAX_BYTES);
}

static void boot(void)
{
	sim_flash_power_on();
	CHECK(storage_init());
	settings_init();
	codeplug_init();
}

// A stored codeplug with a channel and a settings key that are not ours
static void fresh(void)
{
	sim_flash_create(FLASH_SIZE, &map);
	boot();
	channel_t c;
	memset(&c, 0, sizeof c);
	strcpy(c.name, "Keep");
	c.rx_hz = c.tx_hz = 145500000u;
	c.mode = RADIO_MODE_FM;
	c.bw = RADIO_BW_12K5;
	c.power = CODEPLUG_POWER_DEFAULT;
	c.color_code = 1;
	c.timeslot = 1;
	CHECK(codeplug_set_channel(100, &c));
	CHECK(codeplug_kv_set_u32(CODEPLUG_KEY_ARS_SERVER, 12345u));
}

// The write as the radio does it: queued, then run by the storage task
static bool write_record(const uint8_t *r, uint8_t n)
{
	bool queued = m17l_prefs_port_write(r, n);
	storage_job_poll();
	return queued;
}

static uint64_t stored_gateway(bool *writable)
{
	uint8_t b[M17L_SET_MAX_BYTES];
	int n = m17l_prefs_port_read(b, sizeof b);
	*writable = n >= 0;
	m17l_set_t s;
	if (n <= 0 || m17l_set_decode(b, (size_t)n, &s).result != M17L_SET_OK) {
		return 0;
	}
	return s.report.gateway;
}

static bool others_intact(void)
{
	uint32_t v = 0;
	channel_t c;
	return codeplug_kv_get_id(CODEPLUG_KEY_ARS_SERVER, &v) && v == 12345u && codeplug_channel(100, &c) &&
	       strcmp(c.name, "Keep") == 0;
}

int main(void)
{
	uint8_t a[M17L_SET_MAX_BYTES], cal[0x200], after[0x200];
	bool writable;
	fresh();
	CHECK(board.flash->read(map.calibration_addr, cal, sizeof cal));
	CHECK(stored_gateway(&writable) == 0 && writable);
	uint8_t n = record(a, 1111u);
	CHECK(write_record(a, n) && !m17l_prefs_port_failed());
	boot();
	CHECK(stored_gateway(&writable) == 1111u && others_intact());
	uint32_t units = sim_flash_units();
	CHECK(write_record(a, n));
	CHECK(sim_flash_units() == units);		// unchanged: no flash write
	CHECK(board.flash->read(map.calibration_addr, after, sizeof after) && memcmp(cal, after, sizeof cal) == 0);

	// A power cut at any unit of a change: the old record or the new one, everything else as it was
	n = record(a, 2222u);
	units = sim_flash_units();
	CHECK(write_record(a, n));
	uint32_t total = sim_flash_units() - units;
	unsigned old = 0, neu = 0;
	for (uint32_t cut = 0; cut <= total; cut += cut < 64 || total - cut < 64 ? 1u : 37u) {
		fresh();
		n = record(a, 1111u);
		CHECK(write_record(a, n));
		n = record(a, 2222u);
		sim_flash_cut_after(cut);
		(void)write_record(a, n);
		(void)m17l_prefs_port_failed();
		boot();
		uint64_t g = stored_gateway(&writable);
		old += g == 1111u;
		neu += g == 2222u;
		CHECK((g == 1111u || g == 2222u) && others_intact());
	}
	CHECK(old > 0 && neu > 0);
	printf("m17lPrefsKvTest: %u power cuts (%u old, %u new)\n", old + neu, old, neu);

	// A damaged settings area: read as empty, and not rewritten from here
	fresh();
	uint8_t junk[16];
	memset(junk, 0, sizeof junk);
	CHECK(board.flash->write(KV_ADDR, junk, sizeof junk));
	boot();
	CHECK(stored_gateway(&writable) == 0 && !writable);
	n = record(a, 3333u);
	CHECK(write_record(a, n) && m17l_prefs_port_failed());	// refused again at the time of the write

	// The settings area of a later version: locked, byte for byte as it was
	fresh();
	n = record(a, 1111u);
	CHECK(write_record(a, n) && !m17l_prefs_port_failed());
	uint32_t at = 0;
	for (uint32_t x = 0; x + 4 <= FLASH_SIZE && at == 0; x += SIM_FLASH_SECTOR)
		if (memcmp(sim_flash_data + x, "RFKV", 4) == 0)
			at = x;
	CHECK(at != 0);
	static uint8_t sector[SIM_FLASH_SECTOR];
	sim_flash_data[at + 4] = 9;
	memcpy(sector, sim_flash_data + at, sizeof sector);
	CHECK(m17l_prefs_port_read(a, sizeof a) == M17L_PREFS_LOCKED);
	n = record(a, 2222u);
	CHECK(write_record(a, n) && m17l_prefs_port_failed());
	CHECK(memcmp(sim_flash_data + at, sector, sizeof sector) == 0);

	// The record of the FP2 channel-management branch (version 3 at 0x7D17): read until a new one is written, then left
	fresh();
	m17l_set_t s;
	m17l_set_defaults(&s);
	s.report.gateway = 4444u;
	n = (uint8_t)m17l_set_encode(&s, 3, a, sizeof a);
	CHECK(codeplug_kv_set(0x7D17u, a, n));
	uint8_t b[M17L_SET_MAX_BYTES], old3[M17L_SET_MAX_BYTES];
	int got = m17l_prefs_port_read(b, sizeof b);
	m17l_set_t d;
	CHECK(got == n && m17l_set_decode(b, (size_t)got, &d).result == M17L_SET_MIGRATED && d.report.gateway == 4444u);
	memcpy(old3, a, n);
	uint8_t m = record(a, 5555u);
	CHECK(write_record(a, m) && !m17l_prefs_port_failed());
	boot();
	CHECK(stored_gateway(&writable) == 5555u && writable && others_intact());
	CHECK(codeplug_kv_get(0x7D17u, b, sizeof b) == n && memcmp(b, old3, n) == 0);

	// A value longer than any record: nothing taken, nothing written
	static uint8_t big[M17L_SET_MAX_BYTES + 1];
	CHECK(codeplug_kv_set(0x8D17u, big, sizeof big));
	CHECK(m17l_prefs_port_read(b, sizeof b) == M17L_PREFS_LOCKED);
	CHECK(sim_flash_violations() == 0);
	printf("m17lPrefsKvTest: %d checks, %d failures\n", checks, failures);
	return failures != 0;
}
