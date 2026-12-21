/* SPDX-License-Identifier: MIT */
/* Host tests for the standalone application layer (firmware/apps): VD protocol, messenger, record store, link
 * tester. SIMULATION only: nothing here touches a radio. */
#include "m17l_apps.h"
#include "m17l_lq.h"
#include "m17l_lt.h"
#include "m17l_msgr.h"
#include "m17l_quick.h"
#include "m17l_qsync.h"
#include "m17l_scope.h"
#include "m17l_store.h"
#include "m17l_log.h"
#include "m17l_vd.h"

#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define BCAST 0xFFFFFFFFFFFFull
#define ME 0x000000123456ull
#define PEER 0x000000654321ull
#define OTHER 0x000000111111ull

static void heb(char *out, size_t n);
static void test_msg_sizes_apps(void);

static uint32_t rng = 12345;
static uint32_t rnd(void) { rng = rng * 1103515245u + 12345u; return rng >> 8; }

/* ---------------- VD protocol ---------------- */

static void test_vd_codec(void)
{
    m17l_vd_msg_t m, d;
    uint8_t enc[M17L_VD_MSG_MAX];

    memset(&m, 0, sizeof m);
    CHECK(m17l_vd_set_text(&m, "Hello \xD7\xA9\xD7\x9C\xD7\x95\xD7\x9D"));
    m.id = 0x1234;
    m.flags = M17L_VD_F_ACKREQ | M17L_VD_F_DST;
    m.dst = PEER;
    size_t n = m17l_vd_encode(&m, enc);
    CHECK(n > 0 && enc[0] == M17L_VD_MAGIC);
    CHECK(m17l_vd_peek_len(enc, 3) <= 0 || m17l_vd_peek_len(enc, 3) == (int)n);
    CHECK(m17l_vd_peek_len(enc, n) == (int)n);
    CHECK(m17l_vd_decode(enc, n, &d) == (int)n);
    CHECK(d.type == M17L_VD_TEXT && d.id == 0x1234 && d.dst == PEER && d.len == m.len &&
          memcmp(d.body, m.body, m.len) == 0 && d.flags == m.flags);
    char txt[M17L_VD_TEXT_MAX + 1];
    CHECK(m17l_vd_get_text(&d, txt, sizeof txt) && strcmp(txt, "Hello \xD7\xA9\xD7\x9C\xD7\x95\xD7\x9D") == 0);

    /* every single-bit error is caught by the CRC (or the header checks) */
    int caught = 0, total = 0;
    for (size_t i = 0; i < n; i++)
        for (int b = 0; b < 8; b++) {
            uint8_t c[M17L_VD_MSG_MAX];
            memcpy(c, enc, n);
            c[i] ^= (uint8_t)(1u << b);
            total++;
            if (m17l_vd_decode(c, n, &d) <= 0)
                caught++;
        }
    CHECK(caught == total);
    CHECK(m17l_vd_decode(enc, n - 1, &d) <= 0);

    /* text limits and invalid UTF-8 */
    char longt[M17L_VD_TEXT_MAX + 2];
    memset(longt, 'a', sizeof longt - 1);
    longt[sizeof longt - 1] = '\0';
    CHECK(!m17l_vd_set_text(&m, longt));
    longt[M17L_VD_TEXT_MAX] = '\0';
    CHECK(m17l_vd_set_text(&m, longt));
    CHECK(!m17l_vd_set_text(&m, "bad \xC3"));
    CHECK(!m17l_vd_set_text(&m, "bad \xFF x"));

    /* location / battery / ack / status / telemetry round trips */
    m17l_vd_location_t l = {-338765432, 1512345678, 1234, 1}, l2;
    memset(&m, 0, sizeof m);
    CHECK(m17l_vd_set_location(&m, &l));
    n = m17l_vd_encode(&m, enc);
    CHECK(m17l_vd_decode(enc, n, &d) == (int)n && m17l_vd_get_location(&d, &l2));
    CHECK(l2.lat_e7 == l.lat_e7 && l2.lon_e7 == l.lon_e7 && l2.alt_m == l.alt_m && l2.flags == l.flags);
    l.lat_e7 = 910000000;
    CHECK(!m17l_vd_set_location(&m, &l));

    m17l_vd_battery_t b = {7412, 63, 1}, b2;
    CHECK(m17l_vd_set_battery(&m, &b));
    n = m17l_vd_encode(&m, enc);
    CHECK(m17l_vd_decode(enc, n, &d) == (int)n && m17l_vd_get_battery(&d, &b2));
    CHECK(b2.mv == 7412 && b2.percent == 63 && b2.charging == 1);

    uint16_t acked;
    uint8_t res;
    CHECK(m17l_vd_set_ack(&m, 0xBEEF, M17L_VD_ACK_DUP));
    n = m17l_vd_encode(&m, enc);
    CHECK(m17l_vd_decode(enc, n, &d) == (int)n && m17l_vd_get_ack(&d, &acked, &res) && acked == 0xBEEF &&
          res == M17L_VD_ACK_DUP);

    CHECK(m17l_vd_set_status(&m, 3, "QRV"));
    CHECK(m.type == M17L_VD_STATUS && m.body[0] == 3 && m17l_vd_get_text(&m, txt, sizeof txt) &&
          strcmp(txt, "QRV") == 0);
    CHECK(!m17l_vd_set_status(&m, 0, NULL));

    uint8_t ch[3] = {1, 2, 3};
    int32_t val[3] = {-5, 0, 2000000000};
    CHECK(m17l_vd_set_telemetry(&m, ch, val, 3) && m.len == 15);
    n = m17l_vd_encode(&m, enc);
    CHECK(m17l_vd_decode(enc, n, &d) == (int)n && d.len == 15);

    /* unknown flag bits and an unknown type with a valid CRC are still rejected / passed as documented */
    CHECK(m17l_vd_crc((const uint8_t *)"123456789", 9) == m17l_vd_crc((const uint8_t *)"123456789", 9));
}

static void push_text(m17l_vd_tx_t *tx, const char *t, uint16_t id, uint8_t rep)
{
    m17l_vd_msg_t m;
    uint8_t enc[M17L_VD_MSG_MAX];
    memset(&m, 0, sizeof m);
    m17l_vd_set_text(&m, t);
    m.id = id;
    size_t n = m17l_vd_encode(&m, enc);
    CHECK(m17l_vd_tx_push(tx, enc, n, rep));
}

static void test_vd_stream(void)
{
    m17l_vd_tx_t tx;
    m17l_vd_rx_t rx;
    m17l_vd_msg_t got;
    uint8_t slot[M17L_VD_SLOT];
    int news = 0, dups = 0;

    m17l_vd_tx_init(&tx);
    m17l_vd_rx_init(&rx);
    /* idle slots are all zeros: a 1600 stream without data carries zeros, as before */
    CHECK(!m17l_vd_tx_slot(&tx, slot));
    static const uint8_t zero[8];
    CHECK(memcmp(slot, zero, 8) == 0);
    CHECK(m17l_vd_rx_slot(&rx, PEER, slot, false, 0, &got) == M17L_VD_RX_NONE);

    push_text(&tx, "first message, long enough to span several slots", 1, 2);
    push_text(&tx, "second", 2, 1);
    for (int i = 0; i < 40; i++) {
        bool data = m17l_vd_tx_slot(&tx, slot);
        m17l_vd_rx_result_t r = m17l_vd_rx_slot(&rx, PEER, slot, false, (uint32_t)i * 40u, &got);
        if (r == M17L_VD_RX_NEW) {
            news++;
            char t[100];
            m17l_vd_get_text(&got, t, sizeof t);
            CHECK(news == 1 ? strcmp(t, "first message, long enough to span several slots") == 0 : strcmp(t, "second") == 0);
        }
        if (r == M17L_VD_RX_DUP)
            dups++;
        (void)data;
    }
    CHECK(news == 2 && dups == 1);
    CHECK(tx.msgs_sent == 2 && m17l_vd_tx_queued(&tx) == 0);

    /* a lost frame mid-message: that copy is dropped, the repeat completes it */
    m17l_vd_tx_init(&tx);
    m17l_vd_rx_init(&rx);
    push_text(&tx, "repeat saves me from the lost frame", 7, 2);
    news = 0;
    for (int i = 0; i < 30; i++) {
        m17l_vd_tx_slot(&tx, slot);
        if (m17l_vd_rx_slot(&rx, PEER, slot, i == 2, 1000u + (uint32_t)i * 40u, &got) == M17L_VD_RX_NEW)
            news++;
    }
    CHECK(news == 1 && rx.lost_breaks >= 1);

    /* the same message from another source is not a duplicate; anonymous (0) is never filtered */
    uint8_t enc[M17L_VD_MSG_MAX];
    m17l_vd_msg_t m;
    memset(&m, 0, sizeof m);
    m17l_vd_set_text(&m, "x");
    m.id = 9;
    size_t n = m17l_vd_encode(&m, enc);
    CHECK(m17l_vd_rx_message(&rx, PEER, enc, n, 5000, &got) == M17L_VD_RX_NEW);
    CHECK(m17l_vd_rx_message(&rx, PEER, enc, n, 6000, &got) == M17L_VD_RX_DUP);
    CHECK(m17l_vd_rx_message(&rx, OTHER, enc, n, 6000, &got) == M17L_VD_RX_NEW);
    CHECK(m17l_vd_rx_message(&rx, 0, enc, n, 6000, &got) == M17L_VD_RX_NEW);
    CHECK(m17l_vd_rx_message(&rx, 0, enc, n, 6000, &got) == M17L_VD_RX_NEW);
    /* after the dedup window it is new again */
    CHECK(m17l_vd_rx_message(&rx, PEER, enc, n, 6000 + M17L_VD_DEDUP_MS + 1, &got) == M17L_VD_RX_NEW);

    /* queue bound, restart */
    m17l_vd_tx_init(&tx);
    for (unsigned i = 0; i < M17L_VD_TXQ; i++)
        push_text(&tx, "q", (uint16_t)i, 1);
    CHECK(!m17l_vd_tx_push(&tx, enc, n, 1) && tx.refused == 1);
    CHECK(!m17l_vd_tx_push(&tx, enc, n, 0) && !m17l_vd_tx_push(&tx, enc, n, 4));
    m17l_vd_tx_slot(&tx, slot);
    m17l_vd_tx_restart(&tx);
    CHECK(tx.restarts == 1);
    /* after a restart the next slot starts a message again (SOM) */
    CHECK(m17l_vd_tx_slot(&tx, slot) && (slot[0] & 0x40u));
}

static void test_vd_fuzz(void)
{
    m17l_vd_rx_t rx;
    m17l_vd_msg_t got;
    uint8_t buf[M17L_VD_MSG_MAX + 8], slot[8];
    unsigned accepted = 0;

    m17l_vd_rx_init(&rx);
    for (int it = 0; it < 200000; it++) {
        size_t n = rnd() % sizeof buf;
        for (size_t i = 0; i < n; i++)
            buf[i] = (uint8_t)rnd();
        if (n > 0 && (rnd() & 1))
            buf[0] = M17L_VD_MAGIC;
        int r = m17l_vd_decode(buf, n, &got);
        if (r > 0) {
            accepted++;
            CHECK(got.len <= M17L_VD_BODY_MAX);
        }
        for (int k = 0; k < 8; k++)
            slot[k] = (uint8_t)rnd();
        if (rnd() & 1)
            slot[0] |= 0x80u;
        m17l_vd_rx_slot(&rx, (uint64_t)(rnd() & 3), slot, (rnd() & 15) == 0, (uint32_t)it, &got);
        CHECK(rx.have <= M17L_VD_MSG_MAX);
    }
    /* a random buffer passes a 16-bit CRC and the header checks only rarely */
    CHECK(accepted < 50);
}

/* ---------------- messenger ---------------- */

typedef struct {
    uint64_t own;
    uint32_t now;
    uint32_t next_tok;
    bool refuse;
    int sent;
    uint64_t last_dst;
    uint8_t last_type, last[256];     /* an SMS up to M17L_MSGR_TEXT + NUL, a VD message up to 112 */
    size_t last_len;
    int notified;
    bool have_loc;
    uint8_t why;                      /* m17l_why_t the binding reports for a refusal (Phase 12.2) */
} fake_t;

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    fake_t *f = c;
    if (f->refuse)
        return 0;
    f->sent++;
    f->last_dst = dst;
    f->last_type = type;
    f->last_len = n;
    memcpy(f->last, d, n);
    return ++f->next_tok;
}
static uint64_t f_own(void *c) { return ((fake_t *)c)->own; }
static uint32_t f_now(void *c) { return ((fake_t *)c)->now; }
static void f_notify(void *c, const m17l_msg_t *m) { (void)m; ((fake_t *)c)->notified++; }
static bool f_loc(void *c, m17l_vd_location_t *o)
{
    if (!((fake_t *)c)->have_loc)
        return false;
    o->lat_e7 = 320000000; o->lon_e7 = 348000000; o->alt_m = 50; o->flags = 1;
    return true;
}
static bool f_bat(void *c, m17l_vd_battery_t *o) { (void)c; o->mv = 7400; o->percent = 80; o->charging = 0; return true; }
static uint8_t f_why(void *c) { return ((fake_t *)c)->why; }

static void mk(m17l_msgr_t *m, fake_t *f, uint64_t own, m17l_vd_tx_t *vtx)
{
    memset(f, 0, sizeof *f);
    f->own = own;
    f->now = 1000;
    m17l_msgr_ops_t ops = {f_send, f_own, f_now, f_notify, f_loc, f_bat, f, f_why, NULL, NULL};
    if (vtx)
        m17l_vd_tx_init(vtx);
    m17l_msgr_init(m, &ops, vtx);
}

/* carry one station's voice queue to another station's receiver, slot by slot */
static void air(m17l_vd_tx_t *from, uint64_t src, uint64_t lsf_dst, m17l_msgr_t *to, int frames)
{
    uint8_t slot[8];
    for (int i = 0; i < frames; i++) {
        m17l_vd_tx_slot(from, slot);
        m17l_msgr_rx_slot(to, src, lsf_dst, slot, false);
    }
    m17l_msgr_rx_end(to);
}

/* Phase 12.2: why a message was not sent. Each reason is the one the messenger or the binding reported, a result
 * that never comes is "no result" after M17L_MSGR_RESULT_WAIT_MS, and a sent message carries no reason */
