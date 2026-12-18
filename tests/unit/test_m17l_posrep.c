/* SPDX-License-Identifier: MIT */
/* Host tests for firmware/apps/m17l_posrep.c (automatic position reports, post-RC1 proposal). HOST only: the fixes
 * are synthetic, nothing is transmitted. */
#include "m17l_posrep.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static const m17l_posrep_cfg_t CFG = M17L_POSREP_CFG_DEFAULT;   /* 30 s, 300 s, 100 m, 10 s */

static m17l_posrep_fix_t fix_at(int32_t lat, int32_t lon, uint32_t ms)
{
    m17l_posrep_fix_t f = {true, true, ms, lat, lon, M17L_POSREP_ACC_UNKNOWN};
    return f;
}

static void test_distance(void)
{
    /* 0.001 degree of latitude is 111.3 m anywhere */
    CHECK(abs((int)m17l_posrep_distance_m(320000000, 348000000, 320010000, 348000000) - 111) <= 1);
    /* 0.001 degree of longitude at 32 N (Israel) is 111.3 x cos 32 = 94.4 m */
    CHECK(abs((int)m17l_posrep_distance_m(320000000, 348000000, 320000000, 348010000) - 94) <= 1);
    /* at 60 N it is half of the equator's */
    CHECK(abs((int)m17l_posrep_distance_m(600000000, 0, 600000000, 10000) - 56) <= 1);
    /* southern and western hemispheres, symmetric */
    CHECK(m17l_posrep_distance_m(-320000000, -348000000, -320010000, -348000000) ==
          m17l_posrep_distance_m(320000000, 348000000, 320010000, 348000000));
    /* 1 km north-east: sqrt(dx^2 + dy^2) within 1 % */
    uint32_t d = m17l_posrep_distance_m(320000000, 348000000, 320063600, 348075000);
    CHECK(d > 990 && d < 1010);
    /* across the antimeridian: the short way round */
    CHECK(m17l_posrep_distance_m(0, 1799990000, 0, -1799990000) < 300);
    CHECK(m17l_posrep_distance_m(0, 0, 0, 0) == 0);
    /* at the pole (cos 90 = 0): no division by zero, latitude still counts */
    CHECK(abs((int)m17l_posrep_distance_m(900000000, 1000000000, 899990000, 1000000000) - 111) <= 1);
}

