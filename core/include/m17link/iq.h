/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 * Complex IQ front end: tune -> channel low-pass + integer decimation (two stages above 384 kS/s) ->
 * FM quadrature discriminator -> fractional resampling to 48 kHz -> m17_rx. */
#ifndef M17LINK_IQ_H
#define M17LINK_IQ_H
#include "m17link/rx.h"
#ifdef __cplusplus
extern "C" {
#endif

typedef struct m17_iq_rx m17_iq_rx_t;

typedef struct {
    double sample_rate;     /* IQ rate, e.g. 2e6, 240e3, 48e3 */
    double tune_offset_hz;  /* channel centre relative to the IQ centre */
    double channel_bw_hz;   /* low-pass cutoff (one sided), default 8000 */
} m17_iq_config_t;

m17_iq_rx_t *m17_iq_rx_new(const m17_iq_config_t *c, const m17_rx_config_t *rxc, m17_event_cb cb, void *user);
void m17_iq_rx_free(m17_iq_rx_t *q);
/* iq: interleaved float32 I,Q (n complex samples), full scale arbitrary */
void m17_iq_rx_feed(m17_iq_rx_t *q, const float *iq, size_t n);
void m17_iq_rx_flush(m17_iq_rx_t *q);
m17_rx_t *m17_iq_rx_inner(m17_iq_rx_t *q);
/* mean signal power after the channel filter (linear, input units^2) */
double m17_iq_rx_channel_power(const m17_iq_rx_t *q);

#ifdef __cplusplus
}
#endif
#endif