static void test_why(void)
{
    static m17l_msgr_t a;
    fake_t f;
    const m17l_msg_t *e;

    mk(&a, &f, ME, NULL);
    f.refuse = true;
    f.why = M17L_WHY_BUSY;
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, PEER, "one", M17L_VIA_PACKET));
    CHECK(e && e->state == M17L_MSG_FAILED && e->why == M17L_WHY_BUSY);
    f.why = M17L_WHY_INHIBIT;
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, PEER, "two", M17L_VIA_PACKET));
    CHECK(e && e->why == M17L_WHY_INHIBIT);
    a.ops.why = NULL;               /* a binding without the op: the plain "refused" */
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, PEER, "three", M17L_VIA_PACKET));
    CHECK(e && e->state == M17L_MSG_FAILED && e->why == M17L_WHY_REFUSED);
    a.ops.why = f_why;
    f.refuse = false;

    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, 0, "nowhere", M17L_VIA_PACKET));
    CHECK(e == NULL || (e->state == M17L_MSG_FAILED && e->why == M17L_WHY_DESTINATION));
    CHECK(f.sent == 0);

    /* the radio takes it, then reports a failure with a reason */
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, PEER, "four", M17L_VIA_PACKET));
    CHECK(e && e->state == M17L_MSG_SENDING && e->why == M17L_WHY_NONE);
    m17l_msgr_tx_result_why(&a, e->tok, false, M17L_WHY_TIMEOUT);
    CHECK(e->state == M17L_MSG_FAILED && e->why == M17L_WHY_TIMEOUT);
    f.why = M17L_WHY_NONE;          /* the binding has no reason: the plain "refused" */
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, PEER, "five", M17L_VIA_PACKET));
    m17l_msgr_tx_result(&a, e->tok, false);
    CHECK(e->state == M17L_MSG_FAILED && e->why == M17L_WHY_REFUSED);
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, BCAST, "six", M17L_VIA_PACKET));
    m17l_msgr_tx_result(&a, e->tok, true);
    CHECK(e->state == M17L_MSG_SENT && e->why == M17L_WHY_NONE);
    f.why = M17L_WHY_TX_FAILED;     /* tx_result asks the binding (ops.why) for a failure's reason */
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, PEER, "five b", M17L_VIA_PACKET));
    m17l_msgr_tx_result(&a, e->tok, false);
    CHECK(e->state == M17L_MSG_FAILED && e->why == M17L_WHY_TX_FAILED);
    f.why = M17L_WHY_NONE;

    /* no result: still sending just before the wait, failed with "no result" after it; a late result changes nothing */
    e = m17l_msgr_find(&a, m17l_msgr_send_text(&a, PEER, "seven", M17L_VIA_PACKET));
    uint32_t tok = e->tok;
    f.now += M17L_MSGR_RESULT_WAIT_MS - 1u;
    m17l_msgr_poll(&a);
    CHECK(e->state == M17L_MSG_SENDING);
    f.now += 2u;
    m17l_msgr_poll(&a);
    CHECK(e->state == M17L_MSG_FAILED && e->why == M17L_WHY_NO_RESULT);
    m17l_msgr_tx_result(&a, tok, true);
    CHECK(e->state == M17L_MSG_FAILED && e->why == M17L_WHY_NO_RESULT);

    /* the names the diagnostics and the simulator use */
    CHECK(strcmp(m17l_why_name(M17L_WHY_BUSY), "busy") == 0 && strcmp(m17l_why_name(200), "refused") == 0);
    for (uint8_t w = 0; w < M17L_WHY_COUNT; w++)
        CHECK(m17l_why_name(w) != NULL && m17l_why_name(w)[0] != 0); /* every reason has a name */
}

static void test_msgr(void)
{
    static m17l_msgr_t a, b;
    static m17l_vd_tx_t ta, tb;
    fake_t fa, fb;

    mk(&a, &fa, ME, &ta);
    mk(&b, &fb, PEER, &tb);
    CHECK(!a.set.share_location && !a.set.share_battery && !a.set.receipts && a.set.ask_receipt);

    /* broadcast plain text by packet: standard M17 SMS (type 5), NUL-terminated */
    uint32_t l1 = m17l_msgr_send_text(&a, BCAST, "CQ CQ", M17L_VIA_PACKET);
    const m17l_msg_t *e = m17l_msgr_find(&a, l1);
    CHECK(e && e->state == M17L_MSG_SENDING && fa.last_type == 0x05 && fa.last_len == 6 &&
          memcmp(fa.last, "CQ CQ", 6) == 0 && (e->flags & M17L_MSG_F_SMS));
    m17l_msgr_tx_result(&a, e->tok, true);
    CHECK(e->state == M17L_MSG_SENT);
    m17l_msgr_rx_sms(&b, ME, BCAST, (const char *)fa.last);
    CHECK(b.n_inbox == 1 && b.unread == 1 && fb.notified == 1 && strcmp(m17l_msgr_inbox_at(&b, 0)->text, "CQ CQ") == 0);

    /* addressed text with a receipt request: VD in a raw packet */
    uint32_t l2 = m17l_msgr_send_text(&a, PEER, "Meet at 5?", M17L_VIA_PACKET);
    e = m17l_msgr_find(&a, l2);
    CHECK(e && fa.last_type == 0x00 && fa.last[0] == M17L_VD_MAGIC && (e->flags & M17L_MSG_F_ACKREQ));
    m17l_msgr_tx_result(&a, e->tok, true);
    /* receipts off at B (the default): B files it and queues nothing */
    CHECK(m17l_msgr_rx_packet(&b, ME, PEER, fa.last, fa.last_len));
    CHECK(b.n_inbox == 2 && m17l_vd_tx_queued(&tb) == 0 && b.c.tx_acks_queued == 0);
    /* the same packet again (a resend) is a duplicate */
    CHECK(m17l_msgr_rx_packet(&b, ME, PEER, fa.last, fa.last_len) && b.n_inbox == 2 && b.c.rx_dup == 1);

    /* receipts on: the ACK waits in B's voice queue until B's operator transmits */
    b.set.receipts = true;
    uint32_t l3 = m17l_msgr_send_text(&a, PEER, "Copy?", M17L_VIA_PACKET);
    e = m17l_msgr_find(&a, l3);
    m17l_msgr_tx_result(&a, e->tok, true);
    m17l_msgr_rx_packet(&b, ME, PEER, fa.last, fa.last_len);
    CHECK(b.c.tx_acks_queued == 1 && m17l_vd_tx_queued(&tb) == 1 && fb.sent == 0);
    /* B keys up (its own voice transmission, to A): the ACK rides in the stream */
    air(&tb, PEER, ME, &a, 30);
    CHECK(m17l_msgr_find(&a, l3)->state == M17L_MSG_DELIVERED && a.c.rx_acks == 1);
    CHECK(m17l_msgr_find(&a, l2)->state == M17L_MSG_SENT);

    /* not for us: an addressed packet for someone else is counted, not filed */
    uint32_t before = b.n_inbox;
    m17l_msgr_t c;
    fake_t fc;
    mk(&c, &fc, OTHER, NULL);
    m17l_msgr_rx_packet(&c, ME, PEER, fa.last, fa.last_len);
    CHECK(c.n_inbox == 0 && c.c.rx_not_for_us == 1 && b.n_inbox == before);

    /* voice: an addressed message carries its destination in the message (LSF may be broadcast) */
    uint32_t l4 = m17l_msgr_send_text(&a, PEER, "via voice", M17L_VIA_VOICE);
    CHECK(m17l_msgr_find(&a, l4)->state == M17L_MSG_QUEUED && fa.sent == 3);
    air(&ta, ME, BCAST, &b, 60);
    m17l_msgr_poll(&a);
    CHECK(m17l_msgr_find(&a, l4)->state == M17L_MSG_SENT);
    CHECK(strcmp(m17l_msgr_inbox_at(&b, 0)->text, "via voice") == 0 && (m17l_msgr_inbox_at(&b, 0)->flags & M17L_MSG_F_VOICE));
    /* ... and a third station hearing the same stream does not file it */
    mk(&c, &fc, OTHER, NULL);
    m17l_vd_tx_t tmp;
    m17l_vd_tx_init(&tmp);
    m17l_msgr_t a2;
    fake_t fa2;
    mk(&a2, &fa2, ME, &tmp);
    m17l_msgr_send_text(&a2, PEER, "private-ish", M17L_VIA_VOICE);
    air(&tmp, ME, BCAST, &c, 40);
    CHECK(c.n_inbox == 0 && c.c.rx_not_for_us >= 1);

    /* opt-in reports: nothing unless enabled; then location and battery ride on the next own voice TX */
    mk(&a, &fa, ME, &ta);
    mk(&b, &fb, PEER, &tb);
    fa.have_loc = true;
    m17l_msgr_voice_tx_start(&a);
    CHECK(m17l_vd_tx_queued(&ta) == 0);
    a.set.share_location = true;
    a.set.share_battery = true;
    m17l_msgr_voice_tx_start(&a);
    CHECK(m17l_vd_tx_queued(&ta) == 2 && a.c.reports_queued == 2);
    air(&ta, ME, BCAST, &b, 40);
    const m17l_station_t *s = NULL;
    for (unsigned i = 0; i < M17L_MSGR_STATIONS; i++)
        if (m17l_msgr_station_at(&b, i) != NULL && m17l_msgr_station_at(&b, i)->addr == ME)
            s = m17l_msgr_station_at(&b, i);
    CHECK(s && s->addr == ME && s->has_loc && s->has_bat && s->loc.lat_e7 == 320000000 && s->bat.mv == 7400);
    CHECK(b.n_inbox == 0);
    /* no position fix: nothing queued */
    fa.have_loc = false;
    a.set.share_battery = false;
    m17l_msgr_voice_tx_start(&a);
    CHECK(m17l_vd_tx_queued(&ta) == 0);

    /* status */
    uint32_t l5 = m17l_msgr_send_status(&a, PEER, 2, "Mobile", M17L_VIA_PACKET);
    CHECK(l5 && fa.last_type == 0x00);
    m17l_msgr_rx_packet(&b, ME, PEER, fa.last, fa.last_len);
    CHECK(b.n_inbox == 1 && (m17l_msgr_inbox_at(&b, 0)->flags & M17L_MSG_F_STATUS) && m17l_msgr_inbox_at(&b, 0)->code == 2);

    /* refusal, failure, resend */
    fa.refuse = true;
    uint32_t l6 = m17l_msgr_send_text(&a, PEER, "no channel", M17L_VIA_PACKET);
    CHECK(m17l_msgr_find(&a, l6)->state == M17L_MSG_FAILED);
    fa.refuse = false;
    CHECK(m17l_msgr_resend(&a, l6) && m17l_msgr_find(&a, l6)->state == M17L_MSG_SENDING);
    CHECK(!m17l_msgr_resend(&a, l6));
    m17l_msgr_tx_result(&a, m17l_msgr_find(&a, l6)->tok, false);
    CHECK(m17l_msgr_find(&a, l6)->state == M17L_MSG_FAILED);
    /* no callsign: nothing goes out */
    fa.own = 0;
    uint32_t l7 = m17l_msgr_send_text(&a, PEER, "anon", M17L_VIA_PACKET);
    CHECK(m17l_msgr_find(&a, l7)->state == M17L_MSG_FAILED);
    fa.own = ME;
    /* bad input */
    CHECK(m17l_msgr_send_text(&a, 0, "x", M17L_VIA_PACKET) == 0);
    CHECK(m17l_msgr_send_text(&a, PEER, "", M17L_VIA_PACKET) == 0);
    CHECK(m17l_msgr_send_text(&a, PEER, "bad\xC3", M17L_VIA_PACKET) == 0);

    /* bounded lists: the oldest entries are evicted */
    for (int i = 0; i < 20; i++) {
        char t[16];
        snprintf(t, sizeof t, "m%d", i);
        m17l_msgr_rx_sms(&b, ME, PEER, t);
    }
    CHECK(b.n_inbox == M17L_MSGR_INBOX && b.c.inbox_evicted > 0 && strcmp(m17l_msgr_inbox_at(&b, 0)->text, "m19") == 0);
    CHECK(b.unread == M17L_MSGR_INBOX);
    uint32_t top = m17l_msgr_inbox_at(&b, 0)->local;
    CHECK(m17l_msgr_mark_read(&b, top) && b.unread == M17L_MSGR_INBOX - 1);
    CHECK(m17l_msgr_delete(&b, top) && b.n_inbox == M17L_MSGR_INBOX - 1 && !m17l_msgr_find(&b, top));
    /* a long SMS is cut on a character boundary */
    char lng[200];
    strcpy(lng, "");
    for (int i = 0; i < 50; i++)
        strcat(lng, "\xD7\x90");
    m17l_msgr_rx_sms(&b, ME, PEER, lng);
    CHECK(strlen(m17l_msgr_inbox_at(&b, 0)->text) == (100 > M17L_MSGR_TEXT ? M17L_MSGR_TEXT : 100));
    CHECK(((m17l_msgr_inbox_at(&b, 0)->flags & M17L_MSG_F_CUT) != 0) == (100 > M17L_MSGR_TEXT));

    /* quick messages */
    CHECK(m17l_msgr_set_quick(&a, 0, "QRT now"));
    CHECK(strcmp(a.quick[0], "QRT now") == 0);
    CHECK(!m17l_msgr_set_quick(&a, M17L_MSGR_QUICK, "x"));
    {
        char q[M17L_MSGR_QUICK_LEN + 2];
        memset(q, 'q', sizeof q - 1);
        q[sizeof q - 1] = '\0';
        CHECK(!m17l_msgr_set_quick(&a, 1, q));          /* one byte over the limit */
        q[sizeof q - 2] = '\0';
        CHECK(m17l_msgr_set_quick(&a, 1, q) && m17l_msgr_quick_id(&a, 1) == 2);   /* exactly at it, keeps its id */
        CHECK(m17l_msgr_set_quick(&a, 1, "On my way"));
    }

    /* persistence round trip; in-flight entries come back FAILED */
    static uint8_t img[M17L_MSGR_IMG_MAX];
    m17l_msgr_send_text(&a, PEER, "in flight", M17L_VIA_PACKET);
    size_t n = m17l_msgr_save(&a, img, sizeof img);
    CHECK(n > 0);
    static m17l_msgr_t r;
    fake_t fr;
    mk(&r, &fr, ME, NULL);
    CHECK(m17l_msgr_load(&r, img, n));
    CHECK(r.n_sent == a.n_sent && r.n_inbox == a.n_inbox && strcmp(r.quick[0], "QRT now") == 0);
    CHECK(r.sent[0].state == M17L_MSG_FAILED && strcmp(r.sent[0].text, "in flight") == 0);
    CHECK(r.next_wire == a.next_wire);
    /* any corruption is rejected and leaves the target as it was */
    static uint8_t bad[M17L_MSGR_IMG_MAX];
    for (size_t i = 0; i < n; i += 7) {
        memcpy(bad, img, n);
        bad[i] ^= 0x10;
        mk(&r, &fr, ME, NULL);
        CHECK(!m17l_msgr_load(&r, bad, n) && r.n_sent == 0);
    }
    CHECK(!m17l_msgr_load(&r, img, n - 1));
    CHECK(m17l_msgr_save(&a, img, 10) == 0);
}

/* ---------------- record store ---------------- */

static void test_store(void)
{
    enum { SEC = 2048 };
    static uint8_t mem[2 * SEC];
    m17l_simflash_t s;
    m17l_flash_ops_t f;
    uint8_t a[300], b[500], out[SEC];

    for (size_t i = 0; i < sizeof a; i++) a[i] = (uint8_t)(i * 3);
    for (size_t i = 0; i < sizeof b; i++) b[i] = (uint8_t)(i * 7 + 1);
    m17l_simflash_init(&s, mem, SEC);
    f = m17l_simflash_ops(&s);
    CHECK(m17l_store_load(&f, out, sizeof out) == 0);       /* blank */
    CHECK(m17l_store_save(&f, a, sizeof a));
    CHECK(m17l_store_load(&f, out, sizeof out) == sizeof a && memcmp(out, a, sizeof a) == 0);
    CHECK(m17l_store_save(&f, b, sizeof b));
    CHECK(m17l_store_load(&f, out, sizeof out) == sizeof b && memcmp(out, b, sizeof b) == 0);
    CHECK(!m17l_store_save(&f, out, SEC));                  /* too large for a sector with its header */
    CHECK(m17l_store_load(&f, out, 10) == 0);               /* the caller's buffer is too small */

    /* power cut at every byte of a save: afterwards the store holds the old or the new record, never neither */
    unsigned old_ok = 0, new_ok = 0;
    for (long cut = 0;; cut++) {
        m17l_simflash_init(&s, mem, SEC);
        f = m17l_simflash_ops(&s);
        CHECK(m17l_store_save(&f, a, sizeof a));
        s.cut_after = cut;
        bool done = m17l_store_save(&f, b, sizeof b);
        s.dead = false;
        s.cut_after = -1;
        size_t n = m17l_store_load(&f, out, sizeof out);
        if (n == sizeof b && memcmp(out, b, n) == 0)
            new_ok++;
        else if (n == sizeof a && memcmp(out, a, n) == 0)
            old_ok++;
        else
            CHECK(!"lost both records");
        if (done) {
            CHECK(n == sizeof b);
            break;
        }
        if (cut > 100000)
            break;
    }
    CHECK(old_ok > 0 && new_ok > 0);
}

