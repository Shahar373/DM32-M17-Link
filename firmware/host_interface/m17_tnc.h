/* SPDX-License-Identifier: MIT */
/*
 * M17 KISS TNC state machine for the DM32 firmware (portable, no heap).
 *
 * Implements docs/protocol/KISS_INTERFACE.md on the radio side. All radio
 * access goes through m17_tnc_hal_t so the same code runs in host unit tests
 * (tests/unit/test_tnc.c) and, later, inside RadioFoundry's host link as a
 * separate "M17 KISS" personality (it cannot share the APRS KISS TNC: there
 * port 0 carries AX.25).
 *
 * Safety invariants (tested):
 *   - starts disarmed; only hal->operator_confirmed() can complete arming
 *   - TX_DISARM / ABORT always work; profile without TX refuses arming
 *   - SRC of every LSF the host supplies must equal the radio's own callsign
 *   - max TX duration, 80 ms underrun watchdog, bounded buffers
 */
#ifndef M17LINK_M17_TNC_H
#define M17LINK_M17_TNC_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17link/kiss.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Gateway metadata (F1-F5 of gateway/docs/integration/FIRMWARE_HANDOFF.md, KISS_INTERFACE.md 2.4): the host role, RX_META
 * and GET_INFO's gateway bytes. A RadioFoundry build (it always defines CONFIG_M17LINK_KISS) has them only with
 * CONFIG_M17LINK_GW_META=1, so every other image builds the TNC as before; this repository's host builds: on */
#ifndef M17L_GW_META
#if defined(CONFIG_M17LINK_GW_META)
#define M17L_GW_META CONFIG_M17LINK_GW_META
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_GW_META 0
#else
#define M17L_GW_META 1
#endif
#endif

/* Receive event ids (KISS_INTERFACE.md 2.4.1): RX_META that names the exact packet it measured, for a host that asks. A
 * RadioFoundry build has them only with CONFIG_M17LINK_RX_EVENT=1; this repository's host builds: on */
#ifndef M17L_RX_EVENT
#if defined(CONFIG_M17LINK_RX_EVENT)
#define M17L_RX_EVENT (CONFIG_M17LINK_RX_EVENT && M17L_GW_META)
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_RX_EVENT 0
#else
#define M17L_RX_EVENT M17L_GW_META
#endif
#endif

#define M17_TNC_STREAM_QUEUE 4      /* frames buffered ahead of the modem (spec: about 2) */
#define M17_TNC_UNDERRUN_MS 80
#define M17_TNC_FRAME_MS 40

/* What the radio reports about its own side of host transmissions (CR-003..006). The radio fills what it knows and
 * sets the matching M17_TNC_RS_* bit in `valid`; a field without its bit is reported as unknown, never as zero. */
#define M17_TNC_RS_ZERO_FILL  0x01u   /* zero_fill */
#define M17_TNC_RS_BUSY       0x02u   /* busy, ended_well */
#define M17_TNC_RS_QUEUE      0x04u   /* queued, capacity */
#define M17_TNC_RS_INHIBIT    0x08u   /* inhibit */
#define M17_TNC_RS_DENY       0x10u   /* deny */
#define M17_TNC_RS_CHANNEL    0x20u   /* channel_busy, rx_active */
#define M17_TNC_ST_PACKET_END 0x40u   /* in the same byte of GET_STATUS, set by the TNC: packet_result becomes the packet's real
                                       * end, and tx_bursts counts it when it goes on air (hal packet_state) */
typedef struct m17_tnc_radio {
    uint8_t valid;
    bool busy;                 /* a host stream is queued in the radio or on air (TX not finished) */
    bool ended_well;           /* the last host stream ended after its EOS frame, nothing cut */
    bool inhibit;              /* the radio refuses every TX now (TX inhibit setting, RX-only channel or build) */
    bool channel_busy, rx_active;
    uint8_t queued, capacity;  /* host stream frames waiting in the radio, and room */
    uint8_t deny;              /* M17_TNC_REFUSE_* of a TX the radio is refusing now, 0 none */
    uint32_t zero_fill;        /* stream frames the radio filled with zeros (empty ring), since boot */
} m17_tnc_radio_t;

