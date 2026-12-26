/* SPDX-License-Identifier: MIT */
/* M17Link applications service (m17l_apps.h) */
#include "m17l_apps.h"

#include <stdio.h>
#include <string.h>

#if defined(__GNUC__)
#define BARRIER() __asm__ __volatile__("" ::: "memory")
#else
#define BARRIER() do { } while (0)
#endif

#define BROADCAST 0xFFFFFFFFFFFFull
#define SAVE_DELAY_MS 5000u
#ifndef M17L_APPS_NO_PERSIST
#define M17L_APPS_NO_PERSIST 0
#endif
/* the save image's buffer: 4096 bytes, or what a larger messenger (CONFIG_M17LINK_MSG_LONG) can write */
#define IMG_MAX (M17L_MSGR_IMG_MAX > 4096u ? M17L_MSGR_IMG_MAX : 4096u)

/* ---- ops trampolines ---- */
static uint32_t a_send(void *c, uint64_t dst, uint8_t t, const uint8_t *d, size_t n)
{
    m17l_apps_t *a = c;
    return a->ops.send_packet != NULL ? a->ops.send_packet(a->ops.ctx, dst, t, d, n) : 0;
}
static uint64_t a_own(void *c) { m17l_apps_t *a = c; return a->ops.own != NULL ? a->ops.own(a->ops.ctx) : 0; }
static uint32_t a_now(void *c) { m17l_apps_t *a = c; return a->ops.now_ms != NULL ? a->ops.now_ms(a->ops.ctx) : 0; }
static void a_notify(void *c, const m17l_msg_t *m)
{
    m17l_apps_t *a = c;
    a->dirty = true;
    if (a->ops.notify != NULL)
        a->ops.notify(a->ops.ctx, m);
}
static uint8_t a_why(void *c) { m17l_apps_t *a = c; return a->ops.packet_why != NULL ? a->ops.packet_why(a->ops.ctx) : 0; }
static bool a_loc(void *c, m17l_vd_location_t *o) { m17l_apps_t *a = c; return a->ops.location != NULL && a->ops.location(a->ops.ctx, o); }
static uint32_t a_ctx(void *c) { m17l_apps_t *a = c; return a->ops.context != NULL ? a->ops.context(a->ops.ctx) : 0; }
static uint16_t a_seed(void *c) { m17l_apps_t *a = c; return a->ops.seed != NULL ? a->ops.seed(a->ops.ctx) : 1; }
static bool a_bat(void *c, m17l_vd_battery_t *o) { m17l_apps_t *a = c; return a->ops.battery != NULL && a->ops.battery(a->ops.ctx, o); }

/* ---- automatic position reports (CONFIG_M17LINK_POSREP) ---- */
#if M17L_APPS_POSREP
static const uint16_t PR_EVERY_S[M17L_POSREP_EVERY_N] = {0u, 15u, 30u, 60u, 120u, 300u, 600u};
static const uint16_t PR_MOVE_M[M17L_POSREP_MOVE_N] = {0u, 25u, 50u, 100u, 250u, 500u};

uint16_t m17l_apps_posrep_every_s(uint8_t every) { return every < M17L_POSREP_EVERY_N ? PR_EVERY_S[every] : 0u; }
uint16_t m17l_apps_posrep_move_m(uint8_t move) { return move < M17L_POSREP_MOVE_N ? PR_MOVE_M[move] : 0u; }
static const uint16_t PR_ACC_M[M17L_POSREP_ACC_N] = {0u, 20u, 50u, 100u};
uint16_t m17l_apps_posrep_acc_m(uint8_t acc) { return acc < M17L_POSREP_ACC_N ? PR_ACC_M[acc] : 0u; }

const char *m17l_apps_posrep_name(uint8_t d)
{
    static const char *const n[] = {"wait", "off", "no_fix", "stale", "too_soon", "tx_blocked", "poor_accuracy",
                                    "battery", "send_first", "send_moved", "send_periodic", "send_manual"};
    return d < sizeof n / sizeof n[0] ? n[d] : "?";
}

static void pr_forget(m17l_apps_posrep_t *p)
{
    uint32_t failed = p->failed;
    uint8_t every = p->every, move = p->move, acc = p->acc;
    memset(p, 0, sizeof *p);
    p->every = every;
    p->move = move;
    p->acc = acc;
    p->failed = failed;
    p->last = M17L_POSREP_DISABLED;
}

void m17l_apps_posrep_set_acc(m17l_apps_t *a, uint8_t acc) { a->pr.acc = acc < M17L_POSREP_ACC_N ? acc : 0u; }

#if M17L_RC23_TX
/* The one sharing state: where the operator confirmed sending the position to, 0 for nowhere */
static uint64_t share_dst(const m17l_apps_t *a) { return a->rc23.tx.armed_dst; }
#else
static uint64_t share_dst(const m17l_apps_t *a) { return a->msgr.set.share_location ? BROADCAST : 0u; }
#endif

bool m17l_apps_posrep_sharing(const m17l_apps_t *a) { return share_dst(a) != 0u; }

void m17l_apps_posrep_set(m17l_apps_t *a, uint8_t every, uint8_t move)
{
    a->pr.every = every < M17L_POSREP_EVERY_N ? every : 0u;
    a->pr.move = move < M17L_POSREP_MOVE_N ? move : 0u;
}

/* The radio's verdict on the report in flight: a report it did not send is not counted as the last one, and the next
 * try waits the minimum interval (a busy channel is not hammered) */
static void pr_result(m17l_apps_t *a, bool sent, uint32_t now)
{
    m17l_apps_posrep_t *p = &a->pr;
    p->tok = 0;
    if (sent)
        return;
    p->r.have_last = p->undo_have;
    p->r.last_ms = p->undo_ms;
    p->r.last_lat_e7 = p->undo_lat;
    p->r.last_lon_e7 = p->undo_lon;
    if (p->r.sent != 0)
        p->r.sent--;
    p->failed++;
    p->hold_until_ms = (now + M17L_POSREP_MIN_S * 1000u) | 1u;
}

static m17l_posrep_cfg_t pr_cfg(const m17l_apps_posrep_t *p)
{
    m17l_posrep_cfg_t c = M17L_POSREP_CFG_HANDHELD;
    c.min_interval_s = M17L_POSREP_MIN_S;
    c.max_interval_s = PR_EVERY_S[p->every];
    c.move_m = PR_MOVE_M[p->move];
    c.stale_s = M17L_POSREP_STALE_S;
    c.max_acc_m = PR_ACC_M[p->acc];
    return c;
}

#if M17L_RC23_TX
static void context_look(m17l_apps_t *a);
#endif

