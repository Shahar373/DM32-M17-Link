/* SPDX-License-Identifier: MIT */
/* Host simulation of reliable addressed messaging (M17L_RELIABLE, docs/protocol/RELIABLE_MESSAGING.md): two messengers
 * and a lossy half-duplex "air" with a single packet slot per radio, a busy channel, and a clock. SIMULATION only:
 * nothing is transmitted. Every scenario of the contract's test matrix (section 9) is here. */
#include "m17l_msgr.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <string.h>

#if !M17L_RELIABLE
#error "build with -DM17L_RELIABLE=1"
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define A_ADDR 0x000000000A01ull
#define B_ADDR 0x000000000B02ull
#define C_ADDR 0x000000000C03ull
#define BCAST 0xFFFFFFFFFFFFull
#define AIRTIME_MS 300u

typedef struct {
    uint64_t src, dst;
    uint8_t type;
    uint8_t data[160];
    size_t len;
    uint32_t tok;
    uint32_t end_ms;
    bool lost;
    int from;            /* 0: A, 1: B, 2: foreign (a GPS report) */
} air_t;

typedef struct {
    m17l_msgr_t m;
    m17l_vd_tx_t vtx;
    uint64_t addr;
    uint32_t slot_until;         /* the radio's one packet slot is taken until then */
    uint32_t last_why;
    unsigned sent_packets, sent_acks, sent_texts;
} node_t;

static node_t N[2];
static uint32_t T;
static uint32_t next_tok;
static air_t airq[32];
static unsigned n_air;
static uint32_t chan_busy_until;        /* another station is talking: the radio's own CSMA refuses */
static bool busy_as_result;             /* the radio takes the packet and reports "busy" after its wait */
/* loss: the n-th packet (1-based, by kind) is lost on air. 0: none */
static unsigned lose_text_n, lose_ack_n;
static unsigned seen_text, seen_ack;
static bool drop_all_acks;
static unsigned drop_acks_until_ms;
static bool deliver_twice;

static void air_clear(void)
{
    n_air = 0;
}

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    node_t *nd = c;
    int who = nd == &N[0] ? 0 : 1;
    if (T < nd->slot_until) {
        nd->last_why = M17L_WHY_SLOT_BUSY;
        return 0;
    }
    if (T < chan_busy_until && !busy_as_result) {
        nd->last_why = M17L_WHY_BUSY;
        return 0;
    }
    air_t *a = &airq[n_air++];
    memset(a, 0, sizeof *a);
    a->src = nd->addr;
    a->dst = dst;
    a->type = type;
    a->len = n < sizeof a->data ? n : sizeof a->data;
    memcpy(a->data, d, a->len);
    a->tok = ++next_tok;
    a->from = who;
    a->end_ms = T + AIRTIME_MS;
    nd->slot_until = a->end_ms;
    nd->sent_packets++;
    /* is it an ack or a text (for the loss script) */
    if (type == 0x00 && n > 1) {
        m17l_vd_msg_t m;
        if (m17l_vd_decode(d, n, &m) > 0) {
            if (m.type == M17L_VD_ACK) {
                nd->sent_acks++;
                seen_ack++;
                if (lose_ack_n == seen_ack || drop_all_acks || T < drop_acks_until_ms)
                    a->lost = true;
            } else if (m.type == M17L_VD_TEXT) {
                nd->sent_texts++;
                seen_text++;
                if (lose_text_n == seen_text)
                    a->lost = true;
            }
        }
    }
    if (T < chan_busy_until && busy_as_result)
        a->lost = true;                 /* never went out: reported busy below */
    return a->tok;
}

static uint8_t f_why(void *c) { return (uint8_t)((node_t *)c)->last_why; }
static uint32_t f_now(void *c) { (void)c; return T; }
static uint64_t f_own(void *c) { return ((node_t *)c)->addr; }

