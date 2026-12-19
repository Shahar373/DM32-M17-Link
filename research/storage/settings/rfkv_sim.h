/* SPDX-License-Identifier: MIT */
/* A SIMULATED copy of the documented RFKV rewrite (RadioFoundry core/codeplug/codeplug_kv.c, core/storage/storage.c):
 * one 4 KiB sector of keyed entries rewritten as a whole through a sector journal. The sequence mirrors
 * storage_sector_write(): erase J1, program J1, check, erase the journal header, program it, erase the target,
 * program the target, verify, program the done flag. Everything lives in RAM: no physical flash is touched.
 * The on-flash header here is this simulation's own (not the real magic), it models behavior, not bytes.
 * NOR rules: a program only clears bits; an erase sets 0xFF; a cut inside an operation leaves it partly done. */
#ifndef RFKV_SIM_H
#define RFKV_SIM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17set.h"

#define RFKV_SECTOR 4096u
#define RFKV_ERASE_MS_MAX 400u     /* planning figure from the datasheet class, NOT measured on this radio */
#define RFKV_PAGE_MS_MAX 3u

typedef struct {
    uint8_t main[RFKV_SECTOR];     /* 0x70E000: the RFKV area */
    uint8_t jhdr[RFKV_SECTOR];     /* journal header sector */
    uint8_t j1[RFKV_SECTOR];       /* journal data sector */
    long ops;                      /* flash operations since reset (each erase, each page program) */
    long cut_at;                   /* -1: never; otherwise the power fails inside operation number cut_at */
    bool cut;                      /* the power failed: nothing more is applied until rfkv_sim_power_on() */
    uint32_t seed;
    unsigned erases, pages;        /* counters of the last rfkv_sim_set() */
    uint32_t busy_ms_max;          /* worst-case time the shared flash lock is held by the last set */
    uint32_t newer_version;        /* test hook: nonzero makes the area read as a newer layout */
} rfkv_sim_t;

void rfkv_sim_init(rfkv_sim_t *f);                       /* blank area, blank journal */
void rfkv_sim_power_on(rfkv_sim_t *f);                   /* replays an interrupted journal like storage's replay() */
/* Entries of other owners, written the way RadioFoundry would (for the shared-sector tests) */
int rfkv_sim_put(rfkv_sim_t *f, uint16_t key, const uint8_t *val, size_t len);
int rfkv_sim_get(rfkv_sim_t *f, uint16_t key, uint8_t *buf, size_t cap, size_t *len);
size_t rfkv_sim_count(rfkv_sim_t *f);                    /* entries; (size_t)-1 if the area is not valid */
bool rfkv_sim_valid(const rfkv_sim_t *f);
m17set_kv_t rfkv_sim_kv(rfkv_sim_t *f);                  /* the get/set pair the settings module uses */

#endif