/* A report to the radio now: the decision d said yes for the fix f. False when the radio has no room */
static bool pr_send(m17l_apps_t *a, const m17l_posrep_fix_t *f, uint32_t now)
{
    m17l_apps_posrep_t *p = &a->pr;
    m17l_vd_location_t l;
    memset(&l, 0, sizeof l);
    l.lat_e7 = f->lat_e7;
    l.lon_e7 = f->lon_e7;
    uint32_t tok = m17l_msgr_send_location_to(&a->msgr, share_dst(a), &l);
    if (tok == 0u) {
        p->failed++;
        p->hold_until_ms = (now + M17L_POSREP_MIN_S * 1000u) | 1u;
        return false;
    }
    p->undo_have = p->r.have_last;
    p->undo_ms = p->r.last_ms;
    p->undo_lat = p->r.last_lat_e7;
    p->undo_lon = p->r.last_lon_e7;
    m17l_posrep_sent(&p->r, f, now);
    p->tok = tok;
    return true;
}

#if M17L_RELIABLE
/* The radio is free for a report: the host says so, and (reliable messaging) no acknowledgement or message is
 * waiting for its turn or for its first acknowledgement. Reports yield; they are not dropped. */
static bool pr_radio_free(const m17l_apps_t *a)
{
    if (a->ops.posrep_tx_ok == NULL || !a->ops.posrep_tx_ok(a->ops.ctx))
        return false;
    return !m17l_msgr_reliable_busy(&a->msgr);
}
#else
#define pr_radio_free(a) ((a)->ops.posrep_tx_ok != NULL && (a)->ops.posrep_tx_ok((a)->ops.ctx))
#endif

uint8_t m17l_apps_posrep_manual(m17l_apps_t *a)
{
    m17l_apps_posrep_t *p = &a->pr;
    uint32_t now = a_now(a);
    m17l_posrep_decision_t d;
#if M17L_RC23_TX
    context_look(a);                            /* confirmed for a channel the radio has left: not confirmed */
#endif
    if (share_dst(a) == 0u) {
        d = M17L_POSREP_DISABLED;
    } else if (p->tok != 0u) {
        d = M17L_POSREP_TOO_SOON;               /* the radio still has the last one */
    } else {
        m17l_posrep_fix_t f;
        memset(&f, 0, sizeof f);
        bool have = a->ops.posrep_fix != NULL && a->ops.posrep_fix(a->ops.ctx, &f);
        bool tx_ok = pr_radio_free(a);
        m17l_posrep_cfg_t cfg = pr_cfg(p);
        d = m17l_posrep_check_manual(&p->r, &cfg, have ? &f : NULL, tx_ok, now);
        if (d == M17L_POSREP_SEND_MANUAL && !pr_send(a, &f, now))
            d = M17L_POSREP_TX_BLOCKED;
    }
    p->man = (uint8_t)d;
    return p->man;
}

/* Once a second (UI task). Noinline: its locals stay off the poll's frame when nothing is due */
#if defined(_MSC_VER)
#define M17L_NOINLINE __declspec(noinline)
#else
#define M17L_NOINLINE __attribute__((noinline))
#endif
static M17L_NOINLINE void pr_tick(m17l_apps_t *a, uint32_t now)
{
    m17l_apps_posrep_t *p = &a->pr;
    bool share = a->msgr.set.share_location;
    bool on = share && (p->every != 0u || p->move != 0u);
#if M17L_RC23_TX
    on = false;                 /* automatic reports are RC2.3's alone (m17l_rtx) */
    share = share_dst(a) != 0u;
#endif
    if (!on) {
        p->tx_prev = false;
        if (p->active || p->last != M17L_POSREP_DISABLED || (!share && p->r.have_last))
            pr_forget(p);       /* a report in flight is left to the radio; its result is no longer ours */
        return;
    }
    p->active = true;
    if (p->tok != 0u || (uint32_t)(now - p->check_ms) < M17L_POSREP_CHECK_MS)
        return;
    p->check_ms = now;
    if (p->hold_until_ms != 0u) {
        if ((int32_t)(now - p->hold_until_ms) < 0)
            return;
        p->hold_until_ms = 0;
    }
    m17l_posrep_fix_t f;
    memset(&f, 0, sizeof f);
    bool have = a->ops.posrep_fix != NULL && a->ops.posrep_fix(a->ops.ctx, &f);
    m17l_posrep_cfg_t cfg = pr_cfg(p);
    /* the channel must have been free at the previous check too: a call or another station starting is not
     * interrupted by a report that was decided in the same second */
    bool free_now = pr_radio_free(a);
    bool tx_ok = free_now && p->tx_prev;
    p->tx_prev = free_now;
    uint8_t bat = a->ops.battery_level != NULL ? a->ops.battery_level(a->ops.ctx) : 0u;
    m17l_posrep_decision_t d = m17l_posrep_check(&p->r, &cfg, have ? &f : NULL, true, tx_ok,
                                                 bat > M17L_POSREP_BAT_CRITICAL ? M17L_POSREP_BAT_CRITICAL
                                                                                : (m17l_posrep_bat_t)bat, now);
    p->last = (uint8_t)d;
    if (m17l_posrep_is_send(d))
        (void)pr_send(a, &f, now);
}
#endif

#if M17L_DATAONLY
/* A whole message: true, and only then acknowledged COMPLETE, when it is in the inbox */
static bool do_accept(void *ctx, aplm_rx_t *rx)
{
    m17l_apps_t *a = ctx;
    if (rx->kind != APLM_KIND_TEXT || rx->total >= sizeof rx->buf)
        return false;
    rx->buf[rx->total] = 0u;
    if (!m17l_msgr_rx_app(&a->msgr, a->dataonly.from, a_own(a), (const char *)rx->buf, rx->total))
        return false;
    a->dirty = true;
    return true;
}
#endif

void m17l_apps_init(m17l_apps_t *a, const m17l_apps_ops_t *ops)
{
    memset(a, 0, sizeof *a);
    if (ops != NULL)
        a->ops = *ops;
    m17l_vd_tx_init(&a->vtx);
    m17l_msgr_ops_t mo = {a_send, a_own, a_now, a_notify, a_loc, a_bat, a, a_why, NULL, NULL};
    if (a->ops.context != NULL)
        mo.context = a_ctx;
    if (a->ops.seed != NULL)
        mo.seed = a_seed;
    m17l_msgr_init(&a->msgr, &mo, &a->vtx);
    m17l_lt_ops_t lo = {a_send, a_own, a};
    m17l_lt_init(&a->lt, &lo);
#if M17L_DATAONLY
    /* only what this radio can take in: a text its inbox holds. Anything else is answered REJECTED */
    aplm_rx_init(&a->dataonly.rx, 1u << APLM_KIND_TEXT, M17L_DATAONLY_PARTIAL_TTL_MS);
    a->dataonly.rx.max_total = M17L_MSGR_TEXT;
    a->dataonly.rx.accept = do_accept;
    a->dataonly.rx.accept_ctx = a;
#endif
#if M17L_APPS_SCOPE
    m17l_scope_init(&a->scope, &a->ops.scope);
#endif
#if M17L_APPS_POSREP
    a->pr.last = M17L_POSREP_DISABLED;
#endif
#if M17L_RC23
    m17l_rdry_init(&a->rc23.dry, a_now(a));      /* sharing OFF, empty bucket, after every start */
    m17l_rtel_init(&a->rc23.rx);                 /* no peer */
#endif
#if M17L_RC23_TX
    m17l_rtx_init(&a->rc23.tx);                  /* disarmed */
#endif
#if !M17L_APPS_NO_PERSIST
    if (a->ops.load != NULL) {
        static uint8_t img[IMG_MAX];
        size_t n = 0;
        if (a->ops.load(a->ops.ctx, img, sizeof img, &n) && n > 0 && m17l_msgr_load(&a->msgr, img, n))
            a->c.loads++;
    }
#endif
}