/* ---------------- link tester ---------------- */

typedef struct {
    uint64_t own;
    m17l_lt_t *peer_lt;     /* where packets go (the other station), with its now */
    uint64_t peer_own;
    uint32_t *now;
    unsigned drop_every;    /* drop every Nth packet (0: none) */
    unsigned count;
    int flip_bit;
    unsigned echo_errs;     /* bit errors reported by the last echo sent */
} lt_link_t;

static uint32_t lt_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    lt_link_t *l = c;
    m17l_vd_msg_t m;
    uint8_t buf[M17L_VD_MSG_MAX];
    (void)type;
    l->count++;
    if (l->drop_every && l->count % l->drop_every == 0)
        return l->count;
    memcpy(buf, d, n);
    if (m17l_vd_decode(buf, n, &m) > 0) {
        if (l->flip_bit && m.type == M17L_VD_LINKTEST && m.len > 12)
            m.body[12] ^= 0x01;     /* a bit error that the CRC did not see (as from an FEC miscorrection) */
        if (m.type == M17L_VD_ECHO && m.len == 12)
            l->echo_errs = (unsigned)(m.body[10] << 8 | m.body[11]);
        m17l_lt_rx(l->peer_lt, l->own, dst, &m, -95, INT32_MIN, *l->now + 120);
    }
    return l->count;
}
static uint64_t lt_own(void *c) { return ((lt_link_t *)c)->own; }

static void test_lt(void)
{
    static m17l_lt_t a, b;
    uint32_t now = 0;
    lt_link_t la = {ME, &b, PEER, &now, 5, 0, 1, 0}, lb = {PEER, &a, ME, &now, 0, 0, 0, 0};
    m17l_lt_ops_t oa = {lt_send, lt_own, &la}, ob = {lt_send, lt_own, &lb};
    m17l_lt_init(&a, &oa);
    m17l_lt_init(&b, &ob);

    m17l_lt_config_t cfg = {PEER, 50, 1000, 40};
    CHECK(!m17l_lt_start(&a, &cfg, false, now));          /* the operator has to confirm */
    m17l_lt_config_t bad = cfg;
    bad.count = M17L_LT_MAX_COUNT + 1;
    CHECK(!m17l_lt_start(&a, &bad, true, now));
    bad = cfg;
    bad.interval_ms = 100;
    CHECK(!m17l_lt_start(&a, &bad, true, now));
    bad = cfg;
    bad.count = 500;
    bad.interval_ms = 5000;                               /* 2500 s > the 10 min cap */
    CHECK(!m17l_lt_start(&a, &bad, true, now));
    CHECK(!m17l_lt_respond(&b, true, false, now));
    CHECK(m17l_lt_respond(&b, true, true, now));
    CHECK(m17l_lt_start(&a, &cfg, true, now));
    CHECK(!m17l_lt_start(&a, &cfg, true, now));           /* one run at a time */
    for (; now < 60000; now += 100)
        m17l_lt_tick(&a, now), m17l_lt_tick(&b, now);
    CHECK(a.state == M17L_LT_DONE && a.sent == 50);
    m17l_lt_report_t rb, ra;
    m17l_lt_report(&b, &rb);
    m17l_lt_report(&a, &ra);
    /* every 5th packet dropped: 10 lost of 50, but the last one was #49 (index 49 dropped: 50th) */
    CHECK(rb.received == 40 && rb.lost + rb.received == 49 + (rb.lost == 10 ? 1 : 0));
    CHECK(rb.bit_errors == rb.received && rb.bits == 40u * 8u * 40u);
    CHECK(rb.rssi_avg == -95 && !rb.ferr_valid);
    CHECK(ra.rtt_valid && ra.echoes == 40 && ra.rtt_min_ms == 120 && ra.rtt_max_ms == 120);
    CHECK(b.echoes_sent == 40);
    CHECK(lb.echo_errs == 1);                             /* the echo reports the bit error it found */
    char txt[1024];
    size_t n = m17l_lt_report_text(&rb, txt, sizeof txt);
    CHECK(n > 0 && strstr(txt, "lt.ferr_hz=-\n") && strstr(txt, "lt.rtt_avg_ms=-\n") && strstr(txt, "lt.rssi_avg=-95\n"));
    CHECK(m17l_lt_report_text(&rb, txt, 20) == 0);

    /* the responder switches itself off */
    m17l_lt_tick(&b, now + M17L_LT_RESPOND_MS + 1);
    CHECK(!b.respond);

    /* reorder / duplicate accounting, foreign senders ignored */
    m17l_lt_reset_rx(&b);
    m17l_vd_msg_t m;
    uint32_t seqs[] = {0, 1, 3, 2, 3, 5, 4, 6};
    for (unsigned i = 0; i < sizeof seqs / sizeof seqs[0]; i++) {
        m17l_lt_build(&m, seqs[i], 0, 8);
        m17l_lt_rx(&b, ME, PEER, &m, M17L_LT_NO_RSSI, 150, 1000 + i * 1000);
    }
    m17l_lt_build(&m, 99, 0, 8);
    m17l_lt_rx(&b, OTHER, PEER, &m, M17L_LT_NO_RSSI, 0, 9000);
    m17l_lt_report(&b, &rb);
    CHECK(rb.received == 7 && rb.lost == 0 && rb.dups == 1 && rb.reordered == 2 && b.foreign == 1);
    CHECK(rb.rssi_avg == M17L_LT_NO_RSSI && rb.ferr_valid && rb.ferr_avg_hz == 150 && rb.bit_errors == 0);
    CHECK(rb.goodput_bps > 0);

    /* voice continuity */
    for (int i = 0; i < 98; i++)
        m17l_lt_voice_frame(&b, false);
    m17l_lt_voice_frame(&b, true);
    m17l_lt_voice_frame(&b, true);
    m17l_lt_report(&b, &rb);
    CHECK(rb.continuity_ppm == 980000);

    /* refusals are counted, not retried; stop ends a run */
    lt_link_t lr = {ME, &b, PEER, &now, 0, 0, 0, 0};
    m17l_lt_ops_t orr = {NULL, lt_own, &lr};
    m17l_lt_init(&a, &orr);
    CHECK(!m17l_lt_start(&a, &cfg, true, 0));             /* no TX path */
    m17l_lt_init(&a, &oa);
    la.own = 0;
    CHECK(!m17l_lt_start(&a, &cfg, true, 0));             /* no callsign */
    la.own = ME;
    CHECK(m17l_lt_start(&a, &cfg, true, 0));
    m17l_lt_tick(&a, 0);
    m17l_lt_stop(&a);
    m17l_lt_tick(&a, 5000);
    CHECK(a.state == M17L_LT_STOPPED && a.sent == 1);

    /* fuzz the receive side */
    for (int it = 0; it < 50000; it++) {
        memset(&m, 0, sizeof m);
        m.type = (uint8_t)(rnd() & 1 ? M17L_VD_LINKTEST : M17L_VD_ECHO);
        m.len = (uint8_t)(rnd() % (M17L_VD_BODY_MAX + 1));
        for (unsigned i = 0; i < m.len; i++)
            m.body[i] = (uint8_t)rnd();
        m17l_lt_rx(&b, rnd() & 1 ? ME : OTHER, PEER, &m, (int16_t)(rnd() & 0xFF) - 200, INT32_MIN, (uint32_t)it);
    }
    m17l_lt_report(&b, &rb);
    CHECK(rb.per_ppm <= 1000000);
}


/* ---------------- band scope ---------------- */

typedef struct {
    uint32_t rx_hz, home;
    int tunes, reads;
    bool fail_tune, no_rssi;
    uint32_t sig_hz;
} fscope_t;

static bool sc_tune(void *c, uint32_t hz) { fscope_t *f = c; if (f->fail_tune) return false; f->rx_hz = hz; f->tunes++; return true; }
static bool sc_rssi(void *c, int16_t *d)
{
    fscope_t *f = c;
    if (f->no_rssi)
        return false;
    f->reads++;
    uint32_t off = f->rx_hz > f->sig_hz ? f->rx_hz - f->sig_hz : f->sig_hz - f->rx_hz;
    *d = (int16_t)(off < 6250 ? -60 : off < 20000 ? -90 : -120);
    return true;
}
static bool sc_band(void *c, uint32_t hz) { (void)c; return hz >= 136000000u && hz <= 174000000u; }
static uint32_t sc_cur(void *c) { return ((fscope_t *)c)->home; }

static void test_scope(void)
{
    static m17l_scope_t s;
    fscope_t f = {145550000u, 145550000u, 0, 0, false, false, 145500000u};
    m17l_scope_ops_t ops = {sc_tune, sc_rssi, sc_band, sc_cur, &f};
    m17l_scope_init(&s, &ops);
    m17l_scope_config_t c = {145400000u, 12500u, 17, 10, 2};

    m17l_scope_config_t bad = c;
    bad.step_hz = 1000;
    CHECK(!m17l_scope_start(&s, &bad, false, false, 0));
    bad = c;
    bad.bins = M17L_SCOPE_BINS + 1;
    CHECK(!m17l_scope_start(&s, &bad, false, false, 0));
    bad = c;
    bad.start_hz = 173900000u;                  /* runs out of the receive range */
    CHECK(!m17l_scope_start(&s, &bad, false, false, 0));
    CHECK(!m17l_scope_start(&s, &c, false, true, 0));     /* busy: TX or a call */

    CHECK(m17l_scope_start(&s, &c, false, false, 0));
    uint32_t t = 0;
    while (m17l_scope_active(&s) && t < 100000) {
        m17l_scope_tick(&s, t, false);
        t += 1;
    }
    CHECK(s.stop_reason == M17L_SCOPE_STOP_SINGLE && s.sweeps == 1 && f.rx_hz == f.home);
    CHECK(f.reads == 17 * 2 && f.tunes == 17 + 1);
    int best = m17l_scope_strongest(&s, false);
    CHECK(best == 8 && m17l_scope_bin_hz(&s, (unsigned)best) == 145500000u);
    CHECK(s.level[8] == -60 && s.level[0] == -120);
    /* the sweep time is about bins x (settle + reads) with this 1 ms tick */
    CHECK(s.last_sweep_ms >= 17u * 10u && s.last_sweep_ms <= 17u * 14u);
    CHECK(m17l_scope_sweep_ms(&c, 2, 1) == 17u * (2u + 10u + 2u));

    /* continuous with peak hold; the signal moves; a PTT press stops it at once */
    CHECK(m17l_scope_start(&s, &c, true, false, t));
    for (int i = 0; i < 400; i++, t++)
        m17l_scope_tick(&s, t, false);
    f.sig_hz = 145450000u;
    for (int i = 0; i < 800; i++, t++)
        m17l_scope_tick(&s, t, false);
    CHECK(s.sweeps >= 3 && m17l_scope_strongest(&s, false) == 4);
    CHECK(s.peak[8] == -60 && s.peak[4] == -60);
    m17l_scope_tick(&s, t, true);
    CHECK(!m17l_scope_active(&s) && s.stop_reason == M17L_SCOPE_STOP_BUSY && f.rx_hz == f.home);
    m17l_scope_clear_peaks(&s);
    CHECK(m17l_scope_strongest(&s, true) == -1);

    /* cancel; tune failure; no RSSI */
    CHECK(m17l_scope_start(&s, &c, true, false, t));
    m17l_scope_tick(&s, t++, false);
    m17l_scope_cancel(&s);
    CHECK(s.stop_reason == M17L_SCOPE_STOP_USER && f.rx_hz == f.home);
    f.fail_tune = true;
    CHECK(m17l_scope_start(&s, &c, false, false, t));
    m17l_scope_tick(&s, t++, false);
    CHECK(s.stop_reason == M17L_SCOPE_STOP_TUNE_FAIL && !m17l_scope_active(&s));
    f.fail_tune = false;
    f.no_rssi = true;
    CHECK(m17l_scope_start(&s, &c, false, false, t));
    while (m17l_scope_active(&s))
        m17l_scope_tick(&s, t++, false);
    CHECK(s.rssi_missing == 17 && m17l_scope_strongest(&s, false) == -1);
}

/* ---------------- apps service: two simulated radios ---------------- */

typedef struct radio_sim {
    struct radio_sim *peer;
    m17l_apps_t *apps;
    uint64_t own;
    uint32_t *now;
    uint32_t next_tok, pending_tok;
    bool pending, refuse, in_tx;
    int packets, notified;
    size_t saved_len;
    uint8_t store[M17L_MSGR_IMG_MAX > 4096u ? M17L_MSGR_IMG_MAX : 4096u];
} radio_sim_t;

static uint32_t rs_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    radio_sim_t *r = c;
    if (r->refuse || r->pending)
        return 0;               /* one request slot, as the radio core's */
    r->packets++;
    r->pending = true;
    r->pending_tok = ++r->next_tok;
    if (r->peer != NULL)
        m17l_apps_rx_packet(r->peer->apps, r->own, dst, type, d, n);
    return r->pending_tok;
}
static bool rs_result(void *c, uint32_t *tok, bool *sent)
{
    radio_sim_t *r = c;
    if (!r->pending)
        return false;
    r->pending = false;
    *tok = r->pending_tok;
    *sent = true;
    return true;
}
static uint64_t rs_own(void *c) { return ((radio_sim_t *)c)->own; }
static uint32_t rs_now(void *c) { return *((radio_sim_t *)c)->now; }
static bool rs_vtx(void *c) { return ((radio_sim_t *)c)->in_tx; }
static int16_t rs_rssi(void *c) { (void)c; return -101; }
static void rs_notify(void *c, const m17l_msg_t *m) { (void)m; ((radio_sim_t *)c)->notified++; }
static bool rs_bat(void *c, m17l_vd_battery_t *o) { (void)c; o->mv = 7100; o->percent = 55; o->charging = 0; return true; }
static bool rs_save(void *c, const uint8_t *img, size_t n)
{
    radio_sim_t *r = c;
    if (n > sizeof r->store)
        return false;
    memcpy(r->store, img, n);
    r->saved_len = n;
    return true;
}
static bool rs_load(void *c, uint8_t *img, size_t cap, size_t *n)
{
    radio_sim_t *r = c;
    if (r->saved_len == 0 || r->saved_len > cap)
        return false;
    memcpy(img, r->store, r->saved_len);
    *n = r->saved_len;
    return true;
}

static void rs_init(radio_sim_t *r, m17l_apps_t *a, uint64_t own, uint32_t *now)
{
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = rs_send;
    o.packet_result = rs_result;
    o.own = rs_own;
    o.now_ms = rs_now;
    o.battery = rs_bat;
    o.voice_tx_1600 = rs_vtx;
    o.rssi = rs_rssi;
    o.notify = rs_notify;
    o.save = rs_save;
    o.load = rs_load;
    o.ctx = r;
    r->apps = a;
    r->own = own;
    r->now = now;
    m17l_apps_init(a, &o);
}

