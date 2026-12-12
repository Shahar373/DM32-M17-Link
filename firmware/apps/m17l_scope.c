/* SPDX-License-Identifier: MIT */
/* M17Link Band Scope (m17l_scope.h) */
#include "m17l_scope.h"

#include <string.h>

void m17l_scope_clear_peaks(m17l_scope_t *s)
{
    for (unsigned i = 0; i < M17L_SCOPE_BINS; i++)
        s->peak[i] = M17L_SCOPE_NO_RSSI;
}

void m17l_scope_init(m17l_scope_t *s, const m17l_scope_ops_t *ops)
{
    memset(s, 0, sizeof *s);
    if (ops != NULL)
        s->ops = *ops;
    for (unsigned i = 0; i < M17L_SCOPE_BINS; i++)
        s->level[i] = M17L_SCOPE_NO_RSSI;
    m17l_scope_clear_peaks(s);
}

uint32_t m17l_scope_bin_hz(const m17l_scope_t *s, unsigned bin)
{
    return s->cfg.start_hz + (uint32_t)bin * s->cfg.step_hz;
}

bool m17l_scope_config_ok(const m17l_scope_t *s, const m17l_scope_config_t *c)
{
    if (c == NULL || c->bins < 2 || c->bins > M17L_SCOPE_BINS || c->step_hz < M17L_SCOPE_MIN_STEP_HZ ||
        c->reads == 0 || c->reads > 8 || c->settle_ms > 1000)
        return false;
    uint64_t end = (uint64_t)c->start_hz + (uint64_t)(c->bins - 1u) * c->step_hz;
    if (end > UINT32_MAX)
        return false;
    if (s->ops.band_ok != NULL && (!s->ops.band_ok(s->ops.ctx, c->start_hz) || !s->ops.band_ok(s->ops.ctx, (uint32_t)end)))
        return false;
    return true;
}

bool m17l_scope_active(const m17l_scope_t *s)
{
    return s->state != M17L_SCOPE_IDLE;
}

bool m17l_scope_start(m17l_scope_t *s, const m17l_scope_config_t *c, bool continuous, bool busy, uint32_t now_ms)
{
    if (busy || m17l_scope_active(s) || s->ops.tune_rx == NULL || s->ops.rssi == NULL || !m17l_scope_config_ok(s, c))
        return false;
    bool same = memcmp(&s->cfg, c, sizeof *c) == 0;
    s->cfg = *c;
    if (!same) {
        for (unsigned i = 0; i < M17L_SCOPE_BINS; i++)
            s->level[i] = M17L_SCOPE_NO_RSSI;
        m17l_scope_clear_peaks(s);
    }
    s->home_hz = s->ops.current_rx != NULL ? s->ops.current_rx(s->ops.ctx) : 0;
    s->continuous = continuous;
    s->bin = 0;
    s->state = M17L_SCOPE_TUNE;
    s->t_ms = now_ms;
    s->sweep_start_ms = now_ms;
    s->stop_reason = M17L_SCOPE_STOP_NONE;
    return true;
}

static void restore(m17l_scope_t *s, m17l_scope_stop_t why)
{
    if (s->home_hz != 0 && s->ops.tune_rx != NULL)
        s->ops.tune_rx(s->ops.ctx, s->home_hz);
    s->state = M17L_SCOPE_IDLE;
    s->stop_reason = why;
}

void m17l_scope_cancel(m17l_scope_t *s)
{
    if (m17l_scope_active(s))
        restore(s, M17L_SCOPE_STOP_USER);
}

void m17l_scope_tick(m17l_scope_t *s, uint32_t now_ms, bool busy)
{
    if (!m17l_scope_active(s))
        return;
    if (busy) {
        /* TX or a call: stop at once. The home frequency is the radio's own business then: only hand it back if
         * the receiver is still ours (the caller's tune_rx refuses while transmitting) */
        restore(s, M17L_SCOPE_STOP_BUSY);
        return;
    }
    switch (s->state) {
    case M17L_SCOPE_TUNE:
        if (!s->ops.tune_rx(s->ops.ctx, m17l_scope_bin_hz(s, s->bin))) {
            s->tune_fail++;
            restore(s, M17L_SCOPE_STOP_TUNE_FAIL);
            return;
        }
        s->state = M17L_SCOPE_SETTLE;
        s->t_ms = now_ms;
        s->read_n = 0;
        s->read_sum = 0;
        break;
    case M17L_SCOPE_SETTLE:
        if ((uint32_t)(now_ms - s->t_ms) < s->cfg.settle_ms)
            return;
        s->state = M17L_SCOPE_READ;
        /* fall through */
    case M17L_SCOPE_READ: {
        int16_t dbm;
        if (s->ops.rssi(s->ops.ctx, &dbm)) {
            s->read_sum += dbm;
            s->read_n++;
        } else {
            s->rssi_missing++;
            s->read_n = 0xFF;       /* no reading for this step */
        }
        if (s->read_n != 0xFF && s->read_n < s->cfg.reads)
            return;
        int16_t v = M17L_SCOPE_NO_RSSI;
        if (s->read_n != 0xFF)
            v = (int16_t)(s->read_sum / s->read_n);
        s->level[s->bin] = v;
        if (v != M17L_SCOPE_NO_RSSI && (s->peak[s->bin] == M17L_SCOPE_NO_RSSI || v > s->peak[s->bin]))
            s->peak[s->bin] = v;
        if (++s->bin >= s->cfg.bins) {
            s->sweeps++;
            s->last_sweep_ms = now_ms - s->sweep_start_ms;
            s->bin = 0;
            s->sweep_start_ms = now_ms;
            if (!s->continuous) {
                restore(s, M17L_SCOPE_STOP_SINGLE);
                return;
            }
        }
        s->state = M17L_SCOPE_TUNE;
        s->t_ms = now_ms;
        break;
    }
    default:
        restore(s, M17L_SCOPE_STOP_USER);
        break;
    }
}

int m17l_scope_strongest(const m17l_scope_t *s, bool peak)
{
    const int16_t *v = peak ? s->peak : s->level;
    int best = -1;
    for (unsigned i = 0; i < s->cfg.bins && i < M17L_SCOPE_BINS; i++)
        if (v[i] != M17L_SCOPE_NO_RSSI && (best < 0 || v[i] > v[best]))
            best = (int)i;
    return best;
}

uint32_t m17l_scope_sweep_ms(const m17l_scope_config_t *c, uint32_t tune_ms, uint32_t read_ms)
{
    return (uint32_t)c->bins * (tune_ms + c->settle_ms + (uint32_t)c->reads * read_ms);
}