/* GET_STATUS extension, last_refusal (the codes host/sdk/python/m17link/kiss.py REFUSAL_REASONS names) */
enum {
    M17_TNC_REFUSE_NONE, M17_TNC_REFUSE_NOT_ARMED, M17_TNC_REFUSE_INHIBIT, M17_TNC_REFUSE_BUSY_CHANNEL,
    M17_TNC_REFUSE_SRC_MISMATCH, M17_TNC_REFUSE_NOT_M17, M17_TNC_REFUSE_ENCRYPTED, M17_TNC_REFUSE_STILL_ON_AIR,
    M17_TNC_REFUSE_NO_TX_PROFILE, M17_TNC_REFUSE_MAX_TIME,
    M17_TNC_REFUSE_RADIO,          /* 10: the radio declined for a reason of its own */
    M17_TNC_REFUSE_QUEUE_FULL,     /* 11: a stream frame found the radio's queue full (frame dropped) */
    M17_TNC_REFUSE_NOT_ASKED,      /* 12: armed, but no request shortly before (M17_TNC_ASKED_MS). TX stays armed */
    M17_TNC_REFUSE_LOCAL_PTT,      /* 13: the operator pressed PTT since the host attached (m17link_autorole.h) */
};
/* GET_STATUS extension, last_result: what became of the latest host TX */
enum {
    M17_TNC_RESULT_NONE, M17_TNC_RESULT_SENT,          /* stream aired to its EOS, nothing zero-filled */
    M17_TNC_RESULT_SENT_ZERO_FILL,                     /* aired to its EOS, with frames the radio zero-filled */
    M17_TNC_RESULT_ABORTED,                            /* ABORT, disarm or another port during the stream */
    M17_TNC_RESULT_UNDERRUN,                           /* the 80 ms watchdog ended it */
    M17_TNC_RESULT_MAX_TIME, M17_TNC_RESULT_REFUSED,   /* see last_refusal */
    M17_TNC_RESULT_RADIO_ENDED,                        /* the radio ended it before the EOS frame aired */
    M17_TNC_RESULT_PACKET_QUEUED,                      /* a packet handed to the radio's TX pipeline */
    M17_TNC_RESULT_HANDED_OFF,                         /* stream handed over; this radio reports no end */
};
#define M17_TNC_STATUS_V1_LEN 27
/* v1: 12 bytes (Session 1's proposal); v2 appends 5; v3 (Phase 9, S2-B) appends 7 more: per-transaction results.
 * Bytes 0..16 keep their v2 meaning byte for byte, so a v2 host reads a v3 answer unchanged */
#define M17_TNC_STATUS_EXT_VERSION 3
#define M17_TNC_STATUS_EXT_LEN 24
#define M17_TNC_STATUS_EXT_V2_LEN 17
/* A host's rights end with everything it asked for (KISS_INTERFACE.md 2.9): ABORT, disarm and a role change also take back a
 * packet that waits in the radio for a free channel, and a GET_INFO out of sequence, which is a new program on the port,
 * disarms. A RadioFoundry build has it only with CONFIG_M17LINK_HD_TX=1, so every other image stays as it was; this
 * repository's host builds: on */
#ifndef M17L_TX_WITHDRAW
#if defined(CONFIG_M17LINK_HD_TX)
#define M17L_TX_WITHDRAW CONFIG_M17LINK_HD_TX
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_TX_WITHDRAW 0
#else
#define M17L_TX_WITHDRAW 1
#endif
#endif
/* The automatic role's operations and the unit identity (m17link_autorole.h, docs/fp31/s3/ENABLING.md). A RadioFoundry build has
 * them only with CONFIG_M17LINK_ROLE_AUTO=1; this repository's host builds: on */