static void air_step(void)
{
    for (unsigned i = 0; i < n_air; i++) {
        air_t *a = &airq[i];
        if (a->tok == 0 || T < a->end_ms)
            continue;
        node_t *tx = a->from == 0 ? &N[0] : a->from == 1 ? &N[1] : NULL;
        bool busy_result = busy_as_result && a->lost && a->end_ms - AIRTIME_MS < chan_busy_until && a->from != 2;
        if (tx != NULL) {
            if (busy_result) {
                tx->last_why = M17L_WHY_BUSY;
                m17l_msgr_tx_result_why(&tx->m, a->tok, false, M17L_WHY_BUSY);
            } else {
                m17l_msgr_tx_result(&tx->m, a->tok, true);
            }
        }
        if (!a->lost && !busy_result) {
            for (int k = 0; k < (deliver_twice ? 2 : 1); k++)
                for (int j = 0; j < 2; j++)
                    if (j != a->from && a->type == 0x00)
                        m17l_msgr_rx_packet(&N[j].m, a->src, a->dst, a->data, a->len);
                    else if (j != a->from && a->type == 0x05)
                        m17l_msgr_rx_sms(&N[j].m, a->src, a->dst, (const char *)a->data);
        }
        a->tok = 0;
    }
}

static void run(uint32_t ms)
{
    for (uint32_t t = 0; t < ms; t += 50) {
        T += 50;
        air_step();
        m17l_msgr_poll(&N[0].m);
        m17l_msgr_poll(&N[1].m);
    }
}

static void boot_node(int i, uint64_t addr, bool receipts)
{
    memset(&N[i], 0, sizeof N[i]);
    N[i].addr = addr;
    m17l_vd_tx_init(&N[i].vtx);
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send;
    o.own = f_own;
    o.now_ms = f_now;
    o.why = f_why;
    o.ctx = &N[i];
    m17l_msgr_init(&N[i].m, &o, &N[i].vtx);
    N[i].m.set.receipts = receipts;
    N[i].m.set.ask_receipt = true;
}

static void reset(bool b_receipts)
{
    T = 100000;
    next_tok = 0;
    air_clear();
    chan_busy_until = 0;
    busy_as_result = false;
    lose_text_n = lose_ack_n = seen_text = seen_ack = 0;
    drop_all_acks = false;
    drop_acks_until_ms = 0;
    deliver_twice = false;
    boot_node(0, A_ADDR, true);
    boot_node(1, B_ADDR, b_receipts);
}

static const m17l_msg_t *sent0(void) { return m17l_msgr_sent_at(&N[0].m, 0); }

static unsigned tx_texts_from_a(void) { return N[0].sent_texts; }

/* ---- 1. delivery ---- */
static void test_delivery(void)
{
    reset(true);
    uint32_t id = m17l_msgr_send_text(&N[0].m, B_ADDR, "hello B", M17L_VIA_PACKET);
    CHECK(id != 0 && sent0()->state == M17L_MSG_SENDING);
    CHECK(sent0()->flags & M17L_MSG_F_ACKREQ);
    run(400);
    CHECK(sent0()->state == M17L_MSG_AWAITING);          /* on air, waiting for the acknowledgement */
    CHECK(m17l_msgr_reliable_busy(&N[0].m));             /* a message is waiting for its first acknowledgement */
    run(2000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED);
    CHECK(N[1].m.n_inbox == 1 && strcmp(m17l_msgr_inbox_at(&N[1].m, 0)->text, "hello B") == 0);
    CHECK(N[1].sent_acks == 1 && N[0].m.rel.acks_rx == 1);
    CHECK(!m17l_msgr_reliable_busy(&N[0].m) && !m17l_msgr_reliable_busy(&N[1].m));
    run(60000);
    CHECK(tx_texts_from_a() == 1 && N[1].sent_acks == 1);     /* nothing more by itself */
    /* the acknowledgement did not need a voice transmission */
    CHECK(N[1].vtx.msgs_sent == 0 && N[1].m.c.tx_voice_queued == 0);
}

