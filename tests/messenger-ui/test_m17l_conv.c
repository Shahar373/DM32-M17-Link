/* SPDX-License-Identifier: MIT */
/*
 * Phase 19A messenger view model (firmware/apps/m17l_conv.c): conversation grouping, the delivery states, local
 * favorites and filters, message management, search, quick replies, the local-state image and the in-memory store.
 * HOST test: the messenger runs on fake ops that count every packet handed to the "radio", and every management
 * operation is checked to hand over none.
 *   cc -std=c11 -Wall -Wextra -Werror -I firmware/apps tests/messenger-ui/test_m17l_conv.c firmware/apps/m17l_*.c
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "m17l_apps.h"
#include "m17l_conv.h"

static int fails, checks;
#define CHECK(c)                                                                                                     \
    do {                                                                                                             \
        checks++;                                                                                                    \
        if (!(c)) {                                                                                                  \
            fails++;                                                                                                 \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c);                                                       \
        }                                                                                                            \
    } while (0)

static uint32_t now = 1000, sends, tok;
static uint32_t f_send(void *ctx, uint64_t dst, uint8_t type, const uint8_t *data, size_t len)
{
    (void)ctx, (void)dst, (void)type, (void)data, (void)len;
    sends++;
    return ++tok;
}
static uint64_t a(const char *call)
{
    uint64_t v = 0;
    if (!m17l_addr_parse(call, &v)) {
        printf("bad callsign %s\n", call);
        exit(2);
    }
    return v;
}
static uint64_t f_own(void *ctx) { (void)ctx; return a("N0SIM"); }
static uint32_t f_now(void *ctx) { (void)ctx; return now; }

static m17l_msgr_t M;
static m17l_conv_state_t S;

static void reset(void)
{
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send;
    o.own = f_own;
    o.now_ms = f_now;
    m17l_msgr_init(&M, &o, NULL);
    m17l_conv_state_init(&S);
    now = 1000;
    sends = 0;
}

static void rx(const char *from, const char *text)
{
    now += 1000;
    m17l_msgr_rx_sms(&M, a(from), f_own(NULL), text);
}

/* a sent message, its radio result given (sent true/false, why) */
static uint32_t tx(const char *to, const char *text, int result, uint8_t why)
{
    now += 1000;
    uint64_t dst = strcmp(to, "ALL") == 0 ? M17L_CONV_BCAST : a(to);
    uint32_t local = m17l_msgr_send_text(&M, dst, text, M17L_VIA_PACKET);
    const m17l_msg_t *e = m17l_msgr_find(&M, local);
    if (e != NULL && result >= 0)
        m17l_msgr_tx_result_why(&M, e->tok, result == 1, why);
    return local;
}

static const char *ds_of(uint32_t local, uint32_t at, bool radio_tx)
{
    uint8_t r = m17l_conv_ref(&M, local);
    m17l_ds_info_t d = m17l_conv_ds(m17l_conv_msg(&M, r), m17l_conv_ref_out(r), at, radio_tx, M17L_CONV_RECEIPT_WAIT_MS);
    return m17l_ds_name(d.state);
}

static void test_grouping(void)
{
    reset();
    rx("4X1ABC", "first");
    rx("4Z5XYZ", "other station");
    /* the same station by voice+data instead of SMS: still one conversation (route is incidental metadata) */
    now += 1000;
    {
        m17l_vd_msg_t vm;
        uint8_t enc[M17L_VD_MSG_MAX];
        memset(&vm, 0, sizeof vm);
        vm.type = M17L_VD_TEXT;
        vm.id = 77;
        CHECK(m17l_vd_set_text(&vm, "by voice data"));
        CHECK(m17l_msgr_rx_packet(&M, a("4X1ABC"), f_own(NULL), enc, m17l_vd_encode(&vm, enc)));
    }
    tx("4X1ABC", "my reply", 1, 0);
    tx("ALL", "to everyone", 1, 0);
    uint8_t rows[M17L_CONV_ROWS];
    uint8_t n = m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows);
    CHECK(n == 3);      /* 4X1ABC, 4Z5XYZ, Everyone */
    CHECK(m17l_conv_row_peer(&M, rows[0], 0) == M17L_CONV_BCAST);   /* newest first */
    CHECK(m17l_conv_row_peer(&M, rows[1], 0) == a("4X1ABC"));
    CHECK(m17l_conv_row_peer(&M, rows[2], 0) == a("4Z5XYZ"));
    m17l_conv_sum_t s;
    m17l_conv_summary(&M, &S, a("4X1ABC"), 0, now, &s);
    CHECK(s.total == 3 && s.unread == 2 && s.failed == 0);
    CHECK(m17l_conv_ref_out(s.last));
    /* thread: oldest first, both directions */
    uint8_t th[M17L_CONV_ROWS];
    uint8_t tn = m17l_conv_thread(&M, a("4X1ABC"), th);
    CHECK(tn == 3);
    CHECK(strcmp(m17l_conv_msg(&M, th[0])->text, "first") == 0);
    CHECK(strcmp(m17l_conv_msg(&M, th[1])->text, "by voice data") == 0);
    CHECK(strcmp(m17l_conv_msg(&M, th[2])->text, "my reply") == 0 && m17l_conv_ref_out(th[2]));
    /* broadcast stays its own conversation: a reply in it goes to everyone */
    CHECK(m17l_conv_thread(&M, M17L_CONV_BCAST, th) == 1);
    CHECK(sends == 2);
}