#ifndef M17L_ROLE_AUTO
#if defined(CONFIG_M17LINK_ROLE_AUTO)
#define M17L_ROLE_AUTO (CONFIG_M17LINK_ROLE_AUTO && M17L_TX_WITHDRAW && M17L_GW_META)
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_ROLE_AUTO 0
#else
#define M17L_ROLE_AUTO (M17L_TX_WITHDRAW && M17L_GW_META)
#endif
#endif
/* requests that may be lost between two that arrive; further apart, or backwards: another program */
#define M17_TNC_SEQ_LOST 8u
/* A program that says nothing about itself is known by its silence only. So everything a host sends on air needs a request with the
 * very next number this shortly before: GET_STATUS, which a sender asks for anyway */
#define M17_TNC_ASKED_MS 800u
/* after this much silence no request counts as lost: a number that is not the next one is another program's */
#define M17_TNC_QUIET_MS 4000u
/* the host is taken to be there (who answers HD DATA) */
#define M17_TNC_PRESENT_MS 12000u
/* what became of a packet the radio took (m17_tnc_hal_t packet_state) */
enum { M17_TNC_PKT_WAITS, M17_TNC_PKT_ON_AIR, M17_TNC_PKT_SENT, M17_TNC_PKT_CUT, M17_TNC_PKT_BUSY, M17_TNC_PKT_REFUSED };
/* The raw frame port of the FP3 laboratory (docs/hd-data/RAW_FRAME_INTERFACE.md): KISS data frames on port 3, handed on
 * unread. Off: port 3 is a protocol violation, as before, and there is no code for it */
#ifndef M17L_HDRAW
#if defined(CONFIG_M17LINK_HD_DATA)
#define M17L_HDRAW CONFIG_M17LINK_HD_DATA
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_HDRAW 0
#else
#define M17L_HDRAW 1
#endif
#endif

/* extension flag bits (byte 1) */
#define M17_TNC_ST_ON_AIR       0x01u
#define M17_TNC_ST_TX_INHIBIT   0x02u
#define M17_TNC_ST_CHANNEL_BUSY 0x04u
#define M17_TNC_ST_RX_ACTIVE    0x08u

typedef struct {
    /* time and host link */
    uint32_t (*now_ms)(void *ctx);
    void (*host_write)(void *ctx, const uint8_t *data, size_t len);
    /* radio side: return false to refuse (busy, channel not M17, ...) */
    /* packet body = head[0..nhead) followed by data[0..len): type specifier + data, CRC not included.
     * Two segments so the TNC needs no 823-byte copy on the stack. */
    bool (*tx_packet)(void *ctx, const uint8_t lsf[30], const uint8_t *head, size_t nhead,
                      const uint8_t *data, size_t len);
    bool (*tx_stream_begin)(void *ctx, const uint8_t lsf[30]);
    bool (*tx_stream_frame)(void *ctx, uint16_t fn, bool eos, const uint8_t payload[16]);
    void (*tx_stream_end)(void *ctx, bool aborted);
    bool (*operator_confirmed)(void *ctx);   /* operator pressed "allow host TX" on the radio */
    void (*set_polarity)(void *ctx, bool rx_invert, bool tx_invert);
    void *ctx;
    /* optional (NULL: the status extension reports what the TNC itself knows). Last, so older positional
     * initializers stay valid */
    void (*radio_status)(void *ctx, struct m17_tnc_radio *out);
    /* optional, both or neither (NULL: QR_GET/QR_SET answer ERR_UNKNOWN_OPCODE, as older firmware). Called in the
     * TNC's task. quick_get: the QR_GET answer (version, flags, set_seq, set_status, record) in a buffer the binding
     * owns until the next call; its length, 0 if there is none. quick_set: M17_TNC_QR_BUSY while an earlier SET is
     * still pending, otherwise the m17l_quick_status_t of the check (0: accepted, *seq set) */
    size_t (*quick_get)(void *ctx, const uint8_t **out);
    uint8_t (*quick_set)(void *ctx, const uint8_t *rec, size_t len, uint8_t *seq);
    /* optional (NULL: GET_DEVICE answers ERR_UNKNOWN_OPCODE, as older firmware): the device status record v1
     * (GATEWAY_SESSION_V1.md 3) in a buffer the binding owns until the next call; its length, 0 if there is none */
    size_t (*device_status)(void *ctx, const uint8_t **out);
#if M17L_HDRAW
    /* optional (NULL: a violation): the payload of a KISS data frame on port 3 */
    void (*hdraw)(void *ctx, const uint8_t *payload, size_t len);
#endif
#if M17L_TX_WITHDRAW
    /* optional: the radio drops what the host handed over and has not left yet. True: a packet was still there */
    bool (*tx_withdraw)(void *ctx);
    /* optional: M17_TNC_PKT_* of the last packet tx_packet took. Without it a packet counts as sent when it is handed over */
    uint8_t (*packet_state)(void *ctx);
#endif
#if M17L_ROLE_AUTO
    /* optional: ROLE_GET, HOST_ATTACH, HOST_DETACH and IDENT, their arguments' length checked. The answer in a buffer the binding owns
     * until the next call; 0: none. role_hold: every host transmission is refused with M17_TNC_REFUSE_LOCAL_PTT */
    size_t (*role_op)(void *ctx, uint8_t opcode, const uint8_t *args, const uint8_t **out);
    bool (*role_hold)(void *ctx);
#endif
} m17_tnc_hal_t;