/* ---- 1b. a gateway host owns the receipts: the radio does not acknowledge a message addressed to it as well ---- */
static void test_host_owner(void)
{
    reset(true);
    m17l_msgr_set_host_owner(&N[1].m, true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "to the gateway", M17L_VIA_PACKET);
    run(3000);
    CHECK(N[1].m.n_inbox == 1);                                    /* still shown on the radio */
    CHECK(N[1].sent_acks == 0 && N[1].m.rel.ack_host_owned == 1);  /* but not acknowledged by it */
    /* the sender repeats (no receipt came); the radio still stays quiet and shows it once */
    run(60000);
    CHECK(N[1].m.n_inbox == 1 && N[1].sent_acks == 0 && N[1].m.rel.ack_host_owned >= 2);
    /* the host leaves: the radio acknowledges again, and the repeat in flight gets its receipt */
    m17l_msgr_set_host_owner(&N[1].m, false);
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "after", M17L_VIA_PACKET);
    run(2000);
    CHECK(N[1].sent_acks == 1 && sent0()->state == M17L_MSG_DELIVERED);
}

/* ---- 1c. ownership changes while a message is in flight: the host leaves (crash, cable out), the radio takes the receipts back,
 * and the sender's next repeat is acknowledged as a duplicate: delivered once, shown once, never two acknowledgers ---- */
static void test_host_owner_leaves_midflight(void)
{
    reset(true);
    m17l_msgr_set_host_owner(&N[1].m, true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "in flight", M17L_VIA_PACKET);
    run(1000);
    CHECK(N[1].m.n_inbox == 1 && N[1].sent_acks == 0 && sent0()->state == M17L_MSG_AWAITING);   /* nobody acknowledged yet */
    m17l_msgr_set_host_owner(&N[1].m, false);                      /* the host session ended */
    run(60000);                                                   /* the sender's bounded repeat arrives */
    CHECK(N[1].m.n_inbox == 1);                                    /* still shown once */
    CHECK(N[1].sent_acks == 1 && sent0()->state == M17L_MSG_DELIVERED);
    /* and back: a host that returns owns the receipts again from its declaration on, one acknowledger at a time */
    m17l_msgr_set_host_owner(&N[1].m, true);
    uint32_t acks = N[1].sent_acks;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "second", M17L_VIA_PACKET);
    run(3000);
    CHECK(N[1].sent_acks == acks && N[1].m.n_inbox == 2);
}

/* ---- 2. the acknowledgement is lost ---- */
static void test_lost_ack(void)
{
    reset(true);
    lose_ack_n = 1;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "again", M17L_VIA_PACKET);
    run(3000);
    CHECK(sent0()->state == M17L_MSG_AWAITING && N[1].m.n_inbox == 1);
    run(4000);                                           /* the first wait is 6 s from the end of the transmission */
    CHECK(tx_texts_from_a() == 2 && N[0].m.rel.retries == 1);
    run(3000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED);
    CHECK(N[1].m.n_inbox == 1);                          /* the repeat is not shown again */
    CHECK(N[1].m.rel.dup_reacked == 1 && N[1].m.c.rx_dup == 1);
    CHECK(N[1].sent_acks == 2);
}

/* ---- 3. the original is lost ---- */
static void test_lost_original(void)
{
    reset(true);
    lose_text_n = 1;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "second try", M17L_VIA_PACKET);
    run(5000);
    CHECK(N[1].m.n_inbox == 0 && sent0()->state == M17L_MSG_AWAITING);
    run(5000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED && N[1].m.n_inbox == 1 && tx_texts_from_a() == 2);
    CHECK(N[1].m.rel.dup_reacked == 0);
}

/* ---- 4. a duplicate packet ---- */
static void test_duplicate(void)
{
    reset(true);
    deliver_twice = true;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "once only", M17L_VIA_PACKET);
    run(3000);
    CHECK(N[1].m.n_inbox == 1 && sent0()->state == M17L_MSG_DELIVERED);
    CHECK(N[1].sent_acks == 1);                          /* both copies arrive together: one acknowledgement queued */
    /* the same bytes much later within the filter window are still a repeat */
    run(120000);
    CHECK(N[1].m.n_inbox == 1);
}

/* ---- 5. wrong sender, 6. wrong message id ---- */
static void inject_ack(uint64_t from, uint64_t to, uint16_t id, uint8_t result)
{
    m17l_vd_msg_t a;
    uint8_t buf[M17L_VD_MSG_MAX];
    memset(&a, 0, sizeof a);
    m17l_vd_set_ack(&a, id, result);
    a.id = (uint16_t)(0x4000u + id + from);
    a.flags = M17L_VD_F_DST;
    a.dst = to;
    size_t n = m17l_vd_encode(&a, buf);
    m17l_msgr_rx_packet(&N[0].m, from, to, buf, n);
}