/* ---- real-time producers (M17 receiver task) ---- */
void m17l_apps_rx_slot(m17l_apps_t *a, uint64_t src, uint64_t dst, const uint8_t *data8)
{
    uint8_t h = a->slot_head;
    if ((uint8_t)(h - a->slot_tail) >= M17L_APPS_SLOT_RING) {
        a->c.slots_dropped++;
        return;
    }
    m17l_apps_slot_t *s = &a->slot_ring[h % M17L_APPS_SLOT_RING];
    s->src = src;
    s->dst = dst;
    s->lost = data8 == NULL;
    if (data8 != NULL)
        memcpy(s->data, data8, 8);
    BARRIER();
    a->slot_head = (uint8_t)(h + 1);
    a->c.slots_in++;
    uint8_t depth = (uint8_t)(h + 1 - a->slot_tail);
    if (depth > a->c.slot_hwm)
        a->c.slot_hwm = depth;
}

void m17l_apps_rx_packet(m17l_apps_t *a, uint64_t src, uint64_t dst, uint8_t type, const uint8_t *data, size_t len)
{
    if (len > M17L_APPS_PKT_MAX) {
        a->c.pkts_too_long++;
        if (type != 0x05)
            return;
        /* an SMS longer than this radio stores (another radio may send up to 821 bytes): keep its start. The
         * messenger cuts it on a character boundary and marks it M17L_MSG_F_CUT, so the UI can say so */
        len = M17L_APPS_PKT_MAX;
    }
    bool ours = type == 0x05 || (type == 0x00 && len >= M17L_VD_HDR_MIN && data[0] == M17L_VD_MAGIC);
#if M17L_DATAONLY
    ours = ours || (type == 0x00 && len >= 4 && (data[0] >> 4) == 1u && (data[0] & 15u) >= APLM_T_DATA && (data[0] & 15u) <= APLM_T_QUERY);
#endif
    if (!ours)
        return;                         /* only SMS and VD messages (and APL with the DATA ONLY receiver) are ours: everything else costs nothing */
    uint8_t h = a->pkt_head;
    if ((uint8_t)(h - a->pkt_tail) >= M17L_APPS_PKT_RING) {
        a->c.pkts_dropped++;
        return;
    }
    m17l_apps_pkt_t *p = &a->pkt_ring[h % M17L_APPS_PKT_RING];
    p->src = src;
    p->dst = dst;
    p->type = type;
    p->len = (uint8_t)len;
    memcpy(p->data, data, len);
#if M17L_RC21
    p->rssi = a->ops.rssi != NULL ? a->ops.rssi(a->ops.ctx) : (int16_t)M17L_LT_NO_RSSI;   /* sampled now, with this packet */
#endif
    BARRIER();
    a->pkt_head = (uint8_t)(h + 1);
    a->c.pkts_in++;
    uint8_t depth = (uint8_t)(h + 1 - a->pkt_tail);
    if (depth > a->c.pkt_hwm)
        a->c.pkt_hwm = depth;
}

/* ---- audio callback ---- */
bool m17l_apps_tx_data(m17l_apps_t *a, uint8_t out[8], uint32_t now_ms)
{
    a->c.tx_data_calls++;
    /* a gap means a new transmission: a message cut by the last one's end starts over (its receiver lost it) */
    if ((uint32_t)(now_ms - a->tx_last_ms) > 200u && a->vtx.off != 0) {
        m17l_vd_tx_restart(&a->vtx);
        a->c.tx_restarts++;
    }
    a->tx_last_ms = now_ms;
    bool filled = m17l_vd_tx_slot(&a->vtx, out);
    if (filled)
        a->c.tx_data_filled++;
    return filled;
}

/* ---- UI task ---- */
static void deliver_slot(m17l_apps_t *a, const m17l_apps_slot_t *s, uint32_t now)
{
    if (a->stream_open && s->src != a->stream_src) {
        m17l_msgr_rx_end(&a->msgr);
    }
    a->stream_open = true;
    a->stream_src = s->src;
    a->last_slot_ms = now;
    m17l_lt_voice_frame(&a->lt, s->lost != 0);
    m17l_msgr_rx_slot(&a->msgr, s->src, s->dst, s->data, s->lost != 0);
}

#if M17L_DATAONLY
/* An APL packet (first byte 0x1t: version 1, type t) for the receiver. VD starts with 0xD1, an SMS is another packet type */
static bool do_is_apl(const m17l_apps_pkt_t *p)
{
    return p->type == 0x00 && p->len >= 4 && (p->data[0] >> 4) == 1u && (p->data[0] & 15u) >= APLM_T_DATA &&
           (p->data[0] & 15u) <= APLM_T_QUERY;
}

static void do_rx(m17l_apps_t *a, const m17l_apps_pkt_t *p, uint32_t now)
{
    m17l_apps_dataonly_t *d = &a->dataonly;
    uint8_t ack[APLM_ACK_MAX];
    size_t al = 0;
    d->packets++;
    uint64_t me = a_own(a);
    if (me == 0u || p->dst != me || p->src == 0u || p->src >= BROADCAST) {
        d->not_for_us++;                /* another station's, everyone's, or this radio has no address: never answered */
        return;
    }
    d->from = p->src;
#if M17L_RELIABLE
    /* a gateway host on the cable owns acknowledgements (RELIABLE_MESSAGING.md 8.4): the radio keeps no second APL
     * receiver, so exactly one side answers the sender */
    if (a->ops.host_gateway != NULL && a->ops.host_gateway(a->ops.ctx)) {
        d->host_owned++;
        return;
    }
#endif
    if (aplm_rx_packet(&d->rx, (uint32_t)p->src ^ (uint32_t)(p->src >> 32), now, p->data, p->len, ack, &al) == APLM_RX_COMPLETE)
        d->delivered++;
    if (al != 0 && !a->msgr.set.receipts) {
        d->receipts_off++;              /* the operator's setting holds for every kind of receipt */
        al = 0;
    }
    if (al != 0) {
        if (d->ack_len != 0)
            d->acks_dropped++;          /* one waiting at most: the sender asks again (QUERY) */
        memcpy(d->ack, ack, al);
        d->ack_len = (uint8_t)al;
        d->ack_dst = p->src;
#if M17L_RCPT_OWNER
        d->ack_ms = now;
#endif
    }
}

/* From the poll: age out a stalled partial, and send the waiting acknowledgement when the radio is free for it, through
 * the same packet slot, TX gate and channel check as a message (m17l_msgr_reliable_busy is the arbitration) */