static void test_states(void)
{
    reset();
    /* receipts asked for (the default) */
    uint32_t q_hold = tx("4X1ABC", "pending", -1, 0);   /* no result yet */
    CHECK(strcmp(ds_of(q_hold, now, false), "QUEUED") == 0);
    CHECK(strcmp(ds_of(q_hold, now, true), "TRANSMITTING") == 0);
    /* the hold's result arrives: sent, a receipt is awaited */
    m17l_msgr_tx_result_why(&M, m17l_msgr_find(&M, q_hold)->tok, true, 0);
    CHECK(strcmp(ds_of(q_hold, now, false), "SENT") == 0);
    /* sent is never delivered: no receipt -> UNCERTAIN after the wait, never DELIVERED */
    CHECK(strcmp(ds_of(q_hold, now + M17L_CONV_RECEIPT_WAIT_MS, false), "UNCERTAIN") == 0);
    uint32_t bc = tx("ALL", "broadcast", 1, 0);
    CHECK(strcmp(ds_of(bc, now + 10 * M17L_CONV_RECEIPT_WAIT_MS, false), "SENT") == 0);   /* never uncertain */
    {
        uint8_t r = m17l_conv_ref(&M, bc);
        m17l_ds_info_t d = m17l_conv_ds(m17l_conv_msg(&M, r), true, now, false, M17L_CONV_RECEIPT_WAIT_MS);
        CHECK(d.why == M17L_DSW_BROADCAST);
    }
    uint32_t f = tx("4X1ABC", "busy", 0, M17L_WHY_BUSY);
    CHECK(strcmp(ds_of(f, now, false), "FAILED") == 0);
    uint32_t nr = tx("4X1ABC", "no result", 0, M17L_WHY_NO_RESULT);
    CHECK(strcmp(ds_of(nr, now, false), "UNCERTAIN") == 0);
    /* receipts off: sent stays sent (no receipt asked, delivery cannot be known) */
    M.set.ask_receipt = false;
    uint32_t na = tx("4X1ABC", "no receipt", 1, 0);
    CHECK(strcmp(ds_of(na, now + 10 * M17L_CONV_RECEIPT_WAIT_MS, false), "SENT") == 0);
    /* incoming has no delivery state; DRAFT and CANCELLED are never produced from the store */
    rx("4X1ABC", "hello");
    CHECK(strcmp(ds_of(M.inbox[0].local, now, false), "INCOMING") == 0);
    for (unsigned i = 0; i < M.n_sent; i++) {
        m17l_ds_info_t d = m17l_conv_ds(&M.sent[i], true, now, false, M17L_CONV_RECEIPT_WAIT_MS);
        CHECK(d.state != M17L_DS_CANCELLED && d.state != M17L_DS_DRAFT && d.state != M17L_DS_DELIVERED);
    }
    /* delivered only from the receipt (a VD ACK for the message id) */
    M.set.ask_receipt = true;
    uint32_t d = tx("N0PEER", "receipt please", 1, 0);
    const m17l_msg_t *e = m17l_msgr_find(&M, d);
    m17l_vd_msg_t ack;
    uint8_t enc[M17L_VD_MSG_MAX];
    memset(&ack, 0, sizeof ack);
    ack.type = M17L_VD_ACK;
    ack.id = 900;
    CHECK(m17l_vd_set_ack(&ack, e->wire_id, M17L_VD_ACK_OK));
    CHECK(m17l_msgr_rx_packet(&M, a("N0PEER"), f_own(NULL), enc, m17l_vd_encode(&ack, enc)));
    CHECK(strcmp(ds_of(d, now, false), "DELIVERED") == 0);
    CHECK(strcmp(m17l_ds_name(M17L_DS_COUNT), "?") == 0);
}

