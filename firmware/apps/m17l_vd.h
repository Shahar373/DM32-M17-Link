/* SPDX-License-Identifier: MIT */
/*
 * M17Link VD ("voice data"): a small versioned application protocol for M17 stream data slots (the 8 data bytes of
 * every Codec 2 1600 voice+data frame) and for M17 packets. Spec: docs/protocol/M17LINK_VD.md.
 *
 *   message  = magic 0xD1 | type | flags | id:u16 | [dst: 6 bytes if F_DST] | len:u8 | body[len] | crc16
 *   in a stream, a message is cut into 8-byte slots: ctl | up to 7 message bytes
 *     ctl 0x00         idle (what a voice+data frame carries when there is nothing to send)
 *     ctl 1 S nnn sss  bit 7 set; S = first slot of a message; nnn = bytes in this slot - 1; sss = slot sequence mod 8
 *   in a packet (M17 packet type 0x00, RAW), the payload is one whole message
 *
 * Stream frames carry no CRC of their own (only the convolutional code), so every message ends in a CRC-16 (M17's
 * polynomial 0x5935, initial 0xFFFF) and a slot whose sequence breaks, or a lost frame, drops the message under way.
 *
 * Memory is fixed: the TX queue holds M17L_VD_TXQ messages, the receiver one message and a duplicate filter of
 * M17L_VD_DEDUP entries. The TX side is a single-producer single-consumer queue: m17l_vd_tx_slot() runs in the
 * audio path (copies at most 7 bytes, never blocks, never waits for data); producers push from any one task.
 * The physical layer is unchanged: these are ordinary M17 frames and packets.
 */
#ifndef M17L_VD_H
#define M17L_VD_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_VD_MAGIC 0xD1u            /* high nibble D: M17Link VD; low nibble: version 1 */
#define M17L_VD_MSG_MAX 112u           /* a whole encoded message */
#define M17L_VD_HDR_MIN 6u             /* magic type flags id id len */
#define M17L_VD_BODY_MAX (M17L_VD_MSG_MAX - M17L_VD_HDR_MIN - 6u - 2u)   /* 98: with a destination and the CRC */
#define M17L_VD_SLOT 8u
#define M17L_VD_SLOT_DATA 7u
#ifndef M17L_VD_TXQ
#define M17L_VD_TXQ 4u
#endif
#ifndef M17L_VD_DEDUP
#define M17L_VD_DEDUP 16u
#endif
#ifndef M17L_RELIABLE
#define M17L_RELIABLE 0                 /* CONFIG_M17LINK_RELIABLE: acknowledged addressed messages (RELIABLE_MESSAGING.md) */
#endif
#ifndef M17L_RC21
#define M17L_RC21 0                     /* CONFIG_M17LINK_RC21: per-message reception details, ACK latency (docs/rc2-1) */
#endif
#define M17L_VD_DEDUP_MS 600000u        /* a (source, id) seen in the last 10 min is a duplicate */
#define M17L_VD_TEXT_MAX 80u            /* UTF-8 bytes of a text message */

typedef enum {
    M17L_VD_TEXT = 1,       /* UTF-8 text */
    M17L_VD_LOCATION = 2,   /* lat_e7:i32 lon_e7:i32 alt_m:i16 flags:u8 (only ever sent after an explicit opt-in) */
    M17L_VD_BATTERY = 3,    /* mv:u16 percent:u8 (255: unknown) charging:u8 */
    M17L_VD_STATUS = 4,     /* code:u8 [text] */
    M17L_VD_TELEMETRY = 5,  /* n x (channel:u8 value:i32) */
    M17L_VD_ACK = 6,        /* acked id:u16 result:u8 */
    M17L_VD_LINKTEST = 7,   /* seq:u32 tx_ms:u32 seed:u8 pattern[...] (link tester, m17l_lt.h) */
    M17L_VD_ECHO = 8,       /* seq:u32 tx_ms:u32 rssi_dbm:i16 errs:u16 (the peer's answer to LINKTEST) */
    M17L_VD_TYPE_MAX = 8
} m17l_vd_type_t;

#define M17L_VD_F_ACKREQ 0x01u          /* the sender wants an ACK */
#define M17L_VD_F_DST 0x02u             /* a destination address follows the id (else: whoever the LSF addresses) */
#define M17L_VD_F_KNOWN 0x03u

typedef enum { M17L_VD_ACK_OK = 0, M17L_VD_ACK_DUP = 1, M17L_VD_ACK_REJECT = 2 } m17l_vd_ack_result_t;

typedef enum {
    M17L_VD_STATUS_AVAILABLE = 1, M17L_VD_STATUS_BUSY = 2, M17L_VD_STATUS_QRT = 3, M17L_VD_STATUS_MOBILE = 4,
    M17L_VD_STATUS_EMERGENCY_TEST = 5, M17L_VD_STATUS_CUSTOM = 255
} m17l_vd_status_t;