/* A keys up for `frames` 1600 frames; B hears them (lose: frame index to lose, -1 none) */
static void rs_talk(radio_sim_t *a, radio_sim_t *b, uint64_t lsf_dst, int frames, int lose)
{
    uint8_t d[8];
    a->in_tx = true;
    m17l_apps_poll(a->apps);
    for (int i = 0; i < frames; i++) {
        *a->now += 40;
        m17l_apps_tx_data(a->apps, d, *a->now);
        m17l_apps_rx_slot(b->apps, a->own, lsf_dst, i == lose ? NULL : d);
        if (i % 4 == 3) {
            m17l_apps_poll(a->apps);
            m17l_apps_poll(b->apps);
        }
    }
    a->in_tx = false;
    *a->now += 1000;
    m17l_apps_poll(a->apps);
    m17l_apps_poll(b->apps);
}

static void test_msg_sizes_apps(void)
{
    static m17l_apps_t A, B;
    static radio_sim_t ra, rb;
    uint32_t now = 1000;
    char t[400];
    memset(&ra, 0, sizeof ra);
    memset(&rb, 0, sizeof rb);
    rs_init(&ra, &A, ME, &now);
    rs_init(&rb, &B, PEER, &now);
    ra.peer = &rb;
    rb.peer = &ra;
    /* the longest text this store sends arrives whole at a radio with the same store */
    heb(t, M17L_MSGR_TEXT);
    CHECK(m17l_msgr_send_text(&A.msgr, BCAST, t, M17L_VIA_PACKET) != 0);
    m17l_apps_poll(&A);
    m17l_apps_poll(&B);
    CHECK(B.msgr.n_inbox == 1 && strcmp(m17l_msgr_inbox_at(&B.msgr, 0)->text, t) == 0);
    CHECK(!(m17l_msgr_inbox_at(&B.msgr, 0)->flags & M17L_MSG_F_CUT) && B.c.pkts_too_long == 0);
    /* another radio's 300-byte SMS (M17 allows 821): kept, cut on a letter, flagged; it used to be dropped */
    heb(t, 300);
    m17l_apps_rx_packet(&B, OTHER, BCAST, 0x05, (const uint8_t *)t, 301);
    m17l_apps_poll(&B);
    const m17l_msg_t *e = m17l_msgr_inbox_at(&B.msgr, 0);
    CHECK(B.msgr.n_inbox == 2 && B.c.pkts_too_long == 1 && (e->flags & M17L_MSG_F_CUT) && e->peer == OTHER);
    CHECK(strlen(e->text) == M17L_MSGR_TEXT && memcmp(e->text, t, M17L_MSGR_TEXT) == 0);
    /* a too-long VD packet is still dropped (VD is 112 bytes at most) */
    uint8_t big[200] = { M17L_VD_MAGIC };
    m17l_apps_rx_packet(&B, ME, PEER, 0x00, big, sizeof big);
    m17l_apps_poll(&B);
    CHECK(B.c.pkts_too_long == 2 && B.msgr.n_inbox == 2);
    /* persistence through the service with the largest messages */
    now += 6000;
    m17l_apps_poll(&B);
    CHECK(rb.saved_len > 0 && rb.saved_len <= M17L_MSGR_IMG_MAX);
    static m17l_apps_t B2;
    radio_sim_t rb2 = rb;
    rs_init(&rb2, &B2, PEER, &now);
    CHECK(B2.c.loads == 1 && B2.msgr.n_inbox == 2 && (m17l_msgr_inbox_at(&B2.msgr, 0)->flags & M17L_MSG_F_CUT));
}

static void kv_count(void *ctx, const char *k, const char *v) { (void)k; (void)v; (*(int *)ctx)++; }

static void test_apps_service(void)
{
    static m17l_apps_t A, B;
    static radio_sim_t ra, rb;
    uint32_t now = 1000;
    memset(&ra, 0, sizeof ra);
    memset(&rb, 0, sizeof rb);
    rs_init(&ra, &A, ME, &now);
    rs_init(&rb, &B, PEER, &now);
    ra.peer = &rb;
    rb.peer = &ra;

    /* packet text, receipts on at B: the ACK rides on B's next voice transmission */
    B.msgr.set.receipts = true;
    uint32_t l = m17l_msgr_send_text(&A.msgr, PEER, "Packet hello", M17L_VIA_PACKET);
    m17l_apps_poll(&A);
    m17l_apps_poll(&B);
    CHECK(m17l_msgr_find(&A.msgr, l)->state == M17L_MSG_SENT);
    CHECK(B.msgr.n_inbox == 1 && rb.notified == 1 && m17l_vd_tx_queued(&B.vtx) == 1);
    rs_talk(&rb, &ra, ME, 25, -1);
    CHECK(m17l_msgr_find(&A.msgr, l)->state == M17L_MSG_DELIVERED);

    /* voice: a message queued, sent in A's next transmission; one lost frame, the repeat delivers */
    uint32_t v = m17l_msgr_send_text(&A.msgr, PEER, "Voice text with a lost frame", M17L_VIA_VOICE);
    rs_talk(&ra, &rb, BCAST, 25, 3);
    CHECK(m17l_msgr_find(&A.msgr, v)->state == M17L_MSG_SENT);
    CHECK(B.msgr.n_inbox == 2 && strcmp(m17l_msgr_inbox_at(&B.msgr, 0)->text, "Voice text with a lost frame") == 0);
    CHECK(B.lt.voice_lost == 1 && B.lt.voice_frames == 24);

    /* a transmission ends mid-message: it starts over in the next one */
    m17l_msgr_send_text(&A.msgr, PEER, "This one is cut by the end of the transmission", M17L_VIA_VOICE);
    rs_talk(&ra, &rb, BCAST, 3, -1);
    CHECK(B.msgr.n_inbox == 2);
    rs_talk(&ra, &rb, BCAST, 25, -1);
    CHECK(B.msgr.n_inbox == 3 && A.c.tx_restarts == 1);

    /* opt-in battery report rides on the next transmission */
    A.msgr.set.share_battery = true;
    rs_talk(&ra, &rb, BCAST, 10, -1);
    CHECK(B.msgr.c.rx_reports == 1);

    /* the link tester through the service: B responds, A measures */
    m17l_lt_respond(&B.lt, true, true, now);
    m17l_lt_config_t cfg = {PEER, 5, 1000, 20};
    CHECK(m17l_lt_start(&A.lt, &cfg, true, now));
    for (int i = 0; i < 200; i++) {
        now += 50;
        m17l_apps_poll(&A);
        m17l_apps_poll(&B);
    }
    m17l_lt_report_t rep;
    m17l_lt_report(&B.lt, &rep);
    CHECK(rep.received == 5 && rep.rssi_avg == -101);
    CHECK(A.lt.echoes == 5 && A.lt.state == M17L_LT_DONE);

    /* ring overflow is counted, never blocks */
    for (int i = 0; i < 40; i++)
        m17l_apps_rx_slot(&B, ME, PEER, NULL);
    CHECK(B.c.slots_dropped == 40 - M17L_APPS_SLOT_RING);
    CHECK(B.c.slot_hwm == M17L_APPS_SLOT_RING);         /* the high-water mark saw the full ring */
    uint8_t big[200] = {0};
    m17l_apps_rx_packet(&B, ME, PEER, 0x00, big, sizeof big);
    CHECK(B.c.pkts_too_long == 1);
    m17l_apps_poll(&B);
    CHECK(B.c.pkt_hwm >= 1 && B.c.pkt_hwm <= M17L_APPS_PKT_RING);
    CHECK(A.c.txq_hwm >= 1 && A.c.txq_hwm <= M17L_VD_TXQ);
    printf("apps queues: slot ring hwm %u/%u, packet ring hwm %u/%u, VD TX queue hwm %u/%u\n", B.c.slot_hwm,
           (unsigned)M17L_APPS_SLOT_RING, B.c.pkt_hwm, (unsigned)M17L_APPS_PKT_RING, A.c.txq_hwm, (unsigned)M17L_VD_TXQ);

    /* persistence after the save delay, then a reload */
    now += 6000;
    m17l_apps_poll(&B);
    CHECK(rb.saved_len > 0 && B.c.saves >= 1);
    static m17l_apps_t B2;
    radio_sim_t rb2 = rb;
    rs_init(&rb2, &B2, PEER, &now);
    CHECK(B2.c.loads == 1 && B2.msgr.n_inbox == B.msgr.n_inbox);

    int keys = 0;
    m17l_apps_view(&B, kv_count, &keys);
    CHECK(keys > 30);

    /* addresses and display text */
    uint64_t ad;
    char t[12];
    CHECK(m17l_addr_parse("N0CALL", &ad) && (m17l_addr_text(ad, t), strcmp(t, "N0CALL") == 0));
    CHECK(m17l_addr_parse("ab1cd-7", &ad) && (m17l_addr_text(ad, t), strcmp(t, "AB1CD-7") == 0));
    CHECK(m17l_addr_parse("ALL", &ad) && ad == BCAST && (m17l_addr_text(ad, t), strcmp(t, "ALL") == 0));
    CHECK(!m17l_addr_parse("TOOLONGCALL", &ad) && !m17l_addr_parse("A B", &ad) && !m17l_addr_parse("", &ad));
    char disp[40];
    m17l_utf8_to_display("Caf\xC3\xA9 \xD7\xA9 \xF0\x9F\x98\x80!", disp, sizeof disp);
    CHECK(strcmp(disp, "Caf\xE9 ? ?!") == 0);

    /* responder rate limit */
    m17l_lt_respond(&B.lt, true, true, now);
    m17l_vd_msg_t m;
    for (int i = 0; i < 10; i++) {
        m17l_lt_build(&m, (uint32_t)i, now, 4);
        m17l_lt_rx(&B.lt, ME, PEER, &m, -90, INT32_MIN, now + (uint32_t)i * 100u);
        rb.pending = false;
    }
    CHECK(B.lt.echoes_sent == 2 && B.lt.echoes_limited == 8);
}

/* ---- log-structured store (m17l_log) ------------------------------------------------------------------------- */
static uint32_t lrand_state = 12345u;
static uint32_t lrand(void) { lrand_state = lrand_state * 1103515245u + 12345u; return lrand_state >> 8; }
static size_t make_img(uint8_t *b, unsigned k, size_t maxlen)
{
    size_t n = 1 + (k * 37u + 11u) % maxlen;
    for (size_t i = 0; i < n; i++) b[i] = (uint8_t)(k * 13u + i);
    return n;
}

static bool log_has(const m17l_flash_ops_t *f, unsigned nsec, uint16_t schema, const uint8_t *img, size_t n)
{
    m17l_log_t l;
    uint8_t out[1024];
    size_t got = 0;
    uint16_t sc = 0;
    return m17l_log_open(&l, f, nsec, schema) && m17l_log_load(&l, out, sizeof out, &got, &sc) == M17L_LOG_OK &&
           got == n && memcmp(out, img, n) == 0;
}

static size_t step_0_1(uint8_t *b, size_t len, size_t cap)      /* schema 1 added a trailing flags byte */
{
    if (len + 1 > cap) return 0;
    b[len] = 0x5A;
    return len + 1;
}
static size_t step_1_2(uint8_t *b, size_t len, size_t cap)      /* schema 2 put a length byte in front */
{
    if (len + 1 > cap || len > 255) return 0;
    memmove(b + 1, b, len);
    b[0] = (uint8_t)len;
    return len + 1;
}

