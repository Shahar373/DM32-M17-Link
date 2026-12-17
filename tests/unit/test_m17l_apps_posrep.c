/* SPDX-License-Identifier: MIT */
/* Host tests for automatic position reports in the apps service (firmware/apps/m17l_apps.c, M17L_APPS_POSREP,
 * CONFIG_M17LINK_POSREP). SIMULATION: a fake radio with a synthetic GPS and clock; nothing transmits. */
#include "m17l_apps.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <string.h>

#if !M17L_APPS_POSREP
#error "build with -DM17L_APPS_POSREP=1"
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define BCAST 0xFFFFFFFFFFFFull
#define ME 0x000000123456ull

/* ---- the fake radio ---- */
static struct {
    uint32_t now;
    m17l_posrep_fix_t fix;
    bool have_fix, tx_ok, low, refuse;
    uint32_t next_tok, pending;
    bool result_ready, result_sent;
    unsigned sends;
    uint64_t dst;
    uint8_t type;
    uint8_t data[M17L_VD_MSG_MAX];
    size_t len;
} R;

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    (void)c;
    if (R.refuse || R.pending != 0)
        return 0;
    R.sends++;
    R.dst = dst;
    R.type = type;
    R.len = n < sizeof R.data ? n : sizeof R.data;
    memcpy(R.data, d, R.len);
    R.pending = ++R.next_tok;
    return R.pending;
}

static bool f_result(void *c, uint32_t *tok, bool *sent)
{
    (void)c;
    if (!R.result_ready || R.pending == 0)
        return false;
    *tok = R.pending;
    *sent = R.result_sent;
    R.pending = 0;
    R.result_ready = false;
    return true;
}

static uint64_t f_own(void *c) { (void)c; return ME; }
static uint32_t f_now(void *c) { (void)c; return R.now; }
static bool f_fix(void *c, m17l_posrep_fix_t *o) { (void)c; if (!R.have_fix) return false; *o = R.fix; return true; }
static bool f_tx_ok(void *c) { (void)c; return R.tx_ok && R.pending == 0; }
static bool f_low(void *c) { (void)c; return R.low; }

static m17l_apps_t A;

static void boot(void)
{
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send;
    o.packet_result = f_result;
    o.own = f_own;
    o.now_ms = f_now;
    o.posrep_fix = f_fix;
    o.posrep_tx_ok = f_tx_ok;
    o.battery_low = f_low;
    m17l_apps_init(&A, &o);
}

static void reset_radio(void)
{
    memset(&R, 0, sizeof R);
    R.now = 1000000;
    R.have_fix = true;
    R.tx_ok = true;
    R.fix.valid = true;
    R.fix.from_receiver = true;
    R.fix.lat_e7 = 320000000;
    R.fix.lon_e7 = 348000000;
}

/* advance the clock in 100 ms steps, polling like the UI task, with a GPS that keeps its fix fresh */
static void run_ms(uint32_t ms)
{
    for (uint32_t t = 0; t < ms; t += 100) {
        R.now += 100;
        R.fix.fix_ms = R.now - 200;
        m17l_apps_poll(&A);
    }
}

/* the radio reports the packet in flight as sent (or not) */
static void radio_done(bool sent)
{
    R.result_ready = true;
    R.result_sent = sent;
    R.now += 100;
    m17l_apps_poll(&A);
}

static bool last_is_location(int32_t lat, int32_t lon)
{
    m17l_vd_msg_t m;
    m17l_vd_location_t l;
    if (R.dst != BCAST || R.type != 0x00 || m17l_vd_decode(R.data, R.len, &m) != (int)R.len)
        return false;
    return m17l_vd_get_location(&m, &l) && l.lat_e7 == lat && l.lon_e7 == lon;
}

static void test_off_by_default(void)
{
    reset_radio();
    boot();
    CHECK(A.pr.every == 0 && A.pr.move == 0 && !A.msgr.set.share_location);
    run_ms(120000);
    CHECK(R.sends == 0 && A.pr.last == M17L_POSREP_DISABLED);

    /* sharing alone keeps today's behavior: a report only inside the operator's own voice transmissions */
    A.msgr.set.share_location = true;
    run_ms(120000);
    CHECK(R.sends == 0);

    /* the automatic setting alone does nothing either */
    A.msgr.set.share_location = false;
    m17l_apps_posrep_set(&A, 1, 2);
    run_ms(120000);
    CHECK(R.sends == 0);

    /* out of range reads Off */
    m17l_apps_posrep_set(&A, 99, 99);
    CHECK(A.pr.every == 0 && A.pr.move == 0);
}

static void test_periodic(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 1, 0);         /* every minute, no movement trigger */
    CHECK(m17l_apps_posrep_every_s(1) == 60 && m17l_apps_posrep_move_m(0) == 0);
    run_ms(1100);
    CHECK(R.sends == 1 && last_is_location(320000000, 348000000));
    CHECK(A.pr.last == M17L_POSREP_SEND_FIRST);
    CHECK(A.msgr.n_sent == 0);             /* not an operator message: the sent list is untouched */
    radio_done(true);
    run_ms(58000);
    CHECK(R.sends == 1);
    run_ms(2000);
    CHECK(R.sends == 2 && A.pr.last == M17L_POSREP_SEND_PERIODIC);
    radio_done(true);
    CHECK(A.pr.r.sent == 2 && A.pr.failed == 0);

    /* moving does not matter with the movement trigger off */
    R.fix.lat_e7 += 90000;                  /* 1 km */
    run_ms(30000);
    CHECK(R.sends == 2);

    /* low battery doubles the interval */
    R.low = true;
    run_ms(31000);
    CHECK(R.sends == 2);
    run_ms(60000);
    CHECK(R.sends == 3);
    radio_done(true);
}

