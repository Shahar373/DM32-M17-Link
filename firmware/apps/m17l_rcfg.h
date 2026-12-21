/* SPDX-License-Identifier: MIT */
/*
 * Reporting configuration for D1 / DT1 / the adaptive policy (RC2.3 Phase A, EXPERIMENTAL). RAM ONLY: nothing here
 * reads or writes flash, and nothing calls it at startup. A future UI (Phase B) edits a copy and applies it only when
 * m17l_rcfg_check() accepts it. Defaults: sharing OFF (as after every reboot), Location v1, adaptive, device
 * telemetry off.
 *
 * DIRECTED puts the configured Gateway in the LSF destination. It is NOT encryption and NOT private: any M17 receiver
 * in range decodes the report. A directed configuration without a valid Gateway is refused; it never falls back to
 * broadcast. BROADCAST must be chosen explicitly.
 */
#ifndef M17L_RCFG_H
#define M17L_RCFG_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_RCFG_BCAST 0xFFFFFFFFFFFFull
#define M17L_RCFG_ADDR_MAX 262143999999999ull   /* 40^9 - 1: the last plain callsign */

typedef enum { M17L_SHARE_OFF = 0, M17L_SHARE_DIRECTED = 1, M17L_SHARE_BROADCAST = 2 } m17l_share_t;
typedef enum { M17L_LOCFMT_V1 = 0, M17L_LOCFMT_D1 = 1 } m17l_locfmt_t;
typedef enum { M17L_RMODE_MANUAL = 0, M17L_RMODE_FIXED = 1, M17L_RMODE_ADAPTIVE = 2 } m17l_rmode_t;
typedef enum { M17L_LOWBAT_IGNORE = 0, M17L_LOWBAT_REDUCE = 1 } m17l_lowbat_t;  /* REDUCE: x2 low, none critical */

typedef struct {
    uint8_t sharing;          /* m17l_share_t */
    uint64_t gateway;         /* M17 address of the configured Gateway (0: none) */
    uint8_t loc_format;       /* m17l_locfmt_t */
    uint8_t mode;             /* m17l_rmode_t */
    uint16_t fixed_s;         /* FIXED: 10..3600 */
    uint16_t stationary_s;    /* ADAPTIVE: 60..3600 */
    uint16_t walking_s;       /* ADAPTIVE: 10..600 */
    uint16_t vehicle_s;       /* ADAPTIVE: 10..600 */
    uint16_t event_min_s;     /* ADAPTIVE: spacing of event reports, 10..120 */
    bool devtel;              /* periodic DT1 */
    uint16_t devtel_s;        /* 300..3600 (at most 12 per hour) */
    uint8_t lowbat;           /* m17l_lowbat_t */
} m17l_rcfg_t;

enum {
    M17L_RCFG_OK = 0,
    M17L_RCFG_E_ARG = -1,
    M17L_RCFG_E_ENUM = -2,
    M17L_RCFG_E_GATEWAY = -3,     /* DIRECTED without a valid station address */
    M17L_RCFG_E_INTERVAL = -4,
    M17L_RCFG_E_CALLSIGN = -5,
};

void m17l_rcfg_defaults(m17l_rcfg_t *c);
int m17l_rcfg_check(const m17l_rcfg_t *c);
/* A plain station callsign (1-9 of A-Z 0-9 - / . and space) to its M17 address; no "@ALL", no '#' addresses. */
int m17l_rcfg_callsign(const char *text, uint64_t *addr);
/* The LSF destination the configuration implies: the Gateway, broadcast, or 0 when nothing may be sent. */
uint64_t m17l_rcfg_dst(const m17l_rcfg_t *c);

#ifdef __cplusplus
}
#endif

#endif
