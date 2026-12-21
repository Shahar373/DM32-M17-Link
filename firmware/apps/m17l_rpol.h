/* SPDX-License-Identifier: MIT */
/*
 * Adaptive reporting policy for D1 positions and DT1 telemetry (RC2.3 Phase A, EXPERIMENTAL).
 *
 * A deterministic state machine that RECOMMENDS reports. It cannot transmit: it has no radio, no callbacks and no
 * queue. The caller feeds it one input a second (simulated in the unit tests), and a future integration (Phase B)
 * sends a recommended report and then calls m17l_rpol_commit(), or m17l_rpol_cancel() when it did not send it.
 * Only a commit consumes an allowance: a recommendation, a deferral (busy channel, pending voice or message), a block
 * or a cancel never does. Manual PTT, messages, ACKs and the Gateway's own budgets are outside this module.
 *
 * Positions (ADAPTIVE): stationary / walking / vehicle intervals (300 / 60 / 30 s by default) from the mean of the last
 * five GNSS speeds (< 0.7 m/s, < 3 m/s); events at least event_min_s apart: a turn (course 30 deg or more from the last
 * report on 3 checks in a row), a stop, a start, a GPS recovery after >= 10 s without a fix. FIXED: one every
 * fixed_s. MANUAL: no automatic reports. Low battery (REDUCE): intervals and spacing x2; critical: none. Only a valid,
 * fresh (<= 10 s) fix from the radio's own receiver is ever recommended.
 *
 * Budgets, kept apart: positions use a bucket of 20 refilled at 100 per hour AND a hard limit of 120 in any rolling
 * hour; DT1 at most 12 in any rolling hour (default every 300 s): consecutive DT1 reports are always at least devtel_s
 * (>= 300 s) apart, a start counting as one, so the limit also holds across reboots and configuration changes. State is RAM only: after a reboot the windows are
 * empty and the bucket holds boot_tokens. The owner chose M17L_RPOL_BOOT_TOKENS = 0 (Phase B): the first report
 * after a reboot waits for one refill (36 s), and the 120-in-any-rolling-hour limit then holds across reboots too
 * (docs/rc2-3/PHASE_B.md). A fill of up to 20 is still accepted for tests; it allows up to 140 across a reboot.
 *
 * Time: a wrapping millisecond clock (now_ms); the module keeps its own monotonic seconds, so the 49.7-day rollover is
 * harmless as long as checks are less than 24 days apart.
 */
#ifndef M17L_RPOL_H
#define M17L_RPOL_H

#include <stdbool.h>
#include <stdint.h>

#include "m17l_rcfg.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_RPOL_UNKNOWN 0xFFFFFFFFu
#define M17L_RPOL_POS_PER_HOUR 120u
#define M17L_RPOL_TEL_PER_HOUR 12u
#define M17L_RPOL_BUCKET 20u
#define M17L_RPOL_REFILL_MS 36000u       /* 100 per hour */
#define M17L_RPOL_BOOT_TOKENS 0u         /* owner decision (Phase B): an empty bucket after every reboot */
#define M17L_RPOL_STALE_S 10u
#define M17L_RPOL_RECOVERY_S 10u
#define M17L_RPOL_MANUAL_MIN_S 5u
#define M17L_RPOL_TURN_CDEG 3000u
#define M17L_RPOL_TURN_CHECKS 3u
#define M17L_RPOL_STILL_CMPS 70u
#define M17L_RPOL_WALK_CMPS 300u

typedef enum { M17L_BAT_OK = 0, M17L_BAT_LOW = 1, M17L_BAT_CRITICAL = 2 } m17l_rpol_bat_t;
typedef enum { M17L_MOVE_STATIONARY = 0, M17L_MOVE_WALKING = 1, M17L_MOVE_VEHICLE = 2 } m17l_rpol_move_t;
typedef enum { M17L_RPOL_POS = 0, M17L_RPOL_TEL = 1, M17L_RPOL_MANUAL = 2 } m17l_rpol_kind_t;

typedef enum {   /* why a position is recommended */
    M17L_RWHY_NONE = 0, M17L_RWHY_FIRST, M17L_RWHY_PERIODIC, M17L_RWHY_TURN, M17L_RWHY_STOP, M17L_RWHY_START,
    M17L_RWHY_RECOVERY,
} m17l_rpol_why_t;

typedef enum {   /* why nothing is recommended */
    M17L_HOLD_NONE = 0, M17L_HOLD_OFF, M17L_HOLD_MANUAL, M17L_HOLD_PENDING, M17L_HOLD_NO_FIX, M17L_HOLD_STALE,
    M17L_HOLD_BATTERY, M17L_HOLD_WAIT, M17L_HOLD_SPACING, M17L_HOLD_BUSY, M17L_HOLD_BUDGET,
} m17l_rpol_hold_t;

