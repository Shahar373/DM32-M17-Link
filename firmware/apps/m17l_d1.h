/* SPDX-License-Identifier: MIT */
/*
 * Location v2 "D1": a 12-byte VD LOCATION body (RC2.3 Phase A, EXPERIMENTAL, not on air).
 *
 * A portable encoder/decoder only: no radio, no clock, no allocation, no floating point. Nothing calls it from a
 * transmit or receive path yet; the legacy v1 body (11 bytes, m17l_vd.c) is unchanged and stays the default. The bit
 * layout is the contract of docs/rc2-2/RC23_FIRMWARE_HANDOFF.md and the Python reference codec
 * m17link/telemetry/locv2d.py (PR #66); the golden vectors in tests/unit/test_m17l_d1_dt1.c are shared with it.
 *
 * 96 bits, most significant first:
 *   version 2 (0) | fix 2 | lat 25 | lon 26 | age 6 | alt 12 | speed 8 | course 7 | acc 4 | reserved 4 (0, ignored)
 *
 * Units on the C side are integers: degrees x 1e7, metres, cm/s, centidegrees, centimetres. Quantization rounds half
 * to even, exactly as the Python reference does, so both produce the same bytes.
 */
#ifndef M17L_D1_H
#define M17L_D1_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Experimental build flag for a future integration (Phase B). Nothing in the firmware tests it yet. */
#ifndef M17L_D1
#define M17L_D1 0
#endif

#define M17L_D1_LEN 12u
#define M17L_D1_VERSION 0u

typedef enum {
    M17L_D1_FIX_NONE = 0,     /* no fix: coordinates must be 0 and are not reported */
    M17L_D1_FIX_GNSS = 1,     /* a GNSS fix, 2D or dimension not reported */
    M17L_D1_FIX_3D = 2,       /* a GNSS 3D fix */
    M17L_D1_FIX_OTHER = 3,    /* a position not from the radio's GNSS (typed in / fixed): not a valid fix */
} m17l_d1_fix_t;

#define M17L_D1_UNKNOWN 0xFFFFFFFFu   /* age_s, speed_cmps, course_cdeg, acc_cm: no measurement */
#define M17L_D1_ALT_UNKNOWN INT32_MIN
#define M17L_D1_AGE_OLDER 62u          /* decoded age: 62 s or older */
#define M17L_D1_ACC_WORSE 14u          /* decoded accuracy code: worse than 90.5 m */
#define M17L_D1_ACC_CODE_UNKNOWN 15u

typedef struct {
    uint8_t fix;              /* m17l_d1_fix_t */
    int32_t lat_e7, lon_e7;   /* degrees x 1e7; both 0 with FIX_NONE */
    uint32_t age_s;           /* fix age when the body is built, or M17L_D1_UNKNOWN */
    int32_t alt_m;            /* metres, or M17L_D1_ALT_UNKNOWN */
    uint32_t speed_cmps;      /* cm/s, or M17L_D1_UNKNOWN */
    uint32_t course_cdeg;     /* centidegrees 0..36000, or M17L_D1_UNKNOWN */
    uint32_t acc_cm;          /* estimated horizontal error, or M17L_D1_UNKNOWN (encoding only) */
} m17l_d1_t;

typedef struct {              /* what a D1 body says (decoded) */
    uint8_t fix;
    int32_t lat_e7, lon_e7;   /* nearest 1e-7 degree of the 0.6 m grid; 0 with FIX_NONE */
    uint32_t age_s;           /* M17L_D1_UNKNOWN; 62 means "62 s or older" */
    int32_t alt_m;            /* M17L_D1_ALT_UNKNOWN */
    uint32_t speed_cmps;      /* multiples of 50, or M17L_D1_UNKNOWN */
    uint32_t course_cdeg;     /* multiples of 500, or M17L_D1_UNKNOWN */
    uint8_t acc_code;         /* 0-13: error <= 2^(n/2) m, 14 worse, 15 unknown */
} m17l_d1_rx_t;

enum {
    M17L_D1_OK = 0,
    M17L_D1_E_ARG = -1,       /* NULL pointer */
    M17L_D1_E_LEN = -2,       /* not 12 bytes */
    M17L_D1_E_VERSION = -3,
    M17L_D1_E_FIX = -4,       /* fix code, or coordinates with FIX_NONE */
    M17L_D1_E_RANGE = -5,     /* a value outside its field (encoder: never clamped silently) */
    M17L_D1_E_COURSE = -6,    /* decoder: course code 72-126 */
};

int m17l_d1_encode(const m17l_d1_t *in, uint8_t out[M17L_D1_LEN]);
int m17l_d1_decode(const uint8_t *body, uint32_t n, m17l_d1_rx_t *out);

/* Accuracy code of an error estimate (the smallest n with acc <= 2^(n/2) m), and the bound of a code in cm (n <= 13). */
uint8_t m17l_d1_acc_code(uint32_t acc_cm);
uint32_t m17l_d1_acc_bound_cm(uint8_t code);

/* Fix age in whole seconds on a wrapping millisecond clock; M17L_D1_UNKNOWN when fix_ms lies in the future. */
uint32_t m17l_d1_age_s(uint32_t now_ms, uint32_t fix_ms);

/* Round n/d half to even (d > 0): the quantizer shared with DT1 so both match the Python reference. */
int64_t m17l_d1_rdiv(int64_t n, int64_t d);

#ifdef __cplusplus
}
#endif

#endif
