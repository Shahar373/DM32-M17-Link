/* SPDX-License-Identifier: MIT */
/*
 * M17Link host port: the part of the firmware integration that does not depend on RadioFoundry.
 *
 *   radio RX path (any task)  --m17l_port_rx_*()-->  record ring (bounded, drops counted)
 *   host link task            --m17l_port_feed()-->  m17_tnc (KISS decode, control, TX rules)
 *   host link task            <--m17l_port_output()-- staging buffer <-- ring records (only while a host session is open)
 *   m17_tnc TX                --ops->submit_packet()-> radio (RadioFoundry: the M17 message TX pipeline with CSMA,
 *                                                      the central TX gate, TOT and the packet air-time limit)
 *
 * The binding (firmware/rf_tree/core/m17link/m17link_rf.c) supplies m17l_ops_t. Everything here is tested on the
 * host (tests/unit/test_m17link_port.c).
 */
#ifndef M17LINK_PORT_H
#define M17LINK_PORT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17_tnc.h"

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17L_RING_BYTES
#define M17L_RING_BYTES 2048u          /* holds two maximum-size packets, or ~60 stream frames */
#endif
#define M17L_OUT_BYTES 1800u           /* one escaped port-1 frame of the largest packet: 2 * 861 + 2 with the event id */
#define M17L_SESSION_MS 30000u         /* RX goes to the host only this long after its last valid KISS frame */
#define M17L_OWNER_MS 12000u           /* a gateway host silent for longer does not own the receipts: the radio answers again */
#define M17L_TRUST_MAX_ERRS 18         /* stream frames with more Viterbi corrections are not forwarded */
#define M17L_PACKET_MAX 823u           /* type byte + data, CRC excluded (spec 2.2.0: 33 frames x 25 - 2) */

/* Session hold (post-RC1, KISS_INTERFACE.md 2.5): a host that has gone quiet still gets the rest of a stream that is
 * being received, so it never has to write to the radio during a call (on radios whose host data line is also the PTT
 * line, writing while the radio sends has latched that line). Only RX is held: the host's TX rights lapse at
 * M17L_SESSION_MS as before. A RadioFoundry build has it only with CONFIG_M17LINK_RX_HOLD=1; host builds: on */
#ifndef M17L_RX_HOLD
#if defined(CONFIG_M17LINK_RX_HOLD)
#define M17L_RX_HOLD CONFIG_M17LINK_RX_HOLD
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_RX_HOLD 0
#else
#define M17L_RX_HOLD 1
#endif
#endif
/* HD calls on port 3 (docs/fp3/HD_VOICE_SERIAL.md) hold the session as streams do. Only with CONFIG_M17LINK_HD_SERIAL; host builds: on */
#ifndef M17L_HDRAW_HOLD
#if defined(CONFIG_M17LINK_HD_SERIAL)
#define M17L_HDRAW_HOLD CONFIG_M17LINK_HD_SERIAL
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_HDRAW_HOLD 0
#else
#define M17L_HDRAW_HOLD 1
#endif
#endif
/* Device roles (docs/post-rc1/DEVICE_ROLES.md): read-only accessors for the Gateway status screen. Off: no code */
#ifndef M17L_ROLE
#if defined(CONFIG_M17LINK_ROLE)
#define M17L_ROLE CONFIG_M17LINK_ROLE
#elif defined(CONFIG_M17LINK_KISS)
#define M17L_ROLE 0
#else
#define M17L_ROLE 1
#endif
#endif
#define M17L_HOLD_GAP_MS 1000u         /* a held stream with no frame for this long is over (its end was lost) */
#define M17L_HOLD_DRAIN_MS 2000u       /* after the last record: time for it to reach the host */
#define M17L_HOLD_MAX_MS 300000u       /* a hold never lasts more than this past M17L_SESSION_MS of host silence */

