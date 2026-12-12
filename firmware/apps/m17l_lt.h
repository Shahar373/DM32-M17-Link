/* SPDX-License-Identifier: MIT */
/*
 * M17Link RF Link Tester (docs/architecture/LINK_TESTER.md): measures an M17 link between cooperating stations.
 *
 *   sender     an operator-started run of numbered LINKTEST packets (VD type 7: seq, send time, PRBS-9 pattern of a
 *              chosen length), each one M17 packet through the radio's own TX path. Bounded: at most M17L_LT_MAX_COUNT
 *              packets, at least M17L_LT_MIN_INTERVAL_MS apart, at most M17L_LT_MAX_RUN_MS in all, and only after the
 *              operator confirmed the run on the radio (m17l_lt_start's `confirmed`)
 *   receiver   any station: per-sender sequence accounting (received, lost, duplicated, reordered: PER), pattern
 *              bit errors in packets that passed the CRCs, RSSI and frequency error where the radio reports them,
 *              goodput, and voice-stream continuity (frames received against lost)
 *   responder  opt-in on the peer, for a limited time: answers each LINKTEST addressed to it with an ECHO, which
 *              gives the sender round-trip latency. The answers go through the peer's own TX path and its gate
 *
 * Bit error rate against known bits on the air interface is RadioFoundry's M17 BERT (m17_bert.c): the tester reports
 * its counters next to these. Everything here is host-testable; nothing keys by itself.
 */
#ifndef M17L_LT_H
#define M17L_LT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_vd.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_LT_MAX_COUNT 500u
#define M17L_LT_MIN_INTERVAL_MS 1000u
#define M17L_LT_MAX_RUN_MS 600000u      /* 10 min */
#define M17L_LT_RESPOND_MS 600000u      /* the responder switches itself off after 10 min */
#define M17L_LT_MAX_ECHOES 500u        /* a responder session answers at most this many */
#define M17L_LT_ECHO_SPACING_MS 500u    /* and at most one every this long */
#define M17L_LT_PAYLOAD_MAX 80u
#define M17L_LT_RTT_SLOTS 16u
#define M17L_LT_NO_RSSI (-32768)

typedef struct {
    uint64_t dst;
    uint16_t count;
    uint32_t interval_ms;
    uint8_t payload;            /* pattern bytes per packet, 0..M17L_LT_PAYLOAD_MAX */
} m17l_lt_config_t;

typedef struct {
    /* one M17 packet (type 0x00, data = a VD message); nonzero token, 0 refused */
    uint32_t (*send_packet)(void *ctx, uint64_t dst, uint8_t m17_type, const uint8_t *data, size_t len);
    uint64_t (*own)(void *ctx);
    void *ctx;
} m17l_lt_ops_t;

typedef enum { M17L_LT_IDLE = 0, M17L_LT_RUNNING, M17L_LT_DONE, M17L_LT_STOPPED } m17l_lt_state_t;

typedef struct {
    uint64_t src;
    uint32_t received, dups, reordered, lost;   /* lost: gaps in the sequence numbers seen so far */
    uint32_t first_seq, max_seq;
    uint64_t bits, bit_errors;                  /* pattern bits compared, and wrong */
    uint64_t payload_bytes;
    uint32_t first_ms, last_ms;
    int32_t rssi_sum;
    uint32_t rssi_n;
    int16_t rssi_min, rssi_max;
    int32_t ferr_sum;
    uint32_t ferr_n;
} m17l_lt_peer_t;

typedef struct {
    m17l_lt_state_t state;
    m17l_lt_config_t cfg;
    uint32_t start_ms, next_ms;
    uint32_t seq, sent, refused;
    uint32_t rtt_seq[M17L_LT_RTT_SLOTS], rtt_tx[M17L_LT_RTT_SLOTS];
    uint32_t echoes, rtt_min, rtt_max;
    uint64_t rtt_sum;
    /* receiver */
    m17l_lt_peer_t peer;        /* the station being measured (the first LINKTEST source, or set by the operator) */
    uint32_t foreign;           /* LINKTEST packets from other stations (ignored) */
    uint32_t voice_frames, voice_lost;
    /* responder */
    bool respond;
    uint32_t respond_until, echoes_sent, echoes_refused, echoes_limited, last_echo_ms;
    m17l_lt_ops_t ops;
} m17l_lt_t;

void m17l_lt_init(m17l_lt_t *t, const m17l_lt_ops_t *ops);
/* The operator starts a run (confirmed: the radio's confirmation screen was answered Yes). False: refused */
bool m17l_lt_start(m17l_lt_t *t, const m17l_lt_config_t *cfg, bool confirmed, uint32_t now_ms);
void m17l_lt_stop(m17l_lt_t *t);
/* Call often (UI task): sends the next packet when due; ends the run at its count or time limit */
void m17l_lt_tick(m17l_lt_t *t, uint32_t now_ms);
/* Responder on/off (on: confirmed by the operator; it ends by itself after M17L_LT_RESPOND_MS) */
bool m17l_lt_respond(m17l_lt_t *t, bool on, bool confirmed, uint32_t now_ms);
/* Receive side: a VD message of type LINKTEST or ECHO from src (packet). rssi_dbm / ferr_hz: M17L_LT_NO_RSSI and
 * INT32_MIN when the radio has none. Returns true when it was a link-test message */
bool m17l_lt_rx(m17l_lt_t *t, uint64_t src, uint64_t dst, const m17l_vd_msg_t *m, int16_t rssi_dbm, int32_t ferr_hz,
                uint32_t now_ms);
/* Voice-stream continuity: one stream frame received (lost: concealed) */
void m17l_lt_voice_frame(m17l_lt_t *t, bool lost);
void m17l_lt_reset_rx(m17l_lt_t *t);

/* Build a LINKTEST message (seq, time, PRBS-9 pattern seeded by seq) and check one */
bool m17l_lt_build(m17l_vd_msg_t *m, uint32_t seq, uint32_t tx_ms, uint8_t payload);
uint32_t m17l_lt_pattern_errors(const m17l_vd_msg_t *m, uint32_t *bits);

typedef struct {
    uint32_t sent, refused, echoes;
    uint32_t received, lost, dups, reordered;
    uint32_t per_ppm;           /* packet error rate x 1e6 (lost / expected) */
    uint64_t bits, bit_errors;
    uint32_t goodput_bps;       /* pattern bits that arrived / receive span */
    int32_t rssi_avg, rssi_min, rssi_max;   /* M17L_LT_NO_RSSI: unavailable */
    bool ferr_valid;
    int32_t ferr_avg_hz;
    bool rtt_valid;
    uint32_t rtt_min_ms, rtt_avg_ms, rtt_max_ms;
    uint32_t voice_frames, voice_lost;
    uint32_t continuity_ppm;    /* voice frames received / (received + lost) x 1e6 */
} m17l_lt_report_t;

void m17l_lt_report(const m17l_lt_t *t, m17l_lt_report_t *r);
/* key=value lines (the debug link's and the report export's format); "-" for unavailable values */
size_t m17l_lt_report_text(const m17l_lt_report_t *r, char *out, size_t cap);

#ifdef __cplusplus
}
#endif
#endif