static void test_rules(void)
{
    m17l_posrep_t r;
    m17l_posrep_reset(&r);
    uint32_t t = 1000000;
    m17l_posrep_fix_t f = fix_at(320000000, 348000000, t);

    /* sharing off: nothing, whatever the fix */
    CHECK(m17l_posrep_check(&r, &CFG, &f, false, true, false, t) == M17L_POSREP_DISABLED);
    /* no fix, a typed-in position, a stale fix: never sent */
    m17l_posrep_fix_t none = f; none.valid = false;
    m17l_posrep_fix_t typed = f; typed.from_receiver = false;
    CHECK(m17l_posrep_check(&r, &CFG, &none, true, true, false, t) == M17L_POSREP_NO_FIX);
    CHECK(m17l_posrep_check(&r, &CFG, &typed, true, true, false, t) == M17L_POSREP_NO_FIX);
    CHECK(m17l_posrep_check(&r, &CFG, NULL, true, true, false, t) == M17L_POSREP_NO_FIX);
    CHECK(m17l_posrep_check(&r, &CFG, &f, true, true, false, t + 10001) == M17L_POSREP_STALE);
    CHECK(m17l_posrep_check(&r, &CFG, &f, true, true, false, t + 10000) == M17L_POSREP_SEND_FIRST);
    CHECK(r.no_fix == 3 && r.stale == 1 && r.sent == 0);

    /* the first report goes out at once, unless the radio may not transmit */
    CHECK(m17l_posrep_check(&r, &CFG, &f, true, false, false, t) == M17L_POSREP_TX_BLOCKED && r.blocked == 1);
    CHECK(m17l_posrep_check(&r, &CFG, &f, true, true, false, t) == M17L_POSREP_SEND_FIRST);
    m17l_posrep_sent(&r, &f, t);
    CHECK(r.sent == 1);

    /* standing still: nothing until max_interval_s, then periodic */
    for (uint32_t s = 1; s < 300; s += 7) {
        m17l_posrep_fix_t g = fix_at(320000000, 348000000, t + s * 1000);
        CHECK(m17l_posrep_check(&r, &CFG, &g, true, true, false, t + s * 1000) == M17L_POSREP_WAIT);
    }
    m17l_posrep_fix_t g = fix_at(320000000, 348000000, t + 300000);
    CHECK(m17l_posrep_check(&r, &CFG, &g, true, true, false, t + 300000) == M17L_POSREP_SEND_PERIODIC);
    t += 300000;
    m17l_posrep_sent(&r, &g, t);

    /* moving 150 m: too soon inside min_interval_s, sent at 30 s */
    m17l_posrep_fix_t m = fix_at(320013500, 348000000, t + 20000);
    CHECK(m17l_posrep_check(&r, &CFG, &m, true, true, false, t + 20000) == M17L_POSREP_TOO_SOON);
    m.fix_ms = t + 30000;
    CHECK(m17l_posrep_check(&r, &CFG, &m, true, true, false, t + 30000) == M17L_POSREP_SEND_MOVED);
    /* a busy channel defers it; the next check after the channel cleared sends it */
    CHECK(m17l_posrep_check(&r, &CFG, &m, true, false, false, t + 30000) == M17L_POSREP_TX_BLOCKED);
    m.fix_ms = t + 33000;
    CHECK(m17l_posrep_check(&r, &CFG, &m, true, true, false, t + 33000) == M17L_POSREP_SEND_MOVED);
    t += 33000;
    m17l_posrep_sent(&r, &m, t);
    /* 90 m more is under move_m: wait */
    m17l_posrep_fix_t n = fix_at(320021600, 348000000, t + 40000);
    CHECK(m17l_posrep_check(&r, &CFG, &n, true, true, false, t + 40000) == M17L_POSREP_WAIT);

    /* low battery doubles both intervals */
    m17l_posrep_fix_t b = fix_at(320013500, 348000000, t + 300000);
    CHECK(m17l_posrep_check(&r, &CFG, &b, true, true, true, t + 300000) == M17L_POSREP_WAIT);
    b.fix_ms = t + 600000;
    CHECK(m17l_posrep_check(&r, &CFG, &b, true, true, true, t + 600000) == M17L_POSREP_SEND_PERIODIC);
    m17l_posrep_fix_t bm = fix_at(320040000, 348000000, t + 45000);
    CHECK(m17l_posrep_check(&r, &CFG, &bm, true, true, true, t + 45000) == M17L_POSREP_TOO_SOON);
    bm.fix_ms = t + 60000;
    CHECK(m17l_posrep_check(&r, &CFG, &bm, true, true, true, t + 60000) == M17L_POSREP_SEND_MOVED);

    /* turning sharing off and on (or a reboot) forgets the last report: the next one is a first again */
    m17l_posrep_reset(&r);
    CHECK(!r.have_last && r.sent == 0);
    CHECK(m17l_posrep_check(&r, &CFG, &bm, true, true, false, t + 60000) == M17L_POSREP_SEND_FIRST);

    /* the millisecond clock wraps */
    m17l_posrep_reset(&r);
    uint32_t w = 0xFFFFF000u;
    m17l_posrep_fix_t wf = fix_at(320000000, 348000000, w);
    m17l_posrep_sent(&r, &wf, w);
    wf.fix_ms = w + 300000u;
    CHECK(m17l_posrep_check(&r, &CFG, &wf, true, true, false, w + 300000u) == M17L_POSREP_SEND_PERIODIC);
    wf.fix_ms = w + 1000u;
    CHECK(m17l_posrep_check(&r, &CFG, &wf, true, true, false, w + 1000u) == M17L_POSREP_WAIT);
    CHECK(m17l_posrep_is_send(M17L_POSREP_SEND_FIRST) && !m17l_posrep_is_send(M17L_POSREP_TX_BLOCKED));
}

