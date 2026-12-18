/* SPDX-License-Identifier: MIT */
#include "m17l_posrep.h"

#include <string.h>

/* cos(degrees) for 0..90, Q15 */
static const uint16_t COS_Q15[91] = {
    32767, 32762, 32747, 32722, 32687, 32642, 32587, 32523, 32448, 32364, 32269, 32165, 32051,
    31927, 31794, 31650, 31498, 31335, 31163, 30982, 30791, 30591, 30381, 30162, 29934, 29697,
    29451, 29196, 28932, 28659, 28377, 28087, 27788, 27481, 27165, 26841, 26509, 26169, 25821,
    25465, 25101, 24730, 24351, 23964, 23571, 23170, 22762, 22347, 21925, 21497, 21062, 20621,
    20173, 19720, 19260, 18794, 18323, 17846, 17364, 16876, 16384, 15886, 15383, 14876, 14364,
    13848, 13328, 12803, 12275, 11743, 11207, 10668, 10126, 9580, 9032, 8481, 7927, 7371,
    6813, 6252, 5690, 5126, 4560, 3993, 3425, 2856, 2286, 1715, 1144, 572, 0,
};

#define E7 10000000L
#define M_PER_E7_NUM 1113195LL      /* meters per 1e-7 degree of latitude x 1e8 */
#define M_PER_E7_DEN 100000000LL

static uint32_t cos_q15(int32_t lat_e7)
{
    int64_t a = lat_e7 < 0 ? -(int64_t)lat_e7 : lat_e7;
    if (a >= 90LL * E7) return 0;
    uint32_t d = (uint32_t)(a / E7), f = (uint32_t)(a % E7);
    uint32_t c0 = COS_Q15[d], c1 = COS_Q15[d + 1];
    return c0 - (uint32_t)(((uint64_t)(c0 - c1) * f) / (uint64_t)E7);
}

static uint64_t isqrt64(uint64_t v)
{
    uint64_t r = 0, bit = 1ULL << 62;
    while (bit > v) bit >>= 2;
    while (bit) {
        if (v >= r + bit) { v -= r + bit; r = (r >> 1) + bit; }
        else r >>= 1;
        bit >>= 2;
    }
    return r;
}

uint32_t m17l_posrep_distance_m(int32_t lat1_e7, int32_t lon1_e7, int32_t lat2_e7, int32_t lon2_e7)
{
    int64_t dlat = (int64_t)lat2_e7 - lat1_e7;
    int64_t dlon = (int64_t)lon2_e7 - lon1_e7;
    if (dlat < 0) dlat = -dlat;
    if (dlon < 0) dlon = -dlon;
    if (dlon > 180LL * E7) dlon = 360LL * E7 - dlon;     /* across the antimeridian */
    int32_t mid = (int32_t)(((int64_t)lat1_e7 + lat2_e7) / 2);
    uint64_t dy = (uint64_t)(dlat * M_PER_E7_NUM / M_PER_E7_DEN);
    uint64_t dx = (uint64_t)(dlon * M_PER_E7_NUM / M_PER_E7_DEN) * cos_q15(mid) / 32767u;
    uint64_t d = isqrt64(dx * dx + dy * dy);
    return d > UINT32_MAX ? UINT32_MAX : (uint32_t)d;
}

void m17l_posrep_reset(m17l_posrep_t *r)
{
    memset(r, 0, sizeof *r);
}

static void bump(uint32_t *c) { if (*c != UINT32_MAX) (*c)++; }

/* A fix the rules can use at all: from the radio's receiver, not stale, accurate enough. Else why not */
static m17l_posrep_decision_t usable(m17l_posrep_t *r, const m17l_posrep_cfg_t *cfg, const m17l_posrep_fix_t *fix,
                                     uint32_t now_ms)
{
    if (fix == NULL || !fix->valid || !fix->from_receiver) { bump(&r->no_fix); return M17L_POSREP_NO_FIX; }
    if ((uint32_t)(now_ms - fix->fix_ms) > (uint32_t)cfg->stale_s * 1000u) { bump(&r->stale); return M17L_POSREP_STALE; }
    if (cfg->max_acc_m != 0u && fix->acc_m != M17L_POSREP_ACC_UNKNOWN && fix->acc_m > cfg->max_acc_m) {
        bump(&r->poor);
        return M17L_POSREP_POOR_ACCURACY;
    }
    return M17L_POSREP_WAIT;
}

