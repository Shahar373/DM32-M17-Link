/* SPDX-License-Identifier: MIT */
/* Host tests for firmware/apps/m17l_rpol.c (RC2.3 Phase A reporting policy). HOST / SIMULATION only: the inputs are
 * synthetic, the module only recommends, and "sending" here is a commit call. Rolling-hour limits are verified from
 * an external log of commit times, independent of the module's own counters. */
#include "m17l_rpol.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)
#define U M17L_RPOL_UNKNOWN
#define MAXLOG 4000

typedef struct {
    uint32_t t0;                  /* ms clock at the start */
    uint32_t sec;                 /* seconds since the start (the test's own monotonic clock) */
    uint32_t pos[MAXLOG], tel[MAXLOG];
    unsigned npos, ntel;
    uint8_t why[MAXLOG];
} logbook_t;

static logbook_t L;
static uint64_t GW;

static m17l_rcfg_t cfg_directed(void)
{
    m17l_rcfg_t c;
    m17l_rcfg_defaults(&c);
    m17l_rcfg_callsign("N0GATE", &GW);
    c.sharing = M17L_SHARE_DIRECTED;
    c.gateway = GW;
    c.loc_format = M17L_LOCFMT_D1;
    return c;
}

static m17l_rpol_in_t in_at(uint32_t sec, uint32_t speed, uint32_t course)
{
    m17l_rpol_in_t in = {L.t0 + sec * 1000u, true, L.t0 + sec * 1000u - 500u, speed, course, M17L_BAT_OK, false};
    return in;
}

/* one second: check, and commit what is recommended (as a radio that always sends) */
static void step(m17l_rpol_t *p, m17l_rpol_in_t in, m17l_rpol_rec_t *out)
{
    m17l_rpol_rec_t r;
    m17l_rpol_check(p, &in, &r);
    if (r.pos) {
        CHECK(m17l_rpol_commit(p, M17L_RPOL_POS, in.now_ms) == M17L_RPOL_OK);
        if (L.npos < MAXLOG) { L.why[L.npos] = r.pos; L.pos[L.npos++] = L.sec; }
    }
    if (r.tel) {
        CHECK(m17l_rpol_commit(p, M17L_RPOL_TEL, in.now_ms) == M17L_RPOL_OK);
        if (L.ntel < MAXLOG) L.tel[L.ntel++] = L.sec;
    }
    if (out) *out = r;
}

static unsigned max_rolling(const uint32_t *t, unsigned n)
{
    unsigned best = 0;
    for (unsigned i = 0, j = 0; i < n; i++) {
        while (t[i] - t[j] >= 3600u) j++;
        if (i - j + 1 > best) best = i - j + 1;
    }
    return best;
}

static void reset_log(uint32_t t0) { memset(&L, 0, sizeof L); L.t0 = t0; }

/* constant speed and course for n seconds */
static void drive(m17l_rpol_t *p, uint32_t n, uint32_t speed, uint32_t course)
{
    for (uint32_t i = 0; i < n; i++, L.sec++)
        step(p, in_at(L.sec, speed, course), NULL);
}

static void test_defaults_and_first_report(void)
{
    m17l_rpol_t p;
    m17l_rpol_rec_t r;
    reset_log(1000);
    CHECK(m17l_rpol_init(&p, NULL, L.t0, M17L_RPOL_BUCKET) == 0);
    m17l_rpol_in_t in = in_at(0, 0, U);
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_OFF && !r.tel && r.dst == 0);   /* sharing OFF after a reboot */
    m17l_rcfg_t c = cfg_directed();
    CHECK(m17l_rpol_set_cfg(&p, &c) == 0);
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == M17L_RWHY_FIRST && r.dst == GW && r.loc_format == M17L_LOCFMT_D1);
    uint32_t credit = p.credit_ms;
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_PENDING);           /* recommended once, not repeated */
    m17l_rpol_cancel(&p, M17L_RPOL_POS);
    CHECK(p.credit_ms == credit && m17l_rpol_pos_in_hour(&p) == 0);  /* a cancel consumes nothing */
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == M17L_RWHY_FIRST);                                  /* the reason stays */
    CHECK(m17l_rpol_commit(&p, M17L_RPOL_POS, in.now_ms) == 0 && m17l_rpol_pos_in_hour(&p) == 1);
    CHECK(m17l_rpol_commit(&p, M17L_RPOL_POS, in.now_ms) == M17L_RPOL_E_STATE);   /* nothing pending */
    CHECK(m17l_rpol_commit(&p, M17L_RPOL_TEL, in.now_ms) == M17L_RPOL_E_STATE);
    /* 1000 recommend/cancel cycles consume nothing */
    m17l_rpol_t q = p;
    for (int i = 0; i < 1000; i++) {
        m17l_rpol_in_t x = in_at(400, 0, U);
        m17l_rpol_check(&q, &x, &r);
        m17l_rpol_cancel(&q, M17L_RPOL_POS);
    }
    CHECK(m17l_rpol_pos_in_hour(&q) == 1 && q.commits_pos == 1);
}

