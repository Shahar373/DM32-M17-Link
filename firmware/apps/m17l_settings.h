/* SPDX-License-Identifier: MIT */
/*
 * M17Link's own settings as one small versioned record: serialization, validation and migration
 * (docs/phase11/SETTINGS_PERSISTENCE.md, docs/field-preview-2/FP2_1.md). The host unit tests build all of it; an
 * FP2.1 image (CONFIG_M17LINK_FP21) builds the codec only and keeps the record as one key of the codeplug settings
 * area (rf_tree/core/m17link/m17link_prefs.c). m17l_set_save / load are for the tests' RAM flash model.
 *
 * Record (little endian):
 *   0  u32 magic "M17S"
 *   4  u8  version (M17L_SET_VERSION; older ones are migrated, newer ones are read for the tags this code knows)
 *   5  u8  body length n
 *   6  n bytes of TLV: u8 tag, u8 length, value. Unknown tags are skipped, so a newer record still loads here
 *   6+n u32 CRC-32 (m17l_crc32) of bytes 0..6+n-1
 *
 * What is kept: choices about how the radio shows and takes text (the Hebrew keypad layout, automatic final letters,
 * notification style), whether own messages ask for receipts, where new messages go, and (version 3) the Gateway's
 * callsign, how location and telemetry reports would be made, and the device role. What is never kept: anything
 * that puts more on the air by itself or arms a transmitter. Sharing position, sharing battery and answering receipts
 * are off at every power-up, as the Messages settings screen promises; the Host TX arm, Remote TX and gateway
 * authorization belong to other modules and have no tag here. A record that carries one of the never-kept tags (a
 * corrupted or hand-made one) loads with that tag ignored.
 */
#ifndef M17L_SETTINGS_H
#define M17L_SETTINGS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_store.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_SET_MAGIC 0x5337314Du      /* "M17S" */
#define M17L_SET_VERSION 3u
#define M17L_SET_MAX_BYTES 128u          /* the largest record this code writes or reads */

/* Tags. Version 1: ASK..NOTICES. Version 2 added RECEIPT_WAIT and HOME */
enum {
    M17L_SET_T_ASK = 1,                 /* u8 0/1: own messages ask for a receipt */
    M17L_SET_T_VIA = 2,                 /* u8 m17l_via_t: 0 packet now, 1 with the next PTT */
    M17L_SET_T_LAYOUT = 3,              /* u8 M17H_LAYOUT_*: 0 A (alphabet), 1 B (phone) */
    M17L_SET_T_FINALS = 4,              /* u8 0/1: final letters by themselves */
    M17L_SET_T_NOTICES = 5,             /* u8 0 pop-up and list, 1 list only */
    M17L_SET_T_RECEIPT_WAIT = 6,        /* u8 minutes before "delivery unknown", 1..30 (v2) */
    M17L_SET_T_HOME = 7,                /* u8 Home design the build offers: 0 = the build's default (v2) */
    /* Version 3. The values and ranges are m17l_rcfg_t's (sharing has no tag); u16 and u48 are little endian */
    M17L_SET_T_GATEWAY = 8,             /* u48 M17 address of the Gateway, 0 none */
    M17L_SET_T_LOC_FORMAT = 9,          /* u8 */
    M17L_SET_T_REPORT_MODE = 10,        /* u8 */
    M17L_SET_T_FIXED_S = 11,            /* u16 seconds, as are the next four and DEVTEL_S */
    M17L_SET_T_STATIONARY_S = 12,
    M17L_SET_T_WALKING_S = 13,
    M17L_SET_T_VEHICLE_S = 14,
    M17L_SET_T_EVENT_MIN_S = 15,
    M17L_SET_T_DEVTEL = 16,             /* u8 0/1: periodic device telemetry */
    M17L_SET_T_DEVTEL_S = 17,
    M17L_SET_T_LOWBAT = 18,             /* u8 */
    M17L_SET_T_ROLE = 19,               /* u8 m17l_devrole_t: a role permits no transmission */
    /* Never kept: a record that holds one loads with it ignored (m17l_set_decode counts it in ignored) */
    M17L_SET_T_NEVER_SHARE_LOC = 0x80,
    M17L_SET_T_NEVER_SHARE_BAT = 0x81,
    M17L_SET_T_NEVER_RECEIPTS = 0x82,
    M17L_SET_T_NEVER_HOST_TX = 0x83,
    M17L_SET_T_NEVER_SHARING = 0x84,    /* the reporting policy's Off / Directed / Broadcast */
    M17L_SET_T_NEVER_TX_ARM = 0x85,     /* the operator's confirmation of a report destination */
};

typedef struct {
    bool ask_receipt;                   /* default on (m17l_msgr_settings_t) */
    uint8_t via;                        /* default 0, packet now */
    uint8_t layout;                     /* default 0, A */
    bool auto_final;                    /* default on */
    bool notices_quiet;                 /* default off: pop-up and list */
    uint8_t receipt_wait_min;           /* default 2 (M17A_RECEIPT_WAIT_MS) */
    uint8_t home;                       /* default 0 */
    /* version 3; the defaults are m17l_rcfg_defaults' and the handheld role */
    uint64_t gateway;                   /* default 0, none */
    uint8_t loc_format, mode;           /* default 0 (v1), 2 (adaptive) */
    uint16_t fixed_s, stationary_s, walking_s, vehicle_s, event_min_s;
    bool devtel;                        /* default off */
    uint16_t devtel_s;
    uint8_t lowbat;                     /* default 1, reduce */
    uint8_t role;                       /* default 0, handheld */
} m17l_set_t;

typedef enum {
    M17L_SET_OK = 0,                    /* read as written */
    M17L_SET_MIGRATED,                  /* an older version: fields it lacks took their defaults */
    M17L_SET_NEWER,                     /* a newer version: its unknown tags were skipped */
    M17L_SET_EMPTY,                     /* no record: defaults */
    M17L_SET_BAD,                       /* magic, length or CRC wrong, or a known tag malformed: defaults */
} m17l_set_result_t;

typedef struct {
    m17l_set_result_t result;
    uint8_t version;                    /* the record's (0 when none) */
    uint8_t clamped;                    /* values out of range, replaced by their defaults */
    uint8_t ignored;                    /* never-kept tags found and ignored */
    uint8_t unknown;                    /* tags this code does not know, skipped */
} m17l_set_report_t;

void m17l_set_defaults(m17l_set_t *s);
/* Encode s as a record of version ver (1 to M17L_SET_VERSION; an older one leaves out the newer tags). Returns its length, 0 if
   cap is too small or ver unknown. Out-of-range values are written as their defaults */
size_t m17l_set_encode(const m17l_set_t *s, uint8_t ver, uint8_t *out, size_t cap);
/* Decode a record. s always ends up valid: the defaults, then what the record holds that passes validation */
m17l_set_report_t m17l_set_decode(const uint8_t *in, size_t len, m17l_set_t *s);
/* Through the A/B store (m17l_store.h): save the current version, load whatever is there */
bool m17l_set_save(const m17l_flash_ops_t *f, const m17l_set_t *s);
m17l_set_report_t m17l_set_load(const m17l_flash_ops_t *f, m17l_set_t *s);

#ifdef __cplusplus
}
#endif
#endif