static void do_poll(m17l_apps_t *a, uint32_t now)
{
    m17l_apps_dataonly_t *d = &a->dataonly;
    (void)aplm_rx_expire(&d->rx, now);
#if M17L_RCPT_OWNER
    if (d->ack_len != 0 && (uint32_t)(now - d->ack_ms) >= M17L_REL_ACK_HAND_MS) {
        d->ack_len = 0;                 /* late: the sender asks again (QUERY) */
        d->acks_dropped++;
    }
#endif
    if (d->ack_len == 0 || d->tok != 0u || a->ops.send_packet == NULL || m17l_msgr_reliable_busy(&a->msgr))
        return;
    if (a->ops.posrep_tx_ok != NULL && !a->ops.posrep_tx_ok(a->ops.ctx))
        return;
    uint32_t tok = a->ops.send_packet(a->ops.ctx, d->ack_dst, 0x00, d->ack, d->ack_len);
    if (tok != 0u) {
        d->tok = tok;
        d->ack_len = 0;
    }
}
#endif

#if M17L_RC23
/* Out of line, three arguments: the receiver's seven would put outgoing arguments in the frame deliver_pkt is
 * inlined into (m17l_apps_poll, on the UI task's deepest path) */
static M17L_NOINLINE bool rc23_rx(m17l_apps_t *a, const m17l_apps_pkt_t *p, uint32_t now)
{
    return m17l_rtel_rx(&a->rc23.rx, p->src, p->dst, a_own(a), p->data, p->len, now) != M17L_RTEL_PASS;
}
#endif

static void deliver_pkt(m17l_apps_t *a, const m17l_apps_pkt_t *p, uint32_t now)
{
#if M17L_DATAONLY
    if (do_is_apl(p)) {
        do_rx(a, p, now);
        return;
    }
#endif
#if M17L_RC21
    /* the inbox entry this packet makes, if any, is the one with the next local id: tag it with this packet's own
     * measurement (a duplicate or an acknowledgement makes none, and keeps none) */
    uint32_t first_new = a->msgr.next_local;
    uint32_t meta = m17l_rxm_make(p->rssi, p->rssi != (int16_t)M17L_LT_NO_RSSI, p->type == 0x05);
#define RXM_TAG() do { if (a->msgr.n_inbox > 0 && a->msgr.inbox[0].local == first_new) a->msgr.inbox[0].tok = meta; } while (0)
#else
#define RXM_TAG() do { } while (0)
#endif
    if (p->type == 0x05) {
        char text[M17L_APPS_PKT_MAX + 1];
        size_t n = p->len;
        memcpy(text, p->data, n);
        text[n] = '\0';         /* the SMS's own NUL, if any, ends it earlier */
        m17l_msgr_rx_sms(&a->msgr, p->src, p->dst, text);
        RXM_TAG();
        a->dirty = true;
        return;
    }
#if M17L_RC23
    /* D1 / DT1 only (a 12-byte location, VD type 9); everything else, v1 locations included, goes on as before */
    if (rc23_rx(a, p, now))
        return;
#endif
    m17l_vd_msg_t m;
    if (m17l_vd_decode(p->data, p->len, &m) > 0 && (m.type == M17L_VD_LINKTEST || m.type == M17L_VD_ECHO)) {
        int16_t rssi = a->ops.rssi != NULL ? a->ops.rssi(a->ops.ctx) : (int16_t)M17L_LT_NO_RSSI;
        m17l_lt_rx(&a->lt, p->src, (m.flags & M17L_VD_F_DST) ? m.dst : p->dst, &m, rssi, INT32_MIN, now);
        return;
    }
    if (m17l_msgr_rx_packet(&a->msgr, p->src, p->dst, p->data, p->len))
        a->dirty = true;
    RXM_TAG();
#undef RXM_TAG
}

#if M17L_HD_TX
static uint16_t rc23_caps(const m17l_rsrc_pos_t *pos)
{
    return M17L_DT1_CAP_LOC_V1 | M17L_DT1_CAP_LOC_D1 | M17L_DT1_CAP_POSREP | M17L_DT1_CAP_DT1 | M17L_DT1_CAP_TEXT |
           M17L_DT1_CAP_VOICE | M17L_DT1_CAP_ACK | (pos->gps_on ? M17L_DT1_CAP_GNSS : 0u);
}
#endif

#if M17L_HD
#if !M17L_RC21 || !M17L_RC23
#error "M17L_HD needs M17L_RC21 (where a message came from) and M17L_RC23 (telemetry)"
#endif
/* The rest of a VD message around type and body. By hand: m17l_vd_encode leaves out the telemetry type on purpose */
static size_t hd_vd(uint8_t *vd, const uint8_t *obj, size_t len)
{
    vd[0] = M17L_VD_MAGIC;
    vd[2] = 0;
    vd[3] = obj[4];             /* the low half of the object's id */
    vd[4] = obj[5];
    vd[5] = (uint8_t)len;
    uint16_t crc = m17l_vd_crc(vd, 6u + len);
    vd[6u + len] = (uint8_t)(crc >> 8);
    vd[7u + len] = (uint8_t)crc;
    return 8u + len;
}

M17L_NOINLINE bool m17l_apps_rx_hd(m17l_apps_t *a, uint64_t src, const uint8_t *obj, size_t n)
{
    static union {              /* the UI task's stack has no room for either */
        char text[M17L_MSGR_TEXT + 1];
        uint8_t vd[M17L_VD_MSG_MAX];
    } u;
    uint32_t first_new = a->msgr.next_local;

    if (n <= 10u || obj[0] != 0xD1u)
        return false;
    size_t len = n - 10u;
    if (obj[1] == 1u) {
        if (len > M17L_MSGR_TEXT)
            return false;
        memcpy(u.text, obj + 10, len);
        u.text[len] = '\0';
        if (!m17l_msgr_rx_app(&a->msgr, src, a_own(a), u.text, len))
            return false;
    } else if ((obj[1] == 2u && (len == M17L_VD_LOC_V1_LEN || len == M17L_D1_LEN || len == M17L_VD_LOC_V2_LEN)) ||
               (obj[1] == 3u && len == M17L_DT1_LEN)) {
        /* the frame of a data packet, so that both ways in have one set of checks */
        u.vd[1] = obj[1] == 2u ? (uint8_t)M17L_VD_LOCATION : (uint8_t)M17L_DT1_VD_TYPE_PROPOSED;
        memcpy(u.vd + 6, obj + 10, len);
        size_t k = hd_vd(u.vd, obj, len);
        m17l_rtel_res_t r = m17l_rtel_rx(&a->rc23.rx, src, a_own(a), a_own(a), u.vd, k, a->ops.now_ms(a->ops.ctx));
        if (r == M17L_RTEL_MALFORMED || r == M17L_RTEL_BAD_VERSION)
            return false;
        if (r == M17L_RTEL_OLDER || r == M17L_RTEL_DUP)
            return true;
        if (r != M17L_RTEL_PASS) {
            /* D1 and DT1: the telemetry page has them if they are from the station chosen there. A position is kept for any
             * station, as a v1 position is; a telemetry report nobody will see is counted as refused */
            static m17l_d1_rx_t d;
            if (obj[1] != 2u)
                return r != M17L_RTEL_NO_PEER && r != M17L_RTEL_OTHER_SRC;
            if (m17l_d1_decode(obj + 10, M17L_D1_LEN, &d) != M17L_D1_OK || d.fix == M17L_D1_FIX_NONE)
                return false;
            memset(u.vd + 6, 0, M17L_VD_LOC_V1_LEN);
            for (unsigned i = 0; i < 4u; i++) {
                u.vd[6 + i] = (uint8_t)((uint32_t)d.lat_e7 >> (24u - 8u * i));
                u.vd[10 + i] = (uint8_t)((uint32_t)d.lon_e7 >> (24u - 8u * i));
            }
            k = hd_vd(u.vd, obj, M17L_VD_LOC_V1_LEN);
        }
        if (!m17l_msgr_rx_packet(&a->msgr, src, a_own(a), u.vd, k))
            return false;
    } else {
        return false;
    }
    if (a->msgr.n_inbox > 0 && a->msgr.inbox[0].local == first_new) {
        a->msgr.inbox[0].tok = M17L_RXM_RF | M17L_RXM_HD;
        a->dirty = true;
    }
    return true;
}
#endif

