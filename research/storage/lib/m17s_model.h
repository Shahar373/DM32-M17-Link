/* SPDX-License-Identifier: MIT */
/*
 * m17m: the application data model on top of the m17s record store (research, Phase 18A; the interface proposed for
 * Phase 19A in docs/phase18a/MESSAGING_INTERFACE.md). Host-only. Not linked into any firmware.
 *
 * Safety rules built into the model (docs/phase18a/DATA_MODEL.md):
 *   - Location sharing is never stored: m17m_open always starts with sharing OFF, and a stored settings record that
 *     carries a sharing tag (hand-made or from a bug) is ignored and counted.
 *   - No authorization to transmit is ever stored. Settings tags 0x80..0x9F are refused by the encoder and ignored
 *     by the decoder (0x80..0x8F: transmit permissions; 0x90..0x9F: key material, out of scope in Phase 18A).
 *   - Nothing transmits after boot: an outgoing message found PENDING at open is reported as HELD and is sent only
 *     after a new, explicit user action.
 *   - Location history is written only while the user's consent is on; withdrawing consent deletes it.
 */
#ifndef M17S_MODEL_H
#define M17S_MODEL_H

#include <stdbool.h>
#include <stdint.h>

#include "m17s.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Record types (the m17s type byte). Stable: a type number is never reused for something else. */
enum {
    M17M_T_META = 0x01,     /* id 1: id floor */
    M17M_T_MSG = 0x10,      /* incoming and outgoing messages, id = message id */
    M17M_T_DRAFT = 0x11,    /* id = draft slot 1..M17M_DRAFTS */
    M17M_T_CONV = 0x12,     /* conversation metadata, id = conversation id */
    M17M_T_DLV = 0x13,      /* delivery state of an outgoing message, id = message id (supersedes the stored one) */
    M17M_T_SET = 0x20,      /* settings group, id = group */
    M17M_T_QUICK = 0x30,    /* quick reply, id = 1..99 */
    M17M_T_ALIAS = 0x31,    /* contact alias, id = alias id */
    M17M_T_LOC = 0x40,      /* location history fix, id = sequence */
    M17M_T_VOICE = 0x50,    /* voice recording (blob meta), id = recording id */
};

/* The highest message or location id handed out. An area whose ids (or id floor) reach it is exhausted: new
 * messages fail with M17S_ERR_FULL instead of wrapping to 0, which would make every earlier PENDING message look like
 * one of this session (safety rule S3). An id above it is never written by this library and reads as from earlier. */
#define M17M_ID_LAST 0xFFFFFFFEu

#ifndef M17M_TEXT_MAX
#define M17M_TEXT_MAX 255u      /* UTF-8 bytes of a message (Phase 16: 80, or 160 with MSG_LONG) */
#endif
#define M17M_CALL_MAX 9u        /* M17 callsign characters */
#define M17M_QUICK_MAX 64u      /* UTF-8 bytes of a quick reply */
#define M17M_ALIAS_MAX 32u      /* UTF-8 bytes of an alias */
#define M17M_DRAFTS 8u
#define M17M_TIME_UNKNOWN 0xFFFFFFFFu

/* Time quality: where a timestamp came from. Unknown time is stored as M17M_TIME_UNKNOWN with quality 0; ordering
 * then uses the message id, which only grows. */
enum { M17M_TQ_UNKNOWN = 0, M17M_TQ_GPS = 1, M17M_TQ_HOST = 2, M17M_TQ_MANUAL = 3 };

/* Delivery states */
enum {
    M17M_ST_NONE = 0,       /* incoming */
    M17M_ST_PENDING = 1,    /* outgoing, queued in this session */
    M17M_ST_SENT = 2,
    M17M_ST_DELIVERED = 3,
    M17M_ST_FAILED = 4,
    M17M_ST_UNKNOWN = 5,    /* no receipt within the wait */
    M17M_ST_HELD = 6,       /* was PENDING at power-off: never sent again without a new user action */
};

/* Message flags */
#define M17M_F_OUT 0x01u
#define M17M_F_UNREAD 0x02u
#define M17M_F_FAVORITE 0x04u   /* exempt from automatic retention */
#define M17M_F_ACKREQ 0x08u
#define M17M_F_CUT 0x10u        /* the text was cut at a character boundary to fit */
#define M17M_F_SANITIZED 0x20u  /* invalid UTF-8 was replaced by U+FFFD */

typedef struct {
    uint32_t id;            /* stable, assigned by m17m_msg_add, never reused */
    uint8_t flags, state;
    uint32_t time;          /* seconds since 2000-01-01 UTC, or M17M_TIME_UNKNOWN */
    uint8_t time_q;
    char peer[M17M_CALL_MAX + 1];
    uint32_t conv;          /* conversation id (0: none) */
    uint32_t reply_to;      /* 0: none */
    uint32_t voice_id;      /* 0: none */
    uint16_t text_len;
    char text[M17M_TEXT_MAX + 1];   /* UTF-8, NUL-terminated */
    uint8_t stored_ver;     /* the record version it was read from */
} m17m_msg_t;

/* Settings: groups and tags. A group is one record of TLV entries; tags this firmware does not know are kept when the
 * record is rewritten, so a newer firmware's settings survive a downgrade and upgrade. */
enum { M17M_G_UI = 1, M17M_G_LANG = 2, M17M_G_AUDIO = 3, M17M_G_CODEC = 4, M17M_G_GENERAL = 5, M17M_G_LOCATION = 6 };
#define M17M_TAG_LOC_SHARING 0x01u      /* group LOCATION: NEVER stored (always OFF at boot) */
#define M17M_TAG_LOC_HISTORY 0x02u      /* group LOCATION: the user's consent to keep a local history */
#define M17M_TAG_FORBIDDEN_LO 0x80u
#define M17M_TAG_FORBIDDEN_HI 0x9Fu