static void test_intervals_by_movement(void)
{
    m17l_rpol_t p;
    m17l_rcfg_t c = cfg_directed();
    reset_log(5000);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    drive(&p, 1200, 0, U);                 /* stationary: first + every 300 s */
    CHECK(L.npos == 4 && L.pos[1] - L.pos[0] == 300 && L.pos[3] - L.pos[2] == 300);
    unsigned n0 = L.npos;
    drive(&p, 600, 140, 9000);             /* walking: a start event (after the 5 s speed mean), then every 60 s */
    unsigned starts = 0;
    for (unsigned i = n0; i < L.npos; i++)
        if (L.why[i] == M17L_RWHY_START) { starts++; CHECK(L.pos[i] - 1200 <= 15); }
    CHECK(starts == 1);
    unsigned walk = L.npos - n0;
    CHECK(walk >= 10 && walk <= 11);
    CHECK(L.pos[L.npos - 1] - L.pos[L.npos - 2] == 60);
    n0 = L.npos;
    drive(&p, 600, 1200, 9000);            /* vehicle: every 30 s */
    CHECK(L.npos - n0 >= 19 && L.npos - n0 <= 21 && L.pos[L.npos - 1] - L.pos[L.npos - 2] == 30);
    n0 = L.npos;
    drive(&p, 120, 0, U);                  /* a stop: one event, not repeated */
    unsigned stops = 0;
    for (unsigned i = n0; i < L.npos; i++) stops += L.why[i] == M17L_RWHY_STOP;
    CHECK(stops == 1 && L.why[L.npos - 1] == M17L_RWHY_STOP && L.pos[L.npos - 1] - 2400 <= 15);
}

static void test_turns_spacing_and_duplicates(void)
{
    m17l_rpol_t p;
    m17l_rcfg_t c = cfg_directed();
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    drive(&p, 20, 1200, 0);                /* first report while driving north */
    unsigned n0 = L.npos;
    drive(&p, 2, 1200, 9000);              /* two checks east: not yet (3 needed) */
    CHECK(L.npos == n0);
    drive(&p, 1, 1200, 9000);
    CHECK(L.npos == n0 + 1 && L.why[n0] == M17L_RWHY_TURN);
    drive(&p, 5, 1200, 9000);              /* same course: no duplicate turn */
    CHECK(L.npos == n0 + 1);
    drive(&p, 4, 1200, 18000);             /* another turn 6-9 s later: held by event spacing (10 s) */
    CHECK(L.npos == n0 + 1);
    drive(&p, 1, 1200, 18000);
    CHECK(L.npos == n0 + 2 && L.why[n0 + 1] == M17L_RWHY_TURN && L.pos[n0 + 1] - L.pos[n0] == 10);
    /* a 20-degree swerve and wrap-around 350 -> 10 degrees are not turns */
    n0 = L.npos;
    drive(&p, 3, 1200, 20000);
    CHECK(L.npos == n0);
    m17l_rpol_init(&p, &c, L.t0 + L.sec * 1000u, M17L_RPOL_BUCKET);
    drive(&p, 3, 1200, 35000);
    n0 = L.npos;
    drive(&p, 5, 1200, 1000);
    CHECK(L.npos == n0);
}

