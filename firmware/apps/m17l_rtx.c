/* SPDX-License-Identifier: MIT */
/* RC2.3 Phase C2: the transmit stage (m17l_rtx.h). Compiled only with M17L_RC23_TX: the dry-run profiles link none of
 * it, and their build check proves that no commit and no D1 / DT1 encoder is in their image. */
#include "m17l_rtx.h"

#if M17L_RC23_TX

#include <string.h>

#include "m17l_d1.h"
#include "m17l_dt1.h"

#define BCAST M17L_RCFG_BCAST

uint8_t m17l_rtx_fmt(uint64_t dst, uint8_t configured)
{
    return dst == BCAST ? (uint8_t)M17L_LOCFMT_V1 : configured == M17L_LOCFMT_D1 ? (uint8_t)M17L_LOCFMT_D1
                                                                                  : (uint8_t)M17L_LOCFMT_V1;
}

/* A VD envelope by hand: m17l_vd_encode keeps refusing D1 and DT1 bodies (the legacy receive rules stay). No F_DST */
static size_t envelope(uint8_t type, uint16_t id, const uint8_t *body, uint8_t n, uint8_t *out)
{
    size_t k = 0;
    out[k++] = M17L_VD_MAGIC;
    out[k++] = type;
    out[k++] = 0u;
    out[k++] = (uint8_t)(id >> 8);
    out[k++] = (uint8_t)id;
    out[k++] = n;
    memcpy(out + k, body, n);
    k += n;
    uint16_t c = m17l_vd_crc(out, k);
    out[k++] = (uint8_t)(c >> 8);
    out[k++] = (uint8_t)c;
    return k;
}

size_t m17l_rtx_build(uint8_t kind, uint8_t fmt, uint16_t id, const m17l_rsrc_pos_t *pos, const m17l_rsrc_dev_t *dev,
                      uint16_t caps, uint32_t uptime_s, uint32_t now_ms, uint8_t out[M17L_VD_MSG_MAX])
{
    uint8_t body[M17L_D1_LEN];
    if (kind == M17L_RPOL_POS) {
        m17l_d1_t d;
        m17l_rsrc_d1(pos, now_ms, &d);
        if (d.fix == M17L_D1_FIX_NONE)
            return 0;                    /* no fix from the radio's own receiver: nothing to report */
        if (fmt == M17L_LOCFMT_D1) {
            if (m17l_d1_encode(&d, body) != M17L_D1_OK)
                return 0;
            return envelope(M17L_VD_LOCATION, id, body, M17L_D1_LEN, out);
        }
        /* v1: exactly what the legacy automatic report sends (latitude and longitude, no altitude) */
        m17l_vd_location_t l;
        m17l_vd_msg_t m;
        memset(&l, 0, sizeof l);
        memset(&m, 0, sizeof m);
        l.lat_e7 = d.lat_e7;
        l.lon_e7 = d.lon_e7;
        if (!m17l_vd_set_location(&m, &l))
            return 0;
        m.id = id;
        return m17l_vd_encode(&m, out);
    }
    if (kind == M17L_RPOL_TEL) {
        m17l_dt1_t t;
        m17l_rsrc_dt1(pos, dev, M17L_DT1_ROLE_HANDHELD, caps, uptime_s, now_ms, &t);
        if (m17l_dt1_encode(&t, body) != M17L_DT1_OK)
            return 0;
        return envelope(M17L_DT1_VD_TYPE_PROPOSED, id, body, M17L_DT1_LEN, out);
    }
    return 0;
}

void m17l_rtx_init(m17l_rtx_t *t)
{
    memset(t, 0, sizeof *t);
}

void m17l_rtx_arm(m17l_rtx_t *t, uint64_t dst)
{
    t->armed_dst = dst;
}

static uint8_t state_of(const m17l_rtx_t *t, const m17l_rpol_rec_t *r, uint64_t dst, bool able)
{
    if (dst == 0u)
        return M17L_RTX_OFF;
    if (t->armed_dst != dst)
        return M17L_RTX_CONFIRM;
    if (t->tok != 0u)
        return M17L_RTX_SENDING;
    if (!able)
        return M17L_RTX_UNAVAILABLE;
    switch (r->pos_hold) {
    case M17L_HOLD_NO_FIX:
    case M17L_HOLD_STALE: return M17L_RTX_WAIT_GPS;
    case M17L_HOLD_BUSY: return M17L_RTX_DEFER_BUSY;
    case M17L_HOLD_BUDGET: return M17L_RTX_DEFER_BUDGET;
    case M17L_HOLD_BATTERY: return M17L_RTX_BATTERY;
    default: break;
    }
    return r->tel_hold == M17L_HOLD_BUSY ? (uint8_t)M17L_RTX_DEFER_BUSY : (uint8_t)M17L_RTX_ON;
}

/* The dry run's own bookkeeping (m17l_rdry_step), kept so the C1 pages read the same diagnostics */
static void keep(m17l_rdry_t *d, const m17l_rpol_in_t *in)
{
    d->checks++;
    if (d->last.pos != 0) {
        d->last_why = d->last.pos;
        if (!d->prev_pos)
            d->recs_pos++;
    }
    if (d->last.tel && !d->prev_tel)
        d->recs_tel++;
    d->prev_pos = d->last.pos != 0;
    d->prev_tel = d->last.tel;
    d->battery = in->battery;
    uint32_t age = in->now_ms - in->fix_ms;
    d->fix_valid = in->fix && age < 0x80000000u;
    d->fix_age_s = d->fix_valid ? age / 1000u : M17L_RPOL_UNKNOWN;
}