static void test_wrong_sender_and_id(void)
{
    reset(true);
    drop_all_acks = true;                                /* B's real acknowledgements never arrive */
    m17l_msgr_send_text(&N[0].m, B_ADDR, "who answers", M17L_VIA_PACKET);
    run(1000);
    uint16_t id = sent0()->wire_id;
    inject_ack(C_ADDR, A_ADDR, id, M17L_VD_ACK_OK);       /* the right id, from another station */
    CHECK(sent0()->state == M17L_MSG_AWAITING && N[0].m.rel.stray_acks == 1);
    inject_ack(B_ADDR, A_ADDR, (uint16_t)(id + 1), M17L_VD_ACK_OK);   /* the right station, another id */
    CHECK(sent0()->state == M17L_MSG_AWAITING && N[0].m.rel.stray_acks == 2);
    inject_ack(B_ADDR, C_ADDR, id, M17L_VD_ACK_OK);       /* addressed to another station */
    CHECK(sent0()->state == M17L_MSG_AWAITING);
    inject_ack(B_ADDR, A_ADDR, id, M17L_VD_ACK_OK);       /* the real one */
    CHECK(sent0()->state == M17L_MSG_DELIVERED);
}

/* ---- 7. delayed acknowledgement, retries bounded ---- */
static void test_delayed_and_bounded(void)
{
    reset(true);
    drop_all_acks = true;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "slow peer", M17L_VIA_PACKET);
    run(100000);
    CHECK(tx_texts_from_a() == M17L_REL_MAX_TRIES);        /* the first and two retries, never more */
    CHECK(sent0()->state == M17L_MSG_UNKNOWN && N[0].m.rel.unknown == 1);
    CHECK(N[1].m.n_inbox == 1);                           /* shown once */
    CHECK(!m17l_msgr_reliable_busy(&N[0].m));
    /* the late acknowledgement still counts */
    inject_ack(B_ADDR, A_ADDR, sent0()->wire_id, M17L_VD_ACK_DUP);
    CHECK(sent0()->state == M17L_MSG_DELIVERED && N[0].m.rel.late_acks == 1);
    /* and nothing is sent again */
    run(60000);
    CHECK(tx_texts_from_a() == M17L_REL_MAX_TRIES);
}

/* ---- 8. a busy channel ---- */
static void test_busy(void)
{
    reset(true);
    chan_busy_until = T + 7000;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "wait for the channel", M17L_VIA_PACKET);
    CHECK(sent0()->state == M17L_MSG_QUEUED && N[0].m.rel.deferred == 1);
    run(2000);
    CHECK(tx_texts_from_a() == 0);
    run(8000);
    CHECK(tx_texts_from_a() == 1);                        /* out once the channel was free */
    run(4000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED);

    /* a channel that never clears: bounded, EXPIRED, nothing on air */
    reset(true);
    chan_busy_until = 0xFFFFFFFFu;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "never", M17L_VIA_PACKET);
    run(120000);
    CHECK(sent0()->state == M17L_MSG_EXPIRED && tx_texts_from_a() == 0 && N[0].m.rel.expired == 1);
    CHECK(sent0()->defers <= M17L_REL_MAX_DEFERS);
    CHECK(!m17l_msgr_reliable_busy(&N[0].m));

    /* the radio takes the packet and reports "busy" after its own wait */
    reset(true);
    busy_as_result = true;
    chan_busy_until = T + 3000;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "busy result", M17L_VIA_PACKET);
    run(10000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED && N[0].m.rel.deferred >= 1);

    /* the acknowledgement meets a busy channel: it waits, then goes */
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "ack must wait", M17L_VIA_PACKET);
    run(500);
    chan_busy_until = T + 4000;
    run(2000);
    CHECK(N[1].m.n_inbox == 1 && N[1].sent_acks == 0 && m17l_msgr_reliable_busy(&N[1].m));
    run(6000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED);
}

