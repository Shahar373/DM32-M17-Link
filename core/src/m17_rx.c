/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 *
 * Receiver: matched filter -> sync search (least-squares fit of gain and
 * offset to each sync burst) -> symbol sampling -> soft bits -> frame
 * decode -> session state (LSF, LICH late entry, packet, BERT) -> events.
 *
 * Timing is re-acquired at every sync burst (every 192 symbols), which
 * absorbs symbol clock error and slow frequency drift.
 */
#include "m17link/rx.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define RB_BITS 15
#define RB_SIZE (1u << RB_BITS)
#define RB_MASK (RB_SIZE - 1u)
#define MAX_TAPS 1025

typedef struct { int type; uint16_t word; int pre_len; int8_t sym[16]; int len; } pattern_t;

enum { ST_SEARCH = 0, ST_LOCKED = 1 };

struct m17_rx {
    m17_rx_config_t cfg;
    m17_event_cb cb;
    void *user;
    m17_rx_counters_t cnt;

    float taps[MAX_TAPS];
    int ntaps;
    float hist[MAX_TAPS];
    int hpos;

    float y[RB_SIZE];
    uint64_t t;           /* number of filtered samples produced */

    int state;
    /* candidate during search */
    bool cand;
    uint64_t cand_t, cand_end;
    float cand_e, cand_g, cand_dc, cand_score;
    int cand_type;

    /* locked */
    uint64_t t0;          /* sample of the last sync symbol */
    double t0f;           /* same, refined to a fraction of a sample */
    float g, dc;
    int ftype;
    int last_fn;          /* last trusted frame number, -1 if none */
    int coast;            /* frames decoded without a sync burst (flywheel) */
    float sync_e;

    /* session */
    bool lsf_ok;
    uint8_t lsf[M17_LSF_BYTES];
    uint8_t lich_chunk[6][5];
    int lich_cnt_hist[6];
    int lich_run;
    bool lich_lsf_done;
    int  call_dtype;    /* data type of the current call, -1 unknown; survives resyncs */
    uint32_t stream_index;
    m17_packet_rx_t prx;
    m17_bert_rx_t brx;
    float syms[184];

    pattern_t pat[6];
    int npat;
};

/* ---- RRC ---------------------------------------------------------------- */
int m17_rrc_taps(int sps, int span, float *taps, int max)
{
    int n = span * sps + 1;
    if (n > max) return -1;
    const double a = 0.5;
    double e = 0;
    for (int i = 0; i < n; i++) {
        double t = (double)(i - (n - 1) / 2) / sps, h;
        if (fabs(t) < 1e-9) h = 1.0 - a + 4.0 * a / M_PI;
        else if (fabs(fabs(t) - 1.0 / (4.0 * a)) < 1e-9)
            h = a / sqrt(2.0) * ((1 + 2 / M_PI) * sin(M_PI / (4 * a)) + (1 - 2 / M_PI) * cos(M_PI / (4 * a)));
        else
            h = (sin(M_PI * t * (1 - a)) + 4 * a * t * cos(M_PI * t * (1 + a))) / (M_PI * t * (1 - (4 * a * t) * (4 * a * t)));
        taps[i] = (float)h;
        e += h * h;
    }
    double k = sqrt((double)sps / e);
    for (int i = 0; i < n; i++) taps[i] = (float)(taps[i] * k);
    return n;
}

/* ---- patterns ----------------------------------------------------------- */
static void add_pattern(m17_rx_t *rx, int type, uint16_t word, int with_preamble, bool bert)
{
    pattern_t *p = &rx->pat[rx->npat++];
    p->type = type; p->word = word; p->pre_len = with_preamble ? 8 : 0;
    int k = 0;
    if (with_preamble) for (int i = 0; i < 8; i++) p->sym[k++] = (int8_t)(((i & 1) == 0) == !bert ? 3 : -3);
    m17_sync_symbols(word, p->sym + k);
    p->len = k + 8;
}

void m17_rx_default_config(m17_rx_config_t *c, double sample_rate)
{
    memset(c, 0, sizeof *c);
    c->sample_rate = sample_rate;
    c->sps = (int)lround(sample_rate / M17_SYMBOL_RATE);
    if (c->sps < 1) c->sps = 1;
    c->matched_filter = c->sps > 1;
    c->rrc_span = 8;
    c->sync_threshold = 0.12f;
    c->track_threshold = 0.60f;
}

