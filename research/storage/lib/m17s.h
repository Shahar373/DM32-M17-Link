/* SPDX-License-Identifier: MIT */
/*
 * m17s: a small portable record store for NOR-like flash (research, Phase 18A).
 *
 * RESEARCH CODE. It is not linked into any firmware image and has no driver for real flash. It runs on the host
 * against the synthetic flash in m17s_sim.c. Physical access is behind m17s_dev_t, so the store never knows what the
 * medium is.
 *
 * Container format "M17P" version 1 (docs/phase18a/STORAGE_ARCHITECTURE.md):
 *
 *   sector: header (24 B, written only after the erase has been read back blank)
 *             magic "M17P" | fmt | align_log2 | sector_log2 | 0xFF | erase count | seq floor | 0xFFFFFFFF | CRC-32
 *           records, appended in order, each starting on a program-unit boundary
 *
 *   record: header (24 B, rounded up to the program unit)
 *             magic 5A C3 | type | ver | id | seq | len | flags | 0xFF | payload CRC-32 | header CRC-32
 *           payload (len bytes, padded to the program unit)
 *           commit unit   (max(4, unit) bytes): programmed to 0x00 after the header and payload are written
 *           obsolete unit (same size): programmed to 0x00 when a newer copy or a deletion replaces the record
 *
 * A record counts when its header CRC, payload CRC and commit unit are good and its obsolete unit is still erased.
 * An update writes the new record, commits it, then marks the old one obsolete; a delete only marks it obsolete.
 * At mount, duplicates of one key (a power cut between the two steps, or a garbage-collection copy cut short) are
 * resolved: the highest sequence number wins and the rest are marked obsolete.
 *
 * Memory: one m17s_t (see M17S_MAX_SECTORS) and a caller-supplied work buffer used only inside m17s_mount and the
 * garbage collector. No heap. Stack per call is bounded (64-byte copy chunks).
 */
#ifndef M17S_H
#define M17S_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17S_MAX_SECTORS
#define M17S_MAX_SECTORS 64u        /* RAM: 12 B per sector */
#endif
#ifndef M17S_MAX_CATS
#define M17S_MAX_CATS 16u           /* quota categories */
#endif

#if defined(__GNUC__) || defined(__clang__)
#define M17S_NOINLINE __attribute__((noinline))
#else
#define M17S_NOINLINE
#endif

#define M17S_FMT 1u
#define M17S_SEC_MAGIC 0x5037314Du  /* bytes "M17P" */
#define M17S_REC_MAGIC 0xC35Au      /* bytes 5A C3 */
#define M17S_SEC_HDR 24u
#define M17S_REC_HDR 24u

#define M17S_T_NONE 0x00u           /* reserved */
#define M17S_T_CHUNK 0xFEu          /* internal: a blob chunk; ver holds the blob's meta type, id = blob id << 8 | n */
#define M17S_T_ANY 0xFFu            /* reserved: "every type" in m17s_iter */

#define M17S_F_COPY 0x02u           /* written by the garbage collector (same seq as the original) */
#define M17S_F_BLOB 0x04u           /* a blob's meta record: its chunks belong to it */

typedef enum {
    M17S_OK = 0,
    M17S_ERR_IO = -1,       /* the device refused or failed an operation */
    M17S_ERR_CORRUPT = -2,  /* a record failed its check while being read */
    M17S_ERR_NOENT = -3,
    M17S_ERR_FULL = -4,     /* no room even after garbage collection */
    M17S_ERR_QUOTA = -5,    /* the category's quota would be exceeded */
    M17S_ERR_INVAL = -6,
    M17S_ERR_TOOBIG = -7,   /* the payload does not fit one record, or the caller's buffer is too small */
    M17S_ERR_FOREIGN = -8,  /* the area holds data that is not ours: nothing is written until m17s_format */
    M17S_ERR_NEWER = -9,    /* a newer container format: read only */
    M17S_ERR_RDONLY = -10,
    M17S_ERR_BUSY = -11,    /* a blob is open */
    M17S_ERR_EXIST = -12,
} m17s_err_t;

/* Physical access. Offsets are relative to the start of the area. Each returns 0 on success. */
typedef struct {
    void *ctx;
    uint32_t sector_size;   /* erase unit, a power of two, 512 .. 32768 */
    uint32_t sector_count;  /* 3 .. M17S_MAX_SECTORS */
    uint32_t prog_unit;     /* smallest program unit and alignment: 1, 2, 4, 8 or 16 */
    uint32_t page_size;     /* a program must not cross a page boundary (256 on SPI NOR); the store splits writes */
    int (*read)(void *ctx, uint32_t off, void *buf, uint32_t len);
    int (*prog)(void *ctx, uint32_t off, const void *buf, uint32_t len);
    int (*erase)(void *ctx, uint32_t sector);
} m17s_dev_t;

typedef struct {
    uint8_t type;           /* M17S_T_NONE ends the table */
    uint32_t quota;         /* bytes of flash (records with overhead) this type may use; 0 = no quota */
} m17s_cat_t;

typedef struct {
    const m17s_cat_t *cats; /* NULL or a table ended by type 0, at most M17S_MAX_CATS entries */
    bool read_only;         /* mount without writing anything (no recovery writes) */
    bool verify_writes;     /* read every record back after programming it */
    uint16_t wear_delta;    /* static wear levelling once max-min erase count exceeds this (0 = 16) */
    void *work;             /* scratch for mount and GC: at least 512 bytes, 4-byte aligned */
    uint32_t work_size;
} m17s_cfg_t;