static void test_gps_loss_stale_and_recovery(void)
{
    m17l_rpol_t p;
    m17l_rpol_rec_t r;
    m17l_rcfg_t c = cfg_directed();
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    drive(&p, 40, 1200, 0);
    unsigned n0 = L.npos;
    for (int i = 0; i < 15; i++, L.sec++) {           /* 15 s without a fix */
        m17l_rpol_in_t in = in_at(L.sec, 1200, 0);
        in.fix = false;
        step(&p, in, &r);
        CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_NO_FIX);
    }
    m17l_rpol_in_t st = in_at(L.sec, 1200, 0);
    st.fix_ms = st.now_ms - 11000u;                    /* a stale fix (11 s old) is never reported */
    step(&p, st, &r);
    CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_STALE);
    L.sec++;
    st = in_at(L.sec, 1200, 0);
    st.fix_ms = st.now_ms + 5000u;                     /* a fix "from the future" is not fresh either */
    step(&p, st, &r);
    CHECK(r.pos_hold == M17L_HOLD_STALE);
    L.sec++;
    drive(&p, 1, 1200, 0);
    CHECK(L.npos == n0 + 1 && L.why[n0] == M17L_RWHY_RECOVERY);
    drive(&p, 9, 1200, 0);
    CHECK(L.npos == n0 + 1);                           /* recovery reported once */
}

static void test_low_battery(void)
{
    m17l_rpol_t p;
    m17l_rpol_rec_t r;
    m17l_rcfg_t c = cfg_directed();
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    for (int i = 0; i < 301; i++, L.sec++) {
        m17l_rpol_in_t in = in_at(L.sec, 1200, 0);
        in.battery = M17L_BAT_LOW;
        step(&p, in, NULL);
    }
    CHECK(L.npos == 6 && L.pos[2] - L.pos[1] == 60);  /* 30 s x 2 */
    m17l_rpol_in_t in = in_at(L.sec + 100, 1200, 0);
    in.battery = M17L_BAT_CRITICAL;
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_BATTERY);
    c.lowbat = M17L_LOWBAT_IGNORE;                     /* the owner's choice: no reduction */
    m17l_rpol_set_cfg(&p, &c);
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos != 0);
}

static void test_busy_channel_and_pending_voice(void)
{
    m17l_rpol_t p;
    m17l_rpol_rec_t r;
    m17l_rcfg_t c = cfg_directed();
    c.devtel = true;
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    for (int i = 0; i < 25; i++, L.sec++) {            /* a 25 s voice call: nothing recommended, nothing consumed */
        m17l_rpol_in_t in = in_at(L.sec, 0, U);
        in.busy = true;
        step(&p, in, &r);
        /* DT1 is not due yet: the start counts as one (Phase B), so it waits, and the wait outranks busy */
        CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_BUSY && !r.tel && r.tel_hold == M17L_HOLD_WAIT);
    }
    CHECK(p.credit_ms == M17L_RPOL_BUCKET * M17L_RPOL_REFILL_MS && m17l_rpol_pos_in_hour(&p) == 0 &&
          m17l_rpol_tel_in_hour(&p) == 0);
    drive(&p, 1, 0, U);
    CHECK(L.npos == 1 && L.why[0] == M17L_RWHY_FIRST && L.ntel == 0);   /* the position goes when the channel is free */
    while (L.sec <= 300) {                             /* busy when the first DT1 falls due: it waits, nothing consumed */
        m17l_rpol_in_t in = in_at(L.sec, 0, U);
        in.busy = true;
        step(&p, in, &r);
        L.sec++;
    }
    CHECK(L.ntel == 0 && r.tel_hold == M17L_HOLD_BUSY && m17l_rpol_tel_in_hour(&p) == 0);
    drive(&p, 1, 0, U);
    CHECK(L.ntel == 1 && L.tel[0] == 301);             /* the second after the channel became free */
}

