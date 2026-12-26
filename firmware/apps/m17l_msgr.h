/* SPDX-License-Identifier: MIT */
/*
 * M17Link Radio Messenger: the message store and rules behind the radio's Messenger screens, independent of
 * RadioFoundry (the binding is firmware/rf_tree/core/m17link/m17link_apps.c). Spec: docs/architecture/MESSENGER.md.
 *
 *   send (UI) --packet--> ops.send_packet: one M17 packet through the radio's own TX path (central TX gate, CSMA,
 *                         TOT). Plain text without a receipt goes as standard M17 SMS (type 0x05) so that other M17
 *                         radios read it; with a receipt as an M17Link VD message (RAW, m17l_vd.h)
 *             --voice---> the VD queue: sent in the data half of the operator's next Codec 2 1600 transmission
 *   receive   standard SMS packets, VD packets and VD messages from voice+data streams -> inbox; ACK -> delivered;
 *             location, battery, status and telemetry -> the station table (and status texts to the inbox)
 *
 * The messenger never keys the transmitter by itself. Delivery receipts (opt-in) and opt-in location/battery reports
 * only ride on transmissions the operator starts (the VD queue); failed sends are resent only on the operator's ask.
 * Storage is RAM; m17l_msgr_save/load give a versioned, CRC-checked image for a persistent store (m17l_store.h) that
 * stays simulated until a flash region is approved (docs/architecture/MESSENGER.md, "Storage").
 */
#ifndef M17L_MSGR_H
#define M17L_MSGR_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_vd.h"

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17L_MSGR_INBOX
#define M17L_MSGR_INBOX 12u
#endif
#ifndef M17L_MSGR_SENT
#define M17L_MSGR_SENT 8u
#endif
#ifndef M17L_MSGR_QUICK
#define M17L_MSGR_QUICK 8u
#endif
#ifndef M17L_MSGR_QUICK_LEN
#define M17L_MSGR_QUICK_LEN 24u
#endif
#define M17L_MSGR_STATIONS 6u
/* The store's text limit in UTF-8 bytes. The default is the VD wire limit (80): what other M17Link radios accept.
 * A larger value (experimental: CONFIG_M17LINK_MSG_LONG) only changes what this radio stores and can send as
 * standard M17 SMS (type 0x05, which carries up to 821 bytes): a VD message (receipts, voice+data, status) still
 * holds 80 bytes at most, so a longer text goes as SMS without a receipt (M17L_MSG_F_LONG) and voice refuses it */
#ifndef M17L_MSGR_TEXT
#define M17L_MSGR_TEXT M17L_VD_TEXT_MAX
#endif
#if M17L_MSGR_TEXT < 80 || M17L_MSGR_TEXT > 250
#error "M17L_MSGR_TEXT: 80..250 (the save image stores a length byte; the VD limit is 80)"
#endif
#if M17L_MSGR_QUICK < 1 || M17L_MSGR_QUICK > 32 || M17L_MSGR_QUICK_LEN < 1 || M17L_MSGR_QUICK_LEN > M17L_MSGR_TEXT
#error "M17L_MSGR_QUICK: 1..32 entries of 1..M17L_MSGR_TEXT bytes"
#endif
/* true for the default sizes (80 / 8 x 24): the save image can then stay version 1, see m17l_msgr_save */
#define M17L_MSGR_SIZES_DEFAULT (M17L_MSGR_TEXT == 80 && M17L_MSGR_QUICK == 8 && M17L_MSGR_QUICK_LEN == 24)

typedef enum {
    M17L_MSG_QUEUED = 0,    /* voice: waits for the operator's next 1600 voice+data transmission */
    M17L_MSG_SENDING,       /* packet: handed to the radio, result not yet known */
    M17L_MSG_SENT,          /* on air (packet sent, or the whole message went out in a voice transmission) */
    M17L_MSG_DELIVERED,     /* the peer's receipt (ACK) arrived */
    M17L_MSG_FAILED,        /* the radio refused (TX inhibit, busy channel, no callsign, ...): Resend is manual */
    /* Reliable messaging (M17L_RELIABLE, docs/protocol/RELIABLE_MESSAGING.md). Never produced without it; a saved image
     * stores them as SENT or FAILED */
    M17L_MSG_AWAITING,      /* on air; the peer's acknowledgement has not arrived; a bounded retry is scheduled */
    M17L_MSG_REJECTED,      /* the peer answered "rejected" */
    M17L_MSG_UNKNOWN,       /* on air, retries used up, no acknowledgement: delivery unknown (a late one still counts) */
    M17L_MSG_EXPIRED        /* never got on air within the bounded wait (busy channel) */
} m17l_msg_state_t;