#define M17M_SET_MAX 128u               /* bytes of one settings group record */
#define M17S_SET_BUF M17M_SET_MAX

typedef struct {
    int32_t lat_e7, lon_e7;
    int16_t alt_m;
    uint8_t fix;            /* 0 none, 2 2D, 3 3D */
    uint32_t time;
    uint8_t time_q;
} m17m_fix_t;

typedef struct {
    uint8_t codec;          /* 0 Codec 2 3200, 1 Codec 2 1600 */
    uint32_t duration_ms, time;
    uint8_t time_q, flags;
    char peer[M17M_CALL_MAX + 1];
    uint32_t msg_id;
} m17m_voice_t;

typedef struct {
    m17s_t *s;
    uint32_t next_id, next_loc;
    uint32_t session_first;     /* the first message id of this session: older PENDING reads as HELD */
    bool loc_sharing;           /* RAM only: false after every m17m_open */
    uint32_t ignored_tags, unknown_versions, retention_deleted;
} m17m_t;

int m17m_open(m17m_t *m, m17s_t *s);
/* Messages now HELD (queued when an earlier session ended). On demand, not at boot: it scans the store
 * 1 + 2 x ceil(P / 32) times for P messages stored PENDING. Negative on error. */
int m17m_held_count(m17m_t *m);

/* Messages. msg_add assigns the id; when the message quota is full it deletes the oldest non-favorite messages
 * (retention) and tries again. The text must be valid UTF-8 (M17S_ERR_INVAL otherwise): use m17m_utf8_sanitize for
 * received text first. */
int m17m_msg_add(m17m_t *m, m17m_msg_t *msg);
int m17m_msg_get(m17m_t *m, uint32_t id, m17m_msg_t *out);
int m17m_msg_set_state(m17m_t *m, uint32_t id, uint8_t state);
int m17m_msg_set_flags(m17m_t *m, uint32_t id, uint8_t set, uint8_t clear);
int m17m_msg_del(m17m_t *m, uint32_t id);
/* Up to max message ids below before_id (0: from the newest), newest first. Returns the count. */
int m17m_msg_list(m17m_t *m, uint32_t before_id, uint32_t *ids, int max);
int m17m_msg_count(m17m_t *m);
/* Rewrite every message stored with an older record version in the current one; returns how many */
int m17m_msg_migrate_all(m17m_t *m);

int m17m_draft_put(m17m_t *m, uint8_t slot, const char *peer, const char *text);
int m17m_draft_get(m17m_t *m, uint8_t slot, char *peer, char *text, uint16_t cap);
int m17m_draft_del(m17m_t *m, uint8_t slot);

int m17m_quick_put(m17m_t *m, uint8_t id, const char *text);
int m17m_quick_get(m17m_t *m, uint8_t id, char *text, uint16_t cap);
int m17m_quick_del(m17m_t *m, uint8_t id);

int m17m_alias_put(m17m_t *m, const char *callsign, const char *alias);
int m17m_alias_find(m17m_t *m, const char *callsign, char *alias, uint16_t cap);
int m17m_alias_del(m17m_t *m, const char *callsign);

int m17m_conv_put(m17m_t *m, uint32_t conv, const char *peer, uint32_t last_read, uint8_t flags);
int m17m_conv_get(m17m_t *m, uint32_t conv, char *peer, uint32_t *last_read, uint8_t *flags);

int m17m_set_get(m17m_t *m, uint8_t group, uint8_t tag, uint8_t *val, uint8_t cap, uint8_t *len);
int m17m_set_put(m17m_t *m, uint8_t group, uint8_t tag, const uint8_t *val, uint8_t len);
int m17m_set_u8(m17m_t *m, uint8_t group, uint8_t tag, uint8_t v);
uint8_t m17m_get_u8(m17m_t *m, uint8_t group, uint8_t tag, uint8_t dflt);

/* Location: sharing is RAM only. History needs consent; withdrawing consent deletes every stored fix. */
void m17m_loc_sharing(m17m_t *m, bool on);
int m17m_loc_consent(m17m_t *m, bool on);
int m17m_loc_add(m17m_t *m, const m17m_fix_t *fix);
int m17m_loc_count(m17m_t *m);

int m17m_voice_begin(m17m_t *m, uint32_t *id);
int m17m_voice_append(m17m_t *m, const void *frames, uint16_t len);
int m17m_voice_commit(m17m_t *m, const m17m_voice_t *meta);
int m17m_voice_get(m17m_t *m, uint32_t id, m17m_voice_t *meta, uint32_t *bytes);

/* UTF-8 */
bool m17m_utf8_valid(const char *s, uint32_t len);
/* Copy at most cap - 1 bytes of in to out as valid UTF-8: invalid sequences become U+FFFD and the cut never splits a
 * character. Returns the output length; *flags gets M17M_F_CUT and/or M17M_F_SANITIZED. */
uint32_t m17m_utf8_sanitize(const uint8_t *in, uint32_t len, char *out, uint32_t cap, uint8_t *flags);
uint32_t m17m_utf8_chars(const char *s, uint32_t len);

/* Encoders (exposed for tests and the capacity model) */
int m17m_msg_encode(const m17m_msg_t *msg, uint8_t *out, uint16_t cap);
int m17m_msg_decode(uint8_t ver, const uint8_t *in, uint16_t len, m17m_msg_t *msg);
#define M17M_MSG_VER 1u

#ifdef __cplusplus
}
#endif
#endif
