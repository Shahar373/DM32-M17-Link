/* SPDX-License-Identifier: MIT */
/* Field Preview 2 stabilisation, the applications service (docs/rc2-3/FP2_FIRMWARE_FIXES.md): F-01 who is answered,
 * F-02 work bound to its channel, F-03 one sharing state, F-04 COMPLETE only for an accepted message, F-06 the shared
 * message slot, F-11 restarts. HOST SIMULATION: a fake radio with one packet slot; nothing transmits, the clock is a
 * variable, every run is the same.
 *
 * -DFP2_BASE builds it against the C5 sources (without the operations C5 does not have) to show what failed before. */
#include "m17l_apps.h"
#include "m17l_vd.h"
#ifndef FP2_BASE
#include "m17l_slot.h"
#endif

#include <stdio.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __func__, __LINE__, #c); } } while (0)

#define BCAST 0xFFFFFFFFFFFFull
#define ME 0x111111ull
#define PEER 0x222222ull
#define OTHER 0x333333ull
#define GW 0x444444ull

static struct {
    uint32_t now, tok, pending, seed;
    uint64_t own;
    unsigned chan;                  /* the channel: every send is booked with it */
    uint32_t cx;                    /* what the radio core numbers it with */
    bool hold, ready, sent, busy, voice, lost;
    unsigned sends, to_bcast;
    struct { unsigned chan; uint64_t dst; uint8_t type, d[128]; size_t n; } log[512];
    uint8_t why;
} R;
#define LAST (R.log[(R.sends - 1u) % 512u])

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    (void)c;
    if (R.pending != 0 || R.busy) {
        R.why = R.busy ? M17L_WHY_NOT_NOW : M17L_WHY_SLOT_BUSY;
        return 0;
    }
    unsigned k = R.sends++ % 512u;
    R.log[k].chan = R.chan;
    R.log[k].dst = dst;
    R.log[k].type = type;
    R.log[k].n = n < sizeof R.log[k].d ? n : sizeof R.log[k].d;
    memcpy(R.log[k].d, d, R.log[k].n);
    if (dst == BCAST)
        R.to_bcast++;
    return R.pending = ++R.tok;
}
static bool f_result(void *c, uint32_t *tok, bool *sent)
{
    (void)c;
    if (R.pending == 0 || R.hold)
        return false;
    *tok = R.pending;
    *sent = R.sent;
    R.pending = 0;
    return true;
}
static uint8_t f_why(void *c) { (void)c; return R.why; }
static uint64_t f_own(void *c) { (void)c; return R.own; }
static uint32_t f_now(void *c) { (void)c; return R.now; }
static bool f_free(void *c) { (void)c; return !R.busy && R.pending == 0; }
static bool f_able(void *c) { (void)c; return true; }
static bool f_voice(void *c) { (void)c; return R.voice; }
static bool f_loc(void *c, m17l_vd_location_t *l) { (void)c; memset(l, 0, sizeof *l); l->lat_e7 = 320000000; l->lon_e7 = 340000000; return true; }
static bool f_fix(void *c, m17l_posrep_fix_t *f)
{
    (void)c;
    memset(f, 0, sizeof *f);
    f->valid = f->from_receiver = true;
    f->fix_ms = R.now;
    f->lat_e7 = 320000000;
    f->lon_e7 = 340000000;
    return true;
}
static void f_inputs(void *c, m17l_rsrc_pos_t *p, m17l_rsrc_dev_t *d, bool *fr)
{
    (void)c;
    p->have = p->receiver = p->gps_on = true;
    p->lat_e7 = 320000000;
    p->lon_e7 = 340000000;
    p->fix_ms = R.now;
    p->sats = 8;
    p->hdop10 = 10;
    d->bat_mv = 7800;
    d->bat_pct = 80;
    *fr = f_free(NULL);
}
#ifndef FP2_BASE
static uint32_t f_context(void *c) { (void)c; return R.cx; }
static uint16_t f_seed(void *c) { (void)c; return (uint16_t)R.seed; }
#endif

