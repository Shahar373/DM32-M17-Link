/* SPDX-License-Identifier: MIT */
/* M17Link persistent settings: HOST-ONLY PROTOTYPE (docs/post-rc1/PERSISTENT_SETTINGS_PROTOTYPE.md).
 *
 * One versioned 16-byte record under one RFKV key. This code is not linked into any firmware image and writes to no
 * physical flash: tests run it against research/storage/settings/rfkv_sim.c, a simulated copy of the documented RFKV
 * sector rewrite. It has no clock of its own (now_ms is a parameter) and no allocation.
 *
 * What is NEVER stored: any TX authorization (armed, asked, the operator's yes), host session state, receipt ownership,
 * pending transmissions, counters. m17set_values_t holds only the five preferences below; a role read back is a label,
 * the existing gates decide what it may do. */
#ifndef M17SET_H
#define M17SET_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define M17SET_REC_VERSION 1u
#define M17SET_REC_LEN 16u
#define M17SET_RAW_MAX 64u            /* the most of a (grown) record kept to write back unchanged */
#define M17SET_DEBOUNCE_MS 2000u      /* a change waits this long for the next one before it is written */
#define M17SET_RETRY_MS 10000u        /* after a failed write */
/* PROPOSAL ONLY: the key number is the maintainers' to assign (docs/post-rc1/RFKV_KEY_REQUEST.md). Never allocated */
#define M17SET_KEY_PLACEHOLDER 0xFFF0u

enum { M17SET_ROLE_HANDHELD, M17SET_ROLE_GATEWAY, M17SET_ROLE_PC, M17SET_ROLE_COUNT };
enum { M17SET_GPS_OFF, M17SET_GPS_MANUAL, M17SET_GPS_AUTO, M17SET_GPS_COUNT };
#define M17SET_DISPLAY_HEBREW_HOME 0x01u
#define M17SET_DISPLAY_COMPACT 0x02u
#define M17SET_DISPLAY_MASK 0x03u

typedef struct {
    uint8_t device_role;              /* a label only */
    uint8_t display_flags;
    uint8_t gps_report_mode;          /* the stored preference; see m17set_effective_gps() */
    uint8_t boot_sound;               /* 0 off, 1 melody D */
    uint8_t gw_monitor;               /* 0 local audio muted while a host owns the channel, 1 monitor */
} m17set_values_t;

typedef enum {
    M17SET_LOAD_OK,                   /* a valid record */
    M17SET_LOAD_DEFAULTED_FIELDS,     /* valid record, some field out of range: that field fell back to its default */
    M17SET_LOAD_ABSENT,               /* no record (RC1, a new radio): defaults */
    M17SET_LOAD_BAD,                  /* wrong length, CRC or version 0: defaults; the next confirmed change rewrites */
    M17SET_LOAD_NEWER,                /* a newer record version: defaults, and NOTHING is written over it */
    M17SET_LOAD_STORE_UNUSABLE        /* the RFKV area is foreign, damaged or newer: defaults, never written */
} m17set_load_t;

typedef enum {
    M17SET_CHG_PENDING,               /* accepted, written after the debounce */
    M17SET_CHG_UNCHANGED,             /* same value: nothing to write */
    M17SET_CHG_NEEDS_CONFIRM,         /* not confirmed by the operator: refused */
    M17SET_CHG_BAD_VALUE,
    M17SET_CHG_BLOCKED                /* a newer record or an unusable store: refused until an explicit reset */
} m17set_chg_t;

typedef enum { M17SET_F_ROLE, M17SET_F_DISPLAY, M17SET_F_GPS, M17SET_F_BOOT, M17SET_F_GWMON } m17set_field_t;

/* The RFKV mechanism as this module needs it (codeplug_kv_get / codeplug_kv_set). */
enum { M17SET_KV_OK = 0, M17SET_KV_ABSENT = 1, M17SET_KV_UNUSABLE = 2, M17SET_KV_IOERR = 3 };
typedef struct {
    int (*get)(void *ctx, uint16_t key, uint8_t *buf, size_t cap, size_t *len);
    int (*set)(void *ctx, uint16_t key, const uint8_t *buf, size_t len);
    void *ctx;
} m17set_kv_t;

typedef struct {
    m17set_kv_t kv;
    uint16_t key;
    m17set_values_t v;                /* what is in force */
    m17set_values_t defaults;
    uint8_t raw[M17SET_RAW_MAX];      /* the record as found: reserved bytes and any appended tail are kept on rewrite */
    size_t raw_len;
    m17set_load_t loaded;
    bool dirty, gps_auto_confirmed;
    uint32_t dirty_at, retry_at;
    uint32_t writes, skipped_writes, failed_writes;
} m17set_t;

void m17set_defaults(m17set_values_t *v, uint8_t boot_sound_default);
void m17set_init(m17set_t *s, m17set_kv_t kv, uint16_t key, uint8_t boot_sound_default);

/* Codec (pure). decode: false = whole record ignored (length, CRC or version). *fixed counts fields that fell back */
bool m17set_decode(const uint8_t *in, size_t len, const m17set_values_t *defaults, m17set_values_t *out, unsigned *fixed,
                   bool *newer);
size_t m17set_encode(const m17set_values_t *v, const uint8_t *prev_raw, size_t prev_len, uint8_t *out);

/* Read at start-up. Writes nothing, ever. */
m17set_load_t m17set_load(m17set_t *s);

/* The operator's explicit, confirmed change. confirmed=false is refused. Never writes by itself. */
m17set_chg_t m17set_change(m17set_t *s, m17set_field_t f, uint8_t value, bool confirmed, uint32_t now_ms);

/* Call from the UI context at idle (never from the host link, never from a time-critical task). Writes at most one
 * record, only when something changed, only after the debounce, never when the encoded record equals the stored one.
 * Returns true if a write was made. */
bool m17set_flush(m17set_t *s, uint32_t now_ms);

/* Explicit, confirmed reset of a newer or damaged record to the defaults. */
m17set_chg_t m17set_reset(m17set_t *s, bool confirmed, uint32_t now_ms);

/* A stored "automatic" GPS preference is NOT an enabled one: after a restart the effective mode is MANUAL (operator
 * initiated) until the operator confirms automatic sharing in this power-up. */
uint8_t m17set_effective_gps(const m17set_t *s);
void m17set_confirm_gps_auto(m17set_t *s, bool confirmed);

#endif