/* M17L_VIA_HD: an FP3 HD DATA transfer (M17L_HD_TX, docs/fp3/FULL.md): one station, always confirmed. Not kept in a saved image */
typedef enum { M17L_VIA_PACKET = 0, M17L_VIA_VOICE = 1, M17L_VIA_HD = 2 } m17l_via_t;
#ifndef M17L_HD_TX
#define M17L_HD_TX 0
#endif
/* The owner's repeat policy for FP3 (docs/protocol/RELIABLE_MESSAGING.md section 11): the operator chooses 1 to 3
 * transmissions, and Abort, disarm, TX inhibit and the end of a computer's session end the repeats. FP3 full only */
#ifndef M17L_REL_POLICY
#if M17L_RELIABLE && M17L_HD_TX
#define M17L_REL_POLICY 1
#else
#define M17L_REL_POLICY 0
#endif
#endif
/* FP3.1 (CONFIG_M17LINK_ROLE_AUTO, docs/fp31/s3/ROLE.md): a receipt belongs to who owns the receipts when it goes out, not only when the
 * message came. A computer that takes them over ends what waits here, and a receipt that is late is dropped, never kept for a later call */
#ifndef M17L_RCPT_OWNER
#define M17L_RCPT_OWNER 0
#endif
#define M17L_IS_HD(via) (M17L_HD_TX && (via) == M17L_VIA_HD)     /* false at compile time without it: other images do not change */
#if M17L_HD_TX
/* The type byte that hands send_packet a whole HD DATA object (hddata/m17link_hd/objects.py) and no M17 packet. Its token's
 * end is reported by m17l_msgr_hd_state, not by m17l_msgr_tx_result */
#define M17L_SEND_HD_OBJECT 0xD1u
#define M17L_HD_ENVELOPE 10u
#endif

#define M17L_MSG_F_UNREAD 0x01u
#define M17L_MSG_F_ACKREQ 0x02u
#define M17L_MSG_F_STATUS 0x04u     /* a status message (its code in `code`) */
#define M17L_MSG_F_SMS 0x08u        /* received/sent as standard M17 SMS (not VD) */
#define M17L_MSG_F_VOICE 0x10u      /* received in a voice+data stream */
#define M17L_MSG_F_LONG 0x20u       /* sent: longer than a VD message, so standard M17 SMS without a receipt */
#define M17L_MSG_F_CUT 0x40u        /* received (or loaded) longer than this radio stores: the end is cut, on a
                                     * UTF-8 character boundary. The UI can show that the text is incomplete */
#define M17L_MSG_F_BCAST 0x80u      /* received: addressed to everyone (the M17 broadcast address). Phase 19B: kept in
                                     * the save image; an image whose header says destinations were recorded
                                     * (M17L_MSGR_IMG_DST) restores M17L_DST_STATION for the others */

/* Phase 19B (docs/phase19b/BROADCAST_HANDLING.md): what the destination of a received message was. Set only from
 * the destination the radio decoded (LSF or the VD message's own address); never guessed. Sent messages keep 0:
 * their peer is the destination */
typedef enum {
    M17L_DST_UNKNOWN = 0,   /* not recorded (a message loaded from an image that did not record it) */
    M17L_DST_BCAST,         /* to everyone */
    M17L_DST_ME,            /* to this radio's own address */
    M17L_DST_OTHER,         /* to another station (accepted only while this radio had no callsign) */
    M17L_DST_STATION,       /* to one station, restored from an image (this radio or another: not kept) */
} m17l_dst_t;