#if M17L_HD_TX
M17L_NOINLINE size_t m17l_apps_hd_report(m17l_apps_t *a, uint8_t kind, uint8_t out[M17L_HD_ENVELOPE + 16u])
{
    static uint8_t vd[M17L_VD_MSG_MAX];         /* UI task */
    static m17l_rsrc_pos_t pos;
    static m17l_rsrc_dev_t dev;
    bool unused = false;
    if (a->ops.rc23_inputs == NULL)
        return 0;
    memset(&pos, 0, sizeof pos);
    memset(&dev, 0, sizeof dev);
    dev.peer = a->rc23.rx.peer;
    a->ops.rc23_inputs(a->ops.ctx, &pos, &dev, &unused);
    m17l_msgr_wire_ready(&a->msgr);
    uint16_t id = a->msgr.next_wire++;
    size_t n = m17l_rtx_build(kind == 2u ? M17L_RPOL_POS : M17L_RPOL_TEL, M17L_LOCFMT_D1, id, &pos, &dev, rc23_caps(&pos), a->rc23.uptime_s,
                              a_now(a), vd);
    if (n <= 8u || n - 8u > 16u)
        return 0;
    /* the body between the VD message's six header bytes and its CRC */
    memset(out, 0, M17L_HD_ENVELOPE);
    out[0] = 0xD1u;
    out[1] = kind;
    out[4] = (uint8_t)(id >> 8);
    out[5] = (uint8_t)id;
    memcpy(out + M17L_HD_ENVELOPE, vd + 6, n - 8u);
    return M17L_HD_ENVELOPE + n - 8u;
}
#endif

void m17l_apps_flush(m17l_apps_t *a)
{
#if !M17L_APPS_NO_PERSIST
    if (!a->dirty || a->ops.save == NULL)
        return;
    static uint8_t img[IMG_MAX];
    size_t n = m17l_msgr_save(&a->msgr, img, sizeof img);
    if (n != 0 && a->ops.save(a->ops.ctx, img, n))
        a->c.saves++;
    else
        a->c.save_fail++;
#endif
    a->dirty = false;
}

#if M17L_RC23
#define RC23_CHECK_MS 1000u
#if M17L_RC23_TX
/* The packet slot as the messenger's location report uses it: M17 packet type 0x00 */
static uint32_t rc23_send(void *c, uint64_t dst, const uint8_t *d, size_t n)
{
    m17l_apps_t *a = c;
    uint32_t tok = a->ops.send_packet != NULL ? a->ops.send_packet(a->ops.ctx, dst, 0x00, d, n) : 0u;
    if (tok != 0u)
        a->msgr.c.tx_packets++;
    return tok;
}
#endif
/* Once a second, on its own frame (not under the messenger's): read the inputs, run the policy in dry run. Nothing
 * is built, queued or sent. busy: the radio cannot start a transmission of its own, or a message is pending */
static M17L_NOINLINE void rc23_tick(m17l_apps_t *a, uint32_t now)
{
    if (a->rc23.started && (uint32_t)(now - a->rc23.next_ms) >= 0x80000000u)
        return;
    a->rc23.started = true;
    a->rc23.next_ms = now + RC23_CHECK_MS;
    m17l_rsrc_pos_t pos;
    m17l_rsrc_dev_t dev;
    bool radio_free = false;
    memset(&pos, 0, sizeof pos);
    memset(&dev, 0, sizeof dev);
    dev.peer = a->rc23.rx.peer;
    if (a->ops.rc23_inputs != NULL)
        a->ops.rc23_inputs(a->ops.ctx, &pos, &dev, &radio_free);
    bool busy = !radio_free || m17l_vd_tx_queued(&a->vtx) != 0;
#if M17L_RELIABLE
    busy = busy || m17l_msgr_reliable_busy(&a->msgr);
#endif
#if M17L_DATAONLY
    busy = busy || a->dataonly.ack_len != 0u || a->dataonly.tok != 0u;     /* an acknowledgement goes first */
#endif
#if M17L_APPS_POSREP
    busy = busy || a->pr.tok != 0u;              /* a legacy report (manual) still in the slot */
#endif
    a->rc23.uptime_s = m17l_rsrc_uptime_s(&a->rc23.up, now);
    m17l_rpol_in_t in;
    m17l_rsrc_rpol_in(&pos, &dev, now, busy, &in);
#if M17L_RC23_TX
    bool able = a->ops.rc23_tx_able != NULL && a->ops.rc23_tx_able(a->ops.ctx) && a_own(a) != 0u;
    uint16_t caps = M17L_DT1_CAP_LOC_V1 | M17L_DT1_CAP_LOC_D1 | M17L_DT1_CAP_POSREP | M17L_DT1_CAP_DT1 |
                    M17L_DT1_CAP_TEXT | M17L_DT1_CAP_VOICE | (pos.gps_on ? M17L_DT1_CAP_GNSS : 0u);
#if M17L_RELIABLE
    caps |= M17L_DT1_CAP_ACK;
#endif
    m17l_msgr_wire_ready(&a->msgr);
    m17l_rtx_ops_t o = { rc23_send, a, &a->msgr.next_wire, caps };
    m17l_rtx_step(&a->rc23.tx, &a->rc23.dry, &in, able, &pos, &dev, a->rc23.uptime_s, &o);
#else
    m17l_rdry_step(&a->rc23.dry, &in);
#endif
}

const m17l_rdry_t *m17l_apps_rc23_dry(const m17l_apps_t *a) { return &a->rc23.dry; }
const m17l_rtel_t *m17l_apps_rc23_rx(const m17l_apps_t *a) { return &a->rc23.rx; }