/* 0 turns a trigger off: movement-only and periodic-only reporting */
static void test_triggers_off(void)
{
    const m17l_posrep_cfg_t move_only = {30u, 0u, 100u, 10u, 0u, 0u, 0u, 0u};
    const m17l_posrep_cfg_t periodic_only = {30u, 300u, 0u, 10u, 0u, 0u, 0u, 0u};
    const m17l_posrep_cfg_t neither = {30u, 0u, 0u, 10u, 0u, 0u, 0u, 0u};
    uint32_t t = 5000000;
    m17l_posrep_t r;
    m17l_posrep_fix_t f = fix_at(320000000, 348000000, t);

    /* movement only: the first report, then nothing while standing, however long */
    m17l_posrep_reset(&r);
    CHECK(m17l_posrep_check(&r, &move_only, &f, true, true, false, t) == M17L_POSREP_SEND_FIRST);
    m17l_posrep_sent(&r, &f, t);
    f.fix_ms = t + 3600000u;
    CHECK(m17l_posrep_check(&r, &move_only, &f, true, true, false, t + 3600000u) == M17L_POSREP_WAIT);
    /* ... and a report once it moved 100 m (0.001 degree of latitude is 111 m) */
    m17l_posrep_fix_t moved = fix_at(320010000, 348000000, t + 3600000u);
    CHECK(m17l_posrep_check(&r, &move_only, &moved, true, true, false, t + 3600000u) == M17L_POSREP_SEND_MOVED);

    /* periodic only: moving 1 km is no reason, the interval is */
    m17l_posrep_reset(&r);
    f = fix_at(320000000, 348000000, t);
    CHECK(m17l_posrep_check(&r, &periodic_only, &f, true, true, false, t) == M17L_POSREP_SEND_FIRST);
    m17l_posrep_sent(&r, &f, t);
    m17l_posrep_fix_t far = fix_at(320090000, 348000000, t + 60000u);
    CHECK(m17l_posrep_check(&r, &periodic_only, &far, true, true, false, t + 60000u) == M17L_POSREP_WAIT);
    far.fix_ms = t + 300000u;
    CHECK(m17l_posrep_check(&r, &periodic_only, &far, true, true, false, t + 300000u) == M17L_POSREP_SEND_PERIODIC);

    /* neither: only the first report; validity and staleness rules still hold */
    m17l_posrep_reset(&r);
    f = fix_at(320000000, 348000000, t);
    CHECK(m17l_posrep_check(&r, &neither, &f, true, true, false, t + 10001u) == M17L_POSREP_STALE);
    CHECK(m17l_posrep_check(&r, &neither, &f, true, true, false, t) == M17L_POSREP_SEND_FIRST);
    m17l_posrep_sent(&r, &f, t);
    far.fix_ms = t + 86400000u;
    CHECK(m17l_posrep_check(&r, &neither, &far, true, true, false, t + 86400000u) == M17L_POSREP_WAIT);
}

static m17l_posrep_fix_t fix_acc(int32_t lat, int32_t lon, uint32_t ms, uint16_t acc)
{
    m17l_posrep_fix_t f = fix_at(lat, lon, ms);
    f.acc_m = acc;
    return f;
}