typedef struct {
    uint32_t local;             /* nonzero, stable while the entry exists */
    uint16_t wire_id;           /* the VD message id (0 for standard SMS) */
    uint64_t peer;              /* sent: the destination; inbox: the source (48-bit M17 address) */
    uint32_t at_ms;
    uint32_t tok;               /* sent by packet: the radio's token while SENDING */
    uint8_t state, via, flags, code;
    uint8_t why;                /* sent: why it is FAILED (m17l_why_t), or 0; kept in RAM only, not in the store */
    uint8_t dst;                /* received: m17l_dst_t (Phase 19B; in the struct's padding: no RAM added) */
#if M17L_RELIABLE
    uint8_t tries, defers;      /* on-air transmissions so far; deferrals for a busy channel or radio */
    uint32_t due_ms, first_ms;  /* the next retry or acknowledgement deadline (0: none); when it was first handed over */
#endif
    char text[M17L_MSGR_TEXT + 1];  /* UTF-8 */
    uint8_t stale;                  /* sent: the radio left the channel it was sent on while the radio had it (in the
                                     * struct's end padding with the default text size) */
} m17l_msg_t;

typedef struct {
    uint64_t addr;
    uint32_t at_ms;
    bool has_loc, has_bat, has_status;
    m17l_vd_location_t loc;
    m17l_vd_battery_t bat;
    uint8_t status;
    uint8_t tele_n;
    uint8_t tele_ch[4];
    int32_t tele_val[4];
} m17l_station_t;

typedef struct {
    bool share_location;        /* opt-in: a position report with each 1600 voice transmission. Default off */
    bool share_battery;         /* opt-in: a battery report with each 1600 voice transmission. Default off */
    bool receipts;              /* opt-in: answer receipt requests (rides on the next own transmission). Off */
    bool ask_receipt;           /* request receipts for own messages. Default on */
    uint8_t via;                /* default route for new messages (m17l_via_t) */
#if M17L_REL_POLICY
    uint8_t attempts;           /* transmissions of one message until its receipt comes: 1 to M17L_REL_MAX_TRIES; 0: the most */
#endif
} m17l_msgr_settings_t;

/* Why a sent message is not on its way (Phase 12.2, docs/phase12/CSMA_DIAGNOSTICS.md). Only what the radio or the
 * messenger established; M17L_WHY_REFUSED when the binding gives no reason. Never a delivery statement */
typedef enum {
    M17L_WHY_NONE = 0,
    M17L_WHY_BUSY,              /* the channel stayed busy for the whole wait (radio result 2) */
    M17L_WHY_IDENTITY,          /* no valid own callsign: no source address */
    M17L_WHY_DESTINATION,       /* the destination is not a valid station or broadcast address */
    M17L_WHY_CONFIG,            /* the channel, CAN, callsign or M17 session changed before sending */
    M17L_WHY_INHIBIT,           /* transmit inhibit is on */
    M17L_WHY_NOT_NOW,           /* another radio activity (call, scan, transmit) or a transmit check */
    M17L_WHY_MODE,              /* the selected channel cannot send M17 */
    M17L_WHY_PREPARE,           /* the radio could not prepare the transmission */
    M17L_WHY_TX_FAILED,         /* the transmission started but did not complete */
    M17L_WHY_TIMEOUT,           /* the transmit time-out ended it */
    M17L_WHY_SLOT_BUSY,         /* the radio is still sending the previous message */
    M17L_WHY_TOO_LONG,          /* over what this route carries */
    M17L_WHY_QUEUE_FULL,        /* the voice+data queue is full */
    M17L_WHY_NO_RESULT,         /* the radio gave no result in time: the outcome is unknown */
    M17L_WHY_REFUSED,           /* refused, no reason reported */
#if M17L_REL_POLICY
    M17L_WHY_STOPPED,           /* the operator, or the computer that may use the radio, stopped it */
#endif
    M17L_WHY_COUNT
} m17l_why_t;
const char *m17l_why_name(uint8_t why);     /* a stable token for logs and the host ("busy", "identity", ...) */
/* A message waits this long for the radio's result before it reads failed with M17L_WHY_NO_RESULT (the radio
 * core ends every request within its 5 s channel wait plus 2.5 s of transmission) */
#define M17L_MSGR_RESULT_WAIT_MS 15000u

