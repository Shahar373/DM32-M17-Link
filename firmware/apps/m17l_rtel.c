/* SPDX-License-Identifier: MIT */
#include "m17l_rtel.h"

#include <string.h>

#include "m17l_vd.h"

#define K_D1 0u
#define K_DT1 1u

void m17l_rtel_init(m17l_rtel_t *r)
{
    memset(r, 0, sizeof *r);
}

void m17l_rtel_set_peer(m17l_rtel_t *r, uint64_t peer)
{
    if (peer == r->peer)
        return;
    m17l_rtel_count_t c = r->c;
    memset(r, 0, sizeof *r);
    r->c = c;
    r->peer = peer;
}

static m17l_rtel_res_t count(m17l_rtel_t *r, m17l_rtel_res_t res)
{
    r->c.n[res]++;
    return res;
}

/* The fix time on our clock, in seconds back from now_ms (UNKNOWN when the age was not known or "62 s or older") */
static uint32_t fix_back_s(const m17l_d1_rx_t *d, uint32_t rx_ms, uint32_t now_ms)
{
    if (d->fix == M17L_D1_FIX_NONE || d->age_s == M17L_D1_UNKNOWN || d->age_s >= M17L_D1_AGE_OLDER)
        return M17L_RTEL_UNKNOWN;
    return (now_ms - rx_ms) / 1000u + d->age_s;
}

#if M17L_RC23_GWS1
/* GWS1: directed only (the LSF destination must be this station; never broadcast, never F_DST), VD flags 0 (no ACK
 * request: nothing is ever acknowledged), from the configured Gateway only. A report with a lower VD id than the one
 * held is a delayed one: OLDER, the newer report stays. A new boot epoch may restart the numbering, but only forward
 * (1..8 starts on, modulo 16): a report from an earlier start is OLDER too. */
static m17l_rtel_res_t gws1_rx(m17l_rtel_t *r, uint64_t src, uint64_t lsf_dst, uint64_t own, const uint8_t *data,
                               size_t len, uint32_t now_ms)
{
    if (data[2] != 0u)
        return count(r, M17L_RTEL_MALFORMED);
    if (len <= 5u)
        return count(r, M17L_RTEL_TRUNCATED);
    size_t total = 6u + data[5] + 2u;
    if (total > len)
        return count(r, M17L_RTEL_TRUNCATED);
    if (total != len || data[5] != M17L_GWS1_LEN)
        return count(r, M17L_RTEL_MALFORMED);
    uint16_t crc = (uint16_t)((data[total - 2] << 8) | data[total - 1]);
    if (crc != m17l_vd_crc(data, total - 2u))
        return count(r, M17L_RTEL_MALFORMED);
    if (own == 0u || lsf_dst != own)
        return count(r, M17L_RTEL_NOT_FOR_US);
    if (r->peer == 0u)
        return count(r, M17L_RTEL_NO_PEER);
    if (src != r->peer)
        return count(r, M17L_RTEL_OTHER_SRC);
    m17l_gws1_t g;
    int e = m17l_gws1_decode(data + 6, M17L_GWS1_LEN, &g);
    if (e == M17L_GWS1_E_VERSION)
        return count(r, M17L_RTEL_BAD_VERSION);
    if (e != M17L_GWS1_OK)
        return count(r, M17L_RTEL_MALFORMED);
    uint16_t id = (uint16_t)((data[3] << 8) | data[4]);
    if (r->have_gws1 && r->gws1_id == id && r->gws1_crc == crc)
        return count(r, M17L_RTEL_DUP);                   /* at any age: a repeat never refreshes what it repeats */
    unsigned starts = r->have_gws1 ? (unsigned)(g.boot_epoch - r->gws1.boot_epoch) & 15u : 0u;
    bool restart = starts != 0u;
    if (r->have_gws1 && now_ms - r->gws1_rx_ms < M17L_RTEL_GWS1_RESYNC_MS &&
        (restart ? starts > 8u : (int16_t)(uint16_t)(id - r->gws1_id) < 0))
        return count(r, M17L_RTEL_OLDER);
    r->gws1_restarted = restart;
    r->gws1 = g;
    r->gws1_id = id;
    r->gws1_crc = crc;
    r->gws1_rx_ms = now_ms;
    r->have_gws1 = true;
    return count(r, M17L_RTEL_GWS1);
}
#endif