m17_rx_t *m17_rx_new(const m17_rx_config_t *c, m17_event_cb cb, void *user)
{
    if (!c || c->sps < 1 || c->sps * 200 > (int)RB_SIZE / 2) return NULL;
    m17_rx_t *rx = calloc(1, sizeof *rx);
    if (!rx) return NULL;
    rx->cfg = *c;
    if (rx->cfg.rrc_span <= 0) rx->cfg.rrc_span = 8;
    if (rx->cfg.sync_threshold <= 0) rx->cfg.sync_threshold = 0.12f;
    if (rx->cfg.track_threshold <= 0) rx->cfg.track_threshold = 0.60f;
    rx->cb = cb; rx->user = user;
    if (rx->cfg.matched_filter) {
        rx->ntaps = m17_rrc_taps(rx->cfg.sps, rx->cfg.rrc_span, rx->taps, MAX_TAPS);
        if (rx->ntaps < 0) { free(rx); return NULL; }
        /* normalise for unity DC gain so the fitted offset stays in input units */
        float s = 0; for (int i = 0; i < rx->ntaps; i++) s += rx->taps[i];
        for (int i = 0; i < rx->ntaps; i++) rx->taps[i] /= s;
    }
    add_pattern(rx, M17_FT_LSF, M17_SYNC_LSF, 1, false);
    add_pattern(rx, M17_FT_BERT, M17_SYNC_BERT, 1, true);
    add_pattern(rx, M17_FT_STREAM, M17_SYNC_STREAM, 0, false);
    add_pattern(rx, M17_FT_PACKET, M17_SYNC_PACKET, 0, false);
    add_pattern(rx, M17_FT_EOT, M17_EOT_WORD, 0, false);
    add_pattern(rx, M17_FT_BERT, M17_SYNC_BERT, 0, true);    /* late entry into BERT */
    m17_rx_reset(rx);
    return rx;
}

void m17_rx_free(m17_rx_t *rx) { free(rx); }

static void session_reset(m17_rx_t *rx)
{
    rx->lsf_ok = false;
    rx->lich_run = 0;
    rx->lich_lsf_done = false;
    rx->stream_index = 0;
    rx->last_fn = -1;
    m17_packet_rx_reset(&rx->prx);
    m17_bert_rx_init(&rx->brx);
}

void m17_rx_reset(m17_rx_t *rx)
{
    memset(&rx->cnt, 0, sizeof rx->cnt);
    memset(rx->hist, 0, sizeof rx->hist);
    rx->hpos = 0; rx->t = 0;
    rx->state = ST_SEARCH; rx->cand = false;
    rx->call_dtype = -1;
    session_reset(rx);
}

const m17_rx_counters_t *m17_rx_counters(const m17_rx_t *rx) { return &rx->cnt; }

/* ---- sync fit ----------------------------------------------------------- */
static inline float Y(const m17_rx_t *rx, uint64_t t) { return rx->y[t & RB_MASK]; }
static inline float Yf(const m17_rx_t *rx, double pos)
{
    uint64_t i = (uint64_t)pos;
    float f = (float)(pos - (double)i);
    return Y(rx, i) * (1.0f - f) + Y(rx, i + 1) * f;
}

/* fit y = g*p + dc over the pattern ending at sample t; returns normalised MSE */
static float fit(const m17_rx_t *rx, const pattern_t *p, uint64_t t, float *g, float *dc)
{
    int sps = rx->cfg.sps, n = p->len;
    if (t < (uint64_t)(n - 1) * (uint64_t)sps) return 1e9f;
    float sp = 0, ss = 0, spp = 0, ssp = 0;
    float sgn = rx->cfg.invert ? -1.0f : 1.0f;
    for (int k = 0; k < n; k++) {
        float s = sgn * Y(rx, t - (uint64_t)(n - 1 - k) * (uint64_t)sps);
        float q = p->sym[k];
        sp += q; ss += s; spp += q * q; ssp += s * q;
    }
    float vp = spp - sp * sp / n;
    if (vp <= 0) return 1e9f;
    float gg = (ssp - sp * ss / n) / vp;
    float d = (ss - gg * sp) / n;
    if (gg <= 1e-9f) return 1e9f;
    float r = 0;
    for (int k = 0; k < n; k++) {
        float s = sgn * Y(rx, t - (uint64_t)(n - 1 - k) * (uint64_t)sps);
        float e = s - gg * p->sym[k] - d;
        r += e * e;
    }
    *g = gg; *dc = d * sgn;
    return r / (n * gg * gg);
}