typedef struct {
    /* lock/unlock around ring pushes and pops (the binding: a short critical section). NULL: single task */
    void (*lock)(void *ctx);
    void (*unlock)(void *ctx);
    uint32_t (*now_ms)(void *ctx);
    /* queue one packet for transmission: the radio adds its own CSMA, TX gate, TOT and air-time limit.
     * type is the M17 packet type specifier, data/len the rest (no CRC). False: refused now. */
    bool (*submit_packet)(void *ctx, uint64_t dst, uint8_t type, const uint8_t *data, size_t len);
    /* a host stream (NULL: streams are refused and TX_STREAM is not offered). begin: dst and the LSF data type
     * (1 data, 2 voice, 3 voice+data); the radio keys only through its own checks. frame: one 16-byte payload,
     * false when its queue is full. end: aborted (host gone, underrun, time limit) or after the EOS frame */
    bool (*stream_begin)(void *ctx, uint64_t dst, uint8_t data_type);
    bool (*stream_frame)(void *ctx, const uint8_t payload[16], bool eos);
    void (*stream_end)(void *ctx, bool aborted);
    /* the radio's M17 context: callsign (0 if none), channel CAN, and a generation that changes on any channel,
     * zone or codeplug change (host arming is dropped when it changes) */
    void (*station)(void *ctx, uint64_t *own_src, uint8_t *can, uint32_t *generation);
    void *ctx;
    /* optional: the radio's side of host TX (m17_tnc_radio_t: zero-filled frames, still on air, TX inhibit, refusal).
     * Set, the TNC offers M17L_CAP_STATUS_EXT (CR-003..006). Last, so older positional initializers stay valid */
    void (*radio_status)(void *ctx, m17_tnc_radio_t *out);
    /* optional, both or neither: quick reply sync (m17_tnc_hal_t quick_get/quick_set, in the host task). Set, the
     * TNC offers M17L_CAP_QUICK_REPLIES (QR_GET / QR_SET) */
    size_t (*quick_get)(void *ctx, const uint8_t **out);
    uint8_t (*quick_set)(void *ctx, const uint8_t *rec, size_t len, uint8_t *seq);
#if M17L_ROLE
    /* optional, host link task: the device status record v1 (m17link_role.h, GATEWAY_SESSION_V1.md), in a buffer the
     * binding owns until the next call; its length, 0 if none. Set, the TNC offers M17L_CAP_DEVICE_STATUS (bit 13) */
    size_t (*device_status)(void *ctx, const uint8_t **out);
#endif
#if M17L_GW_META
    /* optional, host link task: the signal of the reception now or just ended, dBm, M17L_META_RSSI_UNKNOWN if none.
     * Set together with radio_status (which then reports channel activity), the TNC offers M17L_CAP_GATEWAY_META */
    int8_t (*rx_rssi)(void *ctx);
#endif
#if M17L_RX_EVENT
    /* optional, the receiver's task: the latest signal sample and when it was taken (now_ms clock); false: none. The port
     * uses it only when it was taken during the packet. Set together with rx_rssi, the TNC offers M17L_CAP_RX_EVENT */
    bool (*rx_sample)(void *ctx, int8_t *rssi, uint8_t *basis, uint32_t *at_ms);
#endif
#if M17L_HDRAW
    /* optional, all or none, host link task: raw HD frames. hdraw_feed: the payload of a port 3 data frame. hdraw_next:
     * one whole KISS frame for the host (max is M17L_OUT_BYTES), 0: none; asked only when nothing of M17 is waiting.
     * hdraw_stop: the host session is over. Set, the TNC offers M17L_CAP_HDRAW */
    void (*hdraw_feed)(void *ctx, const uint8_t *payload, size_t len);
    size_t (*hdraw_next)(void *ctx, uint8_t *out, size_t max);
    void (*hdraw_stop)(void *ctx);
#endif
#if M17L_HDRAW_HOLD
    bool (*hdraw_held)(void *ctx);   /* an HD call is being handed over: the session is held as for an M17 stream */
#endif
#if M17L_TX_WITHDRAW
    /* optional: m17_tnc_hal_t tx_withdraw, packet_state */
    bool (*withdraw)(void *ctx);
    uint8_t (*packet_state)(void *ctx);
#endif
#if M17L_ROLE_AUTO
    /* optional, both or neither: m17_tnc_hal_t role_op, role_hold. Set, the TNC offers M17L_CAP_ROLE_AUTO, and M17L_CAP_IDENT when
     * the binding claimed it in its capabilities (it has an identity to answer with) */
    size_t (*role_op)(void *ctx, uint8_t opcode, const uint8_t *args, const uint8_t **out);
    bool (*role_hold)(void *ctx);
#endif
} m17l_ops_t;

typedef struct {
    uint32_t rx_lsf, rx_stream, rx_packets, rx_end;
    uint32_t ring_drops;          /* radio produced faster than the host link drained */
    uint32_t untrusted_drops;     /* stream frames not forwarded: LICH failed or too many corrections */
    uint32_t no_session_drops;    /* decoded while no host session was open (normal; not an error) */
    uint32_t tx_submitted, tx_rejected_lsf, tx_refused_radio;
    uint32_t tx_streams, tx_stream_frames, tx_stream_aborts;
#if M17L_RX_HOLD
    uint32_t session_holds;       /* the host went quiet during a reception: the session stayed open for it */
#endif
#if M17L_GW_META
    uint32_t host_role_lost;      /* a session that had declared the gateway role ended: receipts are the radio's again */
#endif
} m17l_port_counters_t;