static void test_restart(void)
{
    /* a saved image has no stamps and no reasons: the states say what is known after a restart */
    reset();
    rx("4X1ABC", "before power off");
    uint32_t p = tx("4X1ABC", "was sending", -1, 0);
    (void)p;
    static uint8_t img[M17L_MSGR_IMG_MAX];
    size_t n = m17l_msgr_save(&M, img, sizeof img);
    CHECK(n > 0);
    reset();
    CHECK(m17l_msgr_load(&M, img, n));
    CHECK(!m17l_conv_time_known(&M.inbox[0]));
    CHECK(!m17l_conv_time_known(&M.sent[0]));
    m17l_ds_info_t d = m17l_conv_ds(&M.sent[0], true, now, false, M17L_CONV_RECEIPT_WAIT_MS);
    CHECK(d.state == M17L_DS_UNCERTAIN && d.why == M17L_DSW_RESTART);
    /* a message with a stamp sorts after the ones without */
    rx("4X1ABC", "after power on");
    uint8_t th[M17L_CONV_ROWS];
    uint8_t tn = m17l_conv_thread(&M, a("4X1ABC"), th);
    CHECK(tn == 3 && strcmp(m17l_conv_msg(&M, th[2])->text, "after power on") == 0);
}

static void test_wrap_order(void)
{
    reset();
    now = 0xFFFFF000u;
    rx("4X1AAA", "before wrap");
    now = 0x00000F00u;     /* the 32-bit clock wrapped: still newer */
    rx("4X1BBB", "after wrap");
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows) == 2);
    CHECK(m17l_conv_row_peer(&M, rows[0], 0) == a("4X1BBB"));
}

static void test_favorites_filters(void)
{
    reset();
    rx("4X1AAA", "a1");
    rx("4X1BBB", "b1");
    rx("4X1CCC", "c1");
    tx("4X1DDD", "d fail", 0, M17L_WHY_INHIBIT);
    uint8_t rows[M17L_CONV_ROWS];
    /* mark every received message read, then one unread again */
    CHECK(m17l_conv_mark_read(&M, a("4X1AAA")) == 1);
    CHECK(m17l_conv_mark_read(&M, a("4X1BBB")) == 1);
    CHECK(m17l_conv_mark_read(&M, a("4X1CCC")) == 1);
    CHECK(M.unread == 0);
    CHECK(m17l_msgr_mark_unread(&M, M.inbox[2].local));    /* the oldest: 4X1AAA */
    CHECK(M.unread == 1);
    CHECK(!m17l_msgr_mark_unread(&M, 0) && !m17l_msgr_mark_unread(&M, 0xDEAD));
    CHECK(m17l_conv_list(&M, &S, M17L_CF_UNREAD, 0, now, rows) == 1);
    CHECK(m17l_conv_row_peer(&M, rows[0], 0) == a("4X1AAA"));
    CHECK(m17l_conv_list(&M, &S, M17L_CF_FAILED, 0, now, rows) == 1);
    CHECK(m17l_conv_row_peer(&M, rows[0], 0) == a("4X1DDD"));
    CHECK(m17l_conv_list(&M, &S, M17L_CF_FAVORITE, 0, now, rows) == 0);
    /* a favorite conversation goes first */
    CHECK(m17l_conv_set_fav_peer(&S, a("4X1BBB"), true));
    CHECK(m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows) == 4);
    CHECK(m17l_conv_row_peer(&M, rows[0], 0) == a("4X1BBB"));
    /* a favorite message puts its conversation under Favorites too */
    CHECK(m17l_conv_set_fav_msg(&S, M.inbox[0].local, true));   /* c1 */
    CHECK(m17l_conv_list(&M, &S, M17L_CF_FAVORITE, 0, now, rows) == 2);
    /* full favorite tables refuse without changing anything */
    for (unsigned i = 0; i < M17L_CONV_FAV_PEERS; i++)
        (void)m17l_conv_set_fav_peer(&S, 0x1000u + i, true);
    uint8_t g = S.gen;
    CHECK(!m17l_conv_set_fav_peer(&S, 0x9999u, true));
    CHECK(S.gen == g);
    CHECK(!m17l_conv_set_fav_msg(&S, 0, true) && !m17l_conv_fav_msg(&S, 0));
    CHECK(!m17l_conv_set_fav_peer(&S, 0, true));
    /* removing one that is not there is fine */
    CHECK(m17l_conv_set_fav_msg(&S, 12345, false));
    CHECK(strcmp(m17l_conv_filter_name(M17L_CF_FAILED), "failed") == 0);
    CHECK(sends == 1);
}

