/* SPDX-License-Identifier: MIT */
/*
 * m17a: the proposed application storage contract "m17a@1.0" (research, Phase 18B.3). HOST / SIMULATION only: it is
 * not linked into any firmware image and it runs on synthetic flash (m17s_sim.c). Contract text:
 * docs/phase18b/STORAGE_CONTRACT.md.
 *
 * Layering:  application (messenger UI, voice recorder)  ->  m17a (this)  ->  m17m data model  ->  m17s container
 *
 * m17a adds to m17m@0.1 (which stays callable and unchanged): conversations by station, unread and favorites,
 * conversation deletion, the original bytes of a received text, typed preferences with defaults and range checks,
 * voice clips with list/read/delete/quota and an id floor, a contract version stamp, and a recovery report.
 *
 * Safety rules (enforced here and tested in tests/storage/c/test_m17a.c):
 *   S1 location sharing is RAM only: OFF after every m17a_open
 *   S2 no transmit authorization and no key material is ever stored (settings tags 0x80..0x9F refused, ignored on read)
 *   S3 nothing resumes after a restart: an outgoing message stored PENDING reads HELD; no record type holds an action
 *      to perform later; voice clip flags that are not in M17A_VF_STORED are dropped on write and on read
 *   S4 missing time is explicit: M17M_TIME_UNKNOWN with quality M17M_TQ_UNKNOWN, never 0 or "now"
 *   S5 received text keeps its original bytes when they differ from the stored UTF-8 (M17A_T_RAW)
 */
#ifndef M17A_H
#define M17A_H

#include <stdbool.h>
#include <stdint.h>

#include "m17s.h"
#include "m17s_model.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17A_CONTRACT "m17a@1.1"
#define M17A_VER_MAJOR 1u
#define M17A_VER_MINOR 1u   /* 1.1 (Phase 25.1): conversation flag DIRECT, reserved conversation ids 1..15 */

/* Record types added by m17a (m17m's numbers are unchanged; a number is never reused) */
#define M17A_T_RAW 0x14u        /* original bytes of a received text, id = message id */
/* META ids: 1 message id floor (m17m), 2 voice id floor, 3 contract stamp */
#define M17A_META_VOICE_FLOOR 2u
#define M17A_META_STAMP 3u
#define M17A_META_CONV_FLOOR 4u   /* the highest conversation id ever deleted: ids are never reused */
#define M17A_CONV_ID_LAST 0x00FFFFFFu
/* Reserved conversation ids (Phase 25.1, m17a@1.1; one contract for the 18B store and the 19B messenger adapter):
 *   1 Everyone (broadcasts; stored peer "ALL"), 2 unknown sender (stored peer ""), 3..15 reserved for later fixed
 *   conversations. Station conversations get ids from M17A_CONV_FIRST up, never reused (META 4). */
#define M17A_CONV_EVERYONE 1u
#define M17A_CONV_UNKNOWN 2u
#define M17A_CONV_FIRST 16u

/* Text encodings of the original bytes */
enum { M17A_ENC_UTF8 = 0, M17A_ENC_UNKNOWN = 1, M17A_ENC_ISO8859_8 = 2, M17A_ENC_M17_SMS = 3 };
#define M17A_RAW_MAX 255u

/* Conversation flags */
#define M17A_CF_FAVORITE 0x01u
#define M17A_CF_MUTED 0x02u
#define M17A_CF_DIRECT 0x04u    /* 1.1: the station's messages were addressed to this radio (messenger V2) */
#define M17A_CF_STORED 0x07u    /* anything else is dropped */

/* Voice clip flags: only these are stored. There is deliberately no "send later" flag (S3). */
#define M17A_VF_FAVORITE 0x01u  /* exempt from voice retention */
#define M17A_VF_UNHEARD 0x02u
#define M17A_VF_CUT 0x04u       /* recording ended early (cancel, storage full) */
#define M17A_VF_LOCAL 0x08u     /* recorded on this radio */
#define M17A_VF_STORED 0x0Fu

enum { M17A_CODEC_3200 = 0, M17A_CODEC_1600 = 1 };

typedef struct {
    uint32_t value;         /* seconds since 2000-01-01 UTC, or M17M_TIME_UNKNOWN */
    uint8_t quality;        /* M17M_TQ_*; M17M_TQ_UNKNOWN exactly when value is M17M_TIME_UNKNOWN */
} m17a_time_t;
#define M17A_TIME_UNKNOWN ((m17a_time_t){ M17M_TIME_UNKNOWN, M17M_TQ_UNKNOWN })

/* Preferences. Every field has a default and a range; a stored value out of range reads as the default. */
typedef struct {
    uint8_t language;       /* 0 English, 1 Hebrew                         default 0  range 0..1 */
    uint8_t text_dir;       /* 0 automatic (by first strong char), 1 LTR, 2 RTL   default 0  range 0..2 */
    uint8_t font_size;      /* 0 small, 1 normal, 2 large                  default 1  range 0..2 */
    uint8_t brightness;     /* percent                                     default 80 range 10..100 */
    uint8_t backlight_s;    /* seconds, 0 = always on                      default 15 range 0..120 */
    uint8_t time_24h;       /* 0 12-hour, 1 24-hour                        default 1  range 0..1 */
    uint8_t volume;         /* 0..15                                       default 8  range 0..15 */
    uint8_t key_beep;       /* 0 off, 1 on                                 default 1  range 0..1 */
    uint8_t msg_tone;       /* 0 off, 1..4 tone                            default 1  range 0..4 */
    uint8_t voice_codec;    /* live voice: M17A_CODEC_*                    default 0  range 0..1 */
    uint8_t rec_codec;      /* voice clips: M17A_CODEC_*                   default 1  range 0..1 */
    uint8_t rec_max_s;      /* longest clip, seconds                       default 30 range 5..60 */
} m17a_prefs_t;