/* ---- events ------------------------------------------------------------- */
static void ev_init(m17_rx_t *rx, m17_event_t *ev, m17_event_type_t type)
{
    memset(ev, 0, sizeof *ev);
    ev->type = type;
    ev->frame_type = (m17_frame_type_t)rx->ftype;
    int gd = rx->ntaps ? (rx->ntaps - 1) / 2 : 0;
    ev->sample_index = rx->t0 >= (uint64_t)gd ? rx->t0 - (uint64_t)gd : 0;
    ev->sync_error = rx->sync_e;
    ev->gain = rx->g / 3.0f * 3.0f;
    ev->offset = rx->dc;
    ev->symbols = rx->syms;
}

static void emit(m17_rx_t *rx, m17_event_t *ev) { if (rx->cb) rx->cb(ev, rx->user); }

static uint16_t to_soft(float v)
{
    if (v <= 0) return 0;
    if (v >= 1) return 0xFFFF;
    return (uint16_t)lrintf(v * 65535.0f);
}

static void account_fec(m17_rx_t *rx, const m17_fec_stats_t *fs, int nbits)
{
    rx->cnt.fec_corrected_bits += (uint64_t)(fs->corrected_bits > 0 ? fs->corrected_bits : 0);
    rx->cnt.fec_total_bits += (uint64_t)nbits;
}

static void lich_track(m17_rx_t *rx, const m17_stream_frame_t *sf)
{
    if (!sf->lich_ok || sf->lich_cnt > 5 || (sf->lich[5] & 0x1Fu)) { rx->lich_run = 0; rx->cnt.lich_fail++; return; }
    int c = sf->lich_cnt;
    if (rx->lich_run > 0) {
        int prev = rx->lich_cnt_hist[(rx->lich_run - 1) % 6];
        if ((prev + 1) % 6 != c) rx->lich_run = 0;
    }
    rx->lich_cnt_hist[rx->lich_run % 6] = c;
    memcpy(rx->lich_chunk[c], sf->lich, 5);
    if (c == 2) rx->call_dtype = (sf->lich[3] >> 1) & 3;   /* LSF byte 13 */
    rx->lich_run++;
    if (rx->lich_run >= 6 && !rx->lsf_ok && !rx->lich_lsf_done) {
        uint8_t l[M17_LSF_BYTES];
        for (int i = 0; i < 6; i++) memcpy(l + 5 * i, rx->lich_chunk[i], 5);
        if (m17_crc16(l, M17_LSF_BYTES) == 0) {
            memcpy(rx->lsf, l, sizeof l);
            rx->lsf_ok = true; rx->lich_lsf_done = true;
            m17_event_t ev; ev_init(rx, &ev, M17_EV_LSF);
            memcpy(ev.lsf, l, sizeof l);
            ev.lsf_crc_ok = true; ev.lsf_from_lich = true;
            ev.lsf_complete_frame = (int)rx->stream_index;
            emit(rx, &ev);
        }
    }
}

/* Sample the 184 payload symbols between this sync (t0f) and the next one
 * (t_end, fractional) so symbol clock error is absorbed; gain and offset are
 * interpolated between the two sync fits. Without a next sync, nominal. */
/* A frame decoded without its sync burst (flywheel) is accepted only if the
 * convolutional decoder had to change few bits: noise changes about half. */
static bool coast_quality_ok(const m17_rx_t *rx, const uint16_t soft[M17_PAYLOAD_BITS])
{
    m17_fec_stats_t fs = {0};
    switch (rx->ftype) {
    case M17_FT_STREAM: { m17_stream_frame_t f; m17_decode_stream(soft, &f); return f.lich_ok && f.fec.corrected_bits <= 14; }
    case M17_FT_PACKET: { m17_packet_frame_t f; m17_decode_packet_frame(soft, &f); fs = f.fec; break; }
    case M17_FT_BERT: { uint8_t b[M17_BERT_BITS]; m17_decode_bert_frame(soft, b, &fs); break; }
    default: return false;
    }
    return fs.corrected_bits <= 25;
}

