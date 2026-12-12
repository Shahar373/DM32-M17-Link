/* SPDX-License-Identifier: MIT */
/*
 * M17Link Band Scope (docs/architecture/BAND_SCOPE.md): a receive-only stepped-RSSI sweep. Not an FFT: the
 * receiver is tuned to each step in turn, left to settle, and its RSSI read. One sweep of N steps takes about
 * N x (tune + settle + read) ms; those times are the radio's and are not measured yet: the defaults below are
 * placeholders that the on-radio measurement (READINESS X12) replaces.
 *
 * Receive only: the scope never asks for TX, refuses to start while the radio transmits or is in a call, and stops
 * at once when one begins (m17l_scope_tick's `busy`). It hands the receiver back, on the frequency it had before,
 * when it stops. Host-testable: the radio's tune and RSSI calls are ops.
 */
#ifndef M17L_SCOPE_H
#define M17L_SCOPE_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_SCOPE_BINS 96u             /* the 240-pixel display: 2 px a bin with margins */
#define M17L_SCOPE_MIN_STEP_HZ 2500u
#define M17L_SCOPE_SETTLE_MS_DEFAULT 10u    /* placeholder until measured on the radio */
#define M17L_SCOPE_NO_RSSI (-32768)

typedef struct {
    uint32_t start_hz;
    uint32_t step_hz;
    uint16_t bins;                      /* 2..M17L_SCOPE_BINS */
    uint16_t settle_ms;                 /* wait after tuning before the RSSI read */
    uint8_t reads;                      /* RSSI reads averaged per step, 1..8 */
} m17l_scope_config_t;

typedef struct {
    bool (*tune_rx)(void *ctx, uint32_t hz);                /* receive-only retune; false: not possible */
    bool (*rssi)(void *ctx, int16_t *dbm);                  /* false: no reading available */
    bool (*band_ok)(void *ctx, uint32_t hz);                /* within the radio's receive range */
    uint32_t (*current_rx)(void *ctx);                      /* the frequency to give back at the end */
    void *ctx;
} m17l_scope_ops_t;

typedef enum {
    M17L_SCOPE_IDLE = 0, M17L_SCOPE_TUNE, M17L_SCOPE_SETTLE, M17L_SCOPE_READ, M17L_SCOPE_RESTORE
} m17l_scope_state_t;

typedef enum {
    M17L_SCOPE_STOP_NONE = 0, M17L_SCOPE_STOP_USER, M17L_SCOPE_STOP_BUSY, M17L_SCOPE_STOP_TUNE_FAIL,
    M17L_SCOPE_STOP_SINGLE
} m17l_scope_stop_t;

typedef struct {
    m17l_scope_config_t cfg;
    m17l_scope_ops_t ops;
    m17l_scope_state_t state;
    bool continuous;
    uint16_t bin;                       /* the step under way */
    uint8_t read_n;
    int32_t read_sum;
    uint32_t t_ms;                      /* when the current state began */
    uint32_t sweep_start_ms, last_sweep_ms;
    uint32_t sweeps;
    uint32_t home_hz;
    int16_t level[M17L_SCOPE_BINS];     /* last sweep, dBm (NO_RSSI: unread) */
    int16_t peak[M17L_SCOPE_BINS];      /* peak hold */
    uint32_t tune_fail, rssi_missing;
    m17l_scope_stop_t stop_reason;
} m17l_scope_t;

void m17l_scope_init(m17l_scope_t *s, const m17l_scope_ops_t *ops);
bool m17l_scope_config_ok(const m17l_scope_t *s, const m17l_scope_config_t *c);
/* Start (single: one sweep then restore). Refused when busy (TX, a call, ...) or the config is out of range */
bool m17l_scope_start(m17l_scope_t *s, const m17l_scope_config_t *c, bool continuous, bool busy, uint32_t now_ms);
void m17l_scope_cancel(m17l_scope_t *s);
/* Call every few ms from the task that owns the receiver. busy: TX or a call started: stop now */
void m17l_scope_tick(m17l_scope_t *s, uint32_t now_ms, bool busy);
void m17l_scope_clear_peaks(m17l_scope_t *s);
uint32_t m17l_scope_bin_hz(const m17l_scope_t *s, unsigned bin);
/* The strongest bin of the last sweep (or of the peak hold), -1 when none was read */
int m17l_scope_strongest(const m17l_scope_t *s, bool peak);
/* Estimated sweep time from the config and the per-step cost, for the UI */
uint32_t m17l_scope_sweep_ms(const m17l_scope_config_t *c, uint32_t tune_ms, uint32_t read_ms);
bool m17l_scope_active(const m17l_scope_t *s);

#ifdef __cplusplus
}
#endif
#endif