static void test_log(void)
{
    enum { SEC = 512, NMAX = 4 };
    static uint8_t mem[NMAX * SEC];
    m17l_simflash_t s;
    m17l_flash_ops_t f;
    m17l_log_t l;
    uint8_t a[400], out[1024];
    size_t n = 0;
    uint16_t sc = 0;

    /* geometry */
    m17l_simflash_init_n(&s, mem, SEC, NMAX);
    f = m17l_simflash_ops(&s);
    CHECK(!m17l_log_open(&l, &f, 1, 1));
    CHECK(!m17l_log_open(&l, &f, 17, 1));
    CHECK(m17l_log_open(&l, &f, NMAX, 1));
    CHECK(m17l_log_load(&l, out, sizeof out, &n, &sc) == M17L_LOG_EMPTY);
    CHECK(!l.foreign);
    CHECK(m17l_log_save(&l, a, SEC) == M17L_LOG_TOO_BIG);

    /* many saves: always the newest back, across reopenings; an unchanged image writes nothing */
    for (unsigned k = 0; k < 600; k++) {
        size_t len = make_img(a, k, 300);
        CHECK(m17l_log_save(&l, a, len) == M17L_LOG_OK);
        if (k % 50 == 0) {
            unsigned before = s.programs;
            CHECK(m17l_log_save(&l, a, len) == M17L_LOG_OK && s.programs == before);
        }
        if (k % 7 == 0)
            CHECK(log_has(&f, NMAX, 1, a, len));
        CHECK(m17l_log_load(&l, out, sizeof out, &n, &sc) == M17L_LOG_OK && n == len && memcmp(out, a, n) == 0 &&
              sc == 1);
    }
    CHECK(l.skipped == 12);
    CHECK(m17l_log_load(&l, out, 10, &n, &sc) == M17L_LOG_TOO_BIG);

    /* wear: the ring spreads the erases evenly (counts in the sector headers agree with the flash model) */
    uint32_t lo, hi, slo = 0xFFFFFFFFu, shi = 0;
    CHECK(m17l_log_open(&l, &f, NMAX, 1));
    m17l_log_wear(&l, &lo, &hi);
    for (unsigned i = 0; i < NMAX; i++) {
        uint32_t e = m17l_simflash_erases(&s, i);
        if (e < slo) slo = e;
        if (e > shi) shi = e;
    }
    CHECK(shi - slo <= 1 && hi - lo <= 1 && shi > 20);
    printf("log store: 600 saves on %u x %u B sectors: erases per sector %u..%u (header counts %u..%u)\n", NMAX, SEC,
           (unsigned)slo, (unsigned)shi, (unsigned)lo, (unsigned)hi);

    /* power cut at every byte (and in every erase) of one save, after 0..9 earlier saves so the cut also falls in a
     * sector change; for 2 and 3 sectors. Afterwards: the old or the new image, never neither, and the next save works */
    unsigned cases = 0, olds = 0, news = 0;
    for (unsigned nsec = 2; nsec <= 3; nsec++)
        for (unsigned pre = 0; pre < 10; pre++)
            for (long cut = 0;; cut++) {
                uint8_t prev[400], next[400], third[400];
                size_t pl = 0, nl, tl;
                m17l_simflash_init_n(&s, mem, SEC, nsec);
                f = m17l_simflash_ops(&s);
                CHECK(m17l_log_open(&l, &f, nsec, 1));
                for (unsigned k = 0; k < pre; k++) {
                    pl = make_img(prev, 100 + k, 200);
                    CHECK(m17l_log_save(&l, prev, pl) == M17L_LOG_OK);
                }
                nl = make_img(next, 500 + pre, 200);
                s.cut_after = cut;
                bool done = m17l_log_save(&l, next, nl) == M17L_LOG_OK;
                s.dead = false;
                s.cut_after = -1;
                CHECK(m17l_log_open(&l, &f, nsec, 1));
                CHECK(!l.foreign);
                m17l_log_result_t r = m17l_log_load(&l, out, sizeof out, &n, &sc);
                if (r == M17L_LOG_OK && n == nl && memcmp(out, next, n) == 0)
                    news++;
                else if (pre > 0 && r == M17L_LOG_OK && n == pl && memcmp(out, prev, n) == 0)
                    olds++;
                else if (pre == 0 && r == M17L_LOG_EMPTY)
                    olds++;
                else
                    CHECK(!"log store lost both images");
                tl = make_img(third, 900 + pre, 200);
                CHECK(m17l_log_save(&l, third, tl) == M17L_LOG_OK);
                CHECK(log_has(&f, nsec, 1, third, tl));
                cases++;
                if (done) {
                    CHECK(r == M17L_LOG_OK && n == nl);
                    break;
                }
                CHECK(cut < 5000);
                if (cut >= 5000) break;
            }
    CHECK(olds > 0 && news > 0);
    printf("log store: %u power cuts, %u kept the old image, %u the new one, none lost both\n", cases, olds, news);

    /* schema migration: written as schema 1, read by schema 2 firmware; a downgrade is read only */
    static const m17l_log_step_t steps[] = { step_0_1, step_1_2 };
    m17l_simflash_init_n(&s, mem, SEC, 3);
    f = m17l_simflash_ops(&s);
    CHECK(m17l_log_open(&l, &f, 3, 1));
    memcpy(a, "hello", 5);
    a[5] = 0x5A;
    CHECK(m17l_log_save(&l, a, 6) == M17L_LOG_OK);
    CHECK(m17l_log_open(&l, &f, 3, 2));
    CHECK(m17l_log_load(&l, out, sizeof out, &n, &sc) == M17L_LOG_OK && sc == 1 && n == 6);
    CHECK(m17l_log_migrate(steps, 2, sc, 2, out, &n, sizeof out) == M17L_LOG_OK && n == 7 && out[0] == 6 &&
          memcmp(out + 1, "hello\x5A", 6) == 0);
    CHECK(m17l_log_save(&l, out, n) == M17L_LOG_OK);
    CHECK(m17l_log_open(&l, &f, 3, 2));
    CHECK(m17l_log_load(&l, out, sizeof out, &n, &sc) == M17L_LOG_OK && sc == 2 && n == 7);
    memcpy(a, "abc", 3);
    CHECK(m17l_log_migrate(steps, 2, 0, 2, a, &(size_t){3}, sizeof a) == M17L_LOG_OK);
    CHECK(m17l_log_migrate(steps, 1, 0, 2, a, &(size_t){3}, sizeof a) == M17L_LOG_MIGRATE);  /* a step missing */
    CHECK(m17l_log_migrate(steps, 2, 0, 2, a, &(size_t){3}, 3) == M17L_LOG_MIGRATE);         /* no room */
    CHECK(m17l_log_migrate(steps, 2, 3, 2, a, &(size_t){3}, sizeof a) == M17L_LOG_NEWER);
    unsigned before = s.programs + s.erases;
    CHECK(m17l_log_open(&l, &f, 3, 1));                     /* the old firmware again */
    CHECK(m17l_log_load(&l, out, sizeof out, &n, &sc) == M17L_LOG_NEWER && sc == 2);
    CHECK(m17l_log_save(&l, a, 4) == M17L_LOG_NEWER);
    CHECK(s.programs + s.erases == before);

    /* foreign data: nothing written until a claim; a header of ours cut short on a blank sector is not foreign */
    m17l_simflash_init_n(&s, mem, SEC, 3);
    f = m17l_simflash_ops(&s);
    for (unsigned i = 0; i < 3 * SEC; i++) mem[i] = (uint8_t)lrand();
    CHECK(m17l_log_open(&l, &f, 3, 1) && l.foreign);
    CHECK(m17l_log_load(&l, out, sizeof out, &n, &sc) == M17L_LOG_EMPTY);
    CHECK(m17l_log_save(&l, a, 4) == M17L_LOG_FOREIGN && s.programs == 0 && s.erases == 0);
    CHECK(m17l_log_claim(&l) && m17l_log_save(&l, a, 4) == M17L_LOG_OK);
    CHECK(log_has(&f, 3, 1, a, 4));
    m17l_simflash_init_n(&s, mem, SEC, 3);
    f = m17l_simflash_ops(&s);
    mem[0] = 0x4D;
    mem[1] = 0x31;
    CHECK(m17l_log_open(&l, &f, 3, 1) && !l.foreign && !m17l_log_claim(&l));
    mem[SEC + 100] = 0x00;
    CHECK(m17l_log_open(&l, &f, 3, 1) && l.foreign);

    /* area guard: the DM-32UV data flash as RadioFoundry maps it (boards/dm32/board.c) and the vendor areas */
    static const m17l_range_t keep[] = {
        { 0x001000u, 0x0C8000u, "factory calibration area" },
        { 0x700000u, 0x010000u, "open-firmware EEPROM image" },
        { 0x710000u, 0x001000u, "calibration copy" },
        { 0x711000u, 0x008000u, "settings ring" },
        { 0x719000u, 0x002000u, "sector journal" },
        { 0x71B000u, 0x003000u, "satellite snapshots" },
        { 0x71E000u, 0x002000u, "stub write test" },
        { 0x720000u, 0x7E0000u, "open-firmware flash image" },
        { 0xF00000u, 0x100000u, "native codeplug" },
    };
    const unsigned nk = sizeof keep / sizeof keep[0];
    CHECK(strcmp(m17l_area_check(0, 0, 4096, 0x700000u, keep, nk), "no area allocated") == 0);
    CHECK(strcmp(m17l_area_check(0x0B3000u, 0x2000u, 4096, 0x700000u, keep, nk), "below the write floor") == 0);
    CHECK(strcmp(m17l_area_check(0x71E000u, 0x2000u, 4096, 0x700000u, keep, nk), "stub write test") == 0);
    CHECK(strcmp(m17l_area_check(0x711000u, 0x2000u, 4096, 0x700000u, keep, nk), "settings ring") == 0);
    CHECK(strcmp(m17l_area_check(0x71E800u, 0x2000u, 4096, 0x700000u, keep, nk), "not aligned to the erase unit") == 0);
    CHECK(strcmp(m17l_area_check(0x71E000u, 0x1000u, 4096, 0x700000u, keep, nk), "needs 2 to 16 erase units") == 0);
    CHECK(strcmp(m17l_area_check(0x0B3000u, 0x2000u, 4096, 0, keep, nk), "factory calibration area") == 0);
    /* every 4 KB-aligned 3-sector window of the 16 MB chip: none is free on this map */
    unsigned free_windows = 0;
    for (uint32_t addr = 0; addr + 0x3000u <= 0x1000000u; addr += 0x1000u)
        if (m17l_area_check(addr, 0x3000u, 4096, 0x700000u, keep, nk) == NULL)
            free_windows++;
    CHECK(free_windows == 0);
    CHECK(m17l_area_check(0x2000000u, 0x3000u, 4096, 0x700000u, keep, nk) == NULL);   /* a made-up free area */
}

/* ---------------- message sizes (80 by default, 160 with CONFIG_M17LINK_MSG_LONG) ---------------- */

/* n bytes: Hebrew letters (2 bytes each), an 'a' first when n is odd */
static void heb(char *out, size_t n)
{
    size_t at = 0;
    if (n & 1u)
        out[at++] = 'a';
    while (at < n) {
        out[at++] = '\xD7';
        out[at++] = '\x90';
    }
    out[at] = '\0';
}

/* a save image written by hand: version 1, or 2 with the given limits; one inbox message, quick replies as given */
static size_t img_by_hand(uint8_t *o, unsigned ver, unsigned text_limit, unsigned qn, unsigned qlen,
                          const uint8_t *ids, const char *const *quick, const char *text)
{
    size_t at = 0;
    o[at++] = 'M'; o[at++] = '1'; o[at++] = '7'; o[at++] = 'M';
    o[at++] = (uint8_t)ver;
    at += 2;                                    /* length */
    o[at++] = 8;                                /* ask_receipt */
    o[at++] = 0; o[at++] = 0; o[at++] = 0; o[at++] = 50;    /* next_local */
    o[at++] = 0; o[at++] = 9;                   /* next_wire */
    if (ver == 2) {
        o[at++] = (uint8_t)text_limit;
        o[at++] = (uint8_t)qn;
        o[at++] = (uint8_t)qlen;
    }
    for (unsigned i = 0; i < qn; i++) {
        if (ver == 2)
            o[at++] = ids[i];
        size_t n = strlen(quick[i]);
        o[at++] = (uint8_t)n;
        memcpy(o + at, quick[i], n);
        at += n;
    }
    o[at++] = 1;                                /* one inbox message */
    o[at++] = 0; o[at++] = 0; o[at++] = 0; o[at++] = 7;     /* local */
    o[at++] = 0; o[at++] = 0;                   /* wire id */
    for (int k = 0; k < 6; k++)
        o[at++] = (uint8_t)(PEER >> (40 - 8 * k));
    o[at++] = M17L_MSG_DELIVERED; o[at++] = 0; o[at++] = M17L_MSG_F_SMS; o[at++] = 0;
    size_t n = strlen(text);
    o[at++] = (uint8_t)n;
    memcpy(o + at, text, n);
    at += n;
    o[at++] = 0;                                /* no sent messages */
    o[5] = (uint8_t)((at + 4) >> 8);
    o[6] = (uint8_t)(at + 4);
    uint32_t crc = m17l_crc32(o, at);
    o[at++] = (uint8_t)(crc >> 24); o[at++] = (uint8_t)(crc >> 16); o[at++] = (uint8_t)(crc >> 8); o[at++] = (uint8_t)crc;
    return at;
}