int m17l_apps_rc23_set_cfg(m17l_apps_t *a, const m17l_rcfg_t *cfg)
{
    int e = m17l_rdry_set_cfg(&a->rc23.dry, cfg);
    if (e == M17L_RPOL_OK)
        m17l_rtel_set_peer(&a->rc23.rx, cfg->gateway);
#if M17L_RC23_TX
    if (e == M17L_RPOL_OK && a->rc23.tx.armed_dst != m17l_rcfg_dst(cfg))
        m17l_rtx_arm(&a->rc23.tx, 0);            /* a new destination needs the operator's confirmation again */
#endif
    return e;
}
#if M17L_RC23_TX
void m17l_apps_rc23_arm(m17l_apps_t *a, bool on)
{
    context_look(a);                            /* the confirmation is for the channel in use now */
    if (on) {
        m17l_rtx_arm(&a->rc23.tx, m17l_rcfg_dst(&a->rc23.dry.pol.cfg));
        return;
    }
    m17l_rcfg_t c = a->rc23.dry.pol.cfg;
    c.sharing = M17L_SHARE_OFF;
    (void)m17l_apps_rc23_set_cfg(a, &c);
    m17l_rtx_arm(&a->rc23.tx, 0);
}
const m17l_rtx_t *m17l_apps_rc23_tx(const m17l_apps_t *a) { return &a->rc23.tx; }
#endif
#endif

/* The radio left the channel (or VFO frequency, or CAN) that this service's own waiting transmissions were made for:
 * they end here. Sharing needs the operator's confirmation again; the messenger ends its own messages itself */
static void context_look(m17l_apps_t *a)
{
    uint32_t cx = a_ctx(a);
    if (cx == a->cx)
        return;
    a->cx = cx;
#if M17L_RELIABLE
    m17l_msgr_drop_acks(&a->msgr);
#endif
#if M17L_DATAONLY
    a->dataonly.ack_len = 0;
    aplm_rx_cancel(&a->dataonly.rx);
#endif
#if M17L_RC23_TX
    m17l_rtx_arm(&a->rc23.tx, 0);
#endif
    m17l_lt_stop(&a->lt);
    (void)m17l_lt_respond(&a->lt, false, false, a_now(a));
}

#if M17L_RCPT_OWNER
/* Who answers now, before this poll's packets are looked at. A computer that takes the receipts over ends the radio's own */
static M17L_NOINLINE void owner_look(m17l_apps_t *a)
{
    bool was = a->msgr.host_owner, host = a->ops.host_gateway != NULL && a->ops.host_gateway(a->ops.ctx);

    m17l_msgr_set_host_owner(&a->msgr, host);
    if (!host || was)
        return;
    uint32_t tok = m17l_msgr_acks_end(&a->msgr);
#if M17L_DATAONLY
    a->dataonly.ack_len = 0;
    if (tok == 0u)
        tok = a->dataonly.tok;
#endif
    if (tok != 0u && a->ops.withdraw != NULL)
        a->ops.withdraw(a->ops.ctx, tok);
}
#endif

void m17l_apps_poll(m17l_apps_t *a)
{
    uint32_t now = a_now(a);
#if M17L_RCPT_OWNER
    owner_look(a);
#endif
#if M17L_RC23_TX
    a->msgr.set.share_location = false;         /* the RC2.3 sharing state is the only one */
    m17l_apps_posrep_set(a, 0, 0);
#endif

    while (a->slot_tail != a->slot_head) {
        BARRIER();
        m17l_apps_slot_t s = a->slot_ring[a->slot_tail % M17L_APPS_SLOT_RING];
        BARRIER();
        a->slot_tail = (uint8_t)(a->slot_tail + 1);
        deliver_slot(a, &s, now);
    }
    if (a->stream_open && (uint32_t)(now - a->last_slot_ms) > M17L_APPS_STREAM_GAP_MS) {
        m17l_msgr_rx_end(&a->msgr);
        a->stream_open = false;
    }
    while (a->pkt_tail != a->pkt_head) {
        BARRIER();
        m17l_apps_pkt_t *p = &a->pkt_ring[a->pkt_tail % M17L_APPS_PKT_RING];
        deliver_pkt(a, p, now);
        BARRIER();
        a->pkt_tail = (uint8_t)(a->pkt_tail + 1);
    }
    /* after the packets: one received on the channel just left asks for no answer on this one */
    context_look(a);
    uint32_t tok;
    bool sent;
    if (a->ops.packet_result != NULL && a->ops.packet_result(a->ops.ctx, &tok, &sent)) {
#if M17L_DATAONLY
        if (a->dataonly.tok != 0u && tok == a->dataonly.tok) {
            a->dataonly.tok = 0;
            if (sent)
                a->dataonly.acks_sent++;
            else
                a->dataonly.ack_failed++;
        } else
#endif
#if M17L_APPS_POSREP
        if (a->pr.tok != 0u && tok == a->pr.tok)
            pr_result(a, sent, now);
        else
#endif
#if M17L_RC23_TX
        if (m17l_rtx_result(&a->rc23.tx, &a->rc23.dry, tok, sent, now)) {
            /* the report's verdict: the allowance is used only when the radio says SENT */
        } else
#endif
        {
            m17l_msgr_tx_result(&a->msgr, tok, sent);     /* a failure's reason: the msgr asks a_why */
            a->dirty = true;
        }
    }
    /* the operator's own 1600 voice transmission began: opt-in reports ride on it */
    bool vtx = a->ops.voice_tx_1600 != NULL && a->ops.voice_tx_1600(a->ops.ctx);
    if (vtx && !a->in_voice_tx)
        m17l_msgr_voice_tx_start(&a->msgr);
    a->in_voice_tx = vtx;
    uint32_t before = a->msgr.c.tx_voice_sent;
#if M17L_RELIABLE && !M17L_RCPT_OWNER
    m17l_msgr_set_host_owner(&a->msgr, a->ops.host_gateway != NULL && a->ops.host_gateway(a->ops.ctx));
#endif
#if M17L_DATAONLY
    do_poll(a, now);
#endif
    m17l_msgr_poll(&a->msgr);
    if (a->msgr.c.tx_voice_sent != before)
        a->dirty = true;
    m17l_lt_tick(&a->lt, now);
    unsigned q = m17l_vd_tx_queued(&a->vtx);     /* sampled each tick: pushes come from this task */
    if (q > a->c.txq_hwm)
        a->c.txq_hwm = (uint8_t)q;
#if M17L_APPS_SCOPE
    m17l_scope_tick(&a->scope, now, a->ops.scope_busy != NULL && a->ops.scope_busy(a->ops.ctx));
#endif
#if M17L_APPS_POSREP
    pr_tick(a, now);
#endif
#if M17L_RC23
    rc23_tick(a, now);
#endif
    if (a->dirty) {
        if (a->dirty_ms == 0)
            a->dirty_ms = now | 1u;
        if ((uint32_t)(now - a->dirty_ms) >= SAVE_DELAY_MS) {
            m17l_apps_flush(a);
            a->dirty_ms = 0;
        }
    }
}

/* ---- addresses ---- */
static const char B40[] = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.";

bool m17l_addr_parse(const char *text, uint64_t *addr)
{
    if (text == NULL)
        return false;
    if (strcmp(text, "ALL") == 0 || strcmp(text, "@ALL") == 0) {
        *addr = BROADCAST;
        return true;
    }
    size_t n = strlen(text);
    if (n == 0 || n > 9)
        return false;
    uint64_t v = 0;
    for (size_t i = n; i-- > 0;) {
        char c = text[i];
        if (c >= 'a' && c <= 'z')
            c = (char)(c - 'a' + 'A');
        const char *p = c != ' ' && c != '\0' ? strchr(B40 + 1, c) : NULL;
        if (p == NULL)
            return false;
        v = v * 40u + (uint64_t)(p - B40);
    }
    *addr = v;
    return v != 0;
}