typedef struct {
    uint32_t now_ms;          /* wrapping millisecond clock */
    bool fix;                 /* a valid fix from the radio's own GNSS (typed-in positions: false) */
    uint32_t fix_ms;          /* when it was taken, same clock */
    uint32_t speed_cmps;      /* M17L_RPOL_UNKNOWN */
    uint32_t course_cdeg;     /* 0..35999 or M17L_RPOL_UNKNOWN */
    uint8_t battery;          /* m17l_rpol_bat_t */
    bool busy;                /* channel busy, or a voice call / message pending or under way: wait, do not drop */
} m17l_rpol_in_t;

typedef struct {
    uint8_t pos;              /* m17l_rpol_why_t: a position report is recommended (0: none) */
    uint8_t pos_hold;         /* m17l_rpol_hold_t when pos == 0 */
    bool tel;                 /* a DT1 report is recommended */
    uint8_t tel_hold;
    uint8_t move;             /* m17l_rpol_move_t */
    uint64_t dst;             /* LSF destination for the report: the Gateway or broadcast (never a fallback) */
    uint8_t loc_format;       /* m17l_locfmt_t */
} m17l_rpol_rec_t;

typedef struct {
    m17l_rcfg_t cfg;
    uint32_t mono_s, last_tick_ms;
    uint16_t mono_rem_ms;
    bool ticked;
    uint16_t spd[5];
    uint8_t spd_n, spd_i, move;
    /* the last committed position report */
    bool have_last;
    uint32_t last_s, last_course;
    uint8_t last_move, turn_n;
    bool nofix, recovery;
    uint32_t nofix_since_s;
    /* recommendation awaiting commit / cancel */
    bool pend_pos, pend_tel;
    uint8_t pend_why, pend_move;
    uint32_t pend_course;
    /* position budget: bucket (ms of refill) + exact rolling hour (mono seconds, mod 65536) */
    uint32_t credit_ms;
    uint16_t pos_t[M17L_RPOL_POS_PER_HOUR];
    uint8_t pos_head, pos_n;
    /* telemetry budget */
    bool have_tel;
    uint32_t tel_last_s;
    uint16_t tel_t[M17L_RPOL_TEL_PER_HOUR];
    uint8_t tel_head, tel_n;
    uint32_t commits_pos, commits_tel;
} m17l_rpol_t;

enum { M17L_RPOL_OK = 0, M17L_RPOL_E_ARG = -1, M17L_RPOL_E_CFG = -2, M17L_RPOL_E_STATE = -3,
       M17L_RPOL_E_BUDGET = -4 };

/* After a reboot: cfg NULL means defaults (sharing OFF). boot_tokens: the bucket's fill at start (<= 20). */
int m17l_rpol_init(m17l_rpol_t *p, const m17l_rcfg_t *cfg, uint32_t now_ms, uint8_t boot_tokens);
/* Apply a checked configuration (RAM only). Budgets are never reset by a configuration change. */
int m17l_rpol_set_cfg(m17l_rpol_t *p, const m17l_rcfg_t *cfg);
void m17l_rpol_check(m17l_rpol_t *p, const m17l_rpol_in_t *in, m17l_rpol_rec_t *rec);
/* The report recommended last was sent (POS, TEL) or a manual report was sent (MANUAL: no automatic allowance). */
int m17l_rpol_commit(m17l_rpol_t *p, uint8_t kind, uint32_t now_ms);
/* RC2.3 Phase C2: a report the radio had already taken was sent after a configuration change cleared its
 * recommendation (m17l_rpol_set_cfg). It was on air, so it uses the allowance (POS / TEL) like a commit, but the report
 * state (interval, turn, the "first report" of the new destination) is left as the configuration change set it. */
int m17l_rpol_charge(m17l_rpol_t *p, uint8_t kind, uint32_t now_ms);
/* The report recommended last was not sent: nothing is consumed, its reason stays (it is recommended again). */
void m17l_rpol_cancel(m17l_rpol_t *p, uint8_t kind);
/* May a manual position report go now (fresh fix, >= 5 s after the last report)? Uses no automatic allowance. */
bool m17l_rpol_manual_ok(m17l_rpol_t *p, const m17l_rpol_in_t *in);
/* Positions / DT1 counted in the rolling hour ending at the last check. */
unsigned m17l_rpol_pos_in_hour(const m17l_rpol_t *p);
unsigned m17l_rpol_tel_in_hour(const m17l_rpol_t *p);
/* Read-only diagnostics (as of the last check): whole tokens in the bucket (0..20); seconds until the budgets allow
 * one more position / DT1; seconds until the interval since the last committed position has passed (0 with none). */
unsigned m17l_rpol_tokens(const m17l_rpol_t *p);
uint32_t m17l_rpol_pos_budget_wait_s(const m17l_rpol_t *p);
uint32_t m17l_rpol_tel_budget_wait_s(const m17l_rpol_t *p);
uint32_t m17l_rpol_interval_wait_s(const m17l_rpol_t *p, uint8_t battery);

#ifdef __cplusplus
}
#endif

#endif
