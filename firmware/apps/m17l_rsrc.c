/* SPDX-License-Identifier: MIT */
#include "m17l_rsrc.h"

#include <string.h>

#define D1_ALT_MIN (-500)
#define D1_ALT_MAX (-500 + 2 * 4094)    /* 12 bits of 2 m, 4095 = unknown */
#define D1_SPEED_MAX_CMPS 12724u        /* rounds to code 254 (255 = unknown) */

uint32_t m17l_rsrc_kmh_to_cmps(uint16_t kmh)
{
    if (kmh == M17L_RSRC_U16_NONE)
        return M17L_D1_UNKNOWN;
    return ((uint32_t)kmh * 250u + 4u) / 9u;      /* 1 km/h = 250/9 cm/s, nearest */
}

static bool own_fix(const m17l_rsrc_pos_t *p)
{
    return p->have && p->receiver;
}

void m17l_rsrc_d1(const m17l_rsrc_pos_t *p, uint32_t now_ms, m17l_d1_t *o)
{
    memset(o, 0, sizeof *o);
    o->age_s = o->speed_cmps = o->course_cdeg = o->acc_cm = M17L_D1_UNKNOWN;
    o->alt_m = M17L_D1_ALT_UNKNOWN;
    o->fix = M17L_D1_FIX_NONE;
    if (!own_fix(p))
        return;                          /* typed-in and host positions are never reported as a fix */
    o->fix = p->gsa_mode == 3u ? M17L_D1_FIX_3D : M17L_D1_FIX_GNSS;
    o->lat_e7 = p->lat_e7;
    o->lon_e7 = p->lon_e7;
    o->age_s = m17l_d1_age_s(now_ms, p->fix_ms);
    if (p->alt_m != M17L_RSRC_ALT_NONE && p->alt_m >= D1_ALT_MIN && p->alt_m <= D1_ALT_MAX)
        o->alt_m = p->alt_m;             /* outside the field: unknown, never clamped */
    uint32_t s = m17l_rsrc_kmh_to_cmps(p->speed_kmh);
    o->speed_cmps = s != M17L_D1_UNKNOWN && s <= D1_SPEED_MAX_CMPS ? s : M17L_D1_UNKNOWN;
    if (p->course_deg < 360u)
        o->course_cdeg = (uint32_t)p->course_deg * 100u;
#if M17L_RSRC_ACC_FROM_HDOP
    if (p->gps_on && p->hdop10 != 0u && p->hdop10 != M17L_RSRC_U16_NONE)
        o->acc_cm = (uint32_t)p->hdop10 * 50u;    /* 5 m per HDOP unit (the POSREP filter's model) */
#endif
}

uint8_t m17l_rsrc_bat_level(uint8_t pct)
{
    if (pct == 0u || pct > 100u)
        return M17L_BAT_OK;              /* not known: the policy does not guess a low battery */
    return pct <= M17L_RSRC_BAT_CRIT_PCT ? M17L_BAT_CRITICAL : pct <= M17L_RSRC_BAT_LOW_PCT ? M17L_BAT_LOW : M17L_BAT_OK;
}

void m17l_rsrc_rpol_in(const m17l_rsrc_pos_t *p, const m17l_rsrc_dev_t *d, uint32_t now_ms, bool busy,
                       m17l_rpol_in_t *o)
{
    memset(o, 0, sizeof *o);
    o->now_ms = now_ms;
    o->fix = own_fix(p);
    o->fix_ms = p->fix_ms;
    o->speed_cmps = o->fix ? m17l_rsrc_kmh_to_cmps(p->speed_kmh) : M17L_RPOL_UNKNOWN;
    o->course_cdeg = o->fix && p->course_deg < 360u ? (uint32_t)p->course_deg * 100u : M17L_RPOL_UNKNOWN;
    o->battery = m17l_rsrc_bat_level(d->bat_pct);
    o->busy = busy;
}

/* The configured level, as a class. Only a board with the five-level table of M17Link's radio (power_levels.h:
 * 0.5 W, 1 W, 2.5 W, 5 W, 8-9 W) is classified: <= 1 W low, 2.5 W medium, >= 5 W high. Any other table: unknown */
uint8_t m17l_rsrc_tx_power(uint8_t idx, uint8_t count)
{
    static const uint8_t five[5] = { M17L_DT1_PWR_LOW, M17L_DT1_PWR_LOW, M17L_DT1_PWR_MEDIUM, M17L_DT1_PWR_HIGH,
                                     M17L_DT1_PWR_HIGH };
    return count == 5u && idx < 5u ? five[idx] : M17L_DT1_PWR_UNKNOWN;
}

uint32_t m17l_rsrc_uptime_s(m17l_rsrc_up_t *u, uint32_t now_ms)
{
    if (u->started && now_ms < u->last_ms)
        u->wraps++;
    u->started = true;
    u->last_ms = now_ms;
    uint64_t ms = ((uint64_t)u->wraps << 32) | now_ms;
    uint64_t s = ms / 1000u;
    return s >= 0xFFFFFFFFull ? 0xFFFFFFFEu : (uint32_t)s;
}

void m17l_rsrc_dt1(const m17l_rsrc_pos_t *p, const m17l_rsrc_dev_t *d, uint8_t role, uint16_t caps,
                   uint32_t uptime_s, uint32_t now_ms, m17l_dt1_t *o)
{
    memset(o, 0, sizeof *o);
    o->role = role;
    /* 0 = not known; over the field's 40.94 V: unknown, never clamped; charging UNKNOWN (no source on the radio) */
    m17l_dt1_battery(o, d->bat_mv <= M17L_RSRC_BAT_MV_MAX ? d->bat_mv : 0u, d->bat_pct);
    o->charging = M17L_DT1_CHG_UNKNOWN;
    o->gps = !p->gps_on ? M17L_DT1_GPS_UNKNOWN
             : !own_fix(p) ? M17L_DT1_GPS_NO_FIX
             : p->gsa_mode == 3u ? M17L_DT1_GPS_3D : M17L_DT1_GPS_FIX;
    /* 0 is what the receiver shows before its first GGA; over 30 does not fit the field: both unknown, never clamped */
    o->sats = p->gps_on && p->sats != 0u && p->sats <= 30u ? p->sats : M17L_DT1_U8_UNKNOWN;
    o->rssi_kind = M17L_DT1_RSSI_NONE;
    o->rssi_dbm = M17L_DT1_RSSI_UNKNOWN;
    o->rssi_age_s = M17L_DT1_UNKNOWN;
    o->rssi_tag = 0;
    if (d->peer != 0u && d->lq_have && d->rssi_last != M17L_RSRC_RSSI_NONE && d->rssi_last <= 0 &&
        d->rssi_last >= -254) {
        uint16_t tag = m17l_dt1_tag(d->peer);
        uint32_t age = now_ms - d->heard_ms;
        if (tag != 0u && age < 0x80000000u) {     /* a tag of 0 cannot be sent; a future time is not an age */
            o->rssi_kind = M17L_DT1_RSSI_LAST;
            o->rssi_dbm = d->rssi_last;
            o->rssi_age_s = age / 1000u;
            o->rssi_tag = tag;
        }
    }
    o->caps = (uint16_t)(caps & M17L_DT1_CAPS_KNOWN);
    o->tx_power = m17l_rsrc_tx_power(d->power_idx, d->power_count);
    o->uptime_s = uptime_s;
}