void m17l_addr_text(uint64_t addr, char out[12])
{
    if (addr == BROADCAST) {
        strcpy(out, "ALL");
        return;
    }
    if (addr == 0 || addr >= 262144000000000ull) {     /* 40^9: beyond base-40 (the hash space) */
        snprintf(out, 12, addr == 0 ? "-" : "#%06lX", (unsigned long)(addr & 0xFFFFFFu));
        return;
    }
    unsigned n = 0;
    while (addr != 0 && n < 9) {
        out[n++] = B40[addr % 40u];
        addr /= 40u;
    }
    out[n] = '\0';
}

size_t m17l_utf8_to_display(const char *utf8, char *out, size_t cap)
{
    size_t n = 0;
    const unsigned char *s = (const unsigned char *)utf8;
    if (cap == 0)
        return 0;
    while (*s != 0 && n + 1 < cap) {
        uint32_t cp;
        unsigned k;
        if (*s < 0x80u)
            cp = *s, k = 1;
        else if ((*s & 0xE0u) == 0xC0u && (s[1] & 0xC0u) == 0x80u)
            cp = ((uint32_t)(*s & 0x1Fu) << 6) | (s[1] & 0x3Fu), k = 2;
        else if ((*s & 0xF0u) == 0xE0u && (s[1] & 0xC0u) == 0x80u && (s[2] & 0xC0u) == 0x80u)
            cp = 0xFFFDu, k = 3;
        else if ((*s & 0xF8u) == 0xF0u && (s[1] & 0xC0u) == 0x80u && (s[2] & 0xC0u) == 0x80u && (s[3] & 0xC0u) == 0x80u)
            cp = 0xFFFDu, k = 4;
        else
            cp = 0xFFFDu, k = 1;
        out[n++] = (char)(cp < 0x20u ? ' ' : (cp < 0x7Fu || (cp >= 0xA0u && cp <= 0xFFu)) ? cp : '?');
        s += k;
    }
    out[n] = '\0';
    return n;
}

/* ---- status ---- */
static void kvu(m17l_kv_fn kv, void *ctx, const char *k, uint32_t v)
{
    char b[12];
    snprintf(b, sizeof b, "%lu", (unsigned long)v);
    kv(ctx, k, b);
}

#if M17L_RC23
/* rc23.*: read-only, the dry run and the receiver. Two frames of their own, so neither adds to the other */
static M17L_NOINLINE void rc23_view_dry(const m17l_apps_t *a, m17l_kv_fn kv, void *ctx)
{
    static const char *const why[] = { "none", "first", "periodic", "turn", "stop", "start", "recovery" };
    static const char *const hold[] = { "none", "off", "manual", "pending", "no_fix", "stale", "battery", "wait",
                                        "spacing", "busy", "budget" };
    static const char *const move[] = { "stationary", "walking", "vehicle" };
    m17l_rdry_diag_t d;
    m17l_rdry_diag(&a->rc23.dry, &d);
#if M17L_RC23_TX
    kv(ctx, "rc23.mode", "tx");
    const m17l_rtx_t *t = &a->rc23.tx;
    kv(ctx, "rc23.armed", t->armed_dst != 0u ? "1" : "0");
    kvu(kv, ctx, "rc23.tx_state", t->state);
    kvu(kv, ctx, "rc23.sent_pos", t->c.sent[M17L_RPOL_POS]);
    kvu(kv, ctx, "rc23.sent_tel", t->c.sent[M17L_RPOL_TEL]);
    kvu(kv, ctx, "rc23.failed", t->c.failed[0] + t->c.failed[1]);
    kvu(kv, ctx, "rc23.refused", t->c.refused[0] + t->c.refused[1]);
    kvu(kv, ctx, "rc23.acct_errors", t->c.acct_errors);
#else
    kv(ctx, "rc23.mode", "dry_run");
#endif
    kv(ctx, "rc23.sharing", d.sharing ? "1" : "0");
    kv(ctx, "rc23.rec", d.why < 7u ? why[d.why] : "?");
    kv(ctx, "rc23.hold", d.pos_hold < 11u ? hold[d.pos_hold] : "?");
    kv(ctx, "rc23.last_rec", d.last_why < 7u ? why[d.last_why] : "?");
    kv(ctx, "rc23.move", d.move < 3u ? move[d.move] : "?");
    kvu(kv, ctx, "rc23.next_pos_s", d.next_pos_s);
    kvu(kv, ctx, "rc23.pos_tokens", d.tokens);
    kvu(kv, ctx, "rc23.pos_hour", d.pos_in_hour);
    kv(ctx, "rc23.tel_rec", d.tel ? "1" : "0");
    kv(ctx, "rc23.tel_hold", d.tel_hold < 11u ? hold[d.tel_hold] : "?");
    kvu(kv, ctx, "rc23.next_tel_s", d.next_tel_s);
    kvu(kv, ctx, "rc23.tel_hour", d.tel_in_hour);
    kv(ctx, "rc23.gps_valid", d.fix_valid ? "1" : "0");
    if (d.fix_valid)
        kvu(kv, ctx, "rc23.fix_age_s", d.fix_age_s);
    else
        kv(ctx, "rc23.fix_age_s", "-");
    kvu(kv, ctx, "rc23.checks", d.checks);
    kvu(kv, ctx, "rc23.recs_pos", d.recs_pos);
    kvu(kv, ctx, "rc23.recs_tel", d.recs_tel);
    kvu(kv, ctx, "rc23.commits_pos", d.commits_pos);   /* 0: a dry run consumes nothing */
    kvu(kv, ctx, "rc23.commits_tel", d.commits_tel);
    kvu(kv, ctx, "rc23.uptime_s", a->rc23.uptime_s);
}

static M17L_NOINLINE void rc23_view_rx(const m17l_apps_t *a, m17l_kv_fn kv, void *ctx)
{
    static const char *const res[] = { "legacy_v1", "d1", "dt1", "dup", "older", "not_for_us", "no_peer",
                                       "other_src", "bad_version", "malformed", "truncated"
#if M17L_RC23_GWS1
                                       , "gws1"
#endif
    };
    const m17l_rtel_t *r = &a->rc23.rx;
    char k[24];
    kv(ctx, "rc23.peer_set", r->peer != 0u ? "1" : "0");
    for (unsigned i = 0; i < M17L_RTEL_N; i++) {
        snprintf(k, sizeof k, "rc23.rx_%s", res[i]);
        kvu(kv, ctx, k, r->c.n[i]);
    }
    uint32_t now = a_now((void *)a);
    if (r->have_d1)
        kvu(kv, ctx, "rc23.d1_rx_age_s", (now - r->d1_rx_ms) / 1000u);
    else
        kv(ctx, "rc23.d1_rx_age_s", "-");
    if (r->have_dt1)
        kvu(kv, ctx, "rc23.dt1_rx_age_s", (now - r->dt1_rx_ms) / 1000u);
    else
        kv(ctx, "rc23.dt1_rx_age_s", "-");
}
#endif