typedef struct {
    uint32_t mounts, torn_records, corrupt_records, resyncs, dup_resolved, orphans_dropped, dirty_sectors;
    uint32_t gc_runs, gc_copied_records, gc_copied_bytes, gc_lost_records, erases, erase_retries, bad_sectors;
    uint32_t head_moves;    /* the head moved to an older sector's clean tail to unblock garbage collection */
    uint32_t programs, writes_skipped_same, verify_failures;
    uint64_t bytes_programmed, user_bytes;  /* write amplification = bytes_programmed / user_bytes */
    uint32_t mount_reads;                   /* bytes read by the last mount */
} m17s_stats_t;

typedef struct {
    uint32_t erase;         /* erase count (from the sector header; estimated when the header was lost) */
    uint16_t woff;          /* next append offset (sector_size: closed) */
    uint16_t live;          /* bytes of live records */
    uint8_t state;
} m17s_sec_t;

typedef struct {
    const m17s_dev_t *dev;
    m17s_cfg_t cfg;
    uint32_t data0;         /* first record offset in a sector */
    uint32_t cu;            /* commit / obsolete unit size */
    uint32_t next_seq;
    uint32_t live_total;    /* bytes of live records, overhead included */
    uint32_t limit;         /* live_total may not exceed this */
    uint16_t head;
    uint16_t nfree;
    bool foreign, newer, rdonly, mounted;
    uint32_t blob_id;       /* open blob (0: none) */
    uint8_t blob_type;
    uint16_t blob_chunks;
    uint32_t blob_total, blob_crc;
    uint8_t cat_type[M17S_MAX_CATS];
    uint32_t cat_quota[M17S_MAX_CATS];
    uint32_t cat_live[M17S_MAX_CATS + 1];   /* the last slot counts types without a category */
    m17s_sec_t sec[M17S_MAX_SECTORS];
    m17s_stats_t st;
} m17s_t;

/* What iteration and lookup report about a live record */
typedef struct {
    uint8_t type, ver, flags;
    uint32_t id, seq;
    uint16_t len;
    uint32_t addr;          /* the record's offset in the area */
} m17s_info_t;

typedef int (*m17s_iter_cb)(void *ctx, const m17s_info_t *info);   /* return nonzero to stop */

/* Mount: scan, recover, resolve duplicates, drop orphan blob chunks, restore a free sector. M17S_ERR_FOREIGN if the
 * area holds someone else's data, M17S_ERR_NEWER if it holds a newer format (then mounted read only). */
int m17s_mount(m17s_t *s, const m17s_dev_t *dev, const m17s_cfg_t *cfg);
/* Erase every sector and write fresh headers: the only call that writes over foreign data */
int m17s_format(m17s_t *s, const m17s_dev_t *dev, const m17s_cfg_t *cfg);

int m17s_put(m17s_t *s, uint8_t type, uint32_t id, uint8_t ver, const void *data, uint16_t len);
int m17s_get(m17s_t *s, uint8_t type, uint32_t id, void *buf, uint16_t cap, uint16_t *len, uint8_t *ver);
int m17s_find(m17s_t *s, uint8_t type, uint32_t id, m17s_info_t *info);
int m17s_read(m17s_t *s, const m17s_info_t *info, void *buf, uint16_t cap);
int m17s_del(m17s_t *s, uint8_t type, uint32_t id);
/* Every live record of a type (M17S_T_ANY: every type), in physical order. Returns the number visited, or an error */
int m17s_iter(m17s_t *s, uint8_t type, m17s_iter_cb cb, void *ctx);

/* Blobs (voice recordings): chunks written as they come, then a meta record commits the whole. A blob without its
 * meta record (a power cut while recording) is dropped at the next mount. */
int m17s_blob_begin(m17s_t *s, uint8_t meta_type, uint32_t id);  /* id < 2^24 */
int m17s_blob_append(m17s_t *s, const void *data, uint16_t len);
int m17s_blob_commit(m17s_t *s, uint8_t ver, const void *meta, uint16_t meta_len);
int m17s_blob_abort(m17s_t *s);
/* Read len bytes at offset off of a committed blob; *meta_len gets the caller's meta (optional) */
int m17s_blob_read(m17s_t *s, uint8_t meta_type, uint32_t id, uint32_t off, void *buf, uint32_t len);
int m17s_blob_size(m17s_t *s, uint8_t meta_type, uint32_t id, uint32_t *total);
int m17s_blob_del(m17s_t *s, uint8_t meta_type, uint32_t id);
/* Replace a committed blob's caller meta, keeping its chunks (Phase 18B). m17s_put refuses a blob's meta record
 * (M17S_ERR_EXIST): a plain record there would orphan the chunks. */
int m17s_blob_set_meta(m17s_t *s, uint8_t meta_type, uint32_t id, uint8_t ver, const void *meta, uint16_t meta_len);

/* Sizes */
uint32_t m17s_rec_size(const m17s_t *s, uint16_t len);   /* flash bytes a record of len payload bytes takes */
uint16_t m17s_max_payload(const m17s_t *s);
uint32_t m17s_cat_live(const m17s_t *s, uint8_t type);
uint32_t m17s_free_bytes(const m17s_t *s);                /* limit - live_total */
/* One explicit garbage-collection step (idle time). M17S_OK if a sector was reclaimed, M17S_ERR_NOENT if nothing to do */
int m17s_gc_step(m17s_t *s);
/* A consistency check of the RAM state against the flash (tests). 0 when consistent */
int m17s_check(m17s_t *s);

uint32_t m17s_crc32(uint32_t crc, const void *data, size_t len);
const char *m17s_strerror(int err);

#ifdef __cplusplus
}
#endif
#endif
