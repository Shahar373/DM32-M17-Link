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
 *   - never more often than min_interval_s; low battery doubles both intervals;
 *   - a report as soon as the radio has moved move_m from the last one sent, else one every max_interval_s;
 *     move_m = 0 turns movement reports off, max_interval_s = 0 periodic ones (the first report still goes out);
 *   - the first report after sharing is turned on goes out at once (with a valid fix);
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
} m17l_posrep_cfg_t;

#define M17L_POSREP_CFG_DEFAULT {30u, 300u, 100u, 10u}

typedef struct {
    bool valid;                /* the receiver reports a fix */
    bool from_receiver;        /* the radio's own GPS (false: typed-in / fixed position, DMR, host) */
    uint32_t fix_ms;           /* when the fix was taken, on the caller's millisecond clock */
    int32_t lat_e7, lon_e7;    /* degrees x 1e7, as m17l_vd_location_t */
} m17l_posrep_fix_t;

typedef enum {
    M17L_POSREP_WAIT,          /* nothing to send now */
    M17L_POSREP_DISABLED,      /* sharing is off */
    M17L_POSREP_NO_FIX,        /* no fix, or not from the radio's receiver */
    M17L_POSREP_STALE,         /* the fix is older than stale_s */
    M17L_POSREP_TOO_SOON,      /* moved or due, but min_interval_s has not passed */
    M17L_POSREP_TX_BLOCKED,    /* due, but the radio may not transmit now: check again later */
    M17L_POSREP_SEND_FIRST,    /* send: the first report since sharing was turned on */
    M17L_POSREP_SEND_MOVED,    /* send: moved move_m or more */
    M17L_POSREP_SEND_PERIODIC, /* send: max_interval_s since the last report */
} m17l_posrep_decision_t;

typedef struct {
    bool have_last;            /* a report was sent since the last reset */
    uint32_t last_ms;
    int32_t last_lat_e7, last_lon_e7;
    uint32_t sent, blocked, stale, no_fix;   /* counters for diagnostics (saturate) */
} m17l_posrep_t;

void m17l_posrep_reset(m17l_posrep_t *r);
/* What to do now. enabled: the user's sharing switch; tx_ok: the radio may transmit now; battery_low: the radio's own
 * low-battery level. A SEND_* answer means: send the fix now, then call m17l_posrep_sent() when the radio took it */
m17l_posrep_decision_t m17l_posrep_check(m17l_posrep_t *r, const m17l_posrep_cfg_t *cfg, const m17l_posrep_fix_t *fix,
                                         bool enabled, bool tx_ok, bool battery_low, uint32_t now_ms);
void m17l_posrep_sent(m17l_posrep_t *r, const m17l_posrep_fix_t *fix, uint32_t now_ms);
static inline bool m17l_posrep_is_send(m17l_posrep_decision_t d) { return d >= M17L_POSREP_SEND_FIRST; }
/* Ground distance in meters between two positions (degrees x 1e7), integer arithmetic, good to about 1 % below
 * 100 km (an equirectangular approximation); saturates at UINT32_MAX */
uint32_t m17l_posrep_distance_m(int32_t lat1_e7, int32_t lon1_e7, int32_t lat2_e7, int32_t lon2_e7);

#ifdef __cplusplus
}
#endif
#endif
