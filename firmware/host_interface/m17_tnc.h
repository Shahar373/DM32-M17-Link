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

#define M17_TNC_STREAM_QUEUE 4      /* frames buffered ahead of the modem (spec: about 2) */
#define M17_TNC_UNDERRUN_MS 80
#define M17_TNC_FRAME_MS 40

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
} m17_tnc_hal_t;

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

/* receive path: what the radio decoded, sent to the host as M17 KISS */
void m17_tnc_rx_lsf(m17_tnc_t *t, const uint8_t lsf[30]);       /* CRC already valid */
void m17_tnc_rx_stream(m17_tnc_t *t, const uint8_t lich6[6], uint16_t fn_raw, const uint8_t payload[16]);
void m17_tnc_rx_packet(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *type_and_data, size_t len);
void m17_tnc_rx_lost(m17_tnc_t *t);

#ifdef __cplusplus
}
#endif
#endif
