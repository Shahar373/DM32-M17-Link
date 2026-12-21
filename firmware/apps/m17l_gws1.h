/* SPDX-License-Identifier: MIT */
/*
 * Gateway status "GWS1": a 6-byte body for a proposed VD type 10 (RC2.3 Phase C4, EXPERIMENTAL, not on air).
 *
 * A portable DECODER only (the handheld never sends GWS1): no radio, no clock, no allocation, no floating point.
 * Byte-for-byte the rules of the Python reference m17link/telemetry/gws1.py; contract docs/rc2-3/PHASE_C4.md.
 * The report is the Gateway's own claim about itself: not encrypted, not authenticated, never acknowledged.
 *
 * 48 bits, most significant first:
 *   version 2 | host 2 | radio 2 | service 2 | internet 2 | telegram 2 | pos_src 3 | status_age 6 | caps 8 |
 *   sw_major 4 | sw_minor 4 | boot_epoch 4 | reserved 7
 */
#ifndef M17L_GWS1_H
#define M17L_GWS1_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_GWS1_LEN 6u
#define M17L_GWS1_VD_TYPE_PROPOSED 10u

/* health codes, the same for the five health fields */
#define M17L_GWS1_H_UNKNOWN 0u
#define M17L_GWS1_H_OK 1u          /* connected / ok / online */
#define M17L_GWS1_H_DEGRADED 2u
#define M17L_GWS1_H_DOWN 3u        /* disconnected / unavailable / failing / offline */

typedef enum { M17L_GWS1_POS_UNKNOWN = 0, M17L_GWS1_POS_NONE = 1, M17L_GWS1_POS_CONFIGURED = 2,
               M17L_GWS1_POS_GNSS_FIX = 3, M17L_GWS1_POS_GNSS_NO_FIX = 4, M17L_GWS1_POS_SIMULATED = 5 } m17l_gws1_pos_t;

#define M17L_GWS1_CAP_RX_V1 0x01u
#define M17L_GWS1_CAP_RX_D1 0x02u
#define M17L_GWS1_CAP_RX_DT1 0x04u
#define M17L_GWS1_CAP_TELEGRAM 0x08u
#define M17L_GWS1_CAP_TEXT_RELAY 0x10u
#define M17L_GWS1_CAP_RETURN_D1 0x20u
#define M17L_GWS1_CAP_RETURN_DT1 0x40u
#define M17L_GWS1_CAPS_KNOWN 0x7Fu   /* bit 7 reserved: dropped by the decoder */

#define M17L_GWS1_AGE_UNKNOWN 0xFFFFu
#define M17L_GWS1_AGE_OLDER_S 124u   /* code 62: older than 122 s (a lower bound) */
#define M17L_GWS1_VER_UNKNOWN 0xFFu

typedef struct {
    uint8_t host, radio, service, internet, telegram;   /* M17L_GWS1_H_* */
    uint8_t pos_src;          /* m17l_gws1_pos_t */
    uint16_t status_age_s;    /* 2 s steps; M17L_GWS1_AGE_OLDER_S = "older"; M17L_GWS1_AGE_UNKNOWN */
    uint8_t caps;             /* M17L_GWS1_CAP_* */
    uint8_t sw_major, sw_minor;   /* 0-14 or M17L_GWS1_VER_UNKNOWN */
    uint8_t boot_epoch;       /* 0-15: a change means the Gateway restarted */
} m17l_gws1_t;

enum {
    M17L_GWS1_OK = 0,
    M17L_GWS1_E_ARG = -1,
    M17L_GWS1_E_LEN = -2,
    M17L_GWS1_E_VERSION = -3,
    M17L_GWS1_E_RANGE = -4,   /* pos_src 6-7, or a Telegram state without the Telegram capability */
};

int m17l_gws1_decode(const uint8_t *body, uint32_t n, m17l_gws1_t *out);

/* Receiver-side display state of one health field (gws1.view() in Python). */
typedef enum { M17L_GWS1_V_UNKNOWN = 0, M17L_GWS1_V_CONNECTED = 1, M17L_GWS1_V_DEGRADED = 2,
               M17L_GWS1_V_DISCONNECTED = 3, M17L_GWS1_V_STALE = 4, M17L_GWS1_V_NOT_CONFIGURED = 5 } m17l_gws1_view_t;

#define M17L_GWS1_STALE_S 300u

/* field: 0 host, 1 radio, 2 service, 3 internet, 4 telegram. rx_age_s: seconds since this report was received
 * (UINT32_MAX: never). A stale report is never shown as current connectivity; "connected" without a known
 * measurement time is UNKNOWN. */
m17l_gws1_view_t m17l_gws1_view(const m17l_gws1_t *g, unsigned field, uint32_t rx_age_s);

#ifdef __cplusplus
}
#endif

#endif /* M17L_GWS1_H */
