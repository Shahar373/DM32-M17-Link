/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors */
#include "m17link/tx.h"
#include "m17link/rx.h"
#include <math.h>
#include <string.h>
#include <stdlib.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static size_t put_frame(const uint8_t frame[M17_FRAME_BITS], int8_t *out)
{
    m17_bits_to_symbols(frame, M17_FRAME_BITS, out);
    return M17_FRAME_SYMBOLS;
}

size_t m17_tx_stream_symbols(const uint8_t lsf[M17_LSF_BYTES], const uint8_t *payloads, size_t nframes,
                             int8_t *out, size_t max)
{
    size_t need = (nframes + 3) * M17_FRAME_SYMBOLS, k = 0;
    if (!out || max < need || nframes == 0) return 0;
    uint8_t frame[M17_FRAME_BITS], lich[M17_LICH_BYTES];
    m17_preamble_symbols(false, out); k += M17_FRAME_SYMBOLS;
    m17_encode_lsf(lsf, frame, NULL); k += put_frame(frame, out + k);
    for (size_t i = 0; i < nframes; i++) {
        m17_lich_from_lsf(lsf, (uint8_t)(i % 6), lich);
        uint16_t fn = (uint16_t)(i & 0x7FFF);
        if (i == nframes - 1) fn |= 0x8000;
        m17_encode_stream(lich, fn, payloads + 16 * i, frame, NULL);
        k += put_frame(frame, out + k);
    }
    m17_eot_symbols(out + k); k += M17_FRAME_SYMBOLS;
    return k;
}

size_t m17_tx_packet_symbols(const uint8_t lsf[M17_LSF_BYTES], const uint8_t *data, size_t len,
                             int8_t *out, size_t max)
{
    uint8_t chunks[M17_PACKET_MAX_FRAMES][M17_PACKET_CHUNK], cnt[M17_PACKET_MAX_FRAMES];
    bool eof[M17_PACKET_MAX_FRAMES];
    int nf = m17_packet_split(data, len, chunks, eof, cnt);
    if (nf < 1) return 0;
    size_t need = ((size_t)nf + 3) * M17_FRAME_SYMBOLS, k = 0;
    if (!out || max < need) return 0;
    uint8_t frame[M17_FRAME_BITS];
    m17_preamble_symbols(false, out); k += M17_FRAME_SYMBOLS;
    m17_encode_lsf(lsf, frame, NULL); k += put_frame(frame, out + k);
    for (int i = 0; i < nf; i++) {
        m17_encode_packet_frame(chunks[i], eof[i], cnt[i], frame, NULL);
        k += put_frame(frame, out + k);
    }
    m17_eot_symbols(out + k); k += M17_FRAME_SYMBOLS;
    return k;
}

size_t m17_tx_bert_symbols(size_t nframes, int8_t *out, size_t max)
{
    size_t need = (nframes + 2) * M17_FRAME_SYMBOLS, k = 0;
    if (!out || max < need || nframes == 0) return 0;
    m17_prbs9_t g; m17_prbs9_init(&g);
    uint8_t t1[M17_BERT_BITS], frame[M17_FRAME_BITS];
    m17_preamble_symbols(true, out); k += M17_FRAME_SYMBOLS;
    for (size_t f = 0; f < nframes; f++) {
        for (int i = 0; i < M17_BERT_BITS; i++) t1[i] = m17_prbs9_next(&g);
        m17_encode_bert_frame(t1, frame, NULL);
        k += put_frame(frame, out + k);
    }
    m17_eot_symbols(out + k); k += M17_FRAME_SYMBOLS;
    return k;
}

size_t m17_modulate_baseband(const int8_t *syms, size_t nsym, int sps, float *out, size_t max)
{
    if (sps < 1 || sps > 64) return 0;
    /* symbol s is centred at sample (s + 4) * sps: a 4-symbol lead-in and
     * tail hold the whole pulse of the first and last symbol */
    size_t n = (nsym + 8) * (size_t)sps;
    if (max < n) return 0;
    float taps[8 * 64 + 1];
    int nt = m17_rrc_taps(sps, 8, taps, 8 * 64 + 1);
    int half = (nt - 1) / 2;
    memset(out, 0, n * sizeof *out);
    for (size_t s = 0; s < nsym; s++) {
        long c = (long)(s + 4) * sps;
        for (int k = 0; k < nt; k++) {
            long i = c - half + k;
            if (i >= 0 && (size_t)i < n) out[i] += (float)(taps[k] * syms[s] * 800.0);
        }
    }
    return n;
}

void m17_fm_iq(const float *dev_hz, size_t n, double fs, double offset_hz, double *phase, float *iq)
{
    double ph = phase ? *phase : 0.0;
    for (size_t i = 0; i < n; i++) {
        ph += 2.0 * M_PI * (dev_hz[i] + offset_hz) / fs;
        if (ph > M_PI) ph -= 2.0 * M_PI; else if (ph < -M_PI) ph += 2.0 * M_PI;
        iq[2 * i] = (float)cos(ph);
        iq[2 * i + 1] = (float)sin(ph);
    }
    if (phase) *phase = ph;
}

void m17_fm_discriminate(const float *iq, size_t n, double fs, float prev[2], float *dev)
{
    double k = fs / (2.0 * M_PI);
    float pi = prev[0], pq = prev[1];
    for (size_t i = 0; i < n; i++) {
        float ci = iq[2 * i], cq = iq[2 * i + 1];
        /* angle of s[n] * conj(s[n-1]) */
        float re = ci * pi + cq * pq, im = cq * pi - ci * pq;
        dev[i] = (float)(atan2(im, re) * k);
        pi = ci; pq = cq;
    }
    prev[0] = pi; prev[1] = pq;
}
