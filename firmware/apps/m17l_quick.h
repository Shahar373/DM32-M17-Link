/* SPDX-License-Identifier: MIT */
/*
 * M17Link quick replies: the compact record that carries the messenger's quick reply list between the radio and the
 * desktop (m17link.quick_replies v1). The desktop's interchange format is JSON (docs/architecture/HEBREW_SUPPORT.md,
 * Q-3); tools/quick_replies.py converts it to and from this record, so the firmware needs no JSON parser.
 *
 *   0  'Q' 'R'                    magic
 *   2  version                    1
 *   3  count                      replies that follow, 0..32
 *   4  max_bytes                  GET: this radio's limit per text. SET: the writer's limit (informational)
 *   5  slots                      GET: this radio's slot count. SET: 0
 *   6  count x { id, len, text }  id 1..99 (unique), len 1..255, text: UTF-8 without NUL; list order = display order
 *   .. CRC-16/CCITT-FALSE         over everything before it, big-endian
 *
 * Apply refuses the whole record (and changes nothing) when any reply does not fit this radio: more replies than
 * slots, a text longer than M17L_MSGR_QUICK_LEN, invalid UTF-8, a control or bidi character, an id out of range or
 * twice. It never cuts a text. Docs: docs/architecture/QUICK_REPLY_BACKEND.md
 */
#ifndef M17L_QUICK_H
#define M17L_QUICK_H

#include <stddef.h>
#include <stdint.h>

#include "m17l_msgr.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_QUICK_VERSION 1u
#define M17L_QUICK_HDR 6u
#define M17L_QUICK_ID_MAX 99u
/* The largest record this build writes (GET) */
#define M17L_QUICK_REC_MAX (M17L_QUICK_HDR + M17L_MSGR_QUICK * (2u + M17L_MSGR_QUICK_LEN) + 2u)

typedef enum {
    M17L_QUICK_OK = 0,
    M17L_QUICK_E_FORMAT,    /* too short, bad magic, lengths that do not add up */
    M17L_QUICK_E_CRC,
    M17L_QUICK_E_VERSION,   /* a version this radio does not know: refused, not guessed at */
    M17L_QUICK_E_COUNT,     /* more replies than this radio has slots */
    M17L_QUICK_E_LONG,      /* a text longer than this radio's M17L_MSGR_QUICK_LEN */
    M17L_QUICK_E_TEXT,      /* empty, invalid UTF-8, a control character or a bidi mark */
    M17L_QUICK_E_ID,        /* an id of 0 or above 99 */
    M17L_QUICK_E_DUP_ID     /* the same id twice */
} m17l_quick_status_t;

uint16_t m17l_quick_crc16(const uint8_t *p, size_t n);

/* The messenger's list as a record (count = non-empty slots, in slot order). 0: cap too small */
size_t m17l_quick_encode(const m17l_msgr_t *m, uint8_t *out, size_t cap);

/* Check a record against this radio without changing anything */
m17l_quick_status_t m17l_quick_check(const uint8_t *rec, size_t len);

/* Check, then replace the whole list: reply k in slot k with its id, the slots after the last reply empty.
 * Anything but M17L_QUICK_OK leaves the list as it was. Runs where the messenger runs (the radio's UI task) */
m17l_quick_status_t m17l_quick_apply(m17l_msgr_t *m, const uint8_t *rec, size_t len);

const char *m17l_quick_status_name(m17l_quick_status_t s);

#ifdef __cplusplus
}
#endif

#endif /* M17L_QUICK_H */
