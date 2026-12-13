/* SPDX-License-Identifier: MIT */
/*
 * A two-sector (A/B) record store for one small image (the messenger's, m17l_msgr_save), written so that a power
 * cut at any point leaves the previous image readable: the new copy goes to the older sector, its header last.
 *
 * **Simulated only.** The firmware does not call this with real flash: no DM-32UV flash region has been approved for
 * it (docs/architecture/MESSENGER.md, "Storage": factory calibration at 0x0B3000, the codeplug and the recovery areas
 * must never be touched, and an address that merely looks unused is not safe). m17l_simflash is the RAM flash model
 * (erase to 0xFF, programming only clears bits, optional power cut after N byte writes) used by the host tests.
 */
#ifndef M17L_STORE_H
#define M17L_STORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    bool (*erase)(void *ctx, unsigned sector);
    bool (*program)(void *ctx, unsigned sector, size_t off, const uint8_t *data, size_t len);
    bool (*read)(void *ctx, unsigned sector, size_t off, uint8_t *data, size_t len);
    size_t sector_size;
    void *ctx;
} m17l_flash_ops_t;

#define M17L_STORE_HDR 16u

/* Write one image (len <= sector_size - 16). False: a flash operation failed (the older copy is still intact) */
bool m17l_store_save(const m17l_flash_ops_t *f, const uint8_t *img, size_t len);
/* The newest intact image: its length (0: none). cap too small also gives 0 */
size_t m17l_store_load(const m17l_flash_ops_t *f, uint8_t *img, size_t cap);

/* ---- the RAM flash model --------------------------------------------------------------------------------------- */
typedef struct {
    uint8_t *mem;           /* nsec * sector_size bytes */
    size_t sector_size;
    unsigned nsec;          /* 2 from m17l_simflash_init; m17l_simflash_init_n (m17l_log.h) sets others */
    long cut_after;         /* < 0: never; else the byte writes left before the power goes */
    bool dead;              /* the power went: every later operation fails */
    unsigned erases, programs;
    uint32_t sec_erases[16];
} m17l_simflash_t;

void m17l_simflash_init(m17l_simflash_t *s, uint8_t *mem, size_t sector_size);
m17l_flash_ops_t m17l_simflash_ops(m17l_simflash_t *s);

#ifdef __cplusplus
}
#endif
#endif