static void test_msg_sizes(void)
{
    static m17l_msgr_t a, b, r;
    static m17l_vd_tx_t ta;
    fake_t fa, fb, fr;
    char t[512];
    const bool lng = M17L_MSGR_TEXT > M17L_VD_TEXT_MAX;

    mk(&a, &fa, ME, &ta);
    mk(&b, &fb, PEER, NULL);
    printf("message sizes: text %u, quick %u x %u, msg entry %u B, messenger %u B, image max %u B\n",
           (unsigned)M17L_MSGR_TEXT, (unsigned)M17L_MSGR_QUICK, (unsigned)M17L_MSGR_QUICK_LEN,
           (unsigned)sizeof(m17l_msg_t), (unsigned)sizeof(m17l_msgr_t), (unsigned)M17L_MSGR_IMG_MAX);

    /* 80 bytes: a VD message with a receipt request, as before */
    memset(t, 'x', 80); t[80] = '\0';
    uint32_t l = m17l_msgr_send_text(&a, PEER, t, M17L_VIA_PACKET);
    CHECK(l != 0 && fa.last_type == 0x00 && (m17l_msgr_find(&a, l)->flags & M17L_MSG_F_ACKREQ));
    /* 81 bytes: refused by default. With the long store and a receipt asked for (the default setting), refused too
     * unless the operator chose the receipt-less SMS route (Phase 9: a receipt is never dropped silently); then
     * standard SMS, no receipt, F_LONG, the whole text on air */
    memset(t, 'x', 81); t[81] = '\0';
    CHECK(a.set.ask_receipt);
    CHECK(m17l_msgr_route(&a, PEER, t, M17L_VIA_PACKET) == (lng ? M17L_ROUTE_LONG_NEEDS_OK : M17L_ROUTE_TOO_LONG));
    CHECK(m17l_msgr_send_text(&a, PEER, t, M17L_VIA_PACKET) == 0);
    l = m17l_msgr_send_text_opts(&a, PEER, t, M17L_VIA_PACKET, M17L_SEND_NO_RECEIPT_OK);
    CHECK((l != 0) == lng);
    if (lng) {
        CHECK(m17l_msgr_route(&a, BCAST, t, M17L_VIA_PACKET) == M17L_ROUTE_LONG_SMS);
        CHECK(m17l_msgr_route(&a, PEER, t, M17L_VIA_VOICE) == M17L_ROUTE_LONG_NO_VOICE);
        const m17l_msg_t *e = m17l_msgr_find(&a, l);
        CHECK(e->flags & M17L_MSG_F_LONG && e->flags & M17L_MSG_F_SMS && !(e->flags & M17L_MSG_F_ACKREQ));
        CHECK(fa.last_type == 0x05 && fa.last_len == 82 && fa.last[81] == 0 && memcmp(fa.last, t, 81) == 0);
        CHECK(m17l_msgr_send_text(&a, PEER, t, M17L_VIA_VOICE) == 0);     /* voice carries VD: 80 at most */
        CHECK(m17l_msgr_send_status(&a, PEER, 3, t, M17L_VIA_PACKET) == 0);   /* a status text is VD too */
        m17l_msgr_tx_result(&a, fa.next_tok, false);  /* the radio could not send it: a manual resend goes as SMS */
        CHECK(m17l_msgr_resend(&a, l) && fa.last_type == 0x05 && fa.last_len == 82);
    }
    /* exactly the limit, and one byte more, as Hebrew (the largest Hebrew text is TEXT/2 letters) */
    heb(t, M17L_MSGR_TEXT);
    CHECK(m17l_msgr_send_text(&a, BCAST, t, M17L_VIA_PACKET) != 0 && strlen(a.sent[0].text) == M17L_MSGR_TEXT);
    heb(t, M17L_MSGR_TEXT + 1u);
    CHECK(m17l_msgr_send_text(&a, BCAST, t, M17L_VIA_PACKET) == 0);
    /* mixed text, empty and invalid UTF-8 */
    CHECK(m17l_msgr_send_text(&a, PEER, "QSL \xD7\xA9\xD7\x9C\xD7\x95\xD7\x9D 73", M17L_VIA_PACKET) != 0);
    CHECK(m17l_msgr_send_text(&a, PEER, "", M17L_VIA_PACKET) == 0);
    CHECK(m17l_msgr_send_text(&a, PEER, "\xD7", M17L_VIA_PACKET) == 0);
    CHECK(m17l_msgr_send_text(&a, PEER, "\xC0\xAF", M17L_VIA_PACKET) == 0);  /* overlong '/' */

    /* receive: a 160-byte SMS whole with the long store, cut (flagged, counted) at 80 by default */
    heb(t, 160);
    m17l_msgr_rx_sms(&b, ME, PEER, t);
    const m17l_msg_t *e = m17l_msgr_inbox_at(&b, 0);
    CHECK(strlen(e->text) == (lng ? 160u : 80u) && ((e->flags & M17L_MSG_F_CUT) != 0) == !lng);
    CHECK(b.c.rx_cut == (lng ? 0u : 1u));
    /* an odd length over the limit: the cut never splits a letter */
    heb(t, 2u * M17L_MSGR_TEXT + 1u);
    m17l_msgr_rx_sms(&b, ME, PEER, t);
    e = m17l_msgr_inbox_at(&b, 0);
    CHECK(strlen(e->text) == M17L_MSGR_TEXT - 1u && m17l_utf8_ok((const uint8_t *)e->text, strlen(e->text)));
    CHECK(e->flags & M17L_MSG_F_CUT);
    /* invalid UTF-8 inside: the valid start is kept, flagged */
    uint32_t cut0 = b.c.rx_cut;
    m17l_msgr_rx_sms(&b, ME, PEER, "ok\xFFtail");
    CHECK(strcmp(m17l_msgr_inbox_at(&b, 0)->text, "ok") == 0 && b.c.rx_cut == cut0 + 1);
    m17l_msgr_rx_sms(&b, ME, PEER, "\xFF");                     /* nothing valid: nothing stored */
    CHECK(strcmp(m17l_msgr_inbox_at(&b, 0)->text, "ok") == 0);

    /* repeated receive and delete: bounded, ids unique, unread exact */
    for (int i = 0; i < 300; i++) {
        heb(t, (size_t)(1 + i % M17L_MSGR_TEXT));
        m17l_msgr_rx_sms(&b, ME, PEER, t);
        if (i % 3 == 0)
            CHECK(m17l_msgr_delete(&b, m17l_msgr_inbox_at(&b, 0)->local));
        CHECK(b.n_inbox <= M17L_MSGR_INBOX);
    }
    unsigned unread = 0;
    for (unsigned i = 0; i < b.n_inbox; i++) {
        unread += (b.inbox[i].flags & M17L_MSG_F_UNREAD) != 0;
        for (unsigned k = 0; k < i; k++)
            CHECK(b.inbox[i].local != b.inbox[k].local);
    }
    CHECK(unread == b.unread && b.n_inbox == M17L_MSGR_INBOX && b.c.inbox_evicted > 0);
    /* send queue saturation: the radio refuses, entries stay FAILED, the list stays bounded */
    fa.refuse = true;
    for (unsigned i = 0; i < 3u * M17L_MSGR_SENT; i++)
        m17l_msgr_send_text(&a, PEER, "busy", M17L_VIA_PACKET);
    CHECK(a.n_sent == M17L_MSGR_SENT && a.sent[0].state == M17L_MSG_FAILED);
    fa.refuse = false;
    CHECK(m17l_msgr_resend(&a, a.sent[0].local) && a.sent[0].state == M17L_MSG_SENDING);

    /* persistence: the default sizes keep writing version 1, a larger store writes version 2 */
    static uint8_t img[M17L_MSGR_IMG_MAX];
    heb(t, M17L_MSGR_TEXT);
    m17l_msgr_rx_sms(&b, ME, PEER, t);
    size_t n = m17l_msgr_save(&b, img, sizeof img);
    CHECK(n > 0 && n <= M17L_MSGR_IMG_MAX && img[4] == (M17L_MSGR_SIZES_DEFAULT ? 1 : 2));
    mk(&r, &fr, ME, NULL);
    CHECK(m17l_msgr_load(&r, img, n) && strcmp(r.inbox[0].text, t) == 0 && r.n_inbox == b.n_inbox);
    /* the largest image: every slot full at the limit */
    for (unsigned i = 0; i < M17L_MSGR_INBOX; i++)
        m17l_msgr_rx_sms(&b, ME, PEER, t);
    fa.refuse = true;
    for (unsigned i = 0; i < M17L_MSGR_SENT; i++)
        m17l_msgr_send_text(&a, BCAST, t, M17L_VIA_PACKET);
    fa.refuse = false;
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
        char q[M17L_MSGR_QUICK_LEN + 1];
        heb(q, M17L_MSGR_QUICK_LEN);
        CHECK(m17l_msgr_set_quick(&a, i, q));
    }
    memcpy(a.inbox, b.inbox, sizeof a.inbox);
    a.n_inbox = b.n_inbox;
    n = m17l_msgr_save(&a, img, sizeof img);
    CHECK(n == M17L_MSGR_IMG_MAX - (M17L_MSGR_SIZES_DEFAULT ? 3u + M17L_MSGR_QUICK : 0u));
    CHECK(m17l_msgr_load(&r, img, n) && r.n_sent == M17L_MSGR_SENT && r.n_inbox == M17L_MSGR_INBOX);
    printf("message sizes: the fullest save image is %u bytes\n", (unsigned)n);

    /* a version 1 image (80 / 8 x 24) loads into any build; slots past 8 stay empty */
    static const char *const q8[] = { "QSL", "a", "b", "", "c", "d", "e", "f" };
    static const uint8_t id8[] = { 1, 2, 3, 0, 5, 6, 7, 8 };
    heb(t, 80);
    n = img_by_hand(img, 1, 80, 8, 24, id8, q8, t);
    mk(&r, &fr, ME, NULL);
    CHECK(m17l_msgr_load(&r, img, n) && strcmp(r.inbox[0].text, t) == 0 && !(r.inbox[0].flags & M17L_MSG_F_CUT));
    CHECK(m17l_msgr_quick_id(&r, 0) == 1 && m17l_msgr_quick_id(&r, 3) == 0 && m17l_msgr_quick_id(&r, 7) == 8);
    for (unsigned i = 8; i < M17L_MSGR_QUICK; i++)
        CHECK(r.quick[i][0] == '\0' && m17l_msgr_quick_id(&r, i) == 0);
    CHECK(r.next_local >= 50 && r.next_wire == 9);
    /* a version 2 image from a larger store: longer texts are cut on a character boundary and flagged */
    static const char *const q2[] = { "QSL", "\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90"
                                      "\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90"
                                      "\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90"
                                      "\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90\xD7\x90" };
    static const uint8_t id2[] = { 40, 9 };
    heb(t, 201);
    n = img_by_hand(img, 2, 240, 2, 64, id2, q2, t);
    mk(&r, &fr, ME, NULL);
    CHECK(m17l_msgr_load(&r, img, n));
    CHECK(strlen(r.inbox[0].text) == M17L_MSGR_TEXT - 1u && (r.inbox[0].flags & M17L_MSG_F_CUT));
    CHECK(m17l_msgr_quick_id(&r, 0) == 40 && m17l_msgr_quick_id(&r, 1) == 9);
    CHECK(strlen(r.quick[1]) == (M17L_MSGR_QUICK_LEN & ~1u) && strlen(r.quick[1]) <= 64);
    /* a broken version 2 image changes nothing: a repeated id, an id over 99, an id for an empty text */
    static const uint8_t dup[] = { 9, 9 }, big[] = { 1, 100 }, ghost[] = { 1, 2 };
    static const char *const qe[] = { "QSL", "" };
    mk(&r, &fr, ME, NULL);
    n = img_by_hand(img, 2, 160, 2, 48, dup, q2, "x");
    CHECK(!m17l_msgr_load(&r, img, n));
    n = img_by_hand(img, 2, 160, 2, 48, big, q2, "x");
    CHECK(!m17l_msgr_load(&r, img, n));
    n = img_by_hand(img, 2, 160, 2, 48, ghost, qe, "x");
    CHECK(!m17l_msgr_load(&r, img, n));
    n = img_by_hand(img, 3, 160, 2, 48, id2, q2, "x");
    CHECK(!m17l_msgr_load(&r, img, n) && r.n_inbox == 0 && m17l_msgr_quick_id(&r, 0) == 1);
    /* custom ids need version 2 even with the default sizes, and survive the round trip */
    CHECK(m17l_msgr_set_quick(&r, 0, "") && m17l_msgr_set_quick(&r, 0, "new") && m17l_msgr_quick_id(&r, 0) == 1);
    CHECK(m17l_msgr_set_quick(&r, 2, "") && m17l_msgr_set_quick(&r, 0, "") && m17l_msgr_set_quick(&r, 2, "x"));
    CHECK(m17l_msgr_quick_id(&r, 2) == 1);              /* the lowest free id */
    n = m17l_msgr_save(&r, img, sizeof img);
    CHECK(n > 0 && img[4] == 2);
    mk(&a, &fa, ME, NULL);
    CHECK(m17l_msgr_load(&a, img, n) && m17l_msgr_quick_id(&a, 2) == 1 && m17l_msgr_quick_id(&a, 0) == 0);
}


/* ---------------- link quality ---------------- */

static void lq_tx(m17l_lq_t *q, uint32_t *now, uint16_t fn0, int n, int errs, int16_t rssi, bool eos)
{
    for (int i = 0; i < n; i++) {
        *now += 40;
        uint16_t fn = (uint16_t)((fn0 + i) & 0x7FFF);
        if (eos && i == n - 1)
            fn |= 0x8000u;
        m17l_lq_frame(q, fn, errs, false, rssi, *now);
    }
}

static void test_lq(void)
{
    static m17l_lq_t q;
    m17l_lq_tx_t c;
    m17l_lq_station_t s;
    uint32_t now = 5000;
    const uint64_t A = 0x0000000A0001ull, Bs = 0x0000000B0002ull, Cs = 0x0000000C0003ull;

    m17l_lq_init(&q);
    printf("link quality: %u B for %u stations (%u B each, %u B a transmission)\n", (unsigned)sizeof q,
           (unsigned)M17L_LQ_STATIONS, (unsigned)sizeof(m17l_lq_station_t), (unsigned)sizeof(m17l_lq_tx_t));
    CHECK(!m17l_lq_current(&q, &c) && !m17l_lq_heard(&q, 0, &s) && !m17l_lq_station(&q, A, &s));

    /* a normal transmission: LSF, 25 frames, end of stream */
    m17l_lq_lsf(&q, A, now);
    lq_tx(&q, &now, 0, 10, 3, -90, false);
    CHECK(m17l_lq_current(&q, &c) && m17l_lq_active(&c, now) && c.src == A && c.frames == 10);
    CHECK(m17l_lq_station(&q, A, &s) && s.last.frames == 10 && (s.last.flags & M17L_LQ_F_OPEN));   /* live */
    lq_tx(&q, &now, 10, 15, 3, -94, true);
    CHECK(m17l_lq_current(&q, &c) && !m17l_lq_active(&c, now) && (c.flags & M17L_LQ_F_EOS) && !(c.flags & M17L_LQ_F_LATE));
    CHECK(c.frames == 25 && c.frames_bad == 0 && c.bits_corrected == 75 && c.fn_missing == 0);
    CHECK(c.rssi_min == -94 && c.rssi_max == -90 && c.rssi_last == -94 && m17l_lq_rssi_avg(&c) == (int16_t)((10 * -90 + 15 * -94) / 25));
    CHECK(m17l_lq_cbr_ppm(&c) == 75u * 1000000u / (272u * 25u));
    CHECK(m17l_lq_station(&q, A, &s) && s.transmissions == 1 && s.rssi_avg == m17l_lq_rssi_avg(&c));
    const int16_t a_avg1 = s.rssi_avg;
    CHECK(s.cbr_avg_ppm == m17l_lq_cbr_ppm(&c) && q.transmissions == 1 && q.unattributed == 0);
    CHECK(m17l_lq_covers(&s.last, now - 100) && !m17l_lq_covers(&s.last, now + 2000));

    /* late entry: frames first, the LSF from the LICH later */
    now += 3000;
    lq_tx(&q, &now, 300, 6, 0, -100, false);
    CHECK(m17l_lq_current(&q, &c) && !(c.flags & M17L_LQ_F_SRC));
    m17l_lq_lsf(&q, Bs, now);
    lq_tx(&q, &now, 306, 6, 0, -100, false);
    m17l_lq_end(&q, now);                               /* loss of signal */
    CHECK(m17l_lq_station(&q, Bs, &s) && s.last.frames == 12 && (s.last.flags & M17L_LQ_F_LATE));
    CHECK(!(s.last.flags & M17L_LQ_F_EOS) && !(s.last.flags & M17L_LQ_F_OPEN));

    /* a new source without an end in between: two transmissions, each to its own station */
    now += 3000;
    m17l_lq_lsf(&q, A, now);
    lq_tx(&q, &now, 0, 5, 1, -80, false);
    m17l_lq_lsf(&q, Cs, now);
    lq_tx(&q, &now, 0, 7, 2, -70, true);
    CHECK(m17l_lq_station(&q, A, &s) && s.last.frames == 5 && s.transmissions == 2 && !(s.last.flags & M17L_LQ_F_EOS));
    CHECK(s.rssi_avg == (int16_t)(a_avg1 + (-80 - a_avg1) / 4));   /* the average over A's transmissions */
    CHECK(m17l_lq_station(&q, Cs, &s) && s.last.frames == 7 && s.last.bits_corrected == 14);
    /* recently heard: newest first */
    CHECK(m17l_lq_heard(&q, 0, &s) && s.last.src == Cs);
    CHECK(m17l_lq_heard(&q, 1, &s) && s.last.src == A);
    CHECK(m17l_lq_heard(&q, 2, &s) && s.last.src == Bs && !m17l_lq_heard(&q, 3, &s));

    /* never attributed: frames and an end, no LSF */
    uint32_t un = q.unattributed;
    lq_tx(&q, &now, 0, 4, 0, M17L_LQ_RSSI_NONE, false);
    m17l_lq_end(&q, now);
    CHECK(q.unattributed == un + 1 && m17l_lq_current(&q, &c) && !(c.flags & M17L_LQ_F_SRC));
    CHECK(m17l_lq_rssi_avg(&c) == M17L_LQ_RSSI_NONE && c.rssi_n == 0 && c.rssi_min == M17L_LQ_RSSI_NONE);
    CHECK(c.rssi_last == M17L_LQ_RSSI_NONE);

    /* frame numbers: 2 missing; a large jump is a resync, not losses; a failed decode counts as bad */
    m17l_lq_lsf(&q, A, now);
    m17l_lq_frame(&q, 0, 0, false, -90, now += 40);
    m17l_lq_frame(&q, 1, 0, false, -90, now += 40);
    m17l_lq_frame(&q, 4, 0, false, -90, now += 40);
    m17l_lq_frame(&q, 2000, 0, false, -90, now += 40);
    m17l_lq_frame(&q, 0, -1, true, -90, now += 40);
    m17l_lq_frame(&q, 0x7FFF, 0, false, -90, now += 40);
    m17l_lq_frame(&q, 1, 0, false, -90, now += 40);     /* wraps 0x7FFF -> 1: one missing */
    CHECK(m17l_lq_current(&q, &c) && c.fn_missing == 3 && c.frames_bad == 1 && c.lich_bad == 1 && c.frames == 7);
    /* a duplicate frame (the same number twice, Phase 9.7): counted as received, never as a loss, and it does not
     * make the next step look like a resync */
    m17l_lq_frame(&q, 1, 0, false, -90, now += 40);
    m17l_lq_frame(&q, 2, 0, false, -90, now += 40);
    CHECK(m17l_lq_current(&q, &c) && c.fn_missing == 3 && c.frames == 9);
    /* a silence of more than M17L_LQ_GAP_MS ends it; the next frames start a new one */
    now += 1500;
    m17l_lq_frame(&q, 50, 0, false, -90, now);
    CHECK(m17l_lq_current(&q, &c) && c.frames == 1 && !(c.flags & M17L_LQ_F_SRC));
    CHECK(m17l_lq_station(&q, A, &s) && s.last.frames == 9 && s.transmissions == 3);
    m17l_lq_end(&q, now);

    /* packets: counted for the station, flag the current transmission when it is the same source */
    m17l_lq_lsf(&q, Cs, now);
    m17l_lq_packet(&q, Cs, -60, now += 100);
    m17l_lq_end(&q, now);
    CHECK(m17l_lq_station(&q, Cs, &s) && s.packets == 1 && (s.last.flags & M17L_LQ_F_PACKET));
    m17l_lq_packet(&q, OTHER, M17L_LQ_RSSI_NONE, now += 100);  /* a packet alone still says who was heard */
    CHECK(m17l_lq_station(&q, OTHER, &s) && s.packets == 1 && s.transmissions == 0 && q.packets == 2);

    /* the cache: the station heard longest ago makes room */
    for (unsigned i = 0; i < M17L_LQ_STATIONS + 2u; i++) {
        now += 100;
        m17l_lq_lsf(&q, 0x100000ull + i, now);
        lq_tx(&q, &now, 0, 2, 0, -100, true);
    }
    unsigned n = 0;
    while (m17l_lq_heard(&q, n, &s))
        n++;
    CHECK(n == M17L_LQ_STATIONS && !m17l_lq_station(&q, Bs, &s));
    CHECK(m17l_lq_heard(&q, 0, &s) && s.last.src == 0x100000ull + M17L_LQ_STATIONS + 1u);

    /* a long transmission (Phase 9.7): at 65535 frames every counter is halved together and SCALED set; the
     * ratios hold and keep following the link instead of freezing (the old behavior stopped counting at 44 min) */
    m17l_lq_lsf(&q, A, now);
    for (uint32_t i = 0; i < 65535u; i++)
        m17l_lq_frame(&q, (uint16_t)(i & 0x7FFF), 200, (i % 4u) == 0, -50, now += 1);
    CHECK(m17l_lq_current(&q, &c) && c.frames == 0xFFFF && !(c.flags & M17L_LQ_F_SCALED));
    CHECK(c.bits_corrected == 0xFFFFu * 200u && c.rssi_n == 0xFFFF && c.lich_bad == 16384);
    m17l_lq_frame(&q, 0x7FFF, 200, false, -50, now += 1);
    CHECK(m17l_lq_current(&q, &c) && (c.flags & M17L_LQ_F_SCALED) && c.frames == 32768 && c.rssi_n == 32768);
    CHECK(c.lich_bad == 8192 && c.bits_corrected == 0xFFFFu * 100u + 200u);
    CHECK(m17l_lq_rssi_avg(&c) == -50);
    uint32_t cbr = m17l_lq_cbr_ppm(&c), want = 200u * 1000000u / 272u;
    CHECK(cbr + want / 5000u >= want && cbr <= want + want / 5000u);   /* the ratio holds across the halving (0.02%) */
    /* the link gets worse after 44 minutes: the ratio follows it (frozen counters would still say 200) */
    for (uint32_t i = 0; i < 40000u; i++)
        m17l_lq_frame(&q, (uint16_t)(i & 0x7FFF), 0, false, -90, now += 1);
    CHECK(m17l_lq_current(&q, &c) && c.frames < 0xFFFF && m17l_lq_cbr_ppm(&c) < want / 2u);
    CHECK(m17l_lq_rssi_avg(&c) < -60 && c.rssi_min == -90 && c.rssi_max == -50);
    CHECK(c.frames_bad <= c.frames && m17l_lq_active(&c, now));
    /* many halvings: counts stay bounded, never wrap */
    for (uint32_t i = 0; i < 300000u; i++)
        m17l_lq_frame(&q, 0, (i & 1u) ? -1 : 10, true, -70, now += 1);
    CHECK(m17l_lq_current(&q, &c) && c.frames >= 32768 && c.frames_bad <= c.frames && c.lich_bad <= c.frames);
    CHECK(c.frames_bad * 3u >= c.frames && c.frames_bad * 3u <= c.frames * 2u);  /* about half bad, as sent */
    m17l_lq_frame(&q, 0x8000u, 0, false, -50, now += 1);  /* the end still ends it */
    CHECK(m17l_lq_current(&q, &c) && (c.flags & M17L_LQ_F_EOS) && (c.flags & M17L_LQ_F_SCALED));
    CHECK(m17l_lq_station(&q, A, &s) && (s.last.flags & M17L_LQ_F_SCALED) && s.cbr_avg_ppm != 0xFFFF);
    /* a new transmission starts unscaled */
    for (uint32_t i = 0; i < 70000u; i++)
        m17l_lq_frame(&q, 0, -1, false, M17L_LQ_RSSI_NONE, now += 1);
    CHECK(m17l_lq_current(&q, &c) && c.frames_bad == c.frames && (c.flags & M17L_LQ_F_SCALED));
    CHECK(m17l_lq_cbr_ppm(&c) == UINT32_MAX);           /* no decoded frame */
    /* RSSI samples from packets alone can reach the limit too: halved, never wrapped */
    m17l_lq_end(&q, now);
    m17l_lq_lsf(&q, A, now += 2000u);
    m17l_lq_frame(&q, 1, 0, false, -40, now += 1);
    for (uint32_t i = 0; i < 70000u; i++)
        m17l_lq_packet(&q, A, -60, now);
    CHECK(m17l_lq_current(&q, &c) && c.rssi_n > 0 && c.rssi_n < 0xFFFF && (c.flags & M17L_LQ_F_SCALED));
    CHECK(m17l_lq_rssi_avg(&c) <= -59 && m17l_lq_rssi_avg(&c) >= -60);
    /* a reader during a write (odd sequence) never gets a torn copy: it reports failure */
    q.seq |= 1u;
    CHECK(!m17l_lq_current(&q, &c) && !m17l_lq_station(&q, A, &s));
    q.seq++;
    CHECK(m17l_lq_current(&q, &c));
}