static void test_v2(void)
{
    const uint32_t t = 100000u;
    m17l_posrep_t r;
    m17l_posrep_cfg_t H = M17L_POSREP_CFG_HANDHELD;   /* 10 s min, 300 s, 100 m, confirm 2, still 2/2 */

    /* accuracy filter: unknown passes, above the limit does not */
    H.max_acc_m = 50u;
    m17l_posrep_fix_t poor = fix_acc(320000000, 348000000, t, 80u), good = fix_acc(320000000, 348000000, t, 30u);
    m17l_posrep_fix_t unk = fix_at(320000000, 348000000, t);
    memset(&r, 0, sizeof r);
    CHECK(m17l_posrep_check(&r, &H, &poor, true, true, M17L_POSREP_BAT_OK, t) == M17L_POSREP_POOR_ACCURACY && r.poor == 1);
    CHECK(m17l_posrep_check(&r, &H, &good, true, true, M17L_POSREP_BAT_OK, t) == M17L_POSREP_SEND_FIRST);
    CHECK(m17l_posrep_check(&r, &H, &unk, true, true, M17L_POSREP_BAT_OK, t) == M17L_POSREP_SEND_FIRST);
    H.max_acc_m = 0u;
    CHECK(m17l_posrep_check(&r, &H, &poor, true, true, M17L_POSREP_BAT_OK, t) == M17L_POSREP_SEND_FIRST);
    H.max_acc_m = 50u;

    /* critical battery: no automatic report, even the first; low battery only slows */
    memset(&r, 0, sizeof r);
    CHECK(m17l_posrep_check(&r, &H, &good, true, true, M17L_POSREP_BAT_CRITICAL, t) == M17L_POSREP_BATTERY && r.battery == 1);
    CHECK(m17l_posrep_check(&r, &H, &good, true, true, M17L_POSREP_BAT_LOW, t) == M17L_POSREP_SEND_FIRST);
    m17l_posrep_sent(&r, &good, t);
    m17l_posrep_fix_t late = fix_acc(320000000, 348000000, t + 300000u, 30u);
    CHECK(m17l_posrep_check(&r, &H, &late, true, true, M17L_POSREP_BAT_LOW, t + 300000u) == M17L_POSREP_WAIT);
    CHECK(m17l_posrep_check(&r, &H, &late, true, true, M17L_POSREP_BAT_CRITICAL, t + 300000u) == M17L_POSREP_BATTERY);

    /* movement needs confirm_n checks in a row; one wandering fix does nothing */
    H.max_acc_m = 0u;
    memset(&r, 0, sizeof r);
    m17l_posrep_fix_t home = fix_at(320000000, 348000000, t);
    CHECK(m17l_posrep_check(&r, &H, &home, true, true, M17L_POSREP_BAT_OK, t) == M17L_POSREP_SEND_FIRST);
    m17l_posrep_sent(&r, &home, t);
    uint32_t n = t + 20000u;
    m17l_posrep_fix_t far = fix_at(320030000, 348000000, n);   /* ~334 m */
    CHECK(m17l_posrep_check(&r, &H, &far, true, true, M17L_POSREP_BAT_OK, n) == M17L_POSREP_WAIT && r.move_seen == 1);
    m17l_posrep_fix_t back = fix_at(320000000, 348000000, n + 1000u);
    CHECK(m17l_posrep_check(&r, &H, &back, true, true, M17L_POSREP_BAT_OK, n + 1000u) == M17L_POSREP_WAIT && r.move_seen == 0);
    far.fix_ms = n + 2000u;
    CHECK(m17l_posrep_check(&r, &H, &far, true, true, M17L_POSREP_BAT_OK, n + 2000u) == M17L_POSREP_WAIT);
    far.fix_ms = n + 3000u;
    CHECK(m17l_posrep_check(&r, &H, &far, true, true, M17L_POSREP_BAT_OK, n + 3000u) == M17L_POSREP_SEND_MOVED);

    /* the threshold grows to twice the fix error: 100 m move, 80 m error needs 160 m */
    memset(&r, 0, sizeof r);
    H.confirm_n = 0u;
    m17l_posrep_sent(&r, &home, t);
    m17l_posrep_fix_t m150 = fix_acc(320013500, 348000000, n, 80u);   /* ~150 m */
    CHECK(m17l_posrep_check(&r, &H, &m150, true, true, M17L_POSREP_BAT_OK, n) == M17L_POSREP_WAIT);
    m150.acc_m = 20u;
    CHECK(m17l_posrep_check(&r, &H, &m150, true, true, M17L_POSREP_BAT_OK, n) == M17L_POSREP_SEND_MOVED);
    H.confirm_n = 2u;

    /* jitter around the threshold, measured from the last report sent: one report, not a stream */
    memset(&r, 0, sizeof r);
    m17l_posrep_sent(&r, &home, t);
    int sends = 0;
    for (uint32_t k = 0; k < 30u; k++) {
        uint32_t now = t + 20000u + k * 1000u;
        m17l_posrep_fix_t j = fix_at(320000000 + (k % 2u ? 9000 : 8800), 348000000, now);   /* ~98 m / ~100 m */
        m17l_posrep_decision_t d = m17l_posrep_check(&r, &H, &j, true, true, M17L_POSREP_BAT_OK, now);
        if (m17l_posrep_is_send(d)) { sends++; m17l_posrep_sent(&r, &j, now); }
    }
    CHECK(sends <= 1);

    /* stationary: after 2 unchanged reports the periodic interval doubles */
    memset(&r, 0, sizeof r);
    uint32_t now = t;
    int p = 0;
    m17l_posrep_sent(&r, &home, now);
    for (int i = 0; i < 2; i++) {          /* two periodic reports at 300 s */
        now += 300000u;
        m17l_posrep_fix_t s = fix_at(320000000, 348000000, now);
        CHECK(m17l_posrep_check(&r, &H, &s, true, true, M17L_POSREP_BAT_OK, now) == M17L_POSREP_SEND_PERIODIC);
        m17l_posrep_sent(&r, &s, now);
        p++;
    }
    CHECK(r.still_n == 2);
    now += 300000u;
    m17l_posrep_fix_t s3 = fix_at(320000000, 348000000, now);
    CHECK(m17l_posrep_check(&r, &H, &s3, true, true, M17L_POSREP_BAT_OK, now) == M17L_POSREP_WAIT);
    now += 300000u;
    s3.fix_ms = now;
    CHECK(m17l_posrep_check(&r, &H, &s3, true, true, M17L_POSREP_BAT_OK, now) == M17L_POSREP_SEND_PERIODIC);
    /* a report that moved ends the stationary stretch */
    m17l_posrep_fix_t mv = fix_at(320030000, 348000000, now);
    m17l_posrep_sent(&r, &mv, now);
    CHECK(r.still_n == 0);
    /* the stretched interval is capped at one hour */
    H.max_interval_s = 1800u;
    r.still_n = 5;
    r.last_ms = now;
    mv.fix_ms = now + 3599000u;
    CHECK(m17l_posrep_check(&r, &H, &mv, true, true, M17L_POSREP_BAT_OK, now + 3599000u) == M17L_POSREP_WAIT);
    mv.fix_ms = now + 3600000u;
    CHECK(m17l_posrep_check(&r, &H, &mv, true, true, M17L_POSREP_BAT_OK, now + 3600000u) == M17L_POSREP_SEND_PERIODIC);
    (void)p;
}