typedef struct {
    uint8_t type, flags;
    uint16_t id;
    uint64_t dst;                       /* 48-bit M17 address when F_DST */
    uint8_t len;
    uint8_t body[M17L_VD_BODY_MAX];
} m17l_vd_msg_t;

typedef struct {
    int32_t lat_e7, lon_e7;             /* degrees x 1e7 */
    int16_t alt_m;
    uint8_t flags;                      /* bit 0: altitude valid */
} m17l_vd_location_t;

typedef struct {
    uint16_t mv;
    uint8_t percent;                    /* 0-100, 255 unknown */
    uint8_t charging;
} m17l_vd_battery_t;

typedef enum {
    M17L_VD_OK = 0, M17L_VD_E_SHORT = -1, M17L_VD_E_MAGIC = -2, M17L_VD_E_TYPE = -3, M17L_VD_E_FLAGS = -4,
    M17L_VD_E_LEN = -5, M17L_VD_E_CRC = -6, M17L_VD_E_BODY = -7
} m17l_vd_err_t;

uint16_t m17l_vd_crc(const uint8_t *data, size_t len);
/* The encoded size (0: the message is invalid) */
size_t m17l_vd_encode(const m17l_vd_msg_t *m, uint8_t out[M17L_VD_MSG_MAX]);
/* Decode one whole message; returns its length (> 0) or an m17l_vd_err_t. Checks the body of known types */
int m17l_vd_decode(const uint8_t *in, size_t len, m17l_vd_msg_t *m);
/* The total length a message that starts with these bytes will have once complete (0: not yet known, < 0: bad) */
int m17l_vd_peek_len(const uint8_t *in, size_t have);

/* Strict UTF-8 check of n bytes (no NUL, no overlong forms, no surrogates); n == 0 is valid */
bool m17l_utf8_ok(const uint8_t *s, size_t n);

/* Body builders (false: does not fit / invalid) and readers */
bool m17l_vd_set_text(m17l_vd_msg_t *m, const char *utf8);
bool m17l_vd_set_location(m17l_vd_msg_t *m, const m17l_vd_location_t *l);
bool m17l_vd_get_location(const m17l_vd_msg_t *m, m17l_vd_location_t *l);
/* Location format B (Phase 16, docs/protocol/M17LINK_VD.md section 1.1): the 11-byte v1 body followed by
 * fix_time:u32 (UTC seconds since 1970, 0 unknown) and src_q:u8 (bits 0-2 source, bits 3-4 fix dimension), 16 bytes.
 * HOST TESTS AND SIMULATION ONLY: no firmware profile defines M17L_VD_LOC_V2, so a radio image neither sends nor
 * accepts it (a v1 receiver drops a 16-byte location body as malformed; it never misreads it) */
#ifndef M17L_VD_LOC_V2
#define M17L_VD_LOC_V2 0
#endif
#define M17L_VD_LOC_V1_LEN 11u
#define M17L_VD_LOC_V2_LEN 16u
enum {
    M17L_VD_LOC_SRC_GPS = 0,            /* the radio's own GPS receiver */
    M17L_VD_LOC_SRC_FIXED = 1,          /* typed in by the operator: never shown as a GPS fix */
    M17L_VD_LOC_SRC_DMR = 2,            /* learned over DMR */
    M17L_VD_LOC_SRC_OTHER = 3,
    M17L_VD_LOC_SRC_HOST = 4,           /* NMEA from a host (an external receiver) */
    M17L_VD_LOC_SRC_UNKNOWN = 7         /* a v1 body: the source is not carried */
};
#define M17L_VD_LOC_SRC(q) ((q) & 7u)
#define M17L_VD_LOC_DIM(q) (((q) >> 3) & 3u) /* 0 unknown, 1 2D, 2 3D */
#if M17L_VD_LOC_V2
typedef struct {
    m17l_vd_location_t loc;
    uint32_t fix_time;                  /* UTC seconds, 0 unknown */
    uint8_t src_q;
} m17l_vd_location2_t;
bool m17l_vd_set_location2(m17l_vd_msg_t *m, const m17l_vd_location2_t *l);
/* both bodies: a v1 body gives fix_time 0 and source M17L_VD_LOC_SRC_UNKNOWN */
bool m17l_vd_get_location2(const m17l_vd_msg_t *m, m17l_vd_location2_t *l);
#endif

/* Degrees x 1e7 as text with four decimals, truncated toward zero, e.g. "-0.5000", "32.0794". The sign is written
 * separately from the integer part, so values between -1 and 0 keep their minus sign (Phase 16 fix). Writes at most
 * M17L_VD_COORD_TEXT bytes including the NUL; returns the length, or 0 when cap is too small */
