/* SPDX-License-Identifier: MIT */
/*
 * M17Link automatic position reports (post-RC1 proposal, docs/post-rc1/HANDHELD_GPS_REPORTING.md): when a handheld
 * should send its position to the vehicle gateway. A pure decision function: no RTOS, no radio, no clock of its own,
 * no transmission. The caller owns the timer, reads the fix and sends the VD location message: the apps service
 * (m17l_apps.c, M17L_APPS_POSREP, CONFIG_M17LINK_POSREP) in the firmware, the unit test on the host.
 *
 * Rules (each tested in tests/unit/test_m17l_posrep.c):
 *   - nothing is sent unless the user enabled sharing (sharing stays off after every reboot: the caller passes
 *     enabled = false until the user turns it on, and m17l_posrep_reset() forgets the last report);
 *   - only a valid fix from the radio's own receiver is sent: no fix, a typed-in (fixed) position and a stale fix
 *     (older than stale_s) never are;
 *   - never more often than min_interval_s; low battery doubles both intervals; a critical battery stops automatic
 *     reports (a manual one still goes out);
 *   - a report as soon as the radio has moved move_m from the last one sent, else one every max_interval_s;
 *     move_m = 0 turns movement reports off, max_interval_s = 0 periodic ones (the first report still goes out);
 *   - the first report after sharing is turned on goes out at once (with a valid fix);
 *   - GPS jitter: a movement report needs the distance to hold on confirm_n checks in a row, and to exceed twice the
 *     fix's estimated error (acc_m), so one wandering fix or a poor one does not send a report; the distance is
 *     always measured from the last report sent, so a position wobbling around the threshold reports once;
 *   - reduced reporting while stationary: after still_after reports in a row that were within M17L_POSREP_STILL_M of
 *     the one before, the periodic interval is multiplied by still_mult (at most M17L_POSREP_STILL_MAX_S); a movement
 *     report, or a report that moved, ends it;
 *   - an optional accuracy filter: a fix whose acc_m is above max_acc_m is not sent (unknown accuracy passes);
 *   - a manual report (m17l_posrep_check_manual) obeys the same fix checks but not the intervals: at least
 *     M17L_POSREP_MANUAL_MIN_MS after the last report of any kind;
 *   - a report the radio may not send now (TX inhibit, no callsign, busy channel, a transmission under way) waits:
 *     the decision repeats on the next check, nothing is queued.
 */
#ifndef M17L_POSREP_H
#define M17L_POSREP_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint16_t min_interval_s;   /* never more often (default 30) */
    uint16_t max_interval_s;   /* a report at least this often while sharing, if the fix allows (default 300; 0: none) */
    uint16_t move_m;           /* moved this far from the last report: send (after min_interval_s) (default 100; 0: never) */
    uint16_t stale_s;          /* a fix older than this is not sent (default 10) */
    uint16_t max_acc_m;        /* a fix with a larger estimated error is not sent (0: no filter) */
    uint8_t confirm_n;         /* a movement must hold on this many checks in a row (0 or 1: at once) */
    uint8_t still_mult;        /* the periodic interval x this while stationary (0 or 1: no change) */
    uint8_t still_after;       /* stationary after this many unchanged reports in a row (0: 2) */
} m17l_posrep_cfg_t;

/* The original rules: 30 s minimum, 300 s, 100 m, 10 s stale; none of the later ones (tests, older callers) */
#define M17L_POSREP_CFG_DEFAULT {30u, 300u, 100u, 10u, 0u, 0u, 0u, 0u}
/* The handheld's rules (m17l_apps.c): 10 s minimum, confirmed movement, 2x interval while stationary */
#define M17L_POSREP_CFG_HANDHELD {10u, 300u, 100u, 10u, 0u, 2u, 2u, 2u}

#define M17L_POSREP_ACC_UNKNOWN 0xFFFFu
#define M17L_POSREP_STILL_M 25u            /* a report this close to the one before counts as stationary */
#define M17L_POSREP_STILL_MAX_S 3600u      /* the stretched periodic interval never exceeds this */
#define M17L_POSREP_MANUAL_MIN_MS 5000u    /* a manual report this long after the last one at least */