typedef struct {
    /* one M17 packet to dst: m17_type 0x05 (SMS, data = text + NUL) or 0x00 (RAW, data = a VD message).
     * The radio applies its own TX gate. Returns a nonzero token (m17l_msgr_tx_result reports it) or 0: refused */
    uint32_t (*send_packet)(void *ctx, uint64_t dst, uint8_t m17_type, const uint8_t *data, size_t len);
    uint64_t (*own)(void *ctx);         /* own M17 address (0: no callsign set) */
    uint32_t (*now_ms)(void *ctx);
    void (*notify)(void *ctx, const m17l_msg_t *m);    /* a new inbox message (UI notification), may be NULL */
    /* the current own position and battery, for opt-in reports (false: not available) */
    bool (*location)(void *ctx, m17l_vd_location_t *out);
    bool (*battery)(void *ctx, m17l_vd_battery_t *out);
    void *ctx;
    uint8_t (*why)(void *ctx);  /* why the last send_packet returned 0 (m17l_why_t); may be NULL */
    /* The radio context (channel, VFO frequency, CAN) a transmission would use now: another value for another one, 0 for
     * none. What waits to be sent belongs to the context it was made in and is ended when this changes. May be NULL:
     * no such check */
    uint32_t (*context)(void *ctx);
    uint16_t (*seed)(void *ctx);    /* an unpredictable number, asked once, for the first message id; may be NULL */
} m17l_msgr_ops_t;

typedef struct {
    uint32_t rx_sms, rx_vd, rx_dup, rx_acks, rx_reports, rx_not_for_us;
    uint32_t tx_packets, tx_refused, tx_voice_queued, tx_voice_sent, tx_acks_queued, reports_queued;
    uint32_t inbox_evicted, sent_evicted;
    uint32_t rx_cut;                    /* received texts stored with M17L_MSG_F_CUT */
    uint32_t ctx_changes, ctx_ended;    /* the radio left a channel; messages and acknowledgements ended by it */
} m17l_msgr_counts_t;

#if M17L_RELIABLE
/* Timing and bounds of the experimental acknowledgement mechanism (the contract numbers: RELIABLE_MESSAGING.md §5) */
#define M17L_REL_MAX_TRIES 3u           /* on-air transmissions of one message: the first and two retries */
#define M17L_REL_ACK_WAIT_MS 6000u      /* after attempt n the acknowledgement may take n x this */
#define M17L_REL_DEFER_MS 2000u         /* a busy channel or radio: try again after this */
#define M17L_REL_MAX_DEFERS 30u         /* ... at most this often per message (then EXPIRED, or UNKNOWN once on air) */
#define M17L_REL_EXPIRE_MS 90000u       /* a message that is not on air after this long is EXPIRED */
#define M17L_REL_ACK_DELAY_MS 400u      /* the peer finished transmitting: give it time to turn round (+0..300 by id) */
#define M17L_REL_ACKQ 4u                /* acknowledgements waiting to go out (bounded; a retry from the sender asks again) */
#define M17L_REL_ACK_HAND_MS 13000u     /* M17L_RCPT_OWNER: not given to the radio later than this after the message. The radio waits for a
                                         * free channel for 5 s at most, and no sender waits longer than 3 x 6 s: 18 s */
#define M17L_REL_ACK_TRIES 3u           /* packet attempts per acknowledgement, then the voice route */
typedef struct {
    uint64_t dst;                       /* 0: free */
    uint16_t id;                        /* the message being acknowledged */
    uint8_t result, tries;
    uint32_t due_ms;
#if M17L_RCPT_OWNER
    uint32_t heard_ms;                  /* its latest copy came */
#endif
} m17l_ack_t;
typedef struct {
    uint32_t retries, acks_tx, acks_rx, ack_fallback, ack_dropped, dup_reacked, rejected, expired, unknown, deferred,
             late_acks, stray_acks, ack_host_owned;
} m17l_rel_counts_t;
#endif