/* ---- 9. a GPS report and a message at the same moment ---- */
static void test_gps_and_message(void)
{
    reset(true);
    /* a position report occupies A's packet slot */
    N[0].slot_until = T + 300;
    air_t *g = &airq[n_air++];
    memset(g, 0, sizeof *g);
    g->tok = ++next_tok;
    g->from = 2;
    g->end_ms = T + 300;
    g->lost = true;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "with a report", M17L_VIA_PACKET);
    CHECK(sent0()->state == M17L_MSG_QUEUED);             /* waits for the slot, bounded */
    CHECK(m17l_msgr_reliable_busy(&N[0].m));              /* the report scheduler must keep out of the way */
    run(4000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED && N[1].m.n_inbox == 1);

    /* B has its own report in the slot when A's message arrives: the acknowledgement goes after it */
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "ack behind a report", M17L_VIA_PACKET);
    run(300);
    N[1].slot_until = T + 1500;
    run(4000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED);
    CHECK(N[1].m.rel.ack_fallback == 0);
}

/* ---- 10. restart and id rollover ---- */
static void test_restart_and_rollover(void)
{
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "first life", M17L_VIA_PACKET);
    run(3000);
    CHECK(N[1].m.n_inbox == 1 && sent0()->wire_id == 1);
    /* A restarts: its ids begin again at 1. A different text with the same id is a new message for B */
    boot_node(0, A_ADDR, true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "second life", M17L_VIA_PACKET);
    run(3000);
    CHECK(sent0()->wire_id == 1 && sent0()->state == M17L_MSG_DELIVERED);
    CHECK(N[1].m.n_inbox == 2);
    CHECK(strcmp(m17l_msgr_inbox_at(&N[1].m, 0)->text, "second life") == 0);
    /* the identical text again with the same id, within the filter window: a repeat (documented limit), acknowledged */
    boot_node(0, A_ADDR, true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "second life", M17L_VIA_PACKET);
    run(3000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED && N[1].m.n_inbox == 2);

    /* B restarts: it forgets what it saw; a retry of a message it had shown is shown again (RAM only) */
    reset(true);
    lose_ack_n = 1;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "B restarts", M17L_VIA_PACKET);
    run(1500);
    CHECK(N[1].m.n_inbox == 1);
    boot_node(1, B_ADDR, true);
    run(9000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED && N[1].m.n_inbox == 1);   /* shown once after the restart */

    /* the 16-bit id wraps around: 65535, 0, 1 */
    reset(true);
    N[0].m.next_wire = 0xFFFEu;
    for (int i = 0; i < 4; i++) {
        char t[16];
        snprintf(t, sizeof t, "wrap %d", i);
        m17l_msgr_send_text(&N[0].m, B_ADDR, t, M17L_VIA_PACKET);
        run(3500);
        CHECK(sent0()->state == M17L_MSG_DELIVERED);
    }
    CHECK(N[1].m.n_inbox == 4);
}

/* ---- 11. broadcast is unchanged and never acknowledged ---- */
static void test_broadcast(void)
{
    reset(true);
    m17l_msgr_send_text(&N[0].m, BCAST, "to everyone", M17L_VIA_PACKET);
    CHECK(!(sent0()->flags & M17L_MSG_F_ACKREQ) && (sent0()->flags & M17L_MSG_F_SMS));   /* a plain M17 SMS */
    run(3000);
    CHECK(sent0()->state == M17L_MSG_SENT);               /* never awaiting */
    CHECK(N[1].m.n_inbox == 1 && N[1].sent_acks == 0 && N[1].sent_packets == 0);
    run(60000);
    CHECK(tx_texts_from_a() == 0 && N[0].sent_packets == 1);   /* no retry of a broadcast */

    /* a foreign implementation sends a broadcast VD text that asks for a receipt: still no acknowledgement */
    reset(true);
    m17l_vd_msg_t v;
    uint8_t buf[M17L_VD_MSG_MAX];
    memset(&v, 0, sizeof v);
    m17l_vd_set_text(&v, "ack me?");
    v.id = 77;
    v.flags = M17L_VD_F_ACKREQ;
    size_t n = m17l_vd_encode(&v, buf);
    m17l_msgr_rx_packet(&N[1].m, C_ADDR, BCAST, buf, n);
    run(5000);
    CHECK(N[1].m.n_inbox == 1 && N[1].sent_packets == 0 && N[1].m.rel.ack_dropped == 0 && !m17l_msgr_reliable_busy(&N[1].m));
    /* addressed to someone else (heard in passing): not shown, not acknowledged */
    v.id = 78;
    n = m17l_vd_encode(&v, buf);
    m17l_msgr_rx_packet(&N[1].m, C_ADDR, 0x0000000000DDull, buf, n);
    run(5000);
    CHECK(N[1].m.n_inbox == 1 && N[1].sent_packets == 0);
}