#define M17_TNC_QR_BUSY 0xFEu

typedef struct {
    uint64_t own_src;          /* base-40 encoded callsign of this radio (required for TX) */
    uint8_t can;               /* channel access number used in LSFs the TNC builds (port 0) */
    uint32_t capabilities;     /* M17L_CAP_* of this build profile */
    uint16_t max_tx_seconds;   /* <= firmware TOT */
    const char *firmware;
    const char *profile;
} m17_tnc_config_t;

typedef struct {
    uint32_t frames_in, tx_bursts, tx_refused, tx_aborted, underruns, max_duration_stops;
    uint32_t dropped_host_frames, dropped_rx_frames, protocol_violations, src_mismatch;
    uint32_t tx_completed;     /* host streams the radio aired to their EOS frame */
} m17_tnc_counters_t;

typedef enum { M17_TNC_IDLE, M17_TNC_STREAM } m17_tnc_state_t;

typedef struct {
    m17_tnc_hal_t hal;
    m17_tnc_config_t cfg;
    kiss_decoder_t dec;
    m17_tnc_counters_t c;
    m17_tnc_state_t state;
    bool armed, arm_pending;
    uint32_t stream_start_ms, last_frame_ms;
    uint32_t stream_frames;
    uint8_t txdelay;
    bool full_duplex;
    /* status extension: the latest TX's outcome, and a stream the radio is still airing after its EOS frame */
    uint8_t last_refusal, last_result, result_seq;
    /* v3 (S2-B): result ownership per transaction. stream_id moves once per stream LSF the TNC handles (accepted or
     * refused); stream_result is that stream's outcome, M17_TNC_RESULT_NONE while it is open or draining; stream_drops
     * counts its frames the radio's queue refused (saturates at 255). Packets keep their own id and result, so a
     * packet can never overwrite a stream's result, and a queue-full event is never a result */
    uint8_t stream_id, stream_result, stream_refusal, stream_drops;
    uint8_t packet_id, packet_result, packet_refusal;
    bool packet_any;                 /* a host packet result exists (packet_id wraps through 0, so it cannot say this) */
    /* the latest host packet's message identity, when it is an M17Link VD message (RAW, magic 0xD1): type and id as the host
     * wrote them (the radio never rewrites them), valid for packet_id. 0 type: not a VD message */
    uint8_t packet_vd_type, pend_vd_type;
    uint16_t packet_vd_id, pend_vd_id;
    bool draining;
    uint32_t drain_zero_fill;
#if M17L_GW_META
    uint8_t host_role;         /* M17L_ROLE_*, from GET_INFO's argument; the port clears it when the session ends */
    uint8_t meta_seq;          /* RX_META sequence (wraps) */
#endif
#if M17L_RX_EVENT
    bool rx_event;             /* the host asked for receive event ids; the port clears it when the session ends */
#endif
#if M17L_TX_WITHDRAW
    uint8_t ctl_seq;           /* of the last control request */
    uint32_t seen_ms;          /* the program that was given the permission was last known to be there */
    uint32_t asked_ms;         /* ... and last proved it with the next number */
    uint8_t open_id;           /* the packet_id whose end the radio has not told yet */
    bool pkt_open, pkt_aired;
#endif
#if M17L_ROLE_AUTO
    uint16_t breaks;           /* times another program took the port over (ctl_seq) */
    bool declared;             /* the program that holds it now declared the gateway role itself */
#endif
} m17_tnc_t;