typedef struct {
    m17l_msg_t inbox[M17L_MSGR_INBOX];  /* newest first */
    uint8_t n_inbox, unread;
    m17l_msg_t sent[M17L_MSGR_SENT];    /* newest first */
    uint8_t n_sent;
    char quick[M17L_MSGR_QUICK][M17L_MSGR_QUICK_LEN + 1];
    uint8_t quick_id[M17L_MSGR_QUICK];  /* stable id of each quick reply (1..99), 0 for an empty slot */
    uint8_t quick_gen;                  /* moves on every change to the quick replies (m17l_qsync refreshes on it) */
    m17l_station_t stations[M17L_MSGR_STATIONS];
    m17l_msgr_settings_t set;
    m17l_vd_rx_t rx;
    m17l_vd_tx_t *vtx;                  /* the stream queue (shared with the audio path), may be NULL */
    uint32_t vtx_sent_seen;             /* vtx->msgs_sent already accounted for */
    uint32_t vq[M17L_VD_TXQ];           /* what each queued VD message is: a sent entry's local id, or 0 */
    uint8_t vq_head, vq_tail;
    uint32_t next_local;
    uint16_t next_wire;
    bool wire_ready;                    /* next_wire was seeded, used or loaded (m17l_msgr_wire_ready) */
    uint32_t cx;                        /* the radio context at the last look (ops.context) */
    m17l_msgr_counts_t c;
#if M17L_RELIABLE
    m17l_ack_t ackq[M17L_REL_ACKQ];
    uint32_t ack_tok, ack_sent_ms;      /* the acknowledgement the radio has now (0: none) */
    uint8_t ack_cur;
    bool host_owner;                    /* a gateway host owns the receipts (m17l_msgr_set_host_owner) */
    m17l_rel_counts_t rel;
    /* Scratch for building one packet. The retry and acknowledgement pump runs from the poll, deep in the UI task's call
     * chain, where a stack frame of this size would cut the task's free stack below its floor; the messenger is used
     * from that one task only */
    struct {
        m17l_vd_msg_t msg;
#if M17L_HD_TX
        uint8_t buf[(M17L_HD_ENVELOPE + M17L_MSGR_TEXT > M17L_VD_MSG_MAX ? M17L_HD_ENVELOPE + M17L_MSGR_TEXT : M17L_VD_MSG_MAX) + 1u];
#else
        uint8_t buf[(M17L_VD_TEXT_MAX > M17L_VD_MSG_MAX ? M17L_VD_TEXT_MAX : M17L_VD_MSG_MAX) + 1u];
#endif
    } tx;
#endif
    m17l_msgr_ops_t ops;
} m17l_msgr_t;

void m17l_msgr_init(m17l_msgr_t *m, const m17l_msgr_ops_t *ops, m17l_vd_tx_t *vtx);

/* ---- sending (UI task). Each returns the sent entry's local id, or 0 when refused (empty or invalid text, no
 * callsign, VD queue full, radio refused: the entry then exists as FAILED, so the operator can resend it) -------- */
uint32_t m17l_msgr_send_text(m17l_msgr_t *m, uint64_t dst, const char *utf8, m17l_via_t via);
/* Texts over the VD limit (80 bytes, only with M17L_MSGR_TEXT > 80) go as standard M17 SMS, which carries no
 * receipt request. With a receipt asked for (settings) and a station as destination, m17l_msgr_send_text refuses
 * such a text (0): the receipt is never dropped silently. M17L_SEND_NO_RECEIPT_OK is the operator's explicit choice
 * of the receipt-less SMS route */
#define M17L_SEND_NO_RECEIPT_OK 0x01u
uint32_t m17l_msgr_send_text_opts(m17l_msgr_t *m, uint64_t dst, const char *utf8, m17l_via_t via, unsigned opts);
/* What sending this text would do, for the compose screen to tell the operator before Send */
typedef enum {
    M17L_ROUTE_OK = 0,              /* fits a VD message: packet (with receipt if asked) or voice */
    M17L_ROUTE_LONG_SMS,            /* over 80 bytes: plain M17 SMS, no receipt asked anyway */
    M17L_ROUTE_LONG_NEEDS_OK,       /* over 80 bytes and a receipt is asked: needs M17L_SEND_NO_RECEIPT_OK */
    M17L_ROUTE_LONG_NO_VOICE,       /* over 80 bytes by voice: refused (voice carries VD, 80 bytes) */
    M17L_ROUTE_TOO_LONG,            /* empty or over this radio's store (M17L_MSGR_TEXT) */
} m17l_route_t;
m17l_route_t m17l_msgr_route(const m17l_msgr_t *m, uint64_t dst, const char *utf8, m17l_via_t via);
uint32_t m17l_msgr_send_status(m17l_msgr_t *m, uint64_t dst, uint8_t code, const char *utf8, m17l_via_t via);
bool m17l_msgr_resend(m17l_msgr_t *m, uint32_t local);
#if M17L_REL_POLICY
/* No repeats any more; a receipt still counts. local: that message, also one that has not been on air (the operator).
 * local 0: every message; with M17L_WHY_INHIBIT also those not on air yet, else only repeats. Returns the token of a packet
 * the radio still has and that must not go out, for the binding to cancel; 0: none */