static m17l_apps_t A;

/* a power-up: all RAM gone, the clock from t */
static void boot(uint32_t t)
{
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send;
    o.packet_result = f_result;
    o.packet_why = f_why;
    o.own = f_own;
    o.now_ms = f_now;
    o.location = f_loc;
    o.voice_tx_1600 = f_voice;
    o.posrep_fix = f_fix;
    o.posrep_tx_ok = f_free;
    o.rc23_inputs = f_inputs;
    o.rc23_tx_able = f_able;
#ifndef FP2_BASE
    o.context = f_context;
    o.seed = f_seed;
#endif
    R.now = t;
    R.pending = 0;
    m17l_apps_init(&A, &o);
}
static void reset(void)
{
    memset(&R, 0, sizeof R);
    R.own = ME;
    R.chan = R.cx = 1;
    R.sent = true;
    R.seed = 1;
    boot(1000);
    m17l_apps_poll(&A);
}
static void run(uint32_t ms)
{
    for (uint32_t t = 0; t < ms; t += 50u) {
        R.now += 50u;
        m17l_apps_poll(&A);
    }
}
/* the radio core gives every selection a new number, also when the radio comes back to a channel */
static void channel(unsigned ch) { R.chan = ch; R.cx += 16u; }
static unsigned sends_on(unsigned chan, unsigned from)
{
    unsigned k = 0;
    for (unsigned i = from; i < R.sends; i++)
        k += R.log[i % 512u].chan == chan;
    return k;
}

static aplm_tx_t T;
static void apl(uint64_t dst, uint16_t id, uint8_t kind, const void *d, uint32_t n)
{
    int k = aplm_tx_begin(&T, id, kind, d, n, NULL, 0, 80);
    for (int i = 0; i < k; i++) {
        uint8_t f[128];
        int l = aplm_tx_fragment(&T, (uint16_t)i, (uint8_t)(APLM_F_ACK_MODE | (i == k - 1 ? APLM_F_ACK_REQ : 0)), f, sizeof f);
        m17l_apps_rx_packet(&A, PEER, dst, 0x00, f, (size_t)l);
        run(1500);
    }
}
static bool last_ack(uint8_t flag) { return R.sends != 0 && LAST.n >= 6 && LAST.d[0] == (1u << 4 | APLM_T_ACK) && (LAST.d[1] & flag); }
static size_t vd_text(uint8_t *out, uint16_t id, const char *t, bool ackreq)
{
    m17l_vd_msg_t m;
    memset(&m, 0, sizeof m);
    (void)m17l_vd_set_text(&m, t);
    m.id = id;
    m.flags = ackreq ? M17L_VD_F_ACKREQ : 0;
    return m17l_vd_encode(&m, out);
}
static void rx_ack(uint64_t from, uint16_t acked)
{
    m17l_vd_msg_t m;
    uint8_t e[M17L_VD_MSG_MAX];
    memset(&m, 0, sizeof m);
    (void)m17l_vd_set_ack(&m, acked, M17L_VD_ACK_OK);
    m.id = 900;
    size_t n = m17l_vd_encode(&m, e);
    m17l_apps_rx_packet(&A, from, ME, 0x00, e, n);
    run(100);
}