/* A stream frame has no CRC: deliver its payload as trusted only when the
 * LICH is consistent (Golay-correctable, valid counter, reserved bits zero,
 * and matching the known LSF) and the convolutional decoder corrected few
 * bits. How few depends on the stream: measured at 5.5-8 dB CNR over 7,648
 * frames with a valid LICH (docs/development/VOICE_QUALITY.md), accepting
 * <= 18 corrected bits lets 4.4 % wrong frames through, <= 9 only 0.13 %, at
 * the cost of rejecting more good ones. Voice keeps 18 (a few wrong codec bits
 * sound better than a gap); a data-only stream (type 1) uses 9. Untrusted
 * frames are still reported. */
#define STREAM_TRUST_VOICE 18
#define STREAM_TRUST_DATA 9

static bool stream_trusted(const m17_rx_t *rx, const m17_stream_frame_t *f)
{
    if (!f->lich_ok || f->lich_cnt > 5 || (f->lich[5] & 0x1Fu)) return false;
    int dt = rx->lsf_ok ? (rx->lsf[13] >> 1) & 3 : rx->call_dtype;
    bool data_only = dt == (int)M17_TYPE_DT_DATA;
    if (f->fec.corrected_bits > (data_only ? STREAM_TRUST_DATA : STREAM_TRUST_VOICE)) return false;
    /* frame numbers count up by one; a jump right after a trusted frame is
     * suspicious (a lost frame in between is fine: coasting keeps the count) */
    if (rx->last_fn >= 0 && ((rx->last_fn + 1) & 0x7FFF) != (f->fn & 0x7FFF)) return false;
    if (rx->lsf_ok && memcmp(f->lich, rx->lsf + 5 * f->lich_cnt, 5) != 0) return false;
    return true;
}

static bool decode_frame(m17_rx_t *rx, bool have_end, double t_end, float g_end, float dc_end, bool coasting)
{
    int sps = rx->cfg.sps;
    float sgn = rx->cfg.invert ? -1.0f : 1.0f;
    double step_ = have_end ? (t_end - rx->t0f) / 192.0 : (double)sps;
    if (!have_end) { g_end = rx->g; dc_end = rx->dc; }
    uint16_t onair[M17_PAYLOAD_BITS], soft[M17_PAYLOAD_BITS];
    for (int k = 0; k < 184; k++) {
        double pos = rx->t0f + (k + 1) * step_;
        float w = (float)(k + 1) / 192.0f;
        float g = rx->g * (1 - w) + g_end * w, dc = rx->dc * (1 - w) + dc_end * w;
        float s = Yf(rx, pos);
        float u = sgn * (s - dc) / g;
        rx->syms[k] = u;
        onair[2 * k] = to_soft(0.5f - u / 2.0f);
        onair[2 * k + 1] = to_soft(0.5f + (fabsf(u) - 2.0f) / 2.0f);
    }
    m17_payload_soft_prepare(onair, soft);
    if (coasting && !coast_quality_ok(rx, soft)) return false;
    rx->cnt.frames[rx->ftype]++;
    m17_event_t ev;
    switch (rx->ftype) {
    case M17_FT_LSF: {
        ev_init(rx, &ev, M17_EV_LSF);
        ev.lsf_crc_ok = m17_decode_lsf(soft, ev.lsf, &ev.fec);
        account_fec(rx, &ev.fec, 368);
        if (ev.lsf_crc_ok) { memcpy(rx->lsf, ev.lsf, sizeof rx->lsf); rx->lsf_ok = true; rx->call_dtype = (ev.lsf[13] >> 1) & 3; }
        else rx->cnt.lsf_crc_fail++;
        ev.lsf_complete_frame = -1;
        emit(rx, &ev);
        break;
    }
    case M17_FT_STREAM: {
        ev_init(rx, &ev, M17_EV_STREAM);
        m17_decode_stream(soft, &ev.stream);
        ev.fec = ev.stream.fec;
        account_fec(rx, &ev.fec, 272);
        ev.stream_index = rx->stream_index;
        ev.trusted = stream_trusted(rx, &ev.stream);
        rx->last_fn = ev.trusted ? (int)(ev.stream.fn & 0x7FFF) : -1;
        if (!ev.trusted) rx->cnt.frames_untrusted++;
        emit(rx, &ev);
        lich_track(rx, &ev.stream);
        rx->stream_index++;
        break;
    }
    case M17_FT_PACKET: {
        ev_init(rx, &ev, M17_EV_PACKET_FRAME);
        m17_decode_packet_frame(soft, &ev.packet_frame);
        ev.fec = ev.packet_frame.fec;
        account_fec(rx, &ev.fec, 368);
        emit(rx, &ev);
        bool encrypted = false;
        if (rx->lsf_ok) {
            m17_type_t ty; m17_type_unpack((uint16_t)((rx->lsf[12] << 8) | rx->lsf[13]), &ty);
            encrypted = ty.enc_type != M17_TYPE_ET_NONE; /* spec 3.1.2: discard */
        }
        if (encrypted) { rx->cnt.packets_discarded++; m17_packet_rx_reset(&rx->prx); break; }
        if (m17_packet_rx_push(&rx->prx, &ev.packet_frame)) {
            m17_event_t pe; ev_init(rx, &pe, M17_EV_PACKET);
            pe.packet_data = rx->prx.buf;
            pe.packet_len = m17_packet_rx_data_len(&rx->prx);
            pe.packet_crc_ok = rx->prx.crc_ok;
            if (pe.packet_crc_ok) rx->cnt.packets_ok++; else rx->cnt.packets_crc_fail++;
            if (rx->lsf_ok) memcpy(pe.lsf, rx->lsf, sizeof pe.lsf);
            pe.lsf_crc_ok = rx->lsf_ok;
            emit(rx, &pe);
            m17_packet_rx_reset(&rx->prx);
        } else if (rx->prx.error) {
            rx->cnt.packets_seq_error++;
            m17_packet_rx_reset(&rx->prx);
        }
        break;
    }
    case M17_FT_BERT: {
        ev_init(rx, &ev, M17_EV_BERT);
        m17_decode_bert_frame(soft, ev.bert, &ev.fec);
        account_fec(rx, &ev.fec, 368);
        for (int i = 0; i < M17_BERT_BITS; i++) m17_bert_rx_push(&rx->brx, ev.bert[i]);
        ev.bert_synced = rx->brx.synced;
        ev.bert_bits = rx->brx.bits_counted;
        ev.bert_errors = rx->brx.errors_counted;
        emit(rx, &ev);
        break;
    }
    default: break;
    }
    return true;
}

