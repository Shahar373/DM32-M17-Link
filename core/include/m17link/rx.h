/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 *
 * M17Link Core receiver: baseband (FM discriminator output) or symbols in,
 * frame/session events out. One instance per channel; not thread safe; the
 * callback runs on the caller's thread inside m17_rx_feed().
 */
#ifndef M17LINK_RX_H
#define M17LINK_RX_H

#include "m17link/m17.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    M17_FT_NONE = 0, M17_FT_LSF, M17_FT_STREAM, M17_FT_PACKET, M17_FT_BERT, M17_FT_EOT
} m17_frame_type_t;

typedef enum {
    M17_EV_SYNC = 1,      /* sync acquired (frame type in .frame_type) */
    M17_EV_LSF,           /* LSF from an LSF frame or from LICH (late entry) */
    M17_EV_STREAM,        /* one stream frame */
    M17_EV_PACKET_FRAME,  /* one packet frame */
    M17_EV_PACKET,        /* a whole packet: complete (EOF seen) */
    M17_EV_BERT,          /* one BERT frame */
    M17_EV_EOT,           /* end-of-transmission marker */
    M17_EV_LOST,          /* sync lost without EoT */
} m17_event_type_t;

typedef struct {
    m17_event_type_t type;
    m17_frame_type_t frame_type;
    uint64_t sample_index;     /* input sample of the frame's last sync symbol */
    float    sync_error;       /* normalised residual of the sync fit (0 = perfect) */
    float    gain;             /* fitted symbol scale (input units per symbol step) */
    float    offset;           /* fitted DC offset (input units; Hz for baseband) */

    /* LSF */
    uint8_t  lsf[M17_LSF_BYTES];
    bool     lsf_crc_ok;
    bool     lsf_from_lich;
    int      lsf_complete_frame; /* stream frames received (from 0) when the LICH LSF completed */

    /* stream */
    m17_stream_frame_t stream;
    uint32_t stream_index;
    bool     trusted;          /* stream payload passed the integrity gate (see m17_rx.c) */     /* stream frames received in this transmission */

    /* packet */
    m17_packet_frame_t packet_frame;
    const uint8_t *packet_data;  /* valid during the callback; excludes CRC */
    size_t   packet_len;
    bool     packet_crc_ok;

    /* BERT */
    uint8_t  bert[M17_BERT_BITS];
    bool     bert_synced;
    uint64_t bert_bits, bert_errors;

    m17_fec_stats_t fec;
    /* soft symbols of this frame's payload (184), scaled so that ±1/±3 are nominal */
    const float *symbols;
} m17_event_t;

typedef void (*m17_event_cb)(const m17_event_t *ev, void *user);

typedef struct {
    uint64_t samples;
    uint64_t syncs_acquired, sync_lost;
    uint64_t frames[6];          /* indexed by m17_frame_type_t */
    uint64_t lsf_crc_fail, lich_fail;
    uint64_t packets_ok, packets_crc_fail, packets_seq_error;
    uint64_t packets_discarded;
    uint64_t frames_untrusted;
    uint64_t coasted_frames;     /* decoded at nominal timing after a missed sync burst */   /* stream frames that failed the integrity gate */  /* e.g. encrypted packet mode (spec 3.1.2) */
    uint64_t fec_corrected_bits; /* type-3 hard bits the decoder changed */
    uint64_t fec_total_bits;     /* type-3 bits examined: ratio = estimated raw BER */
} m17_rx_counters_t;

typedef struct {
    double sample_rate;  /* samples per second; use 4800 with sps=1 for symbols */
    int    sps;          /* samples per symbol (integer: 1, 5, 10, 20...) */
    bool   matched_filter; /* apply the RRC (alpha 0.5) receive filter */
    int    rrc_span;     /* symbols, default 8 */
    float  sync_threshold;   /* acquisition threshold on the normalised residual, default 0.12 */
    float  track_threshold;  /* tracking threshold, default 0.60 */
    bool   invert;       /* compensate a known inverted baseband */
} m17_rx_config_t;

typedef struct m17_rx m17_rx_t;

void      m17_rx_default_config(m17_rx_config_t *c, double sample_rate);
m17_rx_t *m17_rx_new(const m17_rx_config_t *c, m17_event_cb cb, void *user);
void      m17_rx_free(m17_rx_t *rx);
void      m17_rx_reset(m17_rx_t *rx);
/* Feed baseband samples (deviation in Hz, or symbol values when sps=1). */
void      m17_rx_feed(m17_rx_t *rx, const float *x, size_t n);
/* Flush: signals end of input (emits LOST if a transmission was open). */
void      m17_rx_flush(m17_rx_t *rx);
const m17_rx_counters_t *m17_rx_counters(const m17_rx_t *rx);

/* RRC taps, alpha 0.5, normalised to unit energy * sps. ntaps = span*sps+1. */
int  m17_rrc_taps(int sps, int span, float *taps, int max);

#ifdef __cplusplus
}
#endif
#endif
