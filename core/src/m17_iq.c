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

#define RX_RATE 48000.0
/* Above MID_MIN * 2 the front end decimates in two stages: a short, wide anti-alias FIR brings the rate down to
 * MID_MIN..2*MID_MIN, then the channel filter runs there. One stage at several MS/s would need thousands of taps for
 * the 8 kHz channel filter; capped, it let a strong signal 25 kHz away through (see SDR_DECODER.md). */
#define MID_MIN 192000.0

typedef struct {
    float *taps, *hi, *hq; /* hi/hq hold each sample twice (n apart) so the dot product never wraps */
    int nt, hp, dec, phase;
} fir_dec_t;

struct m17_iq_rx {
    m17_iq_config_t cfg;
    m17_rx_t *rx;
    fir_dec_t s1, s2;     /* s1 unused (dec 1, no taps) at rates up to 2 * MID_MIN */
    double fs1;           /* rate into the discriminator */
    double rot[2], step[2]; int rot_n; /* tuning: phasor rotation, renormalised */
    float prev[2];
    /* resampler state: cubic interpolation on discriminator output */
    float r[4]; double mu, ratio; int rfill;
    double pwr; uint64_t pwr_n;
    float out[256]; int on;
};

/* windowed sinc (Blackman), cutoff fc, length about k * fs / fc (odd, at least 31) */
static int design_lpf(double fs, double fc, double k, fir_dec_t *st)
{
    int n = (int)(k * fs / fc) | 1;
    if (n < 31) n = 31;
    st->taps = malloc(sizeof(float) * (size_t)n);
    st->hi = calloc(2 * (size_t)n, sizeof(float));
    st->hq = calloc(2 * (size_t)n, sizeof(float));
    if (!st->taps || !st->hi || !st->hq) return 0;
    double s = 0;
    for (int i = 0; i < n; i++) {
        double m = i - (n - 1) / 2.0, x = 2 * fc / fs;
        double h = fabs(m) < 1e-9 ? x : sin(M_PI * x * m) / (M_PI * m);
        double w = 0.42 - 0.5 * cos(2 * M_PI * i / (n - 1)) + 0.08 * cos(4 * M_PI * i / (n - 1));
        st->taps[i] = (float)(h * w); s += h * w;
    }
    for (int i = 0; i < n; i++) st->taps[i] = (float)(st->taps[i] / s);
    st->nt = n;
    return n;
}

static void fir_free(fir_dec_t *st) { free(st->taps); free(st->hi); free(st->hq); }

/* push one sample; returns 1 and writes the filtered sample every dec-th input */
static int fir_push(fir_dec_t *st, float i, float q, float *oi, float *oq)
{
    int n = st->nt;
    st->hp = st->hp ? st->hp - 1 : n - 1;           /* newest sample at hp, older ones follow */
    st->hi[st->hp] = st->hi[st->hp + n] = i;
    st->hq[st->hp] = st->hq[st->hp + n] = q;
    if (++st->phase < st->dec) return 0;
    st->phase = 0;
    const float *t = st->taps, *xi = st->hi + st->hp, *xq = st->hq + st->hp;
    float ai = 0, aq = 0;
    for (int k = 0; k < n; k++) { ai += t[k] * xi[k]; aq += t[k] * xq[k]; }
    *oi = ai; *oq = aq;
    return 1;
}

m17_iq_rx_t *m17_iq_rx_new(const m17_iq_config_t *c, const m17_rx_config_t *rxc, m17_event_cb cb, void *user)
{
    if (!c || !(c->sample_rate >= RX_RATE) || c->sample_rate > 100e6) return NULL;
    m17_iq_rx_t *q = calloc(1, sizeof *q);
    if (!q) return NULL;
    q->cfg = *c;
    if (q->cfg.channel_bw_hz <= 0) q->cfg.channel_bw_hz = 8000;
    double fs = c->sample_rate, fmid = fs;
    int d1 = (int)floor(fs / MID_MIN);
    if (d1 >= 2) {
        fmid = fs / d1;
        q->s1.dec = d1;
        /* cutoff fmid/4: flat over the channel, and everything that folds onto it (from fmid - channel up) is
         * deep in the stop band */
        if (!design_lpf(fs, fmid / 4, 4.0, &q->s1)) goto fail;
    }
    q->s2.dec = (int)floor(fmid / RX_RATE);
    if (q->s2.dec < 1) q->s2.dec = 1;
    if (!design_lpf(fmid, q->cfg.channel_bw_hz, 4.0, &q->s2)) goto fail;
    q->fs1 = fmid / q->s2.dec;
    q->rot[0] = 1; q->rot[1] = 0;
    q->step[0] = cos(-2 * M_PI * c->tune_offset_hz / fs);
    q->step[1] = sin(-2 * M_PI * c->tune_offset_hz / fs);
    q->ratio = q->fs1 / RX_RATE;  /* input samples per output sample, >= 1 */
    m17_rx_config_t rc;
    if (rxc) rc = *rxc; else m17_rx_default_config(&rc, RX_RATE);
    rc.sample_rate = RX_RATE; rc.sps = 10; rc.matched_filter = true;
    q->rx = m17_rx_new(&rc, cb, user);
    if (!q->rx) goto fail;
    return q;
fail:
    fir_free(&q->s1); fir_free(&q->s2); free(q);
    return NULL;
}

void m17_iq_rx_free(m17_iq_rx_t *q) { if (q) { m17_rx_free(q->rx); fir_free(&q->s1); fir_free(&q->s2); free(q); } }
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
    int tune = q->cfg.tune_offset_hz != 0;
    for (size_t k = 0; k < n; k++) {
        float i = iq[2 * k], s = iq[2 * k + 1];
        if (tune) {
            float co = (float)q->rot[0], si = (float)q->rot[1];
            float ii = i * co - s * si, qq = i * si + s * co;
            i = ii; s = qq;
            double r0 = q->rot[0] * q->step[0] - q->rot[1] * q->step[1];
            double r1 = q->rot[0] * q->step[1] + q->rot[1] * q->step[0];
            if (++q->rot_n == 1024) { /* keep |rot| = 1 */
                double m = 1.0 / sqrt(r0 * r0 + r1 * r1);
                r0 *= m; r1 *= m; q->rot_n = 0;
            }
            q->rot[0] = r0; q->rot[1] = r1;
        }
        if (q->s1.nt && !fir_push(&q->s1, i, s, &i, &s)) continue;
        float ai, aq;
        if (!fir_push(&q->s2, i, s, &ai, &aq)) continue;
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