static void test_delete(void)
{
    reset();
    rx("4X1AAA", "a1");
    rx("4X1BBB", "b1");
    tx("4X1AAA", "a reply", 1, 0);
    rx("4X1AAA", "a2");
    tx("4X1BBB", "b reply", 1, 0);
    uint32_t s0 = sends;
    CHECK(m17l_conv_set_fav_peer(&S, a("4X1AAA"), true));
    CHECK(m17l_conv_set_fav_msg(&S, M.inbox[0].local, true));    /* a2 */
    unsigned n = m17l_conv_delete(&M, &S, a("4X1AAA"), false);
    CHECK(n == 3);
    CHECK(M.n_inbox == 1 && M.n_sent == 1);                       /* 4X1BBB untouched */
    CHECK(M.inbox[0].peer == a("4X1BBB") && M.sent[0].peer == a("4X1BBB"));
    CHECK(!m17l_conv_fav_peer(&S, a("4X1AAA")));
    for (unsigned i = 0; i < M17L_CONV_FAV_MSGS; i++)
        CHECK(S.fav_msg[i] == 0);
    CHECK(m17l_conv_delete(&M, &S, a("4X1ZZZ"), false) == 0);    /* no such conversation */
    CHECK(m17l_conv_delete(&M, &S, 0, false) == 0);
    CHECK(!m17l_conv_delete_msg(&M, &S, 0));
    CHECK(sends == s0);
}

static void test_clear_read(void)
{
    reset();
    rx("4X1AAA", "read 1");
    rx("4X1AAA", "read fav");
    rx("4X1AAA", "unread");
    tx("4X1AAA", "sent stays", 1, 0);
    CHECK(m17l_msgr_mark_read(&M, M.inbox[2].local));
    CHECK(m17l_msgr_mark_read(&M, M.inbox[1].local));
    CHECK(m17l_conv_set_fav_msg(&S, M.inbox[1].local, true));
    CHECK(m17l_conv_clear_read_count(&M, &S) == 1);
    uint32_t s0 = sends;
    CHECK(m17l_conv_clear_read(&M, &S) == 1);
    CHECK(M.n_inbox == 2 && M.n_sent == 1);
    CHECK(strcmp(M.inbox[0].text, "unread") == 0 && strcmp(M.inbox[1].text, "read fav") == 0);
    CHECK(m17l_conv_clear_read(&M, &S) == 0);
    CHECK(sends == s0);
}

static bool names(void *ctx, uint64_t addr, char *out, size_t cap)
{
    (void)ctx;
    if (addr == a("MM9PDY")) {
        snprintf(out, cap, "Paddy");
        return true;
    }
    return false;
}

static void test_search(void)
{
    reset();
    rx("MM9PDY", "Meeting at 08:30 (Gate 3)");
    rx("4X1ABC", "הגעתי לנקודה, ממתין ליד השער");
    tx("4X1ABC", "On my way", 1, 0);
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(m17l_conv_search(&M, "meeting", names, NULL, rows) == 1);      /* case-insensitive */
    CHECK(m17l_conv_search(&M, "PADDY", names, NULL, rows) == 1);        /* the contact name */
    CHECK(m17l_conv_search(&M, "4x1abc", names, NULL, rows) == 2);       /* the callsign, both directions */
    CHECK(m17l_conv_ref_out(rows[0]));                                   /* newest first */
    CHECK(m17l_conv_search(&M, "השער", names, NULL, rows) == 1);         /* Hebrew, logical order */
    CHECK(m17l_conv_search(&M, "08:30", NULL, NULL, rows) == 1);
    CHECK(m17l_conv_search(&M, "", names, NULL, rows) == 0);
    CHECK(m17l_conv_search(&M, NULL, names, NULL, rows) == 0);
    CHECK(m17l_conv_search(&M, "nothing like this", names, NULL, rows) == 0);
    CHECK(!m17l_conv_match(NULL, "x", NULL));
}

