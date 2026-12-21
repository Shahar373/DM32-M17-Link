/* SPDX-License-Identifier: MIT */
#include "m17l_d1.h"

#include <string.h>

#include "m17l_bits.h"

#define LAT_DEN 900000000LL          /* 90 degrees in 1e-7 */
#define LON_DEN 1800000000LL         /* 180 degrees in 1e-7 */
#define Q24 (1LL << 24)
#define Q25 (1LL << 25)

int64_t m17l_d1_rdiv(int64_t n, int64_t d)
{
    int64_t q = n / d, r = n % d;
    if (r < 0) { q -= 1; r += d; }   /* floor division */
    if (2 * r > d || (2 * r == d && (q & 1)))
        q += 1;
    return q;
}

/* 2^(n/2) m in cm, n = 0..13 (rounded down: only used for display) */
static const uint16_t ACC_CM[14] = {100, 141, 200, 282, 400, 565, 800, 1131, 1600, 2262, 3200, 4525, 6400, 9050};

uint8_t m17l_d1_acc_code(uint32_t acc_cm)
{
    if (acc_cm == M17L_D1_UNKNOWN)
        return M17L_D1_ACC_CODE_UNKNOWN;
    uint64_t a2 = (uint64_t)acc_cm * acc_cm;
    for (uint8_t n = 0; n < M17L_D1_ACC_WORSE; n++)
        if (a2 <= (10000ull << n))   /* acc <= 2^(n/2) m  <=>  acc_cm^2 <= 1e4 * 2^n: exact, no square root */
            return n;
    return M17L_D1_ACC_WORSE;
}

uint32_t m17l_d1_acc_bound_cm(uint8_t code)
{
    return code < M17L_D1_ACC_WORSE ? ACC_CM[code] : M17L_D1_UNKNOWN;
}

uint32_t m17l_d1_age_s(uint32_t now_ms, uint32_t fix_ms)
{
    uint32_t d = now_ms - fix_ms;    /* wraps correctly across the 49.7-day rollover */
    return d >= 0x80000000u ? M17L_D1_UNKNOWN : d / 1000u;
}

int m17l_d1_encode(const m17l_d1_t *in, uint8_t out[M17L_D1_LEN])
{
    if (in == NULL || out == NULL)
        return M17L_D1_E_ARG;
    if (in->fix > M17L_D1_FIX_OTHER)
        return M17L_D1_E_FIX;
    uint32_t lat = 0, lon = 0;
    if (in->fix == M17L_D1_FIX_NONE) {
        if (in->lat_e7 != 0 || in->lon_e7 != 0)
            return M17L_D1_E_FIX;
    } else {
        if (in->lat_e7 < -900000000 || in->lat_e7 > 900000000 || in->lon_e7 < -1800000000 || in->lon_e7 > 1800000000)
            return M17L_D1_E_RANGE;
        int64_t q = m17l_d1_rdiv((int64_t)in->lat_e7 * Q24, LAT_DEN);
        if (q > Q24 - 1)
            q = Q24 - 1;                 /* +90 is sent as 2^24 - 1 (documented, not a silent clamp) */
        int64_t r = m17l_d1_rdiv((int64_t)in->lon_e7 * Q25, LON_DEN);
        if (r >= Q25)
            r = -Q25;                    /* +180 is the same meridian as -180 */
        lat = (uint32_t)q & 0x1FFFFFFu;
        lon = (uint32_t)r & 0x3FFFFFFu;
    }
    uint32_t age = in->age_s == M17L_D1_UNKNOWN ? 63u : in->age_s > 62u ? 62u : in->age_s;
    uint32_t alt = 0xFFFu;
    if (in->alt_m != M17L_D1_ALT_UNKNOWN) {
        int64_t a = m17l_d1_rdiv((int64_t)in->alt_m + 500, 2);
        if (a < 0 || a >= 0xFFF)
            return M17L_D1_E_RANGE;
        alt = (uint32_t)a;
    }
    uint32_t spd = 0xFFu;
    if (in->speed_cmps != M17L_D1_UNKNOWN) {
        int64_t s = m17l_d1_rdiv(in->speed_cmps, 50);
        if (s >= 0xFF)
            return M17L_D1_E_RANGE;
        spd = (uint32_t)s;
    }
    uint32_t crs = 0x7Fu;
    if (in->course_cdeg != M17L_D1_UNKNOWN) {
        if (in->course_cdeg > 36000u)
            return M17L_D1_E_RANGE;
        crs = (uint32_t)(m17l_d1_rdiv(in->course_cdeg, 500) % 72);
    }
    m17l_bits_t w;
    m17l_bits_init(&w, out, M17L_D1_LEN);
    m17l_bits_put(&w, M17L_D1_VERSION, 2);
    m17l_bits_put(&w, in->fix, 2);
    m17l_bits_put(&w, lat, 25);
    m17l_bits_put(&w, lon, 26);
    m17l_bits_put(&w, age, 6);
    m17l_bits_put(&w, alt, 12);
    m17l_bits_put(&w, spd, 8);
    m17l_bits_put(&w, crs, 7);
    m17l_bits_put(&w, m17l_d1_acc_code(in->acc_cm), 4);
    m17l_bits_put(&w, 0, 4);
    return M17L_D1_OK;
}

static int32_t sext(uint32_t v, unsigned w)
{
    return (v >> (w - 1)) ? (int32_t)(v | ~((1u << w) - 1u)) : (int32_t)v;
}

int m17l_d1_decode(const uint8_t *body, uint32_t n, m17l_d1_rx_t *out)
{
    if (body == NULL || out == NULL)
        return M17L_D1_E_ARG;
    if (n != M17L_D1_LEN)
        return M17L_D1_E_LEN;
    m17l_bitr_t r;
    m17l_bitr_init(&r, body, M17L_D1_LEN);
    uint32_t ver = m17l_bits_get(&r, 2), fix = m17l_bits_get(&r, 2), lat = m17l_bits_get(&r, 25),
             lon = m17l_bits_get(&r, 26), age = m17l_bits_get(&r, 6), alt = m17l_bits_get(&r, 12),
             spd = m17l_bits_get(&r, 8), crs = m17l_bits_get(&r, 7), acc = m17l_bits_get(&r, 4);
    if (ver != M17L_D1_VERSION)
        return M17L_D1_E_VERSION;
    if (fix == M17L_D1_FIX_NONE && (lat != 0 || lon != 0))
        return M17L_D1_E_FIX;
    if (crs > 71u && crs < 0x7Fu)
        return M17L_D1_E_COURSE;
    m17l_d1_rx_t o;
    memset(&o, 0, sizeof o);
    o.fix = (uint8_t)fix;
    if (fix != M17L_D1_FIX_NONE) {
        o.lat_e7 = (int32_t)m17l_d1_rdiv((int64_t)sext(lat, 25) * LAT_DEN, Q24);
        o.lon_e7 = (int32_t)m17l_d1_rdiv((int64_t)sext(lon, 26) * LON_DEN, Q25);
    }
    o.age_s = age == 63u ? M17L_D1_UNKNOWN : age;
    o.alt_m = alt == 0xFFFu ? M17L_D1_ALT_UNKNOWN : (int32_t)(2u * alt) - 500;
    o.speed_cmps = spd == 0xFFu ? M17L_D1_UNKNOWN : spd * 50u;
    o.course_cdeg = crs == 0x7Fu ? M17L_D1_UNKNOWN : crs * 500u;
    o.acc_code = (uint8_t)acc;
    *out = o;
    return M17L_D1_OK;
}