/* ---- 12. receipts off, rejected, bounded queue ---- */
static void test_policy(void)
{
    /* the peer does not answer receipt requests: shown once, the sender ends UNKNOWN, no unbounded retries */
    reset(false);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "no receipts here", M17L_VIA_PACKET);
    run(100000);
    CHECK(N[1].m.n_inbox == 1 && N[1].sent_packets == 0 && sent0()->state == M17L_MSG_UNKNOWN);
    CHECK(tx_texts_from_a() == M17L_REL_MAX_TRIES);

    /* the peer rejects */
    reset(true);
    drop_all_acks = true;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "reject me", M17L_VIA_PACKET);
    run(1000);
    inject_ack(B_ADDR, A_ADDR, sent0()->wire_id, M17L_VD_ACK_REJECT);
    CHECK(sent0()->state == M17L_MSG_REJECTED && N[0].m.rel.rejected == 1);
    run(60000);
    CHECK(tx_texts_from_a() == 1);                        /* no retry after a rejection */
    CHECK(!m17l_msgr_resend(&N[0].m, sent0()->local) || sent0()->state != M17L_MSG_REJECTED);

    /* the acknowledgement queue is bounded */
    reset(true);
    for (unsigned i = 0; i < 8; i++) {
        m17l_vd_msg_t t;
        uint8_t b[M17L_VD_MSG_MAX];
        memset(&t, 0, sizeof t);
        m17l_vd_set_text(&t, "burst");
        t.id = (uint16_t)(100 + i);
        t.flags = M17L_VD_F_ACKREQ | M17L_VD_F_DST;
        t.dst = B_ADDR;
        size_t n = m17l_vd_encode(&t, b);
        m17l_msgr_rx_packet(&N[1].m, 0x000000000E00ull + i, B_ADDR, b, n);
    }
    CHECK(N[1].m.rel.ack_dropped == 8 - M17L_REL_ACKQ);
}

/* ---- 13. a refused radio and the manual resend ---- */
static void test_fallbacks(void)
{
    /* an acknowledgement the radio keeps refusing falls back to the next voice transmission, once */
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "fallback", M17L_VIA_PACKET);
    run(500);
    N[1].slot_until = 0xFFFFFFFFu;
    run(9000);
#if M17L_RCPT_OWNER
    /* FP3.1: it waits, until it is late. Never in a voice transmission; every copy of the message starts the time again */
    CHECK(N[1].m.rel.ack_dropped == 0 && m17l_msgr_reliable_busy(&N[1].m));
    run(100000);
    CHECK(N[1].m.rel.ack_dropped == 1 && N[1].m.rel.ack_fallback == 0 && m17l_vd_tx_queued(&N[1].vtx) == 0 && N[1].sent_acks == 0);
#else
    CHECK(N[1].m.rel.ack_fallback == 1 && N[1].m.c.tx_acks_queued == 1);   /* once per acknowledgement */
    run(100000);                                          /* the sender's retries ask again: each one falls back too */
    CHECK(N[1].m.rel.ack_fallback == N[1].m.c.tx_acks_queued && N[1].m.rel.ack_fallback <= M17L_REL_MAX_TRIES);
#endif
    CHECK(!m17l_msgr_reliable_busy(&N[1].m) && N[1].m.n_inbox == 1);

    /* a message the radio refuses outright (no callsign) is FAILED, not retried */
    reset(true);
    N[0].addr = 0;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "no identity", M17L_VIA_PACKET);
    CHECK(sent0() != NULL && sent0()->state == M17L_MSG_FAILED && sent0()->why == M17L_WHY_IDENTITY);
    run(30000);
    CHECK(N[0].sent_packets == 0);

    /* the voice route is unchanged: no automatic retry */
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "by voice", M17L_VIA_VOICE);
    CHECK(sent0()->state == M17L_MSG_QUEUED && sent0()->due_ms == 0);
    run(60000);
    CHECK(sent0()->state == M17L_MSG_QUEUED && N[0].sent_packets == 0);
}