static void test_quick(void)
{
    reset();
    /* the built-in replies (8) fill the default store; a larger store (12) is filled with custom replies here */
    CHECK(m17l_conv_quick_used(&M) == (M17L_MSGR_QUICK < 8u ? M17L_MSGR_QUICK : 8u));
    while (m17l_conv_quick_free(&M) >= 0)
        CHECK(m17l_conv_quick_add(&M, "Custom") >= 0);
    unsigned used = m17l_conv_quick_used(&M);
    CHECK(used == M17L_MSGR_QUICK);
    CHECK(m17l_conv_quick_free(&M) == -1);
    CHECK(m17l_conv_quick_add(&M, "Thank you") == -1);     /* full: refused, nothing changed */
    CHECK(m17l_conv_quick_used(&M) == used);
    /* delete one (with its favorite mark), then add a custom one into the free slot */
    uint8_t id5 = m17l_msgr_quick_id(&M, 5);
    CHECK(m17l_conv_set_qfav(&S, id5, true));
    CHECK(m17l_conv_quick_delete(&M, &S, 5));
    CHECK(!m17l_conv_qfav(&S, id5));
    CHECK(m17l_conv_quick_free(&M) == (int)M17L_MSGR_QUICK - 1);   /* delete closes the gap: the end is free */
    CHECK(m17l_conv_quick_add(&M, "") == -1);
    CHECK(m17l_conv_quick_add(&M, "This reply is far too long for one slot of the store") == -1);
    CHECK(m17l_conv_quick_add(&M, "תודה") == (int)M17L_MSGR_QUICK - 1);
    /* favorites first, then slot order */
    uint8_t id2 = m17l_msgr_quick_id(&M, 2), id7 = m17l_msgr_quick_id(&M, 7);
    CHECK(m17l_conv_set_qfav(&S, id7, true) && m17l_conv_set_qfav(&S, id2, true));
    uint8_t order[M17L_MSGR_QUICK];
    uint8_t n = m17l_conv_quick_order(&M, &S, order);
    CHECK(n == M17L_MSGR_QUICK);
    CHECK(order[0] == 2 && order[1] == 7 && order[2] == 0 && order[3] == 1);
    /* a reorder keeps the favorite with its text (marks are by stable id, not slot) */
    CHECK(m17l_msgr_quick_move(&M, 7, 0));
    n = m17l_conv_quick_order(&M, &S, order);
    CHECK(order[0] == 0 && m17l_msgr_quick_id(&M, 0) == id7);
    CHECK(!m17l_conv_quick_delete(&M, &S, M17L_MSGR_QUICK));
    CHECK(!m17l_conv_set_qfav(&S, 0, true) && !m17l_conv_set_qfav(&S, 100, true));
    /* prune drops marks of replies that are gone */
    S.qfav[M17L_MSGR_QUICK - 1] = 98;
    CHECK(m17l_conv_prune(&S, &M) == 1);
    CHECK(sends == 0);
}

static void test_image(void)
{
    reset();
    rx("4X1AAA", "x");
    CHECK(m17l_conv_set_fav_msg(&S, M.inbox[0].local, true));
    CHECK(m17l_conv_set_fav_peer(&S, a("4X1AAA"), true));
    CHECK(m17l_conv_set_qfav(&S, 3, true));
    S.filter = M17L_CF_UNREAD;
    uint8_t img[M17L_CONV_IMG_MAX];
    size_t n = m17l_conv_state_save(&S, img, sizeof img);
    CHECK(n == M17L_CONV_IMG_MAX);
    CHECK(m17l_conv_state_save(&S, img, n - 1) == 0);
    m17l_conv_state_t t;
    m17l_conv_state_init(&t);
    CHECK(m17l_conv_state_load(&t, img, n));
    CHECK(m17l_conv_fav_msg(&t, M.inbox[0].local) && m17l_conv_fav_peer(&t, a("4X1AAA")) && m17l_conv_qfav(&t, 3));
    CHECK(t.filter == M17L_CF_UNREAD);
    /* every single-bit error and every truncation is refused, the state unchanged */
    unsigned refused = 0;
    for (size_t i = 0; i < n; i++)
        for (int b = 0; b < 8; b++) {
            img[i] ^= (uint8_t)(1u << b);
            m17l_conv_state_t u = t;
            refused += !m17l_conv_state_load(&u, img, n) && memcmp(u.fav_msg, t.fav_msg, sizeof t.fav_msg) == 0;
            img[i] ^= (uint8_t)(1u << b);
        }
    CHECK(refused == n * 8);
    for (size_t k = 0; k < n; k++)
        CHECK(!m17l_conv_state_load(&t, img, k));
    /* the in-memory store (the only one in Phase 19A) */
    m17l_conv_memstore_t ms;
    m17l_conv_store_t ops;
    m17l_conv_memstore_init(&ms, &ops);
    m17l_conv_state_t r;
    m17l_conv_state_init(&r);
    CHECK(!m17l_conv_state_restore(&r, &ops));         /* empty */
    CHECK(m17l_conv_state_store(&S, &ops) && ms.writes == 1);
    CHECK(m17l_conv_state_restore(&r, &ops) && m17l_conv_fav_peer(&r, a("4X1AAA")));
    /* prune: the favorite message is deleted */
    CHECK(m17l_msgr_delete(&M, M.inbox[0].local));
    CHECK(m17l_conv_prune(&r, &M) == 1 && !m17l_conv_fav_msg(&r, 1));
    CHECK(m17l_conv_fav_peer(&r, a("4X1AAA")));         /* a conversation favorite stays */
}