/* ---- F-01: only a packet to this radio's own address is answered, only with receipts on */
static void f01_addressing(void)
{
    reset();
    A.msgr.set.receipts = true;
    apl(OTHER, 1, APLM_KIND_TEXT, "for someone else", 16);
    apl(BCAST, 2, APLM_KIND_TEXT, "for everyone", 12);
    CHECK(R.sends == 0 && A.msgr.n_inbox == 0);
    R.own = 0;                                      /* no callsign, or no M17 channel: own address unknown */
    apl(ME, 3, APLM_KIND_TEXT, "unknown identity", 16);
    apl(0, 4, APLM_KIND_TEXT, "to nobody", 9);
    CHECK(R.sends == 0);
    R.own = ME;
    A.msgr.set.receipts = false;
    apl(ME, 5, APLM_KIND_TEXT, "receipts off", 12);
    CHECK(R.sends == 0 && A.msgr.n_inbox == 1);     /* taken in, not answered */
    A.msgr.set.receipts = true;
    apl(ME, 6, APLM_KIND_TEXT, "to me", 5);
    CHECK(R.sends == 1 && LAST.dst == PEER && last_ack(APLM_F_COMPLETE));
    R.busy = true;                                  /* PTT, a call, TX inhibit: the answer waits */
    apl(ME, 7, APLM_KIND_TEXT, "busy", 4);
    CHECK(R.sends == 1);
    R.busy = false;
    run(1000);
    CHECK(R.sends == 2);
}

/* ---- F-04: COMPLETE means that the message is in this radio's inbox */
static void f04_acceptance(void)
{
    static uint8_t big[300];
    uint8_t q[8];
    reset();
    A.msgr.set.receipts = true;
    apl(ME, 1, APLM_KIND_TEXT, "hello", 5);
    CHECK(last_ack(APLM_F_COMPLETE) && A.msgr.n_inbox == 1 && strcmp(A.msgr.inbox[0].text, "hello") == 0 &&
          A.msgr.inbox[0].peer == PEER && A.msgr.unread == 1);
    apl(ME, 1, APLM_KIND_TEXT, "hello", 5);         /* the acknowledgement was lost: confirmed again, one entry */
    CHECK(last_ack(APLM_F_COMPLETE) && A.msgr.n_inbox == 1);
    memset(big, 'x', sizeof big);
    unsigned n = R.sends;
    apl(ME, 2, APLM_KIND_TEXT, big, sizeof big);    /* longer than the inbox holds */
    CHECK(R.sends > n && last_ack(APLM_F_REJECTED) && !last_ack(APLM_F_COMPLETE));
    apl(ME, 3, APLM_KIND_BINARY, "\x01\x02\x03", 3);
    CHECK(last_ack(APLM_F_REJECTED));
    apl(ME, 4, APLM_KIND_TEXT, "\xD7", 1);          /* half a Hebrew letter */
    CHECK(last_ack(APLM_F_REJECTED));
    apl(ME, 4, APLM_KIND_TEXT, "\xD7", 1);          /* asked again: still not COMPLETE */
    CHECK(last_ack(APLM_F_REJECTED));
    apl(ME, 5, APLM_KIND_TEXT, "a\0b", 3);
    CHECK(last_ack(APLM_F_REJECTED));
    CHECK(A.msgr.n_inbox == 1);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, q, (size_t)aplm_tx_query_packet(&T, q));
    run(1000);
    CHECK(last_ack(APLM_F_UNKNOWN) && !last_ack(APLM_F_COMPLETE));
    apl(ME, 6, APLM_KIND_TEXT, "\xD7\xA9\xD7\x9C\xD7\x95\xD7\x9D 73!", 12);
    CHECK(last_ack(APLM_F_COMPLETE) && A.msgr.n_inbox == 2);
}