static void test_budget_exhaustion_and_recovery(void)
{
    m17l_rpol_t p;
    m17l_rcfg_t c = cfg_directed();
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    /* worst case: a turn every check (course alternating 0 / 180 degrees) at the 10 s event spacing, two hours */
    for (uint32_t i = 0; i < 7200; i++, L.sec++)
        step(&p, in_at(L.sec, 1500, (i / 3) % 2 ? 18000u : 0u), NULL);
    CHECK(max_rolling(L.pos, L.npos) <= 120);
    CHECK(L.npos >= 215 && L.npos <= 221);            /* 20 + 100 per hour */
    uint32_t gap = 0;
    for (unsigned i = 60; i < L.npos; i++)
        if (L.pos[i] - L.pos[i - 1] > gap) gap = L.pos[i] - L.pos[i - 1];
    CHECK(gap <= 40);                                  /* the budget paces, it never starves (36 s refill) */
    /* recovery: stationary for an hour, then the bucket is full again */
    drive(&p, 3600, 0, U);
    CHECK(p.credit_ms == M17L_RPOL_BUCKET * M17L_RPOL_REFILL_MS);
    unsigned n0 = L.npos;
    drive(&p, 20, 1500, 0);                            /* a start event goes at once */
    CHECK(L.npos > n0 && L.pos[n0] - L.pos[n0 - 1] <= 300);
}

static void test_telemetry_budget_is_separate(void)
{
    m17l_rpol_t p;
    m17l_rcfg_t c = cfg_directed();
    c.devtel = true;
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    for (uint32_t i = 0; i < 7200; i++, L.sec++)
        step(&p, in_at(L.sec, 1500, (i / 3) % 2 ? 18000u : 0u), NULL);
    CHECK(L.ntel == 23 && max_rolling(L.tel, L.ntel) <= 12 && L.tel[0] == 300 && L.tel[1] - L.tel[0] == 300);
    CHECK(max_rolling(L.pos, L.npos) <= 120);          /* the position budget is unchanged by DT1 */
    /* DT1 interval 300 s but someone commits more often: the 12/h limit still holds */
    m17l_rpol_t q;
    m17l_rpol_rec_t r;
    m17l_rpol_init(&q, &c, 0, 0);
    unsigned sent = 0;
    for (uint32_t s = 0; s < 3600; s += 300) {
        q.have_tel = false;                            /* force "due" (as a misbehaving caller could) */
        m17l_rpol_in_t in = {s * 1000u, true, s * 1000u, 0, U, M17L_BAT_OK, false};
        m17l_rpol_check(&q, &in, &r);
        if (r.tel && m17l_rpol_commit(&q, M17L_RPOL_TEL, in.now_ms) == 0) sent++;
        m17l_rpol_cancel(&q, M17L_RPOL_POS);
    }
    CHECK(sent == 12 && m17l_rpol_tel_in_hour(&q) == 12);
    q.have_tel = false;
    m17l_rpol_in_t in = {3599000u, true, 3599000u, 0, U, M17L_BAT_OK, false};
    m17l_rpol_check(&q, &in, &r);
    CHECK(!r.tel && r.tel_hold == M17L_HOLD_BUDGET);
}

static void test_reboot(void)
{
    /* a reboot inside the hour: state is RAM only, so the windows start empty. With the owner's boot fill (20) the
       rolling count across the reboot is bounded by 140; with 0 it stays within 120. Sharing is OFF after the reboot
       until it is set again. */
    for (int boot = 0; boot < 2; boot++) {
        uint8_t fill = boot == 0 ? M17L_RPOL_BUCKET : 0;
        m17l_rpol_t p;
        m17l_rpol_rec_t r;
        m17l_rcfg_t c = cfg_directed();
        reset_log(0);
        m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
        for (uint32_t i = 0; i < 3000; i++, L.sec++)
            step(&p, in_at(L.sec, 1500, (i / 3) % 2 ? 18000u : 0u), NULL);
        m17l_rpol_init(&p, NULL, L.t0 + L.sec * 1000u, fill);   /* reboot */
        m17l_rpol_in_t in = in_at(L.sec, 1500, 0);
        m17l_rpol_check(&p, &in, &r);
        CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_OFF);
        m17l_rpol_set_cfg(&p, &c);
        for (uint32_t i = 0; i < 3000; i++, L.sec++)
            step(&p, in_at(L.sec, 1500, (i / 3) % 2 ? 18000u : 0u), NULL);
        unsigned m = max_rolling(L.pos, L.npos);
        if (boot == 0)
            CHECK(m > 120 && m <= 140);
        else
            CHECK(m <= 120);
    }
}