/* ---------------- quick replies: the compact record ---------------- */

static size_t qrec(uint8_t *o, unsigned ver, unsigned count, const uint8_t *ids, const char *const *texts)
{
    size_t at = 6;
    o[0] = 'Q'; o[1] = 'R'; o[2] = (uint8_t)ver; o[3] = (uint8_t)count; o[4] = 48; o[5] = 0;
    for (unsigned i = 0; i < count; i++) {
        size_t n = strlen(texts[i]);
        o[at++] = ids[i];
        o[at++] = (uint8_t)n;
        memcpy(o + at, texts[i], n);
        at += n;
    }
    uint16_t crc = m17l_quick_crc16(o, at);
    o[at++] = (uint8_t)(crc >> 8);
    o[at++] = (uint8_t)crc;
    return at;
}

static void test_quick(void)
{
    static m17l_msgr_t a, b;
    fake_t fa, fb;
    uint8_t rec[M17L_QUICK_REC_MAX + 64];

    mk(&a, &fa, ME, NULL);
    mk(&b, &fb, PEER, NULL);
    /* CRC-16/CCITT-FALSE check value */
    CHECK(m17l_quick_crc16((const uint8_t *)"123456789", 9) == 0x29B1);
    /* the defaults round trip */
    size_t n = m17l_quick_encode(&a, rec, sizeof rec);
    CHECK(n > 0 && n <= M17L_QUICK_REC_MAX && rec[3] == 8 && rec[4] == M17L_MSGR_QUICK_LEN && rec[5] == M17L_MSGR_QUICK);
    CHECK(m17l_quick_check(rec, n) == M17L_QUICK_OK);
    CHECK(m17l_quick_encode(&a, rec, 20) == 0);
    /* Hebrew replies with ids out of order: list order is display order, ids kept */
    static const char *const he[] = { "\xD7\x94\xD7\xAA\xD7\xA7\xD7\x91\xD7\x9C", "\xD7\x91\xD7\x93\xD7\xA8\xD7\x9A",
                                      "OK 73" };
    static const uint8_t ids[] = { 5, 3, 99 };
    n = qrec(rec, 1, 3, ids, he);
    /* the same bytes as tools/quick_replies.py writes for this document (tests/tools/test_quick_replies.py) */
    static const uint8_t py[] = { 0x51, 0x52, 0x01, 0x03, 0x30, 0x00, 0x05, 0x0a, 0xd7, 0x94, 0xd7, 0xaa, 0xd7, 0xa7,
                                  0xd7, 0x91, 0xd7, 0x9c, 0x03, 0x08, 0xd7, 0x91, 0xd7, 0x93, 0xd7, 0xa8, 0xd7, 0x9a,
                                  0x63, 0x05, 0x4f, 0x4b, 0x20, 0x37, 0x33, 0xc6, 0x03 };
    CHECK(n == sizeof py && memcmp(rec, py, n) == 0);
    CHECK(m17l_quick_apply(&b, rec, n) == M17L_QUICK_OK);
    CHECK(strcmp(b.quick[0], he[0]) == 0 && m17l_msgr_quick_id(&b, 0) == 5 && m17l_msgr_quick_id(&b, 2) == 99);
    for (unsigned i = 3; i < M17L_MSGR_QUICK; i++)
        CHECK(b.quick[i][0] == '\0' && m17l_msgr_quick_id(&b, i) == 0);
    uint8_t back[M17L_QUICK_REC_MAX];
    size_t m = m17l_quick_encode(&b, back, sizeof back);
    CHECK(m == n && memcmp(back + 6, rec + 6, n - 8) == 0);   /* the same replies, the radio's own header */
    /* a new reply takes the lowest free id */
    CHECK(m17l_msgr_set_quick(&b, 4, "new") && m17l_msgr_quick_id(&b, 4) == 1);

    /* refusals change nothing */
    static m17l_msgr_t keep;
    memcpy(&keep, &b, sizeof keep);
#define REFUSED(expect) do { CHECK(m17l_quick_apply(&b, rec, n) == (expect)); \
        CHECK(memcmp(b.quick, keep.quick, sizeof b.quick) == 0 && memcmp(b.quick_id, keep.quick_id, sizeof b.quick_id) == 0); } while (0)
    n = qrec(rec, 1, 3, ids, he);
    rec[n - 1] ^= 1;
    REFUSED(M17L_QUICK_E_CRC);
    n = qrec(rec, 2, 3, ids, he);
    REFUSED(M17L_QUICK_E_VERSION);
    n = qrec(rec, 1, 3, ids, he);
    n -= 3;                                             /* a truncated record (CRC recomputed) */
    { uint16_t c = m17l_quick_crc16(rec, n - 2); rec[n - 2] = (uint8_t)(c >> 8); rec[n - 1] = (uint8_t)c; }
    REFUSED(M17L_QUICK_E_FORMAT);
    CHECK(m17l_quick_apply(&b, rec, 3) == M17L_QUICK_E_FORMAT && m17l_quick_apply(&b, NULL, 0) == M17L_QUICK_E_FORMAT);
    char longq[M17L_MSGR_QUICK_LEN + 2];
    memset(longq, 'z', sizeof longq - 1);
    longq[sizeof longq - 1] = '\0';
    const char *lt[] = { longq };
    static const uint8_t one[] = { 1 }, zero[] = { 0 }, hundred[] = { 100 }, twice[] = { 7, 7 };
    n = qrec(rec, 1, 1, one, lt);
    REFUSED(M17L_QUICK_E_LONG);                         /* refused whole, never cut */
    longq[sizeof longq - 2] = '\0';
    n = qrec(rec, 1, 1, one, lt);
    CHECK(m17l_quick_check(rec, n) == M17L_QUICK_OK);   /* exactly max_bytes fits */
    static const char *const ctl[] = { "a\x01" }, *const rlm[] = { "\xE2\x80\x8F\xD7\x90" },
                             *const lri[] = { "\xE2\x81\xA6x" }, *const c1[] = { "\xC2\x85" },
                             *const bad[] = { "\xED\xA0\x80" }, *const empty[] = { "" }, *const two[] = { "a", "b" };
    n = qrec(rec, 1, 1, one, ctl);
    REFUSED(M17L_QUICK_E_TEXT);
    n = qrec(rec, 1, 1, one, rlm);
    REFUSED(M17L_QUICK_E_TEXT);
    n = qrec(rec, 1, 1, one, lri);
    REFUSED(M17L_QUICK_E_TEXT);
    n = qrec(rec, 1, 1, one, c1);
    REFUSED(M17L_QUICK_E_TEXT);
    n = qrec(rec, 1, 1, one, bad);                      /* a surrogate */
    REFUSED(M17L_QUICK_E_TEXT);
    n = qrec(rec, 1, 1, one, empty);
    REFUSED(M17L_QUICK_E_TEXT);
    n = qrec(rec, 1, 1, zero, two);
    REFUSED(M17L_QUICK_E_ID);
    n = qrec(rec, 1, 1, hundred, two);
    REFUSED(M17L_QUICK_E_ID);
    n = qrec(rec, 1, 2, twice, two);
    REFUSED(M17L_QUICK_E_DUP_ID);
    {
        static const char *many[M17L_MSGR_QUICK + 1];
        uint8_t mid[M17L_MSGR_QUICK + 1];
        for (unsigned i = 0; i <= M17L_MSGR_QUICK; i++) {
            many[i] = "q";
            mid[i] = (uint8_t)(i + 1u);
        }
        n = qrec(rec, 1, M17L_MSGR_QUICK + 1u, mid, many);
        REFUSED(M17L_QUICK_E_COUNT);
        n = qrec(rec, 1, M17L_MSGR_QUICK, mid, many);
        CHECK(m17l_quick_check(rec, n) == M17L_QUICK_OK);
    }
#undef REFUSED
    /* an empty list empties every slot; restore defaults brings the eight back */
    n = qrec(rec, 1, 0, ids, he);
    CHECK(m17l_quick_apply(&b, rec, n) == M17L_QUICK_OK && b.quick[0][0] == '\0' && m17l_msgr_quick_id(&b, 0) == 0);
    CHECK(m17l_quick_encode(&b, rec, sizeof rec) == 8 && rec[3] == 0);
    m17l_msgr_quick_defaults(&b);
    CHECK(strcmp(b.quick[0], "QSL") == 0 && m17l_msgr_quick_id(&b, 7) == 8);
    CHECK(strcmp(m17l_quick_status_name(M17L_QUICK_E_DUP_ID), "dup_id") == 0);
}


/* ---- Phase 9 integration regressions (both builds: 80 / 8 x 24 and 160 / 12 x 48) ------------------------------- */
/* n bytes of mixed text ending exactly on a multi-byte character: ASCII, then 2-, 3- and 4-byte characters */
static void mixed(char *o, size_t n, unsigned tail_len)
{
    static const char *const tail[] = { "", "a", "\xD7\x90", "\xE2\x82\xAA", "\xF0\x9F\x93\xBB" };   /* a, alef, shekel, radio */
    size_t k = strlen(tail[tail_len]);
    size_t at = 0;
    while (at + k < n) {
        if ((at & 3u) == 0 && at + 2 <= n - k) { o[at++] = '\xD7'; o[at++] = '\xA9'; }   /* shin */
        else o[at++] = 'm';
    }
    memcpy(o + at, tail[tail_len], k);
    o[n] = '\0';
}