static void test_movement(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 0, 2);         /* movement only, 100 m */
    run_ms(1100);
    CHECK(R.sends == 1);
    radio_done(true);
    /* standing still: nothing, however long */
    run_ms(600000);
    CHECK(R.sends == 1);
    /* 111 m: a report, but not within 30 s of the last one */
    R.fix.lat_e7 += 10000;
    R.now = A.pr.r.last_ms + 10000;
    run_ms(10000);
    CHECK(R.sends == 1 && A.pr.last == M17L_POSREP_TOO_SOON);
    run_ms(11000);
    CHECK(R.sends == 2 && A.pr.last == M17L_POSREP_SEND_MOVED && last_is_location(320010000, 348000000));
    radio_done(true);
}

static void test_fix_validity(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 1, 2);

    R.have_fix = false;                     /* no position at all */
    run_ms(5000);
    CHECK(R.sends == 0 && A.pr.last == M17L_POSREP_NO_FIX);

    R.have_fix = true;                      /* a typed-in (fixed) position, or one from a host or DMR */
    R.fix.from_receiver = false;
    run_ms(5000);
    CHECK(R.sends == 0 && A.pr.last == M17L_POSREP_NO_FIX);

    R.fix.from_receiver = true;             /* the receiver lost its fix: no NMEA position for 11 s */
    R.fix.valid = false;
    run_ms(5000);
    CHECK(R.sends == 0);

    /* a valid fix, but old: never sent */
    R.fix.valid = true;
    for (int i = 0; i < 30; i++) {
        R.now += 100;
        R.fix.fix_ms = R.now - 10001;
        m17l_apps_poll(&A);
    }
    CHECK(R.sends == 0 && A.pr.last == M17L_POSREP_STALE && A.pr.r.stale > 0);

    /* fresh again: the first report */
    run_ms(1100);
    CHECK(R.sends == 1 && A.pr.last == M17L_POSREP_SEND_FIRST);
    radio_done(true);
}

static void test_tx_blocked_and_failures(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 1, 0);

    /* the radio may not transmit now (receiving, TX inhibit, another packet): wait, nothing queued */
    R.tx_ok = false;
    run_ms(10000);
    CHECK(R.sends == 0 && A.pr.last == M17L_POSREP_TX_BLOCKED && A.pr.r.blocked > 0);
    R.tx_ok = true;
    run_ms(1100);
    CHECK(R.sends == 1);

    /* the radio did not send it (busy channel, TX timeout): not counted, the next try after 30 s */
    radio_done(false);
    CHECK(A.pr.failed == 1 && A.pr.r.sent == 0 && !A.pr.r.have_last);
    run_ms(29000);
    CHECK(R.sends == 1);
    run_ms(2000);
    CHECK(R.sends == 2 && A.pr.last == M17L_POSREP_SEND_FIRST);
    radio_done(true);
    CHECK(A.pr.r.sent == 1 && A.pr.r.have_last);

    /* the radio refused it outright (send_packet 0): also 30 s */
    run_ms(55000);
    unsigned before = R.sends;
    R.refuse = true;
    run_ms(7000);                           /* the periodic report falls due in here */
    CHECK(R.sends == before && A.pr.failed == 2);
    R.refuse = false;
    run_ms(27000);
    CHECK(R.sends == before);
    run_ms(5000);
    CHECK(R.sends == before + 1);
    radio_done(true);
}

static void test_turning_off_and_reboot(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 1, 2);
    run_ms(1100);
    CHECK(R.sends == 1);

    /* sharing off while a report is with the radio: its result goes nowhere, the last report is forgotten */
    A.msgr.set.share_location = false;
    run_ms(200);
    radio_done(true);
    CHECK(!A.pr.r.have_last && A.pr.tok == 0 && A.pr.last == M17L_POSREP_DISABLED);
    run_ms(120000);
    CHECK(R.sends == 1);

    /* on again: the first report at once */
    A.msgr.set.share_location = true;
    run_ms(1100);
    CHECK(R.sends == 2 && A.pr.last == M17L_POSREP_SEND_FIRST);
    radio_done(true);

    /* a restart: sharing and the automatic setting are both off again */
    boot();
    CHECK(A.pr.every == 0 && A.pr.move == 0 && !A.msgr.set.share_location && A.pr.tok == 0);
    run_ms(120000);
    CHECK(R.sends == 2);
}

static void test_view(void);

int main(void)
{
    test_off_by_default();
    test_periodic();
    test_movement();
    test_fix_validity();
    test_tx_blocked_and_failures();
    test_turning_off_and_reboot();
    test_view();
    printf("m17l_apps_posrep: %d checks, %d failures; sizeof(m17l_apps_posrep_t)=%zu bytes\n", checks, fails,
           sizeof(m17l_apps_posrep_t));
    return fails != 0;
}

static int seen_last, seen_every;
static void kv(void *ctx, const char *k, const char *v)
{
    (void)ctx;
    if (strcmp(k, "posrep.last") == 0 && strcmp(v, "off") == 0)
        seen_last = 1;
    if (strcmp(k, "posrep.every_s") == 0 && strcmp(v, "0") == 0)
        seen_every = 1;
}

static void test_view(void)
{
    reset_radio();
    boot();
    m17l_apps_view(&A, kv, NULL);
    CHECK(seen_last && seen_every);
    CHECK(strcmp(m17l_apps_posrep_name(M17L_POSREP_SEND_MOVED), "send_moved") == 0);
    CHECK(strcmp(m17l_apps_posrep_name(200), "?") == 0);
}