/* Phase B owner decisions: boot fill 0 (M17L_RPOL_BOOT_TOKENS), 120 positions and 12 DT1 in any rolling hour, across
 * reboots at random moments with sharing turned on again at once, and across configuration changes */
static void test_reboot_owner_budgets(void)
{
    m17l_rpol_t p;
    m17l_rpol_rec_t r;
    m17l_rcfg_t c = cfg_directed();
    c.devtel = true;
    CHECK(M17L_RPOL_BOOT_TOKENS == 0);
    reset_log(0);
    srand(11);
    unsigned boots = 0;
    m17l_rpol_init(&p, NULL, L.t0, M17L_RPOL_BOOT_TOKENS);
    CHECK(m17l_rpol_set_cfg(&p, &c) == 0);
    for (uint32_t i = 0; i < 6u * 3600u; i++, L.sec++) {
        if (rand() % 250 == 0) {
            boots++;
            m17l_rpol_init(&p, NULL, L.t0 + L.sec * 1000u, M17L_RPOL_BOOT_TOKENS);
            m17l_rpol_in_t in = in_at(L.sec, 1500, 0);
            m17l_rpol_check(&p, &in, &r);
            CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_OFF && !r.tel && r.tel_hold == M17L_HOLD_OFF);
            CHECK(m17l_rpol_tokens(&p) == 0 && m17l_rpol_pos_budget_wait_s(&p) == 36);
            CHECK(m17l_rpol_set_cfg(&p, &c) == 0);
        }
        if (rand() % 500 == 0) {                       /* a configuration change: DT1 on and off, a new interval */
            c.devtel = !c.devtel;
            CHECK(m17l_rpol_set_cfg(&p, &c) == 0);
        }
        step(&p, in_at(L.sec, 1500, (i / 3) % 2 ? 18000u : 0u), NULL);
    }
    CHECK(boots >= 50);
    CHECK(max_rolling(L.pos, L.npos) <= 120);
    CHECK(max_rolling(L.tel, L.ntel) <= 12);
    for (unsigned i = 1; i < L.ntel; i++)
        CHECK(L.tel[i] - L.tel[i - 1] >= 300);       /* across reboots and configuration changes */
    CHECK(L.npos > 200 && L.ntel > 0);                 /* it still reports */
    /* the first position after a reboot waits one refill (36 s); the first DT1 one interval (300 s) */
    reset_log(0);
    m17l_rpol_init(&p, NULL, L.t0, M17L_RPOL_BOOT_TOKENS);
    CHECK(m17l_rpol_set_cfg(&p, &c) == 0);
    c.devtel = true;
    CHECK(m17l_rpol_set_cfg(&p, &c) == 0);
    drive(&p, 400, 1500, 0);
    CHECK(L.npos > 0 && L.pos[0] == 36 && L.ntel == 1 && L.tel[0] == 300);
}