uint32_t m17l_msgr_stop(m17l_msgr_t *m, uint32_t local, uint8_t why);
#endif
/* The radio's verdict on a packet token from send_packet */
void m17l_msgr_tx_result(m17l_msgr_t *m, uint32_t token, bool sent);
/* The same, with the reason when it was not sent (m17l_why_t; 0 or out of range reads M17L_WHY_REFUSED) */
#if M17L_HD_TX
/* An HD DATA transfer of a message moved on: state is AWAITING (on air, not confirmed yet), DELIVERED, UNKNOWN, REJECTED or
 * FAILED (nothing was on air, why says the reason) */
void m17l_msgr_hd_state(m17l_msgr_t *m, uint32_t token, uint8_t state, uint8_t why);
#endif
void m17l_msgr_tx_result_why(m17l_msgr_t *m, uint32_t token, bool sent, uint8_t why);
/* A locally initiated 1600 voice+data transmission starts: queue the opt-in reports (location, battery) */
void m17l_msgr_voice_tx_start(m17l_msgr_t *m);
#if defined(M17L_APPS_POSREP) && M17L_APPS_POSREP
/* An automatic position report (m17l_apps.c, CONFIG_M17LINK_POSREP): one VD location message to broadcast, as an M17
 * packet of its own. Not a message of the operator's: nothing is kept in the sent list, and a refusal is not retried
 * here. The token from send_packet (0: refused now, or no own station address) */
uint32_t m17l_msgr_send_location(m17l_msgr_t *m, const m17l_vd_location_t *l);
/* The same to one destination: a station or broadcast */
uint32_t m17l_msgr_send_location_to(m17l_msgr_t *m, uint64_t dst, const m17l_vd_location_t *l);
#endif
/* Before a VD id is taken from next_wire: the first one after a start is random (ops.seed), so a restarted radio does
 * not repeat the ids it used before and an acknowledgement still in flight for one of those matches nothing */
void m17l_msgr_wire_ready(m17l_msgr_t *m);
/* The radio's context is looked at (sends and the poll do it themselves). On a change, what was made for the old one
 * ends: a message not yet on air FAILED and one waiting for its acknowledgement UNKNOWN, both M17L_WHY_CONFIG; pending
 * acknowledgements and everything queued for a voice transmission are dropped. Resend, by hand, uses the new context */
void m17l_msgr_context(m17l_msgr_t *m);
#if M17L_RELIABLE
void m17l_msgr_drop_acks(m17l_msgr_t *m);
#endif
/* Housekeeping (UI task, any rate): voice messages the stream has carried become SENT */
void m17l_msgr_poll(m17l_msgr_t *m);
#if M17L_RELIABLE
/* true while the radio's packet slot or the channel is wanted by a message or an acknowledgement: automatic position
 * reports wait (m17l_apps.c). Bounded: a pending acknowledgement, a message not yet on air, or the first wait */
bool m17l_msgr_reliable_busy(const m17l_msgr_t *m);
/* A gateway host is attached (its role, KISS_INTERFACE.md 2.4) and owns the receipts of messages addressed to this
 * station: the radio does not acknowledge them too. Messages the radio's own messenger sends are unaffected */
void m17l_msgr_set_host_owner(m17l_msgr_t *m, bool owned);
#if M17L_RCPT_OWNER
/* The computer took the receipts over: what waits is dropped. Returns the token of one the radio core has, 0: none */
uint32_t m17l_msgr_acks_end(m17l_msgr_t *m);
#endif
#endif

/* ---- receiving (one task: the binding serialises) ---------------------------------------------------------------- */
void m17l_msgr_rx_sms(m17l_msgr_t *m, uint64_t src, uint64_t dst, const char *utf8);
/* A text of n bytes another application layer received for this radio (utf8[n] is NUL). True only when it is in the
 * inbox: 1..M17L_MSGR_TEXT bytes of valid UTF-8 without a NUL */
