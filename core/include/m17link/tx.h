/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 * M17Link Core transmit side: whole transmissions as symbols, and a
 * baseband/IQ modulator for synthetic test signals. This code produces
 * samples only; it never drives a transmitter. */
#ifndef M17LINK_TX_H
#define M17LINK_TX_H
#include "m17link/m17.h"
#ifdef __cplusplus
extern "C" {
#endif

/* Symbol counts: preamble 192 + frames*192 + EoT 192 */
size_t m17_tx_stream_symbols(const uint8_t lsf[M17_LSF_BYTES], const uint8_t *payloads, size_t nframes,
                             int8_t *out, size_t max);
size_t m17_tx_packet_symbols(const uint8_t lsf[M17_LSF_BYTES], const uint8_t *data, size_t len,
                             int8_t *out, size_t max);
size_t m17_tx_bert_symbols(size_t nframes, int8_t *out, size_t max);

/* Symbols -> FM deviation baseband (Hz), RRC alpha 0.5, span 8, sps samples
 * per symbol. Output length (nsym+8)*sps: symbol s is centred at sample
 * (s+4)*sps. Returns samples written (0 if max is too small). */
size_t m17_modulate_baseband(const int8_t *syms, size_t nsym, int sps, float *out, size_t max);
/* Deviation (Hz) -> complex IQ (interleaved float32) at sample_rate,
 * with a carrier offset in Hz. phase is kept across calls. */
void m17_fm_iq(const float *dev_hz, size_t n, double sample_rate, double offset_hz, double *phase,
               float *iq);
/* IQ -> instantaneous frequency (Hz): quadrature discriminator. prev holds
 * the previous sample (2 floats), zero-initialise. */
void m17_fm_discriminate(const float *iq, size_t n, double sample_rate, float prev[2], float *dev_hz);

#ifdef __cplusplus
}
#endif
#endif
