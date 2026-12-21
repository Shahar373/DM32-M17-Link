/* SPDX-License-Identifier: MIT */
/* Host test: RC2.1 per-message reception details and receipt latency (M17L_RC21 + M17L_RELIABLE, docs/rc2-1/
 * RECEPTION_METADATA.md). SIMULATION: a fake radio; nothing transmits. Each received message must keep the level
 * measured with its own packet, never a later or an earlier one; a message without a measurement says so; a duplicate
 * adds nothing; a reload keeps nothing; an acknowledged message records its receipt time. */
#include "m17l_apps.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <string.h>

#if !M17L_RC21 || !M17L_RELIABLE
#error "build with -DM17L_RC21=1 -DM17L_RELIABLE=1"
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define ME 0x000000123456ull
#define PEER_A 0x0000000A0A0Aull
#define PEER_B 0x0000000B0B0Bull

static struct {
    uint32_t now, pending, next_tok;
    int16_t rssi;
    bool result_ready;
    uint8_t data[M17L_VD_MSG_MAX];
    size_t len;
    uint64_t dst;
} R;

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    (void)c, (void)type;
    if (R.pending != 0)
        return 0;
    R.dst = dst;
    R.len = n < sizeof R.data ? n : sizeof R.data;
    memcpy(R.data, d, R.len);
    R.pending = ++R.next_tok;
    R.result_ready = true;
    return R.pending;
}

static bool f_result(void *c, uint32_t *tok, bool *sent)
{
    (void)c;
    if (!R.result_ready || R.pending == 0)
        return false;
    *tok = R.pending;
    *sent = true;
    R.pending = 0;
    R.result_ready = false;
    return true;
}

static uint64_t f_own(void *c) { (void)c; return ME; }
static uint32_t f_now(void *c) { (void)c; return R.now; }
static int16_t f_rssi(void *c) { (void)c; return R.rssi; }

static m17l_apps_t A;

static void boot(void)
{
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    memset(&R, 0, sizeof R);
    R.now = 500000;
    R.rssi = M17L_LT_NO_RSSI;
    o.send_packet = f_send;
    o.packet_result = f_result;
    o.own = f_own;
    o.now_ms = f_now;
    o.rssi = f_rssi;
    m17l_apps_init(&A, &o);
}

static void run(unsigned ms)
{
    for (unsigned t = 0; t < ms; t += 50) {
        R.now += 50;
        m17l_apps_poll(&A);
    }
}

/* one VD text from src to this radio, its id given (the same id twice is a duplicate) */
static void rx_text(uint64_t src, uint16_t id, const char *text)
{
    m17l_vd_msg_t m;
    uint8_t enc[M17L_VD_MSG_MAX];
    memset(&m, 0, sizeof m);
    m.type = M17L_VD_TEXT;
    m.id = id;
    (void)m17l_vd_set_text(&m, text);
    m17l_apps_rx_packet(&A, src, ME, 0x00, enc, m17l_vd_encode(&m, enc));
}

static const m17l_msg_t *inbox_find(const char *text)
{
    for (unsigned i = 0; i < A.msgr.n_inbox; i++)
        if (strcmp(A.msgr.inbox[i].text, text) == 0)
            return &A.msgr.inbox[i];
    return NULL;
}

int main(void)
{
    boot();
    /* two messages, two levels; the level changes again before the UI task takes them: each keeps its own */
    R.rssi = -71;
    rx_text(PEER_A, 10, "first");
    R.rssi = -95;
    rx_text(PEER_B, 11, "second");
    R.rssi = -50;
    run(200);
    const m17l_msg_t *a = inbox_find("first"), *b = inbox_find("second");
    CHECK(a != NULL && b != NULL);
    CHECK(a != NULL && (a->tok & M17L_RXM_RF) && (a->tok & M17L_RXM_RSSI) && m17l_rxm_rssi(a->tok) == -71);
    CHECK(b != NULL && (b->tok & M17L_RXM_RSSI) && m17l_rxm_rssi(b->tok) == -95);
    CHECK(a != NULL && !(a->tok & M17L_RXM_SMS));

    /* missing: the receiver reported no level: received over the air, level unknown (never a default) */
    R.rssi = M17L_LT_NO_RSSI;
    rx_text(PEER_A, 12, "no level");
    run(200);
    const m17l_msg_t *c = inbox_find("no level");
    CHECK(c != NULL && (c->tok & M17L_RXM_RF) && !(c->tok & M17L_RXM_RSSI));

    /* a duplicate (same source and id) makes no entry and changes no other entry's level */
    unsigned n = A.msgr.n_inbox;
    R.rssi = -30;
    rx_text(PEER_A, 10, "first");
    run(200);
    CHECK(A.msgr.n_inbox == n);
    a = inbox_find("first");
    CHECK(a != NULL && m17l_rxm_rssi(a->tok) == -71);

    /* a standard M17 SMS: tagged as SMS, with its own level */
    R.rssi = -88;
    m17l_apps_rx_packet(&A, PEER_B, ME, 0x05, (const uint8_t *)"sms text", 9);
    run(200);
    const m17l_msg_t *s = inbox_find("sms text");
    CHECK(s != NULL && (s->tok & M17L_RXM_SMS) && m17l_rxm_rssi(s->tok) == -88);

    /* a reload (power cycle of the store image) keeps no measurement: stale data is never shown as this message's */
    static uint8_t img[M17L_MSGR_IMG_MAX];
    size_t len = m17l_msgr_save(&A.msgr, img, sizeof img);
    CHECK(len > 0 && m17l_msgr_load(&A.msgr, img, len));
    for (unsigned i = 0; i < A.msgr.n_inbox; i++)
        CHECK(A.msgr.inbox[i].tok == 0);

    /* receipt latency: a message to PEER_A asks for a receipt; it arrives 2.4 s after the hand-over */
    CHECK(m17l_msgr_send_text(&A.msgr, PEER_A, "on my way", M17L_VIA_PACKET) != 0);
    run(100);
    const m17l_msg_t *o = &A.msgr.sent[0];
    uint32_t ms = 0;
    CHECK(!m17l_txm_latency(o, &ms));   /* not before the receipt */
    m17l_vd_msg_t sent, ack;
    uint8_t enc[M17L_VD_MSG_MAX];
    CHECK(m17l_vd_decode(R.data, R.len, &sent) > 0 && (sent.flags & M17L_VD_F_ACKREQ));
    uint32_t handed = o->first_ms;
    R.now = handed + 2400;
    memset(&ack, 0, sizeof ack);
    ack.type = M17L_VD_ACK;
    ack.id = 900;
    (void)m17l_vd_set_ack(&ack, sent.id, M17L_VD_ACK_OK);
    m17l_apps_rx_packet(&A, PEER_A, ME, 0x00, enc, m17l_vd_encode(&ack, enc));
    m17l_apps_poll(&A);
    CHECK(o->state == M17L_MSG_DELIVERED);
    CHECK(m17l_txm_latency(o, &ms) && ms == 2400);
    /* the acknowledgement made no inbox entry, so no entry took its level */
    CHECK(inbox_find("on my way") == NULL);

    printf("%s: %d checks, %d failures\n", fails ? "FAIL" : "PASS", checks, fails);
    return fails ? 1 : 0;
}