#if M17L_RC23
/* The debug link's m17link view only (m17link_rf.c), not the Health screen: no UI change */
void m17l_apps_rc23_view(const m17l_apps_t *a, m17l_kv_fn kv, void *ctx)
{
    rc23_view_dry(a, kv, ctx);
    rc23_view_rx(a, kv, ctx);
}
#endif

void m17l_apps_view(const m17l_apps_t *a, m17l_kv_fn kv, void *ctx)
{
    const m17l_msgr_counts_t *c = &a->msgr.c;
    kvu(kv, ctx, "apps.inbox", a->msgr.n_inbox);
    kvu(kv, ctx, "apps.unread", a->msgr.unread);
    kvu(kv, ctx, "apps.sent", a->msgr.n_sent);
    kvu(kv, ctx, "apps.rx_sms", c->rx_sms);
    kvu(kv, ctx, "apps.rx_vd", c->rx_vd);
    kvu(kv, ctx, "apps.rx_dup", c->rx_dup);
    kvu(kv, ctx, "apps.rx_acks", c->rx_acks);
    kvu(kv, ctx, "apps.rx_reports", c->rx_reports);
    kvu(kv, ctx, "apps.tx_packets", c->tx_packets);
    kvu(kv, ctx, "apps.tx_refused", c->tx_refused);
    kvu(kv, ctx, "apps.tx_voice_queued", c->tx_voice_queued);
    kvu(kv, ctx, "apps.tx_voice_sent", c->tx_voice_sent);
    kvu(kv, ctx, "apps.acks_queued", c->tx_acks_queued);
    kvu(kv, ctx, "apps.reports_queued", c->reports_queued);
    kvu(kv, ctx, "apps.vd_crc_fail", a->msgr.rx.crc_fail);
    kvu(kv, ctx, "apps.vd_seq_breaks", a->msgr.rx.seq_breaks);
    kvu(kv, ctx, "apps.vd_lost_breaks", a->msgr.rx.lost_breaks);
    kvu(kv, ctx, "apps.vd_slots_data", a->vtx.slots_data);
    kvu(kv, ctx, "apps.vd_restarts", a->c.tx_restarts);
    kvu(kv, ctx, "apps.slots_in", a->c.slots_in);
    kvu(kv, ctx, "apps.slots_dropped", a->c.slots_dropped);
    kvu(kv, ctx, "apps.pkts_in", a->c.pkts_in);
    kvu(kv, ctx, "apps.pkts_dropped", a->c.pkts_dropped);
    kvu(kv, ctx, "apps.slot_ring_hwm", a->c.slot_hwm);
    kvu(kv, ctx, "apps.pkt_ring_hwm", a->c.pkt_hwm);
    kvu(kv, ctx, "apps.vd_txq_hwm", a->c.txq_hwm);
    kv(ctx, "apps.share_location", a->msgr.set.share_location ? "1" : "0");
    kv(ctx, "apps.share_battery", a->msgr.set.share_battery ? "1" : "0");
#if M17L_APPS_POSREP
    kvu(kv, ctx, "posrep.every_s", m17l_apps_posrep_every_s(a->pr.every));
    kvu(kv, ctx, "posrep.move_m", m17l_apps_posrep_move_m(a->pr.move));
    kvu(kv, ctx, "posrep.acc_m", m17l_apps_posrep_acc_m(a->pr.acc));
    kv(ctx, "posrep.manual", m17l_apps_posrep_name(a->pr.man));
    kvu(kv, ctx, "posrep.poor_acc", a->pr.r.poor);
    kvu(kv, ctx, "posrep.battery", a->pr.r.battery);
    kv(ctx, "posrep.last", m17l_apps_posrep_name(a->pr.last));
    kvu(kv, ctx, "posrep.sent", a->pr.r.sent);
    kvu(kv, ctx, "posrep.failed", a->pr.failed);
    kvu(kv, ctx, "posrep.blocked", a->pr.r.blocked);
    kvu(kv, ctx, "posrep.stale", a->pr.r.stale);
    kvu(kv, ctx, "posrep.no_fix", a->pr.r.no_fix);
#endif
    kv(ctx, "apps.receipts", a->msgr.set.receipts ? "1" : "0");
    kv(ctx, "apps.storage", M17L_APPS_NO_PERSIST ? "ram" : a->ops.save != NULL ? "store" : "ram");
    static const char *const lts[] = {"idle", "running", "done", "stopped"};
    kv(ctx, "lt.state", lts[a->lt.state & 3u]);
    kv(ctx, "lt.responder", a->lt.respond ? "1" : "0");
    m17l_lt_report_t r;
    char b[24];
    m17l_lt_report(&a->lt, &r);
    kvu(kv, ctx, "lt.sent", r.sent);
    kvu(kv, ctx, "lt.refused", r.refused);
    kvu(kv, ctx, "lt.received", r.received);
    kvu(kv, ctx, "lt.lost", r.lost);
    kvu(kv, ctx, "lt.dups", r.dups);
    kvu(kv, ctx, "lt.reordered", r.reordered);
    kvu(kv, ctx, "lt.per_ppm", r.per_ppm);
    snprintf(b, sizeof b, "%lu", (unsigned long)(r.bits > 0xFFFFFFFFu ? 0xFFFFFFFFu : r.bits));
    kv(ctx, "lt.bits", b);
    snprintf(b, sizeof b, "%lu", (unsigned long)(r.bit_errors > 0xFFFFFFFFu ? 0xFFFFFFFFu : r.bit_errors));
    kv(ctx, "lt.bit_errors", b);
    kvu(kv, ctx, "lt.goodput_bps", r.goodput_bps);
    if (r.rssi_avg == M17L_LT_NO_RSSI)
        b[0] = '-', b[1] = '\0';
    else
        snprintf(b, sizeof b, "%ld", (long)r.rssi_avg);
    kv(ctx, "lt.rssi_avg", b);
    if (r.ferr_valid)
        snprintf(b, sizeof b, "%ld", (long)r.ferr_avg_hz);
    else
        b[0] = '-', b[1] = '\0';
    kv(ctx, "lt.ferr_hz", b);
    kvu(kv, ctx, "lt.echoes", r.echoes);
    if (r.rtt_valid)
        kvu(kv, ctx, "lt.rtt_avg_ms", r.rtt_avg_ms);
    else
        kv(ctx, "lt.rtt_avg_ms", "-");
    kvu(kv, ctx, "lt.voice_frames", r.voice_frames);
    kvu(kv, ctx, "lt.voice_lost", r.voice_lost);
#if M17L_APPS_SCOPE
    static const char *const sst[] = {"idle", "tune", "settle", "read", "restore"};
    kv(ctx, "scope.state", sst[a->scope.state % 5u]);
    kvu(kv, ctx, "scope.sweeps", a->scope.sweeps);
    kvu(kv, ctx, "scope.last_sweep_ms", a->scope.last_sweep_ms);
#endif
}