/* ---- F-02: what waits belongs to the channel it was made on */
static void f02_messages(void)
{
    reset();
    /* on air, waiting for its acknowledgement and two more tries; the operator changes the channel */
    uint32_t id = m17l_msgr_send_text(&A.msgr, PEER, "meet at the gate", M17L_VIA_PACKET);
    run(1000);
    CHECK(R.sends == 1 && m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_AWAITING);
    channel(2);
    run(120000);
    const m17l_msg_t *e = m17l_msgr_find(&A.msgr, id);
    CHECK(R.sends == 1 && sends_on(2, 0) == 0);
    CHECK(e->state == M17L_MSG_UNKNOWN && e->why == M17L_WHY_CONFIG);
    channel(1);                                     /* back again: nothing starts by itself */
    run(60000);
    CHECK(R.sends == 1);
    rx_ack(PEER, e->wire_id);                       /* a late acknowledgement still counts */
    CHECK(e->state == M17L_MSG_DELIVERED);

    /* never on air (the channel was busy): FAILED with the reason, and Resend is the operator's */
    reset();
    R.busy = true;
    id = m17l_msgr_send_text(&A.msgr, PEER, "waiting", M17L_VIA_PACKET);
    run(1000);
    CHECK(m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_QUEUED);
    channel(2);
    R.busy = false;
    run(120000);
    e = m17l_msgr_find(&A.msgr, id);
    CHECK(R.sends == 0 && e->state == M17L_MSG_FAILED && e->why == M17L_WHY_CONFIG);
    CHECK(m17l_msgr_resend(&A.msgr, id));
    run(1000);
    CHECK(R.sends == 1 && LAST.chan == 2 && e->state == M17L_MSG_AWAITING);

    /* in the radio's slot when the channel changes: the radio's own answer decides, and nothing is tried again */
    for (int sent = 0; sent < 2; sent++) {
        reset();
        R.hold = true;
        id = m17l_msgr_send_text(&A.msgr, PEER, "in the slot", M17L_VIA_PACKET);
        run(200);
        channel(2);
        run(200);
        R.sent = sent != 0;
        R.why = M17L_WHY_CONFIG;
        R.hold = false;
        run(60000);
        e = m17l_msgr_find(&A.msgr, id);
        CHECK(R.sends == 1 && e->why == M17L_WHY_CONFIG);
        CHECK(e->state == (sent ? M17L_MSG_UNKNOWN : M17L_MSG_FAILED));
    }

    /* a message written on the new channel before the service's next poll is not taken for an old one */
    reset();
    channel(2);
    id = m17l_msgr_send_text(&A.msgr, PEER, "new here", M17L_VIA_PACKET);
    run(1000);
    CHECK(R.sends == 1 && m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_AWAITING);
}

static void f02_answers(void)
{
    uint8_t e[M17L_VD_MSG_MAX], f[128];
    reset();
    A.msgr.set.receipts = true;
    /* receipts for a message heard on channel 1: waiting for its turn-round delay when the channel changes */
    size_t n = vd_text(e, 40, "ack me", true);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, e, n);
    run(50);
    channel(2);
    run(10000);
    CHECK(R.sends == 0 && A.msgr.n_inbox == 1);
    /* heard, but not yet handled, when the channel changes */
    n = vd_text(e, 41, "ack me too", true);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, e, n);
    channel(3);
    run(10000);
    CHECK(R.sends == 0 && A.msgr.n_inbox == 2);
    /* a retried acknowledgement (busy channel) */
    n = vd_text(e, 42, "busy ack", true);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, e, n);
    R.busy = true;
    run(1500);
    R.busy = false;
    channel(4);
    run(10000);
    CHECK(R.sends == 0);
    /* an APL acknowledgement */
    (void)aplm_tx_begin(&T, 9, APLM_KIND_TEXT, (const uint8_t *)"apl", 3, NULL, 0, 80);
    int l = aplm_tx_fragment(&T, 0, APLM_F_ACK_MODE | APLM_F_ACK_REQ, f, sizeof f);
    R.busy = true;
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, f, (size_t)l);
    run(200);
    channel(5);
    R.busy = false;
    run(10000);
    CHECK(R.sends == 0);
    /* and on a channel that stays, the answer goes */
    n = vd_text(e, 43, "stay", true);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, e, n);
    run(3000);
    CHECK(R.sends == 1 && LAST.dst == PEER && LAST.chan == 5);
}

