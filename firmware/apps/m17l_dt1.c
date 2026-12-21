/* SPDX-License-Identifier: MIT */
#include "m17l_dt1.h"

#include <string.h>

#include "m17l_bits.h"
#include "m17l_d1.h"

uint16_t m17l_dt1_tag(uint64_t addr)
{
    uint16_t crc = 0xFFFFu;
    for (int i = 5; i >= 0; i--) {
        crc ^= (uint16_t)((uint8_t)(addr >> (8 * i)) << 8);
        for (int b = 0; b < 8; b++)
            crc = (uint16_t)((crc & 0x8000u) ? ((uint32_t)crc << 1) ^ 0x1021u : (uint32_t)crc << 1);
    }
    return crc;
}

void m17l_dt1_battery(m17l_dt1_t *t, uint32_t mv, uint8_t pct)
{
    t->bat_mv = mv != 0 ? mv : M17L_DT1_UNKNOWN;
    t->bat_pct = pct >= 1 && pct <= 100 ? pct : M17L_DT1_U8_UNKNOWN;
    t->charging = M17L_DT1_CHG_UNKNOWN;
}

int m17l_dt1_encode(const m17l_dt1_t *in, uint8_t out[M17L_DT1_LEN])
{
    if (in == NULL || out == NULL)
        return M17L_DT1_E_ARG;
    if (in->role > M17L_DT1_ROLE_OTHER || in->charging == 2u || in->charging > 3u || in->gps > 3u)
        return M17L_DT1_E_RANGE;
    uint32_t mv = 0xFFFu;
    if (in->bat_mv != M17L_DT1_UNKNOWN) {
        int64_t q = m17l_d1_rdiv(in->bat_mv, 10);
        if (q >= 0xFFF)
            return M17L_DT1_E_RANGE;
        mv = (uint32_t)q;
    }
    if (in->bat_pct != M17L_DT1_U8_UNKNOWN && in->bat_pct > 100u)
        return M17L_DT1_E_RANGE;
    if (in->sats != M17L_DT1_U8_UNKNOWN && in->sats > 30u)
        return M17L_DT1_E_RANGE;
    uint32_t rssi = 0xFFu, age = 0xFFu, tag = 0;
    if (in->rssi_kind == M17L_DT1_RSSI_NONE) {
        if (in->rssi_dbm != M17L_DT1_RSSI_UNKNOWN || in->rssi_age_s != M17L_DT1_UNKNOWN || in->rssi_tag != 0)
            return M17L_DT1_E_RSSI;
    } else if (in->rssi_kind == M17L_DT1_RSSI_LAST || in->rssi_kind == M17L_DT1_RSSI_AVG) {
        if (in->rssi_dbm == M17L_DT1_RSSI_UNKNOWN || in->rssi_tag == 0)
            return M17L_DT1_E_RSSI;
        if (in->rssi_dbm < -254 || in->rssi_dbm > 0)
            return M17L_DT1_E_RANGE;
        rssi = (uint32_t)(-in->rssi_dbm);
        tag = in->rssi_tag;
        if (in->rssi_age_s != M17L_DT1_UNKNOWN)
            age = in->rssi_age_s / 4u > 254u ? 254u : in->rssi_age_s / 4u;
    } else {
        return M17L_DT1_E_RANGE;
    }
    if (in->caps & ~M17L_DT1_CAPS_KNOWN)
        return M17L_DT1_E_CAPS;
    if (in->tx_power > M17L_DT1_PWR_HIGH && in->tx_power != M17L_DT1_PWR_UNKNOWN)
        return M17L_DT1_E_RANGE;
    uint32_t up = in->uptime_s == M17L_DT1_UNKNOWN ? 1023u : in->uptime_s / 120u > 1022u ? 1022u : in->uptime_s / 120u;
    m17l_bits_t w;
    m17l_bits_init(&w, out, M17L_DT1_LEN);
    m17l_bits_put(&w, 0, 2);
    m17l_bits_put(&w, in->role, 2);
    m17l_bits_put(&w, mv, 12);
    m17l_bits_put(&w, in->bat_pct == M17L_DT1_U8_UNKNOWN ? 127u : in->bat_pct, 7);
    m17l_bits_put(&w, in->charging, 2);
    m17l_bits_put(&w, in->gps, 2);
    m17l_bits_put(&w, in->sats == M17L_DT1_U8_UNKNOWN ? 31u : in->sats, 5);
    m17l_bits_put(&w, rssi, 8);
    m17l_bits_put(&w, in->rssi_kind, 2);
    m17l_bits_put(&w, age, 8);
    m17l_bits_put(&w, tag, 16);
    m17l_bits_put(&w, in->caps, 16);
    m17l_bits_put(&w, in->tx_power, 3);
    m17l_bits_put(&w, up, 10);
    m17l_bits_put(&w, 0, 1);
    return M17L_DT1_OK;
}

int m17l_dt1_decode(const uint8_t *body, uint32_t n, m17l_dt1_t *out)
{
    if (body == NULL || out == NULL)
        return M17L_DT1_E_ARG;
    if (n != M17L_DT1_LEN)
        return M17L_DT1_E_LEN;
    m17l_bitr_t r;
    m17l_bitr_init(&r, body, M17L_DT1_LEN);
    uint32_t ver = m17l_bits_get(&r, 2), role = m17l_bits_get(&r, 2), mv = m17l_bits_get(&r, 12),
             pct = m17l_bits_get(&r, 7), chg = m17l_bits_get(&r, 2), gps = m17l_bits_get(&r, 2),
             sats = m17l_bits_get(&r, 5), rssi = m17l_bits_get(&r, 8), kind = m17l_bits_get(&r, 2),
             age = m17l_bits_get(&r, 8), tag = m17l_bits_get(&r, 16), caps = m17l_bits_get(&r, 16),
             pwr = m17l_bits_get(&r, 3), up = m17l_bits_get(&r, 10);
    if (ver != 0u)
        return M17L_DT1_E_VERSION;
    if ((pct > 100u && pct != 127u) || chg == 2u || kind == 2u || (pwr > 2u && pwr != 7u))
        return M17L_DT1_E_RANGE;
    if (kind == M17L_DT1_RSSI_NONE ? (rssi != 0xFFu || age != 0xFFu || tag != 0u) : (rssi == 0xFFu || tag == 0u))
        return M17L_DT1_E_RSSI;
    m17l_dt1_t o;
    memset(&o, 0, sizeof o);
    o.role = (uint8_t)role;
    o.bat_mv = mv == 0xFFFu ? M17L_DT1_UNKNOWN : mv * 10u;
    o.bat_pct = pct == 127u ? M17L_DT1_U8_UNKNOWN : (uint8_t)pct;
    o.charging = (uint8_t)chg;
    o.gps = (uint8_t)gps;
    o.sats = sats == 31u ? M17L_DT1_U8_UNKNOWN : (uint8_t)sats;
    o.rssi_kind = (uint8_t)kind;
    o.rssi_dbm = kind == M17L_DT1_RSSI_NONE ? M17L_DT1_RSSI_UNKNOWN : (int16_t)(-(int32_t)rssi);
    o.rssi_age_s = age == 0xFFu ? M17L_DT1_UNKNOWN : age * 4u;
    o.rssi_tag = (uint16_t)tag;
    o.caps = (uint16_t)(caps & M17L_DT1_CAPS_KNOWN);
    o.tx_power = (uint8_t)pwr;
    o.uptime_s = up == 1023u ? M17L_DT1_UNKNOWN : up * 120u;
    *out = o;
    return M17L_DT1_OK;
}