typedef struct {
    bool valid;                /* the receiver reports a fix */
    bool from_receiver;        /* the radio's own GPS (false: typed-in / fixed position, DMR, host) */
    uint32_t fix_ms;           /* when the fix was taken, on the caller's millisecond clock */
    int32_t lat_e7, lon_e7;    /* degrees x 1e7, as m17l_vd_location_t */
    uint16_t acc_m;            /* estimated horizontal error in meters, M17L_POSREP_ACC_UNKNOWN when not known */
} m17l_posrep_fix_t;

typedef enum { M17L_POSREP_BAT_OK, M17L_POSREP_BAT_LOW, M17L_POSREP_BAT_CRITICAL } m17l_posrep_bat_t;

typedef enum {
    M17L_POSREP_WAIT,          /* nothing to send now */
    M17L_POSREP_DISABLED,      /* sharing is off */
    M17L_POSREP_NO_FIX,        /* no fix, or not from the radio's receiver */
    M17L_POSREP_STALE,         /* the fix is older than stale_s */
    M17L_POSREP_TOO_SOON,      /* moved or due, but min_interval_s has not passed */
    M17L_POSREP_TX_BLOCKED,    /* due, but the radio may not transmit now: check again later */
    M17L_POSREP_POOR_ACCURACY, /* the fix's estimated error is above max_acc_m */
    M17L_POSREP_BATTERY,       /* critical battery: no automatic reports */
    M17L_POSREP_SEND_FIRST,    /* send: the first report since sharing was turned on */
    M17L_POSREP_SEND_MOVED,    /* send: moved move_m or more */
    M17L_POSREP_SEND_PERIODIC, /* send: max_interval_s since the last report */
    M17L_POSREP_SEND_MANUAL,   /* send: the operator asked (m17l_posrep_check_manual only) */
} m17l_posrep_decision_t;

typedef struct {
    bool have_last;            /* a report was sent since the last reset */
    uint32_t last_ms;
    int32_t last_lat_e7, last_lon_e7;
    uint8_t move_seen;         /* consecutive checks that saw a movement past the threshold */
    uint8_t still_n;           /* consecutive reports within M17L_POSREP_STILL_M of the one before */
    uint32_t sent, blocked, stale, no_fix, poor, battery;   /* counters for diagnostics (saturate) */
} m17l_posrep_t;

void m17l_posrep_reset(m17l_posrep_t *r);
/* What to do now. enabled: the user's sharing switch; tx_ok: the radio may transmit now; battery: the radio's own
 * level (a bool true/false still works: low or ok). A SEND_* answer means: send the fix now, then call
 * m17l_posrep_sent() when the radio took it */
m17l_posrep_decision_t m17l_posrep_check(m17l_posrep_t *r, const m17l_posrep_cfg_t *cfg, const m17l_posrep_fix_t *fix,
                                         bool enabled, bool tx_ok, m17l_posrep_bat_t battery, uint32_t now_ms);
/* The operator asked for a report now (the caller has checked the sharing switch): the fix checks and the transmit
 * check, but not the intervals. Answers SEND_MANUAL, or why not (NO_FIX, STALE, POOR_ACCURACY, TOO_SOON, TX_BLOCKED) */
m17l_posrep_decision_t m17l_posrep_check_manual(m17l_posrep_t *r, const m17l_posrep_cfg_t *cfg,
                                                const m17l_posrep_fix_t *fix, bool tx_ok, uint32_t now_ms);
void m17l_posrep_sent(m17l_posrep_t *r, const m17l_posrep_fix_t *fix, uint32_t now_ms);
static inline bool m17l_posrep_is_send(m17l_posrep_decision_t d) { return d >= M17L_POSREP_SEND_FIRST; }
/* Ground distance in meters between two positions (degrees x 1e7), integer arithmetic, good to about 1 % below
 * 100 km (an equirectangular approximation); saturates at UINT32_MAX */
uint32_t m17l_posrep_distance_m(int32_t lat1_e7, int32_t lon1_e7, int32_t lat2_e7, int32_t lon2_e7);

#ifdef __cplusplus
}
#endif
#endif
