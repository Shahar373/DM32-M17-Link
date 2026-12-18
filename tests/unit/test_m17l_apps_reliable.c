/* SPDX-License-Identifier: MIT */
/* Host test: GPS reports yield to messages and acknowledgements (M17L_RELIABLE + M17L_APPS_POSREP,
 * docs/protocol/RELIABLE_MESSAGING.md section 6). SIMULATION: a fake radio with one packet slot; nothing transmits. */
#include "m17l_apps.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <string.h>

#if !M17L_APPS_POSREP
#error "build with -DM17L_APPS_POSREP=1"
#endif
#if !M17L_RELIABLE
#error "build with -DM17L_RELIABLE=1"
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define BCAST 0xFFFFFFFFFFFFull
#define ME 0x000000123456ull

/* ---- the fake radio ---- */
static struct {
    uint32_t now;
    m17l_posrep_fix_t fix;
    bool have_fix, tx_ok, refuse;
    uint8_t bat;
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
static uint8_t f_bat(void *c) { (void)c; return R.bat; }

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
    o.battery_level = f_bat;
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
    R.fix.acc_m = M17L_POSREP_ACC_UNKNOWN;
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

#define PEER 0x000000ABCDEFull

static bool is_loc_sent(void) { return R.sends > 0 && R.type == 0x00 && R.dst == BCAST; }

/* A message and a due position report in the same second: the message goes first; the report waits for its first
 * acknowledgement window, then goes; nothing is dropped and the report is not counted as a failure. */
static void test_message_before_report(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    A.msgr.set.ask_receipt = true;
    m17l_apps_posrep_set(&A, 1, 0);                 /* 15 s */
    CHECK(m17l_msgr_send_text(&A.msgr, PEER, "hi", M17L_VIA_PACKET) != 0);
    run_ms(1500);
    CHECK(R.sends == 1 && R.dst == PEER);           /* the message, not the report */
    radio_done(true);
    CHECK(A.msgr.rel.retries == 0);
    run_ms(3000);
    CHECK(R.sends == 1);                            /* waiting for the acknowledgement: the report yields */
    /* the acknowledgement arrives */
    m17l_vd_msg_t k;
    uint8_t b[M17L_VD_MSG_MAX];
    memset(&k, 0, sizeof k);
    m17l_vd_set_ack(&k, A.msgr.sent[0].wire_id, M17L_VD_ACK_OK);
    k.flags = M17L_VD_F_DST;
    k.dst = ME;
    k.id = 77;
    size_t n = m17l_vd_encode(&k, b);
    CHECK(m17l_msgr_rx_packet(&A.msgr, PEER, ME, b, n));
    CHECK(A.msgr.sent[0].state == M17L_MSG_DELIVERED);
    run_ms(3000);
    CHECK(R.sends == 2 && is_loc_sent());           /* now the report goes */
    radio_done(true);
    CHECK(A.pr.failed == 0);
}

/* An incoming message that asks for a receipt while a report is due: the acknowledgement is first on air */
static void test_ack_before_report(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    A.msgr.set.receipts = true;
    m17l_apps_posrep_set(&A, 1, 0);                 /* 15 s */
    m17l_vd_msg_t t;
    uint8_t b[M17L_VD_MSG_MAX];
    memset(&t, 0, sizeof t);
    m17l_vd_set_text(&t, "ping");
    t.id = 5;
    t.flags = M17L_VD_F_ACKREQ | M17L_VD_F_DST;
    t.dst = ME;
    size_t n = m17l_vd_encode(&t, b);
    run_ms(900);
    CHECK(R.sends == 0);                            /* the report is not yet decided (debounce) */
    CHECK(m17l_msgr_rx_packet(&A.msgr, PEER, ME, b, n));
    run_ms(1300);
    CHECK(R.sends >= 1 && R.dst == PEER && R.type == 0x00);   /* the acknowledgement first */
    CHECK(!is_loc_sent());
    radio_done(true);
    run_ms(3000);
    CHECK(R.sends == 2 && is_loc_sent());           /* then the report */
    radio_done(true);
    /* a repeat of the message: acknowledged again, shown once */
    unsigned shown = A.msgr.n_inbox;
    CHECK(m17l_msgr_rx_packet(&A.msgr, PEER, ME, b, n));
    CHECK(A.msgr.n_inbox == shown);
    run_ms(2000);
    CHECK(R.sends == 3 && R.dst == PEER);
    radio_done(true);
}

/* The manual report refuses while a message is pending and works after */
static void test_manual_yields(void)
{
    reset_radio();
    boot();
    A.msgr.set.share_location = true;
    A.msgr.set.ask_receipt = true;
    CHECK(m17l_msgr_send_text(&A.msgr, PEER, "hi", M17L_VIA_PACKET) != 0);
    uint8_t d = m17l_apps_posrep_manual(&A);
    CHECK(d != M17L_POSREP_SEND_MANUAL);
    CHECK(R.sends == 1 && R.dst == PEER);           /* only the message is on air */
}

int main(void)
{
    test_message_before_report();
    test_ack_before_report();
    test_manual_yields();
    printf("m17l_apps_reliable: %d checks, %d failures\n", checks, fails);
    return fails != 0;
}