#define M17L_VD_COORD_TEXT 14
size_t m17l_vd_coord_text(char *out, size_t cap, int32_t e7);
bool m17l_vd_set_battery(m17l_vd_msg_t *m, const m17l_vd_battery_t *b);
bool m17l_vd_get_battery(const m17l_vd_msg_t *m, m17l_vd_battery_t *b);
bool m17l_vd_set_status(m17l_vd_msg_t *m, uint8_t code, const char *text);
bool m17l_vd_set_telemetry(m17l_vd_msg_t *m, const uint8_t *channels, const int32_t *values, unsigned n);
bool m17l_vd_set_ack(m17l_vd_msg_t *m, uint16_t acked, uint8_t result);
bool m17l_vd_get_ack(const m17l_vd_msg_t *m, uint16_t *acked, uint8_t *result);
/* Text and status text as a NUL-terminated copy (invalid UTF-8 rejected); false when the type has no text */
bool m17l_vd_get_text(const m17l_vd_msg_t *m, char *out, size_t cap);

/* ---- TX: messages to stream slots ------------------------------------------------------------------------------- */
typedef struct {
    uint8_t buf[M17L_VD_TXQ][M17L_VD_MSG_MAX];
    uint8_t len[M17L_VD_TXQ];
    uint8_t repeats[M17L_VD_TXQ];       /* copies to send */
    volatile uint8_t head;              /* producer */
    volatile uint8_t tail;              /* consumer */
    /* consumer state */
    uint8_t off, seq, sent_copies;
    /* counters (consumer) */
    uint32_t slots_data, slots_idle, msgs_sent, restarts;
    uint32_t refused;                   /* producer: queue full or bad message */
    /* producer: everything queued before index `cut` is withdrawn; the consumer applies it at its next slot */
    volatile uint8_t cut, cut_set;
} m17l_vd_tx_t;

void m17l_vd_tx_init(m17l_vd_tx_t *t);
/* Producer: queue an encoded message to be sent `repeats` (1-3) times. False: queue full */
bool m17l_vd_tx_push(m17l_vd_tx_t *t, const uint8_t *enc, size_t len, uint8_t repeats);
unsigned m17l_vd_tx_queued(const m17l_vd_tx_t *t);
/* Producer: withdraw every message queued so far (the radio's channel changed: they were meant for the old one). Safe
 * against the consumer, which preempts the producer and applies it before it reads the next slot */
void m17l_vd_tx_withdraw(m17l_vd_tx_t *t);
/* Consumer (the audio path): the next slot. False: idle (out is zeros). Never blocks */
bool m17l_vd_tx_slot(m17l_vd_tx_t *t, uint8_t out[M17L_VD_SLOT]);
/* Consumer: a transmission ended or starts: the message under way starts again from its first slot next time */
void m17l_vd_tx_restart(m17l_vd_tx_t *t);

/* ---- RX: stream slots to messages -------------------------------------------------------------------------------- */
typedef struct {
    uint64_t src;
    uint16_t id;
    uint8_t type;
#if M17L_RELIABLE
    uint16_t crc;       /* the message's own CRC: a new message that reuses an id (after a restart) is not a repeat */
#endif
    uint32_t at_ms;
} m17l_vd_seen_t;

typedef struct {
    uint8_t buf[M17L_VD_MSG_MAX];
    uint8_t have;
    uint8_t next_seq;
    bool active;
    m17l_vd_seen_t seen[M17L_VD_DEDUP];
    uint8_t seen_next;
    uint32_t slots, idle, msgs, dups, crc_fail, seq_breaks, lost_breaks, bad_header;
} m17l_vd_rx_t;

typedef enum { M17L_VD_RX_NONE = 0, M17L_VD_RX_NEW = 1, M17L_VD_RX_DUP = 2 } m17l_vd_rx_result_t;

void m17l_vd_rx_init(m17l_vd_rx_t *r);
/* One slot of a stream from src (the LSF source). lost: the frame was lost (its slot is unusable).
 * Returns NEW with *m filled when a message completed with a good CRC; DUP for a repeat of one seen recently
 * (*m filled too: the caller may still ACK it) */
m17l_vd_rx_result_t m17l_vd_rx_slot(m17l_vd_rx_t *r, uint64_t src, const uint8_t slot[M17L_VD_SLOT], bool lost,
                                    uint32_t now_ms, m17l_vd_msg_t *m);
/* A whole message from a packet (or anywhere): decode and run the duplicate filter */
m17l_vd_rx_result_t m17l_vd_rx_message(m17l_vd_rx_t *r, uint64_t src, const uint8_t *in, size_t len, uint32_t now_ms,
                                       m17l_vd_msg_t *m);
/* End of a stream: drop the message under way */
void m17l_vd_rx_end(m17l_vd_rx_t *r);

#ifdef __cplusplus
}
#endif
#endif