void m17_tnc_init(m17_tnc_t *t, const m17_tnc_hal_t *hal, const m17_tnc_config_t *cfg);
/* bytes from the host port */
void m17_tnc_host_bytes(m17_tnc_t *t, const uint8_t *data, size_t len);
/* call every few ms: arming confirmation and watchdogs */
void m17_tnc_poll(m17_tnc_t *t);
/* the radio's callsign or channel CAN changed: a new callsign disarms (arming was for the old one) */
void m17_tnc_set_station(m17_tnc_t *t, uint64_t own_src, uint8_t can);
/* operator or UI: immediate disarm (also on channel change, menu exit, low battery...) */
void m17_tnc_disarm(m17_tnc_t *t);
#if M17L_TX_WITHDRAW
/* the program that has the permission gave a sign within the last ms */
bool m17_tnc_present(const m17_tnc_t *t, uint32_t ms);
/* ... and proved it just now: it may send */
bool m17_tnc_asked(const m17_tnc_t *t);
#endif
/* What the ABORT opcode does, for a cancel on the radio itself: stops a stream under way, or the radio's drain of one
 * after its EOS frame (result ABORTED). TX stays armed */
void m17_tnc_abort(m17_tnc_t *t);

/* receive path: what the radio decoded, sent to the host as M17 KISS */
void m17_tnc_rx_lsf(m17_tnc_t *t, const uint8_t lsf[30]);       /* CRC already valid */
void m17_tnc_rx_stream(m17_tnc_t *t, const uint8_t lich6[6], uint16_t fn_raw, const uint8_t payload[16]);
void m17_tnc_rx_packet(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *type_and_data, size_t len);
void m17_tnc_rx_lost(m17_tnc_t *t);
#if M17L_GW_META
/* RX_META after a forwarded reception: sent only with M17L_CAP_GATEWAY_META and a host that declared the gateway role
 * (older hosts never see the unsolicited frame). rssi in dBm (M17L_META_RSSI_UNKNOWN), quality 0..100 or 0xFF */
void m17_tnc_rx_meta(m17_tnc_t *t, uint8_t kind, uint8_t ref, int8_t rssi, uint8_t quality, uint8_t can, uint8_t flags);
bool m17_tnc_meta_wanted(const m17_tnc_t *t);
#if M17L_RX_EVENT
/* What a receive event id names, and the measurement made during that packet */
typedef struct {
    uint16_t event;            /* the producer's counter: moves for every packet received, also one the ring dropped */
    uint16_t pkt_crc, lsf_crc; /* the packet's and the LSF's own CRC, for the host to compare: a check, not the identity */
    uint8_t basis;             /* M17L_RSSI_*; UNKNOWN when nothing was measured during the packet */
    uint16_t age_ms;           /* from the measurement to this frame, M17L_META_AGE_UNKNOWN */
} m17_tnc_event_t;
/* the port 1 frame carries the event id when the host asked for it */
void m17_tnc_rx_packet_ev(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *type_and_data, size_t len, uint16_t event);
/* packets only; the host gets it with the gateway role or without */
void m17_tnc_rx_meta_ev(m17_tnc_t *t, uint8_t ref, int8_t rssi, uint8_t can, uint8_t flags, const m17_tnc_event_t *e);
bool m17_tnc_event_wanted(const m17_tnc_t *t);
#endif
#endif

#ifdef __cplusplus
}
#endif
#endif