static bool share(uint8_t how)
{
    m17l_rcfg_t c;
    m17l_rcfg_defaults(&c);
    c.gateway = GW;
    c.sharing = how;
    if (m17l_apps_rc23_set_cfg(&A, &c) != 0)
        return false;
    m17l_apps_rc23_arm(&A, true);
    return A.rc23.tx.armed_dst != 0;
}

static void f02_reports_and_voice(void)
{
    uint8_t s[8];
    reset();
    CHECK(share(M17L_SHARE_DIRECTED));
    run(400000);
    CHECK(R.sends >= 1 && R.to_bcast == 0);
    unsigned n = R.sends;
    channel(2);
    run(1800000);
    CHECK(sends_on(2, n) == 0 && A.rc23.tx.armed_dst == 0 && A.rc23.tx.state == M17L_RTX_CONFIRM);
    channel(1);
    run(1800000);
    CHECK(R.sends == n);                            /* the same channel again: the operator confirms again */
    m17l_apps_rc23_arm(&A, true);
    run(400000);
    CHECK(R.sends > n);

    /* a private text waiting for the next voice transmission does not go out on another channel's */
    reset();
    uint32_t id = m17l_msgr_send_text(&A.msgr, PEER, "with my next over", M17L_VIA_VOICE);
    CHECK(m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_QUEUED);
    channel(2);
    run(100);
    CHECK(!m17l_apps_tx_data(&A, s, R.now));
    CHECK(m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_FAILED && m17l_msgr_find(&A.msgr, id)->why == M17L_WHY_CONFIG);
    /* the queue is whole again, also after 300 messages (its indexes are 8 bits) */
    for (int i = 0; i < 300; i++) {
        id = m17l_msgr_send_text(&A.msgr, PEER, "x", M17L_VIA_VOICE);
        if (i % 7 == 3) {
            channel(3 + (unsigned)i);
            run(50);
            CHECK(!m17l_apps_tx_data(&A, s, R.now));
            continue;
        }
        unsigned k = 0;
        while (k < 100 && m17l_apps_tx_data(&A, s, R.now += 40u))
            k++;
        run(50);
        CHECK(k > 0 && k < 100 && m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_SENT);
    }
}

/* ---- F-03: one sharing state; Off is off for every automatic path */
static void f03_sharing(void)
{
    reset();
    A.msgr.set.share_location = true;               /* the older settings, on */
    m17l_apps_posrep_set(&A, 1, 1);
    run(1800000);
    CHECK(R.sends == 0 && !m17l_apps_posrep_sharing(&A));
    CHECK(m17l_apps_posrep_manual(&A) == M17L_POSREP_DISABLED && R.sends == 0);
    unsigned v = A.msgr.c.reports_queued;
    A.msgr.set.share_location = true;
    R.voice = true;                                 /* the operator talks (1600 voice + data): no position rides on it */
    run(1000);
    R.voice = false;
    run(1000);
    CHECK(A.msgr.c.reports_queued == v && m17l_vd_tx_queued(&A.vtx) == 0);

    /* on, for the Gateway only: automatic and manual reports go to it, never to everyone */
    CHECK(share(M17L_SHARE_DIRECTED));
    CHECK(m17l_apps_posrep_sharing(&A));
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 1, 1);
    run(600000);
    unsigned n = R.sends;
    CHECK(n > 0 && n < 20);                         /* the RC2.3 pace, not every 15 s */
    CHECK(m17l_apps_posrep_manual(&A) == M17L_POSREP_SEND_MANUAL && R.sends == n + 1 && LAST.dst == GW);
    run(1000);
    R.voice = true;
    run(1000);
    R.voice = false;
    CHECK(R.to_bcast == 0 && m17l_vd_tx_queued(&A.vtx) == 0);

    m17l_apps_rc23_arm(&A, false);                  /* Off */
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 1, 1);
    n = R.sends;
    run(3600000);
    CHECK(R.sends == n && !m17l_apps_posrep_sharing(&A) && R.to_bcast == 0);
    /* PTT held while sharing is on: reports wait for the operator */
    CHECK(share(M17L_SHARE_BROADCAST));
    R.busy = true;
    run(600000);
    CHECK(R.sends == n);
    R.busy = false;
    run(60000);
    CHECK(R.sends > n && LAST.dst == BCAST);        /* everyone, because the operator chose everyone */
}

