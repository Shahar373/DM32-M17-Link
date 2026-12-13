/* SPDX-License-Identifier: MIT */
/*
 * A log-structured store for one small image (the messenger's, m17l_msgr_save) over a ring of N >= 2 erase sectors,
 * with wear levelling, power-cut recovery and schema migration. It replaces nothing: m17l_store (A/B) stays for
 * comparison and old tests.
 *
 *   sector:  header  { "M17G", generation, erase count, CRC }               16 bytes, written right after the erase
 *   record:  header  { "M17R", sequence, schema << 16 | length, CRC }       16 bytes
 *            payload (length bytes, padded to 4)
 *            commit word 0x00000000 (from erased 0xFFFFFFFF), written last
 *
 * Saving appends a record to the newest sector; when it is full the oldest sector that does not hold the newest
 * record is erased and becomes the newest (a ring: every sector is erased in turn, so the erases spread evenly). A
 * save whose image equals the newest record writes nothing. A record counts only when its commit word is set and its
 * CRC matches, so a power cut at any byte leaves the previous image readable; a torn record or a torn sector header
 * closes that sector for appends and the next save moves on.
 *
 * Schema: each record carries the schema number of its payload. m17l_log_load gives it back; m17l_log_migrate runs the
 * caller's upgrade steps (k -> k + 1) up to the current schema. A store holding a schema newer than the firmware's
 * is reported (M17L_LOG_NEWER) and m17l_log_save refuses to write over it, so a downgrade does not destroy data.
 *
 * Foreign data: when no sector holds a valid header of ours and some byte is not erased (other than a header of ours
 * cut short on a blank sector), the area is someone else's and nothing is erased or written until m17l_log_claim. A
 * blank sector is used without an erase.
 *
 * **No real flash.** The firmware does not open a store on the DM-32UV: no flash area is allocated for it
 * (docs/architecture/STORAGE.md). m17l_area_check is the guard a backend must pass before it may use an area.
 */
#ifndef M17L_LOG_H
#define M17L_LOG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_store.h"   /* m17l_flash_ops_t, m17l_simflash_t */

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_LOG_SEC_HDR 16u
#define M17L_LOG_REC_HDR 16u
#define M17L_LOG_REC_OVERHEAD (M17L_LOG_REC_HDR + 4u)
#define M17L_LOG_MAX_SECTORS 16u

typedef enum {
    M17L_LOG_OK,            /* loaded (or saved) */
    M17L_LOG_EMPTY,         /* nothing stored */
    M17L_LOG_NEWER,         /* the newest record has a schema newer than this firmware's: read only */
    M17L_LOG_TOO_BIG,       /* the image does not fit a sector, or the caller's buffer is too small */
    M17L_LOG_FLASH,         /* a flash operation failed (the previous image is still intact) */
    M17L_LOG_MIGRATE,       /* a migration step failed: nothing was changed */
    M17L_LOG_BAD_AREA,      /* bad geometry */
    M17L_LOG_FOREIGN,       /* the area holds data that is not ours: nothing is written until m17l_log_claim */
} m17l_log_result_t;

typedef struct {
    const m17l_flash_ops_t *f;
    unsigned nsec;
    uint16_t schema;        /* the schema this firmware writes */
    /* from the last scan */
    uint32_t gen[M17L_LOG_MAX_SECTORS];     /* 0: no valid sector header */
    uint32_t erases[M17L_LOG_MAX_SECTORS];
    unsigned head;          /* the newest sector (valid when its gen != 0) */
    size_t head_free;       /* where the next record goes in head; 0: head closed or none */
    unsigned newest_sec;    /* where the newest record lives */
    size_t newest_off;
    uint32_t newest_seq;    /* 0: none */
    uint16_t newest_schema;
    uint16_t newest_len;
    bool foreign;           /* no sector of ours, and bytes that are not blank: someone else's data */
    bool claimed;
    /* counters */
    uint32_t saves, skipped, erases_done, torn_seen;
} m17l_log_t;

/* Scan the area. False on bad geometry (nsec 2..16, sector_size a multiple of 4, >= 64) */
bool m17l_log_open(m17l_log_t *l, const m17l_flash_ops_t *f, unsigned nsec, uint16_t schema);
/* The newest intact image and its schema; OK, EMPTY, NEWER (img holds it all the same) or TOO_BIG */
m17l_log_result_t m17l_log_load(m17l_log_t *l, uint8_t *img, size_t cap, size_t *len, uint16_t *schema);
/* Append one image of the firmware's schema */
m17l_log_result_t m17l_log_save(m17l_log_t *l, const uint8_t *img, size_t len);
/* Allow writes over a foreign area (after the operator has a backup of it). False if it is not foreign */
bool m17l_log_claim(m17l_log_t *l);
/* Lowest and highest erase count over the sectors with a valid header */
void m17l_log_wear(const m17l_log_t *l, uint32_t *min, uint32_t *max);

/* One upgrade step: the image of schema `from` in buf (len bytes, buffer cap) to schema from + 1. Returns the new
 * length, 0 on failure */
typedef size_t (*m17l_log_step_t)(uint8_t *buf, size_t len, size_t cap);
/* Upgrade an image from `schema` to `target` with steps[k] taking k -> k + 1 (steps[0] is schema 0 -> 1). On failure
 * buf may hold a partial result: the caller keeps the stored copy, which is unchanged */
m17l_log_result_t m17l_log_migrate(const m17l_log_step_t *steps, unsigned nsteps, uint16_t schema, uint16_t target,
                                   uint8_t *buf, size_t *len, size_t cap);

/* ---- area guard ------------------------------------------------------------------------------------------------- */
typedef struct {
    uint32_t addr, size;
    const char *what;
} m17l_range_t;

/* May a store use [addr, addr + size) on a flash with this erase size and write floor, given the ranges it must
 * never touch? NULL when yes, else the reason (the first problem found). size 0 is "no area" */
const char *m17l_area_check(uint32_t addr, uint32_t size, uint32_t erase, uint32_t floor, const m17l_range_t *keep,
                            unsigned nkeep);

/* ---- RAM flash model with N sectors and torn erases ------------------------------------------------------------- */
/* Like m17l_simflash_init with nsec sectors (mem: nsec * sector_size). An erase uses up one unit of cut_after; a cut
 * there leaves the sector half erased (its first half 0xFF, the rest as it was) */
void m17l_simflash_init_n(m17l_simflash_t *s, uint8_t *mem, size_t sector_size, unsigned nsec);
/* Erases per sector since init (sector < 16) */
uint32_t m17l_simflash_erases(const m17l_simflash_t *s, unsigned sector);

#ifdef __cplusplus
}
#endif
#endif
