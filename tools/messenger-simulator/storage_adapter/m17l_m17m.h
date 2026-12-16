/* SPDX-License-Identifier: MIT */
/*
 * Phase 19B.4: the messenger's local data on the Phase 18A record model (m17m, research/storage/lib), HOST and
 * SIMULATION only. Nothing here is linked into firmware, and nothing writes a radio's flash: the device under the
 * store is m17s_sim (synthetic NOR) in every test. The contract is docs/phase19b/STORAGE_ADAPTER.md.
 *
 * What it keeps: received and sent messages (with read state, favorites and the destination class), the
 * conversations (read marker, favorite), the list filter, drafts, quick replies (text, order, favorites, the
 * selected one) and contact aliases. A message that was waiting to go out when the session ended comes back HELD
 * (m17m) and loads as "uncertain after a restart": it is never queued again without a new user action.
 */
#ifndef M17L_M17M_H
#define M17L_M17M_H

#include <stdbool.h>
#include <stdint.h>

#include "m17l_conv.h"
#include "m17l_msgr.h"
#include "m17s_model.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17LA_ALIASES 8u
#define M17LA_DRAFT_TEXT M17L_MSGR_TEXT

/* Conversation ids and flags: the application contract m17a@1.1 (docs/phase18b/STORAGE_CONTRACT.md, Phase 25.1 single
 * persistence contract; research/storage/integration/m17a.h holds the same numbers and m17l_m17m.c checks them at
 * compile time). 1 and 2 are fixed, 3..15 reserved; a station gets the next id above both the live maximum and the
 * deletion floor (META 4) from 16 up, so an id is never reused */
#define M17LA_CONV_EVERYONE 1u      /* M17A_CONV_EVERYONE: received broadcasts and own messages to everyone */
#define M17LA_CONV_UNKNOWN 2u       /* M17A_CONV_UNKNOWN: received messages whose sender is not known */
#define M17LA_CONV_FIRST 16u        /* M17A_CONV_FIRST */
#define M17LA_CONV_FAV 0x01u        /* M17A_CF_FAVORITE */
#define M17LA_CONV_DIRECT 0x04u     /* M17A_CF_DIRECT (was 0x02 before Phase 25.1, which m17a uses for MUTED) */
#define M17LA_META_CONV_FLOOR 4u    /* M17A_META_CONV_FLOOR: the highest conversation id ever deleted */

/* Settings group M17M_G_UI tags this adapter uses (proposed to Session 1, INTEGRATION_REQUESTS.md IR-19B-3) */
#define M17LA_TAG_FILTER 0x40u      /* u8: m17l_conv_filter_t */
#define M17LA_TAG_QORDER 0x41u      /* quick reply ids in slot order (0: an empty slot) */
#define M17LA_TAG_QFAV 0x42u        /* favorite quick reply ids */
#define M17LA_TAG_QSEL 0x43u        /* the selected quick reply id (0: none) */

typedef struct {
    uint64_t peer;                  /* 0: a free slot */
    char text[M17LA_DRAFT_TEXT + 1];
} m17la_draft_t;

typedef struct {
    uint64_t addr;                  /* 0: a free slot */
    char alias[M17M_ALIAS_MAX + 1];
} m17la_alias_t;

/* What the adapter persists. msgr and st point at the live RAM model; the rest is held here */
typedef struct {
    m17l_msgr_t *msgr;
    m17l_conv_state_t *st;
    m17la_draft_t drafts[M17M_DRAFTS];
    m17la_alias_t aliases[M17LA_ALIASES];
    uint8_t quick_sel;              /* the selected quick reply's id, 0: none */
} m17la_model_t;

/* What a load found. Counts are honest: a record that could not be read is counted, never invented */
typedef struct {
    int status;                     /* M17S_OK, or the error that left the model in RAM only */
    uint16_t msgs_loaded, msgs_skipped_corrupt, msgs_skipped_invalid, msgs_dropped_full;
    uint16_t held;                  /* messages that were waiting at power-off (loaded as "uncertain") */
    uint16_t dst_not_recorded;      /* received messages without a conversation record (destination unknown) */
    uint16_t drafts, aliases, quick;
} m17la_report_t;

/* The map from the RAM model's local ids to stored message ids (one save session) */
typedef struct {
    uint32_t local[M17L_CONV_ROWS], id[M17L_CONV_ROWS];
    uint8_t state[M17L_CONV_ROWS], flags[M17L_CONV_ROWS];
    uint8_t n;
    m17m_t *m;
    bool unavailable;               /* the store failed: the model stays in RAM, nothing is claimed persisted */
    uint32_t writes, write_errors;
} m17la_t;

void m17la_init(m17la_t *a, m17m_t *m);  /* m NULL: storage unavailable */
/* Write every change since the last save (messages added, changed, deleted; all local state). Returns M17S_OK or the
 * first error; on error the next save tries again (records are whole, so a cut leaves old or new, never half) */
int m17la_save(m17la_t *a, const m17la_model_t *x);
/* Rebuild the RAM model from the store (after m17m_open). The model is reset first; on any error it stays a valid,
 * possibly partial, model and the report says what was missing */
int m17la_load(m17la_t *a, m17la_model_t *x, m17la_report_t *rep);

/* mapping helpers (also used by the tests) */
uint8_t m17la_state_to_store(uint8_t msgr_state);
uint32_t m17la_conv_id(const m17la_t *a, uint64_t conv_peer);

#ifdef __cplusplus
}
#endif
#endif