typedef struct {
    m17_tnc_t tnc;
    m17l_ops_t ops;
    m17l_port_counters_t c;
    /* ring of records: [kind][len_hi][len_lo][payload...] */
    uint8_t ring[M17L_RING_BYTES];
    volatile uint32_t head, tail;  /* free-running byte counters */
    uint8_t out[M17L_OUT_BYTES];
    bool out_cut;                  /* the frame being written did not fit */
    size_t out_len, out_pos;
    uint32_t last_host_ms, last_frames_in;
#if M17L_TX_WITHDRAW
    uint32_t own_ms;            /* the host was last heard, or had to be silent for a call it was given */
#endif
    bool session;
    uint32_t generation;
    bool confirm_request, confirmed;
#if M17L_GW_META
    /* producer side: Viterbi corrections over the stream being received, for RX_META's quality at its end */
    uint32_t st_errs;
    uint16_t st_frames;
    /* host link task: RX_META waits until the frame it describes has left the staging buffer */
    bool in_stream, meta_pending;
    uint8_t pkt_ref, stream_ref, stream_can, meta[6];
#endif
#if M17L_RX_EVENT
    uint16_t rx_event;             /* producer: the id of the latest packet received (wraps) */
    bool meta_ev;                  /* host link task: the pending RX_META carries `ev`, measured at ev_at */
    m17_tnc_event_t ev;
    uint32_t ev_at;
#endif
#if M17L_RX_HOLD
    volatile bool rx_call;         /* producer: a stream is being received (its LSF seen, its end not yet) */
    volatile uint32_t rx_seen_ms;  /* producer: the last record queued */
    bool held;                     /* host link task: the host is quiet, the session stays open only for RX */
#endif
#if M17L_ROLE
    /* the station of the latest received LSF, for the Gateway status screen. Producer task writes, UI task reads,
     * under a sequence counter (odd while writing) so a 32-bit CPU never shows half a callsign */
    volatile uint32_t last_rx_seq;
    uint32_t last_rx_lo, last_rx_hi, last_rx_at;
    /* the latest M17Link receipt (VD ack) addressed to this radio's station, as received, same seqcount rule */
    volatile uint32_t rxack_seq;
    volatile uint32_t rxack_lo, rxack_hi, rxack_at;   /* volatile: the seqcount reader must not see them reordered across rxack_seq */
    volatile uint16_t rxack_id;
    volatile uint8_t rxack_result;
#endif
} m17l_port_t;

#if M17L_ROLE
/* The source of the latest received LSF and when (the port's own clock); false before the first one */
bool m17l_port_last_rx(const m17l_port_t *p, uint64_t *src, uint32_t *at_ms);
/* the latest receipt for this radio's station: who sent it, which message id it acknowledges, its result (0 ok, 1 duplicate,
 * 2 rejected) and when. False: none yet */
bool m17l_port_last_rx_ack(const m17l_port_t *p, uint64_t *src, uint16_t *acked_id, uint8_t *result, uint32_t *at_ms);
/* The capability word this build offers a host (M17L_CAP_*) */
uint32_t m17l_port_caps(const m17l_port_t *p);
#endif

void m17l_port_init(m17l_port_t *p, const m17l_ops_t *ops, const m17_tnc_config_t *cfg);

/* producer side, any task: what the radio decoded */
void m17l_port_rx_lsf(m17l_port_t *p, const uint8_t lsf[30]);                 /* CRC passed */
void m17l_port_rx_stream(m17l_port_t *p, uint8_t lich_cnt, const uint8_t chunk[5], uint16_t fn_raw,
                         const uint8_t payload[16], int errs, bool lich_bad);
void m17l_port_rx_packet(m17l_port_t *p, const uint8_t lsf[30], const uint8_t *type_and_data, size_t len);
void m17l_port_rx_end(m17l_port_t *p);
/* cheap check before decoding work on the radio side */
bool m17l_port_session(const m17l_port_t *p);
#if M17L_RX_HOLD
/* the session is open only because a reception is still reaching a quiet host (M17L_RX_HOLD) */
bool m17l_port_held(const m17l_port_t *p);
#endif

/* host link task */
void m17l_port_feed(m17l_port_t *p, const uint8_t *buf, size_t len);
size_t m17l_port_output(m17l_port_t *p, uint8_t *buf, size_t max);
bool m17l_port_in_frame(const m17l_port_t *p);
void m17l_port_poll(m17l_port_t *p);

/* UI: the host asked to arm TX; the operator answers on the radio */
bool m17l_port_confirm_pending(const m17l_port_t *p);
void m17l_port_confirm(m17l_port_t *p, bool allow);
void m17l_port_disarm(m17l_port_t *p);
void m17l_port_abort(m17l_port_t *p);          /* m17_tnc_abort: the stream or its drain stops, TX stays armed */
bool m17l_port_armed(const m17l_port_t *p);
#if M17L_TX_WITHDRAW
uint32_t m17l_port_given_ms(const m17l_port_t *p);   /* when a reception was last handed to the host (0: never). Any task */
#endif
#if M17L_GW_META
uint8_t m17l_port_host_role(const m17l_port_t *p);   /* M17L_ROLE_*: what the host declared (UI: "GW") */
#if M17L_TX_WITHDRAW
bool m17l_port_host_acks(const m17l_port_t *p);           /* that host acknowledges in the radio's place: any task */
#endif
#endif

#ifdef __cplusplus
}
#endif
#endif