m17l_rtel_res_t m17l_rtel_rx(m17l_rtel_t *r, uint64_t src, uint64_t lsf_dst, uint64_t own, const uint8_t *data,
                             size_t len, uint32_t now_ms)
{
    if (r == NULL || data == NULL || len < M17L_VD_HDR_MIN || data[0] != M17L_VD_MAGIC)
        return M17L_RTEL_PASS;
    uint8_t type = data[1];
#if M17L_RC23_GWS1
    if (type == M17L_GWS1_VD_TYPE_PROPOSED)
        return gws1_rx(r, src, lsf_dst, own, data, len, now_ms);
#endif
    if (type != M17L_VD_LOCATION && type != M17L_DT1_VD_TYPE_PROPOSED)
        return M17L_RTEL_PASS;
    bool dstf = (data[2] & M17L_VD_F_DST) != 0;
    size_t at = dstf ? 11u : 5u;                          /* where the body length is */
    if (type == M17L_VD_LOCATION) {
        /* only a 12-byte body is D1; v1 (11) and format B (16) and anything malformed stay on the legacy path */
        if (len <= at || data[at] != M17L_D1_LEN || (data[2] & ~M17L_VD_F_KNOWN) != 0) {
            if (len > at && data[at] == M17L_VD_LOC_V1_LEN)
                r->c.n[M17L_RTEL_PASS]++;            /* a legacy v1 position, handled as before */
            return M17L_RTEL_PASS;
        }
    }
    if ((data[2] & ~M17L_VD_F_KNOWN) != 0)
        return count(r, M17L_RTEL_MALFORMED);
    if (len <= at)
        return count(r, M17L_RTEL_TRUNCATED);
    size_t total = at + 1u + data[at] + 2u;
    if (total > len)
        return count(r, M17L_RTEL_TRUNCATED);
    uint16_t crc = (uint16_t)((data[total - 2] << 8) | data[total - 1]);
    if (crc != m17l_vd_crc(data, total - 2u))
        return count(r, M17L_RTEL_MALFORMED);
    if (data[at] != M17L_DT1_LEN)                         /* DT1 (D1 checked above) */
        return count(r, M17L_RTEL_MALFORMED);
    uint64_t dst = lsf_dst;
    if (dstf) {
        dst = 0;
        for (size_t i = 5; i < 11u; i++)
            dst = (dst << 8) | data[i];
        if (dst == 0)
            return count(r, M17L_RTEL_MALFORMED);
    }
    if (dst != M17L_RTEL_BCAST && (own == 0u || dst != own))
        return count(r, M17L_RTEL_NOT_FOR_US);
    if (r->peer == 0u)
        return count(r, M17L_RTEL_NO_PEER);
    if (src != r->peer)
        return count(r, M17L_RTEL_OTHER_SRC);
    const uint8_t *body = data + at + 1;
    unsigned k = type == M17L_VD_LOCATION ? K_D1 : K_DT1;
    m17l_d1_rx_t d1;
    m17l_dt1_t dt1;
    int e = k == K_D1 ? m17l_d1_decode(body, M17L_D1_LEN, &d1) : m17l_dt1_decode(body, M17L_DT1_LEN, &dt1);
    if (e == M17L_D1_E_VERSION)                           /* the same code in both modules */
        return count(r, M17L_RTEL_BAD_VERSION);
    if (e != 0)
        return count(r, M17L_RTEL_MALFORMED);
    uint16_t id = (uint16_t)((data[3] << 8) | data[4]);
#if M17L_RC23_GWS1
    if (r->seen[k] && r->id[k] == id && r->crc[k] == crc)  /* at any age, as for GWS1 */
#else
    if (r->seen[k] && r->id[k] == id && r->crc[k] == crc && now_ms - r->seen_ms[k] < M17L_RTEL_DUP_MS)
#endif
        return count(r, M17L_RTEL_DUP);
#if M17L_RC23_GWS1
    /* one id sequence numbers all reports of a Gateway: a little lower than the one held is a delayed one. A larger
     * step back is a sender that started again (a handheld peer picks a new id at each start). */
    uint16_t back = (uint16_t)(r->id[k] - id);
    if (r->seen[k] && now_ms - r->seen_ms[k] < M17L_RTEL_GWS1_RESYNC_MS && back >= 1u && back <= M17L_RTEL_ORDER_IDS)
        return count(r, M17L_RTEL_OLDER);
#endif
    if (k == K_D1 && r->have_d1) {
        uint32_t held = fix_back_s(&r->d1, r->d1_rx_ms, now_ms), got = fix_back_s(&d1, now_ms, now_ms);
        if (held != M17L_RTEL_UNKNOWN && got != M17L_RTEL_UNKNOWN && got > held + M17L_RTEL_ORDER_SLACK_S)
            return count(r, M17L_RTEL_OLDER);
    }
    r->seen[k] = true;
    r->id[k] = id;
    r->crc[k] = crc;
    r->seen_ms[k] = now_ms;
    if (k == K_D1) {
        r->d1 = d1;
        r->d1_rx_ms = now_ms;
        r->have_d1 = true;
        return count(r, M17L_RTEL_D1);
    }
    r->dt1 = dt1;
    r->dt1_rx_ms = now_ms;
    r->have_dt1 = true;
    return count(r, M17L_RTEL_DT1);
}