m17l_posrep_decision_t m17l_posrep_check(m17l_posrep_t *r, const m17l_posrep_cfg_t *cfg, const m17l_posrep_fix_t *fix,
                                         bool enabled, bool tx_ok, m17l_posrep_bat_t battery, uint32_t now_ms)
{
    if (!enabled) return M17L_POSREP_DISABLED;
    m17l_posrep_decision_t u = usable(r, cfg, fix, now_ms);
    if (u != M17L_POSREP_WAIT) return u;
    if (battery >= M17L_POSREP_BAT_CRITICAL) { bump(&r->battery); return M17L_POSREP_BATTERY; }

    m17l_posrep_decision_t want;
    if (!r->have_last) {
        want = M17L_POSREP_SEND_FIRST;
    } else {
        uint32_t k = battery == M17L_POSREP_BAT_LOW ? 2u : 1u;
        uint32_t since = now_ms - r->last_ms;
        /* 0 turns a trigger off: movement-only or periodic-only reporting */
        uint32_t thr = cfg->move_m;
        if (thr != 0u && fix->acc_m != M17L_POSREP_ACC_UNKNOWN && 2u * (uint32_t)fix->acc_m > thr) thr = 2u * fix->acc_m;
        bool past = thr != 0u && m17l_posrep_distance_m(r->last_lat_e7, r->last_lon_e7, fix->lat_e7, fix->lon_e7) >= thr;
        if (past) { if (r->move_seen != UINT8_MAX) r->move_seen++; } else r->move_seen = 0;
        bool moved = past && r->move_seen >= (cfg->confirm_n != 0u ? cfg->confirm_n : 1u);
        uint32_t period = (uint32_t)cfg->max_interval_s * 1000u * k;
        if (cfg->still_mult > 1u && r->still_n >= (cfg->still_after != 0u ? cfg->still_after : 2u)) {
            uint32_t cap = M17L_POSREP_STILL_MAX_S * 1000u;
            uint64_t stretched = (uint64_t)period * cfg->still_mult;
            period = stretched > cap && period < cap ? cap : stretched > UINT32_MAX ? UINT32_MAX : (uint32_t)stretched;
        }
        bool due = cfg->max_interval_s != 0u && since >= period;
        if (!moved && !due) return M17L_POSREP_WAIT;
        if (since < (uint32_t)cfg->min_interval_s * 1000u * k) return M17L_POSREP_TOO_SOON;
        want = moved ? M17L_POSREP_SEND_MOVED : M17L_POSREP_SEND_PERIODIC;
    }
    if (!tx_ok) { bump(&r->blocked); return M17L_POSREP_TX_BLOCKED; }
    return want;
}

m17l_posrep_decision_t m17l_posrep_check_manual(m17l_posrep_t *r, const m17l_posrep_cfg_t *cfg,
                                                const m17l_posrep_fix_t *fix, bool tx_ok, uint32_t now_ms)
{
    m17l_posrep_decision_t u = usable(r, cfg, fix, now_ms);
    if (u != M17L_POSREP_WAIT) return u;
    if (r->have_last && (uint32_t)(now_ms - r->last_ms) < M17L_POSREP_MANUAL_MIN_MS) return M17L_POSREP_TOO_SOON;
    if (!tx_ok) { bump(&r->blocked); return M17L_POSREP_TX_BLOCKED; }
    return M17L_POSREP_SEND_MANUAL;
}

void m17l_posrep_sent(m17l_posrep_t *r, const m17l_posrep_fix_t *fix, uint32_t now_ms)
{
    bool still = r->have_last &&
                 m17l_posrep_distance_m(r->last_lat_e7, r->last_lon_e7, fix->lat_e7, fix->lon_e7) < M17L_POSREP_STILL_M;
    if (still) { if (r->still_n != UINT8_MAX) r->still_n++; } else r->still_n = 0;
    r->move_seen = 0;
    r->have_last = true;
    r->last_ms = now_ms;
    r->last_lat_e7 = fix->lat_e7;
    r->last_lon_e7 = fix->lon_e7;
    bump(&r->sent);
}
