// SPDX-License-Identifier: MIT
// FP3 review: a NOR flash for power-cut tests with the DM-32UV's real map (boards/dm32/board.c). Stricter than the tree's
// sim_flash: a cut byte is partly programmed, a cut erase raises random bits, every write outside the radio's own areas is
// counted, and one flash operation can be made to fail while the power stays on. HOST, SYNTHETIC
#ifndef NOR_H
#define NOR_H
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "board.h"

#define NOR_SIZE	0x1000000u
#define NOR_SEC		4096u
#define FLOOR		0x700000u

static uint8_t *nor, *nor_snap;
static uint8_t dirty_sec[NOR_SIZE / NOR_SEC];
static uint64_t nor_units, nor_left;	// units (a programmed byte, an erase) used, and left before the cut
static bool nor_armed, nor_off;
static unsigned nor_torn;		// 0: the cut unit does nothing, 1: partly done, 2: done, then the power goes
static uint32_t nor_bad, nor_noerase;	// operations outside our areas; bits a program could not set
static uint32_t nor_fail_erase = 1;	// one shot: this sector's next erase reports failure (1: none)
static uint32_t nor_worn = 1;		// this sector can never be erased or programmed again (1: none)
static bool nor_failed_now, nor_fail_partial;	// partial: it had begun, the sector is damaged
// The memory-corruption tests: after an erase; before a program (its source buffer); after a read (its destination)
static void (*nor_hook)(uint32_t sector);
static void (*nor_whook)(uint32_t a, uint8_t *b, uint32_t n), (*nor_rhook)(uint32_t a, uint8_t *b, uint32_t n);
static uint32_t rs = 1;
static uint32_t rnd(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }

// Settings ring and journal, the open-firmware EEPROM and flash images, the native area. Not: anything under the floor
// (the calibration page 0x0B3000 is there), 0x710000 (another firmware's calibration copy), the stub's test sectors
static bool ours(uint32_t a, uint32_t n)
{
	uint32_t e = a + n;
	return (a >= 0x700000u && e <= 0x710000u) || (a >= 0x711000u && e <= 0x71B000u) || (a >= 0x720000u && e <= NOR_SIZE);
}
static bool spend(void)
{
	if (nor_armed && nor_left == 0) { nor_off = true; return false; }
	if (nor_armed) nor_left--;
	nor_units++;
	return true;
}
static bool n_init(void) { return true; }
static bool n_read(uint32_t a, void *b, uint32_t n)
{
	if (nor_off || a >= NOR_SIZE || n > NOR_SIZE - a) return false;
	memcpy(b, nor + a, n);
	if (nor_rhook) nor_rhook(a, b, n);
	return true;
}
static bool n_write(uint32_t a, const void *b, uint32_t n)
{
	const uint8_t *p = b;
	if (nor_whook && n > 4) nor_whook(a, (uint8_t *)b, n);	// not the constants
	if (nor_off || a >= NOR_SIZE || n > NOR_SIZE - a) return false;
	if (!ours(a, n)) nor_bad++;
	if (a / NOR_SEC * NOR_SEC == nor_worn) return false;
	for (uint32_t i = 0; i < n; i++) {
		dirty_sec[(a + i) / NOR_SEC] = 1;
		if (!spend()) {
			if (nor_torn == 1) nor[a + i] &= (uint8_t)(p[i] | rnd());
			if (nor_torn == 2) nor[a + i] &= p[i];
			return false;
		}
		if (p[i] & ~nor[a + i]) nor_noerase++;
		nor[a + i] &= p[i];
	}
	return true;
}
static bool n_erase(uint32_t a)
{
	a &= ~(NOR_SEC - 1u);
	if (nor_off || a >= NOR_SIZE) return false;
	if (!ours(a, NOR_SEC)) nor_bad++;
	dirty_sec[a / NOR_SEC] = 1;
	if (a == nor_worn) return false;
	if (a == nor_fail_erase) {
		nor_fail_erase = 1;
		nor_failed_now = true;
		if (nor_fail_partial) for (uint32_t i = 0; i < NOR_SEC; i++) nor[a + i] |= (uint8_t)(rnd() | rnd());
		return false;
	}
	if (!spend()) {
		if (nor_torn == 1) for (uint32_t i = 0; i < NOR_SEC; i++) nor[a + i] |= (uint8_t)(rnd() | (i < NOR_SEC / 2 ? rnd() | rnd() : 0));
		if (nor_torn == 2) memset(nor + a, 0xFF, NOR_SEC);
		return false;
	}
	memset(nor + a, 0xFF, NOR_SEC);
	if (nor_hook) nor_hook(a);
	return true;
}
static const hal_flash_map_t nor_map = {
	.settings_addr = 0x711000u, .settings_size = 0x8000u, .journal_addr = 0x719000u, .openfw_eeprom = 0x700000u,
	.openfw_flash = 0x720000u, .openfw_end = 0xF00000u, .native_addr = 0xF00000u, .native_size = 0x100000u,
};
static hal_flash_t nor_flash = { .init = n_init, .size = NOR_SIZE, .erase_size = NOR_SEC, .read = n_read, .write = n_write,
	.erase = n_erase, .map = &nor_map };
static band_t nor_bands[] = { { 136000000, 174000000, true }, { 400000000, 480000000, true } };
const board_t board = { .name = "dm32", .bands = nor_bands, .band_count = 2, .power_count = 3, .flash = &nor_flash };

static void nor_create(void)
{
	nor = nor ? nor : malloc(NOR_SIZE);
	nor_snap = nor_snap ? nor_snap : malloc(NOR_SIZE);
	memset(nor, 0xFF, NOR_SIZE);
	for (uint32_t i = 0; i < FLOOR; i += 251) nor[i] = (uint8_t)(i >> 8);	// the maker's data
	nor_off = nor_armed = false;
}
static void nor_keep(void) { memcpy(nor_snap, nor, NOR_SIZE); memset(dirty_sec, 0, sizeof dirty_sec); }
static void nor_back(void)
{
	for (uint32_t s = 0; s < NOR_SIZE / NOR_SEC; s++)
		if (dirty_sec[s]) { memcpy(nor + s * NOR_SEC, nor_snap + s * NOR_SEC, NOR_SEC); dirty_sec[s] = 0; }
	nor_off = nor_armed = false;
}
static void nor_cut(uint64_t after, unsigned torn) { nor_armed = true; nor_left = after; nor_torn = torn; }
static void nor_on(void) { nor_off = nor_armed = false; }

void storage_lock(void) {}
void storage_unlock(void) {}
void storage_quick_lock(void) {}
void storage_quick_unlock(void) {}

static int fails;
static char where[160];
#define CHECK(c) do { if (!(c)) { if (fails++ < 12) printf("FAIL line %d: %s  [%s]\n", __LINE__, #c, where); } } while (0)
#endif