#if M17L_RTX_DIAG
static void note_try(m17l_rtx_t *t, uint8_t res, uint8_t kind, uint8_t fmt, uint32_t now_ms)
{
    t->try_res = res;
    t->try_kind = kind;
    t->try_fmt = fmt;
    t->try_ms = now_ms;
}
#else
#define note_try(t, res, kind, fmt, now_ms) ((void)0)
#endif

void m17l_rtx_step(m17l_rtx_t *t, m17l_rdry_t *d, const m17l_rpol_in_t *in, bool able, const m17l_rsrc_pos_t *pos,
                   const m17l_rsrc_dev_t *dev, uint32_t uptime_s, const m17l_rtx_ops_t *ops)
{
    m17l_rpol_t *p = &d->pol;
    uint64_t dst = m17l_rcfg_dst(&p->cfg);
    if (t->armed_dst != 0u && t->armed_dst != dst)
        t->armed_dst = 0;                /* Off or another destination: the operator confirms again */
    m17l_rpol_in_t q = *in;
    bool free_now = able && !in->busy;
    /* free at the previous check too, and nothing in the slot: one report at a time, a call is not interrupted */
    q.busy = !free_now || !t->free_prev || t->tok != 0u;
    t->free_prev = free_now;
    m17l_rpol_check(p, &q, &d->last);
    keep(d, in);
    m17l_rpol_rec_t *r = &d->last;
    if (r->pos_hold == M17L_HOLD_BUSY && t->tok == 0u)
        t->c.deferred_busy++;
    else if (r->pos_hold == M17L_HOLD_BUDGET)
        t->c.deferred_budget++;
    else if (r->pos_hold == M17L_HOLD_NO_FIX || r->pos_hold == M17L_HOLD_STALE)
        t->c.waited_gps++;
    uint8_t kind = r->pos != 0 ? (uint8_t)M17L_RPOL_POS : r->tel ? (uint8_t)M17L_RPOL_TEL : 0xFFu;
    if (kind != 0xFFu) {
        t->c.recs[kind]++;
        bool sent = false;
        if (dst == 0u || t->armed_dst != dst || ops == NULL || ops->send == NULL || ops->wire_id == NULL) {
            t->c.not_armed++;
        } else {
            uint8_t buf[M17L_VD_MSG_MAX];
            uint8_t fmt = m17l_rtx_fmt(dst, r->loc_format);
            size_t n = m17l_rtx_build(kind, fmt, *ops->wire_id, pos, dev, ops->caps,
                                      uptime_s, in->now_ms, buf);
            if (n == 0u) {
                t->c.no_data++;
            } else {
                uint32_t tok = ops->send(ops->ctx, dst, buf, n);
                if (tok == 0u) {
                    t->c.refused[kind]++;
                    note_try(t, M17L_RTX_TRY_NOT_SENT, kind, fmt, in->now_ms);
                } else {
                    (*ops->wire_id)++;   /* a refused report does not use an id up (as the messenger) */
                    t->tok = tok;
                    t->kind = kind;
                    t->tok_dst = dst;
                    t->tok_fmt = fmt;
                    t->c.handed[kind]++;
                    note_try(t, M17L_RTX_TRY_WAITING, kind, fmt, in->now_ms);
                    sent = true;
                }
            }
        }
        /* what was not handed over is cancelled: nothing used, recommended again from fresh data */
        if (!sent || kind != M17L_RPOL_POS)
            m17l_rpol_cancel(p, M17L_RPOL_POS);
        if (!sent || kind != M17L_RPOL_TEL)
            m17l_rpol_cancel(p, M17L_RPOL_TEL);
    }
    t->state = state_of(t, r, dst, able);
}

bool m17l_rtx_result(m17l_rtx_t *t, m17l_rdry_t *d, uint32_t tok, bool sent, uint32_t now_ms)
{
    if (t->tok == 0u || tok != t->tok)
        return false;
    m17l_rpol_t *p = &d->pol;
    uint8_t k = t->kind;
    t->tok = 0;
    note_try(t, sent ? M17L_RTX_TRY_SENT : M17L_RTX_TRY_NOT_SENT, k, t->tok_fmt, now_ms);
    if (sent) {
        int e = m17l_rpol_commit(p, k, now_ms);
        if (e == M17L_RPOL_E_STATE) {    /* a configuration change cleared the recommendation: it went all the same */
            e = m17l_rpol_charge(p, k, now_ms);
            t->c.sent_after_change++;
        }
        if (e != M17L_RPOL_OK)
            t->c.acct_errors++;
        t->c.sent[k]++;
        t->have_ok[k] = true;
        t->ok_ms[k] = now_ms;
        t->ok_dst[k] = t->tok_dst;
        if (k == M17L_RPOL_POS)
            t->ok_fmt = t->tok_fmt;
    } else {
        m17l_rpol_cancel(p, k);
        t->c.failed[k]++;
    }
    return true;
}

#endif
