/* SPDX-License-Identifier: MIT */
/*
 * M17Link messenger view model (Phase 19A, docs/phase19a/MESSENGER_ARCHITECTURE.md): what the radio's Chats screens
 * show, computed from the messenger's store (m17l_msgr.h) without changing it. Independent of RadioFoundry, so the host
 * tests (tests/messenger-ui) run it as the radio does.
 *
 *   - conversations: one per stable identity, the 48-bit M17 address of the other station. A channel, a route (packet,
 *     SMS, voice) or a receiver change never splits one. Messages sent to everyone form one "Everyone" conversation
 *     (peer M17L_CONV_BCAST); Phase 19B: so do received messages that were addressed to everyone (the store now
 *     keeps the destination class, m17l_dst_t); a received message without a recorded destination stays with its source
 *   - delivery states: the eight Phase 19A states, each only on evidence the messenger holds (MESSAGE_STATES.md)
 *   - local state: favorite messages, favorite conversations, favorite quick replies and the list filter. RAM only;
 *     m17l_conv_state_save/load give a versioned, CRC-checked image for the Phase 18A store (STORAGE_INTERFACE.md)
 *   - management: mark a conversation read, delete a conversation, clear read messages, search
 *
 * Nothing here sends, queues or acknowledges anything: no function takes the messenger's ops or a radio path.
 * Memory: no heap; the list functions fill caller arrays of M17L_CONV_ROWS bytes.
 */
#ifndef M17L_CONV_H
#define M17L_CONV_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_msgr.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_CONV_BCAST 0xFFFFFFFFFFFFull   /* the M17 broadcast address: the "Everyone" conversation */
/* Phase 19B: received messages whose source address was empty (0) form one "Unknown station" conversation instead
 * of being left out of the list. The key is in the M17 range reserved for future use (0xEE6B28000000 and up), so no
 * station has it; it is never a destination: nothing can be written to it */
#define M17L_CONV_UNKNOWN 0xFFFFFFFFFFFEull

/* ---- message references: one byte, the index in the inbox, or in Sent with M17L_CONV_OUT -------------------------- */
#define M17L_CONV_ROWS (M17L_MSGR_INBOX + M17L_MSGR_SENT)
#define M17L_CONV_OUT 0x80u
#if M17L_MSGR_INBOX > 127 || M17L_MSGR_SENT > 127
#error "a message reference is one byte"
#endif
const m17l_msg_t *m17l_conv_msg(const m17l_msgr_t *m, uint8_t ref);
static inline bool m17l_conv_ref_out(uint8_t ref) { return (ref & M17L_CONV_OUT) != 0; }
/* A message's reference by its local id (0xFF: none) */
uint8_t m17l_conv_ref(const m17l_msgr_t *m, uint32_t local);
/* The conversation a message belongs to: the other station (its source or its destination). Phase 19B: a received
 * message addressed to everyone (M17L_MSG_F_BCAST, set only from the decoded destination) belongs to "Everyone";
 * its sender stays in msg->peer. A received message whose destination was not recorded stays with its sender */
static inline uint64_t m17l_conv_peer(const m17l_msg_t *msg)
{
    return (msg->flags & M17L_MSG_F_BCAST) ? M17L_CONV_BCAST : msg->peer != 0 ? msg->peer : M17L_CONV_UNKNOWN;
}
/* A conversation that can be written to (not the unknown station's) */
static inline bool m17l_conv_writable(uint64_t peer) { return peer != 0 && peer != M17L_CONV_UNKNOWN; }
/* The station that wrote a message: received, its source; sent, 0 (this radio) */
static inline uint64_t m17l_conv_sender(const m17l_msg_t *msg, bool out) { return out ? 0u : msg->peer; }
/* True when a stamp is known. A message loaded from a saved image has no stamp (the image holds none): at_ms 0 */
static inline bool m17l_conv_time_known(const m17l_msg_t *msg) { return msg->at_ms != 0u; }