/* parabolic refinement of the sync position from the fit error at c-1, c, c+1 */
static double refine(const m17_rx_t *rx, const pattern_t *p, uint64_t c)
{
    if (rx->cfg.sps < 2 || c + 1 > rx->t || c < 1) return 0.0;
    float g, d;
    float em = fit(rx, p, c - 1, &g, &d), e0 = fit(rx, p, c, &g, &d), ep = fit(rx, p, c + 1, &g, &d);
    float den = em - 2 * e0 + ep;
    if (den <= 1e-12f) return 0.0;
    double o = 0.5 * (em - ep) / den;
    return o > 0.5 ? 0.5 : o < -0.5 ? -0.5 : o;
}

static void lose(m17_rx_t *rx)
{
    m17_event_t ev; ev_init(rx, &ev, M17_EV_LOST);
    emit(rx, &ev);
    rx->cnt.sync_lost++;
    rx->state = ST_SEARCH; rx->cand = false;
}

static void lock(m17_rx_t *rx, int type, uint64_t t, float g, float dc, float e)
{
    bool fresh = rx->state == ST_SEARCH;
    rx->state = ST_LOCKED;
    if (fresh) rx->coast = 0;
    rx->ftype = type; rx->t0 = t; rx->g = g; rx->dc = dc; rx->sync_e = e;
    if (fresh) {
        const pattern_t *p = NULL;
        for (int i = 0; i < rx->npat; i++) if (rx->pat[i].type == type) { p = &rx->pat[i]; break; }
        rx->t0f = (double)t + (p ? refine(rx, p, t) : 0.0);
        session_reset(rx);
        rx->cnt.syncs_acquired++;
        m17_event_t ev; ev_init(rx, &ev, M17_EV_SYNC);
        emit(rx, &ev);
    }
}