bool m17l_msgr_rx_app(m17l_msgr_t *m, uint64_t src, uint64_t dst, const char *utf8, size_t n);
/* An M17 packet of type 0x00 whose data may be a VD message (false: not ours) */
bool m17l_msgr_rx_packet(m17l_msgr_t *m, uint64_t src, uint64_t dst, const uint8_t *data, size_t len);
/* One stream data slot of a voice+data transmission from src to dst (lost: frame lost) */
void m17l_msgr_rx_slot(m17l_msgr_t *m, uint64_t src, uint64_t dst, const uint8_t slot[8], bool lost);
void m17l_msgr_rx_end(m17l_msgr_t *m);

/* ---- the screens ------------------------------------------------------------------------------------------------- */
const m17l_msg_t *m17l_msgr_inbox_at(const m17l_msgr_t *m, unsigned i);
const m17l_msg_t *m17l_msgr_sent_at(const m17l_msgr_t *m, unsigned i);
const m17l_msg_t *m17l_msgr_find(const m17l_msgr_t *m, uint32_t local);
bool m17l_msgr_mark_read(m17l_msgr_t *m, uint32_t local);
bool m17l_msgr_mark_unread(m17l_msgr_t *m, uint32_t local);    /* inbox only; false: no such message */
bool m17l_msgr_delete(m17l_msgr_t *m, uint32_t local);
const m17l_station_t *m17l_msgr_station_at(const m17l_msgr_t *m, unsigned i);
/* Quick replies (stable ids 1..99, slot order = display order; see docs/architecture/QUICK_REPLY_BACKEND.md).
 * set_quick: a text keeps the slot's id or takes the lowest free one; "" empties the slot. False: refused, unchanged */
bool m17l_msgr_set_quick(m17l_msgr_t *m, unsigned i, const char *text);
uint8_t m17l_msgr_quick_id(const m17l_msgr_t *m, unsigned i);   /* 0: an empty slot */
/* Reorder and delete keep each text with its id (slots that hold a reply only; false: refused, unchanged). The UI
 * must use these, not copy texts itself: an empty text with a nonzero id makes the save image invalid */
bool m17l_msgr_quick_move(m17l_msgr_t *m, unsigned from, unsigned to);
bool m17l_msgr_quick_delete(m17l_msgr_t *m, unsigned i);
/* Put the built-in quick replies back (ids 1..8 in slot order; the radio's settings screen "Restore my replies").
 * Bounded by both the slot count and the 8 built-ins: slots past them stay empty (M17L_MSGR_QUICK may be 12) */
void m17l_msgr_quick_defaults(m17l_msgr_t *m);
bool m17l_quick_text_ok(const char *t, size_t n, size_t max);
const char *m17l_state_name(uint8_t state);

/* ---- persistence: a versioned image (magic, version, length, CRC-32) of the inbox, sent list, quick messages and
 * settings. save returns its size (0: cap too small); load accepts only a whole, valid image of this version ------ */
/* The largest image m17l_msgr_save can write for this build's sizes (v2 adds 3 bytes and one id per quick entry) */
/* Phase 19B: header settings bit: every received message's destination is recorded (M17L_MSG_F_BCAST). Older
 * builds ignore the bit and the flag; the image version does not change */
#define M17L_MSGR_IMG_DST 0x20u
#define M17L_MSGR_IMG_MSG (17u + M17L_MSGR_TEXT)   /* 16 fixed bytes, a length byte, the text */
#define M17L_MSGR_IMG_MAX (14u + 3u + M17L_MSGR_QUICK * (2u + M17L_MSGR_QUICK_LEN) + 2u + \
                           (M17L_MSGR_INBOX + M17L_MSGR_SENT) * M17L_MSGR_IMG_MSG + 4u)
size_t m17l_msgr_save(const m17l_msgr_t *m, uint8_t *out, size_t cap);
bool m17l_msgr_load(m17l_msgr_t *m, const uint8_t *in, size_t len);
uint32_t m17l_crc32(const uint8_t *data, size_t len);

#ifdef __cplusplus
}
#endif
#endif
