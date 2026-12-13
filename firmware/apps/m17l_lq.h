/* SPDX-License-Identifier: MIT */
/*
 * M17Link link quality: what the radio's own M17 receiver saw, per transmission and per station heard. Raw, measured
 * values with their validity, no score, no distance. Spec: docs/architecture/LINK_QUALITY_BACKEND.md.
 *
 *   writer: the receiver (one task: the soft modem's), through the binding's taps: lsf, frame, packet, end
 *   readers: any task, through m17l_lq_current / m17l_lq_heard / m17l_lq_station (a consistent copy, seqlock)
 *
 * Attribution: a transmission's source is the LSF's (CRC checked by the receiver). Frames heard before the LSF are
 * kept with the source unknown; when the LSF is rebuilt from the LICH (late entry) the source is set then and
 * M17L_LQ_F_LATE marks it. A different source, an end of stream, a loss of signal or a gap of M17L_LQ_GAP_MS ends a
 * transmission. A transmission whose source never became known is counted (unattributed), never given to a station.
 *
 * Metric semantics (all from this radio's receiver; none is SNR, none is a BER measured against known data):
 *   rssi_*          dBm as the radio reported it while the frames arrived (M17L_LQ_RSSI_NONE: none reported);
 *                   rssi_last is the latest frame's or packet's
 *   frames          stream frames whose payload the decoder accepted or rejected (both counted)
 *   frames_bad      frames whose payload did not decode (Viterbi failure)
 *   lich_bad        frames whose LICH chunk failed its Golay check
 *   fn_missing      frame numbers skipped between two decoded frames (frames never received or never synced)
 *   bits_corrected  coded bits the Viterbi decoder corrected, summed over decoded frames (272 coded bits each):
 *                   a corrected-bit ratio, bits_corrected / (272 x decoded frames), estimates the channel's raw bit
 *                   errors only while the decodes are right
 * Counters never wrap. When a transmission reaches 65535 frames (44 minutes) or 65535 RSSI samples, all its counters
 * are halved together (frames, frames_bad, lich_bad, fn_missing, bits_corrected, the RSSI sum and count) and
 * M17L_LQ_F_SCALED is set: the ratios stay consistent and keep following the link, with older frames weighing less
 * at each halving. The counts are then no longer the number of frames received; a reader shows ratios, or says the
 * counts are scaled. Totals over all transmissions (transmissions, unattributed, packets) saturate at UINT32_MAX.
 */
#ifndef M17L_LQ_H
#define M17L_LQ_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17L_LQ_STATIONS
#define M17L_LQ_STATIONS 8u             /* the recently heard cache; the oldest is replaced */
#endif
#define M17L_LQ_GAP_MS 1000u            /* no frame for this long: the transmission ended (no end seen) */
#define M17L_LQ_ACTIVE_MS 500u          /* a transmission is "active" while its last frame is this recent */
#define M17L_LQ_RSSI_NONE INT16_MIN
#define M17L_LQ_CODED_BITS 272u         /* coded payload bits in one stream frame (after puncturing) */

#define M17L_LQ_F_SRC 0x01u             /* src is known (an LSF with a valid CRC, or one rebuilt from the LICH) */
#define M17L_LQ_F_LATE 0x02u            /* src came after frames were counted: late entry */
#define M17L_LQ_F_OPEN 0x04u            /* not ended yet (the reader also checks M17L_LQ_ACTIVE_MS) */
#define M17L_LQ_F_EOS 0x08u             /* ended by the end-of-stream frame (else: loss of signal, gap, new source) */
#define M17L_LQ_F_PACKET 0x10u          /* a packet (with a valid CRC) came in this transmission */
#define M17L_LQ_F_SCALED 0x20u          /* the counters were halved at least once (a transmission over 65535 frames) */

typedef struct {
    uint64_t src;                       /* 48-bit M17 address, with M17L_LQ_F_SRC */
    uint32_t start_ms, last_ms;         /* first and last event */
    uint16_t frames, frames_bad, lich_bad, fn_missing;
    uint32_t bits_corrected;
    int32_t rssi_sum;
    uint16_t rssi_n;                    /* frames with an RSSI */
    int16_t rssi_min, rssi_max, rssi_last;  /* M17L_LQ_RSSI_NONE when rssi_n == 0; last: the latest sample */
    uint8_t flags;
} m17l_lq_tx_t;

typedef struct {
    m17l_lq_tx_t last;                  /* its last transmission (the current one while it lasts) */
    uint32_t heard_ms;                  /* last heard: a frame or a packet */
    uint16_t transmissions;             /* attributed to it since power-on */
    uint16_t packets;                   /* M17 packets with a valid CRC from it */
    int16_t rssi_avg;                   /* exponential average over its transmissions (weight 1/4), or NONE */
    uint16_t cbr_avg_ppm;               /* corrected-bit ratio, same average, parts per million; 0xFFFF: none */
} m17l_lq_station_t;

typedef struct {
    volatile uint32_t seq;              /* odd while the writer changes anything */
    m17l_lq_tx_t cur;                   /* the transmission in progress or the last one, whoever sent it */
    m17l_lq_station_t st[M17L_LQ_STATIONS];
    uint16_t last_fn;
    bool have_fn;
    uint32_t transmissions, unattributed, packets;
} m17l_lq_t;

void m17l_lq_init(m17l_lq_t *q);

/* writer side (the receiver's task only) */
void m17l_lq_lsf(m17l_lq_t *q, uint64_t src, uint32_t now_ms);
void m17l_lq_frame(m17l_lq_t *q, uint16_t fn_raw, int errs, bool lich_bad, int16_t rssi_dbm, uint32_t now_ms);
void m17l_lq_packet(m17l_lq_t *q, uint64_t src, int16_t rssi_dbm, uint32_t now_ms);
void m17l_lq_end(m17l_lq_t *q, uint32_t now_ms);

/* reader side (any task): consistent copies. False: nothing heard yet / no such station / index past the end */
bool m17l_lq_current(const m17l_lq_t *q, m17l_lq_tx_t *out);
bool m17l_lq_heard(const m17l_lq_t *q, unsigned i, m17l_lq_station_t *out);     /* i = 0: most recently heard */
bool m17l_lq_station(const m17l_lq_t *q, uint64_t src, m17l_lq_station_t *out);

/* helpers on a copy */
bool m17l_lq_active(const m17l_lq_tx_t *t, uint32_t now_ms);
int16_t m17l_lq_rssi_avg(const m17l_lq_tx_t *t);               /* M17L_LQ_RSSI_NONE: none */
uint32_t m17l_lq_cbr_ppm(const m17l_lq_tx_t *t);               /* UINT32_MAX: no decoded frame */
/* a message received at at_ms came in this transmission (its time is within it, 1 s of slack after) */
bool m17l_lq_covers(const m17l_lq_tx_t *t, uint32_t at_ms);

#ifdef __cplusplus
}
#endif

#endif /* M17L_LQ_H */
