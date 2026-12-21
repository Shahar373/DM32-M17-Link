/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* Distance and bearing, integers only (m17l_geo.h) */
#include "m17l_geo.h"

#include <stddef.h>

#define DEG_E7 10000000ll
#define M_PER_DEG 111195ll                  /* 2 pi 6371008.8 m / 360 */

/* cos(k degrees) in Q15, k = 0..90 */
static const uint16_t cos_q15[91] = {
    32768, 32763, 32748, 32723, 32688, 32643, 32588, 32524, 32449, 32365, 32270, 32166, 32052, 31928, 31795, 31651,
    31499, 31336, 31164, 30983, 30792, 30592, 30382, 30163, 29935, 29698, 29452, 29197, 28932, 28660, 28378, 28088,
    27789, 27482, 27166, 26842, 26510, 26170, 25822, 25466, 25102, 24730, 24351, 23965, 23571, 23170, 22763, 22348,
    21926, 21498, 21063, 20622, 20174, 19720, 19261, 18795, 18324, 17847, 17364, 16877, 16384, 15886, 15384, 14876,
    14365, 13848, 13328, 12803, 12275, 11743, 11207, 10668, 10126, 9580, 9032, 8481, 7927, 7371, 6813, 6252,
    5690, 5126, 4560, 3993, 3425, 2856, 2286, 1715, 1144, 572, 0,
};

/* tan(k degrees) in Q16, k = 0..45 */
static const uint32_t tan_q16[46] = {
    0, 1144, 2289, 3435, 4583, 5734, 6888, 8047, 9210, 10380, 11556, 12739, 13930, 15130, 16340, 17560,
    18792, 20036, 21294, 22566, 23853, 25157, 26478, 27818, 29179, 30560, 31964, 33392, 34846, 36327, 37837, 39378,
    40951, 42560, 44205, 45889, 47615, 49385, 51202, 53070, 54991, 56970, 59009, 61113, 63287, 65536,
};

int64_t m17l_geo_dlon_e7(int32_t lon1_e7, int32_t lon2_e7)
{
    int64_t d = (int64_t)lon2_e7 - lon1_e7;
    if (d > 180 * DEG_E7)
        d -= 360 * DEG_E7;
    else if (d < -180 * DEG_E7)
        d += 360 * DEG_E7;
    return d;
}

static uint32_t cos_e7(int64_t lat_e7)            /* |lat| <= 90 degrees; Q15 */
{
    uint64_t a = (uint64_t)(lat_e7 < 0 ? -lat_e7 : lat_e7);
    uint32_t k = (uint32_t)(a / DEG_E7);
    uint32_t f = (uint32_t)(a % DEG_E7);            /* fraction of the degree, 1e-7 */
    if (k >= 90u)
        return 0;
    uint32_t c0 = cos_q15[k], c1 = cos_q15[k + 1u];
    return c0 - (uint32_t)(((uint64_t)(c0 - c1) * f + DEG_E7 / 2) / DEG_E7);
}

static uint64_t isqrt64(uint64_t v)
{
    uint64_t r = 0, bit = 1ull << 62;
    while (bit > v)
        bit >>= 2;
    while (bit != 0) {
        if (v >= r + bit) {
            v -= r + bit;
            r = (r >> 1) + bit;
        } else {
            r >>= 1;
        }
        bit >>= 2;
    }
    return r;
}

/* The angle 0..45 whose tangent is nearest to num / den (num <= den, den > 0) */
static uint32_t atan_oct(uint64_t num, uint64_t den)
{
    uint64_t t = (num << 16) / den;             /* Q16, <= 65536 */
    uint32_t k = 0;
    while (k < 45u && tan_q16[k + 1u] <= t)
        k++;
    if (k < 45u && t - tan_q16[k] > tan_q16[k + 1u] - t)
        k++;
    return k;
}

bool m17l_geo_range(int32_t lat1_e7, int32_t lon1_e7, int32_t lat2_e7, int32_t lon2_e7, uint32_t *meters,
                    uint16_t *bearing_deg)
{
    if (meters == NULL || bearing_deg == NULL)
        return false;
    if (lat1_e7 > M17L_GEO_LAT_MAX_E7 || lat1_e7 < -M17L_GEO_LAT_MAX_E7 || lat2_e7 > M17L_GEO_LAT_MAX_E7 ||
        lat2_e7 < -M17L_GEO_LAT_MAX_E7 || lon1_e7 > 180 * DEG_E7 || lon1_e7 < -180 * DEG_E7 ||
        lon2_e7 > 180 * DEG_E7 || lon2_e7 < -180 * DEG_E7)
        return false;
    int64_t dlat = (int64_t)lat2_e7 - lat1_e7;
    int64_t dlon = m17l_geo_dlon_e7(lon1_e7, lon2_e7);
    uint32_t c = cos_e7(((int64_t)lat1_e7 + lat2_e7) / 2);
    /* decimetres: |dlat| <= 1.6e9 and |dlon| <= 1.8e9 keep every product inside 63 bits */
    int64_t y = dlat * M_PER_DEG / 1000000;
    int64_t x = (dlon * M_PER_DEG / 1000) * (int64_t)c / 32768 / 1000;
    uint64_t ax = (uint64_t)(x < 0 ? -x : x), ay = (uint64_t)(y < 0 ? -y : y);
    uint64_t dm = isqrt64(ax * ax + ay * ay);
    uint64_t m = (dm + 5u) / 10u;
    if (m > M17L_GEO_RANGE_MAX_M) {
        *meters = m > 0xFFFFFFFFull ? 0xFFFFFFFFu : (uint32_t)m;
        return false;
    }
    uint32_t a;                                /* from north (y) toward east (x), first quadrant */
    if (ax == 0 && ay == 0)
        a = 0;
    else if (ax <= ay)
        a = atan_oct(ax, ay);
    else
        a = 90u - atan_oct(ay, ax);
    uint32_t b;
    if (x >= 0 && y >= 0)
        b = a;
    else if (x >= 0)
        b = 180u - a;
    else if (y < 0)
        b = 180u + a;
    else
        b = 360u - a;
    /* That is the direction at the mean latitude. The initial great-circle bearing differs by the meridians'
     * convergence, dlon / 2 x sin(mean latitude) (sin(lat) = cos(90 - lat)); rounded to whole degrees */
    int64_t mid = ((int64_t)lat1_e7 + lat2_e7) / 2;
    int64_t s = (int64_t)cos_e7(90 * DEG_E7 - (mid < 0 ? -mid : mid));
    int64_t conv = dlon * s / 32768 / 2;              /* 1e-7 degree, the sign of dlon */
    if (mid < 0)
        conv = -conv;
    int64_t deg = (int64_t)b * DEG_E7 - conv;
    int32_t r = (int32_t)((deg >= 0 ? deg + DEG_E7 / 2 : deg - DEG_E7 / 2) / DEG_E7);
    r %= 360;
    if (r < 0)
        r += 360;
    *meters = (uint32_t)m;
    *bearing_deg = (uint16_t)r;
    return true;
}
