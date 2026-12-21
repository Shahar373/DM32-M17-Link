/* SPDX-License-Identifier: MIT */
/*
 * RC2.3 Phase B: read-only data-source adapters (EXPERIMENTAL, CONFIG_M17LINK_RC23).
 *
 * Pure conversions from the firmware's own values to the D1 / DT1 / reporting-policy inputs. The firmware glue
 * (m17link_apps/m17l_rf_glue.c) copies the raw values from the services that already exist (position_report(),
 * position_gps(), the radio view, m17l_lq_station(), hal_millis()); nothing here polls hardware or changes a driver.
 * Sources, units and validity: docs/rc2-3/PHASE_B.md section 1.
 *
 * A value the firmware does not measure stays UNKNOWN: charging is always UNKNOWN (no source on the radio),
 * accuracy is UNKNOWN unless M17L_RSRC_ACC_FROM_HDOP is set (HDOP is not an error measurement), a satellite count of 0
 * is UNKNOWN (the receiver reports 0 before its first GGA sentence), and the battery percentage 0 is UNKNOWN (the
 * radio view's "not known").
 */
#ifndef M17L_RSRC_H
#define M17L_RSRC_H

#include <stdbool.h>
#include <stdint.h>

#include "m17l_d1.h"
#include "m17l_dt1.h"
#include "m17l_rpol.h"

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17L_RSRC_ACC_FROM_HDOP
#define M17L_RSRC_ACC_FROM_HDOP 0       /* owner decision: 5 m per HDOP unit is a model, not a measurement */
#endif
#define M17L_RSRC_U16_NONE 0xFFFFu
#define M17L_RSRC_ALT_NONE INT32_MIN    /* core/position POSITION_ALT_NONE */
#define M17L_RSRC_RSSI_NONE INT16_MIN   /* m17l_lq M17L_LQ_RSSI_NONE */
#define M17L_RSRC_BAT_LOW_PCT 20u       /* the same thresholds as automatic position reports (POSREP) */
#define M17L_RSRC_BAT_CRIT_PCT 10u
#define M17L_RSRC_BAT_MV_MAX 40940u   /* the DT1 field: 12 bits of 10 mV, 4095 = unknown */

typedef struct {               /* the position service as it is (core/position/position.h), copied by the glue */
    bool have;                 /* position_report() returned a source */
    bool receiver;             /* that source is the radio's own GNSS (POSITION_SRC_GPS): typed-in or host: false */
    int32_t lat_e7, lon_e7;    /* 1e-7 degree */
    int32_t alt_m;             /* GGA altitude, metres; M17L_RSRC_ALT_NONE */
    uint16_t speed_kmh;        /* RMC, km/h rounded; M17L_RSRC_U16_NONE */
    uint16_t course_deg;       /* RMC, 0..359; M17L_RSRC_U16_NONE (also while standing still) */
    uint32_t fix_ms;           /* hal_millis() of the last position update */
    bool gps_on;               /* position_gps() true: the board GPS sent a sentence within a minute */
    uint8_t sats;              /* GGA satellites used; 0 = none reported */
    uint16_t hdop10;           /* HDOP x 10; M17L_RSRC_U16_NONE */
    uint8_t gsa_mode;          /* GSA: 0 unknown, 1 no fix, 2 2D, 3 3D */
} m17l_rsrc_pos_t;

typedef struct {               /* the rest, copied by the glue */
    uint16_t bat_mv;           /* radio view battery_mv, 0 = not known */
    uint8_t bat_pct;           /* radio view battery_pct (linear estimate from the voltage), 0 = not known */
    uint8_t power_idx;         /* radio view power: the effective board power level index */
    uint8_t power_count;       /* board.power_count */
    uint64_t peer;             /* the station whose RSSI is reported (the configured peer), 0 = none */
    bool lq_have;              /* m17l_lq_station(peer) found it */
    int16_t rssi_last;         /* its latest transmission's last RSSI sample, dBm; M17L_RSRC_RSSI_NONE */
    uint32_t heard_ms;         /* when it was last heard (hal_millis) */
} m17l_rsrc_dev_t;

typedef struct {               /* hal_millis() wraps after 49.7 days: count the wraps (call at least every 24 days) */
    uint32_t last_ms, wraps;
    bool started;
} m17l_rsrc_up_t;

/* D1 fields from the position: FIX_NONE (no coordinates) unless the radio's own receiver has a position. */
void m17l_rsrc_d1(const m17l_rsrc_pos_t *p, uint32_t now_ms, m17l_d1_t *out);
/* The reporting policy's input. busy: channel or radio not free, or a voice call / message pending. */
void m17l_rsrc_rpol_in(const m17l_rsrc_pos_t *p, const m17l_rsrc_dev_t *d, uint32_t now_ms, bool busy,
                       m17l_rpol_in_t *out);
uint8_t m17l_rsrc_bat_level(uint8_t pct);                       /* m17l_rpol_bat_t; 0 % (unknown) -> OK */
uint8_t m17l_rsrc_tx_power(uint8_t idx, uint8_t count);         /* m17l_dt1_pwr_t of a configured level */
uint32_t m17l_rsrc_kmh_to_cmps(uint16_t kmh);                   /* M17L_D1_UNKNOWN for M17L_RSRC_U16_NONE */
uint32_t m17l_rsrc_uptime_s(m17l_rsrc_up_t *u, uint32_t now_ms);
/* DT1 from both. role m17l_dt1_role_t, caps M17L_DT1_CAP_*. */
void m17l_rsrc_dt1(const m17l_rsrc_pos_t *p, const m17l_rsrc_dev_t *d, uint8_t role, uint16_t caps,
                   uint32_t uptime_s, uint32_t now_ms, m17l_dt1_t *out);

#ifdef __cplusplus
}
#endif

#endif