/* ---- delivery states (docs/phase19a/MESSAGE_STATES.md) ------------------------------------------------------------ */
typedef enum {
    M17L_DS_INCOMING = 0,   /* a received message: it has no delivery state */
    M17L_DS_DRAFT,          /* text kept in Write, not handed to the radio */
    M17L_DS_QUEUED,         /* waits: for the next PTT (voice route) or for a clear channel (packet handed over) */
    M17L_DS_TRANSMITTING,   /* handed to the radio and the radio is transmitting now */
    M17L_DS_SENT,           /* the radio finished transmitting it. Never "delivered" */
    M17L_DS_DELIVERED,      /* the station's receipt (ACK with this message's id) arrived. Never "read" */
    M17L_DS_FAILED,         /* the radio refused it or the transmission did not complete: nothing more will happen */
    M17L_DS_UNCERTAIN,      /* the outcome is not known (no result from the radio, no receipt in time, a restart) */
    M17L_DS_CANCELLED,      /* the operator withdrew it before it went out. No service offers this yet: never set */
    M17L_DS_COUNT
} m17l_ds_t;

/* What the state rests on: the evidence, for the detail sentence. Never more than the store holds */
typedef enum {
    M17L_DSW_NONE = 0,
    M17L_DSW_WAIT_PTT,          /* QUEUED: voice route, waits for the operator's next 1600 transmission */
    M17L_DSW_WAIT_CHANNEL,      /* QUEUED: the radio holds the packet and listens for a clear channel */
    M17L_DSW_AWAIT_RECEIPT,     /* SENT: a receipt was asked for, the wait is still open */
    M17L_DSW_NO_RECEIPT_ASKED,  /* SENT: no receipt was asked for, so delivery cannot be known */
    M17L_DSW_BROADCAST,         /* SENT: to everyone, which never has a receipt */
    M17L_DSW_LONG_SMS,          /* SENT: over 80 bytes as M17 SMS, which carries no receipt */
    M17L_DSW_RECEIPT_LATE,      /* UNCERTAIN: a receipt was asked for and none came in the wait */
    M17L_DSW_NO_RESULT,         /* UNCERTAIN: the radio gave no result in time (M17L_WHY_NO_RESULT) */
    M17L_DSW_RESTART,           /* UNCERTAIN: loaded from a saved image after a restart, the result was not kept */
    M17L_DSW_RADIO,             /* FAILED: the radio's reason is in the message's why (m17l_why_t) */
#if M17L_RELIABLE
    M17L_DSW_REJECTED,          /* FAILED: the station answered "rejected" (reliable messaging) */
    M17L_DSW_NO_ACK,            /* UNCERTAIN: sent up to the retry limit, no acknowledgement (reliable messaging) */
    M17L_DSW_EXPIRED,           /* FAILED: never got on the air in the bounded wait (reliable messaging) */
#endif
    M17L_DSW_COUNT
} m17l_dsw_t;

typedef struct {
    uint8_t state;      /* m17l_ds_t */
    uint8_t why;        /* m17l_dsw_t */
} m17l_ds_info_t;

/* The state of a message. out: from Sent. now_ms: the clock the store's stamps use. radio_tx: the radio is
 * transmitting now (the only evidence for TRANSMITTING). receipt_wait_ms: how long a receipt is waited for */
m17l_ds_info_t m17l_conv_ds(const m17l_msg_t *msg, bool out, uint32_t now_ms, bool radio_tx, uint32_t receipt_wait_ms);
const char *m17l_ds_name(uint8_t ds);       /* "DRAFT", "QUEUED", ... (logs, tests, the host) */
const char *m17l_dsw_name(uint8_t why);     /* "wait_ptt", ... */
/* The default receipt wait (the Phase 11 UI constant): a receipt rides on the station's next own transmission */
#define M17L_CONV_RECEIPT_WAIT_MS 120000u

/* ---- local state (RAM; see STORAGE_INTERFACE.md for Phase 18A) ----------------------------------------------------- */
#ifndef M17L_CONV_FAV_MSGS
#define M17L_CONV_FAV_MSGS 8u
#endif
#ifndef M17L_CONV_FAV_PEERS
#define M17L_CONV_FAV_PEERS 8u
#endif
typedef enum { M17L_CF_ALL = 0, M17L_CF_UNREAD, M17L_CF_FAILED, M17L_CF_FAVORITE, M17L_CF_COUNT } m17l_conv_filter_t;
const char *m17l_conv_filter_name(uint8_t f);   /* "all", "unread", "failed", "favorite" */