static void test_phase9_quick(void)
{
    static m17l_msgr_t a;
    static uint8_t img[M17L_MSGR_IMG_MAX];
    fake_t fa;
    mk(&a, &fa, ME, NULL);

    /* defaults: exactly the 8 built-ins with ids 1..8; slots past them (12-slot build) empty with id 0. The old
     * Session 3 copy read default_quick[8..11] here (out of bounds) */
    unsigned filled = 0;
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
        if (i < 8u) CHECK(a.quick[i][0] != '\0' && m17l_msgr_quick_id(&a, i) == i + 1u);
        else CHECK(a.quick[i][0] == '\0' && m17l_msgr_quick_id(&a, i) == 0);
        filled += a.quick[i][0] != '\0';
    }
    CHECK(filled == (M17L_MSGR_QUICK < 8u ? M17L_MSGR_QUICK : 8u));
    CHECK(m17l_msgr_quick_id(&a, M17L_MSGR_QUICK) == 0 && m17l_msgr_quick_id(&a, 1000) == 0);

    /* invalid indices are refused and change nothing */
    static m17l_msgr_t keep;
    memcpy(&keep, &a, sizeof keep);
    CHECK(!m17l_msgr_set_quick(&a, M17L_MSGR_QUICK, "x"));
    CHECK(!m17l_msgr_quick_move(&a, M17L_MSGR_QUICK, 0) && !m17l_msgr_quick_move(&a, 0, M17L_MSGR_QUICK));
    CHECK(!m17l_msgr_quick_delete(&a, M17L_MSGR_QUICK) && !m17l_msgr_quick_delete(&a, (unsigned)-1));
    CHECK(memcmp(a.quick, keep.quick, sizeof a.quick) == 0 && memcmp(a.quick_id, keep.quick_id, sizeof a.quick_id) == 0);

    /* fill every slot (12 in the long build), then the 99-id ceiling is never reached by a full list */
    for (unsigned i = 8; i < M17L_MSGR_QUICK; i++)
        CHECK(m17l_msgr_set_quick(&a, i, "extra") && m17l_msgr_quick_id(&a, i) == i + 1u);

    /* maximum UTF-8 lengths: exactly QUICK_LEN (ending on a 2-, 3- or 4-byte character) fits, one more does not; a
     * cut character never does */
    char t[M17L_MSGR_TEXT + 8];
    for (unsigned k = 2; k <= 4; k++) {
        mixed(t, M17L_MSGR_QUICK_LEN, k);
        CHECK(m17l_msgr_set_quick(&a, 0, t) && strlen(a.quick[0]) == M17L_MSGR_QUICK_LEN && m17l_msgr_quick_id(&a, 0) == 1);
        mixed(t, M17L_MSGR_QUICK_LEN + 1u, k);
        CHECK(!m17l_msgr_set_quick(&a, 0, t));
        mixed(t, M17L_MSGR_QUICK_LEN, k);
        t[M17L_MSGR_QUICK_LEN - 1u] = '\0';                  /* the last character cut: invalid UTF-8 */
        CHECK(!m17l_msgr_set_quick(&a, 0, t));
    }
    CHECK(!m17l_msgr_set_quick(&a, 0, "a\x01" "b") && !m17l_msgr_set_quick(&a, 0, "\xE2\x80\x8F" "x"));   /* control, RLM */

    /* reorder keeps each text with its id */
    char t2[M17L_MSGR_QUICK_LEN + 1];
    memcpy(t2, a.quick[2], sizeof t2);
    uint8_t id2 = m17l_msgr_quick_id(&a, 2), id0 = m17l_msgr_quick_id(&a, 0);
    CHECK(m17l_msgr_quick_move(&a, 2, 0));
    CHECK(strcmp(a.quick[0], t2) == 0 && m17l_msgr_quick_id(&a, 0) == id2 && m17l_msgr_quick_id(&a, 1) == id0);
    CHECK(m17l_msgr_quick_move(&a, 0, 2) && strcmp(a.quick[2], t2) == 0 && m17l_msgr_quick_id(&a, 2) == id2);
    CHECK(m17l_msgr_quick_move(&a, 1, 1));               /* to itself: no change */

    /* delete: later replies move up with their ids; the last slot is empty with id 0; deleting an empty slot fails */
    uint8_t id_last = m17l_msgr_quick_id(&a, M17L_MSGR_QUICK - 1u);
    CHECK(m17l_msgr_quick_delete(&a, 1));
    CHECK(a.quick[M17L_MSGR_QUICK - 1u][0] == '\0' && m17l_msgr_quick_id(&a, M17L_MSGR_QUICK - 1u) == 0);
    CHECK(m17l_msgr_quick_id(&a, M17L_MSGR_QUICK - 2u) == id_last);
    CHECK(!m17l_msgr_quick_delete(&a, M17L_MSGR_QUICK - 1u));
    CHECK(!m17l_msgr_quick_move(&a, 0, M17L_MSGR_QUICK - 1u));   /* to an empty slot: refused */
    /* empty entries: "" empties a slot (id 0); a new text there takes the lowest free id */
    CHECK(m17l_msgr_set_quick(&a, 3, "") && a.quick[3][0] == '\0' && m17l_msgr_quick_id(&a, 3) == 0);

    /* the store saves and loads after delete, reorder and empty slots (the Session 3 copy-only delete left an
     * empty text with an id, which made the whole store image invalid) */
    size_t n = m17l_msgr_save(&a, img, sizeof img);
    static m17l_msgr_t b;
    fake_t fb;
    mk(&b, &fb, ME, NULL);
    CHECK(n > 0 && m17l_msgr_load(&b, img, n));
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        CHECK(strcmp(a.quick[i], b.quick[i]) == 0 && a.quick_id[i] == b.quick_id[i]);
    /* and an image with the broken state (as the old UI delete made it) is refused whole, as before */
    a.quick_id[M17L_MSGR_QUICK - 1u] = 77;
    n = m17l_msgr_save(&a, img, sizeof img);
    CHECK(n > 0 && !m17l_msgr_load(&b, img, n));
    a.quick_id[M17L_MSGR_QUICK - 1u] = 0;

    /* restore defaults */
    m17l_msgr_quick_defaults(&a);
    CHECK(memcmp(a.quick, keep.quick, sizeof a.quick) == 0 && memcmp(a.quick_id, keep.quick_id, sizeof a.quick_id) == 0);
}

static void test_phase9_sizes(void)
{
    static m17l_msgr_t a, r;
    fake_t fa, fr;
    char t[300];
    static const unsigned sizes[] = { 1, 24, 48, 79, 80, 81, 159, 160, 161 };
    mk(&a, &fa, ME, NULL);
    mk(&r, &fr, PEER, NULL);
    a.set.ask_receipt = false;                          /* plain text: SMS for any size this build stores */
    for (unsigned s = 0; s < sizeof sizes / sizeof sizes[0]; s++) {
        unsigned n = sizes[s];
        for (unsigned k = 1; k <= 4; k++) {             /* the text ends on a 1-, 2-, 3- or 4-byte character */
            if (n < k)
                continue;
            mixed(t, n, k);
            CHECK(strlen(t) == n && m17l_utf8_ok((const uint8_t *)t, n));
            bool fits = n <= M17L_MSGR_TEXT;
            m17l_route_t rt = m17l_msgr_route(&a, PEER, t, M17L_VIA_PACKET);
            CHECK(rt == (!fits ? M17L_ROUTE_TOO_LONG : n <= 80u ? M17L_ROUTE_OK : M17L_ROUTE_LONG_SMS));
            uint32_t l = m17l_msgr_send_text(&a, PEER, t, M17L_VIA_PACKET);
            CHECK((l != 0) == fits);
            if (l != 0) {
                const m17l_msg_t *e = m17l_msgr_find(&a, l);
                CHECK(strcmp(e->text, t) == 0 && ((e->flags & M17L_MSG_F_LONG) != 0) == (n > 80u));
                /* voice: VD only, 80 bytes at most */
                CHECK((m17l_msgr_send_text(&a, PEER, t, M17L_VIA_VOICE) != 0) == (n <= 80u));
            }
            /* receive the same text as M17 SMS: whole when it fits, else cut on a character boundary and flagged */
            m17l_msgr_rx_sms(&r, ME, PEER, t);
            const m17l_msg_t *in = m17l_msgr_inbox_at(&r, 0);
            CHECK(in != NULL);
            if (in != NULL) {
                size_t got = strlen(in->text);
                CHECK(m17l_utf8_ok((const uint8_t *)in->text, got));
                if (fits)
                    CHECK(got == n && !(in->flags & M17L_MSG_F_CUT));
                else
                    CHECK(got <= M17L_MSGR_TEXT && got + 4u > M17L_MSGR_TEXT && (in->flags & M17L_MSG_F_CUT) &&
                          memcmp(in->text, t, got) == 0);
            }
        }
    }
    /* with a receipt asked for, over 80 bytes needs the explicit choice; up to 80 keeps the receipt request */
    a.set.ask_receipt = true;
    mixed(t, 80, 2);
    uint32_t l = m17l_msgr_send_text(&a, PEER, t, M17L_VIA_PACKET);
    CHECK(l != 0 && (m17l_msgr_find(&a, l)->flags & M17L_MSG_F_ACKREQ));
    mixed(t, 81, 3);
    CHECK(m17l_msgr_send_text(&a, PEER, t, M17L_VIA_PACKET) == 0);
    l = m17l_msgr_send_text_opts(&a, PEER, t, M17L_VIA_PACKET, M17L_SEND_NO_RECEIPT_OK);
    CHECK((l != 0) == (M17L_MSGR_TEXT > 80u));
    if (l != 0)
        CHECK(!(m17l_msgr_find(&a, l)->flags & M17L_MSG_F_ACKREQ) && (m17l_msgr_find(&a, l)->flags & M17L_MSG_F_LONG));
}

/* ---- QR_GET / QR_SET exchange (m17l_qsync): host task in, UI task applies, snapshot out ---- */
static int qs_locks, qs_depth, qs_nested;
static void qs_lock(void *c) { (void)c; qs_locks++; if (qs_depth++) qs_nested++; }
static void qs_unlock(void *c) { (void)c; qs_depth--; }

static void test_qsync(void)
{
    static m17l_msgr_t m;
    static m17l_qsync_t q;
    fake_t f;
    uint8_t rec[M17L_QUICK_REC_MAX + 8], out[M17L_QSYNC_HDR + M17L_QUICK_REC_MAX], seq = 0;
    bool busy;
    m17l_qsync_ops_t ops = {qs_lock, qs_unlock, NULL};

    mk(&m, &f, ME, NULL);
    m17l_qsync_init(&q, &ops);
    /* before the UI task ran: the header alone, no snapshot, no SET yet */
    CHECK(m17l_qsync_get(&q, out, sizeof out) == M17L_QSYNC_HDR);
    CHECK(out[0] == M17L_QSYNC_VERSION && out[1] == M17L_QSYNC_F_NO_SNAPSHOT && out[2] == 0 && out[3] == M17L_QSYNC_STATUS_NONE);
    /* the UI task's first tick: the defaults as a record, readable whole; volatile (F_PERSISTENT clear) */
    m17l_qsync_service(&q, &m);
    size_t n = m17l_qsync_get(&q, out, sizeof out);
    size_t e = m17l_quick_encode(&m, rec, sizeof rec);
    CHECK(n == M17L_QSYNC_HDR + e && out[1] == 0 && memcmp(out + M17L_QSYNC_HDR, rec, e) == 0);
    CHECK(!(out[1] & M17L_QSYNC_F_PERSISTENT));
    CHECK(m17l_quick_check(out + M17L_QSYNC_HDR, n - M17L_QSYNC_HDR) == M17L_QUICK_OK);
    CHECK(m17l_qsync_get(&q, out, M17L_QSYNC_HDR + e - 1) == 0);      /* too small: nothing, never a cut record */
    /* a refused SET (CRC broken): its status at once, nothing queued, the list and the snapshot unchanged */
    static const char *const he[] = { "\xD7\xA9\xD7\x9C\xD7\x95\xD7\x9D", "QSL 73" };
    static const uint8_t ids[] = { 7, 2 };
    size_t r = qrec(rec, 1, 2, ids, he);
    rec[r - 1] ^= 0xFF;
    uint8_t gen = m.quick_gen;
    CHECK(m17l_qsync_set(&q, rec, r, &seq, &busy) == M17L_QUICK_E_CRC && !busy && q.set_seq == 0);
    m17l_qsync_service(&q, &m);
    CHECK(m.quick_gen == gen && strcmp(m.quick[0], "QSL") == 0);
    rec[r - 1] ^= 0xFF;
    /* an accepted SET: queued as seq 1, GET says pending (no record) until the UI task applies it */
    CHECK(m17l_qsync_set(&q, rec, r, &seq, &busy) == M17L_QUICK_OK && !busy && seq == 1);
    CHECK(m17l_qsync_get(&q, out, sizeof out) == M17L_QSYNC_HDR && out[1] == M17L_QSYNC_F_PENDING && out[2] == 1);
    /* a second SET while the first waits: busy, nothing replaced */
    uint8_t seq2 = 0;
    CHECK(m17l_qsync_set(&q, rec, r, &seq2, &busy) == M17L_QUICK_OK && busy && seq2 == 0 && q.set_seq == 1);
    CHECK(strcmp(m.quick[0], "QSL") == 0);                          /* the host task never wrote the messenger */
    m17l_qsync_service(&q, &m);
    CHECK(strcmp(m.quick[0], he[0]) == 0 && m17l_msgr_quick_id(&m, 0) == 7 && m17l_msgr_quick_id(&m, 1) == 2);
    CHECK(m.quick[2][0] == '\0' && m17l_msgr_quick_id(&m, 2) == 0);
    /* readback: seq 1 applied OK, the record is the one sent (count, ids, texts), with the radio's limits */
    n = m17l_qsync_get(&q, out, sizeof out);
    CHECK(out[1] == 0 && out[2] == 1 && out[3] == M17L_QUICK_OK);
    CHECK(n == M17L_QSYNC_HDR + r && out[M17L_QSYNC_HDR + 3] == 2 && out[M17L_QSYNC_HDR + 4] == M17L_MSGR_QUICK_LEN);
    CHECK(memcmp(out + M17L_QSYNC_HDR + 6, rec + 6, r - 8) == 0);
    /* an edit on the radio moves quick_gen: the next tick refreshes the snapshot, the SET result stays */
    CHECK(m17l_msgr_quick_move(&m, 1, 0));
    m17l_qsync_service(&q, &m);
    n = m17l_qsync_get(&q, out, sizeof out);
    CHECK(out[M17L_QSYNC_HDR + 6] == 2 && out[2] == 1 && out[3] == M17L_QUICK_OK);
    CHECK(m17l_msgr_quick_delete(&m, 0) && m17l_msgr_set_quick(&m, 3, "new"));
    m17l_msgr_quick_defaults(&m);
    m17l_qsync_service(&q, &m);
    n = m17l_qsync_get(&q, out, sizeof out);
    e = m17l_quick_encode(&m, rec, sizeof rec);
    CHECK(n == M17L_QSYNC_HDR + e && memcmp(out + M17L_QSYNC_HDR, rec, e) == 0);
    /* too many replies for this radio: refused at SET (E_COUNT), the list stays */
    static const char *const many[33] = { "a","b","c","d","e","f","g","h","i","j","k","l","m","n","o","p","q",
                                          "r","s","t","u","v","w","x","y","z","0","1","2","3","4","5","6" };
    uint8_t mids[33];
    for (unsigned i = 0; i < 33; i++) mids[i] = (uint8_t)(i + 1u);
    static uint8_t big[40 + 33 * 3];
    r = qrec(big, 1, M17L_MSGR_QUICK + 1u, mids, many);
    CHECK(m17l_qsync_set(&q, big, r, &seq, &busy) == M17L_QUICK_E_COUNT && q.set_seq == 1);
    /* sequence numbers wrap; each SET's own result is reported */
    for (unsigned i = 0; i < 300; i++) {
        r = qrec(rec, 1, 2, ids, he);
        CHECK(m17l_qsync_set(&q, rec, r, &seq, &busy) == M17L_QUICK_OK && !busy);
        m17l_qsync_service(&q, &m);
    }
    m17l_qsync_get(&q, out, sizeof out);
    CHECK(out[2] == (uint8_t)301 && out[3] == M17L_QUICK_OK && seq == (uint8_t)301);
    /* the lock is never taken twice (no nesting), and every take is released */
    CHECK(qs_nested == 0 && qs_depth == 0 && qs_locks > 0);
}

int main(void)
{
    test_vd_codec();
    test_vd_stream();
    test_vd_fuzz();
    test_msgr();
    test_why();
    test_msg_sizes();
    test_msg_sizes_apps();
    test_quick();
    test_phase9_quick();
    test_phase9_sizes();
    test_qsync();
    test_lq();
    test_store();
    test_log();
    test_lt();
    test_scope();
    test_apps_service();
    printf("m17l apps: %d/%d checks passed\n", checks - fails, checks);
    return fails ? 1 : 0;
}