static void step(m17_rx_t *rx)
{
    uint64_t t = rx->t;           /* newest filtered sample index */
    int sps = rx->cfg.sps;
    if (rx->state == ST_LOCKED) {
        uint64_t next = rx->t0 + 192u * (uint64_t)sps;
        if (t < next + (uint64_t)sps + 1) return;
        /* find the next sync burst within +-1 symbol, then decode the
         * current frame's payload with timing interpolated up to it */
        float be = 1e9f, bg = 0, bd = 0; int bt = -1, bi = -1; uint64_t bpos = 0;
        for (uint64_t c = next - (uint64_t)sps; c <= next + (uint64_t)sps; c++) {
            for (int i = 0; i < rx->npat; i++) {
                const pattern_t *p = &rx->pat[i];
                if (p->pre_len) continue;
                float g, d, e = fit(rx, p, c, &g, &d);
                if (e < be) { be = e; bg = g; bd = d; bt = p->type; bi = i; bpos = c; }
            }
        }
        bool found = bt >= 0 && be <= rx->cfg.track_threshold;
        double bposf = found ? (double)bpos + refine(rx, &rx->pat[bi], bpos) : 0.0;
        if (!found) {
            /* flywheel: up to two missing sync bursts at nominal timing */
            if (rx->coast < 2 && rx->ftype != M17_FT_LSF && decode_frame(rx, false, 0, 0, 0, true)) {
                rx->coast++; rx->cnt.coasted_frames++;
                rx->t0 = next; rx->t0f += 192.0 * sps;
                return;
            }
            if (rx->coast == 0 || rx->ftype == M17_FT_LSF) decode_frame(rx, false, 0, 0, 0, false);
            lose(rx); return;
        }
        decode_frame(rx, true, bposf, bg, bd, false);
        rx->coast = 0;
        if (bt == M17_FT_EOT) {
            rx->t0 = bpos; rx->t0f = bposf; rx->sync_e = be; rx->ftype = M17_FT_EOT;
            rx->cnt.frames[M17_FT_EOT]++;
            rx->call_dtype = -1;
            m17_event_t ev; ev_init(rx, &ev, M17_EV_EOT);
            emit(rx, &ev);
            rx->state = ST_SEARCH; rx->cand = false;
            return;
        }
        rx->t0f = bposf;
        lock(rx, bt, bpos, bg, bd, be);
        return;
    }
    /* search: every acquisition pattern is scored as error / threshold; the
     * 16-symbol (preamble + sync) patterns get a looser threshold because a
     * random match over 16 symbols is far less likely. Once a candidate
     * appears, the best score over the next 8 symbols wins, so a noisy
     * partial match cannot pre-empt the real burst. */
    int best = -1; float bs = 1.0f, bg = 0, bd = 0, be = 0;
    for (int i = 0; i < rx->npat; i++) {
        const pattern_t *p = &rx->pat[i];
        if (p->type == M17_FT_EOT) continue;
        float thr = p->pre_len ? rx->cfg.sync_threshold * 1.5f : rx->cfg.sync_threshold;
        float g, d, e = fit(rx, p, t, &g, &d);
        float sc = e / thr;
        if (sc < bs) { bs = sc; best = i; bg = g; bd = d; be = e; }
    }
    if (best >= 0 && (!rx->cand || bs < rx->cand_score)) {
        if (!rx->cand) rx->cand_end = t + 8u * (uint64_t)sps;
        rx->cand = true; rx->cand_type = rx->pat[best].type; rx->cand_t = t; rx->cand_e = be;
        rx->cand_g = bg; rx->cand_dc = bd; rx->cand_score = bs;
    }
    if (rx->cand && t >= rx->cand_end) {
        rx->cand = false;
        lock(rx, rx->cand_type, rx->cand_t, rx->cand_g, rx->cand_dc, rx->cand_e);
    }
}

void m17_rx_feed(m17_rx_t *rx, const float *x, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        float v;
        if (rx->ntaps) {
            rx->hist[rx->hpos] = x[i];
            float acc = 0;
            int idx = rx->hpos;
            for (int k = 0; k < rx->ntaps; k++) {
                acc += rx->taps[k] * rx->hist[idx];
                idx = idx ? idx - 1 : rx->ntaps - 1;
            }
            rx->hpos = (rx->hpos + 1) % rx->ntaps;
            v = acc;
        } else v = x[i];
        rx->cnt.samples++;
        rx->t = rx->cnt.samples - 1;
        rx->y[rx->t & RB_MASK] = v;
        step(rx);
    }
}

void m17_rx_flush(m17_rx_t *rx)
{
    /* push zeros through the filter delay so the last frame can complete */
    int pad = (rx->ntaps ? rx->ntaps : 0) + 2 * rx->cfg.sps;
    float z[64] = {0};
    while (pad > 0) { int k = pad > 64 ? 64 : pad; m17_rx_feed(rx, z, (size_t)k); pad -= k; }
    if (rx->state == ST_LOCKED) {
        uint64_t need = rx->t0 + 184u * (uint64_t)rx->cfg.sps;
        if (rx->t >= need) decode_frame(rx, false, 0, 0, 0, rx->coast > 0);
        lose(rx);
    }
}