static void test_capacity(void)
{
    /* the most conversations the store can hold: every message from another station */
    reset();
    char call[12];
    for (unsigned i = 0; i < M17L_MSGR_INBOX + 4; i++) {   /* past the inbox: the oldest are evicted */
        snprintf(call, sizeof call, "4X%02uAB", i);
        rx(call, "full inbox");
    }
    for (unsigned i = 0; i < M17L_MSGR_SENT; i++) {
        snprintf(call, sizeof call, "4Z%02uCD", i);
        tx(call, "full sent", 1, 0);
    }
    uint8_t rows[M17L_CONV_ROWS];
    uint8_t n = m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows);
    CHECK(n == M17L_CONV_ROWS);
    CHECK(M.n_inbox == M17L_MSGR_INBOX && M.n_sent == M17L_MSGR_SENT);
    /* a draft to a station without messages has no room left: the list stays within its array */
    n = m17l_conv_list(&M, &S, M17L_CF_ALL, a("4X9NEW"), now, rows);
    CHECK(n == M17L_CONV_ROWS);
    /* with room, the draft is a conversation of its own */
    reset();
    rx("4X1AAA", "x");
    n = m17l_conv_list(&M, &S, M17L_CF_ALL, a("4X9NEW"), now, rows);
    CHECK(n == 2 && rows[0] == 0xFFu && m17l_conv_row_peer(&M, rows[0], a("4X9NEW")) == a("4X9NEW"));
    m17l_conv_sum_t s;
    m17l_conv_summary(&M, &S, a("4X9NEW"), a("4X9NEW"), now, &s);
    CHECK(s.draft && s.total == 0 && s.last == 0xFFu);
    /* empty store */
    reset();
    CHECK(m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows) == 0);
    CHECK(m17l_conv_list(NULL, &S, M17L_CF_ALL, 0, now, rows) == 0);
    CHECK(m17l_conv_msg(&M, 0) == NULL && m17l_conv_msg(&M, 0xFFu) == NULL);
    CHECK(m17l_conv_ref(&M, 1) == 0xFFu);
}

static void test_long_text(void)
{
    reset();
    /* the longest text the store holds, Hebrew (two bytes a letter) and mixed */
    char t[M17L_MSGR_TEXT + 1];
    size_t k = 0;
    while (k + 2 <= M17L_MSGR_TEXT) {
        t[k++] = (char)0xD7;
        t[k++] = (char)0x90;   /* alef */
    }
    t[k] = '\0';
    rx("4X1ABC", t);
    CHECK(M.n_inbox == 1 && strlen(M.inbox[0].text) == k);
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(m17l_conv_search(&M, "\xD7\x90\xD7\x90", NULL, NULL, rows) == 1);
}

int main(void)
{
    test_grouping();
    test_states();
    test_restart();
    test_wrap_order();
    test_favorites_filters();
    test_delete();
    test_clear_read();
    test_search();
    test_quick();
    test_image();
    test_capacity();
    test_long_text();
    printf("m17l_conv: %d checks, %d failed\n", checks, fails);
    return fails ? 1 : 0;
}