static void test_config_changes(void)
{
    m17l_rpol_t p;
    m17l_rpol_rec_t r;
    m17l_rcfg_t c = cfg_directed();
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    drive(&p, 100, 0, U);
    CHECK(L.npos == 1);
    m17l_rcfg_t bad = c;
    bad.gateway = 0;                                   /* directed without a Gateway: refused, running config kept */
    CHECK(m17l_rpol_set_cfg(&p, &bad) == M17L_RPOL_E_CFG && p.cfg.gateway == GW);
    m17l_rcfg_t b = c;
    b.sharing = M17L_SHARE_BROADCAST;                  /* explicit broadcast: a first report there, budget kept */
    CHECK(m17l_rpol_set_cfg(&p, &b) == 0);
    m17l_rpol_in_t in = in_at(L.sec, 0, U);
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == M17L_RWHY_FIRST && r.dst == M17L_RCFG_BCAST && m17l_rpol_pos_in_hour(&p) == 1);
    m17l_rcfg_t off = b;
    off.sharing = M17L_SHARE_OFF;                      /* OFF cancels the pending recommendation */
    m17l_rpol_set_cfg(&p, &off);
    CHECK(!p.pend_pos);
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_OFF && r.dst == 0);
    CHECK(m17l_rpol_commit(&p, M17L_RPOL_POS, in.now_ms) == M17L_RPOL_E_STATE);
    /* toggling sharing does not refill the budget */
    uint32_t credit = p.credit_ms;
    m17l_rpol_set_cfg(&p, &c);
    m17l_rpol_set_cfg(&p, &off);
    m17l_rpol_set_cfg(&p, &c);
    CHECK(p.credit_ms == credit && m17l_rpol_pos_in_hour(&p) == 1);
    m17l_rcfg_t man = c;
    man.mode = M17L_RMODE_MANUAL;
    m17l_rpol_set_cfg(&p, &man);
    m17l_rpol_check(&p, &in, &r);
    CHECK(r.pos == 0 && r.pos_hold == M17L_HOLD_MANUAL);
    /* manual reports: a fresh fix and 5 s spacing; no automatic allowance used */
    CHECK(m17l_rpol_manual_ok(&p, &in));
    CHECK(m17l_rpol_commit(&p, M17L_RPOL_MANUAL, in.now_ms) == 0 && m17l_rpol_pos_in_hour(&p) == 1 &&
          p.credit_ms >= credit);
    in = in_at(L.sec + 3, 0, U);
    CHECK(!m17l_rpol_manual_ok(&p, &in));
    in = in_at(L.sec + 6, 0, U);
    CHECK(m17l_rpol_manual_ok(&p, &in));
    in.fix = false;
    CHECK(!m17l_rpol_manual_ok(&p, &in));
    m17l_rcfg_t fx = c;
    fx.mode = M17L_RMODE_FIXED;
    fx.fixed_s = 120;
    m17l_rpol_set_cfg(&p, &fx);
    reset_log(L.t0);
    L.sec = 1000;
    drive(&p, 600, 1500, 0);
    CHECK(L.npos == 5 && L.pos[1] - L.pos[0] == 120);
}

static void test_clock_rollover(void)
{
    m17l_rpol_t p;
    m17l_rcfg_t c = cfg_directed();
    c.devtel = true;
    reset_log(0xFFFFFFFFu - 450000u);                  /* the ms clock wraps 450 s into the run */
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    drive(&p, 1300, 0, U);
    CHECK(L.npos == 5 && L.pos[2] - L.pos[1] == 300 && L.pos[3] - L.pos[2] == 300);
    CHECK(L.ntel == 4 && L.tel[0] == 300 && L.tel[2] - L.tel[1] == 300);
    CHECK(m17l_rpol_pos_in_hour(&p) == 5);
}

static void test_stationary_jitter(void)
{
    m17l_rpol_t p;
    m17l_rcfg_t c = cfg_directed();
    reset_log(0);
    m17l_rpol_init(&p, &c, L.t0, M17L_RPOL_BUCKET);
    srand(7);
    for (uint32_t i = 0; i < 3600; i++, L.sec++)        /* a parked receiver: 0-0.6 m/s noise, random course */
        step(&p, in_at(L.sec, (uint32_t)(rand() % 61), (uint32_t)(rand() % 36000)), NULL);
    CHECK(L.npos == 12);                               /* first + every 300 s; no start, turn or stop events */
    for (unsigned i = 0; i < L.npos; i++)
        CHECK(L.why[i] == M17L_RWHY_FIRST || L.why[i] == M17L_RWHY_PERIODIC);
}

int main(void)
{
    test_defaults_and_first_report();
    test_intervals_by_movement();
    test_turns_spacing_and_duplicates();
    test_gps_loss_stale_and_recovery();
    test_low_battery();
    test_busy_channel_and_pending_voice();
    test_budget_exhaustion_and_recovery();
    test_telemetry_budget_is_separate();
    test_reboot();
    test_reboot_owner_budgets();
    test_config_changes();
    test_clock_rollover();
    test_stationary_jitter();
    printf("m17l_rpol: %d checks, %d failed; state %u bytes\n", checks, fails, (unsigned)sizeof(m17l_rpol_t));
    return fails != 0;
}