typedef struct {
    uint32_t held;              /* outgoing messages from an earlier session, now HELD (never resent by themselves) */
    uint32_t messages, conversations, drafts, voice_clips;
    uint32_t actions_resumed;   /* always 0: the contract has no way to resume anything (S3) */
    bool loc_sharing;           /* always false after open (S1) */
    bool read_only;             /* stored contract is newer, or the container is read only */
    uint8_t stored_major, stored_minor;   /* 0.0: no stamp yet (an m17m@0.1 store) */
} m17a_report_t;

typedef struct {
    m17m_t m;
    m17s_t *s;
    bool rdonly, stamped;
    uint32_t next_voice;
    uint32_t prefs_invalid;     /* stored preference values out of range (read as defaults) */
    uint32_t flags_dropped;     /* stored flags outside the contract (dropped) */
} m17a_t;

/* Open: reads, never writes (the stamp is written with the first change). */
int m17a_open(m17a_t *a, m17s_t *s);
int m17a_recover(m17a_t *a, m17a_report_t *r);

/* Conversations (by station callsign). id > 0. */
int m17a_conv_for_peer(m17a_t *a, const char *peer, bool create, uint32_t *conv);
int m17a_conv_get(m17a_t *a, uint32_t conv, char *peer, uint8_t *flags, uint32_t *unread, uint32_t *last_msg);
int m17a_conv_set_flags(m17a_t *a, uint32_t conv, uint8_t set, uint8_t clear);
/* Conversations ordered: favorites first, then newest activity first. Returns the count (<= max). */
int m17a_conv_list(m17a_t *a, uint32_t *convs, int max);
/* Messages of one conversation below before_id (0: from the newest), newest first. Returns the count. */
int m17a_conv_msgs(m17a_t *a, uint32_t conv, uint32_t before_id, uint32_t *ids, int max);
int m17a_conv_mark_read(m17a_t *a, uint32_t conv);
/* Delete a conversation: its messages (with their original bytes and delivery records), its drafts, the record */
int m17a_conv_del(m17a_t *a, uint32_t conv);

/* Messages */
/* Received: raw bytes as they came, in encoding enc. Stored as UTF-8 (sanitized); the original kept if different. */
int m17a_msg_rx(m17a_t *a, const char *peer, const uint8_t *raw, uint16_t len, uint8_t enc, m17a_time_t t,
                uint32_t *id);
/* Outgoing, created PENDING in this session. Nothing is sent by the store. */
int m17a_msg_tx(m17a_t *a, const char *peer, const char *utf8, m17a_time_t t, uint32_t *id);
int m17a_msg_get(m17a_t *a, uint32_t id, m17m_msg_t *out);
int m17a_msg_raw(m17a_t *a, uint32_t id, uint8_t *enc, uint8_t *buf, uint16_t cap, uint16_t *len);
int m17a_msg_state(m17a_t *a, uint32_t id, uint8_t state);
int m17a_msg_favorite(m17a_t *a, uint32_t id, bool on);
int m17a_msg_mark_unread(m17a_t *a, uint32_t id);
int m17a_msg_del(m17a_t *a, uint32_t id);

/* Drafts: one per conversation (slot chosen by the store) */
int m17a_draft_put(m17a_t *a, uint32_t conv, const char *utf8);
int m17a_draft_get(m17a_t *a, uint32_t conv, char *utf8, uint16_t cap);
int m17a_draft_del(m17a_t *a, uint32_t conv);

/* Quick replies and aliases: m17m_quick_* / m17m_alias_* through a->m (unchanged) */

/* Preferences */
void m17a_prefs_default(m17a_prefs_t *p);
int m17a_prefs_load(m17a_t *a, m17a_prefs_t *p);    /* defaults for anything missing or out of range */
int m17a_prefs_save(m17a_t *a, const m17a_prefs_t *p);   /* writes only changed groups; refuses out of range */

/* Voice clips (codec frames only; storage never transmits) */
int m17a_voice_begin(m17a_t *a, uint32_t *id);
int m17a_voice_append(m17a_t *a, const void *frames, uint16_t len);
int m17a_voice_commit(m17a_t *a, uint8_t codec, uint32_t duration_ms, m17a_time_t t, const char *peer, uint8_t flags,
                      uint32_t msg_id);
int m17a_voice_cancel(m17a_t *a);
int m17a_voice_get(m17a_t *a, uint32_t id, m17m_voice_t *meta, uint32_t *bytes);
int m17a_voice_read(m17a_t *a, uint32_t id, uint32_t off, void *buf, uint32_t len);
int m17a_voice_list(m17a_t *a, uint32_t *ids, int max);   /* newest first */
int m17a_voice_del(m17a_t *a, uint32_t id);
int m17a_voice_set_flags(m17a_t *a, uint32_t id, uint8_t set, uint8_t clear);
/* Delete the oldest non-favorite clips until `bytes` more fit the voice quota (or nothing more can go) */
int m17a_voice_make_room(m17a_t *a, uint32_t bytes, uint32_t quota);

/* The recommended quota table for an area of `area_bytes` (static storage of the caller, >= 8 entries) */
void m17a_default_cats(uint32_t area_bytes, m17s_cat_t *cats, int max);

#ifdef __cplusplus
}
#endif
#endif