/* ---- 14. state names and the save image ---- */
static void test_states_and_image(void)
{
    CHECK(strcmp(m17l_state_name(M17L_MSG_AWAITING), "awaiting") == 0 && strcmp(m17l_state_name(M17L_MSG_EXPIRED), "expired") == 0);
    CHECK(strcmp(m17l_state_name(M17L_MSG_UNKNOWN), "unknown") == 0 && strcmp(m17l_state_name(M17L_MSG_REJECTED), "rejected") == 0);
    reset(true);
    drop_all_acks = true;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "to image", M17L_VIA_PACKET);
    run(1000);
    CHECK(sent0()->state == M17L_MSG_AWAITING);
    static uint8_t img[M17L_MSGR_IMG_MAX];
    size_t n = m17l_msgr_save(&N[0].m, img, sizeof img);
    CHECK(n > 0);
    boot_node(0, A_ADDR, true);
    CHECK(m17l_msgr_load(&N[0].m, img, n));
    CHECK(sent0() != NULL && sent0()->state == M17L_MSG_SENT);       /* AWAITING is kept as SENT */
    CHECK(sent0()->due_ms == 0 && tx_texts_from_a() == 0);              /* nothing is resent after a restart */
    run(60000);
    CHECK(tx_texts_from_a() == 0);
}

#if M17L_RCPT_OWNER
/* ---- 13b. FP3.1: a receipt is given to the radio within 13 s of the message, or not at all (docs/fp31/s3/ROLE.md) ---- */
static void test_receipts_in_time(void)
{
    for (unsigned last = 0; last < 2; last++) {
        reset(true);
        N[0].m.set.attempts = 1;
        m17l_msgr_send_text(&N[0].m, B_ADDR, "in time?", M17L_VIA_PACKET);
        while (N[1].m.n_inbox == 0) run(50);
        uint32_t heard = T;
        N[1].slot_until = 0xFFFFFFFFu;
        run(M17L_REL_ACK_HAND_MS - 2500);
        CHECK(N[1].sent_acks == 0);
        run(last ? 3000 : 0);
        N[1].slot_until = 0;
        run(30000);
        CHECK(N[1].sent_acks == (last ? 0 : 1) && T > heard);
    }
    /* the computer takes the receipts over: what waited is gone, and its end does not bring it back */
    reset(true);
    N[0].m.set.attempts = 1;
    m17l_msgr_send_text(&N[0].m, B_ADDR, "whose?", M17L_VIA_PACKET);
    while (N[1].m.n_inbox == 0) run(50);
    CHECK(m17l_msgr_reliable_busy(&N[1].m));
    m17l_msgr_set_host_owner(&N[1].m, true);
    CHECK(m17l_msgr_acks_end(&N[1].m) == 0 && !m17l_msgr_reliable_busy(&N[1].m));
    run(1000);
    m17l_msgr_set_host_owner(&N[1].m, false);
    run(30000);
    CHECK(N[1].sent_acks == 0 && sent0()->state == M17L_MSG_UNKNOWN);
}
#endif

