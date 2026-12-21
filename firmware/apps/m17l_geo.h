/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/*
 * Distance and bearing between two positions, integer arithmetic only (no floating point, no library calls).
 *
 * Method: equirectangular projection at the mean latitude on a sphere of radius 6,371,008.8 m (1 degree of arc =
 * 111,195 m), the longitude difference taken the short way round (it wraps at +-180 degrees). Bearing: the initial
 * direction from the first position to the second, in whole degrees from TRUE north, clockwise (0..359). It is not a
 * compass reading: the radio has no magnetic sensor and does not know which way it is pointing.
 *
 * Accuracy (host-tested against the haversine formula): within 0.5 % (+2 m) and 1.5 degrees of the initial great-circle bearing up to M17L_GEO_RANGE_MAX_M away from
 * the poles (|latitude| <= 80 degrees). Beyond that range, or with either position closer than 10 degrees to a pole,
 * m17l_geo_range() refuses (false) rather than give a misleading figure.
 */
#ifndef M17L_GEO_H
#define M17L_GEO_H
#include <stdbool.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

#define M17L_GEO_RANGE_MAX_M 500000u        /* 500 km */
#define M17L_GEO_LAT_MAX_E7 800000000       /* 80 degrees */

/* lat/lon in 1e-7 degrees. True with *meters and *bearing_deg set; false (both untouched) when a coordinate is out of
 * range, a position is within 10 degrees of a pole, or the distance exceeds M17L_GEO_RANGE_MAX_M (*meters is then set
 * to a value above the limit if it could be computed, so a caller can say "more than 500 km") */
bool m17l_geo_range(int32_t lat1_e7, int32_t lon1_e7, int32_t lat2_e7, int32_t lon2_e7, uint32_t *meters,
                    uint16_t *bearing_deg);

/* The longitude difference lon2 - lon1 the short way round, in 1e-7 degrees (-1,800,000,000 .. 1,800,000,000) */
int64_t m17l_geo_dlon_e7(int32_t lon1_e7, int32_t lon2_e7);

#ifdef __cplusplus
}
#endif
#endif