static void test_manual(void)
{
    const uint32_t t = 100000u;
    m17l_posrep_t r;
    m17l_posrep_cfg_t H = M17L_POSREP_CFG_HANDHELD;
    memset(&r, 0, sizeof r);
    m17l_posrep_fix_t f = fix_at(320000000, 348000000, t);
    CHECK(m17l_posrep_check_manual(&r, &H, &f, true, t) == M17L_POSREP_SEND_MANUAL);   /* works before any report */
    m17l_posrep_fix_t typed = f; typed.from_receiver = false;
    CHECK(m17l_posrep_check_manual(&r, &H, &typed, true, t) == M17L_POSREP_NO_FIX);    /* typed coordinates never */
    CHECK(m17l_posrep_check_manual(&r, &H, NULL, true, t) == M17L_POSREP_NO_FIX);
    CHECK(m17l_posrep_check_manual(&r, &H, &f, true, t + 10001u) == M17L_POSREP_STALE);
    CHECK(m17l_posrep_check_manual(&r, &H, &f, false, t) == M17L_POSREP_TX_BLOCKED);
    H.max_acc_m = 20u;
    f.acc_m = 40u;
    CHECK(m17l_posrep_check_manual(&r, &H, &f, true, t) == M17L_POSREP_POOR_ACCURACY);
    f.acc_m = 10u;
    m17l_posrep_sent(&r, &f, t);
    f.fix_ms = t + 4000u;
    CHECK(m17l_posrep_check_manual(&r, &H, &f, true, t + 4000u) == M17L_POSREP_TOO_SOON);     /* repeated presses */
    f.fix_ms = t + 5000u;
    CHECK(m17l_posrep_check_manual(&r, &H, &f, true, t + 5000u) == M17L_POSREP_SEND_MANUAL);   /* not the 10 s minimum */
    CHECK(m17l_posrep_is_send(M17L_POSREP_SEND_MANUAL));
    CHECK(!m17l_posrep_is_send(M17L_POSREP_BATTERY) && !m17l_posrep_is_send(M17L_POSREP_POOR_ACCURACY));
}

int main(void)
{
    test_distance();
    test_rules();
    test_triggers_off();
    test_v2();
    test_manual();
    printf("m17l_posrep: %d checks, %d failures; sizeof(m17l_posrep_t)=%zu bytes\n", checks, fails,
           sizeof(m17l_posrep_t));
    return fails != 0;
}