typedef struct {
    uint32_t fav_msg[M17L_CONV_FAV_MSGS];       /* local ids of favorite messages, 0: free */
    uint64_t fav_peer[M17L_CONV_FAV_PEERS];     /* favorite conversations (M17 addresses), 0: free */
    uint8_t qfav[M17L_MSGR_QUICK];              /* favorite quick replies by stable id (1..99), 0: free */
    uint8_t filter;                             /* m17l_conv_filter_t of the conversation list */
    uint8_t gen;                                /* moves on every change (a store writes when it moved) */
} m17l_conv_state_t;

void m17l_conv_state_init(m17l_conv_state_t *st);
bool m17l_conv_fav_msg(const m17l_conv_state_t *st, uint32_t local);
/* on: add (false when all M17L_CONV_FAV_MSGS are used: nothing changes) or remove (true even if it was not one) */
bool m17l_conv_set_fav_msg(m17l_conv_state_t *st, uint32_t local, bool on);
bool m17l_conv_fav_peer(const m17l_conv_state_t *st, uint64_t peer);
bool m17l_conv_set_fav_peer(m17l_conv_state_t *st, uint64_t peer, bool on);
bool m17l_conv_qfav(const m17l_conv_state_t *st, uint8_t quick_id);
bool m17l_conv_set_qfav(m17l_conv_state_t *st, uint8_t quick_id, bool on);
/* Forget favorites of messages and quick replies that are gone. Conversation favorites stay (a station can write
 * again). Returns how many entries went */
unsigned m17l_conv_prune(m17l_conv_state_t *st, const m17l_msgr_t *m);

/* ---- the conversation list ----------------------------------------------------------------------------------------- */
typedef struct {
    uint64_t peer;
    uint8_t last;           /* reference of the newest message (0xFF: only a draft) */
    uint8_t total, unread, failed, uncertain, fav_msgs;
    bool fav, draft;
} m17l_conv_sum_t;

/* One row per conversation that passes the filter, into rows[M17L_CONV_ROWS] as the reference of its newest message
 * (or 0xFF for a conversation that holds only the draft). Favorite conversations first, then newest first; a message
 * without a stamp sorts as the oldest. draft_peer: the station of the draft (0: none), shown as a conversation even
 * with no message yet. Returns the count */
uint8_t m17l_conv_list(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint8_t filter, uint64_t draft_peer,
                       uint32_t now_ms, uint8_t rows[M17L_CONV_ROWS]);
/* The peer of a row of m17l_conv_list (draft_peer for a 0xFF row) */
uint64_t m17l_conv_row_peer(const m17l_msgr_t *m, uint8_t row, uint64_t draft_peer);
void m17l_conv_summary(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint64_t peer, uint64_t draft_peer,
                       uint32_t now_ms, m17l_conv_sum_t *out);
/* The messages with peer, oldest first (a message without a stamp first of all), into rows. Returns the count */
uint8_t m17l_conv_thread(const m17l_msgr_t *m, uint64_t peer, uint8_t rows[M17L_CONV_ROWS]);
/* m arrived or went out after n: a signed difference of the stamps (holds across the 32-bit wrap) */
bool m17l_conv_newer(const m17l_msg_t *a, const m17l_msg_t *b);

/* ---- management (local only: nothing is sent; each returns how many messages it changed) --------------------------- */
unsigned m17l_conv_mark_read(m17l_msgr_t *m, uint64_t peer);
/* Every message with peer, in and out, favorites included (the confirmation screen names how many): their favorite
 * marks go too. The conversation's own favorite mark stays only if keep_fav */
unsigned m17l_conv_delete(m17l_msgr_t *m, m17l_conv_state_t *st, uint64_t peer, bool keep_fav);
/* Received messages already read and not favorites. Sent messages and unread or favorite ones stay */
unsigned m17l_conv_clear_read_count(const m17l_msgr_t *m, const m17l_conv_state_t *st);
unsigned m17l_conv_clear_read(m17l_msgr_t *m, m17l_conv_state_t *st);
/* Delete one message and its favorite mark */
bool m17l_conv_delete_msg(m17l_msgr_t *m, m17l_conv_state_t *st, uint32_t local);