/* ---- F-11: a restart does not repeat ids */
static void f11_restart(void)
{
    uint8_t first[128];
    size_t n;
    reset();
    R.seed = 0x4711;
    boot(1000);
    m17l_apps_poll(&A);
    (void)m17l_msgr_send_text(&A.msgr, PEER, "on my way", M17L_VIA_PACKET);
    uint16_t id1 = A.msgr.sent[0].wire_id;
    run(100);
    memcpy(first, LAST.d, n = LAST.n);
    R.seed = 0xBEEF;                                /* another moment, another number */
    boot(1000);
    m17l_apps_poll(&A);
    uint32_t loc = m17l_msgr_send_text(&A.msgr, PEER, "on my way", M17L_VIA_PACKET);
    run(100);
    CHECK(A.msgr.sent[0].wire_id != id1);
    rx_ack(PEER, id1);                              /* the acknowledgement of the message from before the restart */
    CHECK(m17l_msgr_find(&A.msgr, loc)->state == M17L_MSG_AWAITING);
    rx_ack(PEER, A.msgr.sent[0].wire_id);
    CHECK(m17l_msgr_find(&A.msgr, loc)->state == M17L_MSG_DELIVERED);
    /* the receiver of both: the same words, sent again after the restart, are a new message; a retry is not */
    uint8_t second[128];
    size_t n2 = LAST.n;
    memcpy(second, LAST.d, n2);
    boot(1000);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, first, n);
    run(100);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, second, n2);
    run(100);
    CHECK(A.msgr.n_inbox == 2);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, second, n2);
    run(100);
    CHECK(A.msgr.n_inbox == 2 && A.msgr.c.rx_dup == 1);
}

/* ---- the 32-bit clock and the 16-bit ids wrap during a retry */
static void wraps(void)
{
    reset();
    R.seed = 0xFFFF;
    boot(0xFFFFFFFFu - 3000u);
    m17l_apps_poll(&A);
    uint32_t id = m17l_msgr_send_text(&A.msgr, PEER, "wrap", M17L_VIA_PACKET);
    unsigned n = R.sends;
    run(60000);
    CHECK(R.sends == n + 2 && m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_UNKNOWN);  /* three tries in all */
    id = m17l_msgr_send_text(&A.msgr, PEER, "after the wrap", M17L_VIA_PACKET);
    run(100);
    rx_ack(PEER, m17l_msgr_find(&A.msgr, id)->wire_id);
    CHECK(m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_DELIVERED);
}

/* ---- an outcome the radio cannot report is neither "failed" nor "sent", and blocks nothing */
static void unknown_outcome(void)
{
    reset();
    A.msgr.set.receipts = true;
    R.sent = false;
    R.why = M17L_WHY_NO_RESULT;
    uint32_t id = m17l_msgr_send_text(&A.msgr, PEER, "who knows", M17L_VIA_PACKET);
    run(60000);
    CHECK(R.sends == 1 && m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_UNKNOWN);
    uint8_t e[M17L_VD_MSG_MAX];
    size_t n = vd_text(e, 77, "ack?", true);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, e, n);
    run(20000);
    CHECK(R.sends == 2 && m17l_vd_tx_queued(&A.vtx) == 0 && !m17l_msgr_reliable_busy(&A.msgr));
    R.sent = true;
    id = m17l_msgr_send_text(&A.msgr, PEER, "next", M17L_VIA_PACKET);
    run(100);
    CHECK(R.sends == 3 && m17l_msgr_find(&A.msgr, id)->state == M17L_MSG_AWAITING);
}