void m17l_rtel_snapshot(const m17l_rtel_t *r, uint64_t own, uint32_t now_ms, m17l_rtel_snap_t *o)
{
    memset(o, 0, sizeof *o);
    o->peer = r->peer;
    o->d1_rx_age_s = o->d1_fix_age_s = o->dt1_rx_age_s = M17L_RTEL_UNKNOWN;
    o->d1_stale = o->dt1_stale = true;
    if (r->have_d1) {
        o->have_d1 = true;
        o->d1 = r->d1;
        o->d1_rx_age_s = (now_ms - r->d1_rx_ms) / 1000u;
        o->d1_fix_age_s = fix_back_s(&r->d1, r->d1_rx_ms, now_ms);
        o->d1_stale = o->d1_fix_age_s == M17L_RTEL_UNKNOWN || o->d1_fix_age_s > M17L_RTEL_POS_STALE_S;
#if M17L_RC23_GWS1
        /* the Gateway's typed-in position: no fix time exists (the age stays unknown on the screen), it does not move */
        if (r->d1.fix == M17L_D1_FIX_OTHER && r->d1.age_s == M17L_D1_UNKNOWN)
            o->d1_stale = o->d1_rx_age_s > M17L_RTEL_FIXED_STALE_S;
#endif
    }
    if (r->have_dt1) {
        o->have_dt1 = true;
        o->dt1 = r->dt1;
        o->dt1_rx_age_s = (now_ms - r->dt1_rx_ms) / 1000u;
        o->dt1_stale = o->dt1_rx_age_s > M17L_RTEL_DT1_STALE_S;
        o->rssi_ours = r->dt1.rssi_kind != M17L_DT1_RSSI_NONE && own != 0u && r->dt1.rssi_tag == m17l_dt1_tag(own);
    }
#if M17L_RC23_GWS1
    o->gws1_rx_age_s = M17L_RTEL_UNKNOWN;
    if (r->have_gws1) {
        o->have_gws1 = true;
        o->gws1 = r->gws1;
        o->gws1_rx_age_s = (now_ms - r->gws1_rx_ms) / 1000u;
        o->gws1_restarted = r->gws1_restarted;
    }
#endif
}