/* ---- search: the query in the text, the callsign or the contact name. Phase 19B.2: compared folded (ASCII case,
 * Hebrew final letters, niqqud ignored, white space runs, maqaf and geresh; HEBREW_SEARCH.md); the text is unchanged */
bool m17l_conv_contains(const char *hay, const char *needle);
typedef bool (*m17l_conv_name_fn)(void *ctx, uint64_t addr, char *out, size_t cap);
bool m17l_conv_match(const m17l_msg_t *msg, const char *query, const char *name);
/* Matching messages, newest first, into rows. name: the contact name of an address (may be NULL) */
uint8_t m17l_conv_search(const m17l_msgr_t *m, const char *query, m17l_conv_name_fn name, void *ctx,
                         uint8_t rows[M17L_CONV_ROWS]);

/* ---- quick replies ------------------------------------------------------------------------------------------------- */
/* Slots that hold a reply, favorites first, each group in slot order. Returns the count */
uint8_t m17l_conv_quick_order(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint8_t order[M17L_MSGR_QUICK]);
/* The first empty slot, or -1 when every slot holds a reply (the store is full) */
int m17l_conv_quick_free(const m17l_msgr_t *m);
unsigned m17l_conv_quick_used(const m17l_msgr_t *m);
/* Add a reply in the first empty slot: its slot, or -1 (full, or a text the store refuses) */
int m17l_conv_quick_add(m17l_msgr_t *m, const char *utf8);
/* Phase 19B.3: a copy of slot i's reply in a free slot, placed just below it: its slot, or -1 (full or empty slot).
 * The copy gets its own id; favorites stay with the original */
int m17l_conv_quick_dup(m17l_msgr_t *m, unsigned i);
/* Move slot i one down (false: the last reply, or nothing below it) */
bool m17l_conv_quick_move_down(m17l_msgr_t *m, unsigned i);
/* Whether a text can be a quick reply, and why not (the editor already stops at the limit) */
typedef enum { M17L_QT_OK = 0, M17L_QT_EMPTY, M17L_QT_TOO_LONG, M17L_QT_INVALID } m17l_qtext_t;
m17l_qtext_t m17l_conv_quick_check(const char *utf8);
/* Delete slot i and its favorite mark */
bool m17l_conv_quick_delete(m17l_msgr_t *m, m17l_conv_state_t *st, unsigned i);

/* ---- persistence image of the local state (magic "M17C", version 1, length, CRC-32) -------------------------------- */
#define M17L_CONV_IMG_MAX (12u + 4u * M17L_CONV_FAV_MSGS + 6u * M17L_CONV_FAV_PEERS + M17L_MSGR_QUICK + 1u + 4u)
size_t m17l_conv_state_save(const m17l_conv_state_t *st, uint8_t *out, size_t cap);
bool m17l_conv_state_load(m17l_conv_state_t *st, const uint8_t *in, size_t len);

/* The storage interface Phase 18A implements (STORAGE_INTERFACE.md). Records are whole images; a write replaces one.
 * The in-memory store below is the only implementation in Phase 19A: nothing survives a power cycle */
enum { M17L_STORE_REC_MSGR = 1, M17L_STORE_REC_CONV = 2 };
typedef struct {
    bool (*read)(void *ctx, uint8_t rec, uint8_t *buf, size_t cap, size_t *len);
    bool (*write)(void *ctx, uint8_t rec, const uint8_t *buf, size_t len);
    void *ctx;
} m17l_conv_store_t;
typedef struct {
    uint8_t conv[M17L_CONV_IMG_MAX];
    size_t conv_len;
    unsigned writes;
} m17l_conv_memstore_t;
void m17l_conv_memstore_init(m17l_conv_memstore_t *ms, m17l_conv_store_t *ops);
bool m17l_conv_state_store(const m17l_conv_state_t *st, const m17l_conv_store_t *ops);
bool m17l_conv_state_restore(m17l_conv_state_t *st, const m17l_conv_store_t *ops);

#ifdef __cplusplus
}
#endif
#endif