#ifndef FP2_BASE
/* ---- F-06: our request and a host's in the radio's one slot. The radio side as radio_m17_msg_tx.c keeps it: the
 * last two results by serial */
static struct { uint64_t next, s[2]; } Q;
static uint64_t q_new(void) { return ++Q.next; }
static void q_end(uint64_t serial) { Q.s[1] = Q.s[0]; Q.s[0] = serial; }
static m17l_slot_ev_t look(m17l_slot_t *s, uint32_t now, uint32_t *tok)
{
    bool ours = s->serial != 0 && (Q.s[0] == s->serial || Q.s[1] == s->serial);
    return m17l_slot_look(s, ours, Q.s[0], now, tok);
}
static void f06_slot(void)
{
    m17l_slot_t s;
    uint32_t tok = 0, mine;
    memset(&s, 0, sizeof s);
    memset(&Q, 0, sizeof Q);
    CHECK(look(&s, 0, &tok) == M17L_SLOT_WAIT);
    mine = m17l_slot_taken(&s, q_new(), 100);
    CHECK(mine != 0 && look(&s, 200, &tok) == M17L_SLOT_WAIT);
    q_end(1);
    CHECK(look(&s, 300, &tok) == M17L_SLOT_DONE && tok == mine && look(&s, 300, &tok) == M17L_SLOT_WAIT);
    /* a host's request ends right after ours, before we look: ours is still found by its serial */
    mine = m17l_slot_taken(&s, q_new(), 400);
    q_end(2);
    q_end(q_new());
    CHECK(look(&s, 500, &tok) == M17L_SLOT_DONE && tok == mine);
    /* two of them: ours has ended, how is not known; the slot is free for the next message at once */
    mine = m17l_slot_taken(&s, q_new(), 600);
    q_end(4);
    q_end(q_new());
    q_end(q_new());
    CHECK(look(&s, 700, &tok) == M17L_SLOT_UNKNOWN && tok == mine && s.serial == 0 && s.lost == 1);
    /* a host's older result is never taken for ours */
    mine = m17l_slot_taken(&s, q_new(), 800);
    CHECK(look(&s, 900, &tok) == M17L_SLOT_WAIT);
    /* no result at all: bounded, across the clock's wrap too */
    s.at_ms = 0xFFFFFF00u;
    CHECK(look(&s, 0xFFFFFF00u + M17L_SLOT_WAIT_MS - 1u, &tok) == M17L_SLOT_WAIT);
    CHECK(look(&s, 0xFFFFFF00u + M17L_SLOT_WAIT_MS, &tok) == M17L_SLOT_UNKNOWN && tok == mine && s.timeouts == 1);
    /* a serial past 32 bits is never the "refused" token, and an old low half is not mistaken for it */
    Q.next = 0xFFFFFFFFull;
    mine = m17l_slot_taken(&s, q_new(), 0);
    CHECK(mine != 0 && look(&s, 1, &tok) == M17L_SLOT_WAIT);
    q_end(Q.next);
    CHECK(look(&s, 2, &tok) == M17L_SLOT_DONE && tok == mine);
    CHECK(M17L_SLOT_WAIT_MS < M17L_MSGR_RESULT_WAIT_MS);
}
#endif

int main(void)
{
    f01_addressing();
    f04_acceptance();
    f02_messages();
    f02_answers();
    f02_reports_and_voice();
    f03_sharing();
    f11_restart();
    wraps();
    unknown_outcome();
#ifndef FP2_BASE
    f06_slot();
#endif
    printf("test_m17l_fp2: %d checks, %d failures; sizeof(m17l_msg_t)=%zu sizeof(m17l_apps_t)=%zu\n", checks, fails,
           sizeof(m17l_msg_t), sizeof(m17l_apps_t));
    return fails != 0;
}