#if M17L_REL_POLICY
/* ---- 15. the owner's repeat policy (RELIABLE_MESSAGING.md section 10) ---- */
static void test_repeat_policy(void)
{
    /* 1 to 3 transmissions, the same id, and the wire sees no other bytes */
    for (unsigned n = 0; n <= 4; n++) {
        unsigned want = n == 0 || n > 3 ? 3 : n;
        reset(true);
        drop_all_acks = true;
        N[0].m.set.attempts = (uint8_t)n;
        m17l_msgr_send_text(&N[0].m, B_ADDR, "again", M17L_VIA_PACKET);
        uint16_t id = sent0()->wire_id;
        run(90000);
        CHECK(tx_texts_from_a() == want && sent0()->state == M17L_MSG_UNKNOWN && sent0()->why == M17L_WHY_NONE);
        CHECK(sent0()->wire_id == id && N[1].m.n_inbox == 1);
    }
    /* a stop between two transmissions: no more of them, and a receipt that comes later still counts */
    for (unsigned who = 0; who < 3; who++) {
        reset(true);
        drop_all_acks = true;
        uint32_t l = m17l_msgr_send_text(&N[0].m, B_ADDR, "stop", M17L_VIA_PACKET);
        run(3000);
        CHECK(sent0()->state == M17L_MSG_AWAITING);
        CHECK(m17l_msgr_stop(&N[0].m, who == 0 ? l : 0, who == 1 ? M17L_WHY_INHIBIT : M17L_WHY_STOPPED) == 0);
        run(60000);
        CHECK(tx_texts_from_a() == 1 && sent0()->state == M17L_MSG_UNKNOWN);
        inject_ack(B_ADDR, A_ADDR, sent0()->wire_id, M17L_VD_ACK_OK);
        run(1000);
        CHECK(sent0()->state == M17L_MSG_DELIVERED);
    }
    /* not on air yet: the operator and TX inhibit end it, a computer's Abort does not (it is no repeat) */
    for (unsigned who = 0; who < 3; who++) {
        reset(true);
        chan_busy_until = T + 20000;
        uint32_t l = m17l_msgr_send_text(&N[0].m, B_ADDR, "waits", M17L_VIA_PACKET);
        run(3000);
        CHECK(sent0()->state == M17L_MSG_QUEUED);
        (void)m17l_msgr_stop(&N[0].m, who == 0 ? l : 0, who == 1 ? M17L_WHY_INHIBIT : M17L_WHY_STOPPED);
        run(60000);
        CHECK(who == 2 ? sent0()->state == M17L_MSG_DELIVERED
                       : tx_texts_from_a() == 0 && sent0()->state == M17L_MSG_FAILED && sent0()->why == (who ? M17L_WHY_INHIBIT : M17L_WHY_STOPPED));
    }
    /* while the radio has it: its token comes back for the binding, and after "stopped" nothing follows */
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "in the slot", M17L_VIA_PACKET);
    uint32_t tok = sent0()->tok;
    CHECK(tok != 0 && m17l_msgr_stop(&N[0].m, 0, M17L_WHY_STOPPED) == 0 && m17l_msgr_stop(&N[0].m, sent0()->local, M17L_WHY_STOPPED) == tok);
    air_clear();
    m17l_msgr_tx_result_why(&N[0].m, tok, false, M17L_WHY_STOPPED);
    run(60000);
    CHECK(tx_texts_from_a() == 1 && sent0()->state == M17L_MSG_FAILED && sent0()->why == M17L_WHY_STOPPED);
    /* the operator's own "send again" starts afresh, with the same id */
    uint16_t id = sent0()->wire_id;
    CHECK(m17l_msgr_resend(&N[0].m, sent0()->local));
    run(5000);
    CHECK(sent0()->state == M17L_MSG_DELIVERED && sent0()->wire_id == id);
    /* the radio never said what became of it: not repeated, and not the same as a station that did not answer */
    reset(true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "lost result", M17L_VIA_PACKET);
    air_clear();
    run(90000);
    CHECK(tx_texts_from_a() == 1 && sent0()->state == M17L_MSG_UNKNOWN && sent0()->why == M17L_WHY_NO_RESULT);
}
#endif

int main(void)
{
    test_delivery();
    test_host_owner();
    test_host_owner_leaves_midflight();
    test_lost_ack();
    test_lost_original();
    test_duplicate();
    test_wrong_sender_and_id();
    test_delayed_and_bounded();
    test_busy();
    test_gps_and_message();
    test_restart_and_rollover();
    test_broadcast();
    test_policy();
    test_fallbacks();
    test_states_and_image();
#if M17L_RCPT_OWNER
    test_receipts_in_time();
#endif
#if M17L_REL_POLICY
    test_repeat_policy();
#endif
    printf("m17l_reliable: %d checks, %d failures; sizeof(m17l_msgr_t)=%zu sizeof(m17l_msg_t)=%zu\n", checks, fails,
           sizeof(m17l_msgr_t), sizeof(m17l_msg_t));
    return fails != 0;
}
