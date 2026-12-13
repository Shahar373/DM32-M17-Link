// SPDX-License-Identifier: MIT
// The messenger's persistent store on RadioFoundry's data flash: m17l_log over an area RadioFoundry allocates.
//
// **Disabled.** Compiled only with CONFIG_M17LINK_PERSIST=1, which no build profile sets, and even then it stays in
// RAM until all of these hold (docs/architecture/STORAGE.md):
//   - the board names an area for it (M17L_PERSIST_ADDR / _SIZE; 0 on the DM-32UV today: RadioFoundry's map has no
//     free area, and an address that merely reads blank is not proven unused);
//   - the area passes m17l_area_check: aligned, 2..16 erase units, at or above the write floor, clear of the factory
//     calibration, the calibration copy, the settings ring, the journal, the satellite and stub areas, the
//     open-firmware images and the native codeplug (the ranges come from the board's hal_flash_map_t);
//   - RadioFoundry's storage is ready and its region is ours (storage_region() == STORAGE_REGION_OURS);
//   - the area is not foreign to m17l_log (someone else's bytes), unless the operator claimed it after a backup.
// Every flash operation goes through storage_lock(), like the settings and the codeplug.
#if CONFIG_M17LINK_PERSIST

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "board.h"
#include "storage/storage.h"
#include "m17l_log.h"
#include "m17l_rf_apps.h"

#ifndef M17L_PERSIST_ADDR
#define M17L_PERSIST_ADDR 0u        // no area: see above
#endif
#ifndef M17L_PERSIST_SIZE
#define M17L_PERSIST_SIZE 0u
#endif
#ifndef M17L_PERSIST_FLOOR
#define M17L_PERSIST_FLOOR 0x700000u    // the DM-32UV's write floor (hardware-dm32.md 10.1)
#endif
#define M17L_PERSIST_SCHEMA 1u          // m17l_msgr image version 1

static m17l_log_t lg;
static m17l_flash_ops_t fops;
static const char *why = "not started";

static uint32_t sec_addr(unsigned s) { return M17L_PERSIST_ADDR + s * STORAGE_SECTOR; }

static bool f_erase(void *ctx, unsigned s)
{
	(void)ctx;
	storage_lock();
	bool ok = board.flash->erase(sec_addr(s));
	storage_unlock();
	return ok;
}

static bool f_program(void *ctx, unsigned s, size_t off, const uint8_t *d, size_t n)
{
	(void)ctx;
	storage_lock();
	bool ok = board.flash->write(sec_addr(s) + (uint32_t)off, d, (uint32_t)n);
	storage_unlock();
	return ok;
}

static bool f_read(void *ctx, unsigned s, size_t off, uint8_t *d, size_t n)
{
	(void)ctx;
	storage_lock();
	bool ok = board.flash->read(sec_addr(s) + (uint32_t)off, d, (uint32_t)n);
	storage_unlock();
	return ok;
}

// NULL when the store is open, else why it stays in RAM (for Health: health.storage_why)
const char *m17l_rf_store_why(void) { return why; }

bool m17l_rf_store_start(void)
{
	const hal_flash_map_t *m = storage_map();
	if (board.flash == NULL || m == NULL || !storage_ready() || storage_region() != STORAGE_REGION_OURS) {
		why = "RadioFoundry storage not ready or region not ours";
		return false;
	}
	const m17l_range_t keep[] = {
		{ 0x001000u, 0x0C8000u, "factory calibration area" },   // vendor layout, the page at 0x0B3000
		{ m->settings_addr, m->settings_size, "settings ring" },
		{ m->journal_addr, 2u * STORAGE_SECTOR, "sector journal" },
		{ m->satellite_addr, m->satellite_size, "satellite snapshots" },
		{ m->openfw_eeprom, 0x10000u, "open-firmware EEPROM image" },
		// the calibration copy, satellite and stub write-test areas and anything else between the EEPROM image and the
		// flash image: RadioFoundry's, whatever the map lists
		{ m->openfw_eeprom, m->openfw_flash - m->openfw_eeprom, "RadioFoundry areas 0x700000-0x71FFFF" },
		{ m->openfw_flash, m->openfw_end - m->openfw_flash, "open-firmware flash image" },
		{ m->calibration_addr, m->calibration_size, "calibration window" },
		{ m->native_addr, m->native_size, "native codeplug" },
		{ m->staging_addr, m->staging_size, "codeplug staging" },
	};
	why = m17l_area_check(M17L_PERSIST_ADDR, M17L_PERSIST_SIZE, STORAGE_SECTOR, M17L_PERSIST_FLOOR, keep,
			      (unsigned)(sizeof keep / sizeof keep[0]));
	if (why != NULL)
		return false;
	const uint32_t end = (uint32_t)M17L_PERSIST_ADDR + (uint32_t)M17L_PERSIST_SIZE;
	if (end > board.flash->size) {
		why = "past the end of the chip";
		return false;
	}
	fops = (m17l_flash_ops_t){ f_erase, f_program, f_read, STORAGE_SECTOR, NULL };
	if (!m17l_log_open(&lg, &fops, M17L_PERSIST_SIZE / STORAGE_SECTOR, M17L_PERSIST_SCHEMA)) {
		why = "bad geometry";
		return false;
	}
	if (lg.foreign) {
		why = "area holds someone else's data";
		return false;
	}
	why = NULL;
	return true;
}

// m17l_apps_ops_t.load / .save
bool m17l_rf_store_load(void *ctx, uint8_t *img, size_t cap, size_t *len)
{
	(void)ctx;
	uint16_t schema = 0;
	if (why != NULL)
		return false;
	// schema 1 is the first: no upgrade steps yet. A newer schema (a downgrade) is not loaded and not overwritten
	return m17l_log_load(&lg, img, cap, len, &schema) == M17L_LOG_OK && schema == M17L_PERSIST_SCHEMA;
}

bool m17l_rf_store_save(void *ctx, const uint8_t *img, size_t len)
{
	(void)ctx;
	return why == NULL && m17l_log_save(&lg, img, len) == M17L_LOG_OK;
}

#endif
