/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors */
#include "m17link/iq.h"
#include "m17link/tx.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define MAXT 512
#define RX_RATE 48000.0

struct m17_iq_rx {
    m17_iq_config_t cfg;
    m17_rx_t *rx;
    int dec;              /* integer decimation */
    double fs1;           /* rate after decimation */
    float taps[MAXT]; int nt;
    float hi[MAXT], hq[MAXT]; int hp;
    int phase_dec;
    double nco, nco_step;
    float prev[2];
    /* resampler state: cubic interpolation on discriminator output */
    float r[4]; double mu, ratio; int rfill;
    double pwr; uint64_t pwr_n;
    float out[256]; int on;
};

static int design_lpf(double fs, double fc, float *t, int max)
{
    /* windowed sinc (Blackman), length scales with fs/fc */
    int n = (int)(4.0 * fs / fc) | 1;
    if (n < 31) n = 31;
    if (n > max) n = (max - 1) | 1; /* long filters at high rates: see SDR_DECODER.md limits */
    double s = 0;
    for (int i = 0; i < n; i++) {
        double m = i - (n - 1) / 2.0, x = 2 * fc / fs;
        double h = fabs(m) < 1e-9 ? x : sin(M_PI * x * m) / (M_PI * m);
        double w = 0.42 - 0.5 * cos(2 * M_PI * i / (n - 1)) + 0.08 * cos(4 * M_PI * i / (n - 1));
        t[i] = (float)(h * w); s += h * w;
    }
    for (int i = 0; i < n; i++) t[i] = (float)(t[i] / s);
    return n;
}

m17_iq_rx_t *m17_iq_rx_new(const m17_iq_config_t *c, const m17_rx_config_t *rxc, m17_event_cb cb, void *user)
{
    if (!c || c->sample_rate < RX_RATE) return NULL;
    m17_iq_rx_t *q = calloc(1, sizeof *q);
    if (!q) return NULL;
    q->cfg = *c;
    if (q->cfg.channel_bw_hz <= 0) q->cfg.channel_bw_hz = 8000;
    q->dec = (int)floor(c->sample_rate / RX_RATE);
    if (q->dec < 1) q->dec = 1;
    q->fs1 = c->sample_rate / q->dec;
    q->nt = design_lpf(c->sample_rate, q->cfg.channel_bw_hz, q->taps, MAXT);
    q->nco_step = -2 * M_PI * c->tune_offset_hz / c->sample_rate;
    q->ratio = q->fs1 / RX_RATE;  /* input samples per output sample, >= 1 */
    m17_rx_config_t rc;
    if (rxc) rc = *rxc; else m17_rx_default_config(&rc, RX_RATE);
    rc.sample_rate = RX_RATE; rc.sps = 10; rc.matched_filter = true;
    q->rx = m17_rx_new(&rc, cb, user);
    if (!q->rx) { free(q); return NULL; }
    return q;
}

void m17_iq_rx_free(m17_iq_rx_t *q) { if (q) { m17_rx_free(q->rx); free(q); } }
m17_rx_t *m17_iq_rx_inner(m17_iq_rx_t *q) { return q->rx; }
double m17_iq_rx_channel_power(const m17_iq_rx_t *q) { return q->pwr_n ? q->pwr / (double)q->pwr_n : 0; }

static void emit_out(m17_iq_rx_t *q, float v)
{
    q->out[q->on++] = v;
    if (q->on == 256) { m17_rx_feed(q->rx, q->out, 256); q->on = 0; }
}

static void resample_push(m17_iq_rx_t *q, float x)
{
    q->r[0] = q->r[1]; q->r[1] = q->r[2]; q->r[2] = q->r[3]; q->r[3] = x;
    if (q->rfill < 4) { q->rfill++; return; }
    /* produce outputs located between r[1] and r[2] */
    while (q->mu < 1.0) {
        double m = q->mu, a = q->r[0], b = q->r[1], c = q->r[2], d = q->r[3];
        /* Catmull-Rom cubic */
        double y = b + 0.5 * m * (c - a + m * (2 * a - 5 * b + 4 * c - d + m * (3 * (b - c) + d - a)));
        emit_out(q, (float)y);
        q->mu += q->ratio;
    }
    q->mu -= 1.0;
}

void m17_iq_rx_feed(m17_iq_rx_t *q, const float *iq, size_t n)
{
    for (size_t k = 0; k < n; k++) {
        float i = iq[2 * k], s = iq[2 * k + 1];
        if (q->nco_step != 0) {
            float co = (float)cos(q->nco), si = (float)sin(q->nco);
            float ii = i * co - s * si, qq = i * si + s * co;
            i = ii; s = qq;
            q->nco += q->nco_step;
            if (q->nco > M_PI) q->nco -= 2 * M_PI; else if (q->nco < -M_PI) q->nco += 2 * M_PI;
        }
        q->hi[q->hp] = i; q->hq[q->hp] = s;
        int hp = q->hp;
        q->hp = (q->hp + 1) % q->nt;
        if (++q->phase_dec < q->dec) continue;
        q->phase_dec = 0;
        float ai = 0, aq = 0; int idx = hp;
        for (int t = 0; t < q->nt; t++) {
            ai += q->taps[t] * q->hi[idx]; aq += q->taps[t] * q->hq[idx];
            idx = idx ? idx - 1 : q->nt - 1;
        }
        q->pwr += (double)ai * ai + (double)aq * aq; q->pwr_n++;
        float c2[2] = { ai, aq }, dev;
        m17_fm_discriminate(c2, 1, q->fs1, q->prev, &dev);
        resample_push(q, dev);
    }
}

void m17_iq_rx_flush(m17_iq_rx_t *q)
{
    if (q->on) { m17_rx_feed(q->rx, q->out, (size_t)q->on); q->on = 0; }
    m17_rx_flush(q->rx);
}
