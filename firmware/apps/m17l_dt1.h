/* SPDX-License-Identifier: MIT */
/*
 * Device telemetry "DT1": a 12-byte body for a proposed VD type 9 (RC2.3 Phase A, EXPERIMENTAL, not on air).
 *
 * A portable encoder/decoder only: no radio, no clock, no allocation, no floating point. VD type 9 is not added to
 * m17l_vd.h and today's body_ok() keeps refusing it. Contract: docs/rc2-2/RC23_FIRMWARE_HANDOFF.md and the Python
 * reference m17link/telemetry/devtel.py (PR #66). Every field has an "unknown" code: a caller that has no measurement
 * passes UNKNOWN, never a guess (charging and TX power in particular are UNKNOWN unless really known).
 *
 * 96 bits, most significant first:
 *   version 2 | role 2 | bat_mv 12 | bat_pct 7 | charging 2 | gps 2 | sats 5 | rssi 8 | rssi_kind 2 | rssi_age 8 |
 *   rssi_tag 16 | caps 16 | tx_power 3 | uptime 10 | reserved 1
 */
#ifndef M17L_DT1_H
#define M17L_DT1_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17L_DT1
#define M17L_DT1 0                  /* experimental build flag for Phase B; nothing tests it yet */
#endif

#define M17L_DT1_LEN 12u
#define M17L_DT1_VD_TYPE_PROPOSED 9u
#define M17L_DT1_UNKNOWN 0xFFFFFFFFu  /* bat_mv, rssi_age_s, uptime_s */
#define M17L_DT1_U8_UNKNOWN 0xFFu     /* bat_pct, sats */
#define M17L_DT1_RSSI_UNKNOWN INT16_MIN

typedef enum { M17L_DT1_ROLE_UNKNOWN = 0, M17L_DT1_ROLE_HANDHELD = 1, M17L_DT1_ROLE_GATEWAY = 2,
               M17L_DT1_ROLE_OTHER = 3 } m17l_dt1_role_t;
typedef enum { M17L_DT1_CHG_NO = 0, M17L_DT1_CHG_YES = 1, M17L_DT1_CHG_UNKNOWN = 3 } m17l_dt1_chg_t;
typedef enum { M17L_DT1_GPS_NO_FIX = 0, M17L_DT1_GPS_FIX = 1, M17L_DT1_GPS_3D = 2,
               M17L_DT1_GPS_UNKNOWN = 3 } m17l_dt1_gps_t;
typedef enum { M17L_DT1_RSSI_LAST = 0, M17L_DT1_RSSI_AVG = 1, M17L_DT1_RSSI_NONE = 3 } m17l_dt1_rssi_kind_t;
typedef enum { M17L_DT1_PWR_LOW = 0, M17L_DT1_PWR_MEDIUM = 1, M17L_DT1_PWR_HIGH = 2,
               M17L_DT1_PWR_UNKNOWN = 7 } m17l_dt1_pwr_t;

/* capability bits (8-15 reserved: refused by the encoder, dropped by the decoder) */
#define M17L_DT1_CAP_LOC_V1 0x01u
#define M17L_DT1_CAP_LOC_D1 0x02u
#define M17L_DT1_CAP_POSREP 0x04u
#define M17L_DT1_CAP_DT1 0x08u
#define M17L_DT1_CAP_TEXT 0x10u
#define M17L_DT1_CAP_ACK 0x20u
#define M17L_DT1_CAP_VOICE 0x40u
#define M17L_DT1_CAP_GNSS 0x80u
#define M17L_DT1_CAPS_KNOWN 0xFFu

typedef struct {
    uint8_t role;           /* m17l_dt1_role_t */
    uint32_t bat_mv;        /* M17L_DT1_UNKNOWN; decoded in 10 mV steps */
    uint8_t bat_pct;        /* 0-100 or M17L_DT1_U8_UNKNOWN */
    uint8_t charging;       /* m17l_dt1_chg_t */
    uint8_t gps;            /* m17l_dt1_gps_t */
    uint8_t sats;           /* 0-30 or M17L_DT1_U8_UNKNOWN */
    uint8_t rssi_kind;      /* m17l_dt1_rssi_kind_t; NONE: rssi, age and tag must be unknown / 0 */
    int16_t rssi_dbm;       /* -254..0 or M17L_DT1_RSSI_UNKNOWN */
    uint32_t rssi_age_s;    /* M17L_DT1_UNKNOWN; decoded in 4 s steps, 1016 means "older than 1012 s" */
    uint16_t rssi_tag;      /* m17l_dt1_tag() of the measured station's address, 0 with NONE */
    uint16_t caps;          /* M17L_DT1_CAP_* */
    uint8_t tx_power;       /* m17l_dt1_pwr_t: a configured level, never a measured output */
    uint32_t uptime_s;      /* M17L_DT1_UNKNOWN; decoded in 2 min steps, 1022 x 120 means "longer" */
} m17l_dt1_t;

enum {
    M17L_DT1_OK = 0,
    M17L_DT1_E_ARG = -1,
    M17L_DT1_E_LEN = -2,
    M17L_DT1_E_VERSION = -3,
    M17L_DT1_E_RANGE = -4,  /* a value outside its field, or a malformed code */
    M17L_DT1_E_RSSI = -5,   /* measurement without tag/value, or tag/value without measurement */
    M17L_DT1_E_CAPS = -6,   /* encoder: reserved capability bits */
};

#define M17L_DT1_AGE_OLDER_S (254u * 4u)
#define M17L_DT1_UPTIME_LONGER_S (1022u * 120u)

int m17l_dt1_encode(const m17l_dt1_t *in, uint8_t out[M17L_DT1_LEN]);
int m17l_dt1_decode(const uint8_t *body, uint32_t n, m17l_dt1_t *out);

/* CRC-16/CCITT-FALSE of the 6-byte big-endian M17 address: the RSSI source check (not an identity: 1 in 65536). */
uint16_t m17l_dt1_tag(uint64_t addr);

/* Battery from the firmware's own view (m17l_rf_glue.c g_battery): mV 0 and % 0 mean "not known"; charging is never
 * measured there, so it stays UNKNOWN. */
void m17l_dt1_battery(m17l_dt1_t *t, uint32_t mv, uint8_t pct);

#ifdef __cplusplus
}
#endif

#endif
